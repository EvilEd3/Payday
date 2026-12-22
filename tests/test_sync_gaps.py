"""Syncing: nothing missed after a bank outage, corrected copies keep their bill and event, closed accounts stop counting."""
from datetime import date, datetime, timedelta

import pytest
from sqlmodel import Session, func, select

from app import akahu
from app.db import (Account, Bill, Event, EventLink, Transaction, _make_engine, get_setting, init_profile_db, is_gone,
                    set_setting)
from app.forecast import build_dashboard
from app.networth import build as net_worth

TODAY = datetime.now(akahu.TZ).date()


def _acc(id, fresh=TODAY, status="ACTIVE"):
    return {"_id": id, "name": id, "type": "CHECKING", "status": status, "balance": {"current": 1000, "available": 1000},
            "refreshed": {"transactions": f"{fresh.isoformat()}T00:00:00Z"}}


def _txn(id, acc, days_ago, amount=-10.0, desc="SHOP"):
    return {"_id": id, "_account": acc, "date": f"{(TODAY - timedelta(days_ago)).isoformat()}T00:00:00Z",
            "description": desc, "amount": amount, "type": "EFTPOS"}


def _daily(acc, newest, oldest):
    return [_txn(f"{acc}{n}", acc, n) for n in range(newest, oldest)]


@pytest.fixture
def bank(tmp_path, monkeypatch):
    """bank(accounts, transactions) runs a sync against a pretend Akahu; bank.eng is the household."""
    eng = _make_engine(tmp_path / "house.db")
    init_profile_db(eng)

    def sync(accounts, txns):
        def get_all(_client, path, params=None, label=""):
            if path == "/accounts":
                return accounts
            if path == "/transactions/pending":
                return []
            start = datetime.fromisoformat(params["start"])
            sync.asked = start.astimezone(akahu.TZ).date()
            return sorted((t for t in txns if datetime.fromisoformat(t["date"].replace("Z", "+00:00")) >= start),
                          key=lambda t: t["date"], reverse=True)
        monkeypatch.setattr(akahu, "_get_all", get_all)
        msg = akahu.sync("scheduled")
        assert msg.startswith("Finished"), msg
    monkeypatch.setattr(akahu, "_headers", lambda *a: {})
    monkeypatch.setattr(akahu, "current_engine", lambda: eng)
    monkeypatch.setattr(akahu, "current_profile_id", lambda: 987654)
    sync.eng = eng
    yield sync
    eng.dispose()


def _count(bank, acc):
    with Session(bank.eng) as s:
        return s.exec(select(func.count()).select_from(Transaction).where(Transaction.account_id == acc)).one()


def test_a_bank_that_was_stuck_catches_up(bank):
    a, b = _daily("A", 0, 90), _daily("B", 0, 90)
    then = TODAY - timedelta(30)
    bank([_acc("A", then), _acc("B", then)], a[30:] + b[30:])
    bank([_acc("A"), _acc("B", then)], a + b[30:])  # B is stuck, A carries on
    bank([_acc("A"), _acc("B", then, "INACTIVE")], a + b[30:])
    bank([_acc("A"), _acc("B")], a + b)
    assert (_count(bank, "A"), _count(bank, "B")) == (90, 90)
    bank([_acc("A"), _acc("B")], a + b)
    assert bank.asked == TODAY - timedelta(akahu.OVERLAP_DAYS)  # back to a short look


def test_an_account_added_later_brings_its_history(bank):
    a, b = _daily("A", 0, 60), _daily("B", 0, 60)
    bank([_acc("A")], a)
    bank([_acc("A"), _acc("B")], a + b)
    assert _count(bank, "B") == 60


def test_catching_up_fills_old_gaps_without_doubling_replaced_transactions(bank):
    a = _daily("A", 0, 60)
    bank([_acc("A")], a[:40] + a[45:])
    with Session(bank.eng) as s:
        set_setting(s, "synced_to", "")  # as after updating from a version that didn't keep this
    copied = [dict(t, _id="new") if t["_id"] == "A50" else t for t in a]
    bank([_acc("A")], copied)
    assert _count(bank, "A") == 60
    with Session(bank.eng) as s:
        assert s.get(Transaction, "A42") and s.get(Transaction, "A50") and not s.get(Transaction, "new")


def test_a_replaced_payment_still_pays_its_bill(bank):
    rent = _txn("r1", "A", 1, -500.0, "RENT")
    others = _daily("A", 2, 40)
    with Session(bank.eng) as s:
        s.add(Bill(name="Rent", amount=500, frequency="monthly", anchor_date=TODAY - timedelta(1), match_pattern="RENT"))
        s.commit()
    bank([_acc("A")], others + [rent])
    with Session(bank.eng) as s:
        due = s.get(Transaction, "r1").bill_due_date
    bank([_acc("A")], others + [dict(rent, _id="r2")])
    with Session(bank.eng) as s:
        new = s.get(Transaction, "r2")
        assert s.get(Transaction, "r1") is None
        assert (new.bill_id, new.bill_due_date, new.category_source) == (1, due, "bill")


def test_a_replaced_purchase_stays_with_its_event(bank):
    toys, others = _txn("g1", "A", 1, -80.0, "TOYS"), _daily("A", 2, 40)
    bank([_acc("A")], others + [toys])
    with Session(bank.eng) as s:
        s.add(Event(name="Christmas", date=TODAY + timedelta(3), budget=100))
        s.flush()
        s.add(EventLink(txn_id="g1", event_id=1, amount=80))
        s.commit()
    bank([_acc("A")], others + [dict(toys, _id="g2")])
    with Session(bank.eng) as s:
        assert [(lk.txn_id, lk.amount) for lk in s.exec(select(EventLink))] == [("g2", 80)]
    bank([_acc("A")], others)  # the shop cancelled it: nothing was spent on the event after all
    with Session(bank.eng) as s:
        assert s.exec(select(EventLink)).all() == []


def test_an_account_akahu_stops_listing_stops_counting(bank):
    a = _daily("A", 0, 5)
    bank([_acc("A"), _acc("Old")], a)
    bank([_acc("A")], a)
    with Session(bank.eng) as s:
        old = s.get(Account, "Old")
        assert is_gone(old) and old.in_budget  # your tick is kept
        assert build_dashboard(s, TODAY)["balance"] == 1000
        nw = net_worth(s, TODAY)
        assert nw["total"] == 1000 and [r["name"] for r in nw["assets"]] == ["A"]
    bank([], a)  # an empty reply isn't every account closing
    with Session(bank.eng) as s:
        assert not is_gone(s.get(Account, "A"))
    bank([_acc("A"), _acc("Old")], a)  # shared again
    with Session(bank.eng) as s:
        assert build_dashboard(s, TODAY)["balance"] == 2000


def test_an_account_listed_again_under_a_new_id_is_not_doubled(bank):
    old = _daily("A", 1, 60)
    bank([_acc("A")], old)
    again = [dict(t, _id="n" + t["_id"], _account="B") for t in _daily("A", 0, 60)]
    renamed = dict(_acc("B"), name="A")  # the same account, connected again
    for _ in range(2):
        bank([renamed], again)
        assert (_count(bank, "A"), _count(bank, "B")) == (59, 1)


def test_a_failed_sync_does_not_move_the_marker(bank, monkeypatch):
    bank([_acc("A", TODAY - timedelta(20))], _daily("A", 20, 40))
    with Session(bank.eng) as s:
        before = get_setting(s, "synced_to")

    def broken(_client, path, params=None, label=""):
        if path == "/accounts":
            return [_acc("A")]
        raise akahu.SyncProblem("no")
    monkeypatch.setattr(akahu, "_get_all", broken)
    assert akahu.sync("scheduled").startswith("Sync failed")
    with Session(bank.eng) as s:
        assert get_setting(s, "synced_to") == before
    assert date.fromisoformat(akahu.json.loads(before)["A"]) == TODAY - timedelta(20)
