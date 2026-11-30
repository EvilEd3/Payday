"""The pay card's bar and key must add up to the pay: goals set aside each pay were taken off "Left" without showing."""
from datetime import date, datetime, timedelta, timezone

from sqlmodel import Session, select

from app import auth
from app.db import Account, Category, Goal, Transaction, engine_for, site_engine
from app.forecast import build_dashboard

TODAY = date(2026, 11, 29)  # pay period 15 Nov to 14 Dec (payday the 15th)


def _household(s, today):
    s.add(Account(id="pg-everyday", name="Everyday", type="CHECKING", balance_current=3000, balance_available=3000,
                  updated_at=datetime.now(timezone.utc)))
    income = s.exec(select(Category).where(Category.name == "Income")).first()
    s.add(Transaction(id="pg-pay", account_id="pg-everyday", date=today, description="SALARY", amount=5000,
                      category_id=income.id))
    s.add(Transaction(id="pg-shop", account_id="pg-everyday", date=today, description="SHOP", amount=-200))
    s.add(Goal(name="Holiday", target=2000, target_date=today + timedelta(days=365), budget_it=True, created=today))
    s.commit()


def test_left_is_what_remains_after_goals_too(session):
    _household(session, TODAY)
    d = build_dashboard(session, TODAY)
    assert d["goals_total"] > 0
    # every part of the pay card adds back up to the pay
    parts = d["bills_total"] + d["goals_total"] + d["events_total"] + d["day_to_day"] + d["plan_left"]
    assert round(parts, 2) == round(d["income"], 2)


def test_overview_shows_goals_in_the_pay_card(client):
    from test_security import _signed_in, _user
    user = _user(client, "goal-saver")
    with Session(site_engine) as s:
        pid = s.exec(select(auth.Membership).where(auth.Membership.user_id == user.id)).first().profile_id
    with Session(engine_for(pid)) as s:
        _household(s, date.today())
    _signed_in(client, user)
    try:
        html = client.get("/").text
    finally:  # the profile is shared with other tests that expect a new household
        with Session(engine_for(pid)) as s:
            for t in ("pg-pay", "pg-shop"):
                s.delete(s.get(Transaction, t))
            s.delete(s.get(Account, "pg-everyday"))
            for g in s.exec(select(Goal)):
                s.delete(g)
            s.commit()
    key = html.split('<dl class="paykey', 1)[1].split("</dl>", 1)[0]
    assert '<i class="pb-goal"></i>Goals' in key
    assert 'class="pb-goal"' in html.split('class="paybar"', 1)[1].split("</div>", 1)[0]


def test_left_is_counted_balances_less_bills_to_come(session):
    """Edward's report: Left showed $287.14 when his counted accounts ($793.04) less bills to come ($294.97) were
    $498.07. Left now goes by the balances, including a credit card's debt, and leaves out accounts that don't count."""
    from app.db import Bill
    session.add(Account(id="cc", name="Visa", type="CREDIT CARD", balance_current=-1176.54, balance_available=-1176.54))
    session.add(Account(id="evd", name="Everyday", type="CHECKING", balance_current=1969.58, balance_available=1969.58))
    session.add(Account(id="sav", name="Savings", type="SAVINGS", balance_current=11853.26,
                        balance_available=11853.26, in_budget=False, count_spending=False))
    income = session.exec(select(Category).where(Category.name == "Income")).first()
    session.add(Transaction(id="pay", account_id="evd", date=date(2026, 11, 15), description="SALARY", amount=17000,
                            category_id=income.id))
    session.add(Bill(name="Watercare", amount=294.97, frequency="monthly", anchor_date=date(2026, 12, 7),
                     match_pattern="WATERCARE"))
    session.commit()
    d = build_dashboard(session, TODAY)
    assert round(d["to_come"], 2) == 294.97
    assert round(d["budget_left"], 2) == 498.07
    assert round(d["budget_per_day"], 2) == round(498.07 / d["days_left"], 2)
    # a finished pay has no balance to go by, so it keeps the plan's figure
    past = build_dashboard(session, TODAY, -1)
    assert past["budget_left"] == past["plan_left"]
