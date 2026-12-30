/* ASCM views (part 2): Inventory, Logistics, Robotics & Comms, Digital Twin, Governance, Public Report. */
(function () {
  "use strict";
  const ASCM = window.ASCM;
  const { esc, num, gbp, gbp0, gbp2, pct, titleCase, fmtDate, fmtDateTime, dueIn, timeAgo, clamp } = ASCM.fmt;
  const { icon, pill, progress, barChart, donut, scoreRing, empty } = ASCM;
  const { head, sPill, kpi, breakdownHtml, eventRow, matchClass, matchLabel } = ASCM.ui;
  const apiGet = ASCM.api.get, apiPost = ASCM.api.post;
  const Views = (window.Views = window.Views || {});
  const mem = ASCM.mem, state = ASCM.state;

  const AUTO_DESC = {
    manual: "Every replenishment is reviewed by a person — no orders are raised automatically.",
    recommend: "The AI recommends orders; a person raises the purchase order.",
    approval_required: "Replenishment orders are created, but every order waits for human approval.",
    auto_limit: "Orders at or below the auto-approval limit are placed automatically; larger orders wait for approval.",
    full_auto: "Orders within the maximum order value are placed automatically — use with care."
  };
  const fmtBw = (v) => v >= 1000 ? (v / 1000) + " Gbps" : v >= 1 ? num(v) + " Mbps" : num(v * 1000) + " kbps";

  /* ====================================================================== */
  /* INVENTORY                                                              */
  /* ====================================================================== */
  function proposalCard(p) {
    const bs = p.best_supply;
    return '<div class="card mt-12" style="padding:14px">' +
      '<div class="row top" style="justify-content:space-between;gap:8px"><div class="grow"><div class="row wrap gap-6"><b style="font-size:14px">' + esc(p.product_name) + "</b>" + sPill(p.stockout_risk || "ok", p.stockout_risk ? titleCase(p.stockout_risk) + " risk" : "Healthy") + "</div>" +
      '<div class="xs muted mt-4">' + esc(p.warehouse) + " · " + esc(p.sku) + "</div></div>" + pill(p.action, STATUS_TONE(p.action), false) + "</div>" +
      '<div class="metric-row mt-8">' +
      '<div class="metric-chip"><span class="mc-label">Available</span><span class="mc-value">' + num(p.available) + " " + esc(p.unit) + '</span></div>' +
      '<div class="metric-chip"><span class="mc-label">Reorder at</span><span class="mc-value">' + num(p.reorder_point) + "</span></div>" +
      '<div class="metric-chip"><span class="mc-label">Suggested order</span><span class="mc-value" style="color:var(--cyan)">' + num(p.suggested_qty) + " " + esc(p.unit) + "</span></div>" +
      '<div class="metric-chip"><span class="mc-label">Days cover</span><span class="mc-value">' + (p.days_of_cover === null ? "—" : p.days_of_cover) + "</span></div>" +
      "</div>" +
      (bs ? '<div class="row wrap gap-8 mt-8" style="justify-content:space-between"><div class="small"><span class="muted">Best supply:</span> <b>' + esc(bs.supplier.name) + '</b> <span class="muted">· ETA ' + bs.eta_days + 'd · landed</span> <b class="tnum">' + gbp2(p.landed.total) + "</b>" + (p.savings_vs_worst > 0 ? ' <span class="pill ok" style="margin-left:4px">saves ' + gbp0(p.savings_vs_worst) + "</span>" : "") + "</div>" +
        '<div class="row gap-6"><button class="btn sm ghost" data-action="proposal-sheet" data-id="' + p.inventory_id + '">Details</button><button class="btn sm" data-action="replenish" data-id="' + p.inventory_id + '">' + icon("send") + "Replenish</button></div></div>" : '<div class="row mt-8"><span class="pill bad">No feasible supplier — manual sourcing required</span></div>') +
      "</div>";
  }
  function STATUS_TONE(action) { const m = ASCM.ui.sPill && ({ APPROVAL_REQUIRED: "warn", AUTO_APPROVED: "ok", RECOMMENDATION: "info", MANUAL_REVIEW: "", BLOCKED: "bad", NO_SUPPLY: "bad" }); return (m && m[action]) || ""; }

  function records(rows) { return Array.isArray(rows) && rows.every(r => r && typeof r === "object" && !Array.isArray(r)); }
  function lotQuantity(value) {
    if (typeof value !== "number" || !Number.isFinite(value) || value < 0) return "Not verified";
    // Never round a positive fractional quantity to zero, or display an absent value as zero.
    return value !== 0 && value < 0.000001 ? String(value) : value.toLocaleString("en-GB", { maximumFractionDigits: 6 });
  }
  function snapshotState(life) {
    const rows = life.batches.concat(life.recalls);
    const hasSeed = rows.some(r => r.snapshot === true);
    const hasLive = rows.some(r => r.snapshot !== true);
    return hasSeed && hasLive ? "mixed" : ASCM.api.isDemo() || hasSeed ? "demo" : "live";
  }

  Views.inventory = {
    title: "Inventory",
    async load() {
      const [inventory, proposals, policies, movements] = await Promise.all([apiGet("/inventory"), apiGet("/inventory/proposals"), apiGet("/policies"), apiGet("/stock-movements", { limit: 12 })]);
      const lifecycleWasDemo = ASCM.api.isDemo();
      const lifecycle = await Promise.all([apiGet("/stock-batches"), apiGet("/recalls")])
        .then(([batches, recalls]) => ({
          available: lifecycleWasDemo === ASCM.api.isDemo() && records(batches) && records(recalls),
          batches, recalls
        }))
        .catch(() => ({available: false, batches: [], recalls: []}));
      const pm = {}; policies.forEach((p) => { pm[p.key] = p.value; });
      mem.inventory = { inventory, proposals, policies: pm };
      mem.policies = pm;
      return { inventory, proposals, policies: pm, movements, lifecycle };
    },
    render(d) {
      const pm = d.policies || {}, proposals = d.proposals || [], inventory = d.inventory || [];
      const mode = pm.automation_mode || "approval_required";
      const value = inventory.reduce((a, i) => a + i.value, 0);
      const low = inventory.filter((i) => i.status === "reorder");
      const savings = proposals.reduce((a, p) => a + (p.savings_vs_worst || 0), 0);
      let html = '<div class="view">' + head("Inventory", "Real-time stock health, EOQ-based replenishment proposals and policy-guarded automation.",
        '<button class="btn sm ghost" data-action="refresh">' + icon("refresh") + "Refresh</button>");
      html += '<div class="card mb-12"><div class="row top" style="justify-content:space-between;gap:10px"><div><div class="eyebrow">' + icon("zap") + "Automation mode</div><b style=\"font-size:15px\">" + esc(titleCase(mode)) + '</b><div class="muted small mt-4">' + esc(AUTO_DESC[mode] || "") + '</div></div><span class="pill violet">limit ' + gbp0(Number(pm.auto_approve_limit || 0)) + "</span></div>" +
        '<div class="row wrap gap-8 mt-12"><button class="btn sm ghost" data-action="gov-tab" data-tab="policies">' + icon("sliders") + "Change automation policy</button><span class=\"xs muted\" style=\"align-self:center\">Daily spend cap " + gbp0(Number(pm.max_daily_spend || 0)) + " · max order " + gbp0(Number(pm.max_order_value || 0)) + "</span></div></div>";
      html += '<div class="kpi-grid mb-12">' +
        kpi("Inventory value", gbp0(value), inventory.length + " stock lines", "box", "violet") +
        kpi("Need reorder", String(low.length), "below reorder point", "alert", low.length ? "rose" : "emerald") +
        kpi("Proposed orders", String(proposals.length), "awaiting decision", "send", "amber") +
        kpi("Savings identified", gbp0(savings), "vs worst feasible option", "trend", "emerald") +
        "</div>";
      html += '<div class="section-title"><span>Replenishment proposals · ' + proposals.length + '</span><span class="faint" style="text-transform:none;letter-spacing:0;font-weight:600">EOQ + lead-time demand, ranked by urgency</span></div>';
      html += proposals.length ? proposals.map(proposalCard).join("") : '<div class="card">' + empty("All stock levels are healthy — no replenishment needed.", "box") + "</div>";

      html += '<div class="section-title"><span>Stock by location</span></div><div class="card tight">';
      html += '<div class="list">' + inventory.map((i) => {
        const p = i.status === "reorder" ? Math.max(0.06, i.available / Math.max(i.reorder_point, 1) * 0.55) : clamp(i.available / Math.max(i.max_stock, i.reorder_point * 2, 1), 0.08, 1);
        return '<div class="list-item"><div class="avatar ' + (i.status === "reorder" ? "rose" : i.status === "watch" ? "amber" : "emerald") + '">' + icon("box") + "</div>" +
          '<div class="li-main"><div class="row wrap gap-4"><span class="li-title">' + esc(i.product_name) + "</span>" + sPill(i.status) + "</div>" +
          '<div class="li-sub">' + esc(i.warehouse) + "</div>" +
          '<div class="row gap-8 mt-4"><div class="grow">' + progress(p, i.status === "reorder" ? "rose" : i.status === "watch" ? "amber" : "") + '</div><span class="xs muted tnum">' + num(i.available) + " " + esc(i.unit) + " avail · reorder " + num(i.reorder_point) + "</span></div></div>" +
          '<div class="li-end"><b class="tnum small">' + gbp0(i.value) + '</b><button class="btn xs ghost" data-action="adjust-inv" data-id="' + i.id + '">Adjust</button></div></div>';
      }).join("") + "</div></div>";

      html += '<section aria-labelledby="lifecycle-title"><h2 id="lifecycle-title" class="section-title">Stock lots and recall status</h2>';
      const life = d.lifecycle;
      const source = life && life.available && records(life.batches) && records(life.recalls) ? snapshotState(life) : "unavailable";
      if (source === "unavailable" || source === "mixed") {
        html += '<div class="card"><p class="muted" role="status">Lifecycle records unavailable or from mixed sources. Do not infer sale eligibility or recall clearance.</p></div>';
      } else {
        const demo = source === "demo";
        const active = life.recalls.filter(r => r.status === "open").length;
        html += '<div class="card tight"><p class="small muted">' + (demo ?
          "Offline seed snapshot only; not synced with demo inventory edits. No live sellable quantities or recall clearance." :
          "Recorded lot quantities and current API eligibility. Absence of a recorded recall is not external recall clearance.") + '</p>' +
          '<p class="small"><strong>' + active + ' open recall records</strong> · ' + life.batches.length + ' lot records (' + (demo ? "seed snapshot" : "API records") + ')</p>' +
          '<h3 class="section-title">Recorded recalls</h3><div class="list" role="list">';
        for (const r of life.recalls.slice().sort((a,b) => Number(b.status === "open") - Number(a.status === "open"))) {
          html += '<div class="list-item" role="listitem"><div class="li-main"><div class="li-title">' + esc(r.product_name || "Unknown product") + ' · ' + esc(r.status || "Unknown status") +
            '</div><div class="li-sub">Lot: ' + esc(r.lot_code || "All lots") + ' · ' + esc(r.reason || "Reason not recorded") + '</div></div></div>';
        }
        html += '</div>';
        if (!life.recalls.length) html += '<p class="muted small">No recall records in this source.</p>';
        html += '<h3 class="section-title">Recorded lots</h3><div class="list" role="list">';
        for (const b of life.batches) {
          const eligible = demo ? "Not verified" : lotQuantity(b.eligible_qty);
          const unit = b.unit ? ' ' + esc(b.unit) : "";
          html += '<div class="list-item" role="listitem"><div class="li-main"><div class="li-title">' + esc(b.product_name || "Unknown product") + ' · ' + esc(b.lot_code || "Lot not recorded") +
            '</div><div class="li-sub">Recorded status: ' + esc(b.status || "Unknown status") + ' · Expires: ' + esc(b.expiry_date || "Not recorded") +
            '</div><div class="small">Reserved: ' + lotQuantity(b.reserved) + unit + ' · Eligible quantity: ' + eligible + (eligible === "Not verified" ? "" : unit) +
            '</div>' + (b.blocked_reason ? '<div class="small muted">' + esc(b.blocked_reason) + '</div>' : '') + '</div></div>';
        }
        html += '</div>';
        if (!life.batches.length) html += '<p class="muted small">No lot records in this source.</p>';
        html += '</div>';
      }
      html += '</section>';

      if ((d.movements || []).length) {
        html += '<div class="section-title"><span>Recent stock movements</span></div><div class="card tight"><div class="list">' + d.movements.map((m) => '<div class="list-item"><div class="avatar ' + (m.type === "in" ? "emerald" : "amber") + '" style="width:30px;height:30px">' + icon(m.type === "in" ? "plus" : "arrow") + '</div><div class="li-main"><div class="li-title" style="font-size:12.5px">' + esc(m.product_name) + ' <span class="faint">· ' + esc(m.warehouse) + '</span></div><div class="li-sub">' + (m.type === "in" ? "+" : "−") + num(m.qty) + " " + esc(m.unit) + " · " + esc(m.reason) + " · " + esc(m.reference) + "</div></div><span class=\"xs muted\" style=\"flex:none\">" + timeAgo(m.created_at) + "</span></div>").join("") + "</div></div>";
      }
      html += '<p class="faint xs center mt-12">EOQ uses a £45 order cost and 22% annual holding rate. Suggested quantities cover the reorder gap, lead-time demand and EOQ, capped at maximum stock.</p></div>';
      return html;
    }
  };

  /* ====================================================================== */
  /* LOGISTICS                                                              */
  /* ====================================================================== */
  function shipmentCard(s) {
    const p = clamp(Number(s.progress) || 0, 0, 1);
    return '<div class="card mt-12" style="padding:14px">' +
      '<div class="row top" style="justify-content:space-between;gap:8px"><div class="grow"><div class="row wrap gap-6"><b style="font-size:14px">' + esc(s.tracking_no) + "</b>" + sPill(s.status) + (s.po_number ? pill(s.po_number, "", false) : "") + "</div>" +
      '<div class="xs muted mt-4">' + esc(s.carrier) + " · " + esc(s.mode) + " · " + esc(s.supplier_name) + "</div></div></div>" +
      '<div class="row gap-8 mt-12"><div class="grow"><div class="xs muted">' + esc(s.origin) + "</div><div class=\"xs faint truncate\">" + esc(s.destination) + "</div></div><span class=\"pill \" style=\"flex:none\">" + (s.project_code || "Yard") + "</span></div>" +
      '<div class="mt-8">' + progress(p, s.status === "delayed" ? "rose" : s.status === "delivered" ? "" : "amber") + '<div class="row" style="justify-content:space-between;margin-top:4px"><span class="xs muted">' + Math.round(p * 100) + '% complete</span><span class="xs muted">ETA ' + esc(fmtDate(s.eta)) + " (" + dueIn(s.eta) + ")</span></div></div>" +
      (s.delay_reason ? '<div class="report-callout mt-8" style="margin-bottom:0;padding:7px 10px;font-size:11.5px">' + icon("alert") + " " + esc(s.delay_reason) + "</div>" : "") +
      '<div class="metric-row mt-8">' +
      '<div class="metric-chip"><span class="mc-label">Distance</span><span class="mc-value">' + num(s.distance_km, 1) + ' km</span></div>' +
      '<div class="metric-chip"><span class="mc-label">Weight</span><span class="mc-value">' + num(s.weight_kg) + ' kg</span></div>' +
      '<div class="metric-chip"><span class="mc-label">Freight</span><span class="mc-value">' + gbp0(s.cost) + '</span></div>' +
      '<div class="metric-chip"><span class="mc-label">CO₂</span><span class="mc-value">' + num(s.co2_kg, 1) + ' kg</span></div>' +
      '<div class="metric-chip"><span class="mc-label">Order value</span><span class="mc-value">' + gbp0(s.order_value) + "</span></div>" +
      "</div>" +
      (["in_transit", "scheduled"].includes(s.status) && s.order_id ? '<div class="row mt-12" style="justify-content:flex-end"><button class="btn sm ghost" data-action="receive-order" data-id="' + s.order_id + '">' + icon("check") + "Mark received</button></div>" : "") +
      "</div>";
  }
  function routeResultHtml(r) {
    if (!r) return "";
    return '<div class="mt-12"><div class="metric-row">' +
      '<div class="metric-chip"><span class="mc-label">Total distance</span><span class="mc-value">' + num(r.total_km, 1) + ' km</span></div>' +
      '<div class="metric-chip"><span class="mc-label">Drive time</span><span class="mc-value">' + r.drive_minutes + ' min</span></div>' +
      '<div class="metric-chip"><span class="mc-label">Est. cost</span><span class="mc-value">' + gbp0(r.cost) + '</span></div>' +
      '<div class="metric-chip"><span class="mc-label">CO₂</span><span class="mc-value">' + num(r.co2_kg, 1) + ' kg</span></div>' +
      '<div class="metric-chip"><span class="mc-label">Stops</span><span class="mc-value">' + r.stops + "</span></div></div>" +
      '<div class="timeline mt-12" style="margin-left:-4px">' + r.route.map((s, i) => '<div class="tl-item"><div class="tl-t">+' + num(s.leg_km, 1) + ' km</div><div class="tl-mid"><div class="tl-dot"></div>' + (i < r.route.length - 1 ? '<div class="tl-line"></div>' : "") + '</div><div class="tl-body"><b>' + (i + 1) + ". " + esc(s.name) + '</b><span>cumulative ' + num(s.cumulative_km, 1) + " km · ~" + s.eta_minutes + " min drive</span></div></div>").join("") + "</div></div>";
  }

  Views.logistics = {
    title: "Logistics",
    async load() {
      const [shipments, projects] = await Promise.all([apiGet("/shipments"), apiGet("/projects")]);
      mem.projects = projects; mem.logistics = { shipments, projects };
      if (!state.sub.routeStops) state.sub.routeStops = projects.map((p) => p.id);
      if (!state.sub.routeResult) {
        try { state.sub.routeResult = await apiPost("/logistics/route", { stops: projects.filter((p) => state.sub.routeStops.includes(p.id)).map((p) => ({ name: p.name, lat: p.lat, lon: p.lon })), mode: "Van" }); } catch (e) { state.sub.routeResult = null; }
      }
      return { shipments, projects, route: state.sub.routeResult };
    },
    render(d) {
      const ships = d.shipments || [], projects = d.projects || [], route = d.route;
      const inTransit = ships.filter((s) => s.status === "in_transit").length, delayed = ships.filter((s) => s.status === "delayed").length;
      const delivered = ships.filter((s) => s.status === "delivered").length;
      const co2 = ships.filter((s) => s.status !== "delivered").reduce((a, s) => a + Number(s.co2_kg || 0), 0);
      let html = '<div class="view">' + head("Logistics", "Shipment tracking, carrier performance and multi-stop route optimisation with CO₂ estimates.",
        '<button class="btn sm ghost" data-action="refresh">' + icon("refresh") + "Refresh</button>");
      html += '<div class="kpi-grid mb-12">' +
        kpi("In transit", String(inTransit), delayed + " delayed · " + delivered + " delivered", "truck", "amber") +
        kpi("Active shipments", String(ships.filter((s) => s.status !== "delivered").length), "including scheduled", "map", "") +
        kpi("CO₂ in flight", num(co2, 1) + " kg", "pending deliveries", "leaf", "emerald") +
        kpi("Carriers", String(new Set(ships.map((s) => s.carrier)).size), "road freight & van", "globe", "violet") +
        "</div>";
      html += '<div class="section-title"><span>Shipments · ' + ships.length + "</span></div>" + (ships.length ? ships.map(shipmentCard).join("") : '<div class="card">' + empty("No shipments", "truck") + "</div>");

      html += '<div class="section-title"><span>Multi-stop route optimiser</span></div><div class="card">' +
        '<form id="route-form"><div class="field"><label>Stops to visit</label><div class="row wrap gap-6" id="route-stops">' + projects.map((p) => '<label class="filter-chip" style="display:inline-flex;gap:5px;align-items:center"><input type="checkbox" name="stop" value="' + p.id + '"' + ((state.sub.routeStops || []).includes(p.id) ? " checked" : "") + ' style="width:auto;accent-color:var(--cyan)">' + esc(p.code) + " · " + esc(p.name.split("—")[0].trim()) + "</label>").join("") + "</div></div>" +
        '<div class="field-row"><div class="field"><label>Start</label><input value="Central Yard — Manchester" disabled></div><div class="field"><label>Vehicle</label><select id="route-mode" class="input"><option value="Van">Van (3.5t)</option><option value="Pallet freight">Pallet freight</option><option value="Artic freight">Artic freight</option></select></div></div>' +
        '<button class="btn sm block" type="submit">' + icon("map") + "Optimise route (nearest-neighbour)</button></form>" +
        routeResultHtml(route) + "</div>";
      html += '<p class="faint xs center mt-12">Routing uses great-circle distance with a greedy nearest-neighbour heuristic; drive time assumes 35 km/h average. Heuristic, not guaranteed optimal.</p></div>';
      return html;
    }
  };

  /* ====================================================================== */
  /* ROBOTICS & COMMS                                                       */
  /* ====================================================================== */
  function robotCard(r) {
    const blocked = ["maintenance", "offline"].includes(r.status);
    return '<div class="card tight" style="min-width:0">' +
      '<div class="row top" style="justify-content:space-between;gap:6px"><div class="row gap-8" style="min-width:0">' + '<div class="avatar ' + (r.status === "working" ? "emerald" : r.status === "idle" ? "" : "amber") + '">' + icon("cpu") + "</div><div style=\"min-width:0\"><b style=\"font-size:13.5px\">" + esc(r.name) + '</b><div class="xs muted truncate">' + esc(r.code) + " · " + esc(r.model) + "</div></div></div>" + sPill(r.status) + "</div>" +
      '<div class="xs muted mt-8">' + esc(r.sector) + " · " + esc(r.location) + "</div>" +
      '<div class="row gap-8 mt-8"><div class="grow"><div class="row" style="justify-content:space-between"><span class="xs muted">Battery ' + Math.round(r.battery) + '%</span><span class="xs muted">Health ' + Math.round(r.health * 100) + "%</span></div>" +
      progress(r.battery / 100, r.battery < 30 ? "rose" : r.battery < 60 ? "amber" : "") +
      progress(r.health, r.health < 0.7 ? "rose" : r.health < 0.85 ? "amber" : "") + "</div></div>" +
      '<div class="row wrap gap-4 mt-8">' + (r.capabilities || []).slice(0, 4).map((c) => pill(c, "cyan", false)).join("") + "</div>" +
      (r.current_task ? '<div class="xs mt-8" style="color:#cbd6ec">' + icon("activity") + " " + esc(r.current_task) + "</div>" : "") +
      '<div class="row mt-8" style="justify-content:space-between;gap:6px"><span class="xs faint">' + esc(r.comms) + '</span><button class="btn xs ' + (blocked ? "ghost" : "soft") + '" data-action="assign-robot" data-id="' + r.id + '"' + (blocked ? " disabled" : "") + ">Assign task</button></div></div>";
  }
  function protoResultHtml(r) {
    if (!r) return "";
    if (!r.primary) return '<div class="report-callout mt-12">' + esc(r.rationale || "No link available") + "</div>";
    const p = r.primary;
    return '<div class="mt-12">' +
      '<div class="card glow" style="padding:12px"><div class="row top" style="justify-content:space-between;gap:8px"><div><div class="eyebrow">Primary link</div><b style="font-size:17px">' + esc(p.name) + '</b> <span class="pill cyan" style="margin-left:4px">' + esc(p.family) + '</span></div>' + scoreRing(p.score) + '</div><div class="small muted mt-8">' + esc(r.rationale) + "</div>" +
      '<div class="metric-row mt-8"><div class="metric-chip"><span class="mc-label">Bandwidth</span><span class="mc-value">' + fmtBw(p.bandwidth_mbps) + '</span></div><div class="metric-chip"><span class="mc-label">Latency</span><span class="mc-value">' + p.latency_ms + ' ms</span></div><div class="metric-chip"><span class="mc-label">Reliability</span><span class="mc-value">' + Math.round(p.reliability * 100) + '%</span></div></div></div>' +
      '<div class="row wrap gap-6 mt-12"><span class="xs muted" style="align-self:center">Adaptive fallback chain:</span>' + r.chain.map((c, i) => pill((i + 1) + "° " + c, i === 0 ? "ok" : "info", false)).join('<span class="faint">→</span>') + "</div>" +
      '<details class="mt-12"><summary class="link-btn">' + icon("chevDown") + "All candidate links (" + r.ranked.length + ")</summary><div class=\"mt-8\">" + r.ranked.map((x, i) => '<div class="bar-row" style="grid-template-columns:22px minmax(0,1.1fr) minmax(0,1fr) 44px"><span class="xs muted">' + (i + 1) + '</span><div><div style="font-size:12.5px;font-weight:650">' + esc(x.name) + '</div><div class="xs faint">' + esc(x.family) + " · " + fmtBw(x.bandwidth_mbps) + " · " + x.latency_ms + " ms · " + Math.round(x.reliability * 100) + '% rel.</div></div><div class="bar-track"><div class="bar-fill ' + (i === 0 ? "" : "violet") + '" style="width:' + Math.round(clamp(x.score, 0, 1) * 100) + '%"></div></div><b class="xs tnum">' + num(x.score, 2) + "</b></div>").join("") + "</div></details></div>";
  }

  Views.robotics = {
    title: "Robotics",
    async load() {
      const [robots, devices, protocols, tasks] = await Promise.all([apiGet("/robots"), apiGet("/devices"), apiGet("/protocols"), apiGet("/robot-tasks")]);
      Views.robotics._robots = robots; mem.robots = robots;
      if (!state.sub.protoEnv) state.sub.protoEnv = "urban";
      if (!state.sub.protoProfile) state.sub.protoProfile = "balanced";
      if (!state.sub.protoResult) {
        try { state.sub.protoResult = await apiPost("/protocols/select", { environment: state.sub.protoEnv, profile: state.sub.protoProfile, min_bandwidth_mbps: state.sub.protoMin || 0 }); } catch (e) { state.sub.protoResult = null; }
      }
      return { robots, devices, protocols, tasks, proto: state.sub.protoResult };
    },
    render(d) {
      const robots = d.robots || [], devices = d.devices || [], protocols = d.protocols || [];
      state.sub.protoResult = d.proto;
      let html = '<div class="view">' + head("Robotics &amp; comms", "Fleet scheduling with safety guards, IoT sensor health and adaptive protocol selection.",
        '<button class="btn sm ghost" data-action="refresh">' + icon("refresh") + "Refresh</button>");

      html += '<div class="section-title"><span>Robot fleet · ' + robots.length + '</span><span class="faint" style="text-transform:none;letter-spacing:0;font-weight:600">' + robots.filter((r) => ["idle", "charging"].includes(r.status)).length + " available</span></div>";
      html += '<div class="grid grid-3">' + robots.map(robotCard).join("") + "</div>";

      if ((d.tasks || []).length) {
        html += '<div class="card mt-12"><div class="card-head"><h2>' + icon("activity") + "Task feed</h2></div><div class=\"list\">" + d.tasks.slice(0, 5).map((t) => '<div class="list-item"><div class="avatar violet" style="width:30px;height:30px">' + icon("cpu") + '</div><div class="li-main"><div class="li-title" style="font-size:12.5px">' + esc(t.task) + '</div><div class="li-sub">' + esc(t.robot_name || "Robot") + " · " + esc(t.robot_code || "") + " · " + sPill(t.status, titleCase(t.status)) + ' <span class="pill ' + (t.priority === "high" ? "bad" : "info") + '" style="margin-left:4px">' + esc(t.priority) + "</span></div></div><span class=\"xs muted\" style=\"flex:none\">" + timeAgo(t.created_at) + "</span></div>").join("") + "</div></div>";
      }

      html += '<div class="section-title"><span>Adaptive communications</span></div><div class="card">' +
        '<form id="proto-form"><div class="field-row"><div class="field"><label>Environment</label><select id="proto-env" class="input">' + ["urban", "warehouse", "industrial", "indoor", "site", "field", "remote", "marine", "underwater", "disaster"].map((e) => '<option value="' + e + '"' + (e === state.sub.protoEnv ? " selected" : "") + ">" + titleCase(e) + "</option>").join("") + "</select></div>" +
        '<div class="field"><label>Traffic profile</label><select id="proto-profile" class="input">' + ["balanced", "throughput", "latency", "reliability", "energy", "cost"].map((p) => '<option value="' + p + '"' + (p === state.sub.protoProfile ? " selected" : "") + ">" + titleCase(p) + "</option>").join("") + "</select></div></div>" +
        '<div class="field"><label>Minimum bandwidth (Mbps)</label><input id="proto-min" class="input" type="number" min="0" step="0.1" value="' + (state.sub.protoMin || 0) + '"></div>' +
        '<button class="btn sm block" type="submit">' + icon("wifi") + "Select best link</button></form>" +
        protoResultHtml(d.proto) + "</div>";

      html += '<div class="section-title"><span>Protocol matrix · ' + protocols.length + "</span></div>" +
        '<details class="card"><summary style="cursor:pointer;font-weight:700;font-size:13.5px">' + icon("layers") + " View all protocols &amp; maturity</summary><div class=\"mt-12\">" +
        protocols.map((p) => '<div class="sit-row" style="align-items:flex-start;gap:8px"><div class="grow"><div class="row wrap gap-4"><b style="font-size:12.5px;' + (p.available ? "" : "opacity:.55") + '">' + esc(p.name) + "</b>" + pill(p.layer === "application" ? "application" : p.family || "link", "outline", false) + sPill(p.maturity) + (p.available ? "" : pill("not selectable", "bad", false)) + '</div><div class="xs muted mt-4">' + esc((p.environments || []).join(", ")) + (p.notes ? " · " + esc(p.notes) : "") + "</div></div>" +
          '<div class="right xs muted tnum" style="flex:none;min-width:74px">' + (p.layer === "application" ? "app layer" : fmtBw(p.bandwidth_mbps) + " · " + num(p.latency_ms) + " ms") + "<br>" + Math.round((p.reliability || 0) * 100) + "% rel.</div></div>").join("") +
        "</div></details>";

      html += '<div class="section-title"><span>IoT devices · ' + devices.length + "</span></div><div class=\"card tight\"><div class=\"list\">" + devices.map((dv) => '<div class="list-item"><div class="avatar ' + (dv.status === "online" ? "emerald" : dv.status === "warning" ? "amber" : "rose") + '" style="width:32px;height:32px">' + icon("wifi") + '</div><div class="li-main"><div class="row wrap gap-4"><span class="li-title" style="font-size:12.5px">' + esc(dv.name) + "</span>" + sPill(dv.status) + '</div><div class="li-sub">' + esc(dv.kind) + " · " + esc(dv.protocol) + " · " + esc(dv.location) + '</div><div class="xs muted mt-4">' + esc(dv.last_reading) + "</div></div></div>").join("") + "</div></div>";
      html += '<p class="faint xs center mt-12">Robot task assignment enforces maintenance state and battery guards. Protocols marked future or unavailable are never selectable.</p></div>';
      return html;
    }
  };

  /* ====================================================================== */
  /* DIGITAL TWIN                                                           */
  /* ====================================================================== */
  const TWIN_SCENARIOS = [
    ["supplier_failure", "Supplier failure"], ["route_disruption", "Route disruption"],
    ["demand_spike", "Demand spike"], ["price_shock", "Price shock"]
  ];
  ASCM.twinTargetsHtml = function (scenario, selected) {
    const opts = (mem.twinTargets && mem.twinTargets[scenario]) || [];
    return opts.map((o) => '<option value="' + esc(o.value) + '"' + (String(o.value) === String(selected) ? " selected" : "") + ">" + esc(o.label) + "</option>").join("");
  };
  function twinResultHtml(r) {
    if (!r) return "";
    const toneColor = r.resilience_score >= 70 ? "var(--emerald)" : r.resilience_score >= 50 ? "var(--amber)" : "var(--rose)";
    let html = '<div class="card ' + (r.severity === "critical" || r.severity === "high" ? "" : "glow") + ' mt-12">' +
      '<div class="row top" style="justify-content:space-between;gap:10px"><div class="grow"><div class="eyebrow violet">' + icon("layers") + "Simulation result</div><h2 style=\"margin:0;font-size:17px;letter-spacing:-.02em\">" + esc(r.title) + '</h2><div class="mt-4">' + sPill(r.severity, titleCase(r.severity) + " severity") + " " + pill("Magnitude " + Math.round(r.magnitude * 100) + "%", "", false) + "</div></div>" +
      '<div class="center"><div class="donut resilience-ring" style="--p:' + clamp(r.resilience_score, 0, 100) + ';--c:' + toneColor + ';--size:84px"><b>' + r.resilience_score + '</b></div><div class="xs muted mt-4">Resilience / 100</div></div></div>' +
      '<p class="muted small mt-12">' + esc(r.summary) + "</p>" +
      '<div class="metric-row mt-12">' + r.metrics.map((m) => '<div class="metric-chip" style="border-color:' + (m.tone === "bad" ? "rgba(251,113,133,.35)" : m.tone === "warn" ? "rgba(251,191,36,.3)" : "var(--line)") + '"><span class="mc-label">' + esc(m.label) + '</span><span class="mc-value">' + esc(m.value) + "</span></div>").join("") + "</div>";

    if (r.details && r.details.length) {
      html += '<div class="divider"></div><div class="card-head"><h3>' + icon("file") + "Affected items</h3></div>";
      html += r.details.map((x) => {
        let right = "";
        if (x.kind === "requirement" || x.kind === "order") {
          right = x.alternative ? '<div class="xs" style="color:#cbd6ec">→ ' + esc(x.alternative) + " · " + gbp0(x.alternative_total) + '</div><div class="xs" style="color:' + (x.extra_cost > 0 ? "var(--amber)" : "var(--emerald)") + '">+' + gbp0(x.extra_cost) + (x.delay_days ? " · +" + x.delay_days + "d" : "") + "</div>" : '<div class="xs" style="color:var(--rose)">No backup offer found</div>';
        } else if (x.kind === "shipment") {
          right = '<div class="xs muted">' + gbp0(x.current) + " · " + sPill(x.status) + "</div>";
        } else if (x.kind === "inventory") {
          right = '<div class="xs" style="color:#cbd6ec">New demand ' + x.new_usage + "/day</div><div class=\"xs muted\">Order " + x.suggested_qty + (x.supplier ? " · " + esc(x.supplier) : "") + " · " + gbp0(x.landed_total) + "</div>";
        } else {
          right = '<div class="xs muted">' + gbp0(x.current) + (x.supplier ? " · " + esc(x.supplier) : "") + "</div>";
        }
        return '<div class="sit-row" style="align-items:flex-start"><div class="grow" style="min-width:0"><div class="row wrap gap-4"><b style="font-size:12.5px">' + esc(x.name) + "</b>" + pill(x.ref || x.kind, "outline", false) + '</div><div class="xs muted mt-4">' + (x.qty != null ? num(x.qty) + " " + esc(x.unit || "") + " · " : "") + "current " + gbp0(x.current) + "</div></div><div class=\"right\" style=\"flex:none;max-width:46%\">" + right + "</div></div>";
      }).join("");
    }
    html += '<div class="divider"></div><div class="card-head"><h3>' + icon("clock") + "Response timeline</h3></div>" +
      '<div class="timeline" style="margin-left:-4px">' + r.timeline.map((t, i) => '<div class="tl-item"><div class="tl-t">' + esc(t.t) + '</div><div class="tl-mid"><div class="tl-dot"></div>' + (i < r.timeline.length - 1 ? '<div class="tl-line"></div>' : "") + '</div><div class="tl-body"><b>' + esc(t.label) + "</b><span>" + esc(t.detail) + "</span></div></div>").join("") + "</div>";
    html += '<div class="divider"></div><div class="card-head"><h3>' + icon("shield") + "Mitigation playbook</h3></div>" +
      r.mitigations.map((m, i) => '<div class="mitigation"><div class="m-num">' + (i + 1) + '</div><div><b>' + esc(m.action) + "</b><span>" + esc(m.impact) + '</span></div><span class="conf">' + Math.round(m.confidence * 100) + "%</span></div>").join("") +
      "</div>";
    return html;
  }

  Views.twin = {
    title: "Digital twin",
    async load() {
      const [suppliers, products, inventory, shipments, rfqs] = await Promise.all([apiGet("/suppliers"), apiGet("/products"), apiGet("/inventory"), apiGet("/shipments"), apiGet("/rfqs")]);
      mem.twinTargets = {
        supplier_failure: suppliers.filter((s) => (s.offer_count || 0) > 0).map((s) => ({ value: s.id, label: s.name + " · " + s.city + " · risk " + num(s.risk_score, 2) })),
        route_disruption: shipments.map((s) => ({ value: s.id, label: s.tracking_no + " · " + s.carrier + " · " + s.status })),
        demand_spike: inventory.map((i) => ({ value: i.product_id, label: i.product_name + " · " + i.warehouse })),
        price_shock: Array.from(new Set(products.map((p) => p.category))).map((c) => ({ value: c, label: c }))
      };
      const sc = state.sub.twinScenario || "supplier_failure";
      const targets = mem.twinTargets[sc];
      if (!state.sub.twinTarget || !targets.some((t) => String(t.value) === String(state.sub.twinTarget))) state.sub.twinTarget = sc === "supplier_failure" ? (targets.find((t) => String(t.value) === "3") ? 3 : targets[0].value) : (sc === "demand_spike" ? (targets.find((t) => String(t.value) === "1009") ? 1009 : targets[0].value) : targets[0].value);
      state.sub.twinScenario = sc;
      if (!state.sub.twinMag) state.sub.twinMag = 0.8;
      if (!state.sub.twinResult) {
        try { state.sub.twinResult = await apiPost("/twin/simulate", { scenario: sc, target_id: state.sub.twinTarget, magnitude: state.sub.twinMag }); } catch (e) { state.sub.twinResult = null; }
      }
      return { result: state.sub.twinResult };
    },
    render(d) {
      const sc = state.sub.twinScenario || "supplier_failure";
      const mag = Math.round((state.sub.twinMag || 0.8) * 100);
      let html = '<div class="view">' + head("Digital twin", "Simulate disruptions against live data to quantify exposure and rehearse contingency plans.");
      html += '<div class="card"><form id="twin-form"><div class="field-row"><div class="field"><label>Scenario</label><select id="twin-scenario" class="input">' + TWIN_SCENARIOS.map(([v, l]) => '<option value="' + v + '"' + (v === sc ? " selected" : "") + ">" + l + "</option>").join("") + "</select></div>" +
        '<div class="field"><label>Target</label><select id="twin-target" class="input">' + ASCM.twinTargetsHtml(sc, state.sub.twinTarget) + "</select></div></div>" +
        '<div class="field"><label>Magnitude — <span id="twin-mag-label">' + mag + "%</span> " + (sc === "price_shock" ? "price increase" : sc === "demand_spike" ? "demand increase" : sc === "route_disruption" ? "disruption strength" : "capacity lost") + '</label><input id="twin-mag" type="range" min="10" max="150" step="5" value="' + mag + '"></div>' +
        '<button class="btn sm block violet" type="submit">' + icon("zap") + "Run simulation</button></form></div>";
      html += twinResultHtml(d.result);
      html += "</div>";
      return html;
    }
  };

  /* ====================================================================== */
  /* GOVERNANCE                                                             */
  /* ====================================================================== */
  function ipPill(status) {
    const s = String(status || "").toUpperCase();
    const cls = s.includes("REVIEW") ? "bad" : s.includes("STANDARDIS") ? "warn" : s.startsWith("OPEN STANDARD") ? "ok" : s.startsWith("OPEN SOURCE") ? "cyan" : s.includes("INTERNAL") ? "violet" : s.includes("RESEARCH") ? "info" : "";
    return pill(status, cls, false);
  }
  function policyCard(p) {
    const kind = p.kind || "number";
    let control;
    if (kind === "bool") {
      control = '<select id="pol-' + esc(p.key) + '" class="input"><option value="true"' + (String(p.value) === "true" ? " selected" : "") + '>On</option><option value="false"' + (String(p.value) === "false" ? " selected" : "") + ">Off</option></select>";
    } else if (kind.indexOf("select:") === 0) {
      const opts = kind.slice(7).split(",");
      control = '<select id="pol-' + esc(p.key) + '" class="input">' + opts.map((o) => '<option value="' + o + '"' + (String(p.value) === o ? " selected" : "") + ">" + titleCase(o) + "</option>").join("") + "</select>";
    } else {
      control = '<input id="pol-' + esc(p.key) + '" class="input" type="number" step="any" min="0" value="' + esc(p.value) + '"' + (kind === "money" ? ' inputmode="decimal"' : "") + ">";
    }
    return '<div class="card tight" style="margin-bottom:8px"><div class="row top" style="justify-content:space-between;gap:8px"><div class="grow"><b style="font-size:13px">' + esc(p.label) + '</b><div class="xs muted mt-4">' + esc(p.description) + '</div></div>' + (kind === "bool" ? "" : '<span class="pill outline">' + esc(p.key) + "</span>") + "</div>" +
      '<div class="row gap-8 mt-8">' + control + '<button class="btn sm" data-action="save-policy" data-key="' + esc(p.key) + '">Save</button></div></div>';
  }

  Views.governance = {
    title: "Governance",
    async load() {
      const [policies, approvals, events, audit, ip] = await Promise.all([apiGet("/policies"), apiGet("/approvals"), apiGet("/events", { limit: 40 }), apiGet("/audit", { limit: 40 }), apiGet("/ip-registry")]);
      const pm = {}; policies.forEach((p) => { pm[p.key] = p.value; }); mem.policies = pm;
      if (!state.sub.govTab) state.sub.govTab = approvals.some((a) => a.status === "pending") ? "approvals" : "policies";
      return { policies, approvals, events, audit, ip };
    },
    render(d) {
      const tab = state.sub.govTab || "policies";
      const pending = d.approvals.filter((a) => a.status === "pending");
      let html = '<div class="view">' + head("Governance", "Policies, human approvals, audit trail and technology/IP provenance.",
        '<button class="btn sm ghost" data-action="reset-demo">' + icon("refresh") + "Reset demo</button>");
      html += '<div class="tabbar"><button class="' + (tab === "approvals" ? "active" : "") + '" data-action="gov-tab" data-tab="approvals">Approvals' + (pending.length ? " · " + pending.length : "") + '</button><button class="' + (tab === "policies" ? "active" : "") + '" data-action="gov-tab" data-tab="policies">Policies</button><button class="' + (tab === "ip" ? "active" : "") + '" data-action="gov-tab" data-tab="ip">IP &amp; maturity</button><button class="' + (tab === "audit" ? "active" : "") + '" data-action="gov-tab" data-tab="audit">Audit &amp; events</button></div>';

      if (tab === "approvals") {
        html += '<div class="section-title"><span>Awaiting approval · ' + pending.length + "</span></div>";
        if (!pending.length) html += '<div class="card">' + empty("No approvals waiting — the queue is clear.", "shield") + "</div>";
        html += pending.map((a) => '<div class="card glow mb-12"><div class="row top" style="justify-content:space-between;gap:8px"><div><div class="eyebrow">' + icon("shield") + esc(a.po_number) + '</div><b style="font-size:14.5px">' + esc(a.supplier_name) + '</b><div class="xs muted mt-4">' + esc(a.product_name) + " · " + num(a.qty) + " " + esc(a.unit || "") + " · requested " + timeAgo(a.created_at) + "</div></div>" + '<div class="right"><div class="cand-price">' + gbp2(a.landed_cost) + '</div><div class="xs muted">total landed</div></div></div>' +
          '<div class="report-callout mt-12" style="margin-bottom:0">' + icon("alert") + " <b>Why this needs you:</b> " + esc(a.reason || "Policy requires human approval.") + "</div>" +
          '<div class="row gap-8 mt-12"><button class="btn sm success grow" data-action="approve-order" data-id="' + a.order_id + '">' + icon("check") + 'Approve</button><button class="btn sm danger grow" data-action="reject-order" data-id="' + a.order_id + '">' + icon("x") + "Reject</button></div>" +
          '<div class="xs faint mt-8">Requested by ' + esc(a.requested_by || "agent") + " · order #" + a.order_id + "</div></div>").join("");
        const decided = d.approvals.filter((a) => a.status !== "pending");
        if (decided.length) html += '<div class="section-title"><span>Decision history</span></div><div class="card tight"><div class="list">' + decided.map((a) => '<div class="list-item"><div class="avatar ' + (a.status === "approved" ? "emerald" : "rose") + '">' + icon(a.status === "approved" ? "check" : "x") + '</div><div class="li-main"><div class="li-title" style="font-size:12.5px">' + esc(a.po_number) + " · " + esc(a.supplier_name) + '</div><div class="li-sub">' + esc(a.product_name) + " · " + gbp2(a.landed_cost) + " · " + esc(a.decided_by || "—") + " · " + timeAgo(a.decided_at || a.created_at) + "</div></div>" + sPill(a.status) + "</div>").join("") + "</div></div>";
      } else if (tab === "policies") {
        html += '<div class="report-callout">' + icon("sliders") + " <b>Policy engine:</b> every order — direct, auction award or replenishment — is checked against these rules. Auto-approval applies only when all rules pass.</div>";
        html += d.policies.map(policyCard).join("");
        html += '<p class="faint xs center mt-8">Changes take effect immediately and are written to the audit log.</p>';
      } else if (tab === "ip") {
        const maturity = {}; d.ip.forEach((r) => { maturity[r.maturity] = (maturity[r.maturity] || 0) + 1; });
        html += '<div class="card mb-12"><div class="card-head"><h2>' + icon("shield") + "Technology &amp; IP register</h2></div>" +
          barChart(Object.keys(maturity).map((k) => ({ label: titleCase(k), value: maturity[k] })), { format: (v) => String(v), cls: "" }) +
          '<div class="report-callout mt-8" style="margin-bottom:0">Patents are not a library you can import. Each technology is recorded with provenance and a maturity label; anything flagged <b>review required</b> needs freedom-to-operate analysis before commercial use.</div></div>' +
          '<div class="card tight"><div class="list">' + d.ip.map((r) => '<div class="list-item" style="align-items:flex-start"><div class="avatar ' + (r.maturity === "production" ? "emerald" : r.maturity === "beta" ? "amber" : "violet") + '" style="width:32px;height:32px">' + icon(r.maturity === "production" ? "check" : "spark") + '</div><div class="li-main"><div class="row wrap gap-4"><span class="li-title" style="white-space:normal;font-size:12.5px">' + esc(r.technology) + "</span>" + sPill(r.maturity) + ipPill(r.ip_status) + '</div><div class="xs muted mt-4">' + esc(r.category) + " · " + esc(r.reference) + '</div><div class="xs muted mt-4">' + esc(r.notes) + "</div></div></div>").join("") + "</div></div>";
      } else {
        html += '<div class="section-title"><span>Domain events</span></div><div class="card tight"><div class="list">' + (d.events.length ? d.events.map(eventRow).join("") : empty("No events", "activity")) + "</div></div>";
        html += '<div class="section-title"><span>Audit log</span></div><div class="card tight"><div class="list">' + d.audit.map((a) => '<div class="list-item"><div class="avatar violet" style="width:30px;height:30px">' + icon("lock") + '</div><div class="li-main"><div class="li-title" style="font-size:12.5px">' + esc(a.action) + ' <span class="faint">· ' + esc(a.actor) + '</span></div><div class="li-sub">' + esc(a.entity_type) + " #" + esc(a.entity_id) + " · " + esc(a.detail || "") + '</div></div><span class="xs muted" style="flex:none">' + timeAgo(a.created_at) + "</span></div>").join("") + "</div></div>";
      }
      html += "</div>";
      return html;
    }
  };

  /* ====================================================================== */
  /* PUBLIC REPORT                                                          */
  /* ====================================================================== */
  Views.report = {
    title: "Public report",
    async load() { return await apiGet("/report"); },
    render(meta) {
      const R = window.ASCM_REPORT;
      const st = meta.stats || {};
      let html = '<div class="view">' + head(R.title + " — Public Report", esc(R.subtitle), '<button class="btn sm ghost" data-action="print-report">' + icon("file") + "Print / PDF</button>");
      html += '<div class="hero-card mb-12"><div class="eyebrow violet">' + icon("file") + "Public report · v" + esc(R.version) + " · " + esc(R.published) + "</div>" +
        '<h2>' + esc(R.title) + "</h2><p>" + esc(R.subtitle) + "</p>" +
        '<div class="hero-stats"><div><b>' + num(st.suppliers) + "</b><span>Suppliers</span></div><div><b>" + num(st.products) + "</b><span>Products</span></div><div><b>" + num(st.offers) + "</b><span>Offers</span></div><div><b>" + num(st.protocols) + "</b><span>Protocols</span></div><div><b>" + num(st.technologies_reviewed) + "</b><span>IP entries</span></div><div><b>" + num(st.policies) + "</b><span>Policies</span></div><div><b>" + (meta.endpoints || []).length + "</b><span>Route entries in this mode</span></div></div></div>";
      html += '<div class="report-toc">' + R.sections.map((s) => '<a href="#rp-' + s.id + '">' + esc(s.title) + "</a>").join("") + "</div>";
      html += '<div class="report-body">';
      R.sections.forEach((s) => { html += '<section class="card mt-12" id="rp-' + s.id + '"><h2 style="margin-top:0">' + esc(s.title) + "</h2>" + s.html + "</section>"; });
      html += "</div>";
      html += '<p class="faint xs center mt-16">Generated ' + esc(fmtDateTime(meta.generated_at)) + " · " + esc(meta.system) + " v" + esc(meta.version) + " · This report is a public-facing summary; it is not legal advice.</p></div>";
      return html;
    }
  };
})();
