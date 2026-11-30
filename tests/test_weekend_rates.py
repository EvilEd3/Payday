"""The pay card's weekday and weekend amounts, and what this week gets."""
from datetime import date, timedelta

import pytest

from app.db import Account, Category, Transaction
from app.forecast import build_dashboard, day_rates, weekend_weight


def test_even_weight_shares_left_evenly_and_splits_the_week_at_sunday():
    # Mon 30 Nov 2026, payday Thu 10 Dec: this week is Mon to Sun, then Mon 7 to Wed 9
    r = day_rates(1000.0, date(2026, 11, 30), date(2026, 12, 10), 1.0)
    assert r["weekday_rate"] == pytest.approx(100) and r["weekend_rate"] == pytest.approx(100)
    assert r["week_amount"] == pytest.approx(700) and r["week_end"] == date(2026, 12, 6)
    assert not r["week_to_payday"]
    assert r["stretch_amount"] == pytest.approx(300)
    assert (r["stretch_start"], r["stretch_end"]) == (date(2026, 12, 7), date(2026, 12, 9))


def test_weekends_get_their_weight_and_everything_still_adds_up():
    r = day_rates(1000.0, date(2026, 11, 30), date(2026, 12, 10), 1.5)
    # 8 weekdays + 2 weekend days at 1.5 = 11 shares
    assert r["weekday_rate"] == pytest.approx(1000 / 11)
    assert r["weekend_rate"] == pytest.approx(1500 / 11)
    assert r["week_amount"] + r["stretch_amount"] == pytest.approx(1000)
    assert r["week_amount"] == pytest.approx(8000 / 11)


def test_mid_week_counts_from_today_and_stops_before_a_payday_in_the_same_week():
    # Wed 2 Dec, payday Sat 5 Dec: the week is Wed to Fri and is everything that's left
    r = day_rates(300.0, date(2026, 12, 2), date(2026, 12, 5), 2.0)
    assert r["week_to_payday"] and r["week_end"] == date(2026, 12, 4)
    assert r["week_amount"] == pytest.approx(300) and r["stretch_amount"] is None


def test_long_way_to_payday_has_no_last_stretch_sentence():
    # Mon 30 Nov to payday Mon 21 Dec: after this week there are 14 days, more than a week
    r = day_rates(2100.0, date(2026, 11, 30), date(2026, 12, 21), 1.0)
    assert r["week_amount"] == pytest.approx(700) and r["stretch_amount"] is None


def _spend(session, cat, start, days, weekday, weekend):
    for n in range(days):
        d = start + timedelta(n)
        session.add(Transaction(id=f"t{n}", account_id="acc", date=d, description="SHOP",
                                amount=-(weekend if d.weekday() >= 5 else weekday), category_id=cat.id))


def _setup(session):
    session.add(Account(id="acc", name="Everyday", type="CHECKING", balance_current=0))
    cat = Category(name="Groceries", kind="expense")
    session.add(cat)
    session.flush()
    return cat


def test_weight_comes_from_weekend_spending_against_weekdays(session):
    today = date(2026, 11, 30)
    cat = _setup(session)
    _spend(session, cat, today - timedelta(days=56), 56, 40, 60)
    session.commit()
    acc = {"acc": session.get(Account, "acc")}
    assert weekend_weight(session, today, acc, lambda t: "expense") == pytest.approx(1.5)


def test_small_differences_and_short_history_keep_days_even(session):
    today = date(2026, 11, 30)
    cat = _setup(session)
    _spend(session, cat, today - timedelta(days=56), 56, 50, 52)
    session.commit()
    acc = {"acc": session.get(Account, "acc")}
    assert weekend_weight(session, today, acc, lambda t: "expense") == 1.0
    assert weekend_weight(session, today - timedelta(days=40), acc, lambda t: "expense") == 1.0  # 16 days


def test_weight_is_capped(session):
    today = date(2026, 11, 30)
    cat = _setup(session)
    _spend(session, cat, today - timedelta(days=56), 56, 10, 90)
    session.commit()
    acc = {"acc": session.get(Account, "acc")}
    assert weekend_weight(session, today, acc, lambda t: "expense") == 2.5


def test_dashboard_carries_the_rates(session):
    d = build_dashboard(session, date(2026, 11, 30))
    for k in ("weekend_weight", "weekday_rate", "weekend_rate", "week_amount", "week_end", "week_to_payday"):
        assert k in d


# ---------- the day rate setting ----------
def test_day_rate_is_flat_unless_chosen(session):
    from app.db import set_setting
    from app.forecast import day_rate_mode, day_rate_weight
    today = date(2026, 11, 30)
    cat = _setup(session)
    _spend(session, cat, today - timedelta(days=56), 56, 40, 60)
    session.commit()
    acc = {"acc": session.get(Account, "acc")}
    kind = lambda t: "expense"  # noqa: E731
    assert day_rate_mode(session) == "flat" and day_rate_weight(session, today, acc, kind) == 1.0
    set_setting(session, "day_rate", "spending")
    assert day_rate_weight(session, today, acc, kind) == pytest.approx(1.5)
    set_setting(session, "day_rate", "1.25")
    assert day_rate_weight(session, today, acc, kind) == 1.25
    set_setting(session, "day_rate", "nonsense")
    assert day_rate_mode(session) == "flat"


def test_dashboard_and_forecast_use_the_setting(session):
    from app.db import set_setting
    from app.forecast import build_forecast
    today = date(2026, 11, 30)
    assert build_dashboard(session, today)["weekend_weight"] == 1.0
    set_setting(session, "day_rate", "1.5")
    d = build_dashboard(session, today)
    assert d["weekend_weight"] == 1.5 and d["day_rate"] == "1.5"
    f = build_forecast(session, today, 1)
    assert f["weekend_weight"] == 1.5 and f["day_rate"] == "1.5"


def test_previews_cover_every_choice(session):
    from app.forecast import DAY_RATES, day_rate_previews
    assert [p["mode"] for p in day_rate_previews(session, date(2026, 11, 30))] == list(DAY_RATES)


def test_settings_page_shows_and_saves_the_day_rate(client):
    from sqlmodel import Session, select

    from app import auth
    from app.db import engine_for, get_setting, site_engine
    from test_security import _signed_in, _user
    user = _user(client, "dayrater")
    _signed_in(client, user)
    html = client.get("/settings?tab=pay").text
    assert 'id="day-rate"' in html and 'value="flat" checked' in html
    with Session(site_engine) as s:
        pid = s.exec(select(auth.Membership).where(auth.Membership.user_id == user.id)).first().profile_id
    try:
        r = client.post("/settings/day-rate", data={"day_rate": "1.25"}, follow_redirects=False)
        assert r.status_code in (302, 303)
        with Session(engine_for(pid)) as s:
            assert get_setting(s, "day_rate") == "1.25"
        client.post("/settings/day-rate", data={"day_rate": "x"}, follow_redirects=False)
        with Session(engine_for(pid)) as s:
            assert get_setting(s, "day_rate") == "flat"
    finally:
        with Session(engine_for(pid)) as s:
            from app.db import set_setting
            set_setting(s, "day_rate", "flat")
