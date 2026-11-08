# ORION — Product Requirements Document

**Version:** 2.0 (build edition) · **Date:** 2026-10-04 · **Owner:** Swopnil
**Supersedes:** `ORION_RMS_PRD_v1.0.docx` for scope, sequencing and technology. The v1.0 product vision (modules, the seven intelligence domains, target metrics) is kept; its microservices / Kafka / Node stack is replaced by the stack in `03-ARCHITECTURE.md`.

**Companion documents:** `02-DESIGN-SYSTEM.md` · `03-ARCHITECTURE.md` · `CLAUDE.md` (AI agent guide)

---

## 1. Product summary

ORION is an all-in-one restaurant operating system. A conventional RMS stops at POS, menu and maybe reservations. ORION runs the whole business from one data model: front of house, kitchen, inventory and purchasing, staff, guests and loyalty, and money, with an intelligence layer that turns that shared data into forecasts, recommendations and alerts.

**Mission:** remove friction, waste and guesswork from running a restaurant.

**Why it is "more than an RMS":**

1. **One data model.** An order, the ingredients it consumed, the cook who made it, the server who sold it, the guest who ate it and the margin it earned are linked records, not exports between tools.
2. **Intelligence built in.** Seven intelligence domains (ATLAS, NEXUS, HOST, SAGE, VANGUARD, PULSE, VAULT) sit on top of the modules. They start rule-based and grow into ML, but they always propose and explain; humans approve anything risky.
3. **Every role, one product.** Server, cook, host, manager, chef, owner and guest each get a purpose-built surface on the same backend.

### 1.1 Target customers

| Segment | Example | Release where fully served |
|---|---|---|
| Single independent restaurant | 60-seat bistro | R1 |
| Small group (2–10 locations) | Local chain with a central kitchen | R2 |
| Cloud / delivery kitchen | 3 virtual brands, 1 kitchen | R2 |
| Multi-brand group (10–500 locations) | Regional group | R4 |

The data model supports Organization → Brand → Location from day one, so no migration is needed to grow into later segments.

### 1.2 Success metrics

Carried from v1.0, measured per location after 90 days of use:

| Metric | Industry typical | ORION target |
|---|---|---|
| Food waste (% of revenue) | 4–10% | < 2% (R2), < 1.5% (R3) |
| Labor cost (% of revenue) | 30–35% | 25–28% |
| Order error rate | ~8% | < 1% |
| Inventory accuracy (counted vs system) | ~72% | > 95% |
| Table turn time (casual dining) | 65–90 min | 50–60 min |
| Guest return rate, year 1 | ~30% | > 45% |

Product health metrics: POS order submit p95 < 300 ms; KDS ticket visible < 1 s after send; zero lost orders during network outages.

---

## 2. Scope

### 2.1 In scope (all releases)

POS, kitchen display, menu and recipes, inventory and purchasing, tables and reservations, staff and scheduling, guests and loyalty, finance and reporting, the intelligence layer, and the ORION Assistant (natural-language Q&A for managers).

### 2.2 Out of scope (until explicitly re-scoped)

- Native iOS/Android apps. All surfaces are responsive web; POS, KDS and Staff surfaces are installable PWAs.
- IoT hardware (smart scales, temperature probes, RFID). Data model leaves room; no device integration.
- Facial-recognition clock-in, voice ordering, EDI supplier integration.
- Self-hosted LLMs or custom model training infrastructure (MLflow, Ray, GPUs).
- Payroll processing (ORION exports timesheets; it does not pay people).
- Building our own card processing. Card data never touches ORION servers (Stripe handles it).
- Franchise royalty management, multi-currency, on-prem deployment (R4 candidates).

### 2.3 Release plan

Each release is shippable on its own. A release is "done" when every feature marked for it meets its acceptance criteria and the Definition of Done in `CLAUDE.md`.

| Release | Theme | Contents |
|---|---|---|
| **R0 — Foundation** | Skeleton that runs | Monorepo, Docker Compose, auth, tenancy, roles, design-system primitives, CI, seed data |
| **R1 — Run a restaurant** | One location runs fully on ORION | Menu, POS, KDS, payments, tables & floor, reservations & waitlist, inventory & recipes, staff & time clock, manual scheduling, end-of-day reports |
| **R2 — Intelligence** | ORION starts thinking | Rule-based then statistical ATLAS, NEXUS, HOST, VANGUARD, VAULT; purchasing; alerts feed; ORION Assistant v1; multi-location |
| **R3 — Guest experience** | Guests interact directly | Online booking widget, QR table ordering, guest profiles (Guest DNA), loyalty, marketing automation, SAGE menu engineering, PULSE |
| **R4 — Scale** | Groups and integrations | HQ dashboard, brand-level config, delivery platform and accounting integrations, public API, i18n |

Feature IDs below carry their release, e.g. `POS-01 [R1]`.

---

## 3. Users and roles

| Role | Surface | Primary jobs | Sees money? |
|---|---|---|---|
| **Owner / Org Admin** | Manager (web), HQ (R4) | Configure org, view all financials, approve high-risk actions | Yes, all |
| **General Manager** | Manager (web/tablet) | Run the location, approve voids/comps/POs, publish schedules | Yes, location |
| **Shift Manager** | Manager, POS | Run a shift, approve voids, handle issues | Shift-level only |
| **Executive / Sous Chef** | Kitchen Admin (web/tablet) | Menu, recipes, prep, waste, food cost | Food cost only |
| **Line Cook / Expo** | KDS | See and bump tickets | No |
| **Server / Bartender** | POS (tablet) | Take orders, fire courses, take payment | Own sales/tips |
| **Cashier** | POS (counter mode) | Fast counter orders and payment | Own drawer |
| **Host** | Host (tablet) | Reservations, waitlist, seating | No |
| **Staff (any)** | Staff app (phone PWA) | See schedule, request time off, swap shifts, clock in | Own pay only |
| **Guest** | Guest web (R3) | Book, order at table, loyalty | Own orders |

Permissions are enforced on the backend per role per location. A user can hold different roles at different locations. The full permission matrix lives in `backend/apps/accounts/permissions.py` and is documented in `03-ARCHITECTURE.md §6`.

---

## 4. User journeys

Each journey is an end-to-end flow that must work in a single E2E test (Playwright). Journey IDs are referenced by tests as `J-xx`.

### J-01 Dine-in service (R1) — the core loop

1. Host seats a party of 4 at table 12 from the floor map; table turns **Seated**, a timer starts.
2. Server opens table 12 on POS, adds items per seat, picks modifiers ("medium rare", "no onions"), flags an allergy on seat 3.
3. Server sends course 1. Tickets appear on the grill and fry KDS stations within 1 s, the allergy shown in a red band that must be acknowledged.
4. Server holds course 2; fires it from POS when ready (or it auto-fires at a set time).
5. Cooks bump items; when all items on a ticket are bumped, Expo sees it complete and the server's POS shows "Ready".
6. Inventory is depleted per recipe the moment items are sent (not when paid).
7. Server prints/presents the check, splits it by seat, guest 1 pays by card on Stripe Terminal, guests 2–4 split the rest, one in cash.
8. Table turns **Needs cleaning**, then **Available** when the busser taps it.
9. All of it appears in the live dashboard and end-of-day report.

**Failure paths that must work:** network drops mid-order (order queues locally and syncs, see POS-09); card declined (retry or change tender); item 86'd while in cart (POS warns before send).

### J-02 Counter / quick service (R1)

Cashier uses counter mode: number-pad, item grid, no table. Order is paid before it is sent; ticket gets an order number shown on the customer display and KDS. Expo calls the number when complete.

### J-03 Void, comp and discount with approval (R1)

Server voids a sent item. Because it was already sent, POS requires a reason code and a manager PIN. The void is written to the immutable audit log with who, what, why and before/after values. VAULT counts it toward that server's void rate.

### J-04 Opening and closing a shift (R1)

- **Open:** manager logs in, opens the cash drawer with a counted float, reviews today's reservations, prep list and 86 list.
- **Close:** servers run their shift reports (sales, tips, cash owed); manager counts the drawer, records over/short, closes the business day. End-of-day report (sales by category, payment type, voids/comps, labor %, covers) is generated and emailed to owners.

### J-05 Reservation to seating (R1)

Host takes a phone booking (name, phone, party size, time, notes, occasion). Guest gets an SMS/email confirmation and a reminder. On arrival the host checks them in, sees notes ("anniversary", "nut allergy") and seats them; the notes travel to the POS check. No-shows are marked and counted on the guest's record.

### J-06 Walk-in waitlist (R1)

Host adds a walk-in with a quoted wait. Guest gets an SMS with their place; when a table frees up, host taps "Notify" and the guest gets "Your table is ready". Quoted vs actual wait is recorded (feeds HOST later).

### J-07 Receiving and counting stock (R1)

Chef receives a delivery against a purchase order (or ad hoc), enters actual quantities and unit costs; stock and weighted average cost update. Weekly, staff run a count on a phone: tap through storage zones, enter counts; ORION shows variance vs theoretical and the manager approves the count.

### J-08 Building the weekly schedule (R1 manual, R2 assisted)

Staff submit availability and time-off in the Staff app. Manager builds next week's schedule on a drag-and-drop grid that shows projected labor cost and flags conflicts (unavailable, overtime, missing certification, under rest-time minimum). Manager publishes; staff are notified. In R2, "Generate draft" produces a draft from the forecast for the manager to edit.

### J-09 Clocking in and out (R1)

Staff clock in on the POS with their PIN, or in the Staff app when inside the location geofence. Clock-in before the scheduled start (beyond a grace window) needs manager approval. Breaks are tracked. Timesheets are exported as CSV for payroll.

### J-10 Morning briefing with intelligence (R2)

Manager opens the dashboard at 9 am and sees: today's forecast covers by hour (ATLAS), a generated prep list, three suggested purchase orders awaiting approval, a staffing warning ("Saturday dinner looks 20% understaffed vs forecast"), and a VAULT flag ("Server J. has 4x the location's void rate this week"). Each card explains *why* and offers approve / dismiss / open.

### J-11 Asking the ORION Assistant (R2)

Manager types "What were my top 5 wasted items last week and why?" The assistant answers with a short table and a cause summary, citing the data it used. It can draft actions ("Draft a PO for Monday"), but those land as proposals that the manager approves in the normal UI; the assistant never writes to the database directly.

### J-12 Guest books online and orders at the table (R3)

Guest books through the booking widget on the restaurant's site. On arrival they scan a QR code at the table, browse a menu with allergen filters, order and pay from their phone. The order goes to the KDS exactly like a POS order and shows on the server's POS for the table. Loyalty points are added to their profile.

### J-13 Menu engineering review (R3)

Chef opens the SAGE report: each item placed in Star / Plowhorse / Puzzle / Dog by popularity and contribution margin, with recommended actions (reprice, reposition, retire) and the margin impact of each.

---

## 5. Feature specifications

Format: **ID [Release] Name** — description, then acceptance criteria (AC). AC are testable statements; the implementing agent writes tests for each.

### 5.1 Platform & accounts (PLT)

**PLT-01 [R0] Organizations, brands, locations.** Tenancy hierarchy Organization → Brand → Location. Every business record belongs to exactly one Organization and, where relevant, one Location.
- AC: A user of Org A can never read or write Org B data via any endpoint (tested by an automated cross-tenant test suite that hits every endpoint).
- AC: A location has timezone, currency, tax settings, business-day cutoff time (e.g. 04:00).

**PLT-02 [R0] Authentication.** Email + password for back-office users; 4–6 digit PIN for fast POS/KDS switching on a registered device; password reset by email. MFA (TOTP) required for Owner and GM roles [R2].
- AC: Login rate-limited (5 failures / 15 min / account+IP).
- AC: POS PIN login works only on a device registered to that location.

**PLT-03 [R0] Roles and permissions.** Roles in §3, assignable per location. Custom roles [R4].
- AC: Every API endpoint declares the permission it requires; a test fails if an endpoint has none.

**PLT-04 [R0] Device registration.** A GM registers a tablet as a POS terminal, KDS station or Host stand via a one-time code.

**PLT-05 [R1] Audit log.** Append-only log of sensitive actions (voids, comps, discounts, refunds, price changes, permission changes, count approvals, cash drawer events) with actor, timestamp, before/after.
- AC: No API exists to update or delete audit entries; DB role for the app lacks UPDATE/DELETE on the table.

**PLT-06 [R1] Notifications.** In-app notification center, email (transactional), SMS (reservations, waitlist, schedule changes). Providers behind an interface (default: SendGrid-compatible SMTP/API and Twilio).

**PLT-07 [R2] Alerts feed.** Unified, prioritized feed of things needing a human (approvals, intelligence flags, low stock, compliance). Each alert has severity, source, explanation, and actions.

### 5.2 Menu & recipes (MNU)

**MNU-01 [R1] Menu structure.** Menus (e.g. Lunch, Dinner, Bar) → categories → items. Menus have availability schedules (day/time windows) per location.

**MNU-02 [R1] Items.** Name, description, price (per location override), tax category, photo, allergens (14 major allergens list), dietary tags (vegan, vegetarian, gluten-free, halal…), KDS station routing, course (starter/main/dessert/drink), active flag.

**MNU-03 [R1] Modifiers.** Modifier groups with options, each with price delta; required/optional; min/max selections; nested groups (one level); options can link to recipe adjustments (e.g. "add bacon" depletes bacon).
- AC: POS cannot send an item whose required modifier groups are unsatisfied.

**MNU-04 [R1] Recipes.** Each item (and each prep item) has a recipe: ingredient lines with quantity, unit and yield factor. Sub-recipes (e.g. a sauce) are supported to any depth without cycles.
- AC: Theoretical plate cost is computed from current weighted-average ingredient cost and shown on the item.
- AC: Creating a recipe cycle is rejected with a clear error.

**MNU-05 [R1] 86 list.** Mark items unavailable manually or automatically when an ingredient runs out; POS and QR menu reflect it within 2 s.

**MNU-06 [R3] Menu engineering (SAGE).** See §5.10.

### 5.3 Point of sale (POS)

**POS-01 [R1] Order entry.** Touch-first item grid by category, search, seat numbers, quantity, modifiers, item notes, course assignment. Table service and counter modes.
- AC: Adding a common item with no modifiers takes ≤ 2 taps from the category view.

**POS-02 [R1] Tables and checks.** Open checks per table; transfer items between tables/checks; merge tables; transfer table to another server.

**POS-03 [R1] Course firing.** Send, hold, fire, fire-at-time per course.

**POS-04 [R1] Payments.** Tenders: card (Stripe Terminal in person; Stripe Payment Element for QR/online), cash with change calculation, gift card [R3], loyalty points [R3], house account [R2]. Split by seat, by item, evenly, or custom amounts. Partial payments. Tips (pre-set % or custom). Refunds (full/partial) with manager approval.
- AC: A check's payments always sum to its total before it can close; the server enforces this, not just the UI.
- AC: Every payment request carries an idempotency key; retrying never double-charges.

**POS-05 [R1] Discounts, voids, comps.** Configurable discounts (% or amount, item or check level); reason codes; manager approval thresholds configurable per location. All audited (PLT-05).

**POS-06 [R1] Taxes and service charges.** Location tax rates by tax category, tax-inclusive or exclusive pricing, auto-gratuity for parties ≥ N.
- AC: Money is stored as integer minor units (cents); rounding is half-up per line, tested against fixtures.

**POS-07 [R1] Receipts.** Print to ESC/POS network printers via a print bridge (see Architecture §8) and email receipts. Kitchen chits print as a fallback when a KDS station is offline.

**POS-08 [R1] Cash management.** Drawer open with float, pay-ins/pay-outs, blind close, over/short.

**POS-09 [R1] Offline resilience.** If the network or server is unreachable, POS keeps taking orders and cash payments, queues them locally with client-generated IDs, shows a calm "Offline — orders are saved" banner, and syncs when back. Card payments require connectivity (Stripe Terminal offline mode is a later option).
- AC: Pulling the network for 30 minutes during a scripted session loses zero orders and creates zero duplicates after sync.

**POS-11 [R1] Customer display.** A read-only screen facing the customer at the counter. It is a registered device of kind "display" with no staff controls and no sign-in. While the cashier rings up a counter order it shows the live lines, modifiers and total (with any discount, service charge, tax and part-payment); once the check is paid it thanks the customer, says the order number to listen for and shows the loyalty prompt (points earned and balance for a guest on the check, otherwise an invitation to join); a few seconds later it returns to its welcome.
- AC: The display shows exactly the check's server-priced lines and total, and follows changes within 2 s.
- AC: A display device can read only the display feed at its own location: no checks, menu, kitchen or other location, and it cannot change anything.
- AC: The feed carries no staff names, notes or allergy details.

**POS-10 [R3] Upsell suggestions.** Contextual "goes well with" suggestions from SAGE/PULSE, one tap to add.

### 5.4 Kitchen (KDS)

**KDS-01 [R1] Station routing.** Items route to stations by item config (grill, fry, sauté, cold, pastry, bar, expo). Expo sees whole tickets.

**KDS-02 [R1] Live tickets.** Tickets appear in real time (WebSocket), ordered by fire time; show table/order number, server, seat, modifiers, notes, course and elapsed time.
- AC: Ticket visible on the station screen < 1 s (p95) after POS send on a local network.

**KDS-03 [R1] Ticket aging.** Colour by age: green 0–5 min, amber 5–10, orange 10–15, red 15+. Thresholds configurable per station.

**KDS-04 [R1] Allergy acknowledgement.** Allergy-flagged items show a red band and require a tap to acknowledge before they can be bumped.

**KDS-05 [R1] Bump, recall, all-day view.** Bump item or ticket; recall last bumped; "all day" counts per item across open tickets.

**KDS-06 [R1] Prep list & waste log.** Daily prep list (manual in R1, ATLAS-generated in R2) with check-off; waste logging with item, quantity and reason (overproduction, spoiled, dropped, returned) which depletes inventory.

**KDS-08 [R1] Counter order call-out (expo).** A counter order is "ready" when every ticket made for it, at every station including expo, is bumped. The expo screen (a tab on the expo station, or the dedicated `/kds/call` screen) lists ready orders large, oldest first, with their items, and each has "Mark collected". Orders still cooking are listed beside them. A newly ready number is announced to screen readers.
- AC: An order becomes ready only after all its tickets are bumped; a voided item never shows.
- AC: Marking collected removes the order, is safe to repeat, and is refused (422 `order_not_ready`) for an order that is not ready. A recalled ticket puts the order back in "preparing".
- AC: Table checks never appear; the list works on a KDS device with no one signed in.

**KDS-07 [R2] Kitchen pacing (NEXUS).** See §5.10.

### 5.5 Front of house (FOH)

**FOH-01 [R1] Floor plan editor.** Drag-and-drop tables (shape, seats), sections, zones (indoor/patio/bar); multiple floor plans per location.

**FOH-02 [R1] Live floor map.** Table states: Available, Reserved (upcoming), Seated, Ordered, Mains out, Check dropped, Paid, Needs cleaning. Timer and server shown.

**FOH-03 [R1] Reservations.** Create/edit/cancel; party size, time, duration (default by party size), notes, occasion, tags; confirmation and reminder messages; no-show and late marking; capacity rules (max covers per 15 min slot, table combinations).
- AC: The system never double-books a table for overlapping times.

**FOH-04 [R1] Waitlist.** Add walk-in, quoted wait, SMS notify, two-way "reply C to cancel".

**FOH-05 [R3] Online booking widget.** Embeddable widget/page with real-time availability, deposits for configured dates (Stripe), cancellation policy.

**FOH-06 [R3] QR table ordering & pay.** Per-table QR, guest menu with allergen filters, order to KDS, pay at table.

### 5.6 Inventory & purchasing (INV)

**INV-01 [R1] Ingredients.** Name, category, base unit, purchase units with conversions (case of 6 × 1 kg), storage zone, allergens, par level, reorder point, preferred supplier, cost history.

**INV-02 [R1] Stock ledger.** Every stock change is an append-only ledger movement (receive, sale depletion, waste, transfer, count adjustment, prep production). On-hand = sum of movements.
- AC: On-hand for any ingredient can be reconstructed exactly from the ledger.

**INV-03 [R1] Real-time depletion.** Sending an item depletes recipe ingredients × quantity ÷ yield, including modifier adjustments; voiding a sent item reverses it only if marked "not made".

**INV-04 [R1] Suppliers & purchase orders.** Supplier master (contact, lead time, minimum order, order days). Create PO, email PO as PDF, receive against PO (partial receipts, substitutions, price changes). Weighted average cost updates on receipt.

**INV-05 [R1] Stock counts.** Count sessions by zone on mobile, variance report vs theoretical, manager approval posts adjustments.

**INV-06 [R1] Prep production.** Producing a batch of a prep item (e.g. 4 L of sauce) depletes its ingredients and adds the prep item to stock with an expiry.

**INV-07 [R2] Transfers.** Between locations or from a central kitchen.

**INV-08 [R2] Suggested purchase orders (ATLAS).** See §5.10.

### 5.7 Staff & scheduling (STF)

**STF-01 [R1] Employees.** Profile, contact, roles per location, wage rates (per role), certifications with expiry dates, emergency contact, employment documents (encrypted file storage, access logged).

**STF-02 [R1] Availability & time off.** Staff submit recurring availability and time-off requests; managers approve/deny.

**STF-03 [R1] Schedule builder.** Week grid by role/day, drag-to-create shifts, copy last week, templates, projected labor cost and labor % vs sales forecast (manual forecast in R1), conflict warnings (availability, overtime threshold, minimum rest between shifts default 10 h, expired certification). Publish notifies staff.

**STF-04 [R1] Shift swaps & open shifts.** Staff offer/claim shifts; manager approval.

**STF-05 [R1] Time clock.** Clock in/out and breaks via POS PIN or Staff app with geofence; early clock-in approval; manager edits audited.

**STF-06 [R1] Timesheets & tips.** Weekly timesheets with regular/overtime split (rules configurable per location), tip pooling rules (by hours, by role points), CSV export (generic + Gusto/ADP column presets).

**STF-07 [R2] Assisted scheduling (VANGUARD).** See §5.10.

### 5.8 Guests & loyalty (GST) — mostly R3

**GST-01 [R1] Guest records.** Name, phone, email, notes, allergies, tags, visit history (from reservations and linked checks), no-show count. Created by host or POS.

**GST-02 [R3] Guest DNA.** Unified profile merging reservations, checks, QR orders and loyalty; favorite items, average spend, visit frequency, preferred section/server; consent flags for marketing.

**GST-03 [R3] Loyalty.** Points per currency unit, tier rules (Bronze/Silver/Gold/Obsidian), rewards catalog, redemption at POS and QR checkout, works across all locations of the org.

**GST-04 [R3] Campaigns.** Segment builder (e.g. "visited 3+ times, not in 45 days"), email/SMS campaigns, automated triggers (birthday, win-back, post-visit feedback), unsubscribe handling.

**GST-05 [R3] Feedback.** Post-visit 2-tap rating + comment link; low ratings alert the manager.

**GST-06 [R1] Privacy.** Export and delete a guest's personal data on request (GDPR/CCPA); deletion anonymizes rather than breaks financial records.

### 5.9 Finance & reporting (FIN)

**FIN-01 [R1] End-of-day report.** Sales (gross, discounts, net, tax, tips) by category, item, server, payment type, channel; voids/comps; covers and average check; labor hours and labor %; cash over/short.

**FIN-02 [R1] Live dashboard.** Today vs same day last week: sales, covers, open checks, average ticket time, labor %, top items, 86 list.

**FIN-03 [R1] Report exports.** CSV for every report; PDF for EOD.

**FIN-04 [R2] Food cost.** Theoretical vs actual food cost % by period, variance by ingredient.

**FIN-05 [R2] P&L lite.** Revenue, COGS (actual), labor, manually entered operating expenses → prime cost and simple P&L by period and location.

**FIN-06 [R4] In-house accounting.** ORION keeps its own double-entry books (owner decision 2026-10-06): a chart of accounts per organization (restaurant default seeded), balanced journal entries per location, automatic posting of each closed business day's sales journal and of operating expenses (a void posts a reversal), manual entries and reversals, period locks, and reports (trial balance, profit and loss, balance sheet, general ledger) with CSV export. Ledger rows are append-only. QuickBooks Online / Xero daily journal sync (INT-08) stays as an optional export of the same daily journal, not the main path.

### 5.10 Intelligence layer (AI)

The seven domains from v1.0, re-scoped to what can be built and trusted incrementally. Rules for all of them:

- Every output is a **recommendation with an explanation** (what data, which rule or model, confidence). Nothing silently changes prices, orders stock, or publishes schedules.
- Each domain has a **v1 that is rule-based or statistical** and only moves to ML once there is enough data and an evaluation showing it beats v1.
- Recommendations go to the alerts feed (PLT-07) or inline in the relevant screen, with approve / dismiss / snooze; dismissals are recorded as feedback.

| ID | Domain | v1 (R2 unless noted) | Later |
|---|---|---|---|
| **AI-ATLAS** | Demand & inventory | Item-level forecast by day and hour from trailing same-weekday averages with holiday/weather adjustments; prep list generation; suggested POs from forecast usage vs on-hand, par and lead time | Gradient-boosted model per location once ≥ 90 days of data |
| **AI-NEXUS** | Kitchen orchestration | Course pacing (auto-fire suggestions), station load display, cook-time tracking per item, alerts when a ticket will miss its target | Learned cook-time estimates, sequencing suggestions |
| **AI-HOST** | FOH intelligence | Table suggestion for a party (fit, section balance), predicted table turn by party size/daypart, no-show risk score from guest history and lead time, waitlist ETA from live turns | Trained no-show model |
| **AI-SAGE** [R3] | Menu & pricing | Menu engineering matrix, margin alerts when ingredient cost moves, price-change suggestions with projected impact | Elasticity estimates |
| **AI-VANGUARD** | Workforce | Draft schedule from forecast covers × labor standards (covers per server-hour etc.) satisfying hard constraints (availability, rest, certifications, overtime caps) | Preference learning, burnout risk |
| **AI-PULSE** [R3] | Guests | RFM segmentation, churn-risk flag, favorites, campaign audience suggestions | CLV prediction, recommendations |
| **AI-VAULT** | Money & loss | Rule-based anomaly flags (void/comp/discount rate vs location baseline, cash over/short patterns, refunds after close, inventory shrinkage beyond waste), daily reconciliation of payments vs checks | Statistical anomaly detection |

**AI-ASSIST-01 [R2] ORION Assistant.** Chat panel in the Manager surface. Uses an LLM with tools that call read-only, permission-scoped query functions (sales, items, waste, labor, inventory, reservations). Answers cite the data range used. Can create *draft* actions (PO, schedule change, campaign) that require normal approval.
- AC: The assistant can only see data the asking user can see (enforced by the tool layer, tested).
- AC: The LLM has no write path to the database; tool calls that mutate only create drafts.
- AC: Every conversation and tool call is logged for audit.

### 5.11 Integrations (INT)

| ID | Release | Integration | Purpose |
|---|---|---|---|
| INT-01 | R1 | Stripe (Terminal + Payment Element + webhooks) | Card payments, refunds, payouts |
| INT-02 | R1 | Email provider (SendGrid or SMTP) | Receipts, confirmations, reports |
| INT-03 | R1 | Twilio | SMS for reservations, waitlist, schedules |
| INT-04 | R1 | ESC/POS printers via print bridge | Receipts, kitchen chits |
| INT-05 | R2 | Weather API (Open-Meteo) | ATLAS forecast features |
| INT-06 | R2 | Anthropic Claude API | ORION Assistant, text generation |
| INT-07 | R4 | Uber Eats / DoorDash | Order injection, menu sync |
| INT-08 | R4 | QuickBooks Online / Xero | Optional export of the in-house ledger's daily journal (FIN-06) |
| INT-09 | R4 | Google Reserve | Bookings from Google |
| INT-10 | R4 | Public REST API + webhooks | Third-party developers |

Every integration lives behind an adapter interface with a fake implementation used in tests and local dev.

---

## 6. Non-functional requirements

| Area | Requirement |
|---|---|
| Performance | API p95 < 300 ms for POS/KDS endpoints; dashboard first load < 2 s with 90 days of data; KDS update < 1 s |
| Availability | 99.9% monthly for cloud; POS keeps working offline (POS-09) |
| Security | OWASP ASVS L2 baseline; TLS everywhere; secrets in env/secret manager; no card data stored (Stripe tokens only); PII fields encrypted at rest where sensitive (documents, DOB) |
| Privacy | GDPR/CCPA export & delete (GST-06); marketing consent tracked; data retention settings |
| Accessibility | WCAG 2.2 AA; touch targets ≥ 44 px (≥ 56 px on POS/KDS); full keyboard support on web back-office |
| Localization | All strings via i18n framework from R0; English only until R4; dates/currency formatted per location locale |
| Data integrity | Money as integer minor units; ledgers append-only; all multi-row writes in transactions; idempotency keys on order and payment creation |
| Browser support | Last 2 versions of Chrome, Edge, Safari (iPadOS 16+), Firefox |
| Observability | Structured logs, error tracking (Sentry), request tracing IDs, health checks |

---

## 7. Assumptions, risks and open questions

**Assumptions (defaults chosen for this document; change them by editing this section):**
- Primary market is Nepal (NPR, Asia/Kathmandu, 13% VAT as an editable starting point; owner decision 2026-11-08); everything is configurable per location. Tip and labor-rule presets are not authoritative for any jurisdiction.
- Card processing is Stripe only through R3.
- Hardware: iPads / Android tablets for POS and KDS, network ESC/POS printers.

**Risks:**
- *Scope.* The vision is enormous. Mitigation: strict release gates; nothing from a later release is started until the current one meets its AC.
- *Offline POS correctness.* Highest technical risk in R1. Mitigation: client-generated IDs, idempotent sync, dedicated test suite.
- *Intelligence trust.* Bad recommendations erode trust fast. Mitigation: explainable rule-based v1s, approval gates, feedback capture.

**Open questions for the owner:**
1. ~~Target market and currency~~ Answered: Nepal (NPR). Still open: Nepali-language UI, Bikram Sambat dates, eSewa/Khalti/fonepay, Sunday week start.
2. Is ORION a SaaS for many restaurants, or for one specific restaurant group first? (Multi-tenant assumed.)
3. Brand name/logo direction beyond the colours in the design system?

---

## 8. Glossary

**Cover** — one diner. **86** — out of stock. **Expo** — expediter, the station that checks complete tickets. **Fire** — tell the kitchen to start a course. **Par level** — target on-hand quantity. **Yield factor** — usable output ÷ raw input. **Theoretical cost** — what ingredients should have cost per the recipe; **actual** — what the ledger says was used. **RevPAS** — revenue per available seat (per hour). **Prime cost** — COGS + labor. **Business day** — the operating day, which ends at the location's cutoff (e.g. 04:00), not midnight.
