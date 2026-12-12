"""Payee names: better automatic names from bank descriptions, and nicknames you give a payee."""
from datetime import date, datetime, timezone
from urllib.parse import quote

from sqlmodel import Session, select

from app import auth
from app.db import Account, Activity, PayeeName, Transaction, engine_for, site_engine
from app.insights import Ctx, payee_groups, payee_key
from test_security import _signed_in, _user


def _key(description, merchant=""):
    return payee_key(Transaction(id="x", account_id="a", date=date(2026, 12, 1), description=description,
                                 merchant=merchant, amount=-1))


def test_automatic_names_skip_symbols_and_a_leading_to():
    assert _key("AP#24907898 TO E & C VAN ZYL LOAN PYMT") == "E & C Van"
    assert _key("FROM J SMITH RENT") == "J Smith Rent"
    assert _key("PAK N SAVE ALBANY 1234") == "Pak N Save"  # unchanged: N is a word, not a symbol
    assert _key("ANZ HOME LOAN 000042732821") == "ANZ Home Loan"
    assert _key("SMITH & - 1234") == "Smith"  # never ends on a symbol
    assert _key("TO") == "To"
    assert _key("whatever", merchant="Countdown") == "Countdown"


def test_nickname_shows_in_place_of_the_automatic_name(session):
    session.add(Account(id="acc", name="Everyday", type="CHECKING", balance_current=100, balance_available=100))
    session.add(Transaction(id="t1", account_id="acc", date=date(2026, 12, 1), amount=-6477.24,
                            description="AP#24907898 TO E & C VAN ZYL LOAN PYMT"))
    session.add(PayeeName(key="E & C Van", nickname="Mum and Dad loan"))
    session.commit()
    ctx = Ctx(session, date(2026, 12, 12))
    [g] = payee_groups(ctx, ctx.txns())
    assert g["name"] == "E & C Van" and g["label"] == "Mum and Dad loan"


def test_rename_a_payee_on_its_page(client):
    user = _user(client, "payee-renamer")
    with Session(site_engine) as s:
        pid = s.exec(select(auth.Membership).where(auth.Membership.user_id == user.id)).first().profile_id
    with Session(engine_for(pid)) as s:
        s.add(Account(id="pn-everyday", name="Everyday", type="CHECKING", balance_current=100,
                      balance_available=100, updated_at=datetime.now(timezone.utc)))
        s.add(Transaction(id="pn-loan", account_id="pn-everyday", date=date.today(), amount=-6477.24,
                          description="AP#24907898 TO E & C VAN ZYL LOAN PYMT"))
        s.commit()
    _signed_in(client, user)
    page = "/payees/detail?name=" + quote("E & C Van")
    try:
        r = client.post("/payees/nickname", data={"name": "E & C Van", "nickname": "  Mum and   Dad loan "},
                        follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith(page)
        html = client.get(page).text
        assert "<h1>Mum and Dad loan</h1>" in html
        assert "Your nickname for E &amp; C Van" in html
        assert "AP#24907898 TO E &amp; C VAN ZYL LOAN PYMT" in html  # the bank's description stays
        assert "Mum and Dad loan</a>" in client.get("/payees?range=all").text
        assert "Mum and Dad loan" in client.get("/payees?range=all&q=dad").text
        assert "pn-loan" in client.get("/transactions?search=mum+and+dad").text or \
            "6,477.24" in client.get("/transactions?search=mum+and+dad").text
        with Session(engine_for(pid)) as s:
            assert s.exec(select(Activity).where(Activity.title.contains("Payee renamed"))).first()

        client.post("/payees/nickname", data={"name": "E & C Van", "nickname": "Mum and Dad loan", "clear": "1"})
        assert "<h1>E &amp; C Van</h1>" in client.get(page).text
        with Session(engine_for(pid)) as s:
            assert s.get(PayeeName, "E & C Van") is None
    finally:
        with Session(engine_for(pid)) as s:
            for obj in (s.get(Transaction, "pn-loan"), s.get(Account, "pn-everyday"), s.get(PayeeName, "E & C Van")):
                if obj:
                    s.delete(obj)
            s.commit()
