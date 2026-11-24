# Decisions log

Product and implementation decisions made where the docs were silent (CLAUDE.md §2). Newest first.
Architectural decisions live in `docs/adr/`.

## In-house accounting (2026-10-06)

The owner chose ORION's own books over QuickBooks/Xero integrations (FIN-06). The external sync stays, unchanged and tested, as an optional export; the ledger sits beside it in `apps/accounting`.

- **Where things live.** `ledger_services.py` (posting, chart, locks), `ledger_selectors.py` (reads and the four reports), `ledger_exports.py` (CSV), `chart.py` (default chart and key rules), `handlers.py` (finance events). The sync's `services.py`/`selectors.py` are untouched except that `check_day_closed` is shared.
- **Double entry, append-only.** An entry needs 2+ lines, one positive side per line, debits = credits. Enforced in the service, by check constraints (no negatives, one side, total > 0) and by a deferred Postgres constraint trigger that rejects an unbalanced entry at commit. Database triggers also refuse UPDATE/DELETE on entries and lines. Mistakes are fixed by a reversing entry (`reverse_entry`); a reversal cannot be reversed; reversing twice returns the first reversal.
- **Idempotency.** `reference` is unique per location. Daily sales use `day:<location>:<date>`, reversals `reversal:<entry>`, expenses `expense:<expense>:<event>`, manual entries a random one unless the client sends its own. A repeated reference returns the entry already booked. Postings and lock changes at one location are serialised with a Postgres advisory lock, so concurrent workers book a day once.
- **Chart of accounts.** Per organization; created lazily on first use (and by `seed_demo`) from `chart.DEFAULT_CHART`. Ledger keys map to accounts through `Account.system_key`, so `journal.build()` lines resolve with no mapping step. Sales per menu category get their own account (4010-4089) the first time a day with that category posts; anything else falls back to `4000 Sales`. Codes 5000-5999 are cost of sales (COGS); other expense accounts are operating expenses. Refunds are a contra-revenue account (type revenue, debit-normal in use) so they net inside revenue. An account with a `system_key` or a balance cannot be deactivated. `Retained earnings` exists but no year-end close is built.
- **Balance sheet.** `current_earnings` is all revenue minus all expense up to the date (no year-end close yet), so assets = liabilities + equity always holds.
- **Manual entries** need a memo, cannot be future-dated (business day), and may not use inactive accounts. Reports come from the ledger only.
- **Period lock** per location (`locked_through`): no posting on or before it. Locking only moves forward and only through a finished day; unlocking (back to an earlier date, or fully) needs `accounting.manage` and is audited. A manual reversal into a locked period must be given a later `entry_date`.
- **Auto-postings never fail on a lock.** Expense entries and their reversals that fall in a locked period land on the first open day with a memo saying so. Daily-sales posting into a locked period is refused (the task skips it and logs).
- **Expenses.** `finance` now publishes `ExpenseSaved`/`ExpenseVoided`; accounting subscribes (finance cannot import accounting under the layering). Dr the category's expense account / Cr cash, dated at the start of the expense period (the P&L-lite's even per-day spread is not reproduced; the ledger books one entry). An edit reverses the old entry and posts the new one; a void reverses. Event handlers run after commit and swallow errors, so an hourly catch-up task (`post_missing_expenses`) books live expenses that have no entry. Known gap: a failed edit or void event is not repaired by the catch-up (it only finds expenses with no live entry at all).
- **Daily posting task.** `post_closed_days` runs hourly: per location from the day after the last posted day (or yesterday if none, at most seven days back) to yesterday. Days with nothing to book create no entry, so such days are rebuilt each run until a later day posts; cheap, and bounded to a week.
- **Permissions.** Reads use `accounting.view` (owner, GM). New `accounting.post` (owner, GM): manual entries, reversals, post a day. `accounting.manage` (owner): chart edits and period locks, as before. `accounting.sync` still covers the external sync.
- **Reports** take a list of locations of one organization (an org roll-up is the same code); the API is location-scoped only for now. Money is integer minor units; CSV uses decimal amounts and neutralises cells that start with `=`, `+`, `-`, `@`.
- **Not built.** Bank reconciliation, accounts payable, multi-currency, year-end close, budgets, an org roll-up endpoint.

### Accounting desk screens (2026-10-06)

- **Where.** `/m/<location>/accounting` with four tabs: Overview, Chart of accounts, Journal, Reports (code in `frontend/src/components/ledger`, hooks in `lib/api/ledger.ts`, messages in `ledger.json`). The Money group of the desk nav gains "Accounting" (`accounting.view`). The old QuickBooks/Xero tabs stay under Integrations, renamed "Accounting export (optional)" and "Export reconciliation (optional)", each with a note that ORION keeps its own books.
- **Overview.** Headline strip for the chosen month: revenue, expenses (cost of sales plus operating expenses), net income and cash position. Cash is the balance of the account with ledger key `tender:cash` in today's trial balance; with no such account the tile says so. The chart is revenue against expenses for the last six calendar months (one profit and loss call per month). "Post closed days" posts one chosen business day through `post-day`, and says plainly when the day had nothing to book.
- **Permissions in the UI.** View everything with `accounting.view`; "New journal entry", Reverse and "Post day" need `accounting.post` (owner, GM); chart edits and the period lock dialog need `accounting.manage` (owner), so a GM sees the lock status but not the button. The server decides in every case.
- **New entry is a page, not a dialog** (`/accounting/journal/new`): a line table needs more room than a 560 px dialog. Amounts are typed as text and parsed to integer minor units with `parseMoneyInput` (no floats). Save stays disabled until at least two used lines exist, each has an account and exactly one positive side, a memo is present, the date is not in the future, and debits equal credits. Rows with nothing in them are ignored.
- **Reversal** asks for a memo and an optional reversal date (needed only when the original day is locked). A reversed entry is struck through and badged "Reversed" in lists; the detail sheet links original and reversal both ways.
- **Reports** keep the tab in the URL (`?tab=pnl|balance|trial|gl`). CSV export goes through the typed client (`?export=csv`, blob download) like the other report exports. The general ledger pages at 50 lines.
- **Not built.** Bank reconciliation, accounts payable, multi-currency, year-end close, budgets, an org roll-up screen, translations other than English.

## 2026-10-04 · R0 foundation

**Open owner questions (PRD §7) built on defaults, kept easy to change.**

- Market and currency: US (superseded by "Nepal as the default market", 2026-11-08). New locations default to `USD`, `America/New_York`, `en-US` from the `ORION_DEFAULT_*` settings in `.env`; every location stores its own currency, timezone and locale, so changing the default touches no code.
- SaaS vs single group: multi-tenant SaaS. The Organization → Brand → Location model and the tenant-isolation suite work the same for a single group, which is just one organization.
- Brand: navy + coral from the design system. All colour lives in `frontend/src/styles/tokens.css`; a rebrand is a token change.

**Implementation choices.**

- **PINs** are stored as an HMAC-SHA256 keyed digest (server secret + organization), unique per organization. A 4–6 digit PIN has too little entropy for slow hashing to help, so lockout carries the defence: 10 wrong PINs per device per 5 minutes. The keyed digest allows an indexed lookup without trying every user's hash.
- **PIN sessions** last 8 hours, only work while the browser still presents the same device cookie, and only reach the device's own location (even for an org-wide owner).
- **Login lockout** (PLT-02): 5 failures per 15 minutes per account + IP, counted in the cache. A different IP for the same account is not locked, so one attacker cannot lock a manager out everywhere.
- **Device registration codes** are 8 characters from an unambiguous alphabet, single-use, valid 15 minutes, case-insensitive. The device token is a 256-bit random value stored only as a keyed digest; the browser holds it in an HttpOnly cookie for a year.
- **Owners are org-wide**: an Owner membership has no location and reaches every location in the organization. Other roles are granted per location.
- **Location you cannot reach returns 404**, also for authenticated users of other orgs, so existence is not leaked (Architecture §6). Unauthenticated requests get 401 everywhere.
- **Fail closed on permissions**: an endpoint without a declared permission is denied at runtime as well as failing `tests/test_permissions_coverage.py`.
- **Audit entries** are blocked from UPDATE/DELETE by a Postgres trigger (migration `audit/0002`), so the guarantee holds for every client, not only the app's DB role. TRUNCATE is not blocked so test databases can be flushed; production should still deny it via grants.
- **Lower-layer events audited by subscribers**: `tenancy` and `accounts` publish `DeviceRegistered`, `DeviceRevoked`, `RoleGranted`, `PinChanged`; `audit` subscribes. This keeps the dependency direction of Architecture §4.1 (audit sits above accounts in the import-linter layers).
- **Idempotency keys** are scoped per user (or device, or anonymous session), stored 48 hours, and a 5xx response frees the key for a retry. Reusing a key with a different body returns 422 `idempotency_key_reused`; a duplicate still in flight returns 409.
- **PIN pad length** is 4 digits in R0 (all seeded PINs are 4). The backend accepts 4–6; a per-location PIN length setting comes with STF-01 so the pad knows when to auto-submit.
- **Tailwind v4** maps tokens in `frontend/src/app/globals.css` (`@theme`) instead of `tailwind.config.ts`, and removes the default palette entirely, so raw palette classes do not exist. The ESLint rule still reports them, plus inline hex colours and arbitrary pixel values.
- **KDS route** is `/kds` until stations exist (KDS-01, R1); it then becomes `/kds/[stationId]` as in Architecture §3.
- **Alerts bell, global search and assistant button** are not in the R0 Desk top bar; they arrive with the features behind them (PLT-07, AI-ASSIST-01) rather than as dead controls.
- **Demo data**: `seed_demo` creates Demo Bistro Group → Demo Bistro → Downtown with one user per role (`<role>@demo.orion.local`, password `orion-demo-2026`, PINs 1000–9000). The 90 days of sales history in Architecture §11 needs R1's orders and is added then.

## R1 — Menu (MNU-01..05)

- **Catalog is organization-wide; prices, tax rates, 86 status and availability are per location.** Items, categories, modifier groups and tax categories are shared by every location of the org so a group runs one menu; `ItemLocation` holds the price override and 86 flag and `LocationTaxRate` the rate (basis points) per tax category.
- **Menus are offered per location**: a menu appears on a location's POS only once it is switched on there (`MenuLocation`). Availability windows are weekly (weekday + start/end, may cross midnight); no windows means all day. Menus outside their window still show on the POS, flagged `available_now: false`, so staff can ring an off-menu request; the guest-facing menu (R3) hides them.
- **Modifier groups**: `min_select > 0` means required; `max_select = 0` means unlimited. Nesting is one level: a group whose options open child groups cannot itself be a child. Options removed from a group are deactivated, not deleted, so order history keeps its names. Price deltas may be negative (e.g. "no cheese −$1").
- **Removing** a menu, category, item or modifier group archives it (`archived_at`) rather than deleting, for the same reason.
- **Price changes are audited** (PLT-05: base price and per-location override, and tax-rate changes) with before/after values.
- **Who can 86**: owner, GM, shift manager, chef, cook, server and cashier (the people who find out first). Only owner, GM and chef edit the menu.
- **Money in the API** is `{"amount": <minor units>, "currency": "USD"}` on output; inputs take plain integers (or the same object). Floats are rejected.
- **Recipes (MNU-04) live in the `inventory` app**, not `menu`: a recipe is a list of ingredient quantities, and `inventory` sits above `menu` in the layering, so it can reference items while `menu` never needs to import inventory.

## R1 — Notifications and inventory (PLT-06, MNU-04, INV-01..06, KDS-06)

- **Adapters**: `apps/integrations` holds an email adapter (Django mail: Mailpit locally) and SMS adapters (in-memory fake; Twilio when `INTEGRATIONS_MODE=live`). With `ORION_OUTBOUND_ALLOWLIST` set, live mode only sends to listed addresses/numbers (staging). Outbound messages are stored (`OutboundMessage`), delivered by a Celery task with exponential backoff, and deduplicated by a key so a retried event never sends twice.
- **Inbound webhooks** use a `WEBHOOK` permission marker: no session, no CSRF, and the view must verify the provider's signature (Twilio HMAC; a shared secret for the fake).
- **Units and costs**: each ingredient has one base unit (g, ml or each). Quantities are decimals in base units; purchase units convert ("5 kg case" = 5000 g). Unit costs are decimal cents per base unit (a gram can cost a fraction of a cent); amounts of money stay integer cents. This is the one place costs are not integers, and they are rounded half-up to cents whenever they become money (plate cost, waste cost, variance value).
- **Weighted average cost** updates on every receipt and prep batch: `(on_hand × avg + qty × cost) ÷ (on_hand + qty)`, treating negative on-hand as zero.
- **On-hand** is cached on `IngredientStock` and updated in the same transaction as each ledger row; `on_hand_from_ledger` recomputes it from the ledger (INV-02 AC test). The ledger is append-only in code and by a database trigger.
- **Depletion is idempotent** per (order item, ingredient) via a unique `dedupe_key` on movements; a void reversal is idempotent the same way. Stock rows are locked in ingredient order to avoid deadlocks between concurrent sends.
- **Prep items are stock**, not exploded at sale time: selling a burger depletes "burger sauce" stock; producing a batch of sauce depleted its ingredients earlier (INV-06). Plate cost does follow sub-recipes when a prep item has no stock cost yet.
- **Yield factor** is "usable fraction" (0 < y ≤ 1): 180 g of beef at 0.9 yield depletes 200 g.
- **Auto-86 (MNU-05)**: when an ingredient's on-hand reaches zero, every item whose recipe uses it is 86'd with reason `out_of_stock`; when it is restocked, only those auto-86'd items come back (a manual 86 stays). Inventory calls `menu.services.set_86` directly (it sits above menu), per the Architecture §5.4 direction rule.
- **Low stock**: crossing the reorder point publishes `StockBelowReorderPoint` and notifies everyone at the location who can purchase (owner, GM, chef).
- **Counts** capture the ledger quantity when each line is counted, and approval posts `counted − expected`, so sales during a count do not distort it. Approval is audited (PLT-05).
- **Purchase order numbers** are sequential per location. Sending emails the supplier a PDF (reportlab) when they have an email address. Receiving accepts partial quantities, substitutions and price changes; the order becomes `partially_received` until every line is fully received.
- **Who does what**: inventory view for kitchen and managers (not servers/hosts); receiving and counting by shift managers and kitchen; count approval, purchasing and ingredient edits by owner, GM and chef.
- **Recipes and waste/prep live in `inventory`**; the KDS screens call these endpoints.

## R1 — Floor, reservations, waitlist and guests (FOH-01..04, GST-01, GST-06)

- **No double-booking is enforced by Postgres**: each table held for a reservation is a `ReservationTable` row with a time range, under an exclusion constraint (same table, overlapping range, active). Ranges are half-open, so back-to-back bookings are fine. Requires the `btree_gist` extension.
- **Table states** come from the live `Seating` (seated → ordered → mains out → check dropped → paid), then `needs_cleaning`, then "reserved" when an active booking holds the table within the location's upcoming window (default 60 min), else available. Orders (higher layer) will move the seating status and close it when the check closes; the host can also clear a table.
- **Combined tables**: a seating or reservation can span several tables if all are combinable. "Merge tables" folds one seated party into another.
- **Default durations** by party size are a per-location table (e.g. ≤2: 90 min, ≤4: 105, ≤6: 120, else 120). **Capacity** is optional: max covers starting in any 15-minute slot.
- **Messages**: SMS when the guest has a phone, otherwise email. Confirmation on booking, a change notice when the time moves, a cancellation notice, and one reminder `reminder_hours` (default 24) before; bookings made less than 2 hours ahead get no reminder. A beat task checks every 15 minutes.
- **Late and no-show**: arriving more than `late_after_minutes` (default 15) after the start marks the booking late. A booking can only be marked no-show after its start time, and it increments the guest's no-show count.
- **Waitlist**: adding a guest with a phone texts their place and quote; "Notify" texts "your table is ready"; replying C or CANCEL removes the sender's most recent active entry (one shared SMS number across orgs, so the reply is matched by phone). Quoted vs actual wait is kept on the entry.
- **Guests are organization-wide** (one profile across locations). Phones are normalized to E.164 with a US default country (PRD §7 assumption) and are the first match key, then email.
- **GST-06**: export returns JSON (guest, visits, plus every registered provider); delete anonymizes in place (name becomes "Deleted guest", contact, notes, allergies and tags cleared) so reservations and checks keep their numbers. Both are owner/GM only and audited. Apps that store guest-linked data register an exporter and anonymizer in `apps.guests.registry`.
- **Realtime**: `core.realtime.broadcast` sends after commit to `loc.<id>.<topic>`; clients subscribe on `/ws/` per topic, and the server checks the topic's permission at that location (404-style error otherwise). Floor changes go out on the `host` topic; clients refetch.
- **Guests sit below floor** in the layering (floor, orders and later apps use guest services directly).

## R1 — Orders (POS-01..03, POS-05, POS-06; J-02 and J-03 backend)

- **The server prices everything.** Adding an item snapshots the location price, chosen modifiers (validated against min/max) and the item's tax rate; clients never send prices. After every change `price_check()` recomputes lines and totals from those snapshots.
- **Check math order** (`orders/pricing.py`, tested against JSON fixtures): line gross → item discounts/comps → check discounts (percent per line; fixed amounts spread across lines by largest remainder so parts add up exactly) → service charge on the discounted subtotal → tax per line, rounded half-up per line. Tax-inclusive locations take the tax out of the price (`price − price ÷ (1 + rate)`, half-up).
- **Auto-gratuity** applies when covers ≥ the location's party size (0 = off), at 18% by default, untaxed unless the location says otherwise.
- **Approvals**: a manager enters their PIN on the server's device (`POST /locations/{id}/approvals`) and gets a single-use token valid for 2 minutes for one action; the service consumes it. Wrong PINs count toward the same lockout as PIN login. Anyone who holds the permission themselves needs no token.
- **Who needs approval**: voiding a sent item (with a reason) needs `orders.void_sent_item`; comps need `orders.comp`; discounts need `orders.discount` unless they are a percentage at or below the location's no-approval limit (default 0%) and not flagged as requiring approval; reopening a closed check needs `orders.reopen`. Shift managers, GMs and owners hold these. All of them are audited with before/after values.
- **Removing an unsent item** needs no approval and is not audited (nothing reached the kitchen). A void marked "not made" puts the ingredients back.
- **Closing**: payments must equal the total (enforced in the service). Table checks with unsent items cannot close; counter checks send unsent items on close (paid before sent, J-02), and the daily check number is the order number.
- **Check numbers** restart at 1 each business day per location.
- **Offline replays**: checks and items accept client UUIDs; replaying an id returns the existing row, and every mutation endpoint requires an Idempotency-Key.
- **Seating link**: opening a check for a seating takes its tables, covers and guest, and copies the reservation's occasion/notes and the guest's allergies into the check notes (J-05). Sending moves the table to "ordered", printing to "check dropped", full payment to "paid", and closing the last open check closes the seating (which records the guest visit).
- **Inventory depletion** runs in a Celery task after commit (retried with backoff; idempotent per item and ingredient), so a send never fails because of stock bookkeeping.
- **Fire-at-time**: holding a course can set a time; a beat task fires due courses every 30 seconds.

## R1 — Payments, receipts and cash drawers (POS-04, POS-07, POS-08)

- **Card payments use Stripe Terminal, server-driven.** ORION creates the PaymentIntent (idempotency key = the payment's UUID) and asks the reader to process it. The result comes back either synchronously (the fake adapter) or by webhook (live Stripe). Applying the same result twice is a no-op. Only intent IDs, brand and last 4 are stored.
- **No database transaction spans a network call.** A card payment is recorded as pending first, which reserves that part of the balance so two devices cannot overpay the same check. Then the gateway is called, then the result is applied. If the gateway is unreachable, the payment fails with `gateway_unavailable` and the server can retry.
- **Captured money is never dropped.** If a card succeeds after the check changed (e.g. an unsent item removed), the payment is still recorded, the check shows a negative balance and cannot close until it is refunded.
- **Cash** needs an open drawer session (one open session per drawer; if several drawers are open, the POS must say which). Change is computed by the server. Cash tips go into the drawer.
- **Refunds** (full or partial, amount and tip separately) need `payments.refund` (shift manager and up) or a manager approval token, a reason, and are audited. Card refunds go back through Stripe; cash refunds come out of an open drawer.
- **Ledgers**: `PaymentEntry` (charges and refunds, signed) and `DrawerMovement` (float, sales, refunds, pay-ins, pay-outs) are append-only, enforced by database triggers. Reports read from them.
- **Blind close**: whoever closes a drawer enters the counted cash without seeing the expected amount. Expected cash and over/short are only returned to roles with `payments.cash_variance` (shift manager and up). Cashiers can open and close drawers but not see the variance.
- **Splits** are suggestions computed by the server: evenly (largest remainder so parts add up), by seat (shared seat-0 items spread evenly across seats), or by chosen items. Each part is then paid as a normal partial payment.
- **Tip presets** (default 18/20/22%) are calculated on the pre-tax, post-discount amount.
- **Receipts**: the server returns structured receipt data plus a plain-text rendering. The browser prints it through the printer's HTTP API (Architecture §8). Email receipts go through notifications, deduplicated per check version and address.
- **Stripe webhooks** are verified (HMAC with a 5-minute timestamp tolerance), stored once per event ID and processed in Celery.

## R1 — Kitchen display (KDS-01..05)

- **Stations route by item station key** (grill, fry, sauté, cold, pastry, bar). A station can take several keys. Expo stations get every sent item as one whole ticket per send. Keys no station routes still reach expo, so nothing is silently lost. Items with station "none" (e.g. bottled drinks) make no ticket.
- **One ticket per send per station.** Tickets are created synchronously right after the send commits, then pushed on the `kitchen` realtime topic. They are unique per (send, station), so a replayed event creates nothing.
- **Aging** thresholds (amber/orange/red) are per station, defaulting to 5, 10 and 15 minutes. The server returns the colour and age with each ticket, and the screen re-colours locally between refreshes.
- **Allergies**: an item with an allergy note must be acknowledged (who and when recorded) before it or its ticket can be bumped.
- **Bump/recall**: bumping every item finishes the ticket; recall brings back the station's most recently finished ticket with its items pending again. "All day" counts pending quantities per item across open tickets.
- **Ready and mains out**: when every station ticket in a send is done, the order items are marked made and POS gets `item.ready`. With an expo station, expo bumping a ticket that holds mains marks the table "mains out"; without expo, the last station bump does.
- **Voids after send** strike the item on every ticket. A ticket whose remaining items are all done finishes.
- **KDS device-only sessions** (Architecture §6): a registered KDS device with no one signed in gets kitchen view and bump, the menu (to 86), and prep at its own location only. Every other endpoint returns 401. Writes from a device-only session must pass CSRF, because the device cookie alone would otherwise be forgeable cross-site.
- **Logging fix**: the JSON log formatter was misconfigured in R0 (the renderer was given as a string), so standard-library log lines failed to format. It is now built by `config/logging.py`, with a test.

## R1 — Staff (STF-01..06)

- **Overtime rules are settings, not legal advice.** Defaults: weekly overtime after 40 hours at 1.5x, no daily overtime, 10 hours minimum rest between days, 5-minute early clock-in grace. Each location can change them. The UI must say these are configurable defaults; ORION does not ship jurisdiction presets (CLAUDE.md §2).
- **Overtime order**: minutes past the daily cap (if set) count as overtime first; the rest count toward the weekly cap in clock-in order. Daily overtime minutes don't also count toward the weekly 40.
- **Rest conflicts** only apply between shifts on different days. Split shifts on the same day (lunch then dinner) are not flagged.
- **Conflicts warn, they don't block.** The schedule shows unavailable, time off, overlap, rest, overtime and expired certification per shift. Managers can still publish.
- **Publishing** turns every draft in the week into published and notifies each scheduled person; if open shifts exist, everyone else at the location is told too. Editing a published shift tells the people affected.
- **Swaps and open shifts** need manager approval. The first claim wins. Declining a swap puts the shift back on offer; declining an open-shift pickup ends that request.
- **Clock-in**: on a POS device after PIN sign-in, or from the Staff app inside the location's geofence (if one is set). Clocking in more than the grace period early, or with no shift, needs a manager approval (`staff.approve_time`). One open time entry per person, enforced by the database.
- **Manager time edits** require a reason and are audited with before/after.
- **Documents** are encrypted (Fernet) before they reach object storage; uploads, views and deletes are audited; downloads are `no-store`.
- **Wages** are visible only to `staff.wages` (owner, GM). Shift managers see the schedule's labor cost total but not individual rates through the employee API.

## R1 — Audit log viewer, reports, tips and payroll (PLT-05, FIN-01..03, STF-06)

- **Audit log API is read-only** (`GET /locations/{id}/audit`, owner and GM). It has filters (action or action prefix such as `orders.`, actor, object, time range) and cursor pages. There is still no endpoint that writes or deletes entries.
- **Sales rule**: net = check total − service charge − tax, so tax-inclusive and exclusive locations report the same way; gross = net + discounts and comps. Only closed checks count as sales. Voided checks and voided items are listed separately. Breakdowns (item, category, server, channel) always add back up to the totals.
- **Tips and payments in the EOD** come from the payment ledger for that day's checks, so a refund taken the next morning still lands on the day the sale belongs to.
- **Labor %** = wages for worked time (no overtime premium) ÷ net sales. Overtime pay is in the timesheet and payroll export.
- **Server shift report**: everyone can see their own; managers can see anyone's. "Cash owed" = cash collected (including cash tips) − card tips owed to the server.
- **Dashboard** compares today so far with the same weekday last week **up to the same time of day**, so an afternoon look isn't compared with a full evening. Reports are computed on demand for R1; pre-aggregated daily tables (Architecture §11) come when a location's data makes that necessary.
- **Tip pooling**: none (servers keep their checks' tips), by hours, or by hours × role points. Shares use the largest remainder, so they add up to the cent.
- **Payroll CSV** presets: generic, Gusto and ADP hours-import shapes. Providers change templates, so the export notes that columns should be checked against the provider's current template.
- **EOD email**: a beat task every 30 minutes emails the previous business day's report (PDF attached) to owners and GMs once the day has ended, deduplicated per location, day and address.
- **CSV safety**: text cells starting with `= + - @` are prefixed with `'` so spreadsheets don't run them as formulas.

## R2 — Alerts feed and VAULT v1 (PLT-07, AI-VAULT)

- **One recommendation model for every domain.** Each alert carries the permission needed to see it, so the feed only shows a chef stock alerts and only shows money flags to managers who can see money. Re-running a rule refreshes an open alert; a dismissed or approved one is never reopened (dismissals hold and are kept as feedback).
- **Approve runs the owning domain as the approver**, after checking the approver holds the domain's permission (e.g. a suggested order needs `inventory.purchase`). Alerts with no executor can only be dismissed or snoozed.
- **VAULT v1 is rule-based** and explains every flag with its numbers. Thresholds (conservative, module constants for now): a server's comp/discount/void rate at least 2× the location's and 3 points above it over 28 days, with at least $500 of sales and 3 events; a drawer $20+ over or short, or the same person short 3+ times in 14 days; a refund recorded on a later business day than its sale; count losses beyond logged waste over $50 in 14 days.
- **Daily reconciliation** compares closed checks' paid and tip totals with the payment ledger for the previous business day and raises a critical alert on any gap. A beat task runs the daily rules once per location and day.

## R2 — Intelligence, finance, assistant, transfers and MFA (backend)

**ATLAS and VANGUARD**

- **Forecast** is the weighted mean of the last 8 same weekdays (weights 8 down to 1, newest first). Holidays are left out of the baseline and adjusted for separately (settings-driven US list). The band is the weighted mean absolute deviation, at least ±10%. Rain (≥60% chance) × 0.90, cold (max below 5 °C) × 0.92. With no coordinates, or when the weather service is down, there is no weather adjustment and the forecast still runs. Location coordinates fall back to the labor geofence.
- **Suggested purchase orders**: need = forecast usage over the supplier's lead time (at least one day) + par − on hand − quantity already on open orders. Prep items are exploded to raw ingredients for the part not already prepped. Quantities round up to the purchase unit; price is the last cost paid. One recommendation per supplier per day; approving creates a draft order.
- **Prep list**: only direct use by menu items counts, shortfalls round up to whole batches, and a re-run replaces open ATLAS tasks only (never done or manual ones).
- **Labor standards** are per location: dayparts (lunch 11–15, dinner 17–22 by default) with covers per hour, minimum staff and an optional certification for each role. Headcount is the busiest forecast hour's covers ÷ covers per hour, rounded up. Draft assignment is greedy (fewest hours that week first) within availability, time off, minimum rest and the overtime cap; slots nobody can take become open shifts with the reason in the explanation. Approving creates DRAFT shifts only; publishing stays a manager action. The understaffed warning fires at 20% or more under need (person-hours) on a published week.
- `forecast.view` is separate from `reports.view` so a chef can see covers and items for prep without sales money.

**NEXUS and HOST**

- Cook time is the rolling median of ticket item sent→done per item per location, with course defaults when there are too few samples.
- Pacing fires the next course so it lands as the current one finishes; it never touches courses that already have a fire time. Fire-course recommendations are short-lived and take the check and course from the recommendation, not from the approver.
- Late-ticket alerts are warnings for anyone with `kitchen.view`, one per ticket, and expire when the ticket is bumped.
- Turn time is the median by party-size bucket and daypart (reservation defaults as fallback). Waitlist ETA is computed live from those and from reservation holds on tables. No-show risk is rule-based (0–100, with the factors listed): guest history and lead time. Only high-risk large parties booked for today raise an alert.

**Finance**

- **Food cost** comes from the stock ledger, each movement valued at the unit cost stamped on it. Theoretical = sales (and sale reversals); actual = theoretical + waste + count adjustments. Receipts, transfers and prep move stock rather than consume it and are excluded. Percentages are of net sales, in basis points, and are empty when net sales are zero. Chefs see food cost through `reports.food_cost` (Architecture §6).
- **Operating expenses** are entered for a calendar month or a date range and spread evenly per day; proration rounds the running total so adjacent periods add up exactly. Expenses are voided, never deleted. **P&L**: COGS = actual food cost, labor = wages for worked time, prime cost = COGS + labor, net operating income = revenue − prime cost − operating expenses. The org roll-up refuses locations with mixed currencies (no conversion).
- **House accounts** are org-scoped with a balance from an append-only ledger. A charge needs `payments.house_charge` or a manager approval token, the credit limit is enforced under a row lock (concurrent charges cannot overshoot), tips are charged to the account too, refunds credit it, and a settlement cannot exceed the balance. Lowering a limit below the balance only blocks new charges.
- Multi-location: `org/overview` and `org/pnl` cover only locations where the caller holds the permission.

**ORION Assistant**

- Defaults to a fake model when no API key is configured, so development works without one. The token budget is per organization per month; over budget the assistant answers politely without calling the model.
- Tools the user lacks permission for are not offered to the model at all, and a forced call returns an error. Every tool result carries the data range used, and guest-authored text is delimited as untrusted data. Guest details appear only with the guest permission and are redacted in the logged tool summaries.
- The model cannot write: shift-change and purchase-order drafts are recommendations that a person approves, and approval runs as that person.

**Transfers and MFA**

- Transfers cost lines at the sender's average cost. Sending posts the outgoing movements; receiving posts incoming ones, and any shortfall is a recorded variance on the transfer, not a silent loss. A receipt must cover every line. Cancelling a sent transfer reverses the sender's movements. A destination in another organization is treated as not existing. The commissary flag is a label only.
- MFA (TOTP) is enforced through a session flag set only by password login, so PIN device logins and test sessions are unaffected. Owners and GMs (setting `MFA_REQUIRED_ROLES`) who have not enrolled can only reach the enrollment screens. The TOTP secret is encrypted, recovery codes are hashed and single-use, a used code cannot be replayed, and wrong codes are limited to 5 per 15 minutes. Enrollment shows the secret and an otpauth link as text (no QR image yet).

## R1/R2 screens

**KDS**

- Rejected (non-retryable 4xx) KDS writes are dropped with a toast and a refetch. All-day counts are computed on the device. Modifiers that change the dish (no, without, hold, sub, swap, allergy) show as an uppercase warning. The chosen station is remembered per device and location. While the socket is down the board polls every 5 seconds.
- Device-only waste and prep logging is limited to menu items and today's prep ingredients; prep tasks are created on the desk.

**POS**

- Offline, the order screen shows server state plus the pending outbox, and totals are re-estimated with a TypeScript port of the pricing rules (shared fixture test), labelled "Estimated". Order-taking, send, course changes, cash payment and close queue offline. Void, comp, discount, reopen and refund need a connection and manager approval; card payments need a connection.
- Card reader and drawer ids are stored per device (servers lack the cash-drawer permission).

**Floor and guests**

- Host actions go through the outbox with optimistic updates; "Clear table" stays disabled while a seating is queued. The outbox retries 409 `request_in_progress`. Floor editor snaps to a grid and supports arrow keys.

**Back office**

- Money and quantities use BigInt decimal helpers, never floats. Availability windows are HH:MM; empty means all day. PO PDFs come from an authenticated endpoint as a blob. Counts record only the ingredients entered; approving a count posts ledger adjustments. Plate cost is round-half-up of qty / yield × unit cost.

**Staff and reports**

- The staff app lives at `/me/[locationId]`, phone first. Clock-in sends geolocation or null after 10 seconds; early or unscheduled clock-ins need a manager PIN. Labour settings are described as configurable defaults, not legal advice. The Today dashboard refreshes every 30 seconds against the same time last week. The audit viewer pages by cursor and diffs before/after on the client.

**Follow-ups:** a stale `IdempotencyRecord` after a client disconnect makes replays return 409 until it expires. No screens yet for forecast, draft schedule, finance, transfers, assistant chat or alerts.

## R2 screens, R3 and R4 backends

**Alerts and intelligence screens**

- Alerts, Vault and Forecast are separate desk pages. The server filters each alert by its `view_permission`; the UI only hides pages the person cannot open. Alerts with no executor offer snooze (1, 4 or 24 hours) and "Mark as handled". Approving a suggested purchase order lets the buyer edit quantities first; a line set to 0 is dropped. Host advice (table suggestion, waitlist ETA, no-show badge) is advisory and never blocks seating.
- The assistant chat finds draft cards through the alerts feed (`source=assistant`), renders answers as plain text with a small markdown subset and no links, and falls back to JSON when the stream cannot open. The security page is read-only because there is no recovery-code regeneration endpoint.

**Finance screens**

- The org overview lives at `/org`, outside the location shell. Void is shown as "Delete expense" (the row is kept for audit). House-account charges at the POS are online only and use the manager-PIN approval when the person lacks the house-charge permission. Transfers can start from any location; commissaries are only flagged in the destination list.

**Public surfaces and markers**

- Three kinds of route skip a session. `PUBLIC` guest routes under `public/` are slug- or token-scoped, throttled, cookie-free and exempt from CSRF; each is listed with a reason in `PUBLIC_ENDPOINTS`. The API-key REST API lives under `open/` (Bearer key, scopes, per-key limit). `SIGNED_PARTNER` routes (delivery webhooks, Google Reserve) verify an HMAC signature and answer an unknown store exactly like a bad signature.
- The streaming assistant endpoint no longer 500s when a request carries an Idempotency-Key: streams are not stored and free the key.
- House-account statement entries order by time then id, so two entries in the same instant keep a stable order.

**Online booking and QR ordering (FOH-05, FOH-06)**

- Slug is globally unique and set by an owner or GM. Booking tokens last until a day after the booking; table QR tokens last a year and are revoked by rotating a version. Deposits are authorization holds per cover (released on timely cancel or arrival, captured on late cancel or no-show) and need `booking_max_days_ahead` of 7 or less. Guest QR orders land as unsent lines with source "guest" and wait for a server to confirm unless auto-send is on. Guests cannot pay while an order is unconfirmed.

**Guests (GST-02..05, AI-PULSE)**

- Guest DNA is derived on read; preferences and churn only for guests with marketing consent. Points are net spend (tax and tips excluded) times a per-1.00 rate times the tier multiplier, rounded down; tiers follow lifetime points. A redemption is a capped check discount, with manager approval when the reward requires it. Campaigns need consent, honour quiet hours (21:00 to 09:00 by default) and STOP/unsubscribe, and opt-outs are stored as hashes. Survey comments are untrusted text, never copied into alerts. PULSE win-back creates a draft campaign only.

**Menu intelligence (MNU-06, AI-SAGE, POS-10)**

- The menu matrix uses 28 days of closed checks and needs 50 units. Price suggestions apply to plowhorses only, at most +8% per step rounded up to 25c, as a per-location override, and are approved by an owner or GM. Margin erosion alerts at +8% on a 14-day against 76-day cost. Upsell pairs come from 90 days of closed checks (at least 5 checks and 15% of the base item's checks), top 3 per cart, per-location switch.

**R4 integrations**

- API keys look like `ok_<8 hex>_<token>`, are stored as keyed hashes, shown once, and revoked rather than deleted. Webhooks sign `t=<unix>,v1=<HMAC of "t.body">`, retry at 30 s, 2 m, 10 m, 1 h, 6 h and 24 h, then go dead for a manual redeliver; five dead deliveries in a row disable the endpoint. Accounting builds one journal per finished business day from the end-of-day report, pushes it once under a stable reference, never re-posts a synced day, and shows later changes as variance. Delivery orders with any unmapped item wait for a manager and are never dropped; checks are priced by ORION's menu, not the provider's numbers. Live QuickBooks, Xero, Uber Eats, DoorDash and Google adapters are written but not exercised (they need live credentials, which need the owner's approval).

**Follow-ups:** no screens yet for booking widget, QR table page, loyalty, campaigns, feedback pages, menu engineering, accounting, delivery, partner and API-key management; no ESC/POS print bridge; delivery checks have no external tender yet; a failed deposit capture has no retry job.

## J-02 counter journey and outbox hardening

- **Cash with no open drawer is blocked at the counter, not after the fact.** The POS applies a cash payment optimistically, so a cashier who could open a drawer saw "Paid in full" and the 422 "Open a cash drawer first" only later as a stuck outbox entry. When the tender is cash, the tablet is online, the person has `payments.cash_drawer` and no drawer session is open, the Pay screen shows an alert and disables "Take cash". Offline, or for a role without drawer rights, the server still decides (unchanged).
- **`flush()` asks for another pass instead of dropping the call.** A call made while a run is in flight (a retry or discard of a failed head, or a new entry) now sets a flag and the run goes round again when it ends. A run that stopped on a retryable failure keeps its backoff and is not re-run by the flag, so a down server is not hammered.
- **Persisted entries are flushed when a POS, Host or KDS surface mounts** (`useFlushOnLoad`), not at module load, so the login screens never send a queued write without a session.
- J-10 is shown as the Alerts feed plus Forecast and prep, because the Today dashboard has no intelligence cards. A dashboard briefing is a product change and is left to the owner.
  **Print bridge (INT-04)**
- The architecture's R1 plan (the browser calls the printer's HTTP API) is kept as a possible driver, but printers without HTTP support are served by the bridge now. ORION renders ESC/POS bytes on the server and queues a job; a mini-PC bridge pulls the jobs of one printer over outbound HTTPS with that printer's token, so the restaurant opens no inbound port. One token per printer: the token is shown once, stored as a keyed hash, rotation revokes the old one. Protocol and delivery guarantees: `docs/print-bridge.md`.
- Delivery is at least once: a lease expires after 60 seconds, failures retry after 10 s, 30 s, 2 min and 10 min, and the fifth failure parks the job as failed until a manager retries it. A receipt can therefore print twice if the bridge dies after the paper came out. A POS retry with the same Idempotency-Key never queues a second job. Customer text is stripped of control characters and forced to CP437 so it cannot carry printer commands. The cash drawer kicks for a receipt when the printer is set to and the check has a cash payment. Bridge calls use the existing `SIGNED_PARTNER` marker (bearer token instead of a signature, same 401 for every failure). New permissions: `print.use` (service roles and kitchen) and `print.manage` (owner, GM).
- Delivery orders (INT-07) now have a desk list under Integrations: orders waiting for a decision, in progress and finished; accept, reject with an optional reason, ready and picked up. An order with unmatched items cannot be accepted (the server refuses) and links to the mapping screen.

**Follow-ups:** no screens yet for booking widget, QR table page, loyalty, campaigns, feedback pages, menu engineering, accounting, partner and API-key management; no automatic kitchen chit when a KDS screen is offline (chits print on request); delivery checks have no external tender yet; a failed deposit capture has no retry job.

## Print screens (INT-04, POS-07 frontend)

- **Printers and the print queue are Settings tabs** (`Printers`, `Print queue`), shown to anyone with `print.use`; adding, editing, token rotation and retry buttons need `print.manage`. The bridge token is shown once in the same secret dialog the API keys use, after create and after rotation, and never kept in state afterwards. Cash-drawer kick is a checkbox on receipt printers only; the station picker is on kitchen printers only.
- **Print buttons go through the offline outbox as independent entries.** "Print receipt" (closed, non-voided check on the POS) and "Print chit" (ticket on the KDS) queue a `POST .../print/receipts|chits` with the outbox entry's own Idempotency-Key, so a retry or reload never queues a second job; a deliberate reprint is a new click and a new key. Outbox entries gained `independent`: if the server refuses one (for example no printer is set up) it waits for a person without blocking the check and kitchen writes queued behind it, which would otherwise stop the whole queue. "Sent" means the job reached ORION's print queue, not that paper came out.
- **KDS devices get `print.use`** (backend `KDS_DEVICE_PERMISSIONS` and the mirrored frontend list), so a station with no one signed in can reprint a chit for a ticket on its screen at its own location. It also lets the device see printers and send a test page; it still cannot add or change printers. Say if you would rather keep KDS devices read-only for printing.
  **Follow-ups:** no screens yet for booking widget, QR table page, loyalty, campaigns, feedback pages, menu engineering, accounting, partner and API-key management, printer setup or the print queue; no automatic kitchen chit when a KDS screen is offline (chits print on request); delivery checks have no external tender yet; a failed deposit capture has no retry job.

## Customer display and expo call-out (POS-11, KDS-08)

- **A display is a device kind, paired like the others.** `DeviceKind.DISPLAY` is registered with a one-time code. With no one signed in it gets exactly one permission, `display.view`, at its own location (`DISPLAY_DEVICE_PERMISSIONS`), so it can read the display feed and nothing else, and every write is refused. Managers can also read the feed (preview). Cashiers and servers hold `display.present`.
- **The display shows a pointer, not a copy.** One `CustomerDisplay` row per location says which check was last presented; lines and totals are read live from the check, so the screen cannot show a price the POS does not have. The POS presents a counter check once the server has it (an order still queued offline is not shown) and clears it when the cashier leaves. Table checks are never mirrored.
- **Per location, not per terminal.** With two counter terminals at one location the last one to present wins. Pairing a display to one terminal is not built; it needs a link on `Device` and a choice in the device manager. Logged as a follow-up rather than guessed.
- **Thanks follows payment, then goes idle.** A closed presented check shows the thank-you for 20 seconds (server clock, `THANKS_FOR`), even after the POS clears the display. The loyalty prompt shows the guest's first name, points earned and balance, or an invitation to join when no guest is on the check. Points are earned by a background task after close, so the line "You earned N points" appears only once they have posted; until then the balance alone shows.
- **Realtime without a new coupling.** `orders` publishes `CheckChanged` from its single `_touch` choke point; the new `display` app (above `engagement`, below `reporting`) subscribes and broadcasts on the `display` topic only when the changed check is the presented one.
- **"Ready" means every ticket is bumped.** A counter order is ready when all its tickets at every station, expo included, are done. `Ticket.collected_at` marks the hand-over; collecting is idempotent, refused until ready, and a recalled ticket clears it. Orders older than 12 hours stop showing. Only counter-mode checks appear.
- **Not built:** an audible chime on the expo screen, a per-terminal display pairing, a display idle slideshow or branding.

## Browser print drivers (INT-04)

- **The server still renders and queues every job.** The browser drivers only deliver the bytes the server already rendered, so receipts and chits look identical on every path, the idempotent queue stays the record of what was printed, and the bridge fallback needs no second rendering.
- **Fallback is the job state, not client logic.** A browser claim leases the job; a failed or lost attempt returns it to `queued` for the bridge. A browser-driven printer's new jobs are hidden from the bridge for 20 seconds (`BROWSER_GRACE`) so the bridge does not race the tablet. Policy values live in `printing.services`.
- **Mixed content is detected up front.** An https page never attempts a plain-http printer; it falls back at once instead of waiting for an opaque network error.
- **Not verified on hardware.** The Epson and Star XML formats follow the vendors' documentation and are unit tested only. Documented in `docs/print-bridge.md`; no driver is the default.
- **Not built:** PDF/browser-print fallback (the original sketch in Architecture §8), printer discovery, and automatic chits from KDS.

## J-11 and J-12 journeys (AI-ASSIST-01, FOH-05, FOH-06, GST-03)

- **The offline assistant has one canned skill.** With no Anthropic key the fake LLM answers every question with its offline notice, except "draft a shift" (optionally with a `YYYY-MM-DD`, default next Monday): it calls `draft_shift_change` for an open server shift 17:00 to 22:00 and then says the draft waits for approval. This is what lets the J-11 journey (and a demo) show draft, review, approve with no API key. The real adapter is untouched, and a user without `staff.schedule` is not offered the tool, so the skill stays quiet for them.
- **J-11 asserts who acted.** After approval the shift exists, was created by the approver, and the recommendation records `decided_by`; the audit log holds `assistant.draft_created` and `intelligence.approved` under the same recommendation. A dismissed draft changes nothing. The journey uses Mondays 9 and 10 weeks out and deletes the shifts it made.
- **J-12 plays the card gateway and the worker.** The demo gateway cannot be completed from a browser and the e2e stack runs no Celery worker, so the journey delivers a signed `payment_intent.succeeded` webhook (the way Stripe would), then runs the stored event and the loyalty earn once through the same task code a worker runs (`e2e/support.ts` `runBackgroundWork`). Both are idempotent, so a stack that does have a worker behaves the same. Nothing in the app was changed for this.
- **J-12 seats at the held table of a party of six**, which is one of the big tables no other journey uses, so it can run beside them. It widens the booking hours for the test (a slot is always bookable later today), registers host, POS and KDS tablets, and on the way out revokes those devices and restores the booking settings. The table ends marked clean.

## Email through Brevo (INT-02)

- **Brevo is used through its SMTP relay, not a new adapter.** The email adapter already sends through Django's mail backend, so production needs only `EMAIL_HOST=smtp-relay.brevo.com`, `EMAIL_PORT=587`, `EMAIL_USE_TLS=true` and the SMTP login and key in `EMAIL_HOST_USER` and `EMAIL_HOST_PASSWORD`. The three login settings were added; defaults leave local Mailpit unchanged. Real credentials live in the environment, never in git. Sending to real guests stays behind the outbound allow-list until the owner approves.

## UI redesign: premium desk look, grouped navigation, charts (2026-10-05)

The owner judged the UI not up to a high standard and chose a full redesign. Decisions: keep the navy and coral brand and Inter; larger radii and softer elevation; sidebar grouped into six sections; Recharts for trend and column charts (as Design System 4.9 already named) with hand-built sparkline, bar list and mix bar; Today and Reports lead with headline numbers; a read-only `reports/trend` endpoint feeds the Today charts; an opt-in `seed_demo --history` fills the demo restaurant with 28 days of sales so screens and README screenshots show real data. Tokens and the Design System document changed in the same PR.

## Demo trading history (`seed_demo --history`)

- **Opt-in, so the default seed and the e2e database are untouched.** `python manage.py seed_demo --history [--days N]` (or `make seed-history`) replays N days (default 28) of closed trading for Demo Bistro Downtown, always ending yesterday: Playwright specs assume an empty "today" and nothing 86'd, and nothing here is dated today. The only default-seed change is the bar stools (56 x 56, a column at x=700, 70 apart) so labels fit an 800-wide plan.
- **Real services with the clock frozen, not hand-written rows.** Checks, items with modifiers, send, voids, comps, discounts, card and cash payments (fake gateway), close, refunds, kitchen bumps, drawers, time entries, waste and deliveries all go through their services under `freezegun`, because every service reads `timezone.now()`. Business days, ledger entries, visits, loyalty points and surveys are therefore exactly what the app would have written; no append-only table is touched except through its service. Queued work (stock depletion, points, tickets) runs inline, and outbound webhooks, partner and display handlers and live POS pushes are muted for the replay (events weeks old).
- **Deterministic and idempotent.** One `random.Random(seed)`; the same database gives the same history. Checks carry `external_ref = "demo-history"`; if any exist the command exits quietly (the default seed's synthetic ATLAS rows are not a marker). A failed run leaves a partial history that the marker blocks: drop the local database and reseed.
- **Shape.** 40-160 checks a day (Fri and Sat busiest, lunch and dinner peaks), parties of 1 to 6, dine-in and counter, about 72% card with 15-22% tips, cash with change, a few comps, discounts and voids with reason codes, two refunds, staff shifts via manager-added time entries (so labor % is meaningful), 32 guests with visit and loyalty history, answered surveys, weekly stock deliveries and waste logs, and a fresh ATLAS/VANGUARD/SAGE/PULSE run on the new data.
- **Slow by design.** Each check is about 270 queries (repricing on every change), roughly 0.4 s, so the default 28 days (about 1,900 checks) took 13.5 minutes on the dev VM, not one. Use `--days 7` for a quick fill. Making it faster would mean writing rows around the services, which this project does not do.
- **Not built (needed hacks).** Table seatings (checks use a table label, so floor turn-time charts stay empty), clock-in/out via the live punch flow (past days have no published shifts, so entries are manager-added and flagged edited), guest-answered surveys (the token is only in the sent message, so answers are written to the survey row as the default seed does), and low-stock alerts beyond what ATLAS raises.

## Deployment guide and production bootstrap (2026-10-07) (superseded: removed 2026-11-08, Codespaces only)

- **One server, Docker Compose, Caddy.** The owner asked how to host ORION on a free cloud provider. Free hosts that sleep or expire their database (Render, Railway, Fly.io) cannot run the web app, worker, scheduler, Redis and Postgres reliably, and a kitchen display must be up at service time. `docker-compose.prod.yml` runs the whole stack on one Linux VPS (Oracle Cloud Always Free's Arm VM fits, as does any small paid VPS) behind Caddy, which obtains HTTPS certificates itself. The Next.js frontend already proxies `/api` and `/ws`, so one domain is enough.
- **Files, not MinIO, in production.** Employee documents are encrypted and streamed through Django, so no signed public URLs are needed; a media volume replaces MinIO. S3 can be switched on with the existing `AWS_*` settings later.
- **`create_restaurant` management command.** There was no way to create a real organization without the demo seed. The new command creates the organization, brand, first location and the owner (password from `ORION_OWNER_PASSWORD` or a prompt, never a flag); the owner then enrols two-step sign-in at first login.
- **Not verified on a real server.** The build environment has no Docker, so the production Compose file was only parsed, not run. Going live with real email, Stripe or SMS still needs the owner's explicit go-ahead (CLAUDE.md §2).

## Reservations desk uses the business day (2026-10-07)

- **Bug found by CI, not by a person:** between midnight and the business-day cutoff (04:00 by default) the Reservations desk opened on the next calendar date, and a new booking defaulted to the next quarter hour on that day (a time already past). Bookings are grouped by business day on the server, so a booking made at 01:45 vanished from the list the desk showed. Two journeys (J-05, J-12) failed whenever CI or a developer ran them in that window.
- **Fix:** the desk's "today" is now the location's current business day, and a new booking defaults to the next quarter hour on the real clock when the viewed day is the current business day (otherwise the viewed day at that time of day). `AI-HOST` now steps to the next day if the seeded evening bookings are not on the current business day. Unit tests cover the helpers.

## Render demo blueprint (2026-10-07) (superseded: removed 2026-11-08, Codespaces only)

- **Why:** the owner picked Render for a free demo. Render's free plan has no workers and no shell, so the API container runs migrations, an optional first-owner bootstrap (`create_restaurant`, from env vars, skipped if it already ran), one Celery worker, beat and the web server together via `backend/render-start.sh`.
- **Not for real service:** free database expires, no disk for documents, services sleep. `docs/DEPLOY-RENDER.md` says so and points to the VPS guide. The demo seed is deliberately not used (it has a known password).
- **Unverified:** written without a Render account; first deploy may need a fix.

## Owner password reset for the Render demo (2026-10-09) (superseded: removed 2026-11-08, Codespaces only)

- **Why:** on the free plan there is no shell, and the owner is created only on the first start, so a wrong or later-changed `ORION_OWNER_PASSWORD` left nobody able to sign in.
- **What:** `reset_owner_password` (env-driven, owners only, validated) runs on start only when `ORION_RESET_OWNER_PASSWORD=true`. The sign-in lockout (5 failures per 15 minutes) stays; it is a security rule and is not relaxed for the demo.

## Move off Render to one server with a bootstrap script (2026-10-23) (superseded: removed 2026-11-08, Codespaces only)

- **Why:** the Render free demo could not be made to work reliably (name suffixes, no shell, owner created only once, hours and database limits). The full stack (API, web, Postgres, Redis, worker, beat, media) fits one small VM.
- **What:** `deploy/bootstrap.sh` installs Docker, opens ports, generates `.env.prod`, starts Compose and creates the owner. The free `<ip>.sslip.io` address gives automatic HTTPS without buying a domain.
- **Fixes found while writing it (the stack would not have started):** the backend health check called `/readyz` over plain HTTP with host `localhost`, which Django rejected (not an allowed host) or redirected to HTTPS. `localhost` is now allowed and health paths are exempt from the HTTPS redirect. Django's own HTTPS redirect is off in Compose because Caddy redirects and only Caddy is public.
- **Unverified:** not run on a real server (no Docker in the build environment).

## Managed hosting on DigitalOcean App Platform (2026-10-23) (superseded: removed 2026-11-08, Codespaces only)

- **Why:** the owner wants a managed platform that runs the whole stack from the repo, not a server. DigitalOcean App Platform takes one spec file (`.do/app.yaml`) with services, a worker, a pre-deploy migration job, Postgres and Valkey, at fixed prices and without sleeping. Railway is usage-priced with no one-file setup; Fly.io needs CLI work and has no managed Redis of its own.
- **Routing:** `/api` and `/ws` go to the API and everything else to the website, so cookies are first-party and no address is baked into the website build.
- **Settings change:** `REDIS_TLS_VERIFY=false` skips certificate checks for a `rediss://` URL (cache, realtime layer and Celery), because DigitalOcean's Valkey uses its own certificate authority inside the private network. Default is to verify.
- **`DJANGO_ALLOWED_HOSTS=*` on this platform:** health checks arrive by container IP and the ingress forwards only this app's domain. CSRF trusted origins stay pinned to the app address.
- **Single worker with scheduler (`-B`)** to save an instance; must stay at one instance.
- **Unverified:** no DigitalOcean account in the build environment. Uploaded documents need Spaces (S3) before real use.

## Dependency audit: Twisted CVE-2026-106454 ignored (2026-10-23)
`pip-audit` flagged Twisted 26.4.0 (IMAP wildcard ReDoS in `twisted.mail`, no fixed release). ORION only uses Twisted as an ASGI transport and never imports `twisted.mail`, so it is not reachable. CI ignores this one ID until a fix ships; remove the ignore then. certifi, djangorestframework and pillow were upgraded to their fixed versions.

## Local stack drops MinIO (2026-10-25)
`make up` failed with `pull access denied for minio/mc`: MinIO removed its images from Docker Hub. The dev Compose stack now stores uploads on a shared `media` volume (Django's file storage, as the production Compose file already does) and no longer starts MinIO. S3 storage is still used whenever `AWS_S3_ENDPOINT_URL` or AWS keys are set.

## Dependency audit: more Twisted advisories ignored, filelock upgraded (2026-10-25)
Five more Twisted advisories (conch telnet, IMAP, XML stream, IRC, HTTP header validation) are only fixed in a 26.10.0 release candidate. Twisted is pulled in by `daphne`, a dev-only dependency that is not installed in the production images, so none of these servers run in production. CI ignores those IDs until a stable Twisted ships. `filelock` was upgraded to 4.2.4 for its three advisories.

## Codespaces start-up override (2026-10-25)
In a GitHub Codespace the containers could not connect to each other over the Compose network (TCP to the database timed out), though each published port worked from the host. `docker-compose.codespaces.yml` points the backend, worker, beat and frontend at the published ports through `host.docker.internal`, and trusts the Codespace's forwarded URL for CSRF. `make up-codespaces` and `make seed-codespaces` use it. The normal `make up` is unchanged. Not run with Docker here; verified only that the YAML parses.

## Backend image waits longer for package downloads (2026-10-25)
On a slow Codespace network `uv sync` in the backend image timed out after uv's default 30 s per download. The Dockerfile now sets `UV_HTTP_TIMEOUT=300` and `UV_CONCURRENT_DOWNLOADS=4` for the install step. No effect on image contents.

## `seed_demo` no longer needs dev packages (2026-10-25)
`manage.py seed_demo` crashed inside the production backend image with `No module named 'freezegun'`, because the history replay imported freezegun (a dev-only dependency) at module load. The history module is now imported only when `--history` is passed, so the plain demo seed works in any image. `--history` still needs freezegun and is for local development.

## Codespaces only (2026-11-08)

- **Decision (owner):** hosting is GitHub Codespaces only. Removed Render, DigitalOcean, the VPS installer (`deploy/`, `docker-compose.prod.yml`, `.env.prod.example`), their guides, and the managed-Redis TLS settings added for DigitalOcean. Superseded entries above (VPS guide, Render, DigitalOcean) describe removed files.
- **Follow-up:** a real production setup will need an owner decision again; none exists in the repo now.

## Nepal as the default market (2026-11-08)

- **Decision (owner):** set ORION up on a Nepal basis. New locations default to NPR, `Asia/Kathmandu` and the `en-NP` locale (`ORION_DEFAULT_*` in settings and `.env.example`). Receipts and guest emails show NPR as "Rs".
- **VAT:** the demo menu seeds 13% VAT (Nepal's standard rate) when the location currency is NPR. It is an editable starting point, not tax advice; the owner must confirm the rate and invoicing rules with their accountant.
- **Tests and journeys** stay on USD / New York fixtures: `config/settings/test.py` and the CI e2e job pin them explicitly.
- **Not done (needs owner decision):** week starts Monday in scheduling and reports (Nepal's week starts Sunday, weekly off Saturday); Bikram Sambat calendar; Nepali-language UI (`ne-NP`); eSewa, Khalti and fonepay payments; IRD/CBMS invoice integration. PRD §7 "market/currency" is answered as Nepal.

## Kitchen chits print when no KDS is online (2026-11-08)

- **Rule (POS-07):** when a ticket is created and no kitchen-screen device at the location has been seen in the last 3 minutes, a chit is queued on the station's kitchen printer (or the location's all-stations kitchen printer). With no kitchen printer set up nothing happens, so locations that run on screens alone are unchanged.
- **Why 3 minutes:** a device's last-seen time is refreshed at most once a minute, so 3 minutes tolerates a missed refresh without printing while the screen is fine.
- **Replays:** the chit is keyed by ticket id, so a repeated event never prints twice.
