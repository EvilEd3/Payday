"""Savings goals: how far along each one is, and what it takes to get there on time."""
from datetime import date, timedelta

from sqlmodel import Session, select

from .db import Account, Goal, Transaction
from .periods import get_cycle, pay_period


def pays_between(session: Session, today: date, until: date) -> int:
    """Pay periods from the current one up to the goal date, the current one included."""
    cycle = get_cycle(session)
    n = 0
    for k in range(0, 1200):
        start, _ = pay_period(today, cycle, offset=k)
        if start > until:
            break
        n += 1
    return max(n, 1)


def added_this_pay(session: Session, g: Goal, start: date) -> float:
    """What's gone into a goal since this pay began: money moved into its account, or amounts added by hand."""
    if g.account_id:
        return max(sum(session.exec(select(Transaction.amount).where(Transaction.account_id == g.account_id,
                                                                     Transaction.date >= start))), 0)
    return max(g.pay_added or 0, 0) if g.pay_from == start else 0.0


def goal_status(session: Session, g: Goal, today: date, balances: dict[str, float] | None = None) -> dict:
    acc = session.get(Account, g.account_id) if g.account_id else None
    if acc is not None:
        if balances is None or acc.id not in balances:
            from .forecast import account_balance
            bal = account_balance(session, acc)
        else:
            bal = balances[acc.id]
        saved = max(bal - (g.start_amount or 0), 0)
    else:
        saved = max(g.manual_saved or 0, 0)
    target = max(g.target or 0, 0)
    remaining = max(target - saved, 0)
    done = g.done or (target > 0 and remaining <= 0.004)
    out = {"goal": g, "account": acc, "saved": saved, "target": target, "remaining": remaining,
           "pct": min(saved / target, 1) if target else 0, "done": done,
           "days_left": None, "pays_left": None, "per_pay": None, "per_week": None, "per_day": None,
           "on_track": None, "expected": None, "projected": None, "overdue": False,
           "pay_share": 0.0, "pay_added": 0.0, "pay_left": 0.0}
    if g.target_date and not done:
        days = (g.target_date - today).days
        out["days_left"] = days
        if days <= 0:
            out["overdue"] = True
            out["per_pay"] = out["per_week"] = out["per_day"] = remaining
        else:
            pays = pays_between(session, today, g.target_date)
            out.update(pays_left=pays, per_pay=remaining / pays, per_week=remaining / max(days / 7, 1),
                       per_day=remaining / days)
            # This pay's share, from what was needed when the pay began, so it doesn't change (and isn't taken
            # twice) once you've moved the money. What's still to move is the share less what's gone in.
            start, _ = pay_period(today, get_cycle(session))
            added = min(added_this_pay(session, g, start), saved)
            out.update(pay_share=(remaining + added) / pays, pay_added=added)
            out["pay_left"] = max(out["pay_share"] - added, 0)
        created = g.created or today
        total = (g.target_date - created).days
        if total > 0:
            expected = target * min(max((today - created).days / total, 0), 1)
            out["expected"] = expected
            out["on_track"] = saved + 0.5 >= expected
    if not done and g.created and saved > 0:
        gone = (today - g.created).days
        if gone >= 7:  # too early to tell before a week
            rate = saved / gone
            out["projected"] = today + timedelta(days=round(remaining / rate)) if rate > 0 else None
    return out


def all_goals(session: Session, today: date, balances: dict[str, float] | None = None) -> list[dict]:
    goals = session.exec(select(Goal).order_by(Goal.done, Goal.target_date, Goal.id)).all()
    return [goal_status(session, g, today, balances) for g in goals]


def _budgeted(statuses: list[dict]) -> list[dict]:
    return [st for st in statuses if st["goal"].budget_it and not st["done"] and not st["overdue"]]


def budget_for_goals(statuses: list[dict]) -> float:
    """What this pay sets aside for goals marked "Budget for this". One past its date sets nothing aside."""
    return sum(st["pay_share"] for st in _budgeted(statuses))


def still_to_set_aside(statuses: list[dict]) -> float:
    """The part of budget_for_goals() still in the accounts you spend from: this pay's shares, less what's already
    been moved. Money moved into an account that counts towards the budget hasn't left it, so it's still held back.
    Goals sharing one savings account share what went into it."""
    total, pool = 0.0, {}
    for st in _budgeted(statuses):
        acc, share = st["account"], st["pay_share"]
        if acc is None:
            total += st["pay_left"]
        elif acc.in_budget:
            total += share
        else:
            moved = min(pool.setdefault(acc.id, st["pay_added"]), share)
            pool[acc.id] -= moved
            total += share - moved
    return total
