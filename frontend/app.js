/* ASCM app shell: navigation, router, delegated actions and forms. */
(function () {
  "use strict";
  const ASCM = window.ASCM, Views = window.Views, state = ASCM.state, mem = ASCM.mem;
  const { esc, num, gbp, gbp0, gbp2, pct, titleCase, fmtDate, fmtDateTime, dueIn, timeAgo, initials } = ASCM.fmt;
  const { icon, pill, toast } = ASCM;
  const apiGet = ASCM.api.get, apiPost = ASCM.api.post;
  const { head, sPill, kpi, breakdownHtml, avatar } = ASCM.ui;

  const NAV = [
    { id: "overview", label: "Overview", icon: "home", group: "Workspace", primary: true },
    { id: "procure", label: "Procure", icon: "cart", group: "Workspace", primary: true },
    { id: "auction", label: "Reverse auction", icon: "tool", group: "Workspace", short: "Auction" },
    { id: "commerce", label: "Commerce", icon: "tag", group: "Workspace", short: "Commerce" },
    { id: "contracts", label: "Contracts", icon: "lock", group: "Workspace", short: "Contracts" },
    { id: "suppliers", label: "Suppliers", icon: "globe", group: "Operations" },
    { id: "labour", label: "Labour & services", icon: "user", group: "Operations", short: "Labour" },
    { id: "inventory", label: "Inventory", icon: "box", group: "Operations", primary: true },
    { id: "logistics", label: "Logistics", icon: "truck", group: "Operations", primary: true },
    { id: "recommerce", label: "Recommerce", icon: "leaf", group: "Operations", short: "Recommerce" },
    { id: "robotics", label: "Robotics & comms", icon: "cpu", group: "Operations", short: "Robotics" },
    { id: "twin", label: "Digital twin", icon: "layers", group: "Intelligence" },
    { id: "governance", label: "Governance", icon: "shield", group: "Intelligence" },
    { id: "report", label: "Public report", icon: "file", group: "Intelligence", short: "Report" }
  ];
  const GROUPS = ["Workspace", "Operations", "Intelligence"];
  let navSeq = 0;

  /* ---------------- shell ---------------- */
  function brandHtml() {
    return '<div class="brand"><div class="brand-mark">' + icon("layers") + '</div><div class="brand-text"><b>ASCM</b><span>Supply chain AI</span></div></div>';
  }
  function buildShell() {
    const app = document.getElementById("app");
    app.innerHTML =
      '<div class="shell"><aside class="sidebar" id="sidebar"></aside>' +
      '<div class="main"><header class="topbar">' +
      '<div class="mobile-only">' + brandHtml() + "</div>" +
      '<div class="desktop-only" id="top-title" style="font-weight:750;font-size:15px;letter-spacing:-.01em"></div>' +
      '<div class="topbar-spacer"></div><span class="demo-pill" id="mode-pill">Live API</span>' +
      '<button class="icon-btn" data-action="refresh" aria-label="Refresh" title="Refresh">' + icon("refresh") + '</button>' +
      '<button class="icon-btn bell-wrap" data-action="gov-tab" data-tab="approvals" aria-label="Approvals" title="Approvals">' + icon("bell") + '<span class="bell-badge hide" id="bell-badge">0</span></button>' +
      '</header><div class="nav-chips" id="nav-chips"></div><main class="content" id="content"></main></div></div>' +
      '<div class="bottom-nav mobile-only" id="bottom-nav"></div><div id="overlay"></div><div class="toast-wrap" id="toasts"></div>';
  }
  function navBtn(n, cls) {
    return '<button class="' + cls + (state.view === n.id ? " active" : "") + '" data-action="nav" data-view="' + n.id + '">' + icon(n.icon) + "<span>" + esc(n.label) + "</span></button>";
  }
  function renderNav() {
    const sb = document.getElementById("sidebar");
    if (sb) {
      let html = brandHtml();
      GROUPS.forEach((g) => {
        html += '<div class="side-label">' + g + "</div>";
        NAV.filter((n) => n.group === g).forEach((n) => {
          html += '<button class="side-item' + (state.view === n.id ? " active" : "") + '" data-action="nav" data-view="' + n.id + '">' + icon(n.icon) + "<span>" + esc(n.label) + "</span>" + (n.id === "governance" && mem.pendingApprovals ? '<span class="side-badge">' + mem.pendingApprovals + "</span>" : "") + "</button>";
        });
      });
      html += '<div class="side-foot">AI Supply Chain Management System<br>v' + esc(window.ASCM_REPORT.version) + ' · ' + (ASCM.api.isDemo() ? "offline demo engine" : "live API") + "</div>";
      sb.innerHTML = html;
    }
    const chips = document.getElementById("nav-chips");
    if (chips) chips.innerHTML = NAV.map((n) => '<button class="chip' + (state.view === n.id ? " active" : "") + '" data-action="nav" data-view="' + n.id + '">' + icon(n.icon) + (n.short || n.label) + "</button>").join("");
    const bn = document.getElementById("bottom-nav");
    if (bn) {
      bn.innerHTML = NAV.filter((n) => n.primary).map((n) => '<button class="' + (state.view === n.id ? "active" : "") + '" data-action="nav" data-view="' + n.id + '">' + icon(n.icon) + "<span>" + (n.short || n.label) + "</span>" + (n.id === "overview" && mem.pendingApprovals ? '<i class="b-badge"></i>' : "") + "</button>").join("") +
        '<button data-action="more-menu"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="5" cy="12" r="1.4"/><circle cx="12" cy="12" r="1.4"/><circle cx="19" cy="12" r="1.4"/></svg><span>More</span></button>';
    }
    const tt = document.getElementById("top-title");
    if (tt) { const n = NAV.find((x) => x.id === state.view); tt.textContent = n ? n.label : ""; }
    const mp = document.getElementById("mode-pill");
    if (mp) mp.textContent = ASCM.api.isDemo() ? "Demo data" : "Live API";
    const badge = document.getElementById("bell-badge");
    if (badge) { if (mem.pendingApprovals) { badge.textContent = mem.pendingApprovals; badge.classList.remove("hide"); } else badge.classList.add("hide"); }
    const activeChip = document.querySelector("#nav-chips .chip.active");
    if (activeChip && activeChip.scrollIntoView) { try { activeChip.scrollIntoView({ inline: "center", block: "nearest", behavior: "smooth" }); } catch (e) {} }
  }
  function captureMeta(data) {
    if (!data) return;
    if (data.kpis && data.kpis.pending_approvals !== undefined) mem.pendingApprovals = data.kpis.pending_approvals;
    else if (data.approvals && Array.isArray(data.approvals)) mem.pendingApprovals = data.approvals.filter((a) => a.status === "pending").length;
  }

  /* ---------------- router ---------------- */
  function skeletonHtml() {
    return '<div class="view"><div class="skeleton" style="height:26px;width:48%;margin-bottom:10px"></div><div class="skeleton" style="height:12px;width:70%;margin-bottom:18px"></div>' +
      '<div class="kpi-grid" style="margin-bottom:12px">' + [1, 2, 3, 4].map(() => '<div class="skeleton" style="height:92px;border-radius:16px"></div>').join("") + "</div>" +
      '<div class="skeleton" style="height:120px;border-radius:18px;margin-bottom:12px"></div><div class="skeleton" style="height:220px;border-radius:18px;margin-bottom:12px"></div><div class="skeleton" style="height:160px;border-radius:18px"></div></div>';
  }
  function errorHtml() {
    return '<div class="view">' + head("Something went wrong") + '<div class="card">' + ASCM.empty(esc(state.error || "Unknown error"), "alert") + '<div class="row" style="justify-content:center"><button class="btn sm" data-action="refresh">' + icon("refresh") + "Try again</button></div></div></div>";
  }
  function renderContent() {
    const host = document.getElementById("content");
    if (!host) return;
    if (state.loading) { host.innerHTML = skeletonHtml(); return; }
    if (state.error) { host.innerHTML = errorHtml(); return; }
    const v = Views[state.view];
    if (!v) { host.innerHTML = ASCM.empty("Unknown view", "alert"); return; }
    try { host.innerHTML = v.render(state.data || {}, state.params || {}); }
    catch (e) { console.error(e); host.innerHTML = '<div class="view"><div class="card">' + ASCM.empty("Render error: " + (e && e.message), "alert") + "</div></div>"; }
  }
  async function loadCurrent(showSkeleton) {
    const seq = ++navSeq;
    if (showSkeleton) { state.loading = true; state.error = null; renderContent(); }
    let data = null, error = null;
    try { data = await Views[state.view].load(state.params || {}); }
    catch (e) { error = e && e.message ? e.message : String(e); }
    if (seq !== navSeq) return;
    if (error) { state.error = error; state.loading = false; }
    else { state.data = data; state.error = null; state.loading = false; captureMeta(data); }
    renderNav(); renderContent();
  }
  function go(view, params, opts) {
    if (!Views[view]) view = "overview";
    params = params || {};
    if (opts && opts.sub) Object.assign(state.sub, opts.sub);
    const changed = state.view !== view || JSON.stringify(state.params) !== JSON.stringify(params);
    state.view = view; state.params = params;
    renderNav();
    if (changed && !(opts && opts.keepScroll)) window.scrollTo(0, 0);
    loadCurrent(true);
  }
  async function reloadSoft() { await loadCurrent(false); }

  /* ---------------- buttons / busy ---------------- */
  function busy(el, label) {
    if (!el) return function () {};
    const orig = el.innerHTML; el.disabled = true;
    el.innerHTML = '<span class="spinner"></span>' + (label || "Working");
    return function () { el.disabled = false; el.innerHTML = orig; };
  }
  const handleError = (e) => { console.error(e); toast((e && e.message) || "Request failed", "error"); };

  /* ---------------- sheets ---------------- */
  function requirementSheet() {
    const p = mem.procure || {};
    const projects = p.projects || [], products = p.products || [];
    if (!projects.length || !products.length) { toast("Catalogue not loaded yet — try again in a moment", "error"); return; }
    const cats = {};
    products.forEach((pr) => { (cats[pr.category] = cats[pr.category] || []).push(pr); });
    const in7 = new Date(Date.now() + 7 * 86400000).toISOString().slice(0, 10);
    const body = '<form id="req-form">' +
      '<div class="field"><label>Project</label><select id="rf-project" class="input" required>' + projects.map((pr) => '<option value="' + pr.id + '">' + esc(pr.code + " — " + pr.name) + "</option>").join("") + "</select></div>" +
      '<div class="field"><label>Product or material</label><select id="rf-product" class="input" required>' + Object.keys(cats).sort().map((c) => '<optgroup label="' + esc(c) + '">' + cats[c].map((pr) => '<option value="' + pr.id + '">' + esc(pr.name) + " (" + esc(pr.unit) + ")" + (pr.price_range && pr.price_range.min ? " · from " + gbp2(pr.price_range.min) : "") + "</option>").join("") + "</optgroup>").join("") + "</select></div>" +
      '<div class="field-row"><div class="field"><label>Quantity</label><input id="rf-qty" class="input" type="number" min="0.01" step="any" value="10" required inputmode="decimal"></div>' +
      '<div class="field"><label>Needed by</label><input id="rf-date" class="input" type="date" value="' + in7 + '" required></div></div>' +
      '<div class="field-row"><div class="field"><label>Priority</label><select id="rf-priority" class="input"><option value="high">High</option><option value="medium" selected>Medium</option><option value="low">Low</option></select></div>' +
      '<div class="field"><label>Min quality (0–1)</label><input id="rf-quality" class="input" type="number" min="0" max="1" step="0.01" value="0.85" inputmode="decimal"></div></div>' +
      '<div class="field"><label>Notes (optional)</label><textarea id="rf-notes" class="input" placeholder="e.g. Steel frame Phase 2 — S355JR required, delivery to site gate 2"></textarea></div>' +
      '<div class="report-callout" style="margin-bottom:10px">' + icon("spark") + " The agent pipeline will search the catalogue, price total landed cost, check quality and risk, then recommend a supplier.</div>" +
      '<button class="btn block" type="submit">' + icon("spark") + "Analyse requirement</button></form>";
    ASCM.openSheet({ title: "New requirement", sub: "Describe the need — AI does the sourcing.", body });
  }

  function supplierSheet(id) {
    const s = (mem.suppliers || []).find((x) => x.id === Number(id));
    if (!s) return;
    const score = 0.45 * s.on_time_rate + 0.25 * s.quality_score + 0.2 * (1 - s.risk_score) + 0.1 * s.sustainability;
    const body = '<div class="row top gap-14"><div class="grow"><div class="row wrap gap-6">' + (s.preferred ? pill("Preferred supplier", "cyan", false) : pill("Standard supplier", "", false)) + (s.risk_score > 0.25 ? pill("Elevated risk", "bad", false) : pill("Low risk", "ok", false)) + "</div>" +
      '<div class="muted small mt-8">' + esc(s.city) + (s.region ? ", " + esc(s.region) : "") + " · " + esc(s.country) + "<br>" + esc(s.category) + "</div></div>" + ASCM.scoreRing(score) + "</div>" +
      '<div class="metric-row mt-12">' +
      '<div class="metric-chip"><span class="mc-label">Rating</span><span class="mc-value">★ ' + num(s.rating, 1) + '</span></div>' +
      '<div class="metric-chip"><span class="mc-label">On-time</span><span class="mc-value">' + Math.round(s.on_time_rate * 100) + '%</span></div>' +
      '<div class="metric-chip"><span class="mc-label">Quality</span><span class="mc-value">' + num(s.quality_score, 2) + '</span></div>' +
      '<div class="metric-chip"><span class="mc-label">Risk</span><span class="mc-value">' + num(s.risk_score, 2) + '</span></div>' +
      '<div class="metric-chip"><span class="mc-label">Sustainability</span><span class="mc-value">' + num(s.sustainability, 2) + '</span></div>' +
      '<div class="metric-chip"><span class="mc-label">Lead time</span><span class="mc-value">' + s.lead_time_days + ' d</span></div>' +
      "</div>" +
      '<div class="spec-grid mt-12">' +
      '<div class="spec-item"><div class="si-label">Delivery</div><div class="si-value">' + (s.delivery ? "Available" : "Not offered") + '</div></div>' +
      '<div class="spec-item"><div class="si-label">Pickup</div><div class="si-value">' + (s.pickup ? "Available" : "—") + '</div></div>' +
      '<div class="spec-item"><div class="si-label">Monthly capacity</div><div class="si-value">' + num(s.monthly_capacity_units) + ' units</div></div>' +
      '<div class="spec-item"><div class="si-label">Catalogue offers</div><div class="si-value">' + (s.offer_count || 0) + '</div></div>' +
      "</div>" +
      '<div class="section-title" style="margin-top:14px">Certifications</div><div class="row wrap gap-6">' + ((s.certifications || []).length ? s.certifications.map((c) => pill(c, "ok", false)).join("") : '<span class="muted small">None recorded</span>') + "</div>" +
      (s.banned ? '<div class="report-callout mt-12" style="border-left-color:var(--rose);background:rgba(251,113,133,.08)">' + icon("alert") + " This supplier is on the blocked list — offers are excluded.</div>" : "");
    ASCM.openSheet({ title: s.name, sub: "Supplier profile", body, actions: '<button class="btn ghost" data-action="close-sheet">Close</button>' });
  }

  function proposalSheet(id) {
    const inv = mem.inventory || {};
    const p = (inv.proposals || []).find((x) => x.inventory_id === Number(id));
    if (!p) return;
    const bs = p.best_supply;
    const tone = ({ APPROVAL_REQUIRED: "warn", AUTO_APPROVED: "ok", RECOMMENDATION: "info", MANUAL_REVIEW: "", BLOCKED: "bad", NO_SUPPLY: "bad" })[p.action] || "";
    let body = '<div class="row wrap gap-6">' + sPill(p.stockout_risk || "ok", p.stockout_risk ? titleCase(p.stockout_risk) + " stockout risk" : "Healthy") + pill(p.action, tone, false) + "</div>" +
      '<div class="muted small mt-8">' + esc(p.warehouse) + " · " + esc(p.sku) + " · daily usage " + num(p.avg_daily_usage) + " " + esc(p.unit) + "</div>" +
      '<div class="metric-row mt-12">' +
      '<div class="metric-chip"><span class="mc-label">Available</span><span class="mc-value">' + num(p.available) + " " + esc(p.unit) + '</span></div>' +
      '<div class="metric-chip"><span class="mc-label">Reorder point</span><span class="mc-value">' + num(p.reorder_point) + '</span></div>' +
      '<div class="metric-chip"><span class="mc-label">Safety stock</span><span class="mc-value">' + num(p.safety_stock) + '</span></div>' +
      '<div class="metric-chip"><span class="mc-label">Max stock</span><span class="mc-value">' + num(p.max_stock) + '</span></div>' +
      '<div class="metric-chip"><span class="mc-label">Days cover</span><span class="mc-value">' + (p.days_of_cover === null ? "—" : p.days_of_cover) + '</span></div>' +
      '<div class="metric-chip"><span class="mc-label">Lead time</span><span class="mc-value">' + p.lead_time_days + ' d</span></div>' +
      '<div class="metric-chip"><span class="mc-label">EOQ</span><span class="mc-value">' + num(p.eoq) + '</span></div>' +
      '<div class="metric-chip"><span class="mc-label">Suggested order</span><span class="mc-value" style="color:var(--cyan)">' + num(p.suggested_qty) + " " + esc(p.unit) + '</span></div>' +
      '<div class="metric-chip"><span class="mc-label">7-day forecast</span><span class="mc-value">' + num(p.forecast_7d) + '</span></div>' +
      '<div class="metric-chip"><span class="mc-label">30-day forecast</span><span class="mc-value">' + num(p.forecast_30d) + '</span></div>' +
      "</div>";
    if (bs) {
      body += '<div class="card tight mt-12"><div class="card-head"><h3>' + icon("award") + "Recommended supply</h3>" + (p.savings_vs_worst > 0 ? pill("saves " + gbp0(p.savings_vs_worst), "ok", false) : "") + "</div>" +
        '<div class="row wrap gap-6"><b>' + esc(bs.supplier.name) + "</b>" + pill(ASCM.ui.matchLabel(bs.match_level), ASCM.ui.matchClass(bs.match_level), false) + pill("ETA " + bs.eta_days + "d", "info", false) + "</div>" +
        '<div class="xs muted mt-4">' + gbp2(bs.unit_price) + " per " + esc(p.unit) + " · " + num(bs.distance_km, 1) + " km · score " + num(bs.score, 3) + " · landed total</div>" +
        '<div class="cand-price mt-4">' + gbp2(p.landed.total) + "</div>" +
        breakdownHtml(p.landed) + "</div>";
    }
    if (p.policy_preview) {
      body += '<div class="section-title">Policy preview · ' + esc(p.policy_preview.decision.replace("_", " ").toLowerCase()) + "</div>" +
        p.policy_preview.checks.map((c) => '<div class="sit-row"><span class="sit-dot ' + (c.passed ? "ok" : "bad") + '"></span><span class="grow">' + esc(c.detail) + "</span>" + (c.passed ? '<span class="pill ok">pass</span>' : '<span class="pill bad">fail</span>') + "</div>").join("");
    }
    const actions = (p.action !== "NO_SUPPLY" && p.action !== "BLOCKED") ? '<button class="btn ghost" data-action="close-sheet">Close</button><button class="btn" data-action="replenish" data-id="' + p.inventory_id + '">' + icon("send") + "Raise replenishment order</button>" : '<button class="btn ghost" data-action="close-sheet">Close</button>';
    ASCM.openSheet({ title: p.product_name, sub: "Replenishment proposal", body, actions });
  }

  function adjustSheet(id) {
    const i = (mem.inventory && mem.inventory.inventory || []).find((x) => x.id === Number(id));
    if (!i) return;
    const body = '<div class="muted small mb-12">' + esc(i.product_name) + " · " + esc(i.warehouse) + " · on hand " + num(i.on_hand) + " " + esc(i.unit) + "</div>" +
      '<form id="adjust-form" data-id="' + i.id + '"><div class="field-row"><div class="field"><label>Change (+/−)</label><input id="adj-delta" class="input" type="number" step="any" value="-1" required inputmode="decimal"></div>' +
      '<div class="field"><label>Reason</label><input id="adj-reason" class="input" value="Manual adjustment"></div></div>' +
      '<button class="btn block" type="submit">' + icon("check") + "Apply adjustment</button></form>";
    ASCM.openSheet({ title: "Adjust stock", sub: "Writes a stock movement and audit entry", body });
  }

  async function assignSheet(id) {
    const r = (Views.robotics._robots || []).find((x) => x.id === Number(id));
    if (!r) return;
    let projects = mem.projects;
    if (!projects) { try { projects = await apiGet("/projects"); mem.projects = projects; } catch (e) { projects = []; } }
    const body = '<div class="muted small mb-12">Assigning <b>' + esc(r.name) + "</b> (" + esc(r.code) + ") · " + esc(r.sector) + " · " + esc(r.location) + "</div>" +
      '<form id="assign-form" data-id="' + r.id + '"><div class="field"><label>Task</label><input id="as-task" class="input" required placeholder="e.g. Inspect roof membrane and report thermal anomalies" value="' + esc(r.sector === "Underwater" ? "Inspect dock wall and map debris" : r.sector === "Public services" ? "Deliver accessibility equipment" : "Site inspection round") + '"></div>' +
      '<div class="field-row"><div class="field"><label>Project (optional)</label><select id="as-project" class="input"><option value="">— none —</option>' + projects.map((p) => '<option value="' + p.id + '">' + esc(p.code + " — " + p.name.split("—")[0].trim()) + "</option>").join("") + "</select></div>" +
      '<div class="field"><label>Priority</label><select id="as-priority" class="input"><option value="high">High</option><option value="medium" selected>Medium</option><option value="low">Low</option></select></div></div>' +
      '<button class="btn block violet" type="submit">' + icon("cpu") + "Assign task</button></form>";
    ASCM.openSheet({ title: "Assign robot task", sub: "Safety guards: maintenance and low battery are blocked", body });
  }

  function rejectSheet(orderId, po) {
    const body = '<form id="reject-form" data-id="' + orderId + '"><div class="field"><label>Reason (optional)</label><input id="rej-reason" class="input" placeholder="e.g. Budget freeze — re-tender next quarter"></div><button class="btn danger block" type="submit">' + icon("x") + "Reject " + esc(po || "order") + "</button></form>";
    ASCM.openSheet({ title: "Reject purchase order", sub: "The requester is notified and the RFQ can be re-run later.", body });
  }

  function confirmAward(rfqId, bidId) {
    const d = ASCM.mem.auction && ASCM.mem.auction.detail;
    if (!d) return;
    const bid = d.bids.find((b) => b.id === Number(bidId));
    if (!bid) return;
    const body = '<div class="card tight"><div class="row wrap gap-6"><b>' + esc(bid.supplier.name) + "</b>" + (bid.is_recommended ? pill("AI recommended", "violet", false) : "") + (bid.is_cheapest ? pill("Cheapest", "ok", false) : "") + "</div>" +
      '<div class="xs muted mt-4">' + gbp2(bid.unit_price) + " / " + esc(d.product.unit) + " · ETA " + bid.eta_days + "d · quality " + num(bid.quality_score, 2) + " · " + ASCM.ui.matchLabel(bid.match_level) + "</div>" +
      '<div class="cand-price mt-8">' + gbp2(bid.landed_total) + '</div><div class="xs muted">total landed cost · ' + num(bid.qty) + " " + esc(d.product.unit) + "</div>" +
      breakdownHtml(bid.landed) + "</div>" +
      '<div class="report-callout mt-12">Awarding will re-evaluate the seven policy rules. Orders above the auto-approval limit of ' + gbp0(Number((ASCM.mem.policies || {}).auto_approve_limit || 250)) + " are routed to human approval.</div>";
    ASCM.openSheet({ title: "Award " + d.rfq.code, sub: "Confirm the winning bid", body, actions: '<button class="btn ghost" data-action="close-sheet">Cancel</button><button class="btn" data-action="confirm-award" data-rfq="' + rfqId + '" data-bid="' + bidId + '">' + icon("check") + "Award &amp; create PO</button>" });
  }

  function orderResultSheet(res, title, sub) {
    const o = res.order, pol = res.policy;
    let body = '<div class="card tight"><div class="row wrap gap-6"><b style="font-size:15px">' + esc(o.po_number) + "</b>" + sPill(o.status) + "</div>" +
      '<div class="muted small mt-8">' + esc(o.supplier_name || "") + " · " + esc(o.product_name || "") + " · " + num(o.qty) + " " + esc(o.unit || "") + "</div>" +
      '<div class="cand-price mt-8">' + gbp2(o.landed_cost) + '</div><div class="xs muted">total landed cost · ETA ' + esc(fmtDate(o.eta)) + " (" + dueIn(o.eta) + ")</div>" +
      (o.notes ? '<div class="xs muted mt-8">' + esc(o.notes) + "</div>" : "") + "</div>";
    if (pol) {
      body += '<div class="section-title">Policy evaluation</div><div class="row wrap gap-6">' + sPill(pol.decision) + "</div>" +
        '<div class="mt-8">' + pol.checks.map((c) => '<div class="sit-row"><span class="sit-dot ' + (c.passed ? "ok" : "bad") + '"></span><span class="grow">' + esc(c.detail) + "</span>" + (c.passed ? '<span class="pill ok">pass</span>' : '<span class="pill bad">fail</span>') + "</div>").join("") + "</div>";
    }
    if (o.status === "pending_approval") body += '<div class="report-callout mt-12">' + icon("shield") + " This order is now in the approval queue. Approve it to create the shipment.</div>";
    else if (o.status === "approved") body += '<div class="report-callout mt-12" style="border-left-color:var(--emerald);background:rgba(52,211,153,.07)">' + icon("truck") + " Approved automatically by policy — a shipment has been scheduled.</div>";
    let actions = "";
    if (o.status === "pending_approval") actions += '<button class="btn success" data-action="approve-order" data-id="' + o.id + '">' + icon("check") + "Approve now</button>";
    actions += '<button class="btn ghost" data-action="close-sheet">Done</button>';
    ASCM.openSheet({ title: title, sub: sub, body, actions });
  }

  const CT_LABEL = { materials: "Materials", retail: "Retail", food: "Food", digital: "Digital", labour: "Labour", transport: "Transport", rental: "Rental", subscription: "Subscription" };
  const SO_LABEL = { sourcing: "Sourcing", in_progress: "In progress", fulfilled: "Fulfilled", cancelled: "Cancelled" };

  function newSalesOrderSheet() {
    const c = mem.commerce || {};
    const products = (c.products || []).filter((p) => p.sale_price !== null && p.sale_price !== undefined);
    if (!products.length || !(c.channels || []).length) { toast("Catalogue not loaded yet — try again", "error"); return; }
    const rowHtml = (i) => '<div class="card tight" style="margin-bottom:8px"><div class="xs muted mb-4">Item ' + i + '</div><div class="field"><select class="input so-product" data-row="' + i + '"><option value="">— none —</option>' + products.map((p) => '<option value="' + p.id + '">' + esc(p.name) + " (" + esc(p.unit) + ") · " + esc(CT_LABEL[p.commerce_type] || p.commerce_type) + " · " + gbp2(p.sale_price) + "</option>").join("") + '</select></div><div class="field-row"><div class="field"><label>Qty</label><input class="input so-qty" data-row="' + i + '" type="number" min="0.01" step="any" value="1" inputmode="decimal"></div><div class="field"><label>Unit price (optional)</label><input class="input so-price" data-row="' + i + '" type="number" min="0" step="0.01" placeholder="RRP" inputmode="decimal"></div></div></div>';
    const body = '<form id="so-form">' +
      '<div class="field"><label>Channel</label><select id="so-channel" class="input">' + c.channels.map((ch) => '<option value="' + ch.id + '"' + (Number(ch.id) === 3 ? " selected" : "") + ">" + esc(ch.name) + (Number(ch.fee_pct) > 0 ? " · " + (Number(ch.fee_pct) * 100).toFixed(1) + "% fee" : "") + "</option>").join("") + "</select></div>" +
      '<div class="field-row"><div class="field"><label>Customer</label><input id="so-customer" class="input" placeholder="Customer name" value="Walk-in customer"></div><div class="field"><label>Type</label><select id="so-ctype" class="input"><option value="consumer">Consumer</option><option value="business">Business</option></select></div></div>' +
      '<div class="field-row"><div class="field"><label>Priority</label><select id="so-priority" class="input"><option value="high">High</option><option value="medium" selected>Medium</option><option value="low">Low</option></select></div><div class="field"><label>Needed by (optional)</label><input id="so-date" class="input" type="date"></div></div>' +
      rowHtml(1) + rowHtml(2) +
      '<div class="field"><label>Note</label><input id="so-note" class="input" placeholder="Optional note"></div>' +
      '<button class="btn block" type="submit">' + icon("cart") + "Create sales order &amp; plan fulfilment</button></form>";
    ASCM.openSheet({ title: "New sales order", sub: "Mix physical, food, digital, labour and delivery lines on any channel.", body });
  }

  function soSheet(so) {
    if (!so) return;
    let body = '<div class="row wrap gap-6">' + pill(so.channel_name || "—", "violet", false) + pill(titleCase(so.customer_type || "consumer"), "outline", false) + (so.priority === "high" ? pill("High priority", "bad", false) : "") + "</div>" +
      '<div class="muted small mt-8">' + esc(so.customer_name) + " · " + esc(so.code) + " · " + timeAgo(so.created_at) + "</div>" +
      (so.note ? '<div class="xs muted mt-4">' + esc(so.note) + "</div>" : "") +
      '<div class="metric-row mt-12">' +
      '<div class="metric-chip"><span class="mc-label">Subtotal</span><span class="mc-value">' + gbp2(so.subtotal) + '</span></div>' +
      '<div class="metric-chip"><span class="mc-label">Channel fee</span><span class="mc-value">' + gbp2(so.channel_fee) + '</span></div>' +
      '<div class="metric-chip"><span class="mc-label">Fulfilment cost</span><span class="mc-value">' + gbp2(so.total_cost) + '</span></div>' +
      '<div class="metric-chip"><span class="mc-label">Margin</span><span class="mc-value" style="color:var(--emerald)">' + gbp2(so.margin) + "</span></div></div>";
    body += '<div class="section-title">Items · ' + so.items.length + "</div>";
    body += so.items.map((it) => {
      const plan = it.status === "sourcing" ? it.preview : it.option;
      const st = it.status === "sourcing" ? "Sourcing" : titleCase(it.status);
      return '<div class="card tight" style="margin-bottom:8px"><div class="row top" style="justify-content:space-between;gap:8px"><div class="grow"><div class="row wrap gap-4"><b style="font-size:12.5px">' + esc(it.product_name) + "</b>" + pill(titleCase(it.commerce_type || "materials"), it.commerce_type === "food" ? "ok" : it.commerce_type === "labour" ? "violet" : "cyan", false) + "</div><div class=\"xs muted mt-4\">" + num(it.qty) + " " + esc(it.unit || "") + " × " + gbp2(it.unit_price) + " = " + gbp2(Number(it.qty) * Number(it.unit_price)) + "</div></div>" + sPill(it.status, st) + "</div>" +
        (plan && (plan.title || plan.source) ? '<div class="xs mt-8" style="color:#cbd6ec">' + (it.status === "sourcing" ? "AI plan: " : "Fulfilled via: ") + esc(plan.title || plan.source) + (plan.total_cost !== undefined ? " · " + gbp2(plan.total_cost) + (plan.eta_days !== undefined ? " · ETA " + plan.eta_days + "d" : "") : "") + "</div>" : "") +
        (it.cost !== null && it.cost !== undefined ? '<div class="xs muted mt-4">Cost ' + gbp2(it.cost) + " · margin " + gbp2(it.margin) + (it.ref ? " · ref " + esc(it.ref) : "") + "</div>" : "") + "</div>";
    }).join("");
    let actions = '<button class="btn ghost" data-action="close-sheet">Close</button>';
    if (!["fulfilled", "cancelled"].includes(so.status)) actions += '<button class="btn" data-action="fulfil-so" data-id="' + so.id + '">' + icon("send") + "Fulfil order (AI plan)</button>";
    ASCM.openSheet({ title: so.code, sub: "Sales order · " + (SO_LABEL[so.status] || titleCase(so.status)), body, actions });
  }

  function bookWorkerSheet(id) {
    const w = ((mem.labour && mem.labour.workers) || []).find((x) => x.id === Number(id));
    if (!w) return;
    const tomorrow = new Date(Date.now() + 86400000).toISOString().slice(0, 10);
    const body = '<div class="muted small mb-12">' + esc(w.name) + " · " + esc(w.trade) + " · " + esc(w.city) + " · " + gbp2(w.day_rate) + "/day · ★ " + num(w.rating, 1) + "</div>" +
      '<form id="book-form" data-id="' + w.id + '"><div class="field"><label>Task</label><input id="bk-task" class="input" required value="' + esc(w.trade) + ' — site works"></div>' +
      '<div class="field-row"><div class="field"><label>Days</label><input id="bk-days" class="input" type="number" min="1" step="0.5" value="1" inputmode="decimal"></div>' +
      '<div class="field"><label>Start date</label><input id="bk-date" class="input" type="date" value="' + tomorrow + '"></div></div>' +
      '<button class="btn block" type="submit">' + icon("check") + "Confirm booking</button></form>";
    ASCM.openSheet({ title: "Book " + w.name, sub: "Booking reserves the worker and blocks them from other quotes.", body });
  }

  function newContractSheet() {
    const c = mem.contracts || {};
    const suppliers = (c.suppliers || []).filter((x) => (x.offer_count || 0) > 0 || true), products = c.products || [];
    if (!suppliers.length || !products.length) { toast("Catalogue not loaded yet — open Contracts again", "error"); return; }
    const in90 = new Date(Date.now() + 90 * 86400000).toISOString().slice(0, 10);
    const body = '<form id="contract-form">' +
      '<div class="field"><label>Title</label><input id="ct-title" class="input" placeholder="e.g. Structural steel framework 2028"></div>' +
      '<div class="field"><label>Supplier</label><select id="ct-supplier" class="input">' + suppliers.map((x) => '<option value="' + x.id + '">' + esc(x.name) + " · " + esc(x.city) + "</option>").join("") + "</select></div>" +
      '<div class="field"><label>Product</label><select id="ct-product" class="input">' + products.map((x) => '<option value="' + x.id + '">' + esc(x.name) + " (" + esc(x.unit) + ")" + (x.price_range && x.price_range.min ? " · list from " + gbp2(x.price_range.min) : "") + "</option>").join("") + "</select></div>" +
      '<div class="field-row"><div class="field"><label>Locked unit price</label><input id="ct-price" class="input" type="number" min="0.01" step="0.01" required inputmode="decimal" placeholder="e.g. 842.80"></div>' +
      '<div class="field"><label>Committed quantity</label><input id="ct-qty" class="input" type="number" min="1" step="any" value="50" required inputmode="decimal"></div></div>' +
      '<div class="field"><label>End date</label><input id="ct-end" class="input" type="date" value="' + in90 + '" required></div>' +
      '<div class="field"><label>Notes (optional)</label><input id="ct-notes" class="input" placeholder="Terms, delivery, indexation"></div>' +
      '<button class="btn block" type="submit">' + icon("lock") + "Create framework contract</button></form>";
    ASCM.openSheet({ title: "New framework contract", sub: "Lock a price and a committed volume with a supplier.", body });
  }

  function calloffSheet(id) {
    const c = ((mem.contracts && mem.contracts.contracts) || []).find((x) => x.id === Number(id));
    if (!c) return;
    const body = '<div class="muted small mb-12"><b>' + esc(c.code) + " · " + esc(c.title) + "</b><br>" + esc(c.supplier_name) + " · locked " + gbp2(c.unit_price) + " / " + esc(c.unit) + " · " + num(c.remaining) + " " + esc(c.unit) + " remaining · ends " + esc(fmtDate(c.end_date)) + "</div>" +
      '<form id="calloff-form" data-id="' + c.id + '"><div class="field"><label>Quantity (' + esc(c.unit) + ')</label><input id="co-qty" class="input" type="number" min="0.01" step="any" max="' + c.remaining + '" value="' + Math.min(Number(c.remaining), 5) + '" required inputmode="decimal"></div>' +
      '<div class="field"><label>Note (optional)</label><input id="co-note" class="input" placeholder="e.g. for Riverside Phase 2"></div>' +
      '<button class="btn block" type="submit">' + icon("send") + "Call off at the locked price</button></form>";
    ASCM.openSheet({ title: "Call off " + c.code, sub: "Raises a purchase order at the contract rate.", body });
  }

  function returnSheet() {
    const rc = mem.recommerce || {};
    const products = rc.products || [];
    if (!products.length) { toast("Catalogue not loaded yet — open Recommerce again", "error"); return; }
    const body = '<form id="return-form">' +
      '<div class="field"><label>Product</label><select id="rt-product" class="input">' + products.map((p) => '<option value="' + p.id + '">' + esc(p.name) + " (" + esc(p.unit) + ")" + (p.sale_price ? " · " + gbp2(p.sale_price) : "") + "</option>").join("") + "</select></div>" +
      '<div class="field-row"><div class="field"><label>Quantity</label><input id="rt-qty" class="input" type="number" min="0.01" step="any" value="1" required inputmode="decimal"></div>' +
      '<div class="field"><label>Condition</label><select id="rt-condition" class="input"><option value="new">New / unopened</option><option value="opened">Opened / used</option><option value="damaged">Damaged / faulty</option></select></div></div>' +
      '<div class="field"><label>Return ground (drives refund policy)</label><select id="rt-ground" class="input"><option value="change_of_mind">Change of mind (policy %)</option><option value="faulty">Faulty / not as described (statutory 100%)</option><option value="warranty">Warranty claim (100%)</option><option value="transit_damage">Transit damage (100%)</option><option value="wrong_item">Incorrect item delivered (100%)</option><option value="recall">Product recall / safety (100%)</option><option value="customer_damage">Customer damage (0% default)</option><option value="commercial">Commercial / B2B (policy %)</option></select></div>' +
      '<div class="report-callout" style="margin-bottom:10px">Faulty, warranty, transit-damage, recall and wrong-item returns always go to quarantine for inspection — never straight to stock, resale or donation. Refunds are recorded only; no payment is initiated.</div>' +
      '<div class="field"><label>Customer</label><input id="rt-customer" class="input" value="Walk-in customer"></div>' +
      '<div class="field"><label>Reason (optional)</label><input id="rt-reason" class="input" placeholder="e.g. Wrong size / faulty on arrival"></div>' +
      '<button class="btn block" type="submit">' + icon("refresh") + "Process return</button></form>";
    ASCM.openSheet({ title: "New return (RMA)", sub: "Refund, restock/recommerce action and stock movement are calculated automatically.", body });
  }

  function moreMenu() {
    const body = '<div class="col gap-8">' + NAV.filter((n) => !n.primary).map((n) => '<button class="list-item click" style="border:1px solid var(--line);border-radius:13px;padding:11px 12px" data-action="nav" data-view="' + n.id + '"><div class="avatar violet">' + icon(n.icon) + '</div><div class="li-main"><div class="li-title">' + esc(n.label) + '</div><div class="li-sub">' + esc(n.group) + '</div></div>' + icon("chevron") + "</button>").join("") + "</div>";
    ASCM.openSheet({ title: "All workspaces", sub: "Everything in the session", body });
  }

  /* ---------------- click actions ---------------- */
  document.addEventListener("click", async function (e) {
    const el = e.target.closest("[data-action]");
    if (!el) return;
    const action = el.dataset.action;
    if (action === "close-sheet") {
      if (el.classList.contains("backdrop") && e.target !== el) return;
      ASCM.closeSheet(); return;
    }
    try {
      switch (action) {
        case "nav": ASCM.closeSheet(); go(el.dataset.view); return;
        case "more-menu": moreMenu(); return;
        case "refresh": { delete state.sub.analysis; delete state.sub.twinResult; delete state.sub.protoResult; delete state.sub.routeResult; await loadCurrent(true); return; }
        case "open-req": go("procure", { id: Number(el.dataset.id) }); return;
        case "open-rfq": go("auction", { id: Number(el.dataset.id) }); return;
        case "new-req": requirementSheet(); return;
        case "open-supplier": supplierSheet(el.dataset.id); return;
        case "supplier-filter": state.sub.supplierFilter = el.dataset.filter; renderContent(); return;
        case "proposal-sheet": proposalSheet(el.dataset.id); return;
        case "adjust-inv": adjustSheet(el.dataset.id); return;
        case "assign-robot": await assignSheet(el.dataset.id); return;
        case "approve-order": {
          const done = busy(el, "Approving");
          el.innerHTML = '<span class="spinner"></span>';
          try {
            const res = await apiPost("/orders/" + el.dataset.id + "/approve", { actor: "J. Powell" });
            if (!res || res.ok === false) { done(); toast((res && res.message) || "Could not approve", "error"); return; }
            ASCM.closeSheet();
            toast(res.order.po_number + " approved — shipment scheduled", "success");
            mem.pendingApprovals = Math.max(0, (mem.pendingApprovals || 1) - 1);
            delete state.sub.analysis;
            await reloadSoft();
          } catch (err) { done(); handleError(err); }
          return;
        }
        case "reject-order": {
          const a = (state.data.approvals || []).find((x) => Number(x.order_id) === Number(el.dataset.id));
          rejectSheet(Number(el.dataset.id), a ? a.po_number : "order"); return;
        }
        case "receive-order": {
          const done = busy(el, "Receiving");
          try {
            const res = await apiPost("/orders/" + el.dataset.id + "/receive", {});
            if (!res || res.ok === false) { done(); toast((res && res.message) || "Could not receive", "error"); return; }
            toast(res.order.po_number + " received into stock", "success");
            delete state.sub.routeResult;
            await reloadSoft();
          } catch (err) { done(); handleError(err); }
          return;
        }
        case "procure-rfq": {
          const reqId = el.dataset.req;
          const restore = busy(el, "Creating RFQ");
          try {
            const detail = await apiPost("/requirements/" + reqId + "/procure", {});
            delete state.sub.analysis;
            toast(detail.rfq.code + " opened — " + detail.invited_suppliers + " suppliers invited", "success");
            go("auction", { id: detail.rfq.id });
          } catch (err) { restore(); handleError(err); }
          return;
        }
        case "simulate-bid": {
          const restore = busy(el, "Receiving bid");
          try {
            const detail = await apiPost("/rfqs/" + el.dataset.rfq + "/simulate-bid", {});
            state.sub.highlightBid = detail.new_bid_id;
            state.sub.lastBidMessage = detail.new_bid_message || "New revised bid received";
            toast(detail.new_bid_message || "New bid received", "info");
            await loadCurrent(false);
          } catch (err) { restore(); handleError(err); }
          return;
        }
        case "award-bid": confirmAward(Number(el.dataset.rfq), Number(el.dataset.bid)); return;
        case "confirm-award": {
          const restore = busy(el, "Awarding");
          try {
            const res = await apiPost("/rfqs/" + el.dataset.rfq + "/award", { bid_id: Number(el.dataset.bid) });
            if (!res || res.ok === false) { restore(); toast((res && res.message) || "Award blocked", "error"); return; }
            delete state.sub.analysis; delete state.sub.lastBidMessage; state.sub.highlightBid = null;
            orderResultSheet(res, "RFQ awarded", res.order.po_number + " created");
            if (res.order.status === "pending_approval") mem.pendingApprovals = (mem.pendingApprovals || 0) + 1;
            loadCurrent(false);
          } catch (err) { restore(); handleError(err); }
          return;
        }
        case "replenish": {
          const id = el.dataset.id;
          const restore = busy(el, "Raising order");
          try {
            const res = await apiPost("/inventory/" + id + "/replenish", {});
            if (!res || res.ok === false) { restore(); toast((res && res.message) || "Could not replenish", "error"); return; }
            if (res.order.status === "pending_approval") mem.pendingApprovals = (mem.pendingApprovals || 0) + 1;
            toast(res.order.po_number + (res.approval_required ? " raised — awaiting approval" : " auto-approved and shipped"), res.approval_required ? "info" : "success");
            ASCM.closeSheet();
            await loadCurrent(false);
            if (res.approval_required && res.proposal && res.proposal.policy_preview) {
              orderResultSheet({ order: res.order, policy: res.proposal.policy_preview }, "Replenishment order raised", "Policy requires a human decision");
            }
          } catch (err) { restore(); handleError(err); }
          return;
        }
        case "gov-tab": {
          state.sub.govTab = el.dataset.tab;
          ASCM.closeSheet();
          if (state.view !== "governance") { go("governance", {}, { keepScroll: false }); }
          else { renderContent(); window.scrollTo(0, 0); }
          return;
        }
        case "save-policy": {
          const key = el.dataset.key, ctl = document.getElementById("pol-" + key);
          if (!ctl) return;
          const restore = busy(el, "Saving");
          try {
            const res = await apiPost("/policies", { key: key, value: ctl.value });
            if (!res || res.ok === false) { restore(); toast((res && res.message) || "Could not save", "error"); return; }
            const pm = {}; (res.policies || []).forEach((p) => { pm[p.key] = p.value; }); mem.policies = pm;
            delete state.sub.twinResult; delete state.sub.analysis;
            toast("Policy saved", "success");
            await loadCurrent(false);
          } catch (err) { restore(); handleError(err); }
          return;
        }
        case "reset-demo": {
          const body = '<p class="muted small">Reset all suppliers, requirements, orders, inventory, events and policies back to the seeded demo state?</p>';
          ASCM.openSheet({ title: "Reset demo data", sub: "This discards your session changes", body, actions: '<button class="btn ghost" data-action="close-sheet">Cancel</button><button class="btn danger" data-action="confirm-reset">' + icon("refresh") + "Reset everything</button>" });
          return;
        }
        case "confirm-reset": {
          const restore = busy(el, "Resetting");
          try {
            await apiPost("/demo/reset", {});
            state.sub = {}; mem.pendingApprovals = 0; mem.projects = null; mem.twinTargets = null;
            ASCM.closeSheet(); toast("Demo data reset", "success");
            go("overview");
          } catch (err) { restore(); handleError(err); }
          return;
        }
        case "new-so": newSalesOrderSheet(); return;
        case "new-contract": newContractSheet(); return;
        case "new-return": returnSheet(); return;
        case "surplus-act": {
          const restore = busy(el, "Working");
          try {
            const res = await apiPost("/surplus/" + el.dataset.id + "/act", { action: el.dataset.op });
            if (!res || res.ok === false) { restore(); toast((res && res.message) || "Could not action surplus", "error"); return; }
            toast(res.qty + " × " + res.listing.product_name + " — " + res.label + ": recovery " + gbp0(res.recovery) + ", CO₂ saved " + res.co2_saved_kg + " kg", "success");
            await loadCurrent(false);
          } catch (err) { restore(); handleError(err); }
          return;
        }
        case "calloff": calloffSheet(el.dataset.id); return;
        case "so-sheet": {
          const detail = await apiGet("/sales-orders/" + el.dataset.id);
          soSheet(detail); return;
        }
        case "fulfil-so": {
          const restore = busy(el, "Fulfilling");
          try {
            const res = await apiPost("/sales-orders/" + el.dataset.id + "/fulfil", {});
            if (!res || res.ok === false) { restore(); toast((res && res.message) || "Could not fulfil", "error"); return; }
            toast(res.code + (res.status === "fulfilled" ? " fulfilled — " + gbp0(res.total_cost) + " cost, " + gbp0(res.margin) + " margin" : " part-fulfilled — some lines need attention"), res.status === "fulfilled" ? "success" : "info");
            const failed = (res.results || []).filter((r) => r.ok === false);
            if (failed.length) toast(failed[0].message || "A line could not be fulfilled", "error");
            await loadCurrent(false);
            soSheet(res);
          } catch (err) { restore(); handleError(err); }
          return;
        }
        case "book-worker": bookWorkerSheet(el.dataset.id); return;
        case "release-worker": {
          const restore = busy(el, "Releasing");
          try {
            const res = await apiPost("/workers/" + el.dataset.id + "/release", {});
            if (!res || res.ok === false) { restore(); toast((res && res.message) || "Could not release", "error"); return; }
            toast(res.worker.name + " is available again", "success");
            await loadCurrent(false);
          } catch (err) { restore(); handleError(err); }
          return;
        }
        case "labour-trade": state.sub.labourTrade = el.dataset.trade; renderContent(); return;
        case "return-rental": {
          const restore = busy(el, "Returning");
          try {
            const res = await apiPost("/rental-agreements/" + el.dataset.id + "/return", {});
            if (!res || res.ok === false) { restore(); toast((res && res.message) || "Could not return", "error"); return; }
            toast(res.agreement.code + " returned — deposit refund " + gbp0(res.deposit_refund) + (res.late_fee > 0 ? " · late fee " + gbp0(res.late_fee) : ""), "success");
            await loadCurrent(false);
          } catch (err) { restore(); handleError(err); }
          return;
        }
        case "sub-deliver": {
          const restore = busy(el, "Delivering");
          try {
            const res = await apiPost("/subscriptions/" + el.dataset.id + "/deliver", {});
            if (!res || res.ok === false) { restore(); toast((res && res.message) || "Could not deliver", "error"); return; }
            if (res.pending_approval) toast(res.subscription.code + " next delivery needs approval", "info");
            else toast(res.subscription.code + " delivery #" + res.subscription.deliveries + " scheduled — next " + fmtDate(res.next_delivery), "success");
            await loadCurrent(false);
          } catch (err) { restore(); handleError(err); }
          return;
        }
        case "sub-action": {
          const restore = busy(el, "Working");
          try {
            const res = await apiPost("/subscriptions/" + el.dataset.id + "/status", { action: el.dataset.op });
            if (!res || res.ok === false) { restore(); toast((res && res.message) || "Could not update", "error"); return; }
            toast(res.subscription.code + " " + res.subscription.status, "info");
            await loadCurrent(false);
          } catch (err) { restore(); handleError(err); }
          return;
        }
        case "print-report": window.print(); return;
      }
    } catch (err) { handleError(err); }
  });

  /* ---------------- form submissions ---------------- */
  document.addEventListener("submit", async function (e) {
    const form = e.target;
    if (!form || !form.id) return;
    e.preventDefault();
    try {
      if (form.id === "req-form") {
        const body = {
          project_id: Number(document.getElementById("rf-project").value),
          product_id: Number(document.getElementById("rf-product").value),
          qty: Number(document.getElementById("rf-qty").value),
          required_by: document.getElementById("rf-date").value,
          priority: document.getElementById("rf-priority").value,
          min_quality: Number(document.getElementById("rf-quality").value),
          notes: document.getElementById("rf-notes").value
        };
        if (!(body.qty > 0)) { toast("Quantity must be greater than zero", "error"); return; }
        const btn = form.querySelector('button[type="submit"]'); const restore = busy(btn, "Analysing");
        try {
          const analysis = await apiPost("/requirements", body);
          ASCM.closeSheet();
          if (analysis.recommended) toast("Recommended " + analysis.recommended.supplier.name + " — " + gbp2(analysis.recommended.landed.total) + " landed", "success");
          else toast("Requirement created — no feasible offer yet", "info");
          state.sub.analysis = Object.assign({}, analysis, { _at: state.refreshKey });
          go("procure", { id: analysis.requirement.id });
        } catch (err) { restore(); handleError(err); }
        return;
      }
      if (form.id === "adjust-form") {
        const delta = Number(document.getElementById("adj-delta").value);
        if (!Number.isFinite(delta) || delta === 0) { toast("Enter a non-zero change", "error"); return; }
        const res = await apiPost("/inventory/" + form.dataset.id + "/adjust", { delta: delta, reason: document.getElementById("adj-reason").value || "Manual adjustment" });
        if (!res || res.ok === false) { toast((res && res.message) || "Adjustment failed", "error"); return; }
        ASCM.closeSheet(); toast("Stock adjusted", "success"); delete state.sub.analysis; await loadCurrent(false); return;
      }
      if (form.id === "assign-form") {
        const body = { task: document.getElementById("as-task").value, project_id: document.getElementById("as-project").value ? Number(document.getElementById("as-project").value) : null, priority: document.getElementById("as-priority").value };
        const res = await apiPost("/robots/" + form.dataset.id + "/assign", body);
        if (!res || res.ok === false) { toast((res && res.message) || "Could not assign", "error"); return; }
        ASCM.closeSheet(); toast(res.robot.name + " assigned: " + res.robot.current_task, "success"); await loadCurrent(false); return;
      }
      if (form.id === "reject-form") {
        const res = await apiPost("/orders/" + form.dataset.id + "/reject", { actor: "J. Powell", reason: document.getElementById("rej-reason").value || "Rejected by approver" });
        if (!res || res.ok === false) { toast((res && res.message) || "Could not reject", "error"); return; }
        ASCM.closeSheet(); toast(res.order.po_number + " rejected", "info"); await loadCurrent(false); return;
      }
      if (form.id === "route-form") {
        const stops = Array.from(form.querySelectorAll('input[name="stop"]:checked')).map((c) => Number(c.value));
        if (!stops.length) { toast("Select at least one stop", "error"); return; }
        const projectsList = mem.projects || (mem.logistics && mem.logistics.projects) || [];
        const chosen = projectsList.filter((p) => stops.includes(p.id)).map((p) => ({ name: p.name, lat: p.lat, lon: p.lon }));
        if (!chosen.length) { toast("Projects not loaded — refresh and try again", "error"); return; }
        const btn = form.querySelector('button[type="submit"]'); const restore = busy(btn, "Optimising");
        try {
          const res = await apiPost("/logistics/route", { stops: chosen, mode: document.getElementById("route-mode").value });
          state.sub.routeResult = res; state.sub.routeStops = stops;
          await loadCurrent(false); toast("Route optimised — " + num(res.total_km, 1) + " km", "success");
        } catch (err) { restore(); handleError(err); }
        return;
      }
      if (form.id === "proto-form") {
        const env = document.getElementById("proto-env").value, profile = document.getElementById("proto-profile").value, minBw = Number(document.getElementById("proto-min").value || 0);
        const btn = form.querySelector('button[type="submit"]'); const restore = busy(btn, "Scoring links");
        try {
          const res = await apiPost("/protocols/select", { environment: env, profile: profile, min_bandwidth_mbps: minBw });
          state.sub.protoEnv = env; state.sub.protoProfile = profile; state.sub.protoMin = minBw; state.sub.protoResult = res;
          await loadCurrent(false);
        } catch (err) { restore(); handleError(err); }
        return;
      }
      if (form.id === "twin-form") {
        const scenario = document.getElementById("twin-scenario").value, target = document.getElementById("twin-target").value, mag = Number(document.getElementById("twin-mag").value) / 100;
        state.sub.twinScenario = scenario; state.sub.twinTarget = target; state.sub.twinMag = mag;
        const btn = form.querySelector('button[type="submit"]'); const restore = busy(btn, "Simulating");
        try {
          const res = await apiPost("/twin/simulate", { scenario: scenario, target_id: target, magnitude: mag });
          state.sub.twinResult = res; await loadCurrent(false);
          window.scrollTo(0, 0);
        } catch (err) { restore(); handleError(err); }
        return;
      }
      if (form.id === "commerce-form") {
        const productId = Number(document.getElementById("cq-product").value);
        const qty = Number(document.getElementById("cq-qty").value);
        const channelId = Number(document.getElementById("cq-channel").value);
        const reqBy = document.getElementById("cq-date").value || "";
        if (!(qty > 0)) { toast("Quantity must be greater than zero", "error"); return; }
        const btn = form.querySelector('button[type="submit"]'); const restore = busy(btn, "Comparing");
        try {
          const quote = await apiGet("/fulfilment/options", { product_id: productId, qty: qty, channel_id: channelId, required_by: reqBy || undefined });
          state.sub.quoteProduct = productId; state.sub.quoteQty = qty; state.sub.quoteChannel = channelId; state.sub.quoteReqBy = reqBy; state.sub.quote = quote;
          await loadCurrent(false);
        } catch (err) { restore(); handleError(err); }
        return;
      }
      if (form.id === "so-form") {
        const items = [];
        for (const i of [1, 2]) {
          const sel = form.querySelector('.so-product[data-row="' + i + '"]');
          if (!sel || !sel.value) continue;
          const qty = Number((form.querySelector('.so-qty[data-row="' + i + '"]') || {}).value || 0);
          if (!(qty > 0)) { toast("Item " + i + " needs a quantity", "error"); return; }
          const priceRaw = ((form.querySelector('.so-price[data-row="' + i + '"]') || {}).value || "").trim();
          const item = { product_id: Number(sel.value), qty: qty };
          if (priceRaw !== "") item.unit_price = Number(priceRaw);
          items.push(item);
        }
        if (!items.length) { toast("Choose at least one product", "error"); return; }
        const body = { channel_id: Number(document.getElementById("so-channel").value), customer_name: document.getElementById("so-customer").value, customer_type: document.getElementById("so-ctype").value, priority: document.getElementById("so-priority").value, required_by: document.getElementById("so-date").value || undefined, note: document.getElementById("so-note").value, items: items };
        const btn = form.querySelector('button[type="submit"]'); const restore = busy(btn, "Creating");
        try {
          const detail = await apiPost("/sales-orders", body);
          ASCM.closeSheet();
          toast(detail.code + " created — " + gbp2(detail.subtotal) + " on " + detail.channel_name, "success");
          await loadCurrent(false);
          soSheet(detail);
        } catch (err) { restore(); handleError(err); }
        return;
      }
      if (form.id === "return-form") {
        const body = { product_id: Number(document.getElementById("rt-product").value), qty: Number(document.getElementById("rt-qty").value), condition: document.getElementById("rt-condition").value, ground: (document.getElementById("rt-ground") || {}).value || "change_of_mind", customer_name: document.getElementById("rt-customer").value, reason: document.getElementById("rt-reason").value };
        if (!(body.qty > 0)) { toast("Quantity must be greater than zero", "error"); return; }
        const btn = form.querySelector('button[type="submit"]'); const restore = busy(btn, "Processing");
        try {
          const res = await apiPost("/returns", body);
          ASCM.closeSheet();
          if (res.requires_approval) toast(res.return.code + " — refund " + gbp2(res.refund) + " needs approval (limit exceeded); disposition held", "info");
          else toast(res.return.code + " processed — refund " + gbp2(res.refund) + " · " + res.assessment.action_label + (res.quarantine ? " · " + res.quarantine.code + " quarantined" : "") + (res.listing ? " · " + res.listing.code + " " + res.listing.status : ""), "success");
          await loadCurrent(false);
        } catch (err) { restore(); handleError(err); }
        return;
      }
      if (form.id === "contract-form") {
        const body = { title: document.getElementById("ct-title").value, supplier_id: Number(document.getElementById("ct-supplier").value), product_id: Number(document.getElementById("ct-product").value), unit_price: Number(document.getElementById("ct-price").value), committed_qty: Number(document.getElementById("ct-qty").value), end_date: document.getElementById("ct-end").value, notes: document.getElementById("ct-notes").value };
        if (!(body.unit_price > 0) || !(body.committed_qty > 0)) { toast("Locked price and quantity must be greater than zero", "error"); return; }
        const btn = form.querySelector('button[type="submit"]'); const restore = busy(btn, "Creating");
        try {
          const c = await apiPost("/contracts", body);
          ASCM.closeSheet();
          toast("Contract " + c.code + " created — " + num(c.committed_qty) + " " + c.unit + " locked at " + gbp2(c.unit_price), "success");
          await loadCurrent(false);
        } catch (err) { restore(); handleError(err); }
        return;
      }
      if (form.id === "calloff-form") {
        const qty = Number(document.getElementById("co-qty").value);
        if (!(qty > 0)) { toast("Quantity must be greater than zero", "error"); return; }
        const btn = form.querySelector('button[type="submit"]'); const restore = busy(btn, "Calling off");
        try {
          const res = await apiPost("/contracts/" + form.dataset.id + "/calloff", { qty: qty });
          if (!res || res.ok === false) { restore(); toast((res && res.message) || "Call-off failed", "error"); return; }
          ASCM.closeSheet();
          toast(res.contract.code + " called off — " + res.order.po_number + " created", "success");
          await loadCurrent(false);
          orderResultSheet(res, "Contract call-off raised", res.contract.code + " · " + num(qty) + " " + res.contract.unit + " at " + gbp2(res.contract.unit_price));
        } catch (err) { restore(); handleError(err); }
        return;
      }
      if (form.id === "book-form") {
        const body = { task: document.getElementById("bk-task").value, days: Number(document.getElementById("bk-days").value), booking_date: document.getElementById("bk-date").value || undefined };
        const btn = form.querySelector('button[type="submit"]'); const restore = busy(btn, "Booking");
        try {
          const res = await apiPost("/workers/" + form.dataset.id + "/book", body);
          if (!res || res.ok === false) { restore(); toast((res && res.message) || "Could not book", "error"); return; }
          ASCM.closeSheet();
          toast(res.booking.worker_name + " booked for " + num(res.booking.days) + " day(s) — " + gbp0(res.booking.total), "success");
          await loadCurrent(false);
        } catch (err) { restore(); handleError(err); }
        return;
      }
    } catch (err) { handleError(err); }
  });

  /* ---------------- change / input handlers ---------------- */
  document.addEventListener("change", function (e) {
    const t = e.target;
    if (!t) return;
    if (t.id === "twin-scenario") {
      const sc = t.value; state.sub.twinScenario = sc;
      const sel = document.getElementById("twin-target");
      if (sel) sel.innerHTML = ASCM.twinTargetsHtml(sc, null);
      const lab = document.getElementById("twin-mag-label");
      if (lab) { const m = document.getElementById("twin-mag"); lab.textContent = (m ? m.value : Math.round((state.sub.twinMag || 0.5) * 100)) + "%"; }
      const labelField = t.closest("form") && t.closest("form").querySelector('label[for], .field label');
      updateTwinMagWord(sc);
    }
    if (t.id === "twin-mag") {
      const lab = document.getElementById("twin-mag-label");
      if (lab) lab.textContent = t.value + "%";
    }
  });
  function updateTwinMagWord(sc) {
    const input = document.getElementById("twin-mag"); if (!input) return;
    const fld = input.closest(".field"); if (!fld) return;
    const words = { supplier_failure: "capacity lost", route_disruption: "disruption strength", demand_spike: "demand increase", price_shock: "price increase" };
    fld.childNodes[0].nodeValue = "Magnitude — ";
    const label = fld.querySelector("label"); if (!label) return;
    label.childNodes[label.childNodes.length - 1].nodeValue = " " + (words[sc] || "magnitude");
  }
  document.addEventListener("input", function (e) {
    const t = e.target;
    if (!t) return;
    if (t.id === "supplier-search") { if (ASCM.filterSuppliers) ASCM.filterSuppliers(); }
    if (t.id === "twin-mag") { const lab = document.getElementById("twin-mag-label"); if (lab) lab.textContent = t.value + "%"; }
  });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") ASCM.closeSheet(); });

  /* ---------------- boot ---------------- */
  function boot() {
    buildShell();
    renderNav();
    loadCurrent(true);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot); else boot();

  // expose for debugging
  ASCM.app = { go: go, loadCurrent: loadCurrent, renderNav: renderNav, reload: reloadSoft };
})();
