# ASCM — AI Supply Chain Management System

A full-stack, dependency-free supply-chain system for **all commerce types** — local shops, online stores, marketplaces (Amazon/eBay/Etsy-style), food, digital, labour & trades, transport/delivery services, construction materials — with procurement, reverse auctions, inventory, logistics, a robotics fleet and a disruption digital twin. Built from the Genesis supply-chain planning thread.

- **Backend:** Python 3 stdlib + SQLite. Pure decision engines, service layer, REST API, static hosting.
- **Front end:** mobile-first SPA (vanilla JS + CSS design system) that runs against the Python API or an offline JavaScript demo. The demo uses sample records and does not enforce the backend dispatch and returns transactions.
- **Public report:** [`docs/PUBLIC_REPORT.md`](docs/PUBLIC_REPORT.md) · standalone HTML in `dist/ascm-public-report.html`.
- **Offline interactive panel:** `dist/ascm-panel.html` (single file, no server needed).

**Version 1.7.0** · Python tests and Node lifecycle view checks · zero dependencies

## Quick start

```bash
cd backend
python3 run.py --port 8787 --reset
# open http://127.0.0.1:8787
```

Open `frontend/index.html` directly (or `dist/ascm-panel.html`) to use the offline demo engine — no server required.

## Tests

```bash
cd backend
python3 -m unittest discover -s tests -v
```

Coverage: spec matching, landed cost, scoring, policy decisions, inventory economics, routing, protocol selection, service workflows (analysis, RFQ, auction, award, approvals, receipts, replenishment, twin, robotics), all-commerce fulfilment (channels, marketplaces, cold chain, digital, labour, transport, sales orders), and the live HTTP server. Run `node tools/test_lifecycle_view.js` from the repository root for the separate JavaScript lifecycle checks.

## Project layout

```
backend/
  run.py                    entry point (python3 backend/run.py --port 8787 --reset)
  ascm/
    db.py                   schema (45 tables) + connection helpers
    seed.py                 realistic UK construction dataset
    geo.py                  haversine distance
    engines.py              pure decision engines (no I/O)
    service.py              orchestration, workflows, events, audit, digital twin
    api.py                  stdlib HTTP API (95 endpoints) + static file server
    commerce.py             all-commerce mixin: channels, marketplaces, fulfilment, sales orders, workers
    errors.py               shared ServiceError
    seed_commerce.py        commerce seed: channels, marketplace offers, workers, delivery services, sales orders
  tools/export_demo.py      snapshot seed → frontend/demo-data.js
  tests/                    unittest suites (engines / service / api)
frontend/
  index.html                app entry (served by backend or opened directly)
  styles.css                dark design system
  report.js                 public report content
  demo-data.js              generated seed snapshot
  demo-backend.js           in-browser mirror of the service layer
  demo-commerce.js          in-browser all-commerce mirror (fulfilment, sales orders, workers)
  core.js                   state, API client, icons, charts, toasts, sheets
  views-main.js             Overview, Procure, Reverse auction, Suppliers
  views-ops.js              Inventory, Logistics, Robotics, Digital twin, Governance, Report
  views-commerce.js         Commerce (any-channel fulfilment) + Labour & services
  views-contracts.js        Framework contracts & call-offs
  views-recommerce.js       Returns, surplus stock & circular recovery
  app.js                    shell, router, delegated actions and forms
tools/build_panel.py        builds dist/ascm-panel.html + dist/ascm-public-report.html
docs/PUBLIC_REPORT.md       public report (markdown)
dist/                       generated single-file panel + standalone report
```

## Core capabilities

| Capability | What it does |
|---|---|
| **Requirement analysis** | 7-agent pipeline (requirement → matching → discovery → quality → landed cost → risk → decision) with a step-by-step trace and explanation bullets |
| **Total landed cost** | Goods (after volume discount) + delivery + tax + duty + insurance + handling + expected-delay risk + early-arrival storage |
| **Spec matching** | EXACT / COMPATIBLE / APPROVED_SUBSTITUTE / POSSIBLE_SUBSTITUTE / INCOMPATIBLE; possible substitutes require approval |
| **Scoring** | Weighted, explainable: landed cost 40%, quality 15%, lead time 12%, reliability 12%, risk 8%, sustainability 6%, proximity 3%, preferred 4% |
| **Reverse auction** | RFQ → normalised bids → cheapest vs AI-recommended → sandbox bid simulation → award with policy checks |
| **Policy engine** | Auto-approval threshold, max order value, daily spend cap, supplier risk ceiling, preferred supplier list, substitution rule, blocking |
| **Inventory & replenishment** | EOQ, lead-time demand, days of cover, stockout risk, 5 automation modes, policy-guarded orders, stock movements |
| **Logistics** | Shipment tracking, carrier/mode costs, CO₂ estimates, nearest-neighbour multi-stop route optimiser |
| **Robotics & IoT** | Fleet with battery/health, capability-gated task assignment (maintenance & low-battery guards), sensors, 19 protocols, adaptive link selection |
| **Digital twin** | Supplier failure, route disruption, demand spike, price shock; metrics, timeline, mitigation playbook, resilience score |
| **Governance** | Editable policies, approvals queue, domain events, audit log, technology/IP maturity register |
| **All-commerce** | 12 sales channels (local shop/POS, online store, Amazon FBA/seller-fulfilled, eBay, Etsy, wholesale, trade counter, phone, food app), 13 marketplace listings, stock vs supplier vs dropship vs marketplace vs digital vs labour vs transport fulfilment options, CPU-scored and compared with channel fees and true margin |
| **Labour & services** | Vetted worker pool (skills, CSCS/JIB/Driving/Food Hygiene cards, day rates, ratings); book/release; skill + certification matching; booked workers excluded from quotes |
| **Market intelligence** | 30/90-day price movement, forecast, volatility and liquidity per product, turned into one of six buying recommendations — Buy now, Wait, Lock price, Buy bulk, Use alternative, Source locally — with reasons and a 30-day index chart, embedded in every fulfilment quote |
| **Lifecycle (v1.7.0)** | WP-004 core: product lifecycle profiles (shelf life, best-before, warranty, service life, storage/temperature, hazmat, recyclable/repairable, end-of-life plan), batch & serial lots with expiry, FEFO/FIFO/LIFO allocation engine, atomic reservations, expiry-blocked stock availability, recall propagation (product or lot level, forced quarantine on return), jurisdiction-aware return rules (UK/EU/US-CA versioned profiles) and atomic cumulative refund enforcement |
| **Hardening (v1.6.0)** | Policy-driven return grounds (statutory → quarantine, approval gate, prior-refund cap, no inventory-cost fallback), quarantine resolution (restock/repair/refurbish/resale/donate/recycle/dispose), internal-vs-published listings flag, supplier onboarding & evidence-bearing scorecards, price history + alert scanning, ecosystem federation registry & honest adapter contracts |
| **Returns & recommerce** | Condition-based refunds (new 100% restock / opened 90% resell / damaged 50% recycle-or-donate), surplus stock above maximum scored across resell · reuse · donate · recycle with recovery, CO₂ and landfill estimates, recommerce listings |
| **Framework contracts** | Locked prices and committed volumes with suppliers; active contracts appear as a fulfilment option and advice becomes Use contract; call-offs raise POs at the contract rate and draw down the commitment |
| **Rental & subscriptions** | Plant/tool hire with refundable deposits, computed return dates, late fees and damage handling; recurring deliveries (weekly/fortnightly/monthly) with deliver-next, pause, resume and cancel |
| **Sales orders** | Mixed-item orders across physical, food, digital, labour and delivery; AI plan per line; one-tap fulfilment that deducts stock, raises purchase orders, books marketplace purchases, delivers digital instantly, books workers and schedules transport |

## API cheat-sheet

```
GET  /api/health                        GET  /api/overview             GET  /api/report
GET  /api/suppliers                     GET  /api/products             GET  /api/projects
GET  /api/requirements                  GET  /api/requirements/{id}/analysis
POST /api/requirements                  POST /api/requirements/{id}/procure
GET  /api/rfqs                          GET  /api/rfqs/{id}
POST /api/rfqs/{id}/simulate-bid        POST /api/rfqs/{id}/award
GET  /api/orders                        GET  /api/approvals
POST /api/orders/{id}/approve           POST /api/orders/{id}/reject    POST /api/orders/{id}/receive
GET  /api/inventory                     GET  /api/inventory/proposals
POST /api/inventory/{id}/replenish      POST /api/inventory/{id}/adjust GET  /api/stock-movements
GET  /api/shipments                     POST /api/logistics/route
GET  /api/robots                        POST /api/robots/{id}/assign    GET  /api/robot-tasks
GET  /api/devices                       GET  /api/protocols             POST /api/protocols/select
POST /api/twin/simulate                 GET  /api/policies              POST /api/policies
GET  /api/events                        GET  /api/audit                 GET  /api/ip-registry
GET  /api/channels                      GET  /api/marketplace-offers    GET  /api/workers
GET  /api/labour-bookings               GET  /api/delivery-services     GET  /api/commerce/summary
GET  /api/fulfilment/options            GET  /api/sales-orders          GET  /api/sales-orders/{id}
GET  /api/market/signals                GET  /api/market/advice
POST /api/returns/{id}/approve|reject   GET  /api/quarantine       POST /api/quarantine/{id}/resolve
GET  /api/suppliers/scorecards          GET  /api/suppliers/{id}/scorecard   POST /api/suppliers/onboard
GET  /api/supplier-applications         POST /api/supplier-applications/{id}/decide
GET  /api/price-alerts                  POST /api/price-alerts/scan        POST /api/price-alerts/{id}/ack
GET  /api/price-history                 GET  /api/integration/systems      GET  /api/integration/contracts
POST /api/integration/systems/{code}/ping   POST /api/integration/invoke   GET  /api/integration/outbox
GET  /api/returns                       POST /api/returns
GET  /api/recommerce                    GET  /api/surplus
POST /api/surplus/{id}/act
GET  /api/contracts                     POST /api/contracts
POST /api/contracts/{id}/calloff
GET  /api/rental-agreements             POST /api/rental-agreements/{id}/return
GET  /api/subscriptions                 POST /api/subscriptions/{id}/status
POST /api/subscriptions/{id}/deliver
POST /api/sales-orders                  POST /api/sales-orders/{id}/fulfil
POST /api/workers/{id}/book             POST /api/workers/{id}/release
POST /api/demo/reset
```

## Rebuilding generated artefacts

```bash
python3 backend/tools/export_demo.py     # seed → frontend/demo-data.js
python3 tools/build_panel.py             # → dist/ascm-panel.html + dist/ascm-public-report.html
```

## CI, Docker & Make

```bash
make test          # python3 -m unittest discover -s tests  (backend)
make run           # run.py --port 8787 --reset
make panel         # rebuild dist/ascm-panel.html + dist/ascm-public-report.html
make docker        # build the container image
docker run -p 8787:8787 jayprophit/ai-supply-chain   # live API + app on :8787
```

GitHub Actions (`.github/workflows/ci.yml`) runs backend discovery, builds the panel and checks the JavaScript on pushes to main and pull requests. See the [dispatch and returns notes](docs/DISPATCH_AND_RETURNS.md) for review assumptions.

## Owner decisions & licence

See `docs/OWNER_DECISIONS.md` — the repository **has no licence** (owner decision pending). No licence is inferred from sibling AGPL repos.

## Notes

- No third-party dependencies; nothing to install.
- Demo supplier contact details are synthetic (`.example` domains).
- The system is a decision-support reference implementation, not legal, tax or procurement advice. IP statuses require counsel review before commercialisation.
