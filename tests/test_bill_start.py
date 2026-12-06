"""A new bill starts on the date you give it: nothing is expected, or shown as missed, before then.
Also: the Overview's pay card turns red when the day rate drops below zero."""
from datetime import date, datetime, timezone

from sqlmodel import Session, select

from app import auth
from app.bills import occurrences
from app.billcal import build_calendar
from app.db import Account, Bill, Category, Transaction, engine_for, site_engine
from app.forecast import build_dashboard
from test_security import _signed_in, _user

TODAY = date(2026, 12, 7)  # a Monday, in the pay period 15 Nov to 14 Dec (payday the 15th)
HEADERS = {"Origin": "http://testserver", "Sec-Fetch-Site": "same-origin"}


def _gym(starts_on=None):
    return Bill(name="Gym", amount=20, frequency="weekly", anchor_date=date(2026, 12, 11), match_pattern="GYM",
                starts_on=starts_on)


def test_a_new_bill_has_no_due_dates_before_it_starts():
    running, new = _gym(), _gym(date(2026, 12, 11))
    span = (date(2026, 11, 1), date(2027, 1, 1))
    assert occurrences(running, *span)[0] == date(2026, 11, 6)  # weekly from any one date, both ways
    assert occurrences(new, *span) == [date(2026, 12, 11), date(2026, 12, 18), date(2026, 12, 25)]
    assert occurrences(new, date(2026, 11, 1), date(2026, 12, 11)) == []


def test_overview_and_calendar_leave_out_dates_before_the_start(session):
    session.add(Account(id="acc", name="Everyday", type="CHECKING", balance_current=3000, balance_available=3000))
    session.add(Transaction(id="first", account_id="acc", date=date(2026, 9, 1), description="START", amount=-1))
    session.add(_gym(date(2026, 12, 11)))
    session.commit()
    d = build_dashboard(session, TODAY)
    assert [u["due"] for u in d["upcoming"]] == [date(2026, 12, 11)]  # not 13 Nov ... 4 Dec as missed
    assert not any(u["overdue"] for u in d["upcoming"])
    cal = build_calendar(session, TODAY, "month")
    assert [e["due"] for e in cal["entries"]] == [date(2026, 12, 11), date(2026, 12, 18), date(2026, 12, 25)]


def _household(client, name):
    user = _user(client, name)
    with Session(site_engine) as s:
        pid = s.exec(select(auth.Membership).where(auth.Membership.user_id == user.id)).first().profile_id
    _signed_in(client, user)
    return pid


def _bill_form(history, **extra):
    data = {"name": "Netflix", "amount": "25", "frequency": "monthly", "anchor_date": "2026-12-11",
            "match_pattern": "NETFLIX", "tolerance_pct": "10", "window_days": "4", **extra}
    if history:
        data["history"] = history
    return data


def test_adding_a_bill_as_new_or_running(client):
    pid = _household(client, "bill-starter")
    client.post("/bills", headers=HEADERS, data=_bill_form("new"))
    client.post("/bills", headers=HEADERS, data=_bill_form("past", name="Spotify", match_pattern="SPOTIFY"))
    with Session(engine_for(pid)) as s:
        bills = {b.name: b for b in s.exec(select(Bill))}
    assert bills["Netflix"].starts_on == date(2026, 12, 11)
    assert bills["Spotify"].starts_on is None
    nid = bills["Netflix"].id
    form = client.get(f"/bills/{nid}").text
    assert 'name="history" value="new" checked' in form
    # editing it as "running a while" lets it find past payments again
    client.post(f"/bills/{nid}", headers=HEADERS, data=_bill_form("past", active="true"))
    with Session(engine_for(pid)) as s:
        assert s.get(Bill, nid).starts_on is None
    assert "It’s a new bill, starting on this date" in client.get("/bills").text
    with Session(engine_for(pid)) as s:
        for b in s.exec(select(Bill).where(Bill.name.in_(["Netflix", "Spotify"]))):
            s.delete(b)
        s.commit()


def test_overview_turns_red_below_zero_a_day(client):
    pid = _household(client, "in-the-red")
    today = date.today()
    with Session(engine_for(pid)) as s:
        s.add(Account(id="red-everyday", name="Everyday", type="CHECKING", balance_current=100, balance_available=100,
                      updated_at=datetime.now(timezone.utc)))
        income = s.exec(select(Category).where(Category.name == "Income")).first()
        s.add(Transaction(id="red-pay", account_id="red-everyday", date=today, description="SALARY", amount=2000,
                          category_id=income.id))
        s.add(Bill(name="Red rent", amount=1_000_000, frequency="monthly", anchor_date=today, match_pattern="REDRENT",
                   starts_on=today))  # far more than any balance: below zero a day
        s.commit()
    try:
        html = client.get("/").text
    finally:
        with Session(engine_for(pid)) as s:
            for b in s.exec(select(Bill).where(Bill.name == "Red rent")):
                s.delete(b)
            s.delete(s.get(Transaction, "red-pay"))
            s.delete(s.get(Account, "red-everyday"))
            s.commit()
    assert 'class="paycard over"' in html
    assert "Day rate below zero" in html
    assert 'class="paycard"' in client.get("/").text
