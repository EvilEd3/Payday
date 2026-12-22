from collections import defaultdict
from datetime import date, timedelta

from sqlmodel import Session, select

from .bills import match_pending, matches_pattern, occurrences, skipped_dates
from .db import Account, Bill, Category, PendingTransaction, Transaction, get_setting, is_gone
from .insights import Ctx, category_limits
from .periods import get_cycle, pay_period
from .splits import expand


OWED_TYPES = ("CREDITCARD", "LOAN")


def bank_balance(acc: Account) -> float:
    """The bank's figure for an account, as money that is really yours.

    - Credit cards and loans: what you owe (negative). Their "available" amount is credit you could
      still borrow, not money you have.
    - Everything else: the available balance. Banks take pending card purchases off this straight away.
      If that includes an overdraft (it's higher than the current balance and the bank reports a
      limit), the overdraft is taken back out."""
    if acc.type in OWED_TYPES or acc.balance_available is None:
        return acc.balance_current
    if acc.balance_limit and acc.balance_available > acc.balance_current:
        return acc.balance_available - acc.balance_limit
    return acc.balance_available


def pending_included(acc: Account) -> bool:
    """Does the balance we use for this account already have pending purchases taken off?
    Yes for an available balance; no for a credit card's current balance or your own opening balance."""
    own = acc.opening_balance is not None and acc.opening_date is not None
    return not own and acc.type not in OWED_TYPES and acc.balance_available is not None


def account_balance(session: Session, acc: Account) -> float:
    """What's really in the account now, with pending purchases taken off.

    Your opening balance plus everything since, if you've set one; otherwise the bank's figure.
    Where that figure doesn't already include pending transactions, they're applied here."""
    if acc.opening_balance is not None and acc.opening_date is not None:
        moved = sum(t.amount for t in session.exec(
            select(Transaction).where(Transaction.account_id == acc.id,
                                      Transaction.date >= acc.opening_date)))
        bal = acc.opening_balance + moved
    else:
        bal = bank_balance(acc)
    if not pending_included(acc):
        bal += sum(p.amount for p in session.exec(
            select(PendingTransaction).where(PendingTransaction.account_id == acc.id)))
    return bal


def pending_spending(session: Session, acc_map: dict, start: date, end: date) -> list[PendingTransaction]:
    """Unsettled purchases that count as day-to-day spending: money out of a spending account that
    isn't a transfer and hasn't been matched to a bill."""
    billed = {p.id for p in match_pending(session).values()}
    out = []
    for p in session.exec(select(PendingTransaction).where(PendingTransaction.date >= start,
                                                           PendingTransaction.date < end)):
        acc = acc_map.get(p.account_id)
        if p.amount >= 0 or p.type == "TRANSFER" or (acc and not acc.count_spending) or p.id in billed:
            continue
        out.append(p)
    return out


def bill_accounts(session: Session, bills) -> dict[int, str]:
    """{bill id: the account it comes out of}: the one you chose, else the account its latest payment came from."""
    chosen = {b.id: b.account_id for b in bills if b.account_id}
    latest: dict[int, str] = {}
    for t in session.exec(select(Transaction).where(Transaction.bill_id != None)  # noqa: E711
                          .order_by(Transaction.date)):
        latest[t.bill_id] = t.account_id
    return {**latest, **chosen}


def account_forecast(session: Session, upcoming: list[dict], accounts: list[Account], balances: dict,
                     today: date) -> dict[str, dict]:
    """Each account's balance as the bills still to come before payday come out of it, before any day-to-day
    spending. {account id: {"low", "low_date", "end", "bills": [(due, bill)], "short": bool}}, only for
    accounts with a bill to come. Credit cards and loans are left out: a bill there adds to what's owed."""
    owners = bill_accounts(session, [u["bill"] for u in upcoming])
    by_acc: dict[str, list] = defaultdict(list)
    for u in upcoming:
        acc = owners.get(u["bill"].id)
        if acc:
            by_acc[acc].append((max(u["due"], today), u["bill"]))
    out = {}
    for a in accounts:
        if a.type in OWED_TYPES or a.id not in by_acc or is_gone(a):
            continue
        bal = balances.get(a.id, 0.0)
        low, low_date = bal, today
        for due, bill in sorted(by_acc[a.id], key=lambda x: (x[0], x[1].id)):
            bal -= bill.amount
            if bal < low - 0.005:
                low, low_date = bal, due
        out[a.id] = {"low": low, "low_date": low_date, "end": bal, "short": low < -0.005,
                     "bills": sorted(by_acc[a.id], key=lambda x: (x[0], x[1].id))}
    return out


def counts_as_day_to_day(t: Transaction, kind: str, accounts: dict) -> bool:
    return kind == "expense" and t.bill_id is None and counts(t, accounts)


def counts(t, accounts: dict) -> bool:
    """Does this transaction's account count in the budget ("Spending counts" ticked)? Unknown accounts do."""
    acc = accounts.get(t.account_id)
    return acc is None or acc.count_spending


def history_start(session: Session, today: date) -> date:
    """The first day Payday has transactions for (today if none yet)."""
    first = session.exec(select(Transaction).order_by(Transaction.date)).first()
    return first.date if first else today


def bill_schedule(session: Session, start: date, end: date, today: date, paused: bool = False) -> list[dict]:
    """Every bill due in [start, end), in date order, as {"bill", "due", "txn", "pending", "status", "amount"}.

    status is "paid", "pending" (the bank hasn't settled the payment yet), "due" (today or later, nothing seen
    yet), "missed" (past its date with no payment seen) or "skipped" (you've said it won't be paid this time, and
    nothing has come through for it). amount is what was paid, else the bill's usual amount. Skipped entries are
    listed so pages can show them, but they mustn't be counted.
    paused=True also lists paused bills' payments in the range, so history still shows what went out."""
    q = select(Bill) if paused else select(Bill).where(Bill.active == True)  # noqa: E712
    bills = session.exec(q.order_by(Bill.id)).all()
    links = {(t.bill_id, t.bill_due_date): t for t in
             session.exec(select(Transaction).where(Transaction.bill_id != None))}  # noqa: E711
    pend = match_pending(session)  # bill payments the bank hasn't settled yet
    skips = skipped_dates(session)
    out = []
    for b in bills:
        for d in occurrences(b, start, end):
            t, p = links.get((b.id, d)), pend.get((b.id, d))
            if not b.active and not t:
                continue  # a paused bill shows only what was actually paid
            txn = t or p
            status = ("paid" if t else "pending" if p else "skipped" if (b.id, d) in skips
                      else "missed" if d < today else "due")
            out.append({"bill": b, "due": d, "txn": txn, "pending": bool(p and not t), "status": status,
                        "amount": -txn.amount if txn else b.amount})
    out.sort(key=lambda e: (e["due"], e["bill"].name.lower()))
    return out


CARRY_DAYS = 14  # an unpaid bill carries into the next pay for at least this long after its date


def carried_bills(session: Session, today: date) -> list[dict]:
    """Bills from the last pay that still haven't been paid (or skipped). They're owed out of this pay's money, so
    they mustn't drop out of the bills to come just because payday came round.

    Only a bill's latest date before this pay counts, and only if no later one has been paid: a weekly bill you've
    paid since is far more likely to have a payment Payday couldn't match than to be weeks behind. The same goes for one with
    a payment to the right payee around its date, whose amount was too different to be matched (a power bill, say)."""
    cycle = get_cycle(session)
    start, _ = pay_period(today, cycle)
    since = min(pay_period(today, cycle, offset=-1)[0], start - timedelta(days=CARRY_DAYS))
    since = max(since, history_start(session, today))
    before = {e["bill"].id: e for e in bill_schedule(session, since, start, today)}  # in date order: the latest wins
    paid_since = {t.bill_id for t in session.exec(select(Transaction).where(Transaction.bill_due_date >= start))}
    paid_since |= {bill_id for bill_id, due in match_pending(session) if due >= start}
    out = [e for e in before.values() if e["status"] == "missed" and e["bill"].id not in paid_since]
    if not out:
        return out
    unmatched = session.exec(select(Transaction).where(Transaction.date >= since - timedelta(days=31),
                                                       Transaction.amount < 0, Transaction.bill_id == None)).all()  # noqa: E711

    def likely_paid(e: dict) -> bool:
        return any(abs((t.date - e["due"]).days) <= e["bill"].window_days
                   and matches_pattern(e["bill"].match_pattern, f"{t.description} {t.merchant}") for t in unmatched)
    return [e for e in out if not likely_paid(e)]


def weekends_left(today: date, payday: date) -> tuple[int, int]:
    """Weekends still to come before payday: (weekends, weekend days), counting today and leaving out payday.

    A weekend counts if any of its Saturday or Sunday is still ahead, so on a Sunday this one counts too,
    and a Saturday payday's weekend doesn't, because the pay is in by then."""
    days = [today + timedelta(n) for n in range(max((payday - today).days, 0))]
    weekend = [d for d in days if d.weekday() >= 5]
    return len({d.isocalendar()[:2] for d in weekend}), len(weekend)


WEIGHT_DAYS = 182  # how far back weekend spending is compared with weekdays
WEIGHT_MIN_DAYS = 28  # less history than this and every day gets the same


def weekend_weight(session: Session, today: date, acc_map: dict, kind) -> float:
    """How much more a Saturday or Sunday usually costs than a weekday, from the last six months of day-to-day
    spending (1.0 = the same). Rounded to 5%, kept between half and two and a half times, and 1.0 when
    there's under four weeks of history or the difference is under 10%."""
    first = max(history_start(session, today), today - timedelta(days=WEIGHT_DAYS))
    if (today - first).days < WEIGHT_MIN_DAYS:
        return 1.0
    txns = session.exec(select(Transaction).where(Transaction.date >= first, Transaction.date < today)).all()
    txns = expand(session, [t for t in txns if counts(t, acc_map)])
    spent = [0.0, 0.0]  # weekdays, weekends
    for t in txns:
        if counts_as_day_to_day(t, kind(t), acc_map):
            spent[t.date.weekday() >= 5] -= t.amount
    days = [0, 0]
    for n in range((today - first).days):
        days[(first + timedelta(n)).weekday() >= 5] += 1
    if not days[0] or not days[1] or spent[0] <= 0 or spent[1] <= 0:
        return 1.0
    w = (spent[1] / days[1]) / (spent[0] / days[0])
    w = min(max(round(w * 20) / 20, 0.5), 2.5)
    return 1.0 if abs(w - 1) < 0.1 else w


DAY_RATES = {"flat": "Flat", "spending": "Weekends weighted from my spending",
             "1.25": "Weekends get 1.25 times a weekday", "1.5": "Weekends get 1.5 times a weekday"}


def day_rate_mode(session: Session) -> str:
    """How the day rate is worked out (Settings, Pay cycle): flat unless chosen otherwise."""
    mode = get_setting(session, "day_rate") or "flat"
    return mode if mode in DAY_RATES else "flat"


def day_rate_weight(session: Session, today: date, acc_map: dict, kind, mode: str | None = None) -> float:
    """What a Saturday or Sunday gets as a share of a weekday, by the chosen day rate."""
    mode = mode or day_rate_mode(session)
    if mode == "spending":
        return weekend_weight(session, today, acc_map, kind)
    return float(mode) if mode != "flat" else 1.0


def day_rates(left: float, today: date, payday: date, weight: float) -> dict:
    """Share what's left across the days to payday, a weekend day getting `weight` times a weekday.

    Also what this week gets: today to Sunday, or to the day before payday if that comes first, and, when
    payday falls in the week after, what that last stretch gets."""
    days = [today + timedelta(n) for n in range(max((payday - today).days, 1))]
    share = lambda d: weight if d.weekday() >= 5 else 1.0  # noqa: E731
    units = sum(share(d) for d in days)
    weekday = left / units if units else 0.0
    week_end = min(today + timedelta(days=7 - today.weekday()), payday)  # the Monday after, or payday
    week = [d for d in days if d < week_end]
    rest = [d for d in days if d >= week_end]
    return dict(weekday_rate=weekday, weekend_rate=weekday * weight,
                week_amount=sum(share(d) for d in week) * weekday, week_end=week_end - timedelta(days=1),
                week_to_payday=week_end == payday,
                stretch_amount=sum(share(d) for d in rest) * weekday if rest and len(rest) < 7 else None,
                stretch_start=rest[0] if rest else None, stretch_end=rest[-1] if rest else None)


def build_dashboard(session: Session, today: date, offset: int = 0) -> dict:
    offset = min(offset, 0)
    is_past = offset < 0
    cycle = get_cycle(session)
    buffer = float(get_setting(session, "buffer") or 0)
    start, payday = pay_period(today, cycle, offset=offset)
    period_days = (payday - start).days
    days_left = 0 if is_past else max((payday - today).days, 1)  # includes today, excludes payday
    weekends, weekend_days = (0, 0) if is_past else weekends_left(today, payday)

    all_accounts = session.exec(select(Account).order_by(Account.in_budget.desc(), Account.name)).all()
    acc_map = {a.id: a for a in all_accounts}
    balances = {a.id: account_balance(session, a) for a in all_accounts}
    balance = sum(balances[a.id] for a in all_accounts if a.in_budget and not is_gone(a))

    cats = {c.id: c for c in session.exec(select(Category))}
    kind = lambda t: cats[t.category_id].kind if t.category_id in cats else "expense"  # noqa: E731
    txns = session.exec(select(Transaction).where(Transaction.date >= start,
                                                  Transaction.date < payday)).all()
    txns = [t for t in txns if counts(t, acc_map)]  # leave out accounts that aren't part of the budget
    txns = expand(session, txns)  # a split transaction counts each part in its own category
    income = sum(t.amount for t in txns if t.amount > 0 and kind(t) == "income")

    data_start = history_start(session, today)  # don't flag bills from before your history begins
    upcoming, paid, skipped = [], [], []
    carried = [] if is_past else carried_bills(session, today)
    for e in carried + bill_schedule(session, max(start, data_start), payday, today):
        if e["status"] == "skipped":
            skipped.append({"bill": e["bill"], "due": e["due"]})
        elif e["txn"]:
            paid.append({"bill": e["bill"], "due": e["due"], "txn": e["txn"], "pending": e["pending"]})
        else:
            upcoming.append({"bill": e["bill"], "due": e["due"], "overdue": is_past or e["due"] < today})
    upcoming.sort(key=lambda x: x["due"])
    skipped_total = sum(k["bill"].amount for k in skipped)
    paid.sort(key=lambda x: x["due"])
    to_come = sum(u["bill"].amount for u in upcoming)
    bills_paid = sum(-p["txn"].amount for p in paid)
    bills_pending = sum(-p["txn"].amount for p in paid if p["pending"])

    # Pay-period budget: this pay's income minus every bill due this period.
    # Day-to-day = spending (net of refunds) not linked to a bill, from accounts set to count spending.
    bills_total = to_come + bills_paid
    from .goals import all_goals, budget_for_goals, still_to_set_aside
    goals = all_goals(session, today, balances)
    goals_total = 0.0 if is_past else budget_for_goals(goals)  # set aside for goals, like a bill
    from . import events
    event_list = events.all_events(session, start, payday, today, is_past)
    events_total, events_now = events.for_period(event_list)
    budget = income - bills_total - goals_total - events_total
    day_to_day = -sum(t.amount for t in txns if counts_as_day_to_day(t, kind(t), acc_map))
    # purchases put towards an event come out of what's set aside for it, not day-to-day spending
    whole = {(t.split_of if hasattr(t, "split_of") else t).id: (t.split_of if hasattr(t, "split_of") else t)
             for t in txns if counts_as_day_to_day(t, kind(t), acc_map)}
    linked = events.linked_in(session, whole)
    events_spent = sum(min(v, max(-whole[tid].amount, 0)) for tid, v in linked.items())
    day_to_day -= events_spent
    pending = pending_spending(session, acc_map, start, payday) if not is_past else []
    pending_total = -sum(p.amount for p in pending)
    day_to_day += pending_total
    plan_left = budget - day_to_day  # what this pay's plan leaves: income less bills, set-asides and spending
    # While the pay is running, "Left" is what's really in the accounts that count towards the budget once
    # the bills still to come are paid and what this pay sets aside for goals and events is kept back (only the part
    # not yet moved to savings or spent on the event). A past pay has no balance to go by, so it keeps the plan's figure.
    goals_left = 0.0 if is_past else still_to_set_aside(goals)
    events_left = 0.0 if is_past else sum(max(st["share"] - st["spent_in"], 0) for st in event_list if not st["past"])
    set_aside = goals_left + events_left
    budget_left = plan_left if is_past else balance - to_come - set_aside
    planned_per_day = budget / period_days if period_days else 0
    days_gone = period_days - days_left
    free = balance - to_come - buffer

    weight = 1.0 if is_past or not weekend_days else day_rate_weight(session, today, acc_map, kind)
    rates = day_rates(max(budget_left, 0), today, payday, weight) if not is_past else {}

    by_cat = defaultdict(float)
    for t in txns:
        if kind(t) == "expense":
            by_cat[t.category_id] -= t.amount
    top = sorted(((cid, cats[cid].name if cid in cats else "Uncategorised", amt)
                  for cid, amt in by_cat.items() if amt > 0), key=lambda x: -x[2])

    return dict(
        calendar=cycle.calendar, frequency=cycle.frequency,
        today=today, start=start, payday=payday, offset=offset, is_past=is_past,
        skipped=skipped, skipped_total=skipped_total,
        days_left=days_left, period_days=period_days, weekends=weekends, weekend_days=weekend_days,
        balance=balance, balances=balances, buffer=buffer, income=income,
        to_come=to_come, bills_paid=bills_paid, bills_pending=bills_pending, free=free,
        per_day=free / days_left if days_left else 0,
        upcoming=upcoming, paid=paid, all_accounts=all_accounts,
        bills_total=bills_total, goals=goals, goals_total=goals_total,
        events=[st for st in event_list if not st["event"].done and not st["past"]], events_now=events_now,
        events_total=events_total, events_spent=events_spent, budget=budget, day_to_day=day_to_day, budget_left=budget_left, plan_left=plan_left,
        goals_left=goals_left, events_left=events_left, set_aside=set_aside, planned_per_day=planned_per_day,
        budget_per_day=budget_left / days_left if days_left else 0,
        avg_per_day=day_to_day / period_days if period_days else 0,
        pace=planned_per_day * days_gone - day_to_day,
        categories=top, cat_max=top[0][2] if top else 1, cat_total=sum(x[2] for x in top) or 1,
        limits=category_limits(Ctx(session, today), offset), pending_total=pending_total,
        forecast={} if is_past else account_forecast(session, upcoming, all_accounts, balances, today),
        pending_count=len(pending), weekend_weight=weight, day_rate=day_rate_mode(session), **rates,
        last_sync=get_setting(session, "last_sync"),
        last_sync_status=get_setting(session, "last_sync_status"),
    )


# ---------- forecasts: pays still to come ----------
# A future pay is planned, not measured: it starts from the pay you usually get (or one you've told Payday about),
# takes off the bills due in it at their usual amounts and what goals and events set aside each pay, and shares
# the rest across its days. Nothing left over from earlier pays is carried forward, so each pay stands on its own.
FORECAST_DAYS = 366  # how far ahead you can step: pays starting within a year
USUAL_PAYS = 3  # the usual pay is the median of this many finished pays
STRIP = 6  # pays shown as chips under a forecast


def pay_changes(session: Session) -> list[dict]:
    """Pay changes you've told Payday about, oldest first: [{"from": date, "amount": float}]."""
    import json
    try:
        rows = json.loads(get_setting(session, "pay_changes") or "[]")
        out = [{"from": date.fromisoformat(r["from"]), "amount": float(r["amount"])} for r in rows]
    except (ValueError, KeyError, TypeError):
        return []
    return sorted(out, key=lambda r: r["from"])


def pay_overrides(session: Session) -> dict[date, float]:
    """One-off amounts for single future pays: {the pay's first day: amount}."""
    import json
    try:
        return {date.fromisoformat(k): float(v) for k, v in json.loads(get_setting(session, "pay_overrides") or "{}").items()}
    except (ValueError, AttributeError, TypeError):
        return {}


def usual_pay(session: Session, today: date) -> tuple[float, int]:
    """(the pay you usually get, how many finished pays it comes from): the median income of the last few pays
    that had any, from accounts that count towards the budget. Falls back to this pay's income so far."""
    cycle = get_cycle(session)
    cats = {c.id: c for c in session.exec(select(Category))}
    accs = {a.id: a for a in session.exec(select(Account))}

    def income(offset: int) -> float:
        start, end = pay_period(today, cycle, offset=offset)
        txns = session.exec(select(Transaction).where(Transaction.date >= start, Transaction.date < end)).all()
        return sum(t.amount for t in txns if t.amount > 0 and counts(t, accs)
                   and t.category_id in cats and cats[t.category_id].kind == "income")
    pays = [v for v in (income(-k) for k in range(1, USUAL_PAYS + 1)) if v > 0.005]
    if not pays:
        return income(0), 0
    pays.sort()
    mid = len(pays) // 2
    return (pays[mid] if len(pays) % 2 else (pays[mid - 1] + pays[mid]) / 2), len(pays)


def expected_pay(start: date, usual: float, changes: list[dict], overrides: dict) -> tuple[float, str]:
    """(what a future pay starting on `start` brings in, where that comes from: "usual", "change" or "override")."""
    if start in overrides:
        return overrides[start], "override"
    later = [c for c in changes if c["from"] <= start]
    if later:
        return later[-1]["amount"], "change"
    return usual, "usual"


def max_forecast_offset(session: Session, today: date) -> int:
    cycle = get_cycle(session)
    k = 0
    while k < 400 and pay_period(today, cycle, offset=k + 1)[0] <= today + timedelta(days=FORECAST_DAYS):
        k += 1
    return k


def _plan(session: Session, today: date):
    """What every forecast shares: the usual pay, pay changes, goals and events as they stand this pay."""
    from . import events
    from .goals import all_goals
    cycle = get_cycle(session)
    accs = session.exec(select(Account)).all()
    balances = {a.id: account_balance(session, a) for a in accs}
    acc_map = {a.id: a for a in accs}
    cats = {c.id: c for c in session.exec(select(Category))}
    kind = lambda t: cats[t.category_id].kind if t.category_id in cats else "expense"  # noqa: E731
    now_start, now_end = pay_period(today, cycle)
    goals = [g for g in all_goals(session, today, balances)
             if g["goal"].budget_it and not g["done"] and g["per_pay"] and g["goal"].target_date]
    # an event set aside over several pays keeps taking the same share until its date; one taken from a single
    # pay has already had it all set aside
    evs = [st for st in events.all_events(session, now_start, now_end, today)
           if not st["event"].done and st["event"].spread and st["share"] > 0.004]
    usual, n = usual_pay(session, today)
    return dict(cycle=cycle, goals=goals, events=evs, usual=usual, usual_from=n, changes=pay_changes(session),
                overrides=pay_overrides(session), weight=day_rate_weight(session, today, acc_map, kind),
                mode=day_rate_mode(session))


def forecast_pay(session: Session, today: date, offset: int, plan: dict | None = None) -> dict:
    """The planned figures for the pay `offset` pays after this one (offset >= 1)."""
    plan = plan or _plan(session, today)
    start, payday = pay_period(today, plan["cycle"], offset=offset)
    income, source = expected_pay(start, plan["usual"], plan["changes"], plan["overrides"])
    sched = bill_schedule(session, start, payday, today)
    bills = [{"bill": e["bill"], "due": e["due"], "amount": e["bill"].amount} for e in sched if e["status"] != "skipped"]
    skipped = [{"bill": e["bill"], "due": e["due"], "amount": e["bill"].amount} for e in sched if e["status"] == "skipped"]
    goals = [{"goal": g["goal"], "amount": g["per_pay"]} for g in plan["goals"] if g["goal"].target_date >= start]
    evs = [{"event": st["event"], "amount": st["share"]} for st in plan["events"] if st["event"].date >= start]
    bills_total = sum(b["amount"] for b in bills)
    goals_total = sum(g["amount"] for g in goals)
    events_total = sum(e["amount"] for e in evs)
    spending = income - bills_total - goals_total - events_total
    days = (payday - start).days
    rates = day_rates(max(spending, 0), start, payday, plan["weight"])
    weekend = [d for d in (start + timedelta(n) for n in range(days)) if d.weekday() >= 5]
    return dict(offset=offset, start=start, payday=payday, days=days, income=income, income_source=source,
                bills=bills, skipped=skipped, skipped_total=sum(k["amount"] for k in skipped), bills_total=bills_total, goals=goals, goals_total=goals_total, events=evs,
                events_total=events_total, spending=spending, per_day=spending / days if days else 0,
                weekends=len({d.isocalendar()[:2] for d in weekend}), weekend_days=len(weekend), **rates)


def build_forecast(session: Session, today: date, offset: int) -> dict:
    """Everything the Overview shows for a pay still to come, with chips for the pays around it."""
    last = max_forecast_offset(session, today)
    offset = min(max(offset, 1), max(last, 1))
    plan = _plan(session, today)
    first = max(1, min(offset - STRIP // 2, last - STRIP + 1))
    strip = [forecast_pay(session, today, k, plan) for k in range(first, min(first + STRIP, last + 1))]
    f = next((p for p in strip if p["offset"] == offset), None) or forecast_pay(session, today, offset, plan)
    low = min(strip, key=lambda p: p["weekday_rate"]) if len(strip) > 1 else None
    return dict(f, calendar=plan["cycle"].calendar, frequency=plan["cycle"].frequency, today=today,
                is_forecast=True, max_offset=last, strip=strip, low_offset=low["offset"] if low else None,
                usual=plan["usual"], usual_from=plan["usual_from"], weekend_weight=plan["weight"], day_rate=plan["mode"],
                changes=plan["changes"],
                change=next((c for c in reversed(plan["changes"]) if c["from"] <= f["start"]), None))


def day_rate_previews(session: Session, today: date) -> list[dict]:
    """Each day rate choice with what it would give this pay now, for Settings to show side by side.

    [{"mode", "label", "weight", "weekday_rate", "weekend_rate", "week_amount", ...}]; the figures are left out
    (None) when this pay has nothing left to share yet."""
    d = build_dashboard(session, today)
    acc_map = {a.id: a for a in d["all_accounts"]}
    cats = {c.id: c for c in session.exec(select(Category))}
    kind = lambda t: cats[t.category_id].kind if t.category_id in cats else "expense"  # noqa: E731
    live = d["income"] > 0 and d["budget_left"] > 0
    out = []
    for mode, label in DAY_RATES.items():
        weight = day_rate_weight(session, today, acc_map, kind, mode)
        rates = day_rates(d["budget_left"], today, d["payday"], weight if d["weekend_days"] else 1.0) if live else {}
        out.append(dict(mode=mode, label=label, weight=weight, **rates))
    return out
