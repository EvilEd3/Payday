"""Skipping one due date of a bill: it's left out of everything that counts bills, the bill carries on afterwards,
a payment that comes anyway still wins, and it can be undone."""
from datetime import date, timedelta

from sqlmodel import Session

from app.billcal import build_calendar
from app.bills import skipped_dates
from app.bills import occurrences
from app.db import Account, Bill, BillSkip, Transaction, engine_for
from app.main import today
from app.forecast import bill_schedule, build_dashboard, forecast_pay
from app.insights import Ctx, bills_due_by_category
from test_bill_start import HEADERS, _household

TODAY = date(2026, 12, 7)  # pay period 15 Nov to 14 Dec (payday the 15th)


def _setup(session):
    session.add(Account(id="acc", name="Everyday", type="CHECKING", balance_current=3000, balance_available=3000))
    session.add(Transaction(id="first", account_id="acc", date=date(2026, 9, 1), description="START", amount=-1))
    net = Bill(name="Internet", amount=90, frequency="monthly", anchor_date=date(2026, 12, 10), match_pattern="ISP")
    gym = Bill(name="Gym", amount=20, frequency="weekly", anchor_date=date(2026, 12, 11), match_pattern="GYM")
    session.add(net)
    session.add(gym)
    session.commit()
    return net, gym


def test_a_skipped_date_is_not_counted_on_the_overview(session):
    net, gym = _setup(session)
    before = build_dashboard(session, TODAY)
    session.add(BillSkip(bill_id=net.id, due_date=date(2026, 12, 10)))
    session.commit()
    d = build_dashboard(session, TODAY)
    # (November's, never paid, is still owed from the last pay)
    assert [u["due"] for u in d["upcoming"] if u["bill"].name == "Internet"] == [date(2026, 11, 10)]
    assert [(k["bill"].name, k["due"]) for k in d["skipped"]] == [("Internet", date(2026, 12, 10))]
    assert d["to_come"] == before["to_come"] - 90
    assert d["bills_total"] == before["bills_total"] - 90
    assert d["skipped_total"] == 90


def test_only_that_one_payment_is_skipped(session):
    net, gym = _setup(session)
    session.add(BillSkip(bill_id=gym.id, due_date=date(2026, 12, 11)))
    session.commit()
    rows = bill_schedule(session, date(2026, 12, 1), date(2027, 1, 1), TODAY)
    gyms = {e["due"]: e["status"] for e in rows if e["bill"].id == gym.id}
    assert gyms == {date(2026, 12, 4): "missed", date(2026, 12, 11): "skipped",
                    date(2026, 12, 18): "due", date(2026, 12, 25): "due"}


def test_a_payment_that_comes_anyway_still_counts_as_paid(session):
    net, _ = _setup(session)
    session.add(BillSkip(bill_id=net.id, due_date=date(2026, 12, 10)))
    session.add(Transaction(id="p", account_id="acc", date=date(2026, 12, 10), description="ISP", amount=-90,
                            bill_id=net.id, bill_due_date=date(2026, 12, 10)))
    session.commit()
    e = next(e for e in bill_schedule(session, date(2026, 12, 1), date(2027, 1, 1), TODAY) if e["bill"].id == net.id)
    assert e["status"] == "paid"
    assert build_dashboard(session, TODAY)["skipped"] == []


def test_a_skipped_missed_date_is_no_longer_overdue(session):
    _, gym = _setup(session)
    overdue = lambda: [u["due"] for u in build_dashboard(session, TODAY)["upcoming"] if u["overdue"]]  # noqa: E731
    assert date(2026, 12, 4) in overdue()
    session.add(BillSkip(bill_id=gym.id, due_date=date(2026, 12, 4)))
    session.commit()
    assert date(2026, 12, 4) not in overdue() and date(2026, 11, 27) in overdue()


def test_forecast_calendar_and_limits_leave_it_out(session):
    net, _ = _setup(session)
    jan = date(2027, 1, 11)  # next pay, 15 Dec to 14 Jan
    before = forecast_pay(session, TODAY, 1)
    session.add(BillSkip(bill_id=net.id, due_date=jan))
    session.commit()
    f = forecast_pay(session, TODAY, 1)
    assert f["bills_total"] == before["bills_total"] - 90
    assert [k["due"] for k in f["skipped"]] == [jan]
    assert f["spending"] == before["spending"] + 90

    cal = build_calendar(session, TODAY, "month", offset=1)
    day = next(x for w in cal["weeks"] for x in w["days"] if x["date"] == jan)
    assert [e["status"] for e in day["bills"]] == ["skipped"] and day["total"] == 0
    assert cal["counts"]["skipped"] == 1 and cal["totals"]["skipped"] == 90
    assert all(r["bill"].id != net.id for r in cal["bills"])

    ctx = Ctx(session, TODAY)
    assert sum(bills_due_by_category(ctx, 1).values()) == before["bills_total"] - 90


def test_skip_and_undo_from_the_bill_page(client):
    pid = _household(client, "bill-skipper")
    with Session(engine_for(pid)) as s:
        bill = Bill(name="Swimming", amount=96, frequency="monthly", anchor_date=today(), match_pattern="SWIM")
        s.add(bill)
        s.commit()
        bid = bill.id
        due = occurrences(bill, today() + timedelta(days=1), today() + timedelta(days=100))[1]
    r = client.post(f"/bills/{bid}/skip", data={"due": due.isoformat(), "next": "/#bills"}, headers=HEADERS,
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/#bills"
    with Session(engine_for(pid)) as s:
        assert skipped_dates(s, bid) == {(bid, due)}
    page = client.get(f"/bills/{bid}").text
    assert "Undo skip" in page and "Skipped, nothing expected this time" in page
    assert 'data-confirm="Skip Swimming due' in page  # skipping asks first; undoing doesn't
    # a date that isn't one of the bill's due dates is ignored
    client.post(f"/bills/{bid}/skip", data={"due": (due + timedelta(days=1)).isoformat()}, headers=HEADERS)
    client.post(f"/bills/{bid}/skip", data={"due": due.isoformat(), "undo": "1"}, headers=HEADERS)
    with Session(engine_for(pid)) as s:
        assert skipped_dates(s, bid) == set()


def test_moving_or_deleting_the_bill_drops_its_skips(client):
    pid = _household(client, "bill-skip-mover")
    with Session(engine_for(pid)) as s:
        bill = Bill(name="Power", amount=200, frequency="monthly", anchor_date=date(2030, 1, 7), match_pattern="POWER")
        s.add(bill)
        s.commit()
        bid = bill.id
    client.post(f"/bills/{bid}/skip", data={"due": "2030-02-07"}, headers=HEADERS)
    client.post(f"/bills/{bid}", headers=HEADERS, data={
        "name": "Power", "amount": "200", "frequency": "monthly", "anchor_date": "2030-01-20",
        "match_pattern": "POWER", "tolerance_pct": "10", "window_days": "4", "active": "true"})
    with Session(engine_for(pid)) as s:
        assert skipped_dates(s, bid) == set()  # 7 Feb isn't a due date any more
    client.post(f"/bills/{bid}/skip", data={"due": "2030-02-20"}, headers=HEADERS)
    with Session(engine_for(pid)) as s:
        assert skipped_dates(s, bid) == {(bid, date(2030, 2, 20))}
    client.post(f"/bills/{bid}/delete", headers=HEADERS)
    with Session(engine_for(pid)) as s:
        assert skipped_dates(s, bid) == set()
