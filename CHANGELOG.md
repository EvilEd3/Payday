# Changelog

Each release has a Docker image at `ghcr.io/eviled3/payday:<version>`. Database changes are applied when Payday starts.

Note changes under **Unreleased** as they're made. When releasing, rename that heading to the new version number.

## Unreleased

## 1.15.0

- **Themes you can install**: the site owner can install themes under **Households and sign-ins, Themes**, and
  everyone on the site can pick one under **Settings, Your account, Appearance**. A theme is a .zip with its colours
  for light and dark, its own fonts and extra styling; [docs/themes.md](docs/themes.md) explains how to make one, and
  each included theme can be downloaded as a starting point. Removing a theme puts anyone using it back on the default.
  Installed themes are kept in the site database, so a whole-site backup carries them.
- **Two new themes included**: **Riso**, printed in pink and blue ink on grainy paper, and **Seventies**, warm cream,
  brown, mustard and olive with a striped sun behind the pay card.
- **Holiday and season decorations**: a strip along the top of each page for Christmas (pōhutukawa), New Year,
  Waitangi Day, Easter, Anzac Day, Matariki and Guy Fawkes, and the New Zealand seasons in between. They're on to
  start with; turn them off under **Settings, Your account, Appearance**.

## 1.14.0

- **Left takes off goals and events**: the Overview's Left, and the amount a day that comes from it, now hold back what
  this pay sets aside for goals marked "Budget for this" and for events, as well as the bills still to come. Moving the
  money to savings, or buying something for the event, doesn't take it off twice. An event's leftover money is
  yours again once its date passes, and a goal past its date sets nothing aside until you give it a new one.
- **Unpaid bills stay on the list after payday**: a bill from your last pay that still hasn't been paid is kept in Bills
  to come, marked overdue, instead of dropping off. Press **Skip** if it isn't owed.
  One that was probably paid isn't carried over: a later date has been paid, or a payment to the same payee came out
  around then for a different amount.
- **Nothing missed after a bank outage**: each account now catches up from where its own bank got to. Before, a bank
  that was stuck while another kept working could lose transactions, and an account added later only got about 10
  days of history. The first sync after updating looks back 120 days to fill any gaps.
- **Corrected transactions keep their bill and event**: when the bank replaces a payment with a new copy, the bill it
  paid stays paid and a purchase stays with its event. Payments that lost their bill this way are matched again.
- **Closed accounts stop counting**: an account Akahu no longer lists is marked as such and left out of your budget
  and net worth. Its transactions stay, and it counts again if you share it again.
- **Paydays on the 1st or 2nd**: when a weekend moves payday back into the month before, the new pay starts that day.
- **Merging categories** takes the parts of split purchases along, and a category used in a split can't be deleted.
- **Short payee names**: a learned payee of three letters or fewer now matches whole words only, so "Z" no longer catches "Pizza Hut".

## 1.13.1

- **Skipping a bill asks first**: pressing **Skip** now asks you to confirm, so a stray tap doesn't drop a bill from
  your plan. **Undo** still works straight away.

## 1.13.0

- **Skip a bill for one payment**: when a bill won't come out this time (a paused subscription, school holidays, a
  free month), press **Skip** beside it on the Overview or a forecast pay, or **Skip this one** under **Coming up** on
  the bill's page. That one due date is left out of bills to come, the forecast, spending money, account and
  category figures, and reminders. The bill carries on as usual afterwards. A skipped bill stays in the list,
  greyed out and crossed through, with an **Undo** button; the calendar shows it as a dashed, crossed-out chip.
  A date already showing as missed can be skipped from the bill's page too. If a payment comes through anyway it's
  still linked as paid. Skips and undos are noted in the activity log.

## 1.12.1

- **Household pages show the household you clicked**: opening Manage on a household showed the name, rename and
  delete for the household you were signed in to instead. They now show the one you picked.

## 1.12.0

- **Roles are now Owner, Admin and Viewer**: the owner runs the whole site, an admin runs one household, and a viewer
  can look but not change anything (this used to say "read only"). Households and sign-ins explains each one.
- **A page for each household**: click a household on Households and sign-ins to see its members, change each
  person's role, add someone who already has a login, make an invite link as an admin or a viewer, revoke open
  invites, rename it, or delete it.
- **See whether households and sign-ins are used, privately**: each household shows when it was last active and last
  synced with the bank; each sign-in shows when they last signed in, whether 2FA is on, and how many phones or
  browsers are signed in. You never see a household's balances, accounts or transactions unless you're in it.
  Anything unused for 60 days is tagged **Inactive**, with a Remove button beside an inactive household.
- **Admin log**: who created or deleted households, invited people, changed roles, reset sign-ins and so on, and
  when. It holds names and roles only, never money.
- **Open links**: every invite and password link still waiting to be used is listed with its expiry and a Revoke
  button.
- **Sign out everywhere** for any sign-in, handy if a phone is lost.
- **Safer owner changes**: **Make owner** adds another owner (you stay one) and now needs their name typed. An owner
  can't be deleted until they're no longer an owner, and the last owner can't be removed.

## 1.11.0

- **Nicknames for payees**: on a payee's page, choose **Give it a nickname** and type a name that's easier to
  remember, such as "Mum and Dad loan". The nickname shows on Payees, Review, Summary, bill suggestions and the
  payee's page, and searching Payees or Transactions finds it. The bank's own description stays on each transaction,
  and **Use the bank's name** puts the automatic name back.
- **Clearer automatic payee names**: names made from a bank's description no longer stop at a symbol or start with
  "To" or "From", so "AP#24907898 TO E & C VAN ZYL LOAN PYMT" becomes "E & C Van" rather than "To E &". A few payees
  named this way get a new automatic name, and a bill suggestion you dismissed for one of them may show again.

## 1.10.0

- **New bills start on their date**: when you add a bill, choose **It’s a new bill, starting on this date** and
  nothing is expected before that date, so the Overview, the calendar and the bill's page stop showing earlier weeks
  or months as missed. Choose **It’s been running a while** and Payday treats the date as any one due date and finds
  the bill's past payments, as before. A bill you already have can be switched on its page, under Edit bill.
- **The Overview goes red below zero a day**: when the bills still to come are more than your counted accounts hold,
  the pay card turns red and says the day rate is below zero, with what it comes to a day. A forecast pay that comes
  up short turns red too, and so does its chip under the card.

## 1.9.1

- **Flat day rate by default, with a choice in Settings**: the Overview's day rate is the same every day again, with
  this week's amount still beside it. To give weekends more, pick a day rate in Settings, Pay cycle, **Day rate**:
  Flat (the default), weekends weighted from your own spending, or weekends at 1.25 or 1.5 times a weekday. Each choice
  shows what it would give right now: a weekday, a Saturday or Sunday, and this week. Forecast pays use the same
  choice.

## 1.9.0

- **Look ahead at pays to come**: on the Overview, the › arrow beside the pay dates now steps past this pay into
  forecasts, up to a year ahead. A forecast pay has its own colour (blue in the default scheme) and a Forecast tag, so
  it can't be mistaken for the live pay. It shows what a weekday and a Saturday or Sunday get, what the first week
  gets, the bills due at their usual amounts, what goals and events set aside, and **This pay, forecast**, which works it
  all out. Chips under the card jump between the next six pays, and the tightest one is outlined.
  A forecast starts from your usual pay (the middle of your last three), takes off the bills due in it and the same
  per-pay amounts your goals and events set aside now, and shares the rest over its days with weekends weighted as
  they are today. Nothing left from earlier pays is carried forward, so each pay stands on its own. This pay stays
  live, from your balances.
- **Pay changes**: in Settings, Pay cycle, add a new usual pay and the date it starts (a pay rise, fewer hours).
  Forecast pays from that date use it and show a New pay tag. For a one-off, such as a bonus or a short pay, open
  **Change this pay** on that forecast.

## 1.8.1

- **Accounts in the menu**: a new Accounts page, under Wealth in the sidebar and in More on a phone, lists every
  account grouped as everyday, credit cards, savings, investments and KiwiSaver, and loans, with each group's total,
  what counts towards your budget, and any account whose bank data is behind. Click an account to open its own page,
  whose back link now returns to Accounts. The Overview's Accounts card links to it too.
- **Card headings open their pages**: click a card's heading to open the page it sums up. On the Overview, Bills to
  come opens Bills, Events coming up opens Events, Goals opens Goals, Accounts opens the Accounts page, and This pay, worked
  out and Where it’s gone open Summary. On Summary, Top payees opens Payees and Bills and subscriptions opens Bills;
  the Calendar's and an account's bill cards open Bills too. A small arrow beside the heading firms up on hover.

## 1.8.0

- **Sync button says Sync**: the button at the top right now has a label as well as the icon, and pressing it opens a
  window listing each step of the sync as it runs, on any page. When it finishes, **Show updated figures** reloads the
  page. Tap away, press Escape or the × to close it.
- **Summary leads the Spending menu**: it now sits above Transactions in the sidebar.
- **Weekend amounts and this week**: the pay card's big figure is now what you can spend on a weekday, with what a
  Saturday or Sunday gets beside it. Weekends get more (or less) in line with how you usually spend on them, worked
  out from the last six months of day-to-day spending; with under four weeks of history, or less than a 10%
  difference, every day gets the same. Next to it is what this week gets, from today to Sunday, or to the day before
  payday when that comes first. When payday falls in the following week, the note says what that last stretch has.
  Everything still adds up to the same Left.
- **Each account's own page** now shows the bills that come out of it (next due, last paid, and what's left after
  the ones still to come before payday), its bank sync (connection, when the bank last sent transactions and the
  balance, and a Sync now button), and what it counts towards, with the Balance counts and Budget counts switches
  right there. Links at the top jump to each part. Opened from Net worth, its back link returns there.

## 1.7.1

- **"Left" goes by your balances**: on the pay card, "Left" is now what's in the accounts that count towards the
  budget once the bills still to come are paid, so it matches the Accounts card. "This pay, worked out" shows both
  this figure and what the pay's plan leaves (income less bills, set-asides and spending). Past pays keep the plan's
  figure.
- **Goals on the pay card**: what goals marked "Budget for this" set aside each pay now shows in the pay bar and key.

## 1.7.0

- **Sync from any page**: a sync button sits at the top right, beside the eye. It spins while Payday talks to your
  bank. On the Overview the steps show as before; on other pages a note says when it's done, with a button to show the
  new figures. Read-only members don't see it.
- **Weekends to payday**: the pay card now says how many weekends are left alongside the days, for example "12 days
  to payday · 2 weekends", since weekends are when more goes on going out. A weekend counts while any of its days is
  still ahead, so on a Sunday it says "(1 day)" for that one.
- **Events**: plan for Christmas, a birthday party or anything else that's a one-off. Give it a date, a budget and
  a list of things to buy, grouped by who they're for if you like. Payday sets money aside for it from each pay
  before the date, like a bill (or all at once, if you choose), so the Overview's day amount allows for it. The
  pay card shows it as **Events**, "This pay, worked out" has a line for it, and a new card lists what's coming up.
- **Add a purchase to an event**: from any purchase in Transactions (**⋯ → Add to an event**), put all or part of it
  towards one or more events, ticking off an item on the list, adding a new one, or neither. The amount doesn't have
  to match the plan. Event purchases come out of what's set aside, not day-to-day spending, so they're never counted
  twice; the purchase keeps its category in Summary.
- **A demo household to try**: [docs/demo/payday-demo.zip](docs/demo/payday-demo.zip) is a made-up household
  showing everything: events with checklists and purchases linked in parts, budgets, bills, goals, a home and a car
  loan, balance history, sync details and the activity log. Restore it into a spare household (Settings, Backup and
  export). `python tools/make_demo.py` makes a fresh one dated today.

## 1.6.0

- **Balance over time on each account**: every sync now saves each account's balance when it has changed, and the
  account's page (tap its name on the Overview) graphs it over 3 months, a year or everything, with a list of the
  latest changes. It catches value moving in shares and KiwiSaver accounts that never shows as a transaction. History
  before this release fills in from the once-a-day balances saved for Net worth. Hover or tap a point to see it.
- **A sidebar menu**: the crowded strip of links across the top is now a menu down the left, grouped into Spending,
  Planning and Wealth, with Settings at the bottom. **Net worth** has its own link. On smaller screens the sidebar
  narrows to icons. On a phone, Net worth takes a tab and More opens the rest grouped the same way.

## 1.5.0

- **Overview without gaps**: the cards under the pay card now share out between the two columns so both end level,
  instead of a short column leaving a big empty space beside a tall Accounts card. Phones keep a single column.
- **Settings, rearranged**: a list of sections down the side (grouped into Household, Spending, Records and You)
  replaces the strip of tabs across the top, which couldn't be scrolled with a mouse. On a phone, Settings opens as a
  list; tap a section to open it and "Settings" at the top to go back.
- **Activity moved into Settings**: the activity log is now under Settings, Records, to free up the top menu. Links
  from notifications open it just as before.
- Fixed the activity log's list showing unstyled on wider screens.

## 1.4.0

- **Sync details on the Overview**: hover over or tap "Bank data from ..." at the top of the Overview to see when
  Payday last synced, how fresh each account's bank data is, and how many new transactions came in. Tap anywhere
  else to close it.
- **Bills calendar** (Calendar in the menu, or More on a phone): every bill laid out by day, a pay period or a
  calendar month at a time. Go back through past periods to see what was paid and what never showed up, or forward
  to see what's coming. Totals for each day, each week, and the whole period (paid, to come, missed), plus a table of
  each bill. On a phone it lists just the days with bills.
- **Overview, simpler**: the strip of days under the pay card is gone. The Bills card now lists the bills still to
  come, nearest first, with how many days until each, and links to the calendar for the ones already paid.
- **Activity log**: a new Activity page (in the menu, and More on a phone) keeps a full record of your household:
  every transaction the bank sends and where it was allocated (a category, a bill, a transfer), each transfer Payday
  matched, transactions re-sorted after a rule or bill changed, each sync step by step, every notification sent and
  who got it, and the changes people make by hand. Filter by kind or search it. Admins choose what's recorded and how
  long it's kept, or clear it, in Settings, Activity log, and can change a transaction's category or bill straight
  from its entry.
- **Notifications open the right page**: tapping a notification opens its entry in the log, with the full message
  and a button to the bill, account or transactions it's about, in the right household. On Android, tapping one
  while Payday is in the background now brings it to the front instead of leaving you on the home screen.

## 1.3.0

- **Loans**: the Mortgage page is now Loans, and holds as many loans as you have: a mortgage, a car loan, a
  personal loan. Open one from its loan account (Settings, Accounts, or the account's page) or from More, Loans.
  Each loan shows what's owed, when it'll be paid off, interest paid and still to come, the rate history, and
  what-ifs for paying extra each repayment or a lump sum, less any early repayment fee. Repayments can be weekly,
  fortnightly or monthly. Your mortgage carries over as it was, and old Mortgage links still work.
- **A car's resale value in net worth**: a car loan counts the car as something you own. Payday starts from what you
  paid (the loan plus deposit) and takes 15% a year off, or whatever you set; add your own estimate any time. The loan
  page shows what it's worth against what you owe, and when the car becomes worth more than the loan.
- **Loan repayments set aside**: a repayment to a linked loan account counts as a transfer, so it wasn't held back
  from your daily amount. The loan page now finds a bill you already have for it and links it, or adds one from the
  last repayment in one click.

## 1.2.0

- **What's new**: click the version number at the bottom of any page to see what changed in each version.
  After an update, a "What's new" tag sits beside it until you've had a look.
- **Know before an account runs short**: the Overview follows each account through the bills still due before payday
  and warns when one won't cover them, naming the bills and the day. Each account shows where it'll be after its
  bills. A bill comes out of the account its last payment did, or one you pick (Bills, edit a bill, Comes out of).
  There's a matching notification, on by default (Settings, Notifications).
- **A heads-up when your bank can't cover the daily amount**: if the accounts you count hold noticeably less than
  this pay's budget expects (often money moved to savings), the Overview says so and links to the bank check.
- **Trends**: your last 6 or 12 pays side by side (Summary, Trends over time). Spending each pay with bills and day to
  day, what you kept and what share of income that was, averages over the finished pays, and your biggest
  categories pay by pay with the unusually high ones in bold.
- **Split a transaction across categories**: from a transaction's ··· menu, give parts of it their own categories
  and notes, such as groceries and cleaning in one supermarket shop. The Overview, Summary, Trends and limits count each
  part in its own category, and a category's transaction list shows its part. Bills and transfers aren't split.
- **Net worth** (More, Net worth; or from the Accounts card): everything you have less everything you owe, including
  KiwiSaver and savings, plus your home and mortgage from the Mortgage page. A month-by-month line for the last 12
  or 24 months, worked back from your transactions. Each sync now saves the day's balances, so values that change
  without transactions (like KiwiSaver) are tracked from now on.
- **Payee names keep their initials**: "ANZ Home Loan" and "AA Insurance" instead of "Anz" and "Aa".
- **First steps on a new household**: until your bank's accounts arrive, the Overview shows a short setup list
  instead of "$0.00 a day".

## 1.1.0

**Before updating:** if you reach Payday from outside your network (a Cloudflare tunnel or reverse proxy), set
`PUBLIC_URL` to that https address, or password-reset and email-check links won't be sent. If that proxy isn't on the
same machine or your local network, also set `TRUSTED_PROXIES` to its address.

- **TrueNAS guide** ([docs/truenas.md](docs/truenas.md)): installing Payday as a custom app on TrueNAS SCALE, and
  updating or rolling back.
- **Security fixes** from a review:
  - Emailed links (password resets, email checks, approvals) no longer use the address the request was sent to,
    which a stranger could set to their own site. They use `PUBLIC_URL`, or a local address when it isn't set.
  - Sign-in limits can't be dodged any more: forwarding headers are only believed from proxies on this machine or
    your network (`TRUSTED_PROXIES`), and flooding the limiter with junk names no longer resets every counter.
  - A wrong password no longer holds a server thread for a second, so a burst of them can't slow Payday for everyone.
  - Notifications can only be sent to the browsers' own push services, and a device can't be moved to another login.
  - Regular-expression rules give up after a moment instead of hanging on patterns like `(a+)+$`, and are limited to
    200 characters.
  - Smaller limits on restore uploads (25 MB file, 100 MB unpacked), a 256-character limit on passwords, a warning
    for a short `PAYDAY_KEY`, and a safer redirect after the privacy toggle.
- **Tests**: a first set of automated tests (`pytest tests`), run with a dependency check on every push and pull
  request before the image is built. GitHub Actions are pinned to exact versions, with Dependabot keeping them,
  the Python packages and the base image up to date.
- **Refunds take spending back off**: money back from a shop you spend with goes to that shop's category instead
  of counting as income, so a return no longer raises your daily amount. It's marked "Looks like a refund" for review.
- **Bills no longer look like overspending**: a category's usual amount is now its day-to-day spending plus the
  bills due in it this pay, so a quarterly or yearly bill landing this pay doesn't turn the category red or send an
  over-limit alert.
- **Summary's "Kept" waits for bills to come**: while a pay is still running it reads "Kept so far" with the bills
  still to come taken off, and "Where your income went" shows them as their own slice.
- **Tests** for the daily-number maths: refunds, bills against limits.

- **Notifications** on your phone or computer (Settings, Notifications), chosen per person and per household:
  bills coming up or missed, pay landed, day rate under your warning line, category limits, big purchases, sync
  problems, stale bank data, the last pay's result, a weekly summary, goals reached and transactions to check.
  Quiet hours hold alerts until morning. Uses standard web push, so no extra app is needed; iPhone needs Payday
  added to the home screen, and notifications need your https address.

- **Sync now asks your bank for the latest** through Akahu's refresh, waiting up to a minute for the banks to answer.
  Scheduled syncs still use Akahu's own daily refresh.
- **Bank data age** on the Overview pay card (top right), on each account (Settings, Accounts) and in the status line, with a heads-up when a bank
  hasn't sent new data for over 30 hours or its connection needs attention.
- **Bank data time now updates after a sync.** The "Bank data from …" label on the Overview and in the footer showed
  the oldest account, so one slow or closed account kept it stuck. It now shows the newest data, and the footer names any
  account that is more than an hour behind. Accounts more than 30 hours behind are still flagged as before.

## 1.0.0

First public release.

- **Pay-cycle budget**: what you can spend each day until payday, from income, bills due and spending so far.
  Monthly, fortnightly, weekly or calendar-month pay.
- **Bank sync** through Akahu (personal app, or Akahu Connect for hosted sites), daily and on demand.
- **Bills** matched to their payments automatically, suggested from your transactions, weekend due dates moved to Monday.
- **Goals**: save towards a target by a date, from a linked savings account or amounts added by hand, with the amount
  needed each pay, week and day, an on-track check and a projected date. Optionally budgeted like a bill.
- **Summary**: income, spending, categories, payees, tags, bills, daily spending and a day-rate chart with a warning line.
- **Transactions**: search as you type, notes and tags on every line, choose and resize columns, rules that learn.
- **Overview** bill totals: paid, pending, to come and overdue.
- **Mortgage** tracker with history import, forecasts and what-ifs.
- **Households** with invites, read-only members, and one login across several households.
- **Security**: two-step sign-in for everyone, encrypted bank tokens, passphrase-locked backups, CSV export.
- Light and dark themes, five colour schemes, works on phones and installs as an app.
