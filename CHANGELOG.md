# Changelog

All notable changes to **AI Supply Chain** (the AI Supply Chain Management System).

## [1.7.0] — 2026-12-30 · WP-004 lifecycle core & ASC-F013/F014/F018/F019 integrity

### Added
- **Product lifecycle profiles** (`product_lifecycle`, 8 seeded profiles: chilled/ambient food, cement, power tools,
  plant, digital licence) — shelf life, best-before, warranty months, service life, storage condition,
  temperature range, hazmat class, recyclable/repairable, end-of-life plan. `GET /api/products/{id}/lifecycle`
  returns profile + batches (with remaining days, expired/remaining qty) + recalls + `open_recall`.
- **Batch/serial lots** (`stock_batches`): seeded cement lots CEM-2601-A (expires +12d) and -B (+75d);
  `GET/POST /api/stock-batches`.
- **Allocation engine** (`engines.allocate_batches`): FEFO / FIFO / LIFO, excludes expired, recalled, blocked
  and exhausted lots. `POST /api/inventory/allocate` is atomic under `BEGIN IMMEDIATE` (all-or-nothing; batch
  reservations + `reservations` rows), `POST /api/reservations/{id}/release`.
- **Recall propagation** (`recalls`): `POST /api/recalls` (product or lot level) blocks matching lots, releases
  their reservations, blocks stock fulfilment via batch-aware availability, and forces returns of recalled
  products to quarantine; close recall endpoint.
- **ASC-F013 fixed:** cumulative refund invariant enforced atomically inside one `BEGIN IMMEDIATE` transaction
  (recomputes prior refunds and inserts under the write lock) — qualified by a two-connection threaded race test
  with different idempotency keys (total refunded == line value; no duplicates).
- **ASC-F014 partial:** versioned jurisdiction profiles (`jurisdictions`: UK CRA 2015 30-day faulty remedy,
  EU 14-day withdrawal + faulty remedy, US-CA) with source, effective date and version; statutory basis returned
  on every assessment; EU withdrawal right supersedes commercial policy within window.
- Fulfilment stock availability now batch-aware: expired/recalled/reserved batch qty is not sellable.
- Tables 40 → 45; endpoints 86 → 95; tests 219 Python (+13 in `test_lifecycle.py`).

### Honest limitations
- Product lifecycle UI, batch allocation UI, jurisdiction selector and recall console are API-first only.
- Jurisdiction rules are demonstration data (not legal advice) and cover 3 profiles only.
- No hosted backend/auth/tenancy/licence (OD-001 still open); no live ecosystem endpoints.

## [1.6.1] — 2026-12-30 · Integrity & safety hardening (ASC-F001–F012 reconciliation)

### Fixed / changed
- **ASC-F001 (confirmed → fixed):** wrong-item returns no longer auto-restock. Refund entitlement (100% statutory
  ground) is separated from disposition: faulty/warranty/transit-damage/recall/**wrong-item**/customer-damage all
  route to **quarantine** (identity, condition, safety and shelf-life verification required before release).
  Only unopened change-of-mind/commercial returns auto-restock.
- **ASC-F002 (confirmed → fixed):** statutory refund floors are protected — five `return_refund_*` statutory keys
  cannot be set below 100% via `POST /api/policies` (422); ordinary change-of-mind/commercial percentages remain
  configurable (demonstration defaults, jurisdiction note).
- **ASC-F003 (confirmed → mitigated):** refund cap against the original line value is enforced; returns accept
  an `idempotency_key` backed by a UNIQUE partial index, so concurrent/duplicate submissions replay the existing
  return instead of issuing a second refund.
- **ASC-F004 (not confirmed):** quarantined qty never enters inventory `on_hand`, so it cannot appear in stock
  options, fulfilment, transfers, donation or recycling without an authorised `quarantine resolve`. Regression
  test added.
- **ASC-F005 (confirmed → mitigated):** scorecards now expose `verified_share` and `confidence` (low when fewer
  than 40% of evidence is platform-verified); self-declared claims flagged.
- **ASC-F006 (confirmed → labelled):** price history rows carry `data_class=synthetic_seed` with explicit
  "SYNTHETIC seeded snapshot — NOT observed market data" notes; alerts state the modelled/synthetic source.
- **ASC-F007 (mitigated):** integration invoke responses now carry `inference_source=deterministic_local_fallback`,
  `external_inference_performed=false`, `genesis_reasoning_used=false`.
- **ASC-F011 (confirmed → mitigated):** returns carry `refund_execution=recorded_not_paid`; refunds are records
  only, never payment execution.
- **ASC-F012 (confirmed → fixed):** listings gain `reconciled_at` / `external_ref`; duplicate open resell listing
  for the same reference is prevented; `POST /api/recommerce/{id}/reconcile` records sold (requires external_ref) /
  withdrawn / stale, and refuses re-reconciling closed listings.
- **ASC-F008/F009/F010 (confirmed → blockers):** no hosted backend/auth/tenancy; **no repository licence added**
  (owner decision recorded in `docs/OWNER_DECISIONS.md`; no inference from AGPL siblings).
- Tests: `backend/tests/test_integrity.py` (10 new — 206 total) and 1 new in-app JS check (113 total).
- Endpoints 85 → 86 (+ `POST /api/recommerce/{id}/reconcile`); version 1.6.1.

### Honest limitations (unchanged)
- Faulty/withdrawn statuses are still permissive for sold listings until marketplace APIs exist.
- No payment provider connected; no external listing publication.
- No live ecosystem endpoint; federation remains adapter-defined.
- UI for supplier scorecards/onboarding, price alerts and integration centre remains API-first.

## [1.6.0] — 2026-12-30 · Hardening, supplier intelligence, price alerts & federation contracts

### Added / changed (WP-ASCM-001 · 002 · 003 · 007/008 artefacts)
- **Returns hardening**: 13 editable return policies (refund % by ground/condition, `return_approval_limit`,
  `allow_external_listings`, `price_alert_threshold_pct`). Return grounds: change of mind, faulty, warranty,
  transit damage, customer damage, recall, wrong item, commercial. Statutory grounds refund per policy
  regardless of condition and route to **quarantine** (`stock_quarantine`, QUA codes) — never straight to
  stock/resale/donation/recycling. Refund base is the original transaction price (sales-order item or explicit
  price or sale price — **never inventory cost**), capped by prior refunds on the same line, gated by approval
  limit (`pending_approval` → `POST /api/returns/{id}/approve|reject`), recorded only (no payment initiated).
  Quarantine resolution: restock · repair · refurbish · resale · donate · recycle · dispose.
  Listings now carry `published` (0 = internal record only) and `basis` (methodology note); external publication
  only when `allow_external_listings` is authorised.
- **Supplier onboarding & scorecards**: `supplier_applications` (SA- codes, qualification checks, decisions) and
  `supplier_scorecards` snapshots; versioned methodology `ascm-supplier-scorecard/1.0` with per-metric evidence,
  weights, A–D grades and explicit uncertainty for self-declared claims.
- **Price intelligence**: `price_history` (58-offer 30-day baseline) and `price_alerts` (seeded + scan);
  scan detects ±5% offer moves, offers expiring within 14 days and market moves ≥ 8%; acknowledge/dismiss.
- **Federation contracts (honest)**: `ecosystem_systems` registry (11 systems; GitHub metadata verified for
  Genesis, Agent Bridge and agent-bridge-comm — Python, AGPL-3.0-only), `integration_contracts()` manifest,
  `ping_integration_system()` (connected=false, adapter_defined), `invoke_integration()` with deterministic local
  fallbacks and `integration_outbox` where consequential actions are `queued_not_executed`.
- Tables 33 → 40; endpoints 67 → 85; tests 196 Python (+ 112 in-app JS checks).
- Runtime patch: wrong-item grounds restock (100% refund) while faulty/warranty/transit/recall/customer-damage quarantine.

### Honest limitations
- No live Genesis / Agent Bridge / Agent Bridge Comm service endpoints are configured; repository metadata was
  verified via GitHub but functional cross-repository execution is NOT demonstrated.
- Refunds and listings are record-only; no payments or external marketplace publications are performed.
- UI for supplier scorecards/onboarding, price alerts and integration centre is API-first in this increment.

## [1.5.0] — 2026-12-30 · Returns & recommerce (circular economy)

### Added
- **Returns (RMA)** (`returns` table — 33 tables total): condition-based assessment in `engines.return_assessment()`
  — **new** → 100% refund + restock (stock movement in), **opened** → 90% refund + resell listing,
  **damaged** → 50% refund + recycle (or donate for non-recyclable food). Refund defaults to the product sale
  price, falling back to inventory unit cost; validation for unknown products, quantities and conditions.
- **Surplus detection** (`engines.surplus_options()`): inventory held above a location's maximum stock produces
  four scored circular options — **resell · reuse · donate · recycle** — each with recovery value, CO₂ saved and
  landfill diverted; the best-recovery option is recommended (e.g. OSB boards → reuse £1,512; drill bits → resell).
  Two seeded surplus lines: 140 OSB boards at Bolton, 16 drill bit sets in the Returns Bay.
- **Recommerce listings** (`recommerce_listings` table): resold, reused, donated, recycled and returned-stock
  listings with asking price, recovery estimate, channel and status; seeded listing `RC-…-0001` on eBay.
- **Actions & APIs**: `GET/POST /api/returns`, `POST /api/surplus/{id}/act`, `GET /api/surplus`,
  `GET /api/recommerce` (67 endpoints). Events `ReturnProcessed`, `SurplusResold`, `SurplusReused`,
  `SurplusDonated`, `SurplusRecycled`.
- **Recommerce workspace** (14 workspaces): KPI strip (surplus lines, recoverable value, returns, CO₂ avoided),
  surplus cards with four action tiles, returns history, recommerce listings; New return (RMA) sheet.
- Seeded return `RET-…-0001` (5 hi-vis vests restocked, £62.50 refund) and two surplus inventory rows.
- Tests: `backend/tests/test_recommerce.py` (16 new tests — 179 total) and 9 new in-app JS checks (109 total).

### Changed
- Version 1.5.0 across backend, report, docs and landing; counts updated (33 tables, 67 endpoints, 14 workspaces).

## [1.4.0] — 2026-12-30 · Framework contracts & call-off pricing

### Added
- **Framework contracts** (`contracts` table — 31 tables total): locked unit price, committed quantity, called-off
  quantity, start/end dates, delivery-included flag and notes; effective status derives active / exhausted / expired.
  Three seeded contracts: SteelCore I-beam (120 t @ £842.80, 110 t called off), FreshFarm coffee (240 bags @ £13.80),
  PlantHire excavator rate card (60 days @ £142.00).
- **Call-off engine**: `POST /api/contracts/{id}/calloff` raises a purchase order at the contract rate, evaluates the
  policy engine (auto-approve vs approval queue), schedules a shipment when approved, draws down the commitment,
  marks the contract exhausted at zero and emits `ContractSigned` / `ContractCalledOff` events.
- **Contract option in fulfilment quotes**: active contracts with enough remaining volume appear as a `contract`
  source (badges: Contract · Price locked) and compete on the same score; sales-order fulfilment can call off
  against the contract and draw it down automatically.
- **Advice rule**: `USE_CONTRACT` (“Use contract”) takes priority in market intelligence whenever an active contract
  covers the requested quantity; falls back to Buy bulk / Lock price / Wait etc. when the volume is short.
- **Contracts workspace** (13 workspaces): KPI strip (active, remaining commitment, called off, expiring ≤ 30 days),
  contract cards with usage bar, remaining value, expiry countdown, notes; New contract form and Call-off sheet.
- APIs: `GET /api/contracts`, `POST /api/contracts`, `POST /api/contracts/{id}/calloff` (62 endpoints total).
- Tests: `backend/tests/test_contracts.py` (15 new tests — 167 total) and 12 new in-app JS checks (100 total).

### Changed
- Version 1.4.0 across backend, report, docs and landing; counts updated (31 tables, 62 endpoints, 13 workspaces).
- Demo/frontend: rental & subscription products bypass the fleet-count stock rule in the in-browser engine too.

## [1.3.0] — 2026-12-30 · Rental & subscription commerce

### Added
- **Rental / hire commerce** (`commerce_type: rental`): 4 hire lines (mini excavator per day, scaffold tower per week,
  electric scissor lift per week, concrete mixer per day) from PlantHire Direct and ToolMart's hire counter.
  - Hire options carry a refundable deposit, per-day late fee, computed start/return dates and hire-delivery shipment.
  - `rental_agreements` table (30 tables total), `GET /api/rental-agreements`, `POST /api/rental-agreements/{id}/return`
    (late-fee and optional damage-fee calculation, deposit refund), events `RentalBooked` / `RentalReturned`.
  - Rental fulfilment ignores fleet count as hire periods (3 machines can be hired for 5 days).
- **Subscription commerce** (`commerce_type: subscription`): Daily Milk Round (weekly, cold chain), RoastWorks Coffee
  Subscription (monthly), PPE Box Subscription (monthly).
  - `subscriptions` table with interval, next-delivery date, delivery counter, pause/resume/cancel;
    `GET /api/subscriptions`, `POST /api/subscriptions/{id}/status`, `POST /api/subscriptions/{id}/deliver`
    (raises the next purchase order + shipment, advances the schedule, respects policy approvals).
  - Events `SubscriptionCreated` / `SubscriptionDelivered` / `Paused` / `Resumed` / `Cancelled`.
- Two new channels: **Hire desk** and **Subscription store** (12 channels).
- Market signals for all 7 new products (43 signals).
- Commerce workspace gains **Rental agreements** and **Subscriptions** sections with Mark returned,
  Deliver next, Pause / Resume / Cancel actions; new sales-order lines support rental and subscription products.
- Sequential order codes now derive from the current year (`RA-YYYY-000N`, `SUB-YYYY-000N`).
- Tests: `backend/tests/test_rental_subscription.py` (18 new tests — 152 total) and 10 new in-app JS checks (88 total).

### Changed
- Version 1.3.0 across backend, report, docs and landing; counts updated (30 tables, 59 endpoints).

## [1.2.0] — 2026-12-30 · Market intelligence release

### Added
- **Market price intelligence & buying advice**
  - `market_signals` table (28 tables total): 30-day and 90-day price movement, 30-day forecast, volatility,
    confidence, liquidity and a market note for all 36 products.
  - Deterministic 30-day price-index series and six recommendations in `engines.price_advice()`:
    **Buy now**, **Wait**, **Lock price**, **Buy bulk**, **Use alternative**, **Source locally** — each with
    plain-language reasons.
  - Advice rules combine market signals with live sourcing facts: urgency (≤ 2 days), reachable volume price
    breaks, rising/volatile markets, easing markets, cheaper compatible substitutes (≥ 1.5%) and near-local
    suppliers (≤ 25 km, ≤ 4% premium).
  - `GET /api/market/signals` and `GET /api/market/advice?product_id&qty&required_by` (54 endpoints total).
  - Every `GET /api/fulfilment/options` quote now embeds an `advice` block.
  - Commerce workspace shows a Market intelligence card: label, 30-day change pill, forecast, volatility,
    sparkline of the price index, 90-day change, confidence and reasons.
  - Hi-Vis Vest gains an 8% volume price break at 40 units so retail bulk advice is demonstrable.
- Tests: `backend/tests/test_market.py` (20 new tests — engine rules, service advice cases, API) and 8 new
  in-app JS checks (78 total).

### Changed
- Version 1.2.0 across backend, report, docs and landing page; test counts and endpoint/table numbers updated.

## [1.1.0] — 2026-12-30 · All-commerce release

### Added
- **All-commerce layer** (`backend/ascm/commerce.py`, `frontend/demo-commerce.js`, `frontend/views-commerce.js`)
  - 10 sales channels: local shop / POS, online store, Amazon (FBA), Amazon (seller fulfilled), eBay, Etsy,
    wholesale / B2B, trade counter, phone / account order, food delivery marketplace.
  - 13 marketplace listings across Amazon (FBA), Amazon Fresh, eBay and Etsy connectors.
  - Food rules: cold-chain capability checks and remaining shelf-life validation against delivery windows.
  - Digital goods: instant delivery, no shipping, zero ETA.
  - Labour & trades: vetted worker pool (8 workers) with skills, certifications (CSCS, JIB, Driving Licence,
    Food Hygiene…), day rates, ratings and availability; skill + certification matching; booking blocks a worker
    from further quotes.
  - Transport & delivery services: 8 services (parcel, same-day courier, pallet, freight, cold chain, food
    courier, digital delivery, labour visit) with base + per-km pricing, speed, CO₂ and capacity.
  - **Fulfilment engine**: for any product × channel compare stock (warehouse/shop), supplier purchase order,
    dropship, marketplace listing, instant digital, labour booking and transport — scored on cost 45%,
    speed 20%, quality 20%, risk 10%, sustainability 5% with due-date lateness penalties.
  - **Sales orders**: mixed-item orders across all commerce types with channel fees (0–25%), true margin,
    an AI fulfilment plan per line and one-tap fulfilment (stock deduction + movement, purchase orders with
    policy checks, marketplace purchases, digital delivery records, worker bookings, shipments).
  - New API endpoints: `/api/channels`, `/api/marketplace-offers`, `/api/workers`, `/api/labour-bookings`,
    `/api/delivery-services`, `/api/commerce/summary`, `/api/fulfilment/options`, `/api/sales-orders`,
    `/api/sales-orders/{id}`, `POST /api/sales-orders`, `POST /api/sales-orders/{id}/fulfil`,
    `POST /api/workers/{id}/book`, `POST /api/workers/{id}/release`.
  - New workspaces: **Commerce** (fulfilment options, channels, sales orders) and **Labour & services**
    (worker pool, bookings).
- CI workflow (`/.github/workflows/ci.yml`), `Dockerfile`, `Makefile`, `.gitignore`, `CHANGELOG.md`.
- GitHub Pages landing page (`index.html`) linking the offline app and public report.

### Changed
- Schema expanded from 20 to 27 tables; REST API from 39 to 52 endpoints; 12 front-end workspaces.
- On-time reliability KPI now weights suppliers with catalogue offers only (no more >100% display).
- Negative currency formatting uses `-£x.xx` instead of `£-x.xx`.
- Report, docs and version strings unified at 1.1.0.

### Tests
- 114 Python tests (engines, service, commerce, API, live HTTP server) and 70 in-app JavaScript checks
  (syntax, demo-engine parity with Python, commerce flows, rendering of all 12 views).

## [1.0.0] — 2026-12-30 · Initial release

- Procurement stack: 7-agent requirement analysis, spec matching, total landed cost, composite scoring,
  policy engine, reverse-auction RFQs, approvals, purchase orders, goods receipt, stock movements.
- Inventory replenishment (EOQ, lead-time demand, 5 automation modes), logistics (shipments, CO₂, route
  optimiser), robotics fleet with safety guards, IoT devices, 19-protocol matrix, adaptive link selection.
- Digital twin: supplier failure, route disruption, demand spike and price shock simulations.
- Governance: editable policies, approvals queue, events, audit log, technology/IP maturity register.
- Front end: mobile-first SPA with offline in-browser demo engine; single-file panel + standalone report.
- 84 Python tests + 53 in-app JS checks at release.
