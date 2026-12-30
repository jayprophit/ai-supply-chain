/* ASCM views (part 1): shared UI helpers, Overview, Procure, Reverse Auction, Suppliers. */
(function () {
  "use strict";
  const ASCM = window.ASCM;
  const { esc, num, gbp, gbp0, gbp2, pct, titleCase, fmtDate, fmtDateTime, dueIn, timeAgo, initials, clamp } = ASCM.fmt;
  const { icon, pill, progress, barChart, sparkline, donut, scoreRing, empty } = ASCM;
  const apiGet = ASCM.api.get, apiPost = ASCM.api.post;
  const Views = (window.Views = window.Views || {});
  const mem = ASCM.mem;

  /* ---------------- shared snippets ---------------- */
  const STATUS_MAP = {
    open: ["Open", "info"], procuring: ["Procuring", "cyan"], ordered: ["Ordered", "violet"], fulfilled: ["Fulfilled", "ok"], cancelled: ["Cancelled", "bad"],
    pending_approval: ["Pending approval", "warn"], approved: ["Approved", "ok"], in_transit: ["In transit", "info"], delivered: ["Delivered", "ok"], received: ["Received", "ok"], rejected: ["Rejected", "bad"],
    awarded: ["Awarded", "ok"], declined: ["Declined", "bad"], superseded: ["Superseded", ""], scheduled: ["Scheduled", "warn"],
    delayed: ["Delayed", "bad"], working: ["Working", "ok"], idle: ["Idle", "info"], charging: ["Charging", "warn"], maintenance: ["Maintenance", "warn"], offline: ["Offline", "bad"],
    pending: ["Pending", "warn"], critical: ["Critical", "bad"], high: ["High", "bad"], medium: ["Medium", "warn"], moderate: ["Moderate", "info"], low: ["Low", "ok"],
    reorder: ["Reorder", "bad"], watch: ["Watch", "warn"], ok: ["Healthy", "ok"], online: ["Online", "ok"], warning: ["Warning", "warn"],
    APPROVAL_REQUIRED: ["Approval required", "warn"], AUTO_APPROVED: ["Auto-approved", "ok"], RECOMMENDATION: ["Recommendation", "info"], MANUAL_REVIEW: ["Manual review", ""], BLOCKED: ["Blocked", "bad"], NO_SUPPLY: ["No supply", "bad"],
    production: ["Production", "ok"], beta: ["Beta", "warn"], experimental: ["Experimental", "info"], research: ["Research", "violet"], future: ["Future", "violet"],
    exact: ["Exact", "ok"], compatible: ["Compatible", "cyan"], approved_substitute: ["Approved substitute", "cyan"], possible_substitute: ["Possible substitute", "warn"], incompatible: ["Incompatible", "bad"]
  };
  function sPill(status, text) {
    const m = STATUS_MAP[status] || [titleCase(String(status || "—")), ""];
    return pill(text || m[0], m[1]);
  }
  function head(title, sub, actions) {
    return '<div class="page-head"><div><h1>' + esc(title) + "</h1>" + (sub ? "<p>" + sub + "</p>" : "") + "</div>" + (actions ? '<div class="actions">' + actions + "</div>" : "") + "</div>";
  }
  function avatar(name, cls) { return '<div class="avatar ' + (cls || "") + '">' + esc(initials(name)) + "</div>"; }
  function kpi(label, value, sub, ic, cls) {
    return '<div class="card kpi ' + (cls || "") + '"><div class="k-top"><span class="k-label">' + esc(label) + '</span><span class="k-icon">' + icon(ic) + '</span></div><div class="k-value">' + value + "</div>" + (sub ? '<div class="k-sub">' + sub + "</div>" : "") + "</div>";
  }
  function breakdownHtml(l) {
    if (!l) return "";
    const row = (label, v, muted) => v ? '<div class="bd-row"><span>' + label + '</span><b' + (muted ? ' class="muted"' : '') + ">" + gbp2(v) + "</b></div>" : "";
    return '<div class="cand-breakdown">' +
      row("Goods" + (l.discount_pct ? " (after " + Math.round(l.discount_pct * 100) + "% discount)" : ""), l.goods) +
      row("Delivery", l.delivery) + row("Tax / VAT", l.tax) + row("Duty", l.duty) + row("Insurance", l.insurance) +
      row("Handling", l.handling) + row("Delay risk (expected " + num(l.expected_delay_days, 2) + "d)", l.risk) +
      row("Storage (" + (l.early_days || 0) + "d early)", l.storage) +
      '<div class="bd-row" style="grid-column:1/-1;border-top:1px solid var(--line);padding-top:5px;margin-top:2px"><span style="color:var(--text);font-weight:700">Total landed cost</span><b style="color:var(--emerald)">' + gbp2(l.total) + "</b></div></div>";
  }
  const SCORE_NAMES = { cost: "Landed cost", quality: "Quality", lead_time: "Lead time", reliability: "On-time", risk: "Risk (inv.)", sustainability: "Sustainability", proximity: "Proximity", preference: "Preferred" };
  function scoreBars(c) {
    if (!c.score_components) return "";
    return Object.keys(SCORE_NAMES).map((k) => {
      const v = Number(c.score_components[k] || 0);
      return '<div class="score-bar"><span>' + SCORE_NAMES[k] + '</span><div class="bar-track"><div class="bar-fill' + (v >= 0.75 ? "" : v >= 0.5 ? " amber" : " rose") + '" style="width:' + Math.round(clamp(v, 0, 1) * 100) + '%"></div></div><b>' + v.toFixed(2) + "</b></div>";
    }).join("");
  }
  function matchLabel(m) { return titleCase(m); }
  function matchClass(m) { return (STATUS_MAP[String(m || "").toLowerCase()] || ["", ""])[1]; }
  function evSeverity(sev) { return sev === "warning" ? "warn" : sev === "critical" ? "bad" : sev === "success" ? "ok" : "info"; }
  function eventRow(e) {
    const ic = e.severity === "success" ? "check" : e.severity === "warning" ? "alert" : e.severity === "critical" ? "alert" : e.type === "BidReceived" || e.type === "RFQOpened" ? "tool" : "spark";
    return '<div class="list-item"><div class="avatar ' + (evSeverity(e.severity) === "ok" ? "emerald" : evSeverity(e.severity) === "warn" ? "amber" : evSeverity(e.severity) === "bad" ? "rose" : "") + '" style="width:32px;height:32px">' + icon(ic) + '</div><div class="li-main"><div class="li-title" style="white-space:normal;font-weight:600;font-size:12.5px">' + esc(e.message) + '</div><div class="li-sub">' + esc(titleCase(e.type)) + " · " + timeAgo(e.created_at) + "</div></div></div>";
  }
  function agentName(a) { return String(a || "").replace(/Agent$/, "").replace(/([a-z])([A-Z])/g, "$1 $2"); }
  const AGENT_ICONS = { RequirementAgent: "file", ProductMatchingAgent: "layers", SupplierDiscoveryAgent: "pin", QualityAgent: "shield", PriceIntelligenceAgent: "wallet", RiskAgent: "alert", ProcurementAgent: "spark" };
  function agentStrip(trace) {
    return '<div class="agent-strip">' + trace.map((t, i) => '<div class="agent-step">' + (i ? '<div class="agent-connector"></div>' : "") + '<div class="agent-node"><div class="agent-dot ' + (t.status === "blocked" ? "blocked" : "") + '">' + icon(t.status === "blocked" ? "x" : AGENT_ICONS[t.agent] || "check") + '</div><span>' + esc(agentName(t.agent)) + "</span></div></div>").join("") + "</div>";
  }
  function scorePill(c) { const v = Number(c) || 0; return pill(num(v, 3), v >= 0.85 ? "ok" : v >= 0.7 ? "cyan" : v >= 0.5 ? "warn" : "bad", false); }
  ASCM.ui = { sPill, head, avatar, kpi, breakdownHtml, scoreBars, matchLabel, matchClass, eventRow, agentStrip, agentName, scorePill };

  /* ====================================================================== */
  /* OVERVIEW                                                               */
  /* ====================================================================== */
  Views.overview = {
    title: "Overview",
    async load() { return await apiGet("/overview"); },
    render(d) {
      const k = d.kpis;
      const savingsPct = k.spend_total > 0 ? k.savings_identified / k.spend_total : 0;
      const pipeline = d.pipeline || [];
      const low = d.low_stock || [];
      const inv = d.inventory_health || { ok: 0, watch: 0, reorder: 0 };
      const invTotal = Math.max(1, inv.ok + inv.watch + inv.reorder);
      const attention = [];
      if (k.pending_approvals) attention.push({ ic: "shield", cls: "amber", title: k.pending_approvals + " order" + (k.pending_approvals > 1 ? "s" : "") + " awaiting approval", sub: "Policy requires a human decision before dispatch.", action: "gov-tab", tab: "approvals", cta: "Review" });
      if (low.length) attention.push({ ic: "alert", cls: "rose", title: low.length + " item" + (low.length > 1 ? "s" : "") + " below reorder point", sub: low.slice(0, 2).map((x) => x.product_name.split(" ").slice(0, 2).join(" ")).join(", ") + (low.length > 2 ? " +" + (low.length - 2) + " more" : ""), action: "nav", view: "inventory", cta: "Open" });
      const delayed = (d.shipments || []).filter((s) => s.status === "delayed");
      if (delayed.length) attention.push({ ic: "truck", cls: "rose", title: delayed.length + " shipment delayed", sub: delayed[0].tracking_no + " · " + (delayed[0].delay_reason || delayed[0].carrier), action: "nav", view: "logistics", cta: "Track" });
      let html = '<div class="view">' +
        '<div class="hero-card mb-12">' +
        '<div class="eyebrow">' + icon("spark") + "AI procurement orchestrator</div>" +
        "<h2>" + k.open_requirements + " open requirement" + (k.open_requirements === 1 ? "" : "s") + " being sourced right now</h2>" +
        "<p>Seven cooperating agents source, price and risk-check every line — then policy keeps a human in control of spending. Radii, landed costs and lead times are all evaluated automatically.</p>" +
        '<div class="hero-stats"><div><b>' + gbp0(k.savings_identified) + "</b><span>Savings identified</span></div><div><b>" + pct(k.on_time_rate) + "</b><span>On-time reliability</span></div><div><b>" + k.fleet_ready + "/" + k.fleet_total + "</b><span>Fleet ready</span></div></div>" +
        "</div>" +
        '<div class="kpi-grid mb-12">' +
        kpi("Open requirements", String(k.open_requirements), (k.active_rfqs ? "<b>" + k.active_rfqs + " RFQ</b> in auction" : "No live auctions"), "cart", "") +
        kpi("Pending approvals", String(k.pending_approvals), k.pending_approvals ? "Policy gate before dispatch" : "Queue clear", "shield", k.pending_approvals ? "amber" : "emerald") +
        kpi("Inventory value", gbp0(k.inventory_value), "<b>" + k.low_stock + "</b> below reorder · " + k.watch_stock + " on watch", "box", "violet") +
        kpi("Spend (active POs)", gbp0(k.spend_total), "Savings " + pct(savingsPct) + " of spend identified", "wallet", "") +
        "</div>";

      // pipeline
      html += '<div class="card mt-12"><div class="card-head"><h2>' + icon("spark") + 'AI procurement pipeline</h2><button class="more" data-action="nav" data-view="procure">Open workspace →</button></div>';
      html += pipeline.length ? '<div class="list">' + pipeline.map((p) => {
        const rec = p.recommended_supplier;
        return '<button class="list-item click" data-action="open-req" data-id="' + p.requirement_id + '">' +
          '<div class="avatar ' + (p.priority === "high" ? "amber" : "") + '">' + icon("box") + "</div>" +
          '<div class="li-main"><div class="li-title">' + esc(p.product_name) + "</div>" +
          '<div class="li-sub">' + esc(p.project_code) + " · " + num(p.qty) + " " + esc(p.unit) + " · due " + dueIn(p.required_by) + "</div>" +
          '<div class="row wrap gap-4 mt-4">' + (rec ? pill("AI pick · " + rec, "violet", false) : pill("No feasible offer", "bad", false)) + " " + (p.status === "procuring" ? pill("RFQ open", "cyan") : "") + " " + (p.savings > 0 ? pill("Save " + gbp0(p.savings), "ok", false) : "") + "</div></div>" +
          '<div class="li-end">' + (p.landed_total != null ? '<b class="tnum" style="font-size:14px">' + gbp0(p.landed_total) + "</b>" : "") + (p.score != null ? scoreRing(p.score) : "") + "</div></button>";
      }).join("") + "</div>" : empty("No open requirements — create one in the Procure workspace.", "cart");
      html += "</div>";

      if (attention.length) {
        html += '<div class="card mt-12"><div class="card-head"><h2>' + icon("bell") + "Needs attention</h2></div><div class=\"list\">" +
          attention.map((a) => '<div class="list-item"><div class="avatar ' + a.cls + '">' + icon(a.ic) + '</div><div class="li-main"><div class="li-title">' + esc(a.title) + '</div><div class="li-sub">' + esc(a.sub) + '</div></div><button class="btn sm ghost" data-action="' + a.action + '"' + (a.tab ? ' data-tab="' + a.tab + '"' : "") + (a.view ? ' data-view="' + a.view + '"' : "") + ">" + a.cta + "</button></div>").join("") + "</div></div>";
      }

      // charts
      html += '<div class="grid grid-3 mt-12">';
      html += '<div class="card"><div class="card-head"><h2>' + icon("trend") + "Spend by category</h2></div>" + (d.spend_by_category.length ? barChart(d.spend_by_category, { format: gbp0 }) : empty("No spend yet", "wallet")) + "</div>";
      html += '<div class="card"><div class="card-head"><h2>' + icon("award") + "Supplier performance</h2></div>" +
        d.supplier_performance.slice(0, 5).map((s) => '<div class="bar-row" style="grid-template-columns:minmax(0,1.3fr) minmax(0,1fr) auto"><span class="bar-label truncate">' + esc(s.name) + '</span><div class="bar-track"><div class="bar-fill ' + (s.on_time_rate >= 0.94 ? "emerald" : s.on_time_rate >= 0.88 ? "" : "amber") + '" style="width:' + Math.round(s.on_time_rate * 100) + '%"></div></div><span class="bar-value">' + Math.round(s.on_time_rate * 100) + "%</span></div>").join("") + "</div>";
      html += '<div class="card"><div class="card-head"><h2>' + icon("box") + "Inventory health</h2></div><div class=\"row gap-14\">" + donut(inv.ok / invTotal * 100, Math.round(inv.ok / invTotal * 100) + "%", "var(--emerald)", "76px") + '<div class="grow"><div class="sit-row"><span class="sit-dot ok"></span>Healthy <b style="margin-left:auto">' + inv.ok + '</b></div><div class="sit-row"><span class="sit-dot warn"></span>Watch <b style="margin-left:auto">' + inv.watch + '</b></div><div class="sit-row"><span class="sit-dot bad"></span>Reorder <b style="margin-left:auto">' + inv.reorder + "</b></div></div></div>" +
        '<div class="divider"></div><div class="row wrap gap-6">' + ["in_transit", "delayed", "scheduled", "delivered"].map((s) => d.shipment_status[s] ? sPill(s, titleCase(s) + " " + d.shipment_status[s]) : "").join("") + "</div></div>";
      html += "</div>";

      // fleet + events
      html += '<div class="grid grid-sm-2 mt-12">';
      html += '<div class="card"><div class="card-head"><h2>' + icon("cpu") + 'Fleet snapshot</h2><button class="more" data-action="nav" data-view="robotics">Robotics →</button></div><div class="list">' +
        (d.robots || []).map((r) => '<div class="list-item"><div class="avatar ' + (r.status === "working" ? "emerald" : r.status === "maintenance" ? "amber" : "") + '">' + icon("cpu") + '</div><div class="li-main"><div class="li-title">' + esc(r.name) + ' <span class="faint xs">' + esc(r.code) + '</span></div><div class="li-sub">' + esc(r.sector) + (r.current_task ? " · " + esc(r.current_task) : " · idle") + '</div></div><div class="li-end">' + sPill(r.status) + '<span class="xs muted tnum">' + Math.round(r.battery) + "% battery</span></div></div>").join("") + "</div></div>";
      html += '<div class="card"><div class="card-head"><h2>' + icon("activity") + 'Live event stream</h2><button class="more" data-action="gov-tab" data-tab="audit">Audit →</button></div>' + ((d.events || []).length ? (d.events || []).map(eventRow).join("") : empty("No events yet", "activity")) + "</div>";
      html += "</div>";
      html += '<p class="faint xs center mt-12">Snapshot generated ' + esc(fmtDateTime(d.generated_at)) + " · automation mode: " + esc(titleCase(k.automation_mode)) + "</p>";
      html += "</div>";
      return html;
    }
  };

  /* ====================================================================== */
  /* PROCURE                                                                */
  /* ====================================================================== */
  function candidateCard(c, isRec) {
    const s = c.supplier, o = c.offer || {}, p = c.product || {};
    const excluded = !!c.excluded_reason;
    let html = '<div class="cand ' + (isRec ? "rec" : "") + (excluded ? " excluded" : "") + '">' +
      '<div class="row top"><div class="cand-rank">' + (excluded ? "—" : c.rank) + '</div><div class="grow">' +
      '<div class="row top" style="justify-content:space-between">' +
      '<div class="grow"><div class="row wrap gap-6"><b style="font-size:14px">' + esc(s.name) + "</b>" + (isRec ? pill("Recommended", "ok", false) : "") + (s.preferred ? pill("Preferred", "cyan", false) : "") + "</div>" +
      '<div class="xs muted mt-4">' + esc(p.name || "") + " " + pill(matchLabel(c.match_level), matchClass(c.match_level), false) + "</div></div>" +
      '<div class="right"><div class="cand-price">' + gbp2(c.landed.total) + '</div><div class="xs muted">' + gbp2(c.landed.landed_unit) + "/" + esc(p.unit || "unit") + " landed</div></div></div>";
    if (excluded) {
      html += '<div class="row wrap gap-6 mt-8">' + pill(c.excluded_reason, "bad", false) + "</div>";
    } else {
      html += '<div class="metric-row mt-8">' +
        '<div class="metric-chip"><span class="mc-label">ETA</span><span class="mc-value">' + c.eta_days + ' d</span></div>' +
        '<div class="metric-chip"><span class="mc-label">Quality</span><span class="mc-value">' + num(c.quality_score, 2) + '</span></div>' +
        '<div class="metric-chip"><span class="mc-label">On-time</span><span class="mc-value">' + Math.round(s.on_time_rate * 100) + '%</span></div>' +
        '<div class="metric-chip"><span class="mc-label">Distance</span><span class="mc-value">' + num(c.distance_km, 1) + ' km</span></div>' +
        '<div class="metric-chip"><span class="mc-label">Score</span><span class="mc-value">' + num(c.score, 3) + '</span></div>' +
        '<div class="metric-chip"><span class="mc-label">Risk</span><span class="mc-value">' + num(s.risk_score, 2) + "</span></div></div>";
    }
    html += "</div></div>";
    if (!excluded) {
      html += '<details class="mt-8"' + (isRec ? " open" : "") + '><summary class="link-btn" style="list-style:none">' + icon("chevDown") + " Landed cost breakdown &amp; score</summary>" +
        breakdownHtml(c.landed) +
        '<div class="score-bars mt-8">' + scoreBars(c) + "</div>" +
        '<div class="spec-grid mt-8">' +
        '<div class="spec-item"><div class="si-label">Unit price</div><div class="si-value">' + gbp2(o.unit_price) + '</div></div>' +
        '<div class="spec-item"><div class="si-label">Lead time</div><div class="si-value">' + o.lead_time_days + "d + " + o.delivery_days + 'd delivery</div></div>' +
        '<div class="spec-item"><div class="si-label">Stock available</div><div class="si-value">' + num(o.stock_qty) + " " + esc(p.unit || "") + '</div></div>' +
        '<div class="spec-item"><div class="si-label">Discount</div><div class="si-value">' + (o.discount_pct ? Math.round(o.discount_pct * 100) + "% over " + num(o.discount_min_qty) : "—") + '</div></div>' +
        '<div class="spec-item"><div class="si-label">Certifications</div><div class="si-value">' + esc((p.certifications || []).join(", ") || "—") + '</div></div>' +
        '<div class="spec-item"><div class="si-label">City</div><div class="si-value">' + esc(s.city) + "</div></div>" +
        "</div></details>";
    }
    return html + "</div>";
  }

  Views.procure = {
    title: "Procure",
    async load(params) {
      const [requirements, projects, products] = await Promise.all([apiGet("/requirements"), apiGet("/projects"), apiGet("/products")]);
      let id = params && params.id ? Number(params.id) : null;
      if (!id) { const f = requirements.find((r) => r.status === "open" || r.status === "procuring") || requirements[0]; id = f ? f.id : null; }
      let analysis = null;
      if (id) {
        if (this._forceFresh) { this._forceFresh = false; delete ASCM.state.sub.analysis; }
        const cached = ASCM.state.sub.analysis;
        if (cached && cached.requirement && Number(cached.requirement.id) === id && cached._at === ASCM.state.refreshKey) analysis = cached;
        else { try { analysis = await apiGet("/requirements/" + id + "/analysis"); } catch (e) { analysis = null; } }
      }
      mem.procure = { requirements, projects, products, analysis };
      return { requirements, projects, products, analysis, selectedId: id };
    },
    render(d, params) {
      const rl = d.requirements || [];
      const selectedId = d.selectedId;
      let html = '<div class="view">' + head("Procure", "Describe a need — the agent pipeline finds suppliers, prices total landed cost and explains its recommendation.",
        '<button class="btn sm" data-action="new-req">' + icon("plus") + "New requirement</button>");

      html += '<div class="card tight mb-12"><div class="filter-scroll">' + rl.map((r) =>
        '<button class="filter-chip ' + (r.id === selectedId ? "active" : "") + '" data-action="open-req" data-id="' + r.id + '">' + esc(r.product_name.split(" ").slice(0, 3).join(" ")) + " · " + num(r.qty) + " " + esc(r.unit) + (r.status === "open" ? "" : " · " + titleCase(r.status)) + "</button>").join("") + "</div></div>";

      const a = d.analysis;
      if (!a) { html += '<div class="card">' + empty("Select a requirement to run the analysis pipeline.", "cart") + "</div></div>"; return html; }
      const req = a.requirement, rec = a.recommended, prod = a.product, proj = a.project || {};
      const rlRow = rl.find((x) => x.id === req.id) || {};
      const feasible = a.candidates.filter((c) => !c.excluded_reason);
      const excluded = a.candidates.filter((c) => c.excluded_reason);

      // requirement summary
      html += '<div class="card glow">' +
        '<div class="row top" style="justify-content:space-between;gap:10px"><div class="grow">' +
        '<div class="eyebrow">' + icon("file") + "Requirement #" + req.id + " · " + esc(req.project_code || "") + "</div>" +
        '<h2 style="margin:0 0 3px;font-size:17px;letter-spacing:-.02em">' + esc(req.product_name) + "</h2>" +
        '<div class="muted small">' + esc(req.notes || req.project_name || "") + "</div>" +
        '</div><div class="right">' + sPill(req.status) + " " + sPill(req.priority) + "</div></div>" +
        '<div class="metric-row mt-12">' +
        '<div class="metric-chip"><span class="mc-label">Quantity</span><span class="mc-value">' + num(req.qty) + " " + esc(prod.unit) + "</span></div>" +
        '<div class="metric-chip"><span class="mc-label">Needed by</span><span class="mc-value">' + esc(fmtDate(req.required_by)) + '</span><span class="xs muted">' + dueIn(req.required_by) + "</span></div>" +
        '<div class="metric-chip"><span class="mc-label">Min quality</span><span class="mc-value">' + num(a.min_quality, 2) + "</span></div>" +
        '<div class="metric-chip"><span class="mc-label">Offers checked</span><span class="mc-value">' + a.candidates.length + "</span></div>" +
        '<div class="metric-chip"><span class="mc-label">Site</span><span class="mc-value" style="font-size:11.5px;white-space:normal">' + esc((proj.site_address || "—").split(",")[0]) + "</span></div>" +
        "</div>" +
        '<div class="row wrap gap-6 mt-12">' +
        (rlRow.rfq_id ? '<button class="btn sm" data-action="open-rfq" data-id="' + rlRow.rfq_id + '">' + icon("tool") + "Open RFQ #" + rlRow.rfq_id + "</button>" : "") +
        (rec && req.status === "open" && !rlRow.rfq_id ? '<button class="btn sm violet" data-action="procure-rfq" data-req="' + req.id + '">' + icon("tool") + "Create RFQ &amp; invite " + new Set(feasible.map((c) => c.supplier_id)).size + " suppliers</button>" : "") +
        '<button class="btn sm ghost" data-action="refresh">' + icon("refresh") + "Re-run</button>" +
        "</div></div>";

      // agent pipeline
      html += '<div class="card mt-12"><div class="card-head"><h2>' + icon("spark") + 'Agent pipeline</h2><span class="xs muted">' + a.agent_trace.length + " agents · deterministic &amp; explainable</span></div>" +
        agentStrip(a.agent_trace) +
        '<div class="agent-trace">' + a.agent_trace.map((t) => '<div class="agent-trace-row"><b>' + icon(AGENT_ICONS[t.agent] || "spark") + " " + esc(agentName(t.agent)) + "</b><span>" + esc(t.summary) + "</span></div>").join("") + "</div>" +
        "</div>";

      // recommendation
      if (rec) {
        html += '<div class="card glow mt-12">' +
          '<div class="eyebrow" style="color:var(--emerald)">' + icon("award") + "AI recommendation</div>" +
          '<div class="row top" style="justify-content:space-between;gap:10px"><div class="grow"><h2 style="margin:0;font-size:18px;letter-spacing:-.02em">' + esc(rec.supplier.name) + '</h2><div class="muted small">' + esc(rec.supplier.city) + " · " + num(rec.distance_km, 1) + " km from site · ETA " + rec.eta_days + " days</div></div>" + scoreRing(rec.score) + "</div>" +
          '<div class="row wrap gap-14 mt-12"><div><div class="xs muted" style="text-transform:uppercase;letter-spacing:.07em;font-weight:700">Total landed cost</div><div class="k-value" style="font-size:26px">' + gbp2(rec.landed.total) + '</div><div class="xs muted">' + gbp2(rec.landed.landed_unit) + " per " + esc(prod.unit) + " all-in</div></div>" +
          '<div class="grow" style="min-width:140px"><div class="row wrap gap-4">' + pill(matchLabel(rec.match_level), matchClass(rec.match_level), false) + (rec.supplier.preferred ? pill("Preferred", "cyan", false) : "") + pill("ETA " + rec.eta_days + "d", "info", false) + "</div>" +
          (a.savings.vs_worst > 0 ? '<div class="xs muted mt-8">' + gbp2(a.savings.vs_worst) + " cheaper than the most expensive feasible option (" + gbp2(a.savings.cheapest_total) + " was cheapest).</div>" : "") + "</div></div>" +
          '<ul class="why">' + a.explain.map((b) => "<li>" + esc(b) + "</li>").join("") + "</ul>" +
          breakdownHtml(rec.landed) +
          '<div class="row wrap gap-6 mt-12">' +
          (req.status === "open" && !rlRow.rfq_id ? '<button class="btn sm violet" data-action="procure-rfq" data-req="' + req.id + '">' + icon("send") + "Create RFQ</button>" : "") +
          (rlRow.rfq_id ? '<button class="btn sm" data-action="open-rfq" data-id="' + rlRow.rfq_id + '">' + icon("tool") + "Open reverse auction</button>" : "") +
          "</div></div>";
      } else {
        html += '<div class="card mt-12">' + empty("No feasible offer. Relax the quality floor, widen the radius or raise stock before creating an RFQ.", "alert") + "</div>";
      }

      // all offers
      html += '<div class="section-title"><span>Offers evaluated · ' + a.candidates.length + '</span><span class="faint" style="letter-spacing:0;text-transform:none;font-weight:600">weighted by landed cost, quality, lead time, reliability &amp; risk</span></div>';
      html += feasible.length ? feasible.map((c) => candidateCard(c, rec && c.offer_id === rec.offer_id)).join("") : '<div class="card">' + empty("No feasible offers", "box") + "</div>";
      if (excluded.length) {
        html += '<details class="mt-12" style="background:var(--surface);border:1px solid var(--line);border-radius:var(--radius);padding:12px 14px"><summary style="cursor:pointer;font-weight:700;font-size:13px">Excluded offers (' + excluded.length + ") " + icon("chevDown") + "</summary><div class=\"mt-8\">" + excluded.map((c) => candidateCard(c, false)).join("") + "</div></details>";
      }
      const w = a.assumptions.weights;
      html += '<p class="faint xs center mt-12">Landed cost assumptions: delay risk ' + pct(a.assumptions.delay_cost_rate_per_day) + "/day, storage " + pct(a.assumptions.storage_rate_per_day) + "/day. Weights: " + Object.keys(w).map((k) => k.replace("_", " ") + " " + Math.round(w[k] * 100) + "%").join(" · ") + ".</p>";
      html += "</div>";
      return html;
    }
  };

  /* ====================================================================== */
  /* REVERSE AUCTION                                                        */
  /* ====================================================================== */
  function bidRow(b, rfqOpen) {
    const cls = b.is_recommended ? " best" : (b.status === "superseded" ? " superseded" : "");
    const active = ["received", "approved", "awarded"].includes(b.status);
    return '<div class="bid-row' + cls + '"' + (b.id === ASCM.state.sub.highlightBid ? ' style="box-shadow:0 0 0 2px rgba(34,211,238,.5)"' : "") + ">" +
      '<div class="bid-rank">' + (b.status === "superseded" ? "–" : active ? (b.is_cheapest ? "£" : "#" + (RFQ_RANKS[b.id] || "")) : "×") + "</div>" +
      '<div style="min-width:0"><div class="row wrap gap-4"><b style="font-size:13px">' + esc(b.supplier.name) + "</b>" + (b.is_recommended ? pill("AI recommended", "violet", false) : "") + (b.is_cheapest ? pill("Cheapest", "ok", false) : "") + "</div>" +
      '<div class="xs muted mt-4">' + gbp2(b.unit_price) + "/" + esc(b.unit) + " · ETA " + b.eta_days + "d · quality " + num(b.quality_score, 2) + " · " + (b.notes || "Bid") + " · " + timeAgo(b.submitted_at) + "</div>" +
      '<details class="mt-4"><summary class="link-btn xs">Landed breakdown</summary>' + breakdownHtml(b.landed) + "</details></div>" +
      '<div class="right"><div class="bid-price">' + gbp2(b.landed_total) + '</div><div class="xs muted">landed cost</div>' +
      (rfqOpen && b.status === "received" ? '<button class="btn xs mt-4" data-action="award-bid" data-rfq="' + b.rfq_id + '" data-bid="' + b.id + '">Award</button>' : "") +
      (b.status !== "received" ? '<div class="mt-4">' + sPill(b.status) + "</div>" : "") + "</div></div>";
  }
  let RFQ_RANKS = {};

  Views.auction = {
    title: "Reverse auction",
    async load(params) {
      const rfqs = await apiGet("/rfqs");
      let id = params && params.id ? Number(params.id) : null;
      if (!id) { const f = rfqs.find((r) => r.status === "open") || rfqs[0]; id = f ? f.id : null; }
      let detail = null;
      if (id) { try { detail = await apiGet("/rfqs/" + id); } catch (e) { detail = null; } }
      mem.auction = { rfqs, detail, selectedId: id };
      if (detail) {
        RFQ_RANKS = {};
        detail.bids.filter((b) => ["received", "approved"].includes(b.status)).sort((a, b) => a.landed_total - b.landed_total).forEach((b, i) => { RFQ_RANKS[b.id] = i + 1; });
      }
      return { rfqs, detail, selectedId: id };
    },
    render(d) {
      let html = '<div class="view">' + head("Reverse auction", "Suppliers compete on a normalised total-landed-cost basis. AI recommends; you award.",
        '<button class="btn sm ghost" data-action="refresh">' + icon("refresh") + "Refresh</button>");
      const rfqs = d.rfqs || [], detail = d.detail;
      html += '<div class="card tight mb-12"><div class="filter-scroll">' + rfqs.map((r) =>
        '<button class="filter-chip ' + (r.id === d.selectedId ? "active" : "") + '" data-action="open-rfq" data-id="' + r.id + '">' + esc(r.code) + " · " + esc(r.product_name.split(" ").slice(0, 2).join(" ")) + " · " + sPill(r.status, titleCase(r.status)) + "</button>").join("") + "</div></div>";
      if (!detail) { html += '<div class="card">' + empty("No RFQs yet — create one from any requirement in Procure.", "tool") + "</div></div>"; return html; }
      const rfq = detail.rfq, prod = detail.product;
      const open = rfq.status === "open";
      html += '<div class="card ' + (open ? "glow" : "") + '">' +
        '<div class="row top" style="justify-content:space-between;gap:10px"><div><div class="eyebrow">' + icon("tool") + esc(rfq.code) + " · " + esc(rfq.project_code || "") + '</div><h2 style="margin:0;font-size:17px">' + esc(prod.name) + '</h2><div class="muted small mt-4">' + num(rfq.qty) + " " + esc(prod.unit) + " · target delivery " + esc(fmtDate(rfq.target_delivery)) + " (" + dueIn(rfq.target_delivery) + ")</div></div>" + sPill(rfq.status) + "</div>" +
        '<div class="metric-row mt-12">' +
        '<div class="metric-chip"><span class="mc-label">Active bids</span><span class="mc-value">' + detail.bid_count + "</span></div>" +
        '<div class="metric-chip"><span class="mc-label">Suppliers invited</span><span class="mc-value">' + detail.invited_suppliers + "</span></div>" +
        '<div class="metric-chip"><span class="mc-label">Lowest bid</span><span class="mc-value">' + (detail.cheapest_bid_id ? gbp0((detail.bids.find((b) => b.id === detail.cheapest_bid_id) || {}).landed_total) : "—") + "</span></div>" +
        '<div class="metric-chip"><span class="mc-label">Potential spread</span><span class="mc-value">' + gbp0(detail.potential_savings) + "</span></div>" +
        "</div>";
      if (ASCM.state.sub.lastBidMessage) html += '<div class="report-callout mt-12" style="margin-bottom:0">' + icon("send") + " <b>New bid:</b> " + esc(ASCM.state.sub.lastBidMessage) + "</div>";
      if (open) html += '<div class="row wrap gap-8 mt-12"><button class="btn sm violet" data-action="simulate-bid" data-rfq="' + rfq.id + '">' + icon("zap") + "Simulate incoming bid</button><span class=\"xs muted\" style=\"align-self:center\">Sandbox: one invited supplier revises price or lead time.</span></div>";
      html += "</div>";

      html += '<div class="section-title"><span>Bids · normalised landed cost</span><span class="pulse-tag">' + (open ? "<i></i>Live auction" : "Closed") + "</span></div>";
      const order = ["received", "approved", "awarded", "declined", "superseded"];
      const bids = detail.bids.slice().sort((a, b) => {
        const oa = order.indexOf(a.status), ob = order.indexOf(b.status);
        if (oa !== ob) return oa - ob;
        return a.landed_total - b.landed_total;
      });
      const activeBids = bids.filter((b) => ["received", "approved"].includes(b.status));
      html += activeBids.length ? activeBids.map((b) => bidRow(b, open)).join("") : empty("No active bids", "tool");
      const closed = bids.filter((b) => !["received", "approved"].includes(b.status));
      if (closed.length) html += '<details class="mt-12"><summary class="link-btn">' + icon("chevDown") + " Closed / superseded bids (" + closed.length + ")</summary><div class=\"mt-8\">" + closed.map((b) => bidRow(b, false)).join("") + "</div></details>";
      html += '<p class="faint xs center mt-12">Awarding evaluates the same seven-rule policy engine as direct purchases. Bids below the quality floor are still biddable but excluded from AI recommendation.</p>';
      html += "</div>";
      return html;
    }
  };

  /* ====================================================================== */
  /* SUPPLIERS                                                              */
  /* ====================================================================== */
  function supplierRow(s) {
    return '<button class="list-item click" data-action="open-supplier" data-id="' + s.id + '">' +
      avatar(s.name, s.preferred ? "emerald" : (s.risk_score > 0.25 ? "rose" : "")) +
      '<div class="li-main"><div class="row wrap gap-4"><span class="li-title">' + esc(s.name) + "</span>" + (s.preferred ? pill("Preferred", "cyan", false) : "") + (s.risk_score > 0.25 ? pill("High risk", "bad", false) : "") + "</div>" +
      '<div class="li-sub">' + esc(s.city) + " · " + esc(s.category) + " · " + s.offer_count + " offer" + (s.offer_count === 1 ? "" : "s") + "</div>" +
      '<div class="row gap-6 mt-4 xs muted"><span>★ ' + num(s.rating, 1) + '</span><span>On-time ' + Math.round(s.on_time_rate * 100) + '%</span><span>Quality ' + num(s.quality_score, 2) + "</span></div></div>" +
      '<div class="li-end">' + scoreRing(0.45 * s.on_time_rate + 0.25 * s.quality_score + 0.2 * (1 - s.risk_score) + 0.1 * s.sustainability) + "</div></button>";
  }
  ASCM.filterSuppliers = function () {
    const host = document.getElementById("supplier-list");
    if (!host) return;
    const q = (document.getElementById("supplier-search") || {}).value || "";
    const f = ASCM.state.sub.supplierFilter || "all";
    let list = (mem.suppliers || []).slice();
    if (f === "preferred") list = list.filter((s) => s.preferred);
    else if (f === "delivery") list = list.filter((s) => s.delivery);
    else if (f === "reliable") list = list.filter((s) => s.on_time_rate >= 0.94);
    if (q.trim()) { const needle = q.trim().toLowerCase(); list = list.filter((s) => (s.name + " " + s.city + " " + s.category).toLowerCase().includes(needle)); }
    const c = document.getElementById("supplier-count");
    if (c) c.textContent = list.length + " of " + (mem.suppliers || []).length + " suppliers";
    host.innerHTML = list.length ? list.map(supplierRow).join("") : empty("No suppliers match that filter.", "search");
  };

  Views.suppliers = {
    title: "Suppliers",
    async load() { const suppliers = await apiGet("/suppliers"); mem.suppliers = suppliers; return { suppliers }; },
    render(d) {
      const sup = d.suppliers || [];
      const preferred = sup.filter((s) => s.preferred).length;
      const avgOnTime = sup.length ? sup.reduce((a, s) => a + s.on_time_rate, 0) / sup.length : 0;
      let html = '<div class="view">' + head("Suppliers", "Qualified supply base with reliability, quality, risk and sustainability signals.");
      html += '<div class="kpi-grid mb-12">' +
        kpi("Suppliers", String(sup.length), "<b>" + preferred + "</b> preferred", "globe", "") +
        kpi("Avg on-time", pct(avgOnTime), "across all suppliers", "clock", "emerald") +
        kpi("Offers live", String(sup.reduce((a, s) => a + (s.offer_count || 0), 0)), "catalogue prices in GBP", "tag", "violet") +
        kpi("Certifications", String(new Set(sup.flatMap((s) => s.certifications || [])).size), "distinct schemes", "shield", "amber") +
        "</div>";
      html += '<div class="card"><div class="search-wrap mb-12">' + icon("search") + '<input id="supplier-search" class="input" placeholder="Search name, city or category…" autocomplete="off" aria-label="Search suppliers"></div>' +
        '<div class="filter-scroll mb-12">' + [["all", "All"], ["preferred", "Preferred"], ["delivery", "Delivery"], ["reliable", "On-time ≥ 94%"]].map(([k, l]) => '<button class="filter-chip ' + ((ASCM.state.sub.supplierFilter || "all") === k ? "active" : "") + '" data-action="supplier-filter" data-filter="' + k + '">' + l + "</button>").join("") + "</div>" +
        '<div class="xs muted mb-8" id="supplier-count">' + sup.length + " of " + sup.length + ' suppliers</div>' +
        '<div class="list" id="supplier-list">' + sup.map(supplierRow).join("") + "</div></div>";
      html += "</div>";
      return html;
    }
  };
  ASCM.supplierRow = supplierRow;
})();
