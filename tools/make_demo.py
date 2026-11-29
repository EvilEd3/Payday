"""Make a demo household backup to restore in Payday (Settings, Backup and export, Restore).

    python tools/make_demo.py                      # writes docs/demo/payday-demo.zip, dated around today
    python tools/make_demo.py out.zip --today 2026-12-01

Everything in it is made up: the Tane household, with two pays a month (fortnightly, Thursdays), six months of
transactions, bills, budgets, a split purchase, events with checklists and purchases linked in parts, goals, a home
loan and a car loan, balance history, sync details and an activity log. The dates are worked out from --today, so
make a fresh one if the demo is getting old.
"""
import argparse
import os
import random
import sys
import tempfile
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
_tmp = tempfile.mkdtemp(prefix="payday-demo-")
os.environ["DATA_DIR"] = _tmp  # never touch a real data folder
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/budget.db"
sys.path.insert(0, str(ROOT))

from sqlmodel import Session  # noqa: E402

from app import data  # noqa: E402
from app.db import (Account, Activity, BalanceReading, BalanceSnapshot, Bill, Category, Event, EventItem,  # noqa: E402
                    EventLink, Goal, Loan, LoanEntry, LoanRate, PendingTransaction, PropertyValue, Rule, Setting,
                    Split, Transaction, _make_engine, init_profile_db)

NZ = ZoneInfo("Pacific/Auckland")
rnd = random.Random(2026)


def money(v: float) -> str:
    return f"-${abs(v):,.2f}" if v < 0 else f"${v:,.2f}"


def at(d: date, hh: int, mm: int = 0) -> datetime:
    """A New Zealand time on a day, in UTC."""
    return datetime.combine(d, time(hh, mm), NZ).astimezone(timezone.utc)


def build(s: Session, today: date) -> None:
    start = today - timedelta(days=182)
    # ---------- pay: fortnightly on Thursdays, the latest one 4 days or more ago ----------
    payday = today - timedelta(days=(today.weekday() - 3) % 7)
    if (today - payday).days < 4:
        payday -= timedelta(days=7)
    paydays = []
    d = payday
    while d >= start:
        paydays.append(d)
        d -= timedelta(days=14)
    paydays.sort()
    next_payday = payday + timedelta(days=14)
    settings = {"pay_frequency": "fortnightly", "pay_anchor": payday.isoformat(), "payday_day": "15",
                "payday_adjust": "previous_business_day", "buffer": "100", "sync_hour": "6",
                "day_rate_warning": "45.00", "activity_keep_days": "90"}
    for k, v in settings.items():
        s.add(Setting(key=k, value=v))

    # ---------- categories, with budgets ----------
    cats = {}
    for name, kind, mode, lim in [
        ("Income", "income", "auto", None), ("Transfer", "transfer", "auto", None), ("Bills", "expense", "auto", None),
        ("Uncategorised", "expense", "auto", None), ("Groceries", "expense", "fixed", 520), ("Eating out", "expense", "fixed", 160),
        ("Fuel", "expense", "fixed", 150), ("Kids", "expense", "auto", None), ("Household", "expense", "fixed", 120),
        ("Health", "expense", "auto", None), ("Shopping", "expense", "fixed", 150), ("Gifts", "expense", "auto", None),
        ("Power", "expense", "off", None), ("Internet & phone", "expense", "off", None), ("Insurance", "expense", "off", None),
        ("Home loan", "expense", "off", None), ("Car loan", "expense", "off", None), ("Rates", "expense", "off", None),
        ("Subscriptions", "expense", "fixed", 60), ("Entertainment", "expense", "auto", None),
    ]:
        c = Category(name=name, kind=kind, limit_mode=mode, limit_amount=lim)
        s.add(c)
        cats[name] = c
    s.flush()
    cid = {k: v.id for k, v in cats.items()}

    # ---------- accounts ----------
    accs = {
        "everyday": Account(id="acc_demo_everyday", name="Everyday", bank_name="ANZ GO", institution="ANZ", type="CHECKING"),
        "bills": Account(id="acc_demo_bills", name="Bills", bank_name="ANZ GO BILLS", institution="ANZ", type="CHECKING",
                         count_spending=False),
        "card": Account(id="acc_demo_card", name="Visa", bank_name="ANZ AIRPOINTS VISA", institution="ANZ", type="CREDITCARD",
                        balance_limit=6000),
        "savings": Account(id="acc_demo_savings", name="Rainy day", bank_name="ANZ SERIOUS SAVER", institution="ANZ",
                           type="SAVINGS", in_budget=False, count_spending=False),
        "holiday": Account(id="acc_demo_holiday", name="Holiday fund", bank_name="KIWIBANK NOTICE SAVER",
                           institution="Kiwibank", type="SAVINGS", in_budget=False, count_spending=False),
        "kiwisaver": Account(id="acc_demo_kiwisaver", name="KiwiSaver", bank_name="SIMPLICITY GROWTH",
                             institution="Simplicity", type="KIWISAVER", in_budget=False, count_spending=False),
        "home": Account(id="acc_demo_homeloan", name="Home loan", bank_name="ANZ HOME LOAN", institution="ANZ", type="LOAN",
                        in_budget=False, count_spending=False),
        "car": Account(id="acc_demo_carloan", name="Car loan", bank_name="MTF FINANCE", institution="MTF", type="LOAN",
                       in_budget=False, count_spending=False),
    }
    for a in accs.values():
        s.add(a)

    # ---------- bills ----------
    def bill(name, amount, freq, anchor, pattern, cat, acc="bills", window=4):
        b = Bill(name=name, amount=amount, frequency=freq, anchor_date=anchor, match_pattern=pattern,
                 category_id=cid[cat], account_id=accs[acc].id, window_days=window)
        s.add(b)
        return b
    bills = {
        "home": bill("Home loan", 1720.00, "fortnightly", payday + timedelta(days=1), "ANZ HOME LOAN", "Home loan"),
        "car": bill("Car loan", 148.60, "weekly", payday - timedelta(days=2), "MTF FINANCE", "Car loan"),
        "power": bill("Power", 214.00, "monthly", date(today.year, today.month, 1) + timedelta(days=8), "MERIDIAN ENERGY", "Power",
                      window=5),
        "internet": bill("Internet", 89.99, "monthly", date(today.year, today.month, 1) + timedelta(days=18), "ONE NZ", "Internet & phone"),
        "phones": bill("Mobile phones", 70.00, "monthly", date(today.year, today.month, 1) + timedelta(days=22), "2DEGREES", "Internet & phone"),
        "insurance": bill("House & car insurance", 236.40, "monthly", date(today.year, today.month, 1) + timedelta(days=2),
                          "AMI INSURANCE", "Insurance"),
        "rates": bill("Council rates", 912.00, "quarterly", date(today.year, today.month, 1) + timedelta(days=19), "AUCKLAND COUNCIL",
                      "Rates", window=7),
        "netflix": bill("Netflix", 27.99, "monthly", date(today.year, today.month, 1) + timedelta(days=11), "NETFLIX", "Subscriptions",
                        acc="card"),
        "spotify": bill("Spotify", 25.99, "monthly", date(today.year, today.month, 1) + timedelta(days=4), "SPOTIFY", "Subscriptions",
                        acc="card"),
        "swim": bill("Swimming lessons", 96.00, "monthly", date(today.year, today.month, 1) + timedelta(days=6), "LEISURE CENTRE", "Kids",
                     acc="everyday"),
    }
    s.flush()

    # ---------- rules ----------
    for pat, cat in [("COUNTDOWN", "Groceries"), ("WOOLWORTHS", "Groceries"), ("PAK N SAVE", "Groceries"),
                     ("NEW WORLD", "Groceries"), ("Z ENERGY", "Fuel"), ("BP CONNECT", "Fuel"), ("MOBIL", "Fuel"),
                     ("BURGER", "Eating out"), ("SUSHI", "Eating out"), ("CAFE", "Eating out"), ("HELL PIZZA", "Eating out"),
                     ("BUNNINGS", "Household"), ("MITRE 10", "Household"), ("CHEMIST WAREHOUSE", "Health"),
                     ("UNICHEM", "Health"), ("THE WAREHOUSE", "Shopping"), ("KMART", "Shopping"), ("FARMERS", "Shopping"),
                     ("EVENT CINEMAS", "Entertainment"), ("re:^SALARY", "Income")]:
        s.add(Rule(pattern=pat, category_id=cid[cat], source="user" if pat.startswith("re:") else "learned"))

    # ---------- transactions ----------
    txns: list[Transaction] = []
    n = [0]

    def tx(acc, day, desc, amount, cat=None, merchant="", source="rule", bill_ref=None, due=None, **kw):
        n[0] += 1
        t = Transaction(id=f"trans_demo_{n[0]:05d}", account_id=accs[acc].id, date=day, description=desc,
                        merchant=merchant, amount=round(amount, 2), category_id=cid[cat] if cat else None,
                        category_source=source if cat else "", bill_id=bill_ref.id if bill_ref else None,
                        bill_due_date=due, akahu_type=kw.pop("akahu_type", "EFTPOS" if amount < 0 else "CREDIT"),
                        seq=n[0], reviewed=kw.pop("reviewed", True), **kw)
        if day <= today:
            txns.append(t)
        return t

    def transfer(frm, to, day, amount, desc_out, desc_in):
        a = tx(frm, day, desc_out, -amount, "Transfer", source="default", akahu_type="TRANSFER")
        b = tx(to, day, desc_in, amount, "Transfer", source="default", akahu_type="TRANSFER")
        a.transfer_id, b.transfer_id = b.id, a.id

    for p in paydays:
        tx("everyday", p, "SALARY KAURI LOGISTICS LTD", 3186.42, "Income", akahu_type="DIRECT CREDIT")
        tx("everyday", p, "SALARY HAURAKI SCHOOL", 1902.75, "Income", akahu_type="DIRECT CREDIT")
        transfer("everyday", "bills", p, 1950, "TRANSFER TO BILLS", "TRANSFER FROM EVERYDAY")
        transfer("everyday", "savings", p, 250, "TRANSFER TO RAINY DAY", "TRANSFER FROM EVERYDAY")
        transfer("everyday", "holiday", p, 200, "TO HOLIDAY FUND", "FROM ANZ EVERYDAY")
    # bills, on their due dates (moved off weekends like the bank does)
    for key, b in bills.items():
        step = {"weekly": 7, "fortnightly": 14}.get(b.frequency)
        due = b.anchor_date
        dues = []
        if step:
            while due > start:
                due -= timedelta(days=step)
            while due <= today:
                dues.append(due)
                due += timedelta(days=step)
        else:
            months = {"monthly": 1, "quarterly": 3}[b.frequency]
            y, m = b.anchor_date.year, b.anchor_date.month
            for k in range(-8, 2):
                mm = m + k * months
                yy, mm = y + (mm - 1) // 12, (mm - 1) % 12 + 1
                try:
                    dd = date(yy, mm, b.anchor_date.day)
                except ValueError:
                    continue
                if start <= dd <= today:
                    dues.append(dd)
        for due in dues:
            paid = due + timedelta(days={5: 2, 6: 1}.get(due.weekday(), 0))
            if paid > today:
                continue
            amt = b.amount if key not in ("power",) else round(b.amount * rnd.uniform(0.75, 1.3), 2)
            tx(next(k for k, a in accs.items() if a.id == b.account_id), paid, f"{b.match_pattern} {due:%d%m}", -amt,
               cats_by_id(cats, b.category_id), source="bill", bill_ref=b, due=due, akahu_type="DIRECT DEBIT")
    # loan accounts' side of the repayments
    for t in list(txns):
        if t.bill_id == bills["home"].id:
            tx("home", t.date, "LOAN REPAYMENT", 1720.00, "Transfer", source="default", akahu_type="TRANSFER")
        if t.bill_id == bills["car"].id:
            tx("car", t.date, "REPAYMENT RECEIVED", 148.60, "Transfer", source="default", akahu_type="TRANSFER")

    # day to day: more on weekends
    shops = [("COUNTDOWN MT ALBERT", "Countdown", "Groceries", 45, 160), ("PAK N SAVE ST LUKES", "PAK'nSAVE", "Groceries", 90, 240),
             ("Z ENERGY SANDRINGHAM", "Z", "Fuel", 60, 95), ("CAFE HANSAN", "Cafe Hansan", "Eating out", 14, 42),
             ("CHEMIST WAREHOUSE", "Chemist Warehouse", "Health", 12, 55), ("BUNNINGS MT ROSKILL", "Bunnings", "Household", 18, 90),
             ("KMART ST LUKES", "Kmart", "Shopping", 15, 80)]
    weekend = [("HELL PIZZA KINGSLAND", "Hell Pizza", "Eating out", 38, 62), ("SUSHI TRAIN", "Sushi Train", "Eating out", 30, 70),
               ("EVENT CINEMAS QUEEN ST", "Event Cinemas", "Entertainment", 42, 68), ("BURGERFUEL DOMINION RD", "BurgerFuel", "Eating out", 35, 58)]
    d = start
    while d <= today:
        for desc, merch, cat, lo, hi in shops:
            if rnd.random() < {"COUNTDOWN MT ALBERT": 0.2, "PAK N SAVE ST LUKES": 0.1}.get(desc, 0.1):
                acc = "card" if rnd.random() < 0.4 else "everyday"
                tx(acc, d, desc, -round(rnd.uniform(lo, hi), 2), cat, merchant=merch)
        if d.weekday() >= 5:
            for desc, merch, cat, lo, hi in weekend:
                if rnd.random() < 0.22:
                    tx("card", d, desc, -round(rnd.uniform(lo, hi), 2), cat, merchant=merch)
        d += timedelta(days=1)
    # card repayments: what was spent on the card each fortnight
    for p in paydays[1:]:
        owed = -sum(t.amount for t in txns if t.account_id == accs["card"].id and p - timedelta(days=14) <= t.date < p
                    and not t.transfer_id)
        if owed > 0 and p + timedelta(days=1) <= today:
            transfer("everyday", "card", p + timedelta(days=1), round(owed, 2), "VISA PAYMENT", "PAYMENT RECEIVED THANK YOU")
    # a refund, a few to check, and one split
    tx("card", today - timedelta(days=9), "KMART ST LUKES REFUND", 24.00, "Shopping", merchant="Kmart", source="refund",
       note="Returned the wrong size school shoes")
    tx("everyday", today - timedelta(days=2), "POS W/D TRADE ME LTD", -64.50, "Uncategorised", source="default", reviewed=False)
    tx("everyday", today - timedelta(days=1), "AP#1234 J SMITH", -40.00, "Uncategorised", source="default", reviewed=False,
       akahu_type="PAYMENT")
    big = tx("card", today - timedelta(days=12), "COUNTDOWN MT ALBERT", -238.40, "Groceries", merchant="Countdown",
             note="Big shop, with the lunchbox bits and a gift card", tags="school")
    s.add(Split(txn_id=big.id, amount=-188.40, category_id=cid["Groceries"]))
    s.add(Split(txn_id=big.id, amount=-50.00, category_id=cid["Gifts"], note="Gift card for Leo's teacher"))
    big.category_source = "manual"

    # ---------- events ----------
    xmas_day = date(today.year if today <= date(today.year, 12, 25) else today.year + 1, 12, 25)
    xmas = Event(name="Christmas", date=xmas_day, budget=1100, spread=True, created=today - timedelta(days=40))
    party = Event(name="Aria's 8th birthday", date=today + timedelta(days=58), budget=350, spread=True,
                  created=today - timedelta(days=10))
    camp = Event(name="School camp", date=today + timedelta(days=12), budget=260, spread=False, created=today - timedelta(days=20))
    leo = Event(name="Leo's birthday", date=today - timedelta(days=35), budget=250, spread=True,
                created=today - timedelta(days=90), done=True)
    for e in (xmas, party, camp, leo):
        s.add(e)
    s.flush()

    def item(e, name, who="", planned=0, done=False):
        it = EventItem(event_id=e.id, name=name, who=who, planned=planned, done=done)
        s.add(it)
        s.flush()
        return it
    lego = item(xmas, "Lego Technic set", "Leo", 120)
    item(xmas, "Art set and easel", "Aria", 90)
    item(xmas, "Bike helmet", "Aria", 60, done=True)
    slippers = item(xmas, "Slippers and a book", "Mum", 70)
    item(xmas, "Whisky", "Dad", 85)
    item(xmas, "Secret Santa at work", "Mere", 30)
    ham = item(xmas, "Ham", "Christmas Day", 95)
    item(xmas, "Pavlova and berries", "Christmas Day", 40)
    item(xmas, "Crackers and wrapping", "Christmas Day", 35)
    cake = item(party, "Cake", "", 60)
    item(party, "Trampoline park booking (10 kids)", "", 220)
    item(party, "Party bags", "", 40)
    deposit = item(camp, "Camp fees", "", 210)
    item(camp, "Sleeping bag", "", 50)
    item(leo, "Scooter", "", 150, done=True)
    item(leo, "Cake and candles", "", 45, done=True)

    def link(t, e, amount, it=None, tick=True):
        s.add(EventLink(txn_id=t.id, event_id=e.id, item_id=it.id if it else None, amount=amount))
        if it and tick:
            it.done = True
    # part of a bigger purchase: $119 of a $186.50 Warehouse shop is Leo's Lego, the rest stays in Shopping
    wh = tx("card", today - timedelta(days=6), "THE WAREHOUSE ST LUKES", -186.50, "Shopping", merchant="The Warehouse",
            note="Lego for Christmas, plus a lamp")
    link(wh, xmas, 119.00, lego)
    # Farmers: slippers for Mum ticked off, and a candle not on the list
    fa = tx("card", today - timedelta(days=4), "FARMERS ST LUKES", -96.00, "Shopping", merchant="Farmers")
    link(fa, xmas, 64.00, slippers)
    link(fa, xmas, 32.00)
    # the ham is ordered, part of a grocery shop
    nw = tx("everyday", today - timedelta(days=3), "NEW WORLD EASTRIDGE", -212.35, "Groceries", merchant="New World",
            note="Ham ordered for Christmas")
    link(nw, xmas, 89.00, ham)
    cf = tx("everyday", today - timedelta(days=8), "HAURAKI SCHOOL CAMP FEES", -210.00, "Kids", source="manual",
            akahu_type="PAYMENT")
    link(cf, camp, 210.00, deposit)
    ck = tx("card", today - timedelta(days=2), "DIVINE CAKES PONSONBY DEPOSIT", -30.00, "Kids", source="manual")
    link(ck, party, 30.00, cake, tick=False)
    sc = tx("card", today - timedelta(days=41), "SMIGGLE / SCOOTER HUT", -159.00, "Kids", merchant="Scooter Hut")
    link(sc, leo, 159.00)
    ca = tx("everyday", today - timedelta(days=36), "COUNTDOWN MT ALBERT", -86.20, "Groceries", merchant="Countdown")
    link(ca, leo, 41.00)

    # ---------- goals ----------
    s.add(Goal(name="Rarotonga in July", target=6500, target_date=date(today.year + 1, 7, 4), account_id=accs["holiday"].id,
               start_amount=0, budget_it=False, created=start))
    s.add(Goal(name="New heat pump", target=3200, target_date=today + timedelta(days=150), manual_saved=1150,
               budget_it=True, created=today - timedelta(days=60)))
    s.add(Goal(name="Three months' buffer", target=15000, account_id=accs["savings"].id, start_amount=0, created=start))

    # ---------- loans ----------
    home = Loan(name="Home loan", account_id=accs["home"].id, pay_account_id=accs["bills"].id, original_amount=548000,
                start_date=date(2022, 3, 11), term_years=30, deposit=217000, payment_day=12, kind="home",
                frequency="fortnightly", repay_date=bills["home"].anchor_date, repayment=1720.00,
                fixed_until=date(today.year + 1, 5, 11), rate_after=4.89, bill_id=bills["home"].id)
    carl = Loan(name="Car loan", account_id=accs["car"].id, pay_account_id=accs["bills"].id, original_amount=26500,
                start_date=date(2025, 2, 3), term_years=5, payment_day=1, kind="car", frequency="weekly",
                repay_date=bills["car"].anchor_date, repayment=148.60, depreciation=15, bill_id=bills["car"].id)
    s.add(home)
    s.add(carl)
    s.flush()
    owed = {}
    for loan, rates, step in [(home, [(date(2022, 3, 11), 4.95), (date(2023, 3, 11), 7.05), (date(2025, 5, 11), 5.39)], 14),
                              (carl, [(date(2025, 2, 3), 11.9)], 7)]:
        for eff, r in rates:
            s.add(LoanRate(loan_id=loan.id, effective=eff, rate=r, note="Fixed" if loan is home else "Fixed for the term"))
        bal, d = loan.original_amount, loan.start_date + timedelta(days=step)
        while d <= today:
            r = [rr for ee, rr in rates if ee <= d][-1]
            interest = round(bal * r / 100 * step / 365, 2)
            principal = round(loan.repayment - interest, 2)
            bal = round(bal - principal, 2)
            s.add(LoanEntry(loan_id=loan.id, date=d, payment=loan.repayment, interest=interest, principal=principal,
                            balance=bal, rate=r, source="import" if d < start else "bank"))
            d += timedelta(days=step)
        owed[loan.id] = bal
    for d, v, note in [(date(2022, 2, 20), 765000, "Purchase price"), (date(2024, 6, 1), 742000, "Bank valuation"),
                       (today - timedelta(days=50), 781000, "RV from the council")]:
        s.add(PropertyValue(loan_id=home.id, date=d, value=v, note=note))
    s.add(PropertyValue(loan_id=carl.id, date=date(2025, 2, 3), value=31990, note="2023 Toyota RAV4 hybrid, bought"))

    # ---------- balances: worked back from today's, so history and transactions agree ----------
    final = {"everyday": 2431.58, "bills": 1268.40, "card": -1184.37, "savings": 9120.00, "holiday": 3850.00,
             "kiwisaver": 48210.55, "home": -owed[home.id], "car": -owed[carl.id]}
    for k, a in accs.items():
        a.balance_current = final[k]
        a.balance_available = final[k] if a.type not in ("CREDITCARD", "LOAN") else (6000 + final[k] if a.type == "CREDITCARD" else None)
        a.updated_at = at(today, 6, 2)
        a.bank_status = "ACTIVE"
        fresh = at(today, 5, 40) if k != "holiday" else at(today - timedelta(days=2), 4, 15)  # Kiwibank lags a little
        a.refreshed_txns = a.refreshed_balance = fresh.isoformat()
    by_acc = {}
    for t in txns:
        by_acc.setdefault(t.account_id, []).append(t)
    for k, a in accs.items():
        bal = final[k]
        moves = {}
        for t in by_acc.get(a.id, []):
            moves[t.date] = moves.get(t.date, 0) + t.amount
        d, last = today, None
        while d >= start:
            if k == "kiwisaver":
                bal = final[k] - (today - d).days * 9.5 + 600 * __import__("math").sin((today - d).days / 20)
            if last is None or abs(bal - last) > 0.004:
                s.add(BalanceReading(account_id=a.id, at=at(d, 6, 1), balance=round(bal, 2),
                                     available=round(bal, 2) if a.type in ("CHECKING", "SAVINGS") else None))
                last = bal
            s.add(BalanceSnapshot(account_id=a.id, date=d, balance=round(bal, 2)))
            if k != "kiwisaver":
                bal -= moves.get(d, 0)
            d -= timedelta(days=1)

    s.add(PendingTransaction(account_id=accs["card"].id, date=today, description="Z ENERGY SANDRINGHAM", amount=-82.10,
                             type="EFTPOS"))
    s.add(PendingTransaction(account_id=accs["everyday"].id, date=today, description="COUNTDOWN MT ALBERT", amount=-57.34,
                             type="EFTPOS"))

    for t in txns:
        s.add(t)
    s.flush()

    # ---------- sync details and the activity log ----------
    sync_at = at(today, 6, 2)
    s.add(Setting(key="last_sync", value=sync_at.astimezone(NZ).strftime("%a %d %b %H:%M")))
    s.add(Setting(key="last_sync_at", value=sync_at.isoformat()))
    s.add(Setting(key="last_sync_status", value="Synced 8 accounts, 3 new transactions."))
    acts = []
    for k in range(14, -1, -1):
        d = today - timedelta(days=k)
        manual = k in (1, 5)
        when = at(d, 19, 41) if manual else at(d, 6, 2)
        fail = k == 9
        lines = [f"Started {when.astimezone(NZ):%H:%M:%S} ({'you pressed Sync now' if manual else 'scheduled'}), "
                 f"finished {(when + timedelta(seconds=38)).astimezone(NZ):%H:%M:%S}",
                 "Asked the banks for the latest" + (": 7 of 8 accounts updated by the bank" if manual else ""),
                 "Accounts: 8 found", "Transactions: last 30 days checked"]
        if fail:
            lines = lines[:2] + ["Sync failed: Akahu didn't answer in time. Payday tries again at the next sync."]
        else:
            lines += [f"Sorted {rnd.randint(1, 6)} new transactions", "Bills matched: 1", "Synced 8 accounts."]
            lines += [f"{a.name}: balance {money(a.balance_current)}, bank data from "
                      f"{a.refreshed_txns[:16].replace('T', ' ')} UTC" for a in accs.values()]
        acts.append(Activity(at=when, kind="sync", title="Sync failed" if fail else "Synced with your bank",
                             body="\n".join(lines), who="mere" if manual else "Payday", url="/",
                             data='{"trigger": "%s"}' % ("manual" if manual else "scheduled")))
    for t in sorted((t for t in txns if t.date >= today - timedelta(days=10) and not t.transfer_id), key=lambda t: t.date):
        who = cats_by_id(cats, t.category_id) or "Uncategorised"
        acts.append(Activity(at=at(t.date, 6, 3), kind="money", title=f"{money(t.amount)} {t.merchant or t.description.title()}",
                             body=f"{next(a.name for a in accs.values() if a.id == t.account_id)}\n{t.description}", amount=t.amount,
                             who="Payday", url=f"/transactions?q={t.id}", ref=t.id))
        acts.append(Activity(at=at(t.date, 6, 3), kind="allocation", title=f"Sorted into {who}",
                             body=f"{t.description}\nBy: {'bill' if t.bill_id else t.category_source or 'rule'}",
                             amount=t.amount, who="Payday", url=f"/transactions?q={t.id}", ref=t.id))
    acts += [
        Activity(at=at(today - timedelta(days=6), 18, 12), kind="change", title="Added $119.00 to Christmas: Lego Technic set",
                 body="From THE WAREHOUSE ST LUKES ($186.50)\nThe other $67.50 stays in Shopping", who="mere", url="/events"),
        Activity(at=at(today - timedelta(days=4), 20, 5), kind="change", title="Split Farmers between two Christmas entries",
                 body="$64.00 Slippers and a book (Mum)\n$32.00 not on the list", who="mere", url="/events"),
        Activity(at=at(today - timedelta(days=10), 21, 30), kind="change", title="New event: Aria's 8th birthday",
                 body=f"Budget $350.00 on {party.date:%d %b %Y}, shared across the pays until then", who="tama", url="/events"),
        Activity(at=at(today - timedelta(days=3), 7, 0), kind="notification", title="Bill coming up: Power on " +
                 f"{bills['power'].anchor_date:%a %d %b}", body="About $214.00 from Bills\nSent to: mere (iPhone), tama (Pixel)",
                 who="Payday", url="/bills", ref="notify:bill-power"),
        Activity(at=at(today - timedelta(days=2), 12, 30), kind="notification", title="Eating out is near its limit",
                 body="$141.20 of $160.00 this pay\nSent to: mere (iPhone)", who="Payday", url="/summary",
                 ref="notify:limit-eating-out"),
        Activity(at=at(payday, 6, 4), kind="notification", title="Pay landed: $5,089.17",
                 body="Two salaries into Everyday\nSent to: mere (iPhone), tama (Pixel)", who="Payday", url="/",
                 ref="notify:pay"),
        Activity(at=at(today - timedelta(days=1), 8, 15), kind="change", title="Changed Groceries' budget to $520.00 a pay",
                 body="Was $480.00", who="tama", url="/summary"),
    ]
    for a in acts:
        s.add(a)
    s.commit()


def cats_by_id(cats: dict, cat_id) -> str:
    return next((k for k, v in cats.items() if v.id == cat_id), "")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", nargs="?", default=str(ROOT / "docs" / "demo" / "payday-demo.zip"))
    ap.add_argument("--today", type=date.fromisoformat, default=datetime.now(NZ).date())
    args = ap.parse_args()
    eng = _make_engine(Path(_tmp) / "demo.db")
    from sqlmodel import SQLModel
    from app.db import PROFILE_TABLES
    SQLModel.metadata.create_all(eng, tables=PROFILE_TABLES)
    with Session(eng) as s:
        build(s, args.today)
    init_profile_db(eng)
    with Session(eng) as s:
        raw = data.backup_zip(s, "Demo: the Tane household")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(raw)
    body = data.read_backup(raw)  # the same checks a restore makes
    print(f"Wrote {out} ({len(raw) // 1024} KB): " + ", ".join(f"{v} {k}" for k, v in data.counts(body).items()))


if __name__ == "__main__":
    main()
