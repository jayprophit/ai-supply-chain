# Changelog

All notable changes to **AI Supply Chain** (the AI Supply Chain Management System).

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
