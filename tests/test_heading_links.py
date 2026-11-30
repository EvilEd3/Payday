"""A card's heading opens the page it summarises, e.g. "Goals" on the Overview opens Goals."""
import re
from datetime import date, datetime, timedelta, timezone

from sqlmodel import Session, select

from app import auth
from app.db import Account, Category, Goal, Transaction, engine_for, site_engine
from test_security import _signed_in, _user


def _heading_links(html):
    return dict((text.strip(), href) for href, text in
                re.findall(r'<h2><a class="hlink" href="([^"]+)">([^<]+)</a></h2>', html))


def test_overview_card_headings_open_their_pages(client):
    user = _user(client, "heading-clicker")
    with Session(site_engine) as s:
        pid = s.exec(select(auth.Membership).where(auth.Membership.user_id == user.id)).first().profile_id
    today = date.today()
    with Session(engine_for(pid)) as s:
        s.add(Account(id="hl-everyday", name="Everyday", type="CHECKING", balance_current=3000, balance_available=3000,
                      updated_at=datetime.now(timezone.utc)))
        income = s.exec(select(Category).where(Category.name == "Income")).first()
        s.add(Transaction(id="hl-pay", account_id="hl-everyday", date=today, description="SALARY", amount=5000,
                          category_id=income.id))
        s.add(Goal(name="HL Holiday", target=2000, target_date=today + timedelta(days=365), created=today))
        s.commit()
    _signed_in(client, user)
    try:
        html = client.get("/").text
        summary = client.get("/summary").text
    finally:
        with Session(engine_for(pid)) as s:
            s.delete(s.get(Transaction, "hl-pay"))
            s.delete(s.get(Account, "hl-everyday"))
            for g in s.exec(select(Goal).where(Goal.name == "HL Holiday")):
                s.delete(g)
            s.commit()
    links = _heading_links(html)
    assert links["Goals"] == "/goals"
    assert links["Bills to come"] == "/bills"
    assert links["Accounts"] in ("/accounts", "/networth")
    assert any(h.startswith("/summary") for t, h in links.items() if t.endswith("worked out"))
    s_links = _heading_links(summary)
    assert s_links["Top payees"] == "/payees"
    assert s_links["Bills and subscriptions"] == "/bills"
