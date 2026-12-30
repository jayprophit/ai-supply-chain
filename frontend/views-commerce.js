/* ASCM views (part 3): Commerce (any-channel fulfilment) and Labour & services. */
(function () {
  "use strict";
  const ASCM = window.ASCM;
  const { esc, num, gbp, gbp0, gbp2, pct, titleCase, fmtDate, dueIn, timeAgo } = ASCM.fmt;
  const { icon, pill, progress, scoreRing, empty, sparkline } = ASCM;
  const { head, sPill, kpi, avatar } = ASCM.ui;
  const apiGet = ASCM.api.get, apiPost = ASCM.api.post;
  const Views = (window.Views = window.Views || {});
  const mem = ASCM.mem, state = ASCM.state;

  const CT_LABEL = { materials: "Materials", retail: "Retail", food: "Food", digital: "Digital", labour: "Labour", transport: "Transport", rental: "Rental", subscription: "Subscription" };
  const CT_CLASS = { materials: "cyan", retail: "violet", food: "ok", digital: "cyan", labour: "violet", transport: "info", rental: "violet", subscription: "cyan" };
  const SRC_LABEL = { stock: "Stock", supplier: "Supplier", dropship: "Dropship", marketplace: "Marketplace", digital: "Digital", labour: "Labour", transport: "Transport", rental: "Rental", subscription: "Subscription" };
  const SRC_CLASS = { stock: "ok", supplier: "cyan", dropship: "violet", marketplace: "warn", digital: "ok", labour: "violet", transport: "info", rental: "violet", subscription: "cyan" };
  const SO_STATUS = { sourcing: ["Sourcing", "info"], in_progress: ["In progress", "warn"], fulfilled: ["Fulfilled", "ok"], cancelled: ["Cancelled", "bad"] };
  function soPill(status) { const m = SO_STATUS[status] || [titleCase(status), ""]; return pill(m[0], m[1]); }
  function srcPill(source) { return pill(SRC_LABEL[source] || titleCase(source), SRC_CLASS[source] || "", false); }

  function optionRow(o, rec) {
    const tone = o.eligible ? "" : " excluded";
    return '<div class="cand' + (rec ? " rec" : "") + tone + '">' +
      '<div class="row top" style="justify-content:space-between;gap:10px"><div class="grow" style="min-width:0">' +
      '<div class="row wrap gap-4">' + srcPill(o.source) + (rec ? pill("AI recommended", "ok", false) : "") + (o.badges || []).filter((b) => !Object.values(SRC_LABEL).includes(b)).slice(0, 3).map((b) => pill(b, "outline", false)).join("") + "</div>" +
      '<b style="font-size:13.5px;display:block;margin-top:5px">' + esc(o.title) + "</b>" +
      '<div class="xs muted">' + esc(o.subtitle || "") + "</div>" +
      (o.eligible ? "" : '<div class="row wrap gap-6 mt-8">' + pill(o.excluded_reason || "Not eligible", "bad", false) + "</div>") +
      '</div><div class="right" style="flex:none"><div class="cand-price">' + gbp2(o.total_cost) + '</div><div class="xs muted">total cost · ' + (o.eta_days === 0 ? "same day" : o.eta_days + "d") + "</div>" +
      (o.eligible ? '<div class="row gap-6 mt-4" style="justify-content:flex-end">' + scoreRing(o.score) + "</div>" : "") + "</div></div>" +
      (o.eligible ? '<div class="metric-row mt-8"><div class="metric-chip"><span class="mc-label">Per ' + esc((ASCM.mem.commerce && ASCM.mem.commerce._unit) || "unit") + '</span><span class="mc-value">' + gbp2(o.unit_price) + '</span></div><div class="metric-chip"><span class="mc-label">Rating</span><span class="mc-value">★ ' + num(o.rating, 1) + '</span></div><div class="metric-chip"><span class="mc-label">Risk</span><span class="mc-value">' + num(o.risk, 2) + '</span></div><div class="metric-chip"><span class="mc-label">CO₂</span><span class="mc-value">' + num(o.co2_kg, 1) + " kg</span></div></div>" : "") +
      "</div>";
  }

  Views.commerce = {
    title: "Commerce",
    async load() {
      const [summary, channels, products, orders, rentals, subs] = await Promise.all([apiGet("/commerce/summary"), apiGet("/channels"), apiGet("/products"), apiGet("/sales-orders"), apiGet("/rental-agreements"), apiGet("/subscriptions")]);
      mem.commerce = { summary, channels, products, orders, rentals, subs };
      if (!state.sub.quoteProduct) state.sub.quoteProduct = 2001;
      if (!state.sub.quoteQty) state.sub.quoteQty = 1;
      if (!state.sub.quoteChannel) state.sub.quoteChannel = 3;
      if (state.sub.quoteReqBy === undefined) state.sub.quoteReqBy = "";
      if (!state.sub.quote) {
        try { state.sub.quote = await apiGet("/fulfilment/options", { product_id: state.sub.quoteProduct, qty: state.sub.quoteQty, channel_id: state.sub.quoteChannel, required_by: state.sub.quoteReqBy || undefined }); } catch (e) { state.sub.quote = null; }
      }
      return { summary, channels, products, orders, rentals, subs, quote: state.sub.quote };
    },
    render(d) {
      const summary = d.summary || {}, channels = d.channels || [], products = d.products || [], orders = d.orders || [], side = d.quote;
      mem.commerce = Object.assign(mem.commerce || {}, { products });
      const qProd = products.find((p) => p.id === Number(state.sub.quoteProduct)) || {};
      mem.commerce._unit = qProd.unit || "unit";
      const groups = {}; products.forEach((p) => { const ct = p.commerce_type || "materials"; (groups[ct] = groups[ct] || []).push(p); });

      let html = '<div class="view">' + head("Commerce", "One flow for every commerce type — local shop, online, marketplaces, food, digital, labour and delivery services.",
        '<button class="btn sm" data-action="new-so">' + icon("plus") + "New sales order</button>");

      html += '<div class="kpi-grid mb-12">' +
        kpi("Open sales orders", String((summary.sales_orders || {}).open || 0), (summary.sales_orders || {}).total + " total across " + channels.length + " channels", "cart", "amber") +
        kpi("Marketplace offers", String(summary.marketplace_offers || 0), (summary.marketplaces || []).join(" · "), "globe", "violet") +
        kpi("Workers available", String((summary.workers || {}).available || 0) + "/" + ((summary.workers || {}).total || 0), "labour & trades pool", "user", "emerald") +
        kpi("Delivery services", String(summary.delivery_services || 0), (summary.commerce_types || []).map((t) => t.type).slice(0, 3).join(" · ") + "…", "truck", "") +
        "</div>";

      // fulfilment quote --------------------------------------------------
      html += '<div class="card glow"><div class="card-head"><h2>' + icon("zap") + 'Fulfilment options</h2><span class="xs muted">stock · supplier · dropship · marketplace · digital · labour · transport</span></div>' +
        '<form id="commerce-form"><div class="field"><label>Product or service</label><select id="cq-product" class="input">' +
        Object.keys(groups).sort().map((ct) => '<optgroup label="' + esc(CT_LABEL[ct] || ct) + '">' + groups[ct].map((p) => '<option value="' + p.id + '"' + (Number(p.id) === Number(state.sub.quoteProduct) ? " selected" : "") + ">" + esc(p.name) + " (" + esc(p.unit) + (p.sale_price ? " · RRP " + gbp2(p.sale_price) : "") + ")</option>").join("") + "</optgroup>").join("") +
        '</select></div><div class="field-row"><div class="field"><label>Quantity</label><input id="cq-qty" class="input" type="number" min="0.01" step="any" value="' + esc(state.sub.quoteQty) + '" inputmode="decimal"></div>' +
        '<div class="field"><label>Sales channel</label><select id="cq-channel" class="input">' + channels.map((c) => '<option value="' + c.id + '"' + (Number(c.id) === Number(state.sub.quoteChannel) ? " selected" : "") + ">" + esc(c.name) + (Number(c.fee_pct) > 0 ? " · " + (Number(c.fee_pct) * 100).toFixed(1) + "% fee" : "") + "</option>").join("") + '</select></div></div>' +
        '<div class="field"><label>Needed by (optional)</label><input id="cq-date" class="input" type="date" value="' + esc(state.sub.quoteReqBy || "") + '"></div>' +
        '<button class="btn sm block" type="submit">' + icon("spark") + "Compare fulfilment options</button></form>";

      if (side && side.options) {
        const rec = side.recommended;
        html += '<div class="mt-12"><div class="row wrap gap-6" style="justify-content:space-between"><div class="eyebrow" style="margin:0">' + icon("award") + "Best way to fulfil · " + esc(side.product.name) + " × " + num(side.qty) + " " + esc(side.product.unit) + (side.channel ? " on " + esc(side.channel.name) : "") + '</div><span class="pill cyan">' + side.eligible_count + " eligible option" + (side.eligible_count === 1 ? "" : "s") + "</span></div>";
        if (rec) {
          html += optionRow(rec, true);
          const adv = side.advice;
          if (adv) {
            const tone = adv.tone || "info";
            const color = tone === "ok" ? "#34d399" : tone === "warn" ? "#fbbf24" : tone === "violet" ? "#a78bfa" : "#22d3ee";
            const pctTxt = (v) => (Number(v) >= 0 ? "+" : "") + num(v, 1) + "%";
            html += '<div class="card tight mt-12" style="border-color:rgba(139,92,246,.3)">' +
              '<div class="row top" style="justify-content:space-between;gap:10px"><div class="grow">' +
              '<div class="eyebrow violet" style="margin-bottom:2px">' + icon("trend") + "Market intelligence · 30-day trend</div>" +
              '<div class="row wrap gap-6 mt-4"><b style="font-size:15px">' + esc(adv.label) + "</b>" +
              pill(pctTxt(adv.change_30d) + " 30d", Number(adv.change_30d) > 1 ? "warn" : Number(adv.change_30d) < -1 ? "ok" : "", false) +
              pill("Forecast " + pctTxt(adv.forecast_30d), "outline", false) +
              pill("Vol " + Math.round((adv.volatility || 0) * 100) + "%", "outline", false) + "</div>" +
              '<div class="xs muted mt-4">' + esc(adv.headline) + (adv.signal_note ? " · " + esc(adv.signal_note) : "") + "</div></div>" +
              '<div style="width:110px;flex:none">' + sparkline((adv.series || []).slice(-30), { color }) +
              '<div class="xs muted right">90d ' + pctTxt(adv.change_90d) + " · " + Math.round((adv.confidence || 0) * 100) + "% conf.</div></div></div>" +
              '<ul class="why mt-8">' + (adv.reasons || []).map((r) => "<li>" + esc(r) + "</li>").join("") + "</ul></div>";
          }
          const rest = side.options.filter((o) => o !== rec);
          if (rest.length) html += '<div class="section-title" style="margin-top:14px">All options compared</div>' + rest.map((o) => optionRow(o, false)).join("");
        } else html += empty("No eligible fulfilment option for this quantity — try a smaller quantity or another product.", "alert");
        html += "</div>";
      }
      html += '<p class="faint xs center mt-8">Sourced live from warehouse stock, supplier offers, dropship, marketplace listings (Amazon, eBay, Etsy…), instant digital delivery, the labour pool and delivery services — ranked on cost, speed, quality, risk and sustainability.</p></div>';

      // channels -----------------------------------------------------------
      html += '<div class="section-title"><span>Sales channels · ' + channels.length + '</span></div><div class="card tight"><div class="list">' +
        channels.map((c) => '<div class="list-item"><div class="avatar ' + (c.kind === "marketplace" ? "violet" : c.kind === "pos_local" || c.kind === "trade_counter" ? "amber" : "emerald") + '" style="width:32px;height:32px">' + icon(c.kind === "marketplace" ? "globe" : c.kind === "pos_local" || c.kind === "trade_counter" ? "tag" : "cart") + '</div><div class="li-main"><div class="li-title" style="font-size:12.5px">' + esc(c.name) + '</div><div class="li-sub">' + esc(c.description) + '</div></div><div class="li-end">' + pill(Number(c.fee_pct) > 0 ? (Number(c.fee_pct) * 100).toFixed(1) + "% fee" : "No fee", Number(c.fee_pct) > 0 ? "warn" : "ok", false) + "</div></div>").join("") + "</div></div>";

      // sales orders --------------------------------------------------------
      html += '<div class="section-title"><span>Sales orders · ' + orders.length + "</span></div>";
      html += orders.length ? orders.map((o) => '<div class="card tight mb-8 click" data-action="so-sheet" data-id="' + o.id + '" style="cursor:pointer"><div class="row top" style="justify-content:space-between;gap:8px"><div class="grow" style="min-width:0"><div class="row wrap gap-4"><b style="font-size:13.5px">' + esc(o.code) + "</b>" + soPill(o.status) + pill(o.channel_name || "—", "outline", false) + '</div><div class="xs muted mt-4">' + esc(o.customer_name) + " · " + o.item_count + " item(s) · " + timeAgo(o.created_at) + '</div></div><div class="right"><b class="tnum">' + gbp2(o.subtotal) + '</b><div class="xs muted">margin ' + gbp2(o.margin) + "</div></div></div></div>").join("") : '<div class="card">' + empty("No sales orders yet — create one from any channel.", "cart") + "</div>";
      // rentals & subscriptions ------------------------------------------------
      const rentals = d.rentals || [], subs = d.subs || [];
      const rPill = (r) => r.status === "active" ? pill("Active", "ok") : r.status === "pending_approval" ? pill("Pending approval", "warn") : pill("Returned", "info");
      const subPill = (s) => s.status === "active" ? pill("Active", "ok") : s.status === "paused" ? pill("Paused", "warn") : pill("Cancelled", "bad");
      html += '<div class="section-title"><span>Rentals &amp; subscriptions</span><span class="faint" style="text-transform:none;letter-spacing:0;font-weight:600">deposits, return dates and recurring deliveries</span></div>';
      html += '<div class="card tight mb-8"><div class="card-head"><h2>' + icon("tool") + "Rental agreements · " + rentals.length + "</h2></div>" +
        (rentals.length ? '<div class="list">' + rentals.map((r) => '<div class="list-item" style="align-items:flex-start"><div class="avatar ' + (r.status === "active" ? "emerald" : r.status === "pending_approval" ? "amber" : "") + '" style="width:32px;height:32px">' + icon("tool") + '</div><div class="li-main"><div class="row wrap gap-4"><span class="li-title" style="font-size:12.5px">' + esc(r.product_name) + "</span>" + rPill(r) + '</div><div class="li-sub">' + esc(r.code) + " · " + esc(r.customer_name) + " · " + num(r.qty) + " " + esc(r.rate_unit) + "(s) @ " + gbp2(r.rate) + " · back " + esc(fmtDate(r.return_date)) + " (" + dueIn(r.return_date) + ")</div>" +
        '<div class="xs muted mt-4">Deposit ' + gbp0(r.deposit) + " refundable" + (Number(r.late_fee) > 0 ? " · late fee " + gbp2(r.late_fee) : "") + " · " + esc(r.supplier_name || "") + "</div></div>" +
        (r.status === "active" ? '<button class="btn sm ghost" data-action="return-rental" data-id="' + r.id + '">' + icon("check") + "Mark returned</button>" : "") + "</div>").join("") + "</div>" : empty("No rental agreements", "tool")) + "</div>";
      html += '<div class="card tight mb-8"><div class="card-head"><h2>' + icon("refresh") + "Subscriptions · " + subs.length + "</h2></div>" +
        (subs.length ? '<div class="list">' + subs.map((s) => '<div class="list-item" style="align-items:flex-start"><div class="avatar ' + (s.status === "active" ? "emerald" : s.status === "paused" ? "amber" : "") + '" style="width:32px;height:32px">' + icon("refresh") + '</div><div class="li-main"><div class="row wrap gap-4"><span class="li-title" style="font-size:12.5px">' + esc(s.product_name) + "</span>" + subPill(s) + pill(titleCase(s.interval || "monthly"), "outline", false) + '</div><div class="li-sub">' + esc(s.code) + " · " + esc(s.customer_name) + " · " + num(s.qty) + " × " + esc(s.unit) + " per delivery · next " + esc(fmtDate(s.next_delivery)) + " (" + dueIn(s.next_delivery) + ") · " + num(s.deliveries) + " delivered</div></div>" +
        '<div class="row gap-4" style="flex:none;flex-wrap:wrap;justify-content:flex-end">' +
        (s.status === "active" ? '<button class="btn xs soft" data-action="sub-deliver" data-id="' + s.id + '">Deliver next</button><button class="btn xs ghost" data-action="sub-action" data-op="pause" data-id="' + s.id + '">Pause</button>' : "") +
        (s.status === "paused" ? '<button class="btn xs soft" data-action="sub-action" data-op="resume" data-id="' + s.id + '">Resume</button>' : "") +
        (s.status !== "cancelled" ? '<button class="btn xs ghost" data-action="sub-action" data-op="cancel" data-id="' + s.id + '">Cancel</button>' : "") +
        "</div></div>").join("") + "</div>" : empty("No subscriptions", "refresh")) + "</div>";
      html += '<p class="faint xs center mt-12">A sales order can mix physical goods, food, digital licences, labour, delivery, rental and subscription lines. Fulfilment picks the best source per line and raises purchase orders, shipments and bookings automatically.</p></div>';
      return html;
    }
  };

  /* ====================================================================== */
  /* LABOUR & SERVICES                                                      */
  /* ====================================================================== */
  function workerCard(w) {
    return '<div class="card tight" style="min-width:0">' +
      '<div class="row top" style="justify-content:space-between;gap:6px"><div class="row gap-8" style="min-width:0">' + avatar(w.name, w.available ? "emerald" : "amber") + '<div style="min-width:0"><b style="font-size:13.5px">' + esc(w.name) + '</b><div class="xs muted truncate">' + esc(w.trade) + " · " + esc(w.city) + "</div></div></div>" + (w.available ? pill("Available", "ok") : pill("Booked", "warn")) + "</div>" +
      '<div class="row wrap gap-6 mt-8"><span class="pill outline">★ ' + num(w.rating, 1) + '</span><span class="pill outline">' + Math.round(w.on_time_rate * 100) + '% on-time</span><span class="pill outline">' + num(w.completed_jobs) + ' jobs</span></div>' +
      '<div class="row" style="justify-content:space-between;align-items:flex-end;margin-top:10px"><div><div class="xs muted">Day rate</div><div class="cand-price" style="font-size:18px">' + gbp2(w.day_rate) + '</div></div><div class="row wrap gap-4" style="justify-content:flex-end">' + (w.certifications || []).slice(0, 3).map((c) => pill(c, "cyan", false)).join("") + "</div></div>" +
      ((w.skills || []).length ? '<div class="xs muted mt-8">Skills: ' + esc((w.skills || []).join(", ").replace(/-/g, " ")) + "</div>" : "") +
      '<div class="row mt-12">' + (w.available ? '<button class="btn sm block" data-action="book-worker" data-id="' + w.id + '">' + icon("user") + "Book " + esc(w.name.split(" ")[0]) + '</button>' : '<button class="btn sm ghost block" data-action="release-worker" data-id="' + w.id + '">' + icon("refresh") + "Release booking</button>") + "</div></div>";
  }

  Views.labour = {
    title: "Labour & services",
    async load() {
      const [workers, bookings] = await Promise.all([apiGet("/workers"), apiGet("/labour-bookings")]);
      mem.labour = { workers, bookings };
      if (!state.sub.labourTrade) state.sub.labourTrade = "all";
      return { workers, bookings };
    },
    render(d) {
      const workers = d.workers || [], bookings = d.bookings || [];
      const trades = Array.from(new Set(workers.map((w) => w.trade))).sort();
      const filt = state.sub.labourTrade || "all";
      const list = filt === "all" ? workers : workers.filter((w) => w.trade === filt);
      const available = workers.filter((w) => w.available).length;
      const avg = workers.length ? workers.reduce((a, w) => a + w.rating, 0) / workers.length : 0;
      let html = '<div class="view">' + head("Labour &amp; services", "Book vetted trades, cleaners, drivers and chefs — or sell labour as a product line on any channel.",
        '<button class="btn sm ghost" data-action="refresh">' + icon("refresh") + "Refresh</button>");
      html += '<div class="kpi-grid mb-12">' +
        kpi("Available now", available + "/" + workers.length, "booked workers are blocked from new jobs", "user", available ? "emerald" : "amber") +
        kpi("Trades", String(trades.length), trades.slice(0, 3).join(" · "), "tool", "violet") +
        kpi("Avg rating", num(avg, 2), "across the pool", "award", "amber") +
        kpi("Bookings", String(bookings.filter((b) => b.status === "confirmed").length), bookings.length + " recorded", "clock", "") +
        "</div>";
      html += '<div class="filter-scroll mb-12"><button class="filter-chip ' + (filt === "all" ? "active" : "") + '" data-action="labour-trade" data-trade="all">All trades</button>' +
        trades.map((t) => '<button class="filter-chip ' + (filt === t ? "active" : "") + '" data-action="labour-trade" data-trade="' + esc(t) + '">' + esc(t) + "</button>").join("") + "</div>";
      html += '<div class="grid grid-3">' + (list.length ? list.map(workerCard).join("") : '<div class="card">' + empty("No workers in this trade", "user") + "</div>") + "</div>";

      html += '<div class="section-title"><span>Bookings · ' + bookings.length + "</span></div>";
      html += bookings.length ? '<div class="card tight"><div class="list">' + bookings.map((b) => '<div class="list-item"><div class="avatar ' + (b.status === "confirmed" ? "amber" : "emerald") + '" style="width:32px;height:32px">' + icon("clock") + '</div><div class="li-main"><div class="row wrap gap-4"><span class="li-title" style="font-size:12.5px">' + esc(b.worker_name) + " · " + esc(b.trade) + "</span>" + sPill(b.status) + '</div><div class="li-sub">' + esc(b.task) + " · " + esc(fmtDate(b.booking_date)) + " · " + num(b.days) + ' day(s)</div></div><div class="li-end"><b class="tnum small">' + gbp0(b.total) + '</b><span class="xs muted">' + timeAgo(b.created_at) + "</span></div></div>").join("") + "</div></div>" : '<div class="card">' + empty("No bookings yet", "clock") + "</div>";
      html += '<p class="faint xs center mt-12">Workers carry skills and compliance cards (CSCS, JIB, Driving Licence, Food Hygiene…). Labour requirements in Procure match on skill and certification, and booked workers are automatically excluded.</p></div>';
      return html;
    }
  };
})();
