"""Each account has its own page: its bills, its bank sync, and what it counts towards."""
from datetime import datetime, timedelta, timezone

from sqlmodel import Session, select

from app import auth
from app.db import Account, Bill, Transaction, engine_for, site_engine
from app.main import today
from test_security import _signed_in, _user


def _setup(client, name):
    user = _user(client, name)
    with Session(site_engine) as s:
        pid = s.exec(select(auth.Membership).where(auth.Membership.user_id == user.id)).first().profile_id
    return user, pid


def _clean(pid):
    with Session(engine_for(pid)) as s:
        for a in s.exec(select(Account).where(Account.id.like("ap-%"))):
            s.delete(a)
        for t in s.exec(select(Transaction).where(Transaction.id.like("ap-%"))):
            s.delete(t)
        for b in s.exec(select(Bill).where(Bill.name.like("AP %"))):
            s.delete(b)
        s.commit()


def test_account_page_lists_its_bills_sync_and_counts(client):
    user, pid = _setup(client, "accpage")
    now = datetime.now(timezone.utc)
    t = today()
    with Session(engine_for(pid)) as s:
        s.add(Account(id="ap-every", name="Everyday", type="CHECKING", balance_current=900, balance_available=900,
                      bank_status="ACTIVE", refreshed_txns=(now - timedelta(hours=1)).isoformat(),
                      refreshed_balance=(now - timedelta(hours=1)).isoformat(), count_spending=True))
        s.add(Account(id="ap-save", name="Savings", type="SAVINGS", balance_current=5000, in_budget=False,
                      bank_status="INACTIVE", refreshed_txns=(now - timedelta(days=4)).isoformat()))
        chosen = Bill(name="AP Power", amount=120, frequency="monthly", anchor_date=t + timedelta(days=3),
                      match_pattern="ap power co", account_id="ap-every")
        learned = Bill(name="AP Phone", amount=45, frequency="monthly", anchor_date=t + timedelta(days=5),
                       match_pattern="ap phone co")
        other = Bill(name="AP Gym", amount=20, frequency="weekly", anchor_date=t + timedelta(days=1),
                     match_pattern="ap gym", account_id="ap-save")
        s.add_all([chosen, learned, other])
        s.commit()
        s.add(Transaction(id="ap-t1", account_id="ap-every", date=t - timedelta(days=26), description="AP PHONE CO",
                          amount=-45, bill_id=learned.id, bill_due_date=t - timedelta(days=26)))
        s.commit()
    _signed_in(client, user)
    try:
        every = client.get("/accounts/ap-every").text
        save = client.get("/accounts/ap-save?from=networth").text
    finally:
        _clean(pid)
    assert "Bills from this account" in every
    assert "AP Power" in every and "AP Phone" in every and "AP Gym" not in every
    assert "Worked out from its payments" in every  # the phone bill's account came from its payment
    assert "Last paid $45.00" in every
    assert "Up to date" in every and "Connected through Akahu" in every
    assert "Counts as money you can spend" in every and "part of your budget" in every
    assert "AP Gym" in save and "Behind" in save and "my.akahu.nz" in save
    assert "Not counted in money you can spend" in save
    assert '<a href="/networth">Net worth</a></p>' in save  # back to where you came from


def test_account_page_switches_what_it_counts(client):
    user, pid = _setup(client, "accpage2")
    with Session(engine_for(pid)) as s:
        s.add(Account(id="ap-card", name="Card", type="CREDITCARD", balance_current=-200))
        s.commit()
    _signed_in(client, user)
    try:
        r = client.post("/accounts/ap-card/counts", data={"count_spending": "true"}, follow_redirects=False)
        with Session(engine_for(pid)) as s:
            acc = s.get(Account, "ap-card")
            counted = (acc.in_budget, acc.count_spending)
        page = client.get(r.headers["location"]).text
    finally:
        _clean(pid)
    assert r.status_code == 303 and r.headers["location"].startswith("/accounts/ap-card")
    assert counted == (False, True)
    assert "Saved" in page and "Not counted in money you can spend" in page


def test_net_worth_and_overview_link_each_account_to_its_page(client):
    user, pid = _setup(client, "accpage3")
    with Session(engine_for(pid)) as s:
        s.add(Account(id="ap-nw", name="Joint", type="CHECKING", balance_current=300))
        s.commit()
    _signed_in(client, user)
    try:
        nw = client.get("/networth").text
        home = client.get("/").text
    finally:
        _clean(pid)
    assert 'href="/accounts/ap-nw?from=networth"' in nw
    assert 'href="/accounts/ap-nw"' in home


def test_accounts_page_lists_every_account_by_kind(client):
    user, pid = _setup(client, "accpage4")
    with Session(engine_for(pid)) as s:
        s.add(Account(id="ap-l-every", name="AP Everyday", type="CHECKING", balance_current=300, balance_available=300))
        s.add(Account(id="ap-l-card", name="AP Visa", type="CREDITCARD", balance_current=-120, in_budget=False))
        s.add(Account(id="ap-l-ks", name="AP KiwiSaver", type="KIWISAVER", balance_current=9000, in_budget=False,
                      count_spending=False))
        s.commit()
    _signed_in(client, user)
    try:
        html = client.get("/accounts").text
        detail = client.get("/accounts/ap-l-card").text
    finally:
        _clean(pid)
    assert 'href="/accounts" aria-current="page"' in html  # in the menu, and the current page
    for name, href in (("AP Everyday", "ap-l-every"), ("AP Visa", "ap-l-card"), ("AP KiwiSaver", "ap-l-ks")):
        assert f'href="/accounts/{href}">{name}' in html
    assert html.index("Everyday") < html.index("Credit cards") < html.index("Investments and KiwiSaver")
    assert "Spending left out of the budget" in html and "Balance not counted" in html
    assert '<a href="/accounts">Accounts</a></p>' in detail  # an account's page leads back to the list
    assert 'href="/accounts" aria-current="page"' in detail
