/* Public report content — rendered in the app's Report view and in the standalone public report. */
(function () {
  window.ASCM_REPORT = {
    title: "AI Supply Chain Management System",
    subtitle: "Public Report — Genesis-aligned procurement, inventory, logistics and robotics coordination",
    version: "1.6.1",
    published: "Public edition",
    sections: [
      {
        id: "summary",
        title: "Executive summary",
        html: `
<p><strong>AI Supply Chain Management System (ASCM)</strong> turns a natural-language or structured requirement into a governed purchase: it understands what is needed, discovers nearby suppliers, compares the <em>total landed cost</em>, checks quality and risk, runs a reverse auction, routes the order through policy-based approvals, plans delivery, and keeps inventory replenished — all with an explainable audit trail.</p>
<div class="report-callout"><strong>Origin.</strong> This build continues a long-running Genesis design thread covering automated procurement, dynamic restocking, supplier discovery, multi-tier bidding, communications, digital twins, IoT and future robotics. The thread asked for one system that serves a sole trader and an enterprise alike — and that keeps humans in control of consequential spending.</div>
<p>The delivered system is a complete full-stack application: a dependency-free Python backend (stdlib + SQLite) exposing a REST API, and a rich, mobile-first web front end that runs against the live API or an identical in-browser demo engine.</p><p><strong>It is not limited to construction.</strong> The same sourcing engine now handles every commerce type — local shop and trade-counter sales, online stores, marketplaces (Amazon, Amazon Fresh, eBay and Etsy-style connectors), food with shelf-life and cold-chain rules, digital goods with instant delivery, labour and trades booked from a vetted worker pool, and transport/delivery services — with stock, supplier orders, dropship, marketplace purchase and service booking compared side by side.</p>
<ul>
<li><strong>Backend:</strong> 8 cooperating domain engines, 40 tables, 86 REST endpoints, 206 automated tests passing (+ 113 in-app JS checks).</li>
<li><strong>Front end:</strong> 14 workspaces — Overview, Procure, Reverse Auction, Commerce (any-channel fulfilment), Contracts, Suppliers, Labour &amp; services, Inventory, Logistics, Recommerce, Robotics &amp; Comms, Digital Twin, Governance, Public Report.</li>
<li><strong>Governance:</strong> configurable approval limits, daily spend caps, preferred-supplier rules, substitution controls and an IP/maturity register.</li>
</ul>`
      },
      {
        id: "context",
        title: "What the source conversation asked for",
        html: `
<p>The system was distilled from an extensive planning conversation. The essential requirements carried into this build are:</p>
<table>
<tr><th>Theme</th><th>Requirement</th><th>How this build answers it</th></tr>
<tr><td>Supplier discovery</td><td>Find suppliers from continent down to street level, expanding the radius when stock is missing.</td><td>Haversine proximity scoring with a configurable local radius; candidate discovery across the catalogue; radius expansion is simply a larger candidate pool.</td></tr>
<tr><td>Total landed cost</td><td>Never compare sticker price alone — include delivery, tax, duty, insurance, handling, expected-delay risk and storage.</td><td><code>engines.landed_cost()</code> produces a line-by-line breakdown for every offer and bid.</td></tr>
<tr><td>Quality &amp; substitution</td><td>Distinguish exact, compatible, approved substitute, possible substitute and incompatible products.</td><td>Spec-dominance classifier with five match levels; possible substitutes require human approval.</td></tr>
<tr><td>Reverse bidding</td><td>Generate RFQs, normalise bids, let suppliers compete, evaluate and award.</td><td>RFQ workspace: bid normalisation, cheapest vs recommended, sandbox bid simulation, policy-checked award.</td></tr>
<tr><td>Inventory &amp; restocking</td><td>Reorder points, safety stock, EOQ, forecasting, automated replenishment with limits.</td><td>Seven live proposals with EOQ/days-of-cover, five automation modes and auto-approval ceilings.</td></tr>
<tr><td>Logistics</td><td>Delivery comparison, third-party carriers, multi-stop routing, CO₂.</td><td>Shipment tracking board, carrier/mode costs, nearest-neighbour route optimiser with cost, time and CO₂.</td></tr>
<tr><td>Robotics &amp; comms</td><td>ROS 2-aligned fleet abstraction, teleoperation, adaptive protocol selection across Wi-Fi/5G/LoRa/satellite/acoustic/optical.</td><td>Fleet scheduler with capability, battery and maintenance guards; 19-protocol matrix and adaptive selection engine.</td></tr>
<tr><td>Resilience</td><td>Digital twins to simulate supplier failure, demand spikes, price shocks and transport disruption.</td><td>Four-scenario disruption simulator with exposure, failover cost, timeline and mitigation playbook.</td></tr>
<tr><td>Governance</td><td>Explainable AI, policy engine, audit, zero-trust security, IP provenance — not blind “all patents”.</td><td>Every recommendation explains itself; policies are editable; an IP register labels maturity and flags patent review.</td></tr>
<tr><td>All commerce types</td><td>Work for local shops, online stores, marketplaces like Amazon, food, digital products, labouring jobs, physical parts/materials, delivery services, hire, subscriptions, framework contracts, returns and recommerce.</td><td>Commerce workspace: 12 sales channels, 13 marketplace listings, 8 vetted workers, 8 delivery services, 4 plant-hire lines, 3 subscription plans, 3 framework contracts with call-offs, returns with condition-based refunds, surplus → resell/reuse/donate/recycle proposals, food cold-chain/shelf-life rules, instant digital fulfilment and mixed-item sales orders with AI fulfilment plans.</td></tr><tr><td>Genesis alignment</td><td>Integrate into Genesis as modules, not a disconnected app; separate production from research.</td><td>Self-contained domain package with stable APIs/events, designed to map onto Genesis modules and adapters.</td></tr>
</table>`
      },
      {
        id: "architecture",
        title: "Architecture",
        html: `
<p>ASCM is a modular monolith — the right shape for a domain that must be testable and portable into Genesis later. Pure decision engines hold no database logic; a service layer orchestrates them over SQLite; a thin HTTP layer exposes the API and serves the front end.</p>
<table>
<tr><th>Layer</th><th>Components</th><th>Responsibility</th></tr>
<tr><td>Decision engines</td><td>matching · landed cost · scoring · policy · inventory economics · routing · protocol selection</td><td>Deterministic, unit-tested rules. No I/O.</td></tr>
<tr><td>Service layer</td><td><code>SupplyChainService</code></td><td>Orchestration, workflows, events, audit, digital-twin simulations.</td></tr>
<tr><td>Persistence</td><td>SQLite (40 tables)</td><td>Suppliers, offers, requirements, RFQs, bids, orders, inventory, movements, shipments, robots, devices, protocols, policies, approvals, events, audit, IP register, plus channels, marketplace_offers, workers, delivery_services, labour_bookings, sales_orders and sales_order_items.</td></tr>
<tr><td>API</td><td><code>http.server</code> JSON API + static hosting</td><td>86 endpoints, CORS, path-traversal-safe static serving.</td></tr>
<tr><td>Front end</td><td>Vanilla JS SPA · CSS design system · SVG charts</td><td>Real API in server mode; identical JS demo engine when opened offline.</td></tr>
</table>
<h3>Requirement-to-reorder flow</h3>
<ol>
<li><strong>RequirementAgent</strong> validates the need (product, quantity, required-by).</li>
<li><strong>ProductMatchingAgent</strong> classifies every catalogue offer — exact, compatible, approved substitute, possible substitute, incompatible.</li>
<li><strong>SupplierDiscoveryAgent</strong> scores proximity and filters blocked, expired, under-stock and low-quality offers.</li>
<li><strong>PriceIntelligenceAgent</strong> computes total landed cost with volume discounts, delivery, tax, duty, insurance, handling, delay risk and early-arrival storage.</li>
<li><strong>QualityAgent / RiskAgent</strong> apply quality floors, on-time reliability and risk weighting.</li>
<li><strong>ProcurementAgent</strong> recommends the best composite option and explains why.</li>
<li>An RFQ becomes a reverse auction; bids are normalised on the same landed-cost basis.</li>
<li>Award → policy engine → auto-approval or human approval → purchase order → shipment → goods receipt → inventory movement.</li>
</ol>
<p>Each step emits a domain event (RequirementCreated, RFQOpened, BidReceived, RFQAwarded, PurchaseOrderCreated, PurchaseOrderApproved, ShipmentDispatched, DeliveryCompleted, InventoryLow, RobotTaskAssigned…) and an immutable audit row.</p>`
      },
      {
        id: "engines",
        title: "Decision engines explained",
        html: `
<h3>Total landed cost</h3>
<p><code>TLC = goods − volume discount + delivery + tax + duty + insurance + handling + expected-delay risk + storage</code></p>
<ul>
<li><strong>Expected-delay risk</strong> = goods value × 1%/day × expected delay days, where expected delay = (1 − on-time rate) × lead time × 2. Documented, tunable assumption.</li>
<li><strong>Storage</strong> = goods value × 0.08%/day × days arriving early relative to the required date.</li>
</ul>
<h3>Composite supplier score (0–1)</h3>
<table>
<tr><th>Criterion</th><th>Weight</th><th>Definition</th></tr>
<tr><td>Landed cost</td><td>40%</td><td>Cheapest feasible landed total ÷ candidate landed total.</td></tr>
<tr><td>Quality</td><td>15%</td><td>Offer quality score.</td></tr>
<tr><td>Lead time</td><td>12%</td><td>1.0 when on time; lateness is penalised against the required date.</td></tr>
<tr><td>On-time reliability</td><td>12%</td><td>Supplier historical on-time rate.</td></tr>
<tr><td>Risk (inverse)</td><td>8%</td><td>1 − supplier risk score.</td></tr>
<tr><td>Sustainability</td><td>6%</td><td>Supplier environmental score.</td></tr>
<tr><td>Proximity</td><td>3%</td><td>1 − distance/250 km.</td></tr>
<tr><td>Preferred supplier</td><td>4%</td><td>Approved-list bonus.</td></tr>
</table>
<h3>Policy engine</h3>
<p>Orders evaluate seven rules: supplier not blocked, maximum order value, daily spend cap, auto-approval threshold, supplier risk ceiling, approved-supplier list, and substitution rule. The outcome is <strong>AUTO_APPROVED</strong>, <strong>APPROVAL_REQUIRED</strong> or <strong>BLOCKED</strong>, with a reason for every failed check.</p>
<h3>Inventory economics</h3>
<p>EOQ = √(2 × annual demand × £45 order cost ÷ (unit cost × 22% holding rate)); suggested replenishment covers the reorder gap, lead-time demand and EOQ, capped by maximum stock. Days of cover drives urgency (critical / high / moderate).</p>
<h3>v1.6.0 hardening &amp; intelligence addendum</h3><p><strong>Returns policy hardening:</strong> refund percentages are now editable demonstration policies keyed by return ground (change of mind, faulty, warranty, transit damage, customer damage, recall, wrong item, commercial). Statutory-style grounds refund per policy regardless of condition and route to <strong>quarantine</strong> (QUA records) for inspection — never straight to stock, resale, donation or recycling; customer-damage is quarantined. Refunds use the original transaction price (never inventory cost), subtract prior refunds against the transaction cap, require approval above the configurable limit, and are recorded only — no payment is initiated. Recommerce listings carry a <code>published</code> flag: internal records only unless the <code>allow_external_listings</code> policy is explicitly enabled. CO₂/landfill figures are labelled modelled estimates.<br><strong>Supplier onboarding &amp; scorecards:</strong> applications (SA- codes) with qualification checks, decisions, and a versioned evidence-bearing scorecard engine (A–D grades, self-declared claims flagged).<br><strong>Price alerts:</strong> 58-row price history baseline, scan for ±5% moves / expiring offers / market moves, acknowledge or dismiss.<br><strong>Ecosystem contracts:</strong> 11-system registry with GitHub-verified metadata for Genesis, Agent Bridge and agent-bridge-comm; honest adapter mode (connected=false), deterministic local fallbacks and a queued-not-executed outbox for consequential external actions.</p><h3>Returns &amp; recommerce (circular economy)</h3><p>Customer returns are assessed by condition: <strong>new</strong> restocks into sellable inventory at a 100% refund with a stock-movement record; <strong>opened</strong> is listed on the recommerce outlet at a 90% refund; <strong>damaged</strong> goes to recycling at 50% (or donation for non-recyclable food). Surplus stock held above a location’s maximum is scored across <strong>resell · reuse · donate · recycle</strong> with recovery value, CO₂ avoided and landfill diverted — one action converts the excess into a listing or outcome and draws the stock down. Events: <code>ReturnProcessed</code>, <code>SurplusResold</code>, <code>SurplusReused</code>, <code>SurplusDonated</code>, <code>SurplusRecycled</code>.</p><h3>Framework contracts &amp; call-offs</h3><p>Suppliers and buyers can lock a price and a committed volume for a term (e.g. SteelCore 120 t of I-beam at £842.80/t for 90 days). Active contracts with enough remaining volume surface as a <strong>contract</strong> option in every fulfilment quote and switch the buying advice to <strong>Use contract</strong>. A call-off raises a purchase order at the locked rate, respects the policy engine, draws down the commitment (exhausting the contract at zero) and emits <code>ContractSigned</code> / <code>ContractCalledOff</code> events. The Contracts workspace tracks usage bars, remaining value, expiry and renewals.</p><h3>Rental &amp; recurring commerce</h3><p><strong>Rental/hire</strong> lines carry a refundable deposit, a start date and a computed return date (per-day or per-week), a late fee per day and a hire-delivery shipment; returning an agreement calculates any late fee (and optional damage fee) and the deposit refund. <strong>Subscriptions</strong> are recurring deliveries (weekly, fortnightly, monthly, quarterly) with an interval, next-delivery date, delivery counter and pause/resume/cancel controls; “Deliver next” raises the next purchase order and shipment and advances the schedule.</p><h3>Market intelligence &amp; buying advice</h3><p>Every product carries a market signal — 30-day and 90-day price movement, a 30-day forecast, volatility, confidence and liquidity. Combined with live sourcing facts, the engine issues one clear recommendation: <strong>Buy now</strong>, <strong>Wait</strong>, <strong>Lock price</strong>, <strong>Buy bulk</strong>, <strong>Use alternative</strong> or <strong>Source locally</strong> — with the reasons and a 30-day price-index chart. Urgency overrides the market; a nearby price break triggers Buy bulk; rising or volatile markets trigger Lock price; easing markets trigger Wait; a cheaper compatible substitute triggers Use alternative; a near-local supplier with a small premium triggers Source locally.</p><h3>All-commerce fulfilment</h3><p>For any product or service and sales channel, the engine compares <strong>stock</strong> (warehouse or shop stockroom), <strong>supplier purchase orders</strong>, <strong>dropship</strong>, <strong>marketplace listings</strong> (price + shipping + delivery days + rating, with cold-chain and shelf-life eligibility checks), <strong>instant digital delivery</strong>, <strong>labour bookings</strong> (skill and certification matching against the worker pool) and <strong>transport services</strong>. Options are scored: cost 45%, speed 20%, quality 20%, risk 10%, sustainability 5% — with due-date lateness penalties. Sales orders deduct channel fees (0%–25%) and report true margin. Food lines require cold-chain capability and enough remaining shelf life; labour lines require the right cards (CSCS, JIB, Driving Licence, Food Hygiene…).</p><h3>Adaptive communications</h3>
<p>Link-layer protocols are filtered by environment and availability (future technologies are never selectable), then scored on bandwidth, latency, reliability, energy and cost under a traffic profile (balanced, throughput, latency, reliability, energy, cost). The top three form the adaptive fallback chain.</p>`
      },
      {
        id: "workspaces",
        title: "The application",
        html: `
<ul>
<li><strong>Overview</strong> — KPIs, AI procurement pipeline, low-stock alerts, spend by category, supplier performance, live event feed.</li>
<li><strong>Procure</strong> — requirements list, three-step “new requirement” flow, animated seven-agent pipeline, ranked candidates with landed-cost breakdowns and the recommended option (works for materials, retail goods, food, digital, labour and transport services).</li><li><strong>Recommerce</strong> — returns (RMA) with condition-based refunds and automatic restock/resell/recycle/donate; surplus stock above maximum with resell/reuse/donate/recycle options scored by recovery, CO₂ and landfill; recommerce listings and outcomes.</li><li><strong>Contracts</strong> — framework agreements with locked prices, committed volumes, usage bars, remaining value, expiry alerts, one-tap call-offs at the contract rate and a New contract form.</li><li><strong>Commerce</strong> — fulfilment-options comparison for any product × channel (stock · supplier · dropship · marketplace · digital · labour · transport · rental · subscription · contract), rental agreements with deposits and returns, subscriptions with deliver/pause/resume/cancel, market-intelligence advice with a 30-day trend chart (Buy now / Wait / Lock price / Buy bulk / Use alternative / Source locally), sales channels with fee economics, and mixed-item sales orders planned and fulfilled in one tap.</li><li><strong>Labour &amp; services</strong> — worker pool with skills, certifications, ratings and day rates; book or release workers; bookings feed the same supply engine.</li>
<li><strong>Reverse auction</strong> — RFQ list, live bid board with landed cost per bid, cheapest vs AI-recommended, “simulate incoming bid” sandbox, award with policy evaluation.</li>
<li><strong>Suppliers</strong> — searchable directory with rating, on-time, risk, quality, sustainability and certifications.</li>
<li><strong>Inventory</strong> — stock health, reorder proposals with EOQ and sourcing recommendation, one-tap replenishment (approval or auto), manual adjustments, movement ledger.</li>
<li><strong>Logistics</strong> — shipment tracker with progress, delays and CO₂; multi-stop route optimiser.</li>
<li><strong>Robotics &amp; comms</strong> — fleet cards with battery/health rings, capability-gated task assignment, IoT sensor status, protocol matrix and adaptive comms selector.</li>
<li><strong>Digital twin</strong> — supplier failure, route disruption, demand spike and price shock simulations with exposure, resilience score, timeline and mitigations.</li>
<li><strong>Governance</strong> — editable policies, approvals queue, audit trail, event log and the IP/maturity register.</li>
<li><strong>Public report</strong> — this document, in-app.</li>
</ul>`
      },
      {
        id: "governance",
        title: "Security, compliance and responsible AI",
        html: `
<ul>
<li><strong>Human control:</strong> autonomous spending is bounded by configurable thresholds; every approval and rejection is attributable.</li>
<li><strong>Explainability:</strong> recommendations return cost breakdowns, weighted score components and plain-language reasons; excluded offers state why.</li>
<li><strong>Zero-trust posture:</strong> the reference build runs on localhost with no credentials stored in source. Production hardening maps to OIDC, RBAC/ABAC, mTLS between services, secrets management, signed updates and rate limiting.</li>
<li><strong>Privacy by design:</strong> supplier contact data in the demo is synthetic (<code>.example</code> domains); no personal data is used in the demo dataset.</li>
<li><strong>AI safety:</strong> deterministic engines make spending decisions — no LLM has direct purchasing authority. Generative agents, if added, propose; the policy engine disposes.</li>
<li><strong>Robotics safety:</strong> task assignment checks maintenance state and battery; physical deployment requires simulator validation, e-stop, geofencing and a written safety case.</li>
<li><strong>IP provenance:</strong> the register records open standards, open-source dependencies and internally developed methods. Potentially patented areas (underwater acoustics, Li-Fi, quantum annealing, swarm coordination) are flagged for freedom-to-operate review and are not production dependencies.</li>
</ul>`
      },
      {
        id: "maturity",
        title: "Feature maturity register",
        html: `
<p>Speculative technologies are deliberately separated from production behaviour. Maturity labels: <span class="pill ok">production</span> <span class="pill warn">beta</span> <span class="pill">experimental</span> <span class="pill violet">research</span> <span class="pill violet">future</span>.</p>
<table>
<tr><th>Capability</th><th>Maturity</th><th>Notes</th></tr>
<tr><td>Supplier catalogue, landed cost, scoring, policy engine, approvals, inventory replenishment, reverse auction</td><td><span class="pill ok">production</span></td><td>Deterministic, unit-testable core.</td></tr>
<tr><td>Digital-twin disruption scenarios</td><td><span class="pill warn">beta</span></td><td>Scenario simulator over live data; not a full system dynamics model.</td></tr>
<tr><td>Permissioned provenance anchoring</td><td><span class="pill">experimental</span></td><td>Hash-anchor audit batches only; no personal data on-chain.</td></tr>
<tr><td>Li-Fi, underwater optical, web teleoperation</td><td><span class="pill">experimental</span> / <span class="pill warn">beta</span></td><td>Adapters and simulators; patent review before commercial use.</td></tr>
<tr><td>Acoustic underwater networking, swarm coordination, quantum annealing, homomorphic encryption</td><td><span class="pill violet">research</span></td><td>Interfaces only; classical baselines remain authoritative.</td></tr>
<tr><td>6G, quantum networking</td><td><span class="pill violet">future</span></td><td>Capability registry entries; not selectable.</td></tr>
</table>`
      },
      {
        id: "api",
        title: "API surface",
        html: `
<p>All endpoints return JSON. Mutating endpoints write domain events and audit rows. The API now spans 86 endpoints across 40 tables, including the all-commerce layer (channels, marketplaces, workers, delivery services, sales orders and fulfilment options).</p>
<table>
<tr><th>Area</th><th>Endpoints</th></tr>
<tr><td>Overview &amp; report</td><td><code>GET /api/health</code> · <code>GET /api/overview</code> · <code>GET /api/report</code></td></tr>
<tr><td>Catalogue</td><td><code>GET /api/suppliers</code> · <code>GET /api/products</code> · <code>GET /api/projects</code></td></tr>
<tr><td>Requirements</td><td><code>GET /api/requirements</code> · <code>GET /api/requirements/{id}/analysis</code> · <code>POST /api/requirements</code> · <code>POST /api/requirements/{id}/procure</code></td></tr>
<tr><td>Reverse auction</td><td><code>GET /api/rfqs</code> · <code>GET /api/rfqs/{id}</code> · <code>POST /api/rfqs/{id}/simulate-bid</code> · <code>POST /api/rfqs/{id}/award</code></td></tr>
<tr><td>Orders &amp; approvals</td><td><code>GET /api/orders</code> · <code>GET /api/approvals</code> · <code>POST /api/orders/{id}/approve|reject|receive</code></td></tr>
<tr><td>Inventory</td><td><code>GET /api/inventory</code> · <code>GET /api/inventory/proposals</code> · <code>POST /api/inventory/{id}/replenish|adjust</code> · <code>GET /api/stock-movements</code></td></tr>
<tr><td>Logistics</td><td><code>GET /api/shipments</code> · <code>POST /api/logistics/route</code></td></tr>
<tr><td>Robotics &amp; comms</td><td><code>GET /api/robots</code> · <code>POST /api/robots/{id}/assign</code> · <code>GET /api/robot-tasks</code> · <code>GET /api/devices</code> · <code>GET /api/protocols</code> · <code>POST /api/protocols/select</code></td></tr>
<tr><td>All-commerce</td><td><code>GET /api/channels</code> · <code>GET /api/marketplace-offers</code> · <code>GET /api/workers</code> · <code>GET /api/labour-bookings</code> · <code>GET /api/delivery-services</code> · <code>GET /api/commerce/summary</code> · <code>GET /api/fulfilment/options</code> · <code>GET/POST /api/sales-orders</code> · <code>GET /api/sales-orders/{id}</code> · <code>POST /api/sales-orders/{id}/fulfil</code> · <code>POST /api/workers/{id}/book|release</code></td></tr><tr><td>Hardening &amp; intelligence</td><td><code>POST /api/returns/{id}/approve|reject</code> · <code>GET /api/quarantine</code> · <code>POST /api/quarantine/{id}/resolve</code> · <code>GET /api/suppliers/scorecards</code> · <code>GET /api/suppliers/{id}/scorecard</code> · <code>POST /api/suppliers/onboard</code> · <code>GET /api/supplier-applications</code> · <code>POST /api/supplier-applications/{id}/decide</code> · <code>GET /api/price-alerts</code> · <code>POST /api/price-alerts/scan</code> · <code>POST /api/price-alerts/{id}/ack</code> · <code>GET /api/price-history</code> · <code>GET /api/integration/systems</code> · <code>GET /api/integration/contracts</code> · <code>POST /api/integration/systems/{code}/ping</code> · <code>POST /api/integration/invoke</code> · <code>GET /api/integration/outbox</code></td></tr><tr><td>Returns &amp; recommerce</td><td><code>GET /api/returns</code> · <code>POST /api/returns</code> · <code>GET /api/recommerce</code> · <code>GET /api/surplus</code> · <code>POST /api/surplus/{id}/act</code></td></tr><tr><td>Contracts</td><td><code>GET /api/contracts</code> · <code>POST /api/contracts</code> · <code>POST /api/contracts/{id}/calloff</code></td></tr><tr><td>Rentals &amp; subscriptions</td><td><code>GET /api/rental-agreements</code> · <code>POST /api/rental-agreements/{id}/return</code> · <code>GET /api/subscriptions</code> · <code>POST /api/subscriptions/{id}/status</code> · <code>POST /api/subscriptions/{id}/deliver</code></td></tr><tr><td>Market intelligence</td><td><code>GET /api/market/signals</code> · <code>GET /api/market/advice</code> (also embedded in every fulfilment quote)</td></tr><tr><td>Digital twin</td><td><code>POST /api/twin/simulate</code></td></tr>
<tr><td>Governance</td><td><code>GET/POST /api/policies</code> · <code>GET /api/events</code> · <code>GET /api/audit</code> · <code>GET /api/ip-registry</code></td></tr>
</table>`
      },
      {
        id: "run",
        title: "Running and testing",
        html: `
<pre style="overflow:auto;background:rgba(4,9,20,.65);border:1px solid var(--line);border-radius:12px;padding:10px 12px;font-family:var(--mono);font-size:11px;line-height:1.55">cd backend
python3 run.py --port 8787 --reset        # live API + front end at http://127.0.0.1:8787
python3 -m unittest discover -s tests     # 206 tests — engines, service, HTTP, commerce, market, hire, contracts, returns, hardening, integrity, integration

python3 tools/export_demo.py              # regenerate frontend/demo-data.js
python3 ../tools/build_panel.py           # rebuild the single-file offline panel + public report</pre>
<p>The front end automatically uses the live API when served over HTTP, and falls back to an in-browser implementation of the same rules when opened without a backend — so the demo is fully interactive either way. A seeded mixed-channel example is included: a food-app sales order awaiting fulfilment, a fulfilled online-store order combining marketplace and stock sourcing, and a booked site cleaner.</p>
<h3>Verification summary</h3>
<ul>
<li>206 automated Python tests + 113 in-app JS checks: spec matching, landed cost, scoring, policy, inventory, routing, protocols, all-commerce fulfilment (marketplace, cold chain, digital, labour, transport), sales-order workflows, full service flows and a live HTTP server.</li>
<li>All tests pass on Python 3.14 with SQLite 3.54 and zero third-party packages.</li>
<li>Static file serving blocks path traversal; API errors return structured JSON.</li>
</ul>`
      },
      {
        id: "roadmap",
        title: "Roadmap to Genesis production",
        html: `
<ol>
<li><strong>Repository audit &amp; mapping:</strong> compare these modules against the existing Genesis tree; reuse Genesis auth, event bus, database and agent runtime; avoid duplicate implementations.</li>
<li><strong>Persistence &amp; scale:</strong> move from SQLite to Genesis’s database, add row-level tenancy, idempotency keys, outbox events and background workers.</li>
<li><strong>Supplier connectors:</strong> real catalogue feeds, punch-out APIs, EDI, marketplace adapters — each isolated behind an adapter interface.</li>
<li><strong>Identity &amp; payments:</strong> OIDC, RBAC/ABAC, MFA, tokenised payment provider; no card data touches the AI layer.</li>
<li><strong>Agent layer:</strong> LLM-assisted requirement extraction from drawings, BOMs, PDFs and emails — suggestions only, validated by the deterministic engines and policy engine.</li>
<li><strong>IoT &amp; edge:</strong> MQTT/OPC UA ingestion for silos, weightbridges and RFID; edge nodes with offline operation.</li>
<li><strong>Robotics:</strong> ROS 2 bridge, fleet telemetry, WebRTC teleoperation, simulator validation and safety cases before physical deployment.</li>
<li><strong>Digital twin at scale:</strong> Monte-Carlo disruption modelling, network-wide resilience scoring and automated contingency playbooks.</li>
<li><strong>Regulatory modules:</strong> location-aware, versioned rules for procurement law, customs, tax, product safety and robotics regulation.</li>
</ol>
<p class="faint">This system does not provide legal advice. Technology maturity and IP statuses summarise the planning conversation and require counsel review before commercialisation.</p>`
      }
    ]
  };
})();
