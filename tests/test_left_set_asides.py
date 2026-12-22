"""What's left: goals and events held back, bills still owed after payday, early paydays, merges and short payees."""
from datetime import date, timedelta

import pytest
from sqlmodel import Session, select

from app.categorise import get_or_create_category, learn
from app.db import (Account, Bill, BillSkip, Event, EventLink, Goal, Split, Transaction, engine_for)
from app.forecast import build_dashboard
from app.main import today
from app.periods import Cycle, pay_period
from app.splits import merge_category
from test_bill_start import HEADERS, _household

TODAY = date(2026, 12, 16)  # pay period 15 Dec to 14 Jan


def _home(s):
    s.add(Account(id="day", name="Everyday", type="CHECKING", balance_current=3000))
    s.add(Account(id="sav", name="Savings", type="SAVINGS", balance_current=0, in_budget=False, count_spending=False))
    income = get_or_create_category(s, "Income", "income")
    for m in (10, 11, 12):
        s.add(Transaction(id=f"pay{m}", account_id="day", date=date(2026, m, 15), description="PAY", amount=4000,
                          category_id=income.id))
    s.commit()


def _left(s, on=TODAY):
    return round(build_dashboard(s, on)["budget_left"], 2)


def _move(s, id, amount, to="sav"):
    """Money from Everyday to savings."""
    transfer = get_or_create_category(s, "Transfer", "transfer").id
    s.add(Transaction(id=id, account_id="day", date=TODAY, description="TFR", amount=-amount, category_id=transfer))
    s.add(Transaction(id=id + "in", account_id=to, date=TODAY, description="TFR", amount=amount, category_id=transfer))
    s.get(Account, "day").balance_current -= amount
    s.get(Account, to).balance_current += amount
    s.commit()


def test_left_does_not_change_when_a_goals_share_is_moved_to_savings(session):
    _home(session)
    session.add(Goal(name="Trip", target=600, target_date=date(2027, 2, 10), budget_it=True, account_id="sav", created=TODAY))
    session.commit()  # two pays: $300 each
    assert _left(session) == 2700
    _move(session, "part", 100)
    assert _left(session) == 2700
    _move(session, "rest", 200)
    d = build_dashboard(session, TODAY)
    assert (round(d["budget_left"], 2), round(d["goals_total"], 2), d["goals_left"]) == (2700, 300, 0)
    _move(session, "more", 50)  # beyond this pay's share it's simply gone from what you can spend
    assert _left(session) < 2700


def test_two_goals_in_one_savings_account_do_not_both_claim_the_money(session):
    _home(session)
    for name in ("Trip", "Car"):
        session.add(Goal(name=name, target=100000, target_date=date(2027, 1, 10), budget_it=True, account_id="sav",
                         created=TODAY))
    session.commit()
    _move(session, "m", 200)
    assert build_dashboard(session, TODAY)["goals_left"] == 200000 - 200


def test_a_goal_saved_in_a_counted_account_stays_held_back(session):
    _home(session)
    session.get(Account, "sav").in_budget = True
    session.add(Goal(name="Trip", target=300, target_date=date(2027, 1, 10), budget_it=True, account_id="sav", created=TODAY))
    session.commit()
    assert _left(session) == 2700
    _move(session, "m", 100)
    assert _left(session) == 2700


def test_goals_not_budgeted_or_past_their_date_hold_nothing_back(session):
    _home(session)
    session.add(Goal(name="Maybe", target=600, target_date=date(2027, 2, 10), created=TODAY))
    session.add(Goal(name="Late", target=900, target_date=date(2026, 12, 1), budget_it=True, created=TODAY))
    session.commit()
    assert _left(session) == 3000


def test_events_hold_back_what_is_not_spent_until_their_date(session):
    _home(session)
    session.add(Event(name="Christmas", date=date(2026, 12, 25), budget=500))
    session.commit()
    assert _left(session) == 2500
    session.add(Transaction(id="toys", account_id="day", date=TODAY, description="TOYS", amount=-200))
    session.get(Account, "day").balance_current -= 200
    session.add(EventLink(txn_id="toys", event_id=1, amount=200))
    session.commit()
    assert _left(session) == 2500  # it came out of what was set aside
    assert _left(session, date(2026, 12, 26)) == 2800  # over: the rest is yours again


def test_an_unpaid_bill_is_still_to_come_after_payday(session):
    _home(session)
    session.add(Bill(name="Power", amount=200, frequency="monthly", anchor_date=date(2026, 12, 14), match_pattern="POWER"))
    session.commit()
    d = build_dashboard(session, TODAY)
    assert [(u["due"], u["overdue"]) for u in d["upcoming"]] == [(date(2026, 12, 14), True), (date(2027, 1, 14), False)]
    assert d["budget_left"] == 2600
    session.add(BillSkip(bill_id=1, due_date=date(2026, 12, 14)))
    session.commit()
    assert _left(session) == 2800


def test_a_weekly_bill_paid_since_is_not_owed_for_earlier_weeks(session):
    _home(session)
    session.add(Bill(name="Gym", amount=20, frequency="weekly", anchor_date=date(2026, 12, 15), match_pattern="GYM"))
    session.commit()

    def early():
        return [u["due"] for u in build_dashboard(session, TODAY)["upcoming"] if u["due"] < date(2026, 12, 15)]
    assert early() == [date(2026, 12, 8)]  # only the latest, not every week of the last pay
    session.add(Transaction(id="gym", account_id="day", date=date(2026, 12, 15), description="GYM", amount=-20, bill_id=1,
                            bill_due_date=date(2026, 12, 15)))
    session.commit()
    assert early() == []


@pytest.mark.parametrize("adjust", ["previous_business_day", "next_business_day", "none"])
def test_every_day_falls_inside_its_own_pay_period(adjust):
    for day in range(1, 32):
        for n in range(800):
            d = date(2026, 1, 1) + timedelta(n)
            start, end = pay_period(d, Cycle("monthly", day, None, adjust))
            assert start <= d < end, (day, d)


def test_a_bill_paid_with_a_different_amount_is_not_carried_over(session):
    _home(session)
    session.add(Bill(name="Power", amount=200, frequency="monthly", anchor_date=date(2026, 12, 9), match_pattern="POWER"))
    session.add(Transaction(id="pow", account_id="day", date=date(2026, 12, 10), description="POWER CO", amount=-260))
    session.commit()
    assert [u["due"] for u in build_dashboard(session, TODAY)["upcoming"]] == [date(2027, 1, 11)]


def test_merging_a_category_takes_its_split_parts_along(session):
    a, b, c = (get_or_create_category(session, n).id for n in ("Food", "Home", "Groceries"))
    for id, cats in (("one", (a, b)), ("two", (a, c)), ("three", (a, b, c))):
        session.add(Transaction(id=id, account_id="x", date=TODAY, description="SHOP", amount=-10.0 * len(cats), category_id=b))
        for cid in cats:
            session.add(Split(txn_id=id, amount=-10, category_id=cid))
    session.commit()
    merge_category(session, a, c)
    session.commit()
    got = {}
    for p in session.exec(select(Split)):
        got.setdefault(p.txn_id, {})[p.category_id] = p.amount
    assert got == {"one": {c: -10, b: -10}, "three": {c: -20, b: -10}}  # "two" is all one category now


def test_a_short_learned_payee_only_matches_whole_words(session):
    fuel = get_or_create_category(session, "Fuel")
    for id, desc, merchant in (("z", "FUEL STOP", "Z"), ("z2", "Z QUEEN ST", ""), ("p", "PIZZA HUT", ""), ("v", "VAN ZYL", "")):
        session.add(Transaction(id=id, account_id="x", date=TODAY, description=desc, merchant=merchant, amount=-10))
    session.commit()
    learn(session, session.get(Transaction, "z"), fuel.id)
    assert {t.id for t in session.exec(select(Transaction).where(Transaction.category_id == fuel.id))} == {"z", "z2"}
    session.add(Transaction(id="b", account_id="x", date=TODAY, description="BURGERFUEL", merchant="Burger", amount=-10))
    session.add(Transaction(id="b2", account_id="x", date=TODAY, description="BURGERFUEL DOMINION RD", amount=-10))
    session.commit()
    learn(session, session.get(Transaction, "b"), fuel.id)
    assert session.get(Transaction, "b2").category_id == fuel.id  # longer names still match anywhere


def test_pages_with_set_asides_a_closed_account_and_goal_money(client):
    pid = _household(client, "set-asides")
    now = today()
    with Session(engine_for(pid)) as s:
        income = get_or_create_category(s, "Income", "income")
        s.add(Account(id="la-day", name="Everyday", type="CHECKING", balance_current=3000))
        s.add(Account(id="la-old", name="Closed", type="CHECKING", balance_current=777, bank_status="GONE"))
        s.add(Transaction(id="la-pay", account_id="la-day", date=now, description="PAY", amount=4000, category_id=income.id))
        g = Goal(name="Trip", target=100, target_date=now + timedelta(1), budget_it=True, created=now)
        s.add(g)
        s.commit()
        gid = g.id
    try:
        html = client.get("/").text
        assert "set aside for goals" in html and "Goals, still to put aside" in html
        assert "no longer listed by Akahu, not counted" in html
        for url in ("/accounts", "/accounts/la-old", "/settings?tab=accounts", "/goals", "/networth", "/summary"):
            assert client.get(url).status_code == 200
        client.post(f"/goals/{gid}/add", data={"amount": "40"}, headers=HEADERS)
        with Session(engine_for(pid)) as s:
            d = build_dashboard(s, now)
            st = next(x for x in d["goals"] if x["goal"].id == gid)
            assert st["pay_added"] == 40 and round(st["pay_left"] + 40, 2) == round(st["pay_share"], 2)
    finally:
        with Session(engine_for(pid)) as s:
            for model, id in ((Transaction, "la-pay"), (Account, "la-day"), (Account, "la-old"), (Goal, gid)):
                s.delete(s.get(model, id))
            s.commit()
