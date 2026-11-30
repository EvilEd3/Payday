"""The pay card counts the weekends left before payday, next to the days."""
from datetime import date

from app.forecast import weekends_left


def test_counts_whole_weekends_before_payday():
    # Mon 30 Nov 2026 to payday Mon 14 Dec: weekends of 5-6 and 12-13 Dec
    assert weekends_left(date(2026, 11, 30), date(2026, 12, 14)) == (2, 4)


def test_today_sunday_counts_as_a_part_weekend():
    # Sun 29 Nov to Fri 4 Dec: just today
    assert weekends_left(date(2026, 11, 29), date(2026, 12, 4)) == (1, 1)


def test_saturday_payday_leaves_that_weekend_out():
    # Mon 30 Nov to payday Sat 5 Dec: pay is in for the weekend
    assert weekends_left(date(2026, 11, 30), date(2026, 12, 5)) == (0, 0)


def test_sunday_after_saturday_today_counts_once():
    # Sat 28 Nov to payday Sun 29 Nov: only Saturday is before payday
    assert weekends_left(date(2026, 11, 28), date(2026, 11, 29)) == (1, 1)


def test_overview_shows_weekends_and_header_sync_button(client):
    from datetime import datetime, timezone

    from sqlmodel import Session, select

    from app import auth
    from app.db import Account, engine_for, site_engine
    from test_security import _signed_in, _user
    user = _user(client, "weekender")
    with Session(site_engine) as s:
        pid = s.exec(select(auth.Membership).where(auth.Membership.user_id == user.id)).first().profile_id
    with Session(engine_for(pid)) as s:
        s.add(Account(id="wk-everyday", name="Everyday", type="CHECKING", balance_current=500,
                      updated_at=datetime.now(timezone.utc)))
        s.commit()
    _signed_in(client, user)
    try:
        html = client.get("/").text
    finally:  # the profile is shared with other tests that expect a new household
        with Session(engine_for(pid)) as s:
            s.delete(s.get(Account, "wk-everyday"))
            s.commit()
    assert 'class="pc-wknd"' in html and ("weekend" in html or "No weekends" in html)
    assert "data-sync-head" in html and 'action="/sync"' in html
    assert 'id="sync-pop"' in html and '<span class="lbl">Sync</span>' in html  # labelled, with a details window
    side = html[html.index('<nav class="side"'):html.index("</nav>")]
    assert side.index('href="/summary"') < side.index('href="/transactions"')  # Summary leads Spending

