# AI Supply Chain Management System — Public Report

**Genesis-aligned procurement, inventory, logistics and robotics coordination**
Version 1.7.0 · Public edition

---

## Executive summary

**AI Supply Chain Management System (ASCM)** turns a requirement into a governed purchase. It understands what is needed, discovers nearby suppliers, compares **total landed cost**, checks quality and risk, runs a reverse auction, routes the order through policy-based approvals, plans delivery, and keeps inventory replenished — with a full audit trail and plain-language explanations at every step.

The build continues a long-running Genesis planning thread covering automated procurement, dynamic restocking, proximity-based supplier discovery, reverse bidding, inventory forecasting, logistics, digital twins, IoT, communications and future robotics. The thread's core demand: one system that serves a sole trader and an enterprise alike — and that keeps humans in control of consequential spending.

**Delivered in this build**

> **All commerce types supported.** The same sourcing engine serves local shops and trade counters, online stores, marketplaces (Amazon, Amazon Fresh, eBay and Etsy-style connectors), food with shelf-life and cold-chain rules, digital goods with instant delivery, labour and trades booked from a vetted worker pool, transport/delivery services, plus the original construction materials and physical parts.

| Layer | What is included |
|---|---|
| Decision engines | Spec matching, landed cost, multi-criteria scoring, policy evaluation, inventory economics, routing, adaptive communications, all-commerce fulfilment scoring |
| Service layer | End-to-end workflows, digital-twin simulations, domain events, audit log |
| Persistence | SQLite, 40 tables — suppliers, offers, RFQs, orders, inventory, logistics, robotics, protocols, policies, plus channels, marketplace_offers, workers, delivery_services, labour_bookings, sales_orders and sales_order_items |
| API | 95 REST endpoints (stdlib `http.server`), static hosting, CORS, safe path handling |
| Front end | Mobile-first SPA: 14 workspaces (incl. Commerce, Contracts, Recommerce and Labour & services), SVG charts, agent pipeline, sheets, toasts, dark design system |
| Quality | 219 automated Python tests + 113 in-app JavaScript checks — engines, service workflows, all-commerce flows, a live HTTP server and every view rendered |
| Dependencies | **None** — Python 3 standard library + SQLite only |

---

## 1. What the source conversation asked for

| Theme | Requirement | How this build answers it |
|---|---|---|
| Supplier discovery | Find suppliers from continent to street level, expanding the radius when stock is missing. | Haversine proximity scoring with configurable local radius and a wider candidate pool when needed. |
| Total landed cost | Never compare sticker price alone — include delivery, tax, duty, insurance, handling, expected-delay risk and storage. | Every offer and bid carries a line-by-line landed-cost breakdown. |
| Quality & substitution | Distinguish exact, compatible, approved substitute, possible substitute and incompatible. | Five-level spec-dominance classifier; possible substitutes require human approval. |
| Reverse bidding | Generate RFQs, normalise bids, let suppliers compete, evaluate and award. | RFQ workspace with bid normalisation, cheapest vs recommended, sandbox bid simulation and policy-checked award. |
| Inventory & restocking | Reorder points, safety stock, EOQ, forecasting, automated replenishment with limits. | Live proposals with EOQ and days-of-cover, five automation modes, auto-approval ceilings. |
| Logistics | Delivery comparison, third-party carriers, multi-stop routing, CO₂. | Shipment board, carrier/mode costs, nearest-neighbour route optimiser with cost, time and CO₂. |
| Robotics & comms | ROS 2-aligned fleet abstraction, teleoperation, adaptive selection across Wi-Fi/5G/LoRa/satellite/acoustic/optical. | Fleet scheduler with maintenance and battery guards; 19-protocol matrix and adaptive selection engine. |
| Resilience | Digital twins to simulate supplier failure, demand spikes, price shocks and transport disruption. | Four-scenario simulator with exposure, failover cost, timeline and mitigation playbook. |
| Governance | Explainable AI, policy engine, audit, zero-trust security, honest IP provenance — not blind “all patents”. | Every recommendation explains itself; policies are editable; IP entries carry maturity and review flags. |
| All commerce types | Local shops, online stores, marketplaces like Amazon, food, digital products, labouring jobs, physical parts/materials, delivery services, hire, subscriptions, framework contracts, returns and recommerce. | Commerce workspace: 12 sales channels, 13 marketplace listings, 8 vetted workers, 8 delivery services, 4 plant-hire lines, 3 subscription plans, 3 framework contracts with call-offs, returns with condition-based refunds, surplus reuse/resell/donate/recycle proposals, cold-chain and shelf-life checks, instant digital delivery and mixed-item sales orders with AI fulfilment plans. |
| Price intelligence | Market signals should tell us when to buy, wait, lock a price, buy bulk or use an alternative. | `GET /api/market/advice` turns 30/90-day price movement, forecast, volatility and live sourcing facts into one of six recommendations with reasons and a 30-day index chart — embedded in every fulfilment quote. |
| Genesis alignment | Integrate as modules, not a disconnected app; separate production from research. | Self-contained domain package with stable APIs and events, designed to map onto Genesis modules and adapters. |

---

## 2. Architecture

ASCM is a **modular monolith** — the right shape for a domain that must stay testable and portable into Genesis later.

```
Decision engines (pure, no I/O)
  matching · landed cost · scoring · policy · inventory economics · routing · protocols
        │
Service layer (SupplyChainService)
  workflows · events · audit · digital twin simulations · explainability
        │
Persistence — SQLite (40 tables)
  suppliers · products · offers · projects · requirements · rfqs · bids · orders
  inventory · stock_movements · shipments · robots · robot_tasks · devices
  protocols · policies · approvals · events · audit_log · ip_registry
        │
HTTP API (95 endpoints, JSON) + static hosting
        │
Front end SPA (vanilla JS + CSS design system)
  live API when served over HTTP · identical JS demo engine when offline
```

### Requirement-to-reorder flow

1. **RequirementAgent** validates the need (product, quantity, required-by).
2. **ProductMatchingAgent** classifies every catalogue offer.
3. **SupplierDiscoveryAgent** scores proximity and filters blocked, expired, under-stock and low-quality offers.
4. **PriceIntelligenceAgent** computes total landed cost.
5. **QualityAgent / RiskAgent** apply quality floors, on-time reliability and risk weighting.
6. **ProcurementAgent** recommends the best composite option and explains why.
7. RFQ → reverse auction → bids normalised on landed cost.
8. Award → policy engine → auto-approval or human approval → purchase order → shipment → goods receipt → stock movement.

Every step emits a domain event (`RequirementCreated`, `RFQOpened`, `BidReceived`, `RFQAwarded`, `PurchaseOrderCreated`, `PurchaseOrderApproved`, `ShipmentDispatched`, `DeliveryCompleted`, `InventoryLow`, `RobotTaskAssigned`, …) and an audit row.

---

## 3. Decision engines

### 3.1 Total landed cost

`TLC = goods − volume discount + delivery + tax + duty + insurance + handling + expected-delay risk + storage`

- **Expected-delay risk** = goods value × 1%/day × expected delay days, where expected delay = (1 − on-time rate) × lead time × 2.
- **Storage** = goods value × 0.08%/day × days arriving early relative to the required date.

### 3.2 Composite supplier score (0–1)

| Criterion | Weight | Definition |
|---|---:|---|
| Landed cost | 40% | Cheapest feasible landed total ÷ candidate landed total |
| Quality | 15% | Offer quality score |
| Lead time | 12% | 1.0 when on time; lateness penalised against the required date |
| On-time reliability | 12% | Supplier historical on-time rate |
| Risk (inverse) | 8% | 1 − supplier risk score |
| Sustainability | 6% | Supplier environmental score |
| Proximity | 3% | 1 − distance / 250 km |
| Preferred supplier | 4% | Approved-list bonus |

### 3.3 Policy engine

Seven rules are evaluated for every order: supplier not blocked, maximum order value, daily spend cap, auto-approval threshold, supplier risk ceiling, approved-supplier list, substitution rule. Outcome: **AUTO_APPROVED**, **APPROVAL_REQUIRED** or **BLOCKED** — with a reason for every failed check.

### 3.4 Inventory economics

EOQ = √(2 × annual demand × £45 order cost ÷ (unit cost × 22% holding rate)).

Suggested replenishment covers the reorder gap, lead-time demand and EOQ, capped by maximum stock; days of cover drives urgency (critical / high / moderate).

### 3.5 All-commerce fulfilment

For any product/service and sales channel the engine compares **stock** (warehouse or shop stockroom), **supplier purchase orders**, **dropship**, **marketplace listings** (price + shipping + delivery days + rating, with cold-chain and shelf-life eligibility), **instant digital delivery**, **labour bookings** (skill and certification matching from the worker pool) and **transport services**. Options are scored: cost 45%, speed 20%, quality 20%, risk 10%, sustainability 5% — with due-date lateness penalties. Sales orders deduct channel fees (0–25%) and report true margin.

### 3.7 Hardening & intelligence (v1.6.0)

- **Returns policy:** editable policy-driven refunds by ground; statutory grounds → quarantine; no inventory-cost refund fallback; prior-refund cap; approval limit; recorded-only refunds; internal listings unless `allow_external_listings` is on; modelled-estimate labelling.
- **Supplier onboarding & scorecards:** applications with qualification checks and decisions; evidence-bearing, versioned A–D scorecards with uncertainty flags.
- **Price alerts:** 30-day history baseline and scanning for ±5% moves, expiring offers and market moves; acknowledge/dismiss.
- **Ecosystem federation (honest):** 11-system registry, GitHub-verified metadata for Genesis / Agent Bridge / agent-bridge-comm, adapter contracts and deterministic local fallbacks; no live endpoints configured and no consequential external actions executed.

### 3.8 Returns & recommerce (circular economy)

Customer returns are assessed by condition: **new** restocks at a 100% refund with a stock-movement record; **opened** is listed for resale at 90%; **damaged** is recycled at 50% (donated for non-recyclable food). Surplus stock held above a location's maximum is scored across **resell · reuse · donate · recycle** with recovery value, CO₂ saved and landfill diverted; one action converts the excess into a listing/outcome and draws stock down.

### 3.9 Framework contracts & call-offs

Suppliers and buyers can lock a price and committed volume for a term (e.g. SteelCore 120 t of I-beam at £842.80/t for 90 days). Active contracts with enough remaining volume appear as a **contract** option in fulfilment quotes and switch advice to **Use contract**. A call-off raises a purchase order at the locked rate, respects the policy engine, draws down the commitment and emits `ContractSigned` / `ContractCalledOff`. The **Contracts** workspace shows usage bars, remaining value, expiry and call-off actions.

### 3.10 Rental & recurring commerce

**Rental/hire** lines carry a refundable deposit, a computed return date (per day or week), a daily late fee and a hire-delivery shipment; returning an agreement computes any late fee and the deposit refund. **Subscriptions** are recurring deliveries (weekly/fortnightly/monthly/quarterly) with next-delivery tracking, a delivery counter and pause/resume/cancel controls; “Deliver next” raises the next purchase order and shipment and advances the schedule.

### 3.11 Market intelligence & buying advice

Every product carries a market signal — 30-day and 90-day change, 30-day forecast, volatility, confidence and liquidity. Combined with live sourcing facts (urgency, reachable price breaks, compatible substitutes, nearby suppliers) the engine issues one clear recommendation: **Buy now**, **Wait**, **Lock price**, **Buy bulk**, **Use alternative** or **Source locally** — with reasons and a 30-day price-index series.

### 3.6 Adaptive communications

Link-layer protocols are filtered by environment and availability — future technologies are never selectable — then scored on bandwidth, latency, reliability, energy and cost under a traffic profile (balanced, throughput, latency, reliability, energy, cost). The top three form the adaptive fallback chain.

---

## 4. The application

| Workspace | Contents |
|---|---|
| **Overview** | KPIs, AI procurement pipeline, low-stock alerts, spend by category, supplier performance, fleet snapshot, live event stream |
| **Procure** | Requirements, three-step “new requirement” flow, animated seven-agent pipeline, ranked candidates with landed-cost breakdowns, explainable recommendation, excluded offers — for materials, retail, food, digital, labour and transport |
| **Recommerce** | Returns (RMA) with condition-based refunds and automatic restock/resell/recycle/donate; surplus above maximum with resell/reuse/donate/recycle scored by recovery, CO₂ and landfill; recommerce listings |
| **Contracts** | Framework agreements with locked prices and committed volumes, usage bars, remaining value, expiry alerts, one-tap call-offs at the contract rate, New contract form |
| **Commerce** | Fulfilment-options comparison for any product × channel, rental agreements (deposits, returns, late fees), subscriptions (deliver / pause / resume / cancel), market-intelligence advice with a 30-day trend chart (Buy now / Wait / Lock price / Buy bulk / Use alternative / Source locally), sales channels with fee economics, mixed-item sales orders planned and fulfilled in one tap |
| **Labour & services** | Worker pool with skills, certifications, ratings and day rates; book or release workers; bookings feed the same supply engine |
| **Reverse auction** | RFQ list, bid board with landed cost, cheapest vs AI-recommended, sandbox bid simulation, award with policy evaluation |
| **Suppliers** | Searchable directory with rating, on-time, quality, risk, sustainability and certifications |
| **Inventory** | Stock health, reorder proposals with EOQ, one-tap replenishment, manual adjustments, movement ledger |
| **Logistics** | Shipment tracker with progress, delays, CO₂; multi-stop route optimiser |
| **Robotics & comms** | Fleet cards with battery/health, capability-gated task assignment, IoT devices, protocol matrix, adaptive link selector |
| **Digital twin** | Supplier failure, route disruption, demand spike and price shock simulations with exposure, resilience score, timeline and mitigations |
| **Governance** | Editable policies, approvals queue, audit trail, event log, IP/maturity register |
| **Public report** | This document, in-app |

The front end automatically uses the live API when served over HTTP and falls back to an in-browser implementation of the same rules when opened without a backend — so the demo is fully interactive either way.

---

## 5. Security, compliance and responsible AI

- **Human control** — autonomous spending is bounded by configurable thresholds; approvals and rejections are attributable.
- **Explainability** — recommendations include cost breakdowns, weighted score components and plain-language reasons; excluded offers state why.
- **Zero-trust posture** — the reference build runs on localhost with no credentials in source. Production hardening maps to OIDC, RBAC/ABAC, mTLS, secrets management, signed updates and rate limiting.
- **Privacy by design** — demo supplier contact data is synthetic (`.example` domains); no personal data is used.
- **AI safety** — deterministic engines make spending decisions. No LLM has direct purchasing authority; generative agents may propose, but the policy engine disposes.
- **Robotics safety** — task assignment checks maintenance state and battery; physical deployment requires simulator validation, emergency stop, geofencing and a written safety case.
- **IP provenance** — the register records open standards, open-source dependencies and internally developed methods. Potentially patented areas (underwater acoustics, Li-Fi, quantum annealing, swarm coordination) are flagged for freedom-to-operate review and are not production dependencies.

---

## 6. Feature maturity register

| Capability | Maturity | Notes |
|---|---|---|
| Supplier catalogue, landed cost, scoring, policy engine, approvals, inventory replenishment, reverse auction | Production | Deterministic, unit-tested core |
| Digital-twin disruption scenarios | Beta | Scenario simulator over live data; not a full system-dynamics model |
| Permissioned provenance anchoring | Experimental | Hash-anchor audit batches only; no personal data on-chain |
| Li-Fi, underwater optical, WebRTC teleoperation | Experimental / Beta | Adapters and simulators; patent review before commercial use |
| Acoustic underwater networking, swarm coordination, quantum annealing, homomorphic encryption | Research | Interfaces only; classical baselines remain authoritative |
| 6G, quantum networking | Future | Capability registry entries; not selectable |

---

## 7. API surface

| Area | Endpoints |
|---|---|
| Overview & report | `GET /api/health` · `GET /api/overview` · `GET /api/report` |
| Catalogue | `GET /api/suppliers` · `GET /api/products` · `GET /api/projects` |
| Requirements | `GET /api/requirements` · `GET /api/requirements/{id}/analysis` · `POST /api/requirements` · `POST /api/requirements/{id}/procure` |
| Reverse auction | `GET /api/rfqs` · `GET /api/rfqs/{id}` · `POST /api/rfqs/{id}/simulate-bid` · `POST /api/rfqs/{id}/award` |
| Orders & approvals | `GET /api/orders` · `GET /api/approvals` · `POST /api/orders/{id}/approve\|reject\|receive` |
| Inventory | `GET /api/inventory` · `GET /api/inventory/proposals` · `POST /api/inventory/{id}/replenish\|adjust` · `GET /api/stock-movements` |
| Logistics | `GET /api/shipments` · `POST /api/logistics/route` |
| Robotics & comms | `GET /api/robots` · `POST /api/robots/{id}/assign` · `GET /api/robot-tasks` · `GET /api/devices` · `GET /api/protocols` · `POST /api/protocols/select` |
| All-commerce | `GET /api/channels` · `GET /api/marketplace-offers` · `GET /api/workers` · `GET /api/labour-bookings` · `GET /api/delivery-services` · `GET /api/commerce/summary` · `GET /api/fulfilment/options` · `GET/POST /api/sales-orders` · `GET /api/sales-orders/{id}` · `POST /api/sales-orders/{id}/fulfil` · `POST /api/workers/{id}/book\|release` |
| Hardening & intelligence | `POST /api/returns/{id}/approve|reject` · `GET /api/quarantine` · `POST /api/quarantine/{id}/resolve` · `GET /api/suppliers/scorecards` · `POST /api/suppliers/onboard` · `GET /api/supplier-applications` · `POST /api/supplier-applications/{id}/decide` · `GET /api/price-alerts` · `POST /api/price-alerts/scan` · `POST /api/price-alerts/{id}/ack` · `GET /api/integration/systems` · `GET /api/integration/contracts` · `POST /api/integration/systems/{code}/ping` · `POST /api/integration/invoke` |
| Returns & recommerce | `GET /api/returns` · `POST /api/returns` · `GET /api/recommerce` · `GET /api/surplus` · `POST /api/surplus/{id}/act` |
| Contracts | `GET /api/contracts` · `POST /api/contracts` · `POST /api/contracts/{id}/calloff` |
| Rentals & subscriptions | `GET /api/rental-agreements` · `POST /api/rental-agreements/{id}/return` · `GET /api/subscriptions` · `POST /api/subscriptions/{id}/status` · `POST /api/subscriptions/{id}/deliver` |
| Market intelligence | `GET /api/market/signals` · `GET /api/market/advice` (also embedded in every fulfilment quote) |
| Digital twin | `POST /api/twin/simulate` |
| Governance | `GET/POST /api/policies` · `GET /api/events` · `GET /api/audit` · `GET /api/ip-registry` |

---

## 8. Running and testing

```bash
cd backend
python3 run.py --port 8787 --reset        # live API + front end at http://127.0.0.1:8787
python3 -m unittest discover -s tests     # 196 tests — engines, service, HTTP, commerce, market, hire, contracts, returns, hardening, integration

python3 tools/export_demo.py              # regenerate frontend/demo-data.js
python3 ../tools/build_panel.py           # rebuild offline panel + this report
```

**Verification:** 219 automated Python tests + 113 in-app JavaScript checks pass on Python 3.14 with SQLite 3.54 and zero third-party packages. Static file serving blocks path traversal; API errors return structured JSON.

---

## 9. Roadmap to Genesis production

1. **Repository audit & mapping** — compare these modules against the existing Genesis tree; reuse Genesis auth, event bus, database and agent runtime; avoid duplicate implementations.
2. **Persistence & scale** — move from SQLite to Genesis's database; row-level tenancy, idempotency keys, outbox events, background workers.
3. **Supplier connectors** — real catalogue feeds, punch-out APIs, EDI, marketplace adapters behind adapter interfaces.
4. **Identity & payments** — OIDC, RBAC/ABAC, MFA, tokenised payment provider; no card data touches the AI layer.
5. **Agent layer** — LLM-assisted extraction from drawings, BOMs, PDFs and emails; suggestions only, validated by deterministic engines and policy.
6. **IoT & edge** — MQTT/OPC UA ingestion for silos, weightbridges and RFID; edge nodes with offline operation.
7. **Robotics** — ROS 2 bridge, fleet telemetry, WebRTC teleoperation, simulator validation and safety cases before physical deployment.
8. **Digital twin at scale** — Monte-Carlo disruption modelling, network-wide resilience scoring, automated contingency playbooks.
9. **Regulatory modules** — location-aware, versioned rules for procurement law, customs, tax, product safety and robotics regulation.

*This report is a public-facing summary and is not legal advice. Technology maturity and IP statuses require counsel review before commercialisation.*
