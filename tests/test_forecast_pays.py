"""Forecast pays: stepping past this pay on the Overview, pay changes, and one-off pay amounts."""
import json
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlmodel import Session, select

from app import auth
from app.db import Account, Bill, Category, Event, Goal, Transaction, engine_for, set_setting, site_engine
from app.forecast import (build_forecast, expected_pay, forecast_pay, max_forecast_offset, pay_changes, pay_overrides,
                          usual_pay)
from test_security import _signed_in, _user

TODAY = date(2026, 11, 30)  # monthly pay on the 15th: this pay runs 15 Nov to 14 Dec


def _household(session, pays=(5000, 5200, 4800)):
    session.add(Account(id="acc", name="Everyday", type="CHECKING", balance_current=1000, balance_available=1000))
    income = session.exec(select(Category).where(Category.name == "Income")).first()
    for n, amount in enumerate(pays):  # paid on the 15th of Oct, Sep, Aug ...
        d = date(2026, 10 - n, 15)
        session.add(Transaction(id=f"pay{n}", account_id="acc", date=d, description="SALARY", amount=amount,
                                category_id=income.id))
    session.commit()


def test_usual_pay_is_the_middle_of_the_last_three_pays(session):
    _household(session, pays=(5000, 5200, 4800, 9999))  # the 4th one back is too old to count
    assert usual_pay(session, TODAY) == (pytest.approx(5000), 3)


def test_usual_pay_with_two_pays_is_their_average(session):
    _household(session, pays=(5000, 4000))
    assert usual_pay(session, TODAY) == (pytest.approx(4500), 2)


def test_one_off_beats_a_pay_change_which_beats_the_usual_pay():
    changes = [{"from": date(2027, 4, 1), "amount": 5400.0}]
    over = {date(2027, 5, 15): 7000.0}
    assert expected_pay(date(2027, 3, 15), 5000, changes, over) == (5000, "usual")
    assert expected_pay(date(2027, 4, 15), 5000, changes, over) == (5400, "change")
    assert expected_pay(date(2027, 5, 15), 5000, changes, over) == (7000, "override")


def test_a_forecast_pay_takes_off_bills_goals_and_events(session):
    _household(session)
    session.add(Bill(name="Rent", amount=2000, frequency="monthly", anchor_date=date(2026, 1, 20), match_pattern="RENT"))
    session.add(Bill(name="Rates", amount=900, frequency="yearly", anchor_date=date(2026, 2, 20), match_pattern="RATES"))
    # $1,200 to go over this pay and the next 5 (to 15 May): $200 a pay
    session.add(Goal(name="Heat pump", target=1200, target_date=date(2027, 5, 10), budget_it=True, created=TODAY))
    session.add(Event(name="Birthday", date=date(2027, 1, 20), budget=300, spread=True, created=TODAY))  # 3 pays
    session.add(Event(name="Party", date=date(2027, 1, 20), budget=500, spread=False, created=TODAY))  # all now
    session.commit()
    jan = forecast_pay(session, TODAY, 1)  # 15 Dec to 14 Jan
    assert (jan["start"], jan["payday"]) == (date(2026, 12, 15), date(2027, 1, 15))
    assert jan["income"] == pytest.approx(5000) and jan["income_source"] == "usual"
    assert [b["bill"].name for b in jan["bills"]] == ["Rent"] and jan["bills_total"] == pytest.approx(2000)
    assert jan["goals_total"] == pytest.approx(200)
    assert [e["event"].name for e in jan["events"]] == ["Birthday"] and jan["events_total"] == pytest.approx(100)
    assert jan["spending"] == pytest.approx(5000 - 2000 - 200 - 100)
    feb = forecast_pay(session, TODAY, 3)  # 15 Feb to 14 Mar: rates are due, the birthday has been
    assert feb["bills_total"] == pytest.approx(2900) and feb["events_total"] == 0
    assert feb["spending"] == pytest.approx(5000 - 2900 - 200)
    # every day's share adds back up to the spending money
    days = [feb["start"] + timedelta(n) for n in range(feb["days"])]
    total = sum(feb["weekend_rate"] if d.weekday() >= 5 else feb["weekday_rate"] for d in days)
    assert total == pytest.approx(feb["spending"])


def test_a_pay_change_applies_from_its_date_and_a_one_off_to_its_pay_only(session):
    _household(session)
    set_setting(session, "pay_changes", json.dumps([{"from": "2027-02-01", "amount": 5500}]))
    set_setting(session, "pay_overrides", json.dumps({"2027-01-15": 8000}))
    got = [(p["income"], p["income_source"]) for p in (forecast_pay(session, TODAY, k) for k in (1, 2, 3, 4))]
    assert got == [(5000, "usual"), (8000, "override"), (5500, "change"), (5500, "change")]


def test_forecasts_reach_a_year_ahead_and_the_strip_shows_the_tightest(session):
    _household(session)
    session.add(Bill(name="Rates", amount=900, frequency="yearly", anchor_date=date(2026, 2, 20), match_pattern="RATES"))
    session.commit()
    assert max_forecast_offset(session, TODAY) == 12
    d = build_forecast(session, TODAY, 99)
    assert d["offset"] == 12  # past the end goes to the last one
    d = build_forecast(session, TODAY, 1)
    assert [p["offset"] for p in d["strip"]] == [1, 2, 3, 4, 5, 6]
    assert d["low_offset"] == 3  # February, with the rates


def test_a_short_forecast_pay_says_so(session):
    _household(session, pays=(1000, 1000, 1000))
    session.add(Bill(name="Rent", amount=2000, frequency="monthly", anchor_date=date(2026, 1, 20), match_pattern="RENT"))
    session.commit()
    f = forecast_pay(session, TODAY, 1)
    assert f["spending"] == pytest.approx(-1000) and f["weekday_rate"] == 0


# ---------- the pages ----------
@pytest.fixture
def household(client):
    user = _user(client, "forecaster")
    with Session(site_engine) as s:
        pid = s.exec(select(auth.Membership).where(auth.Membership.user_id == user.id)).first().profile_id
    today = date.today()
    with Session(engine_for(pid)) as s:
        income = s.exec(select(Category).where(Category.name == "Income")).first()
        s.add(Account(id="fc-everyday", name="Everyday", type="CHECKING", balance_current=3000, balance_available=3000,
                      updated_at=datetime.now(timezone.utc)))
        for n in range(4):
            s.add(Transaction(id=f"fc-pay{n}", account_id="fc-everyday", date=today - timedelta(days=30 * n),
                              description="SALARY", amount=5000, category_id=income.id))
        s.add(Bill(name="FC Rent", amount=1500, frequency="weekly", anchor_date=today, match_pattern="FCRENT"))
        s.commit()
    _signed_in(client, user)
    yield pid
    with Session(engine_for(pid)) as s:
        for n in range(4):
            s.delete(s.get(Transaction, f"fc-pay{n}"))
        s.delete(s.get(Account, "fc-everyday"))
        for b in s.exec(select(Bill).where(Bill.name == "FC Rent")):
            s.delete(b)
        set_setting(s, "pay_changes", "[]")
        set_setting(s, "pay_overrides", "{}")
        s.commit()


def test_the_overview_steps_forward_into_a_forecast(client, household):
    now = client.get("/").text
    assert 'href="/?offset=1"' in now and 'aria-label="Forecast the next pay"' in now
    nxt = now.split('aria-label="Forecast the next pay"')[1].split(">")[0]
    assert "aria-disabled" not in nxt
    page = client.get("/?offset=1").text
    assert "paycard ahead" in page and "Forecast" in page and "This pay, forecast" in page
    assert "FC Rent" in page and "Change this" in page and 'href="/"' in page


def test_change_this_pay_then_put_it_back(client, household):
    with Session(engine_for(household)) as s:
        start = build_forecast(s, date.today(), 2)["start"]
    r = client.post("/forecast/pay", data={"start": start.isoformat(), "amount": "$7,250", "offset": "2"},
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/?offset=2")
    with Session(engine_for(household)) as s:
        assert pay_overrides(s) == {start: 7250.0}
    page = client.get("/?offset=2").text
    assert "Changed pay" in page and "$7,250.00" in page
    client.post("/forecast/pay", data={"start": start.isoformat(), "amount": "", "offset": "2"})
    with Session(engine_for(household)) as s:
        assert pay_overrides(s) == {}


def test_pay_changes_in_settings(client, household):
    when = (date.today() + timedelta(days=60)).isoformat()
    r = client.post("/settings/pay-change", data={"start": when, "amount": "5600"}, follow_redirects=False)
    assert r.status_code == 303 and "msg=change" in r.headers["location"]
    page = client.get("/settings?tab=pay").text
    assert "Pay changes" in page and "5,600.00</span> a pay" in page
    assert client.post("/settings/pay-change", data={"start": "soon", "amount": "1"},
                       follow_redirects=False).headers["location"].endswith("msg=change-bad")
    client.post("/settings/pay-change/remove", data={"start": when})
    with Session(engine_for(household)) as s:
        assert pay_changes(s) == []
