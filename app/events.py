"""Events: one-off occasions like Christmas or a birthday party.

Each event has a date, a budget and a list of things to buy. Purchases are linked to an event in parts (part of a
Farmers receipt to Christmas, the rest left in Household), optionally ticking off one of its items.

Money is set aside for an event from each pay before its date, like a bill:
- spread: the budget not spent before this pay, shared evenly over the pays left until the event (this one included)
- otherwise: all of the budget not spent before this pay, from this pay

Linked purchases come out of what's set aside, not day-to-day spending, so they never lower the day amount twice.
If more is spent on an event in a pay than was set aside, the extra counts in that pay."""
from collections import defaultdict
from datetime import date

from sqlmodel import Session, select

from .db import Event, EventItem, EventLink, Transaction
from .goals import pays_between


def links_by_event(session: Session) -> dict[int, list[tuple[EventLink, Transaction | None]]]:
    links = session.exec(select(EventLink).order_by(EventLink.id)).all()
    txns = {t.id: t for t in session.exec(select(Transaction).where(
        Transaction.id.in_({lk.txn_id for lk in links})))} if links else {}
    out: dict[int, list] = defaultdict(list)
    for lk in links:
        out[lk.event_id].append((lk, txns.get(lk.txn_id)))
    return out


def event_status(session: Session, e: Event, start: date, payday: date, today: date,
                 links: list | None = None, is_past: bool = False) -> dict:
    """Where an event is up to, and what it takes from the pay period [start, payday)."""
    if links is None:
        links = links_by_event(session).get(e.id, [])
    items = session.exec(select(EventItem).where(EventItem.event_id == e.id).order_by(EventItem.id)).all()
    item_links: dict[int, list] = defaultdict(list)
    loose = []  # linked to the event but not to one of its items
    for lk, t in links:
        (item_links[lk.item_id] if lk.item_id else loose).append((lk, t))
    rows = []
    for it in items:
        ls = item_links.get(it.id, [])
        rows.append({"item": it, "links": ls, "spent": sum(lk.amount for lk, _ in ls)})
    spent = sum(lk.amount for lk, _ in links)
    when = lambda t: t.date if t else today  # noqa: E731  a link whose transaction has gone counts as today
    spent_before = sum(lk.amount for lk, t in links if when(t) < start)
    spent_in = sum(lk.amount for lk, t in links if start <= when(t) < payday)
    to_buy = sum(it.planned for it in items if not it.done)
    left = e.budget - spent
    pays = None
    share = 0.0
    if not is_past and not e.done and e.date >= start:
        rem = max(e.budget - spent_before, 0)
        pays = pays_between(session, start, e.date) if e.spread else 1
        share = rem / pays
    groups: dict[str, list] = {}
    for r in rows:
        groups.setdefault(r["item"].who, []).append(r)
    return {
        "event": e, "rows": rows, "groups": groups, "loose": loose, "spent": spent, "spent_in": spent_in,
        "to_buy": to_buy, "left": left, "over": left < -0.004, "share": share, "pays": pays,
        "this_pay": max(share, spent_in), "bought": sum(1 for it in items if it.done), "count": len(items),
        "days": (e.date - today).days, "past": e.date < today,
        "pct_spent": min(spent / e.budget, 1) if e.budget > 0 else (1 if spent else 0),
        "pct_to_buy": min(to_buy / e.budget, 1) if e.budget > 0 else 0,
    }


def all_events(session: Session, start: date, payday: date, today: date, is_past: bool = False) -> list[dict]:
    links = links_by_event(session)
    evs = session.exec(select(Event).order_by(Event.done, Event.date, Event.id)).all()
    return [event_status(session, e, start, payday, today, links.get(e.id, []), is_past) for e in evs]


def for_period(statuses: list[dict]) -> tuple[float, list[dict]]:
    """(set aside for events in this pay, the events that take something from it)."""
    taking = [st for st in statuses if st["this_pay"] > 0.004]
    return sum(st["this_pay"] for st in taking), taking


def linked_in(session: Session, txn_ids) -> dict[str, float]:
    """{transaction id: how much of it is put towards events}."""
    ids = list(txn_ids)
    out: dict[str, float] = defaultdict(float)
    for i in range(0, len(ids), 500):
        for lk in session.exec(select(EventLink).where(EventLink.txn_id.in_(ids[i:i + 500]))):
            out[lk.txn_id] += lk.amount
    return out


def clear_links(session: Session, txn_id: str) -> None:
    for lk in session.exec(select(EventLink).where(EventLink.txn_id == txn_id)):
        session.delete(lk)


def move_links(session: Session, old_id: str, new_id: str) -> None:
    for lk in session.exec(select(EventLink).where(EventLink.txn_id == old_id)):
        lk.txn_id = new_id
        session.add(lk)
    session.flush()


def refresh_ticks(session: Session, item_ids) -> None:
    """An item with a purchase linked to it is bought."""
    for iid in {i for i in item_ids if i}:
        it = session.get(EventItem, iid)
        if it and not it.done and session.exec(select(EventLink).where(EventLink.item_id == iid)).first():
            it.done = True
            session.add(it)


def delete_event(session: Session, e: Event) -> None:
    for lk in session.exec(select(EventLink).where(EventLink.event_id == e.id)):
        session.delete(lk)
    for it in session.exec(select(EventItem).where(EventItem.event_id == e.id)):
        session.delete(it)
    session.flush()
    session.delete(e)


def delete_item(session: Session, it: EventItem) -> None:
    """The item goes; anything linked to it stays with the event, as not on the list."""
    for lk in session.exec(select(EventLink).where(EventLink.item_id == it.id)):
        lk.item_id = None
        session.add(lk)
    session.flush()
    session.delete(it)
