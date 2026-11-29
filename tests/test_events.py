"""Events: money set aside before the date, purchases put towards them in parts, and the Overview's sums."""
from datetime import date

from app import events
from sqlmodel import select

from app.db import Account, Category, Event, EventItem, EventLink, Transaction
from app.forecast import build_dashboard

TODAY = date(2026, 11, 29)  # pay period 15 Nov to 14 Dec (payday the 15th)


def _setup(s, spread=True):
    s.add(Account(id="acc", name="Everyday", type="CHECKING", balance_current=3000, balance_available=3000))
    income = s.exec(select(Category).where(Category.name == "Income")).first()
    s.add(Transaction(id="pay", account_id="acc", date=date(2026, 11, 15), description="SALARY", amount=5000,
                      category_id=income.id))
    s.add(Transaction(id="farmers", account_id="acc", date=date(2026, 11, 29), description="FARMERS", amount=-150))
    s.add(Transaction(id="cafe", account_id="acc", date=date(2026, 11, 20), description="CAFE", amount=-50))
    xmas = Event(name="Christmas", date=date(2026, 12, 25), budget=900, spread=spread)
    s.add(xmas)
    s.flush()
    perfume = EventItem(event_id=xmas.id, name="Perfume", who="Mum", planned=80)
    ham = EventItem(event_id=xmas.id, name="Ham", planned=90)
    s.add_all([perfume, ham])
    s.commit()
    return xmas, perfume, ham


def test_even_share_until_the_date(session):
    xmas, *_ = _setup(session)
    d = build_dashboard(session, TODAY)
    # two pays before Christmas: this one (15 Nov) and the next (15 Dec)
    assert round(d["events_total"], 2) == 450
    assert d["day_to_day"] == 200
    assert round(d["budget"], 2) == 5000 - 450
    assert round(d["budget_left"], 2) == 5000 - 450 - 200


def test_all_at_once(session):
    _setup(session, spread=False)
    assert round(build_dashboard(session, TODAY)["events_total"], 2) == 900


def test_part_of_a_purchase_comes_out_of_the_set_aside(session):
    xmas, perfume, ham = _setup(session)
    before = build_dashboard(session, TODAY)
    session.add(EventLink(txn_id="farmers", event_id=xmas.id, item_id=perfume.id, amount=74.99))
    session.commit()
    events.refresh_ticks(session, [perfume.id])
    session.commit()
    d = build_dashboard(session, TODAY)
    assert round(d["day_to_day"], 2) == round(50 + 150 - 74.99, 2)  # only the rest of the receipt is day to day
    assert round(d["events_total"], 2) == 450  # spending within the share doesn't move it
    # the event's part was already set aside, so it no longer counts against the day amount a second time
    assert round(d["budget_left"], 2) == round(before["budget_left"] + 74.99, 2)
    st = events.event_status(session, xmas, d["start"], d["payday"], TODAY)
    assert session.get(EventItem, perfume.id).done
    assert round(st["spent"], 2) == 74.99 and st["to_buy"] == 90 and st["bought"] == 1
    assert round(st["left"], 2) == round(900 - 74.99, 2)


def test_spending_more_than_the_share_counts_in_this_pay(session):
    xmas, *_ = _setup(session)
    session.add(Transaction(id="big", account_id="acc", date=date(2026, 11, 30), description="SCOOTERS", amount=-600))
    session.add(EventLink(txn_id="big", event_id=xmas.id, amount=600))
    session.commit()
    d = build_dashboard(session, TODAY)
    assert round(d["events_total"], 2) == 600
    assert d["day_to_day"] == 50 + 150


def test_spending_before_this_pay_lowers_what_is_left_to_share(session):
    xmas, *_ = _setup(session)
    session.add(Transaction(id="early", account_id="acc", date=date(2026, 11, 1), description="EARLY", amount=-100))
    session.add(EventLink(txn_id="early", event_id=xmas.id, amount=100))
    session.commit()
    assert round(build_dashboard(session, TODAY)["events_total"], 2) == 400  # (900 - 100) over 2 pays


def test_done_and_past_events_set_nothing_aside(session):
    xmas, *_ = _setup(session)
    xmas.done = True
    session.add(xmas)
    session.commit()
    assert build_dashboard(session, TODAY)["events_total"] == 0


def test_deleting_an_item_keeps_its_purchases_on_the_event(session):
    xmas, perfume, _ = _setup(session)
    session.add(EventLink(txn_id="farmers", event_id=xmas.id, item_id=perfume.id, amount=80))
    session.commit()
    events.delete_item(session, perfume)
    session.commit()
    st = events.event_status(session, xmas, date(2026, 11, 15), date(2026, 12, 15), TODAY)
    assert len(st["loose"]) == 1 and st["spent"] == 80
    events.delete_event(session, xmas)
    session.commit()
    assert not session.exec(select(EventLink)).all()
