/* ASCM offline demo engine — all-commerce extension (channels, marketplaces, food/digital/labour/transport,
   fulfilment options, sales orders, worker bookings). Mirrors backend/ascm/commerce.py. */
(function () {
  "use strict";
  const U = window.DemoBackendUtil;
  const proto = window.DemoBackend.prototype;
  const CONNECTOR_MAP = { "Amazon (FBA)": 21, "Amazon Fresh": 22, "eBay": 23, "Etsy": 24 };
  const SHELF = (product, days) => product.shelf_life_days !== null && product.shelf_life_days !== undefined && days > Math.max(0, Number(product.shelf_life_days) - 1);

  function parseWorker(w) { return Object.assign({}, w, { skills: U.jl(w.skills, []), certifications: U.jl(w.certifications, []) }); }
  function snap_obj_for(opt) { const o = {}; ["id", "source", "title", "provider", "subtitle", "unit_price", "total_cost", "eta_days", "badges", "detail", "score", "score_components"].forEach((k) => { if (opt[k] !== undefined) o[k] = opt[k]; }); return o; }
  function todayStr() { return U.todayUTC().toISOString().slice(0, 10); }
  function plusDaysISO(n) { return U.addDaysISO(n); }
  function addDaysStr(days) { return plusDaysISO(days); }

  /* ---------------- extra candidate sources ---------------- */
  proto._connectorSupplier = function (marketplace) {
    const sid = CONNECTOR_MAP[marketplace] || null;
    const row = sid ? this.t("suppliers").find((s) => Number(s.id) === sid) : null;
    if (row) return Object.assign({}, row);
    return { id: sid, name: marketplace, category: "Marketplace connector", city: "Online", region: "", country: "UK", lat: null, lon: null, rating: 4.5, on_time_rate: 0.94, quality_score: 0.9, risk_score: 0.08, preferred: 0, banned: 0, lead_time_days: 1, delivery: 1, pickup: 0, certifications: [], sustainability: 0.42, monthly_capacity_units: 0 };
  };

  proto._extraBase = function (product, offer, supFull, source, sourceId, sourceName, lat, lon, qty, requiredBy, reason, meta) {
    const pub = this.publicSupplier(supFull); pub.rating = U.num(supFull.rating, 4.3);
    const landed = U.landedCost(offer, supFull, qty, requiredBy);
    const distance = (supFull.lat !== null && supFull.lat !== undefined) ? U.rnd(U.haversine(supFull.lat, supFull.lon, lat, lon), 1) : 30.0;
    return {
      offer_id: null, offer, supplier: pub, product, supplier_id: supFull.id !== undefined ? supFull.id : null, product_id: product.id,
      match_level: "EXACT", distance_km: distance, eta_days: landed.eta_days, quality_score: U.num(offer.quality_score, 0.9), landed,
      feasible: reason === null, excluded_reason: reason || null, source, source_id: sourceId, source_name: sourceName, meta: meta || {}
    };
  };

  proto._extraCandidates = function (product, qty, requiredBy, lat, lon, today) {
    const p = product, ct = p.commerce_type || "materials", extras = [];
    if (p.marketplace_ok) {
      for (const m of this.t("marketplace_offers").filter((x) => Number(x.product_id) === Number(p.id) && x.active)) {
        const sup = Object.assign({}, this._connectorSupplier(m.marketplace));
        const rating = U.num(m.rating, 4.4);
        Object.assign(sup, { rating, on_time_rate: U.num(m.delivery_days, 0) <= 1 ? 0.97 : 0.88, quality_score: Math.min(1, rating / 5), risk_score: U.rnd(Math.max(0.04, (5 - rating) * 0.06), 2), preferred: 0, sustainability: 0.42, lead_time_days: U.num(m.delivery_days, 0) });
        const offer = { id: null, supplier_id: sup.id, product_id: p.id, unit_price: U.num(m.price), stock_qty: U.num(m.stock_qty), min_order_qty: 1, lead_time_days: U.num(m.delivery_days), delivery_cost: U.num(m.shipping_cost), delivery_days: 0, tax_rate: 0, duty_rate: 0, insurance_rate: 0, handling_fee: 0, discount_pct: 0, discount_min_qty: 0, quality_score: Math.min(1, rating / 5), delivery_available: 1, valid_until: null, cold_chain: U.num(m.cold_chain) };
        let reason = null;
        if (p.cold_chain && !U.num(m.cold_chain)) reason = "Cold-chain capability required";
        else if (SHELF(p, U.num(m.delivery_days))) reason = "Shelf life (" + U.num(p.shelf_life_days) + "d) too short for a " + U.num(m.delivery_days) + "d delivery";
        else if (U.num(m.stock_qty) < qty) reason = "Insufficient marketplace stock (" + U.num(m.stock_qty) + " available)";
        const cand = this._extraBase(p, offer, sup, "marketplace", m.id, m.marketplace, lat, lon, qty, requiredBy, reason, Object.assign({}, m));
        extras.push(cand);
      }
    }
    if (ct === "labour") {
      const skill = p.service_skill, reqCerts = p.required_certs || [];
      for (const raw of this.t("workers")) {
        const wk = parseWorker(raw);
        if (skill && !(wk.skills || []).includes(skill)) continue;
        const rating = U.num(wk.rating, 4.5);
        const distance = U.rnd(U.haversine(wk.lat, wk.lon, lat, lon), 1);
        const travel = U.rnd(0.45 * distance * 2, 2);
        const sup = { id: null, name: wk.name, category: wk.trade, city: wk.city, region: "", rating, on_time_rate: U.num(wk.on_time_rate, 0.93), quality_score: Math.min(1, rating / 5), risk_score: U.rnd(Math.max(0.04, (5 - rating) * 0.06), 2), preferred: 0, banned: 0, sustainability: 0.55, lead_time_days: 1, delivery: 1, pickup: 0, lat: wk.lat, lon: wk.lon, monthly_capacity_units: Math.round(30 * U.num(wk.radius_km, 40) / 40) };
        const offer = { id: null, supplier_id: null, product_id: p.id, unit_price: U.num(wk.day_rate), stock_qty: 60, min_order_qty: 1, lead_time_days: 1, delivery_cost: travel, delivery_days: 0, tax_rate: 0.2, duty_rate: 0, insurance_rate: 0, handling_fee: 0, discount_pct: 0, discount_min_qty: 0, quality_score: Math.min(1, rating / 5), delivery_available: 1, valid_until: null, cold_chain: 0 };
        const missing = (reqCerts || []).filter((c) => !(wk.certifications || []).includes(c));
        let reason = null;
        if (!wk.available) reason = "Worker currently booked";
        else if (missing.length) reason = "Missing certification: " + missing.join(", ");
        const cand = this._extraBase(p, offer, sup, "worker", wk.id, wk.name, lat, lon, qty, requiredBy, reason, wk);
        cand.supplier.id = null;
        extras.push(cand);
      }
    }
    if (ct === "transport") {
      const dtype = (U.jl(p.spec, {}) || {}).delivery_type;
      for (const ds of this.t("delivery_services").filter((d) => d.available)) {
        if (dtype && ds.service_type !== dtype) continue;
        if (p.cold_chain && !ds.cold_chain) continue;
        const distance = 15.0;
        const unitCost = U.rnd(U.num(ds.base_cost) + U.num(ds.per_km) * distance, 2);
        const sup = { id: null, name: ds.carrier, category: "Delivery service", city: "Local", region: "", rating: 4.5, on_time_rate: 0.94, quality_score: 0.9, risk_score: 0.08, preferred: 1, banned: 0, sustainability: 0.55, lead_time_days: U.num(ds.speed_days), delivery: 1, pickup: 0, lat: null, lon: null };
        const offer = { id: null, supplier_id: null, product_id: p.id, unit_price: unitCost, stock_qty: 999, min_order_qty: 1, lead_time_days: U.num(ds.speed_days), delivery_cost: 0, delivery_days: 0, tax_rate: 0.2, duty_rate: 0, insurance_rate: 0, handling_fee: 0, discount_pct: 0, discount_min_qty: 0, quality_score: 0.9, delivery_available: 1, valid_until: null, cold_chain: U.num(ds.cold_chain) };
        extras.push(this._extraBase(p, offer, sup, "delivery", ds.id, ds.name, lat, lon, qty, requiredBy, null, Object.assign({}, ds)));
      }
    }
    return extras;
  };

  /* ---------------- reference data ---------------- */
  proto.listChannels = function () { return this.t("channels").slice().sort((a, b) => a.id - b.id); };
  proto.listMarketplaceOffers = function (productId) {
    const out = this.t("marketplace_offers").filter((m) => productId === null || productId === undefined || Number(m.product_id) === Number(productId)).map((m) => { const p = this.product(m.product_id) || {}; return Object.assign({}, m, { product_name: p.name, unit: p.unit, commerce_type: p.commerce_type, product_cold_chain: p.cold_chain }); });
    return productId ? out.filter((m) => m.active).sort((a, b) => a.delivery_days - b.delivery_days || a.price - b.price) : out.sort((a, b) => a.product_id - b.product_id || a.price - b.price);
  };
  proto.listWorkers = function () { return this.t("workers").map(parseWorker).sort((a, b) => (b.available - a.available) || (b.rating - a.rating) || String(a.name).localeCompare(String(b.name))); };
  proto.listDeliveryServices = function () { return this.t("delivery_services").slice().sort((a, b) => String(a.service_type).localeCompare(String(b.service_type)) || a.base_cost - b.base_cost); };
  proto.listLabourBookings = function () {
    return this.t("labour_bookings").slice().sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)) || b.id - a.id).map((b) => { const w = this.t("workers").find((x) => Number(x.id) === Number(b.worker_id)) || {}; return Object.assign({}, b, { worker_name: w.name, trade: w.trade, city: w.city }); });
  };
  proto.commerceSummary = function () {
    const byType = {}; this.t("products").forEach((p) => { const ct = p.commerce_type || "materials"; byType[ct] = (byType[ct] || 0) + 1; });
    const mps = Array.from(new Set(this.t("marketplace_offers").map((m) => m.marketplace))).sort();
    const workers = this.t("workers"), so = this.t("sales_orders");
    return {
      commerce_types: Object.keys(byType).sort().map((k) => ({ type: k, count: byType[k] })),
      channels: this.listChannels(),
      marketplace_offers: this.t("marketplace_offers").filter((m) => m.active).length,
      marketplaces: mps,
      workers: { total: workers.length, available: workers.filter((w) => w.available).length },
      delivery_services: this.t("delivery_services").filter((d) => d.available).length,
      sales_orders: { total: so.length, open: so.filter((o) => ["sourcing", "in_progress"].includes(o.status)).length },
      bookings: this.t("labour_bookings").length,
      rental_agreements: { total: this.t("rental_agreements").length, active: this.t("rental_agreements").filter((r) => r.status === "active").length },
      subscriptions: { total: this.t("subscriptions").length, active: this.t("subscriptions").filter((s) => s.status === "active").length },
      contracts: { total: this.t("contracts").length, active: this.t("contracts").filter((c) => c.status === "active" && String(c.end_date) >= new Date().toISOString().slice(0, 10)).length },
      returns: { total: this.t("returns").length },
      recommerce: { listings: this.t("recommerce_listings").length, surplus_items: this.surplusOpportunities().length, quarantine_open: this.t("stock_quarantine").filter((x) => x.status === "quarantined").length },
      price_alerts_open: (this.t("price_alerts") || []).filter((a) => a.status === "open").length,
      supplier_applications: (this.t("supplier_applications") || []).length
    };
  };

  /* ---------------- fulfilment options ---------------- */
  proto._deliveryFor = function (product, channel) {
    const ct = product.commerce_type || "materials", all = this.t("delivery_services").filter((d) => d.available);
    if (channel && ["pos_local", "trade_counter"].includes(channel.kind)) return [];
    if (product.instant || ct === "digital") return all.filter((d) => d.service_type === "digital");
    if (product.cold_chain || ct === "food") return all.filter((d) => d.cold_chain && ["cold_chain", "food"].includes(d.service_type));
    if (ct === "labour") return all.filter((d) => d.service_type === "labour_visit");
    return all.filter((d) => ["parcel", "same_day", "pallet", "freight"].includes(d.service_type));
  };

  proto.fulfilmentOptions = function (productId, qty, channelId, requiredBy, lat, lon) {
    const product = this.product(productId);
    if (!product) throw new Error("Unknown product");
    qty = Number(qty === undefined || qty === null || qty === "" ? 1 : qty);
    if (!(qty > 0)) throw new Error("qty must be greater than zero");
    const channel = channelId ? this.t("channels").find((c) => Number(c.id) === Number(channelId)) || null : null;
    const ct = product.commerce_type || "materials";
    lat = lat !== null && lat !== undefined && lat !== "" ? Number(lat) : 53.4808;
    lon = lon !== null && lon !== undefined && lon !== "" ? Number(lon) : -2.2426;
    const today = U.todayUTC();
    const due = U.parseDate(requiredBy);
    const daysAvail = due ? Math.round((due - today) / 86400000) : null;
    const options = [];
    const add = (o) => { if (o.eligible === undefined) o.eligible = true; if (o.excluded_reason === undefined) o.excluded_reason = null; options.push(o); };

    if (!["labour", "transport", "rental", "subscription"].includes(ct) && !product.instant) {
      const pickup = !!(channel && ["pos_local", "trade_counter"].includes(channel.kind));
      for (const i of this.t("inventory").filter((x) => Number(x.product_id) === Number(product.id))) {
        const available = U.num(i.on_hand) - U.num(i.reserved);
        const eligible = available >= qty;
        const reason = eligible ? null : "Insufficient stock (" + U.num(available) + " available)";
        const dsList = eligible ? this._deliveryFor(product, channel) : [];
        let delCost = 0, eta = 0, delName = pickup ? "Customer collection" : "Local delivery", co2 = 0;
        if (!pickup && dsList.length) {
          const dist = 15.0;
          const ds = dsList.slice().sort((a, b) => (U.num(a.base_cost) + U.num(a.per_km) * dist) - (U.num(b.base_cost) + U.num(b.per_km) * dist))[0];
          delCost = U.rnd(U.num(ds.base_cost) + U.num(ds.per_km) * dist, 2); eta = U.num(ds.speed_days); delName = ds.name;
          co2 = product.instant || ds.service_type === "digital" ? 0 : U.rnd(0.55 * dist, 2);
        }
        const cogs = U.rnd(qty * U.num(i.unit_cost), 2);
        const fees = product.instant ? 0 : U.rnd(Math.max(2.5, cogs * 0.02), 2);
        const total = U.rnd(cogs + fees + delCost, 2);
        add({ id: "stock-" + i.id, source: "stock", title: "Ship from " + i.warehouse, provider: i.warehouse, subtitle: delName, unit_price: U.rnd(total / qty, 2), goods_cost: cogs, delivery_cost: delCost, fees, total_cost: total, eta_days: eta, eligible, excluded_reason: reason, rating: 4.6, risk: 0.04, sustainability: 0.6, co2_kg: co2, badges: ["In stock"].concat(pickup ? ["Collection"] : [delName]), detail: { warehouse: i.warehouse, inventory_id: i.id, delivery_service: delName, stock_available: U.rnd(available, 2) } });
      }
    }

    const cands = this.candidateSet(product, qty, requiredBy || null, lat, lon, 0, false, null);
    const supC = cands.filter((c) => c.source === "supplier").slice().sort((a, b) => (a.excluded_reason ? 1 : 0) - (b.excluded_reason ? 1 : 0) || a.landed.total - b.landed.total);
    const contract = this._contractFor(product.id, qty);
    if (contract) {
      const csup = this.supplierRow(contract.supplier_id) || {};
      const coff = this._contractOffer(contract, product);
      const clanded = U.landedCost(coff, csup, qty, null);
      add({
        id: "contract-" + contract.id, source: "contract", title: "Call off from " + contract.code,
        provider: contract.supplier_name || csup.name || "Supplier",
        subtitle: "Framework price £" + U.num(contract.unit_price).toFixed(2) + "/" + product.unit + " locked · " + U.num(contract.remaining) + " " + product.unit + " remaining · ends " + contract.end_date,
        unit_price: U.rnd(clanded.landed_unit, 2), goods_cost: clanded.goods, delivery_cost: clanded.delivery,
        fees: U.rnd(clanded.total - clanded.goods - clanded.delivery, 2), total_cost: clanded.total, eta_days: clanded.eta_days,
        eligible: true, excluded_reason: null, rating: U.num(csup.rating, 4.4), risk: U.rnd(U.num(csup.risk_score, 0.1) * 0.75, 2),
        sustainability: U.num(csup.sustainability, 0.5), co2_kg: 0.66, badges: ["Contract", "Price locked"],
        detail: { contract_id: contract.id, code: contract.code, supplier_id: contract.supplier_id, unit_price: U.num(contract.unit_price), remaining: contract.remaining, end_date: contract.end_date, landed: clanded, eta_days: clanded.eta_days }
      });
    }
    const rentalSpec = ct === "rental" ? (U.jl(product.spec, {}) || {}) : {};
    const subSpec = ct === "subscription" ? (U.jl(product.spec, {}) || {}) : {};
    const addDaysFrom = (iso, n) => { const d = new Date(iso + "T00:00:00Z"); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); };
    for (const c of supC.slice(0, 3)) {
      const landed = c.landed, eligible = !c.excluded_reason;
      const baseOpt = { unit_price: U.rnd(landed.landed_unit, 2), goods_cost: landed.goods, delivery_cost: landed.delivery, fees: U.rnd(landed.total - landed.goods - landed.delivery, 2), total_cost: landed.total, eta_days: c.eta_days, eligible, excluded_reason: c.excluded_reason || null, rating: U.num(c.supplier.rating, 4.3), risk: U.num(c.supplier.risk_score, 0.1), sustainability: U.num(c.supplier.sustainability, 0.5), co2_kg: U.co2(c.distance_km || 15, "Van") };
      if (ct === "rental") {
        const rateUnit = rentalSpec.hire_unit || product.unit;
        const deposit = U.num(rentalSpec.deposit), lateFee = U.num(rentalSpec.late_fee_per_day);
        const startIso = addDaysStr(1);
        const days = Math.max(1, Math.round(qty)) * (rateUnit === "day" ? 1 : 7);
        const retIso = addDaysFrom(startIso, days);
        add(Object.assign({ id: "rental-" + c.offer_id, source: "rental", title: "Hire from " + c.supplier.name, provider: c.supplier.name, subtitle: qty + " " + rateUnit + "(s) · deposit £" + deposit.toFixed(0) + " refundable · late fee £" + lateFee.toFixed(0) + "/" + rateUnit + " · due back " + retIso, badges: ["Rental", "Refundable deposit"].concat(c.offer.cold_chain ? ["Cold chain"] : []), detail: { supplier_id: c.supplier_id, offer_id: c.offer_id, landed, eta_days: c.eta_days, match: c.match_level, period_units: qty, rate_unit: rateUnit, deposit, late_fee_per_day: lateFee, start_date: startIso, return_date: retIso } }, baseOpt));
        continue;
      }
      if (ct === "subscription") {
        const interval = subSpec.interval || "monthly";
        const ivTitle = String(interval).charAt(0).toUpperCase() + String(interval).slice(1);
        add(Object.assign({ id: "sub-" + c.offer_id, source: "subscription", title: "Subscribe via " + c.supplier.name, provider: c.supplier.name, subtitle: ivTitle + " delivery · " + qty + " × " + product.unit + " per delivery · £" + landed.total.toFixed(2) + " per delivery", badges: ["Subscription", ivTitle], detail: { supplier_id: c.supplier_id, offer_id: c.offer_id, landed, eta_days: c.eta_days, match: c.match_level, interval, qty_per_delivery: qty } }, baseOpt));
        continue;
      }
      add(Object.assign({ id: "supplier-" + c.offer_id, source: "supplier", title: "Order from " + c.supplier.name, provider: c.supplier.name, subtitle: "Purchase order · ETA " + c.eta_days + "d", badges: ["Supplier"].concat(c.offer.cold_chain ? ["Cold chain"] : []), detail: { supplier_id: c.supplier_id, offer_id: c.offer_id, landed, eta_days: c.eta_days, match: c.match_level } }, baseOpt));
      if (eligible && ["retail", "materials", "food"].includes(ct) && !product.instant) {
        if (product.cold_chain && !c.offer.cold_chain) continue;
        const dsFee = 3.5;
        add({ id: "dropship-" + c.offer_id, source: "dropship", title: "Dropship direct from " + c.supplier.name, provider: c.supplier.name, subtitle: "Supplier ships straight to the customer", unit_price: U.rnd((landed.total + dsFee) / qty, 2), goods_cost: landed.goods, delivery_cost: U.rnd(landed.delivery + dsFee, 2), fees: U.rnd(landed.total - landed.goods - landed.delivery, 2), total_cost: U.rnd(landed.total + dsFee, 2), eta_days: c.eta_days + 1, eligible: true, excluded_reason: null, rating: U.num(c.supplier.rating, 4.3), risk: U.rnd(Math.min(1, U.num(c.supplier.risk_score, 0.1) + 0.04), 2), sustainability: U.num(c.supplier.sustainability, 0.5), co2_kg: U.co2(c.distance_km || 15, "Van"), badges: ["Dropship"], detail: { supplier_id: c.supplier_id, offer_id: c.offer_id, dropship_fee: dsFee } });
      }
    }
    for (const c of cands.filter((x) => x.source === "marketplace")) {
      const m = c.meta || {}; const price = U.num(m.price !== undefined ? m.price : c.offer.unit_price), shipping = U.num(m.shipping_cost);
      const total = U.rnd(price * qty + shipping, 2), rating = U.num(m.rating, 4.4);
      add({ id: "market-" + c.source_id, source: "marketplace", title: "Buy from " + m.marketplace + " — " + m.seller, provider: m.marketplace, subtitle: (m.title || product.name) + " · " + U.num(m.delivery_days) + "d delivery", unit_price: U.rnd(total / qty, 2), goods_cost: U.rnd(price * qty, 2), delivery_cost: shipping, fees: 0, total_cost: total, eta_days: U.num(m.delivery_days), eligible: !c.excluded_reason, excluded_reason: c.excluded_reason || null, rating, risk: U.rnd(Math.max(0.04, (5 - rating) * 0.06), 2), sustainability: 0.42, co2_kg: product.instant ? 0 : 0.66, badges: ["Marketplace"].concat(m.fast ? ["Fast"] : []).concat(m.cold_chain ? ["Cold chain"] : []), detail: { marketplace: m.marketplace, seller: m.seller, marketplace_offer_id: c.source_id, rating: m.rating, reviews: m.reviews, supplier_id: c.supplier_id } });
    }
    if (product.instant || ct === "digital") {
      const dig = supC.filter((c) => !c.excluded_reason).slice(0, 1);
      for (const c of dig) {
        const total = U.rnd(c.landed.total, 2);
        add({ id: "digital-" + c.offer_id, source: "digital", title: "Instant digital delivery", provider: c.supplier.name, subtitle: "Licence / download delivered immediately — no shipping", unit_price: U.rnd(total / qty, 2), goods_cost: c.landed.goods, delivery_cost: 0, fees: U.rnd(total - c.landed.goods, 2), total_cost: total, eta_days: 0, eligible: true, excluded_reason: null, rating: U.num(c.supplier.rating, 4.6), risk: 0.03, sustainability: 0.8, co2_kg: 0, badges: ["Digital", "Instant"], detail: { supplier_id: c.supplier_id, offer_id: c.offer_id, licence: true } });
      }
    }
    for (const c of cands.filter((x) => x.source === "worker")) {
      const w = c.meta || {}; const landed = c.landed, rating = U.num(w.rating, 4.5);
      add({ id: "labour-" + c.source_id, source: "labour", title: w.name + " — " + w.trade, provider: w.name, subtitle: "★ " + rating.toFixed(1) + " · " + U.num(w.completed_jobs) + " jobs · " + w.city + " · £" + U.num(w.day_rate).toFixed(2) + "/day", unit_price: U.rnd(landed.landed_unit, 2), goods_cost: landed.goods, delivery_cost: landed.delivery, fees: U.rnd(landed.total - landed.goods - landed.delivery, 2), total_cost: landed.total, eta_days: c.eta_days, eligible: !c.excluded_reason, excluded_reason: c.excluded_reason || null, rating, risk: U.rnd(Math.max(0.05, (5 - rating) * 0.06), 2), sustainability: 0.55, co2_kg: U.rnd(0.55 * (c.distance_km || 0), 1), badges: ["Labour"].concat((w.certifications || []).slice(0, 2)), detail: { worker_id: c.source_id, skills: w.skills || [], certifications: w.certifications || [], day_rate: w.day_rate, trade: w.trade } });
    }
    for (const c of cands.filter((x) => x.source === "delivery")) {
      const ds = c.meta || {}; const landed = c.landed;
      add({ id: "transport-" + c.source_id, source: "transport", title: ds.name || "Delivery service", provider: ds.carrier || ds.name, subtitle: String(ds.service_type || "").replace(/_/g, " ").replace(/\b\w/g, (m) => m.toUpperCase()) + " · ETA " + c.eta_days + "d · up to " + U.num(ds.capacity_kg) + " kg", unit_price: U.rnd(landed.landed_unit, 2), goods_cost: landed.goods, delivery_cost: 0, fees: U.rnd(landed.total - landed.goods, 2), total_cost: landed.total, eta_days: c.eta_days, eligible: !c.excluded_reason, excluded_reason: c.excluded_reason || null, rating: 4.5, risk: 0.1, sustainability: 0.55, co2_kg: U.rnd(U.num(ds.co2_per_km, 0.3) * 15, 1), badges: ["Delivery service"].concat(ds.cold_chain ? ["Cold chain"] : []), detail: { delivery_service_id: c.source_id, carrier: ds.carrier, service_type: ds.service_type } });
    }

    // scoring
    const FW = { cost: 0.45, speed: 0.20, quality: 0.20, risk: 0.10, sustainability: 0.05 };
    const eligibleOpts = options.filter((o) => o.eligible), ineligible = options.filter((o) => !o.eligible);
    if (eligibleOpts.length) {
      const costs = eligibleOpts.filter((o) => o.total_cost > 0).map((o) => o.total_cost);
      const minCost = costs.length ? Math.min(...costs) : 1.0;
      const minEta = Math.min(...eligibleOpts.map((o) => U.num(o.eta_days)));
      for (const o of eligibleOpts) {
        const cost = U.num(o.total_cost);
        const costS = cost > 0 ? minCost / cost : 1.0;
        const eta = U.num(o.eta_days);
        let speed;
        if (daysAvail !== null && daysAvail !== undefined) speed = eta <= daysAvail ? 1.0 : Math.max(0, 1 - (eta - daysAvail) / Math.max(daysAvail, 1));
        else speed = (minEta + 1) / (eta + 1);
        const comp = { cost: costS, speed, quality: U.num(o.rating, 4.3) / 5, risk: Math.max(0, 1 - U.num(o.risk, 0.1)), sustainability: U.num(o.sustainability, 0.5) };
        o.score_components = {}; Object.keys(comp).forEach((k) => { o.score_components[k] = U.rnd(comp[k], 4); });
        let sc = 0; Object.keys(FW).forEach((k) => { sc += FW[k] * comp[k]; });
        o.score = U.rnd(sc, 4);
      }
      eligibleOpts.sort((a, b) => b.score - a.score);
    }
    const scored = eligibleOpts.concat(ineligible);
    const rec = eligibleOpts[0] || null;
    if (rec) rec.recommended = true;
    let advice = null;
    try { advice = this.priceAdvice(product.id, qty, requiredBy); } catch (e) { advice = null; }
    return { product, qty, channel, required_by: requiredBy || null, generated_at: U.nowISO(), days_available: daysAvail, options: scored, eligible_count: eligibleOpts.length, recommended: rec, channel_fee_pct: channel ? U.num(channel.fee_pct) : null, advice };
  };

  /* ---------------- sales orders ---------------- */
  proto._nextSo = function () {
    const year = new Date().getFullYear(); let mx = 0;
    this.t("sales_orders").forEach((o) => { const m = String(o.code || "").match(new RegExp("^SO-" + year + "-(\\d+)$")); if (m) mx = Math.max(mx, Number(m[1])); });
    return "SO-" + year + "-" + String(mx + 1).padStart(4, "0");
  };

  proto._soItemView = function (it) {
    const p = this.product(it.product_id) || {};
    const opt = U.jl(it.option, {});
    const margin = it.cost !== null && it.cost !== undefined ? U.rnd(U.num(it.unit_price) * U.num(it.qty) - U.num(it.cost), 2) : null;
    return Object.assign({}, it, { product_name: p.name, unit: p.unit, commerce_type: p.commerce_type || "materials", option: opt, margin });
  };

  proto.salesOrderDetail = function (orderId) {
    const o = this.t("sales_orders").find((x) => Number(x.id) === Number(orderId));
    if (!o) return null;
    const ch = this.t("channels").find((c) => Number(c.id) === Number(o.channel_id)) || {};
    const items = this.t("sales_order_items").filter((i) => Number(i.sales_order_id) === Number(o.id)).sort((a, b) => a.id - b.id).map((raw) => {
      const p = this.product(raw.product_id) || {};
      const it = this._soItemView(raw);
      if (raw.status === "sourcing") {
        if (!it.option || !Object.keys(it.option).length) {
          try {
            const fo = this.fulfilmentOptions(p.id, U.num(raw.qty), ch.id);
            const rec = fo.recommended;
            if (rec) { const snap = {}; ["id", "source", "title", "provider", "subtitle", "total_cost", "eta_days", "badges", "score", "detail"].forEach((k) => { if (rec[k] !== undefined) snap[k] = rec[k]; }); it.option = snap; raw.option = JSON.stringify(snap); }
          } catch (e) {}
        }
        it.preview = it.option && Object.keys(it.option).length ? it.option : null;
      }
      return it;
    });
    return Object.assign({}, o, { plan: U.jl(o.plan, {}), channel_name: ch.name, channel_kind: ch.kind, fee_pct: ch.fee_pct, items, item_count: items.length });
  };

  proto.listSalesOrders = function () {
    return this.t("sales_orders").map((so) => {
      const ch = this.t("channels").find((c) => Number(c.id) === Number(so.channel_id)) || {};
      const count = this.t("sales_order_items").filter((i) => Number(i.sales_order_id) === Number(so.id)).length;
      return Object.assign({}, so, { channel_name: ch.name, channel_kind: ch.kind, fee_pct: ch.fee_pct, item_count: count });
    }).sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)) || b.id - a.id);
  };

  proto.createSalesOrder = function (body) {
    const channel = body.channel_id ? this.t("channels").find((c) => Number(c.id) === Number(body.channel_id)) : null;
    if (!channel) throw new Error("A valid channel_id is required");
    const itemsIn = body.items || [];
    if (!itemsIn.length) throw new Error("At least one item is required");
    const customer = String(body.customer_name || "Walk-in customer").trim() || "Walk-in customer";
    const ctype = body.customer_type || "consumer";
    const priority = body.priority || "medium";
    const prepared = []; let subtotal = 0;
    for (const it of itemsIn) {
      const product = this.product(it.product_id);
      if (!product) throw new Error("Unknown product " + it.product_id);
      const qty = Number(it.qty);
      if (!(qty > 0)) throw new Error("Each item needs a qty greater than zero");
      let unit = it.unit_price;
      if (unit === null || unit === undefined || unit === "") unit = product.sale_price;
      if (unit === null || unit === undefined || unit === "" || !(Number(unit) > 0)) throw new Error("A unit price is required for " + product.name);
      unit = U.rnd(Number(unit), 2);
      subtotal += unit * qty;
      prepared.push({ product, qty, unit, reqBy: it.required_by || body.required_by || null });
    }
    const feePct = U.num(channel.fee_pct);
    subtotal = U.rnd(subtotal, 2); const fee = U.rnd(subtotal * feePct, 2);
    const code = this._nextSo();
    const soId = this.nextId("sales_orders");
    this.t("sales_orders").push({ id: soId, code, channel_id: channel.id, customer_name: customer, customer_type: ctype, status: "sourcing", priority, subtotal, channel_fee: fee, total_cost: 0, margin: U.rnd(subtotal - fee, 2), note: String(body.note || "").trim() || null, plan: "{}", created_at: U.nowISO(), fulfilled_at: null });
    for (const prep of prepared) {
      let rec = null;
      try { const fo = this.fulfilmentOptions(prep.product.id, prep.qty, channel.id, prep.reqBy); rec = fo.recommended; } catch (e) { rec = null; }
      const snap = {};
      if (rec) ["id", "source", "title", "provider", "subtitle", "unit_price", "total_cost", "eta_days", "badges", "detail", "score"].forEach((k) => { if (rec[k] !== undefined) snap[k] = rec[k]; });
      this.t("sales_order_items").push({ id: this.nextId("sales_order_items"), sales_order_id: soId, product_id: prep.product.id, qty: prep.qty, unit_price: prep.unit, status: "sourcing", option_source: rec ? rec.source : null, option_title: rec ? rec.title : null, cost: rec ? rec.total_cost : null, option: JSON.stringify(snap), ref: null, created_at: U.nowISO() });
    }
    this.event("SalesOrderCreated", "sales_order", soId, code + " created on " + channel.name + " for " + customer + " — " + prepared.length + " item(s), " + U.gbp(subtotal) + ".", "info");
    this.audit("sales", "sales_order.create", "sales_order", soId, code);
    return this.salesOrderDetail(soId);
  };

  proto._createSalesShipment = function (so, product, opt, mode, origin, carrier, etaDays, digital, etaOverride, qty) {
    const eta = etaOverride || addDaysStr(U.num(etaDays));
    const distance = digital ? 0 : 14.0;
    const weight = digital ? 0 : Math.max(0.5, U.rnd(U.num(qty || 1) * 3, 1));
    const co2 = digital ? 0 : U.rnd(distance * (mode === "Pallet freight" ? 0.95 : 0.55), 2);
    const tracking = (digital ? "DIG-" : "SO-") + String(so.id).padStart(4, "0") + "-" + (100 + Math.floor(Math.random() * 900));
    const id = this.nextId("shipments");
    this.t("shipments").push({ id, tracking_no: tracking, order_id: null, supplier_id: null, project_id: null, carrier, mode, origin, destination: so.customer_name, status: digital ? "delivered" : "scheduled", distance_km: distance, weight_kg: weight, cost: U.rnd(U.num(opt.delivery_cost)), co2_kg: co2, progress: digital ? 1 : 0, eta, delay_reason: null, created_at: U.nowISO() });
    return this.t("shipments").find((s) => s.id === id);
  };

  proto._executeFulfilment = function (so, it, product, channel, opt) {
    const now = U.nowISO(); const source = opt.source; const detail = opt.detail || {};
    const qty = U.num(it.qty); let cost = U.rnd(U.num(opt.total_cost));
    const snapObj = {}; ["id", "source", "title", "provider", "subtitle", "unit_price", "total_cost", "eta_days", "badges", "detail", "score", "score_components"].forEach((k) => { if (opt[k] !== undefined) snapObj[k] = opt[k]; });
    const snap = JSON.stringify(snapObj);
    let ref = "", status = "fulfilled", etaDate = null;
    if (source === "stock") {
      const inv = this.t("inventory").filter((i) => Number(i.product_id) === Number(product.id) && (U.num(i.on_hand) - U.num(i.reserved)) >= qty).sort((a, b) => (String(b.warehouse).startsWith("Central") || String(b.warehouse).startsWith("Shop") ? 1 : 0) - (String(a.warehouse).startsWith("Central") || String(a.warehouse).startsWith("Shop") ? 1 : 0) || a.id - b.id)[0];
      if (!inv) return { item_id: it.id, ok: false, message: "Stock no longer available — re-quote and try again", cost: 0, status: "sourcing" };
      inv.on_hand = U.num(inv.on_hand) - qty; inv.updated_at = now;
      this.t("stock_movements").push({ id: this.nextId("stock_movements"), inventory_id: inv.id, type: "out", qty, reference: so.code, reason: "Sales order " + so.code + " (" + (channel.name || "") + ")", created_at: now });
      const pickup = ["pos_local", "trade_counter"].includes(channel.kind);
      if (pickup) { status = "fulfilled"; ref = "Collected in store"; }
      else {
        const mode = qty >= 8 ? "Pallet freight" : "Van";
        const ship = this._createSalesShipment(so, product, opt, mode, inv.warehouse, String(inv.warehouse).split("—")[0].trim() + " van", U.num(opt.eta_days), false, null, qty);
        status = "scheduled"; ref = ship.tracking_no; etaDate = ship.eta;
      }
      cost = U.rnd(U.num(opt.total_cost));
    } else if (source === "contract") {
      const crow = this.t("contracts").find((c) => Number(c.id) === Number(detail.contract_id));
      if (!crow) return { item_id: it.id, ok: false, message: "Contract not found", cost: 0, status: "sourcing" };
      const s0 = this.supplierRow(crow.supplier_id) || {}, p0 = this.product(crow.product_id) || {};
      const contract = this._contractView(Object.assign({}, crow, { supplier_name: s0.name, product_name: p0.name, unit: p0.unit }));
      if (contract.effective_status !== "active") return { item_id: it.id, ok: false, message: "Contract is " + contract.effective_status, cost: 0, status: "sourcing" };
      if (qty > contract.remaining + 1e-9) return { item_id: it.id, ok: false, message: "Only " + contract.remaining + " remaining on " + crow.code, cost: 0, status: "sourcing" };
      const sup = this.supplierRow(crow.supplier_id), offer = this._contractOffer(contract, product);
      const landed = U.landedCost(offer, sup, qty, null), total = U.rnd(landed.total, 2);
      const breakdown = Object.assign({}, landed, { total, source: "contract", contract: crow.code });
      const pol = U.evaluatePolicy(total, sup, "EXACT", this.policyMap(), this.todaySpend());
      if (pol.decision === "BLOCKED") return { item_id: it.id, ok: false, message: "Blocked by policy: " + pol.reasons.join("; "), cost: 0, status: "sourcing" };
      const po = this.nextPo(), ste = pol.decision === "AUTO_APPROVED" ? "approved" : "pending_approval", etaIso = addDaysStr(2);
      const orderId = this.nextId("orders");
      this.t("orders").push({ id: orderId, po_number: po, rfq_id: null, bid_id: null, requirement_id: null, project_id: null, supplier_id: crow.supplier_id, product_id: product.id, qty, unit_price: crow.unit_price, landed_cost: total, landed_breakdown: JSON.stringify(breakdown), match_level: "EXACT", status: ste, approval_required: ste === "pending_approval" ? 1 : 0, approved_by: ste === "approved" ? "policy: auto-approved" : null, created_at: now, eta: etaIso, received_at: null, contract_id: crow.id, notes: "Call-off against " + crow.code + " from " + so.code + " — " + qty + " " + product.unit + " at locked £" + U.num(crow.unit_price).toFixed(2) + "." });
      const newCalled = U.rnd(U.num(crow.called_off_qty) + qty, 2), newStatus = newCalled >= U.num(crow.committed_qty) - 1e-9 ? "exhausted" : "active";
      crow.called_off_qty = newCalled; crow.status = newStatus;
      if (ste === "approved") {
        const mode = qty >= 8 ? "Pallet freight" : "Van";
        const ship = this._createSalesShipment(so, product, opt, mode, sup.city, String(sup.name).split(" ")[0] + " Fleet", 2, false, etaIso, qty);
        status = "ordered"; ref = crow.code + " · " + po + " · " + ship.tracking_no;
      } else {
        this.t("approvals").push({ id: this.nextId("approvals"), order_id: orderId, reason: pol.reasons.join("; "), status: "pending", requested_by: "Contract agent", decided_by: null, decided_at: null, notes: null, created_at: now });
        status = "awaiting_approval"; ref = crow.code + " · " + po;
      }
      etaDate = etaIso; cost = total;
      this.event("ContractCalledOff", "contract", crow.id, crow.code + " called off for " + so.code + " — " + qty + " " + product.unit + " at £" + U.num(crow.unit_price).toFixed(2) + " (" + newCalled + "/" + U.num(crow.committed_qty) + " used).", ste === "approved" ? "success" : "warning");
    } else if (source === "rental" || source === "subscription") {
      const sup = this.supplierRow(detail.supplier_id);
      const offer = this.t("offers").find((o) => Number(o.id) === Number(detail.offer_id));
      if (!sup || !offer) return { item_id: it.id, ok: false, message: "Supplier offer unavailable", cost: 0, status: "sourcing" };
      const landed = U.landedCost(offer, sup, qty, null);
      const total = U.rnd(landed.total, 2);
      const breakdown = Object.assign({}, landed, { total, source });
      const pol = U.evaluatePolicy(total, sup, "EXACT", this.policyMap(), this.todaySpend());
      if (pol.decision === "BLOCKED") return { item_id: it.id, ok: false, message: "Blocked by policy: " + pol.reasons.join("; "), cost: 0, status: "sourcing" };
      const po = this.nextPo(), ste = pol.decision === "AUTO_APPROVED" ? "approved" : "pending_approval";
      const spec = U.jl(product.spec, {}) || {};
      const year = new Date().getFullYear();
      const addDaysFrom = (iso, n) => { const d = new Date(iso + "T00:00:00Z"); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); };
      let orderId, ref, etaDate, status;
      if (source === "rental") {
        const rateUnit = spec.hire_unit || product.unit;
        const startIso = addDaysStr(1);
        const days = Math.max(1, Math.round(qty)) * (rateUnit === "day" ? 1 : 7);
        const ret = addDaysFrom(startIso, days);
        const deposit = U.rnd(U.num(spec.deposit), 2);
        orderId = this.nextId("orders");
        this.t("orders").push({ id: orderId, po_number: po, rfq_id: null, bid_id: null, requirement_id: null, project_id: null, supplier_id: sup.id, product_id: product.id, qty, unit_price: offer.unit_price, landed_cost: total, landed_breakdown: JSON.stringify(breakdown), match_level: "EXACT", status: ste, approval_required: ste === "pending_approval" ? 1 : 0, approved_by: ste === "approved" ? "policy: auto-approved" : null, created_at: now, eta: startIso, received_at: null, notes: "Rental hire for " + so.code + " — " + qty + " " + rateUnit + "(s), due back " + ret });
        const nextId = this.nextId("rental_agreements");
        const raCode = "RA-" + year + "-" + String(nextId).padStart(4, "0");
        const raId = this.nextId("rental_agreements");
        this.t("rental_agreements").push({ id: raId, code: raCode, sales_order_id: so.id, product_id: product.id, supplier_id: sup.id, customer_name: so.customer_name, qty, rate_unit: rateUnit, rate: U.rnd(U.num(it.unit_price), 2), deposit, start_date: startIso, return_date: ret, status: ste === "approved" ? "active" : "pending_approval", late_fee: 0, created_at: now, returned_at: null });
        if (ste === "approved") {
          const ship = this._createSalesShipment(so, product, opt, "Hire delivery", sup.city, String(sup.name).split(" ")[0] + " Hire", 1, false, startIso, qty);
          ref = raCode + " · " + po + " · " + ship.tracking_no; status = "scheduled";
        } else {
          this.t("approvals").push({ id: this.nextId("approvals"), order_id: orderId, reason: pol.reasons.join("; "), status: "pending", requested_by: "Rental agent", decided_by: null, decided_at: null, notes: null, created_at: now });
          ref = raCode + " · " + po; status = "awaiting_approval";
        }
        etaDate = ret;
        this.event("RentalBooked", "rental", raId, raCode + (ste === "approved" ? " active" : " pending approval") + " — " + product.name + " for " + qty + " " + rateUnit + "(s), due back " + ret + ", deposit " + U.gbp(deposit) + ".", ste === "approved" ? "info" : "warning");
      } else {
        const interval = spec.interval || "monthly";
        const etaIso = addDaysStr(U.num(breakdown.eta_days));
        orderId = this.nextId("orders");
        this.t("orders").push({ id: orderId, po_number: po, rfq_id: null, bid_id: null, requirement_id: null, project_id: null, supplier_id: sup.id, product_id: product.id, qty, unit_price: offer.unit_price, landed_cost: total, landed_breakdown: JSON.stringify(breakdown), match_level: "EXACT", status: ste, approval_required: ste === "pending_approval" ? 1 : 0, approved_by: ste === "approved" ? "policy: auto-approved" : null, created_at: now, eta: etaIso, received_at: null, notes: "Subscription first delivery for " + so.code + " — " + product.name });
        const subId = this.nextId("subscriptions");
        const subCode = "SUB-" + year + "-" + String(subId).padStart(4, "0");
        this.t("subscriptions").push({ id: subId, code: subCode, sales_order_id: so.id, customer_name: so.customer_name, product_id: product.id, supplier_id: sup.id, qty, unit_price: U.rnd(U.num(it.unit_price), 2), interval, next_delivery: etaIso, status: ste === "approved" ? "active" : "pending_approval", deliveries: 1, created_at: now });
        if (ste === "approved") {
          const ship = this._createSalesShipment(so, product, opt, "Van", sup.city, String(sup.name).split(" ")[0] + " Fleet", U.num(breakdown.eta_days), false, null, qty);
          ref = subCode + " · " + po + " · " + ship.tracking_no; status = "scheduled";
        } else {
          this.t("approvals").push({ id: this.nextId("approvals"), order_id: orderId, reason: pol.reasons.join("; "), status: "pending", requested_by: "Subscription agent", decided_by: null, decided_at: null, notes: null, created_at: now });
          ref = subCode + " · " + po; status = "awaiting_approval";
        }
        etaDate = etaIso;
        this.event("SubscriptionCreated", "subscription", subId, subCode + (ste === "approved" ? " active" : " pending approval") + " — " + product.name + " for " + so.customer_name + ", " + interval + ", next delivery " + etaIso + ".", ste === "approved" ? "info" : "warning");
      }
      cost = total;
      const row0 = this.t("sales_order_items").find((x) => Number(x.id) === Number(it.id));
      if (row0) Object.assign(row0, { status: status === "awaiting_approval" ? "awaiting_approval" : "scheduled", option_source: source, option_title: opt.title, cost: U.rnd(cost), option: JSON.stringify(snap_obj_for(opt)), ref });
      return { item_id: it.id, ok: true, status: row0 ? row0.status : status, source, title: opt.title, cost: U.rnd(cost), ref, eta: etaDate };
    } else if (["supplier", "dropship"].includes(source)) {
      const sup = this.supplierRow(detail.supplier_id);
      const offer = this.t("offers").find((o) => Number(o.id) === Number(detail.offer_id));
      if (!sup || !offer) return { item_id: it.id, ok: false, message: "Supplier offer unavailable", cost: 0, status: "sourcing" };
      const landed = U.landedCost(offer, sup, qty, null);
      const extra = source === "dropship" ? 3.5 : 0;
      const total = U.rnd(landed.total + extra, 2);
      const breakdown = Object.assign({}, landed, { dropship_fee: extra, total });
      const pol = U.evaluatePolicy(total, sup, "EXACT", this.policyMap(), this.todaySpend());
      if (pol.decision === "BLOCKED") return { item_id: it.id, ok: false, message: "Blocked by policy: " + pol.reasons.join("; "), cost: 0, status: "sourcing" };
      const po = this.nextPo(), ste = pol.decision === "AUTO_APPROVED" ? "approved" : "pending_approval";
      const eta = addDaysStr(U.num(breakdown.eta_days));
      const orderId = this.nextId("orders");
      this.t("orders").push({ id: orderId, po_number: po, rfq_id: null, bid_id: null, requirement_id: null, project_id: null, supplier_id: sup.id, product_id: product.id, qty, unit_price: offer.unit_price, landed_cost: total, landed_breakdown: JSON.stringify(breakdown), match_level: "EXACT", status: ste, approval_required: ste === "pending_approval" ? 1 : 0, approved_by: ste === "approved" ? "policy: auto-approved" : null, created_at: now, eta, received_at: null, notes: (source === "dropship" ? "Dropship" : "Sales order") + " for " + so.code + " — " + (channel.name || "") });
      if (ste === "approved") {
        const mode = qty >= 8 ? "Pallet freight" : "Van";
        const ship = this._createSalesShipment(so, product, opt, mode, sup.city, String(sup.name).split(" ")[0] + " Fleet", U.num(breakdown.eta_days), false, null, qty);
        status = "ordered"; ref = po; etaDate = ship.eta;
      } else {
        this.t("approvals").push({ id: this.nextId("approvals"), order_id: orderId, reason: pol.reasons.join("; "), status: "pending", requested_by: "Sales fulfilment agent", decided_by: null, decided_at: null, notes: null, created_at: now });
        status = "awaiting_approval"; ref = po;
      }
      cost = total;
    } else if (source === "marketplace") {
      const mo = this.t("marketplace_offers").find((m) => Number(m.id) === Number(detail.marketplace_offer_id));
      if (!mo) return { item_id: it.id, ok: false, message: "Marketplace listing unavailable", cost: 0, status: "sourcing" };
      const sid = detail.supplier_id || CONNECTOR_MAP[mo.marketplace] || null;
      const po = this.nextPo(), eta = addDaysStr(U.num(mo.delivery_days));
      const orderId = this.nextId("orders");
      this.t("orders").push({ id: orderId, po_number: po, rfq_id: null, bid_id: null, requirement_id: null, project_id: null, supplier_id: sid, product_id: product.id, qty, unit_price: mo.price, landed_cost: cost, landed_breakdown: JSON.stringify({ goods: U.rnd(U.num(mo.price) * qty), delivery: U.num(mo.shipping_cost), total: cost, eta_days: U.num(mo.delivery_days), source: "marketplace", marketplace: mo.marketplace }), match_level: "EXACT", status: "approved", approval_required: 0, approved_by: "sales: marketplace purchase", created_at: now, eta, received_at: null, notes: "Marketplace order for " + so.code + " — " + mo.marketplace + " (" + mo.seller + ")" });
      const ship = this._createSalesShipment(so, product, opt, "Parcel", mo.marketplace, mo.marketplace + " Logistics", U.num(mo.delivery_days), false, null, qty);
      status = "ordered"; ref = po + " · " + ship.tracking_no; etaDate = ship.eta;
    } else if (source === "digital") {
      const supplierId = detail.supplier_id, offerId = detail.offer_id; const refs = [];
      if (offerId) {
        const po = this.nextPo(); const oid = this.nextId("orders");
        this.t("orders").push({ id: oid, po_number: po, rfq_id: null, bid_id: null, requirement_id: null, project_id: null, supplier_id: supplierId, product_id: product.id, qty, unit_price: U.rnd(cost / qty, 2), landed_cost: cost, landed_breakdown: JSON.stringify({ goods: cost, delivery: 0, total: cost, eta_days: 0, source: "digital" }), match_level: "EXACT", status: "approved", approval_required: 0, approved_by: "policy: instant digital", created_at: now, eta: todayStr(), received_at: null, notes: "Digital licence for " + so.code + " — instant delivery" });
        refs.push(po);
      }
      const ship = this._createSalesShipment(so, product, opt, "Digital", opt.provider || "Digital delivery", "Digital delivery", 0, true, null, qty);
      refs.push(ship.tracking_no);
      status = "fulfilled"; ref = refs.join(" · "); etaDate = todayStr();
    } else if (source === "labour") {
      const wid = detail.worker_id; const w = this.t("workers").find((x) => Number(x.id) === Number(wid));
      if (!w || !w.available) return { item_id: it.id, ok: false, message: "Worker is no longer available", cost: 0, status: "sourcing" };
      const days = qty, bdate = addDaysStr(1);
      const bid = this.nextId("labour_bookings");
      this.t("labour_bookings").push({ id: bid, worker_id: wid, sales_order_id: so.id, task: product.name + " — " + so.code, booking_date: bdate, days, day_rate: U.num(detail.day_rate || w.day_rate), total: cost, status: "confirmed", created_at: now });
      w.available = 0;
      const ship = this._createSalesShipment(so, product, opt, "Labour visit", w.city, w.name, 1, false, bdate, qty);
      status = "booked"; ref = "Booking #" + bid + " · " + ship.tracking_no; etaDate = bdate;
      this.event("WorkerBooked", "worker", wid, w.name + " booked for " + days + " day(s) on " + so.code + " (" + bdate + ").", "info");
    } else if (source === "transport") {
      const ds = this.t("delivery_services").find((d) => Number(d.id) === Number(detail.delivery_service_id));
      if (!ds) return { item_id: it.id, ok: false, message: "Delivery service unavailable", cost: 0, status: "sourcing" };
      const ship = this._createSalesShipment(so, product, opt, ds.service_type === "pallet" ? "Pallet freight" : "Van", "Central Yard — Manchester", ds.carrier, U.num(ds.speed_days), false, null, qty);
      status = "scheduled"; ref = ship.tracking_no; etaDate = ship.eta;
    } else return { item_id: it.id, ok: false, message: "Unsupported fulfilment source", cost: 0, status: "sourcing" };
    const row = this.t("sales_order_items").find((x) => Number(x.id) === Number(it.id));
    if (row) Object.assign(row, { status, option_source: source, option_title: opt.title, cost: U.rnd(cost), option: snap, ref });
    return { item_id: it.id, ok: true, status, source, title: opt.title, cost: U.rnd(cost), ref, eta: etaDate };
  };

  proto.fulfilSalesOrder = function (orderId, body) {
    body = body || {};
    const so = this.t("sales_orders").find((x) => Number(x.id) === Number(orderId));
    if (!so) throw new Error("Unknown sales order");
    if (["fulfilled", "cancelled"].includes(so.status)) return { ok: false, message: "Sales order is already " + so.status };
    const channel = this.t("channels").find((c) => Number(c.id) === Number(so.channel_id)) || {};
    const choices = body.choices || {};
    const items = this.t("sales_order_items").filter((i) => Number(i.sales_order_id) === Number(orderId)).sort((a, b) => a.id - b.id);
    const results = []; let totalCost = 0, awaiting = 0, unresolved = 0;
    for (const it of items) {
      if (["fulfilled", "ordered", "awaiting_approval", "booked", "scheduled"].includes(it.status)) { totalCost += U.num(it.cost); continue; }
      const product = this.product(it.product_id);
      const fo = this.fulfilmentOptions(product.id, U.num(it.qty), channel.id);
      const eligible = fo.options.filter((o) => o.eligible);
      let chosen = null;
      const want = choices[String(it.id)] || choices[it.id];
      if (want) chosen = eligible.find((o) => o.id === want || o.source === want) || null;
      if (!chosen) chosen = fo.recommended;
      if (!chosen) { unresolved += 1; results.push({ item_id: it.id, ok: false, message: "No eligible fulfilment option for this quantity — split the order or restock" }); continue; }
      const res = this._executeFulfilment(so, it, product, channel, chosen);
      results.push(res);
      if (!res.ok) { unresolved += 1; continue; }
      totalCost += U.num(res.cost);
      if (res.status === "awaiting_approval") awaiting += 1;
    }
    const status = (awaiting || unresolved) ? "in_progress" : "fulfilled";
    const margin = U.rnd(U.num(so.subtotal) - U.num(so.channel_fee) - U.rnd(totalCost, 2), 2);
    Object.assign(so, { status, total_cost: U.rnd(totalCost, 2), margin, fulfilled_at: status === "fulfilled" ? U.nowISO() : null, plan: JSON.stringify({ results }) });
    this.event(status === "fulfilled" ? "SalesOrderFulfilled" : "SalesOrderInProgress", "sales_order", so.id, so.code + (status === "fulfilled" ? " fulfilled" : " part-fulfilled — awaiting approval") + " · cost " + U.gbp(totalCost) + " · margin " + U.gbp(margin) + ".", status === "fulfilled" ? "success" : "warning");
    this.audit("sales", "sales_order.fulfil", "sales_order", so.id, status);
    const out = this.salesOrderDetail(so.id); out.results = results; out.ok = true;
    return out;
  };

  /* ---------------- framework contracts ---------------- */
  proto._contractView = function (c) {
    const row = Object.assign({}, c);
    const today = new Date().toISOString().slice(0, 10);
    const committed = U.num(row.committed_qty), called = U.num(row.called_off_qty);
    const remaining = U.rnd(Math.max(0, committed - called), 2);
    let status = row.status || "active";
    if (status === "active" && row.end_date && String(row.end_date) < today) status = "expired";
    if (status === "active" && remaining <= 1e-9) status = "exhausted";
    const due = U.parseDate(row.end_date);
    row.remaining = remaining; row.effective_status = status;
    row.used_pct = committed ? U.rnd(Math.min(1, called / committed), 3) : 0;
    row.days_left = due ? Math.round((due - U.todayUTC()) / 86400000) : null;
    row.called_off_value = U.rnd(called * U.num(row.unit_price), 2);
    row.remaining_value = U.rnd(remaining * U.num(row.unit_price), 2);
    return row;
  };
  proto.listContracts = function () {
    const rank = { active: 0 };
    return this.t("contracts").map((c) => {
      const s = this.supplierRow(c.supplier_id) || {}, p = this.product(c.product_id) || {};
      return this._contractView(Object.assign({}, c, { supplier_name: s.name, product_name: p.name, unit: p.unit, category: p.category, commerce_type: p.commerce_type }));
    }).sort((a, b) => ((rank[a.effective_status] !== undefined ? rank[a.effective_status] : 1) - (rank[b.effective_status] !== undefined ? rank[b.effective_status] : 1)) || String(a.end_date).localeCompare(String(b.end_date)));
  };
  proto._contractFor = function (productId, qty) {
    const today = new Date().toISOString().slice(0, 10);
    const rows = this.t("contracts").filter((c) => Number(c.product_id) === Number(productId) && c.status === "active" && String(c.end_date) >= today && (U.num(c.committed_qty) - U.num(c.called_off_qty)) >= qty).sort((a, b) => U.num(a.unit_price) - U.num(b.unit_price) || String(a.end_date).localeCompare(String(b.end_date)));
    if (!rows.length) return null;
    const s = this.supplierRow(rows[0].supplier_id) || {};
    const p = this.product(rows[0].product_id) || {};
    return this._contractView(Object.assign({}, rows[0], { supplier_name: s.name, product_name: p.name, unit: p.unit }));
  };
  proto._contractOffer = function (contract, product) {
    const sup = this.supplierRow(contract.supplier_id) || {};
    return { id: null, supplier_id: contract.supplier_id, product_id: product.id, unit_price: U.num(contract.unit_price), stock_qty: 1e9, min_order_qty: 1, lead_time_days: 2, delivery_cost: contract.delivery_included ? 0 : 35, delivery_days: 0, tax_rate: 0.2, duty_rate: 0, insurance_rate: 0.004, handling_fee: 0, discount_pct: 0, discount_min_qty: 0, quality_score: U.num(sup.quality_score, 0.9), delivery_available: 1, valid_until: null, cold_chain: product.cold_chain ? 1 : 0 };
  };
  proto.createContract = function (body) {
    body = body || {};
    const supplierId = Number(body.supplier_id), productId = Number(body.product_id);
    const unitPrice = Number(body.unit_price), committed = Number(body.committed_qty);
    if (!Number.isFinite(supplierId) || !Number.isFinite(productId) || !Number.isFinite(unitPrice) || !Number.isFinite(committed)) throw new Error("supplier_id, product_id, unit_price and committed_qty are required");
    if (unitPrice <= 0 || committed <= 0) throw new Error("unit_price and committed_qty must be greater than zero");
    const sup = this.supplierRow(supplierId), product = this.product(productId);
    if (!sup) throw new Error("Unknown supplier");
    if (!product) throw new Error("Unknown product");
    const start = body.start_date || new Date().toISOString().slice(0, 10);
    const end = body.end_date || addDaysStr(90);
    const sd = U.parseDate(start), ed = U.parseDate(end);
    if (!sd || !ed || ed <= sd) throw new Error("end_date must be after start_date");
    const nextId = this.nextId("contracts");
    const code = "CT-" + new Date().getFullYear() + "-" + String(nextId).padStart(4, "0");
    this.t("contracts").push({ id: nextId, code, title: String(body.title || (product.name + " supply agreement")).trim(), supplier_id: supplierId, product_id: productId, unit_price: U.rnd(unitPrice, 2), committed_qty: committed, called_off_qty: 0, start_date: start.slice(0, 10), end_date: end.slice(0, 10), status: "active", delivery_included: body.delivery_included === undefined ? 1 : (body.delivery_included ? 1 : 0), notes: String(body.notes || "").trim() || null, created_at: U.nowISO() });
    this.event("ContractSigned", "contract", nextId, code + " signed with " + sup.name + " — " + committed + " " + product.unit + " of " + product.name + " at £" + unitPrice.toFixed(2) + " until " + end.slice(0, 10) + ".", "success");
    this.audit("procurement", "contract.create", "contract", nextId, code);
    return this.listContracts().find((x) => x.id === nextId);
  };
  proto.calloffContract = function (id, body) {
    body = body || {};
    const row = this.t("contracts").find((c) => Number(c.id) === Number(id));
    if (!row) throw new Error("Unknown contract");
    const s0 = this.supplierRow(row.supplier_id) || {}, p0 = this.product(row.product_id) || {};
    const contract = this._contractView(Object.assign({}, row, { supplier_name: s0.name, product_name: p0.name, unit: p0.unit }));
    if (contract.effective_status !== "active") {
      const msg = { expired: "Contract has expired", exhausted: "Contract volume is exhausted — fully called off", cancelled: "Contract is cancelled" }[contract.effective_status] || "Contract is not active";
      return { ok: false, message: msg };
    }
    const qty = Number(body.qty);
    if (!Number.isFinite(qty)) throw new Error("qty must be numeric");
    if (!(qty > 0)) throw new Error("qty must be greater than zero");
    if (qty > contract.remaining + 1e-9) return { ok: false, message: "Only " + contract.remaining + " remaining on " + row.code };
    const product = this.product(row.product_id), sup = this.supplierRow(row.supplier_id);
    const offer = this._contractOffer(contract, product);
    const landed = U.landedCost(offer, sup, qty, null), total = U.rnd(landed.total, 2);
    const pol = U.evaluatePolicy(total, sup, "EXACT", this.policyMap(), this.todaySpend());
    if (pol.decision === "BLOCKED") return { ok: false, message: "Blocked by policy: " + pol.reasons.join("; "), policy: pol };
    const po = this.nextPo(), ste = pol.decision === "AUTO_APPROVED" ? "approved" : "pending_approval", eta = addDaysStr(2), now = U.nowISO();
    const orderId = this.nextId("orders");
    this.t("orders").push({ id: orderId, po_number: po, rfq_id: null, bid_id: null, requirement_id: null, project_id: null, supplier_id: row.supplier_id, product_id: row.product_id, qty, unit_price: row.unit_price, landed_cost: total, landed_breakdown: JSON.stringify(landed), match_level: "EXACT", status: ste, approval_required: ste === "pending_approval" ? 1 : 0, approved_by: ste === "approved" ? "policy: auto-approved" : null, created_at: now, eta, received_at: null, contract_id: row.id, notes: "Call-off against " + row.code + " — " + qty + " " + product.unit + " at locked £" + U.num(row.unit_price).toFixed(2) + "." });
    const newCalled = U.rnd(U.num(row.called_off_qty) + qty, 2), newStatus = newCalled >= U.num(row.committed_qty) - 1e-9 ? "exhausted" : "active";
    row.called_off_qty = newCalled; row.status = newStatus;
    if (ste === "approved") {
      this.createShipment(this.getOrder(orderId), sup, null, landed);
      this.event("ContractCalledOff", "contract", row.id, row.code + " called off — " + qty + " " + product.unit + " at £" + U.num(row.unit_price).toFixed(2) + " (" + po + " approved, " + newCalled + "/" + U.num(row.committed_qty) + " used).", "success");
    } else {
      this.t("approvals").push({ id: this.nextId("approvals"), order_id: orderId, reason: pol.reasons.join("; "), status: "pending", requested_by: "Contract agent", decided_by: null, decided_at: null, notes: null, created_at: now });
      this.event("ContractCalledOff", "contract", row.id, row.code + " called off — " + qty + " " + product.unit + " at £" + U.num(row.unit_price).toFixed(2) + " (" + po + " awaiting approval, " + newCalled + "/" + U.num(row.committed_qty) + " used).", "warning");
    }
    this.audit("procurement", "contract.calloff", "contract", row.id, qty + " → " + po);
    return { ok: true, order: this.getOrder(orderId), policy: pol, contract: this.listContracts().find((x) => x.id === row.id) };
  };

  /* ---------------- market price intelligence ---------------- */
  const ADVICE_META = {
    BUY_NOW: { label: "Buy now", tone: "ok" }, WAIT: { label: "Wait", tone: "info" },
    LOCK_PRICE: { label: "Lock price", tone: "violet" }, BUY_BULK: { label: "Buy bulk", tone: "warn" },
    USE_ALTERNATIVE: { label: "Use alternative", tone: "warn" }, SOURCE_LOCALLY: { label: "Source locally", tone: "ok" },
    USE_CONTRACT: { label: "Use contract", tone: "ok" }
  };
  proto._priceSeries = function (productId, changePct, points) {
    const n = Math.max(2, points || 30), chg = U.num(changePct) / 100, out = [];
    for (let i = 0; i < n; i++) {
      const t = i / (n - 1);
      const base = 100 * (1 + chg * t);
      const wiggle = Math.sin(productId * 7 + i * 1.7) * Math.abs(chg) * 0.22 + Math.sin(productId * 3 + i * 0.9) * 0.004;
      out.push(U.rnd(base * (1 + wiggle), 2));
    }
    return out;
  };

  proto.listMarketSignals = function () {
    return this.t("market_signals").slice().sort((a, b) => a.product_id - b.product_id).map((m) => {
      const p = this.product(m.product_id) || {};
      return Object.assign({}, m, { product_name: p.name, unit: p.unit, commerce_type: p.commerce_type });
    });
  };

  proto.priceAdvice = function (productId, qty, requiredBy, channelId) {
    const product = this.product(productId);
    if (!product) throw new Error("Unknown product");
    qty = qty === undefined || qty === null || qty === "" ? 1 : Number(qty);
    if (!Number.isFinite(qty)) throw new Error("qty must be numeric");
    if (!(qty > 0)) throw new Error("qty must be greater than zero");
    const signal = this.t("market_signals").find((m) => Number(m.product_id) === Number(product.id)) || {};
    const today = U.todayUTC();
    const due = U.parseDate(requiredBy);
    const daysAvail = due ? Math.round((due - today) / 86400000) : null;
    let bulk = null;
    const offerCands = this.t("offers").filter((o) => Number(o.product_id) === Number(product.id) && U.num(o.discount_min_qty) > qty && U.num(o.discount_min_qty) * 0.65 <= qty).map((o) => {
      const s = this.supplierRow(o.supplier_id) || {};
      return { o, s };
    }).filter((x) => !x.s.banned).sort((a, b) => U.num(b.o.discount_pct) - U.num(a.o.discount_pct));
    if (offerCands.length) {
      const f = offerCands[0];
      bulk = { supplier: f.s.name, discount_pct: U.num(f.o.discount_pct), min_qty: U.num(f.o.discount_min_qty), offer_id: f.o.id };
    }
    const lat = 53.4808, lon = -2.2426;
    const minQ = U.num((this.policyMap() || {}).default_min_quality, 0.8);
    const cands = this.candidateSet(product, qty, requiredBy || null, lat, lon, minQ, true, null);
    const feasible = cands.filter((c) => !c.excluded_reason);
    const own = feasible.filter((c) => Number(c.product_id) === Number(product.id));
    const other = feasible.filter((c) => Number(c.product_id) !== Number(product.id) && ["COMPATIBLE", "APPROVED_SUBSTITUTE"].includes(c.match_level) && c.source === "supplier");
    let alt = null, local = null;
    if (own.length) {
      const bestOwn = own.slice().sort((a, b) => a.landed.total - b.landed.total)[0];
      if (other.length && bestOwn.landed.total > 0) {
        const bestAlt = other.slice().sort((a, b) => a.landed.total - b.landed.total)[0];
        const saving = 1 - bestAlt.landed.total / bestOwn.landed.total;
        if (saving >= 0.015) alt = { name: bestAlt.product.name, supplier: bestAlt.supplier.name, saving_pct: U.rnd(saving, 3), total: bestAlt.landed.total };
      }
      const near = own.filter((c) => U.num(c.distance_km, 999) <= 25);
      if (near.length && U.num(bestOwn.distance_km) > 40) {
        const nb = near.slice().sort((a, b) => a.landed.total - b.landed.total)[0];
        const premium = bestOwn.landed.total ? nb.landed.total / bestOwn.landed.total - 1 : 1;
        if (premium <= 0.04) local = { supplier: nb.supplier.name, distance_km: nb.distance_km, premium_pct: U.rnd(Math.max(0, premium), 3) };
      }
    }
    const change30 = U.num(signal.change_30d), change90 = U.num(signal.change_90d), forecast = U.num(signal.forecast_30d);
    const vol = U.num(signal.volatility, 0.08), conf = U.num(signal.confidence, 0.7), liquidity = signal.liquidity || "medium";
    const name = product.name || "Item";
    const reasons = []; let advice;
    const contractObj = this._contractFor(product.id, qty);
    if (contractObj) {
      advice = "USE_CONTRACT";
      reasons.push("Framework contract " + contractObj.code + " locks " + name + " at £" + U.num(contractObj.unit_price).toFixed(2) + " with " + U.num(contractObj.remaining) + " units remaining.");
      reasons.push("Calling off draws down committed volume and insulates the order from the " + change30.toFixed(1) + "% 30-day market move.");
      reasons.push("Contract runs to " + contractObj.end_date + " — use it before the rate expires or the volume runs out.");
    } else if (daysAvail !== null && daysAvail !== undefined && daysAvail <= 2) {
      advice = "BUY_NOW";
      reasons.push("You need it in " + Math.max(0, daysAvail) + " day(s) — there is no time to wait for a better price.");
      reasons.push("The market moved " + (change30 >= 0 ? "+" : "") + change30.toFixed(1) + "% over 30 days; securing supply now protects the schedule.");
      reasons.push("Liquidity is " + liquidity + " — confirm stock before ordering.");
    } else if (bulk) {
      advice = "BUY_BULK";
      reasons.push("Add " + Math.max(0, bulk.min_qty - qty).toFixed(0) + " more to reach the " + (bulk.discount_pct * 100).toFixed(1) + "% volume discount from " + bulk.supplier + ".");
      reasons.push("The price break starts at " + bulk.min_qty + " units — you are at " + qty + "; the bulk unit price beats today's price.");
      reasons.push("30-day trend " + (change30 >= 0 ? "+" : "") + change30.toFixed(1) + "% — buying through the break also removes future price exposure.");
    } else if (change30 >= 4.0 || forecast >= 3.0) {
      advice = "LOCK_PRICE";
      reasons.push("Prices are up " + change30.toFixed(1) + "% in 30 days and forecast " + (forecast >= 0 ? "+" : "") + forecast.toFixed(1) + "% over the next 30.");
      reasons.push("Volatility " + Math.round(vol * 100) + "% — a fixed-rate order or 90-day price lock caps exposure.");
      reasons.push("Model confidence " + Math.round(conf * 100) + "% · liquidity " + liquidity + ".");
    } else if (change30 > 1.0) {
      advice = "BUY_NOW";
      reasons.push("Prices are drifting up " + change30.toFixed(1) + "% over 30 days (" + (change90 >= 0 ? "+" : "") + change90.toFixed(1) + "% over 90).");
      reasons.push("Waiting is unlikely to improve the unit price.");
      reasons.push("Model confidence " + Math.round(conf * 100) + "%.");
    } else if (change30 <= -2.0 && vol <= 0.18) {
      advice = "WAIT";
      reasons.push("Prices are down " + change30.toFixed(1) + "% over 30 days — the trend is easing.");
      reasons.push("Volatility " + Math.round(vol * 100) + "% is moderate; suppliers are competing on price.");
      reasons.push("No immediate deadline — re-quote in 5–7 days before committing.");
    } else if (vol > 0.18) {
      advice = "LOCK_PRICE";
      reasons.push("High volatility (" + Math.round(vol * 100) + "%) makes the next 30 days unpredictable.");
      reasons.push("30-day move " + change30.toFixed(1) + "%; a fixed price or forward buy de-risks the order.");
      reasons.push("Forecast " + forecast.toFixed(1) + "% over 30 days at " + Math.round(conf * 100) + "% confidence.");
    } else if (alt && U.num(alt.saving_pct) >= 0.015) {
      advice = "USE_ALTERNATIVE";
      reasons.push(alt.name + " is " + (U.num(alt.saving_pct) * 100).toFixed(1) + "% cheaper all-in.");
      reasons.push("It is a compatible substitute from " + alt.supplier + " — qualify it before awarding.");
      reasons.push("The current product moved " + change30.toFixed(1) + "% over 30 days.");
    } else if (local && U.num(local.premium_pct, 1) <= 0.04) {
      advice = "SOURCE_LOCALLY";
      reasons.push(local.supplier + " is " + U.num(local.distance_km).toFixed(0) + " km away with only a " + (U.num(local.premium_pct) * 100).toFixed(1) + "% landed-cost premium.");
      reasons.push("Local sourcing shortens lead time, lowers disruption risk and cuts delivery emissions.");
      reasons.push("30-day market trend " + change30.toFixed(1) + "%.");
    } else {
      advice = "BUY_NOW";
      reasons.push("Prices are stable (" + change30.toFixed(1) + "% over 30 days, forecast " + forecast.toFixed(1) + "%).");
      reasons.push("Volatility " + Math.round(vol * 100) + "% — there is no advantage in waiting.");
      reasons.push("Model confidence " + Math.round(conf * 100) + "%.");
    }
    const meta = ADVICE_META[advice];
    return {
      advice, label: meta.label, tone: meta.tone, headline: name + ": " + meta.label.toLowerCase(), reasons,
      change_30d: change30, change_90d: change90, forecast_30d: forecast, volatility: vol, confidence: conf, liquidity,
      series: this._priceSeries(Number(product.id) || 0, change30 || forecast), window_days: 30, qty, days_available: daysAvail,
      bulk, alt, local, contract: contractObj ? { code: contractObj.code, unit_price: contractObj.unit_price, remaining: contractObj.remaining, end_date: contractObj.end_date, supplier: contractObj.supplier_name } : null,
      product_id: product.id, product_name: name, unit: product.unit,
      commerce_type: product.commerce_type || "materials", signal_note: signal.note || null,
      price_index: U.num(signal.price_index, 100), generated_at: U.nowISO()
    };
  };

  /* ---------------- workers ---------------- */
  proto.bookWorker = function (workerId, body) {
    body = body || {};
    const w = this.t("workers").find((x) => Number(x.id) === Number(workerId));
    if (!w) throw new Error("Unknown worker");
    if (!w.available) return { ok: false, message: w.name + " is currently booked" };
    const task = String(body.task || "General labour booking").trim() || "General labour booking";
    const rawDays = body.days;
    const days = rawDays !== undefined && rawDays !== null && rawDays !== "" ? Number(rawDays) : 1;
    if (!Number.isFinite(days)) throw new Error("days must be numeric");
    if (days <= 0) throw new Error("days must be greater than zero");
    const bdate = body.booking_date || addDaysStr(1);
    const dayRate = U.num(w.day_rate), total = U.rnd(dayRate * days, 2);
    const bid = this.nextId("labour_bookings");
    this.t("labour_bookings").push({ id: bid, worker_id: w.id, sales_order_id: body.sales_order_id || null, task, booking_date: bdate, days, day_rate: dayRate, total, status: "confirmed", created_at: U.nowISO() });
    w.available = 0;
    this.event("WorkerBooked", "worker", w.id, w.name + " booked for " + days + " day(s) — " + task + " (" + bdate + ").", "info");
    this.audit("labour", "worker.book", "worker", w.id, task);
    const booking = this.listLabourBookings().find((b) => b.id === bid);
    const worker = this.listWorkers().find((x) => x.id === w.id);
    return { ok: true, booking, worker };
  };

  proto.releaseWorker = function (workerId) {
    const w = this.t("workers").find((x) => Number(x.id) === Number(workerId));
    if (!w) throw new Error("Unknown worker");
    w.available = 1;
    this.t("labour_bookings").forEach((b) => { if (Number(b.worker_id) === Number(w.id) && b.status === "confirmed") b.status = "completed"; });
    this.event("WorkerReleased", "worker", w.id, w.name + " is available again.", "info");
    this.audit("labour", "worker.release", "worker", w.id, "");
    return { ok: true, worker: this.listWorkers().find((x) => x.id === w.id) };
  };

  /* ---------------- rentals & subscriptions ---------------- */
  proto.listRentalAgreements = function () {
    return this.t("rental_agreements").map((r) => { const p = this.product(r.product_id) || {}, s = this.supplierRow(r.supplier_id) || {}; return Object.assign({}, r, { product_name: p.name, unit: p.unit, product_spec: p.spec, supplier_name: s.name }); }).sort((a, b) => (({ active: 0, pending_approval: 1 }[a.status] !== undefined ? { active: 0, pending_approval: 1 }[a.status] : 2) - ({ active: 0, pending_approval: 1 }[b.status] !== undefined ? { active: 0, pending_approval: 1 }[b.status] : 2)) || String(a.return_date).localeCompare(String(b.return_date)));
  };
  proto.returnRental = function (id, body) {
    body = body || {};
    const r = this.t("rental_agreements").find((x) => Number(x.id) === Number(id));
    if (!r) throw new Error("Unknown rental agreement");
    if (r.status === "returned") return { ok: false, message: "Rental agreement is already returned" };
    const today = U.todayUTC();
    const due = U.parseDate(r.return_date);
    const daysLate = due ? Math.max(0, Math.round((today - due) / 86400000)) : 0;
    const p = this.product(r.product_id) || {}; const spec = U.jl(p.spec, {}) || {};
    const perDay = U.num(spec.late_fee_per_day), lateFee = U.rnd(perDay * daysLate, 2);
    const damage = U.rnd(Math.max(0, U.num(body.damage_fee)), 2);
    const deposit = U.num(r.deposit);
    const refund = U.rnd(Math.max(0, deposit - lateFee - damage), 2);
    Object.assign(r, { status: "returned", late_fee: U.rnd(lateFee + damage, 2), returned_at: U.nowISO() });
    this.event("RentalReturned", "rental", r.id, r.code + " returned — " + daysLate + " day(s) late, late fee " + U.gbp(lateFee) + ", deposit refund " + U.gbp(refund) + ".", daysLate === 0 ? "success" : "warning");
    this.audit("hire", "rental.return", "rental", r.id, r.code);
    return { ok: true, agreement: this.listRentalAgreements().find((x) => x.id === r.id), days_late: daysLate, late_fee: lateFee, damage_fee: damage, deposit, deposit_refund: refund };
  };
  proto.listSubscriptions = function () {
    return this.t("subscriptions").map((s) => { const p = this.product(s.product_id) || {}, sup = this.supplierRow(s.supplier_id) || {}; return Object.assign({}, s, { product_name: p.name, unit: p.unit, product_spec: p.spec, supplier_name: sup.name }); }).sort((a, b) => (({ active: 0, paused: 1 }[a.status] !== undefined ? { active: 0, paused: 1 }[a.status] : 2) - ({ active: 0, paused: 1 }[b.status] !== undefined ? { active: 0, paused: 1 }[b.status] : 2)) || String(a.next_delivery).localeCompare(String(b.next_delivery)));
  };
  proto.subscriptionAction = function (id, body) {
    const action = String((body || {}).action || "").toLowerCase();
    const s = this.t("subscriptions").find((x) => Number(x.id) === Number(id));
    if (!s) throw new Error("Unknown subscription");
    if (!["pause", "resume", "cancel"].includes(action)) throw new Error("action must be pause, resume or cancel");
    if (action === "cancel" && s.status === "cancelled") return { ok: false, message: "Subscription is already cancelled" };
    s.status = { pause: "paused", resume: "active", cancel: "cancelled" }[action];
    this.event({ pause: "SubscriptionPaused", resume: "SubscriptionResumed", cancel: "SubscriptionCancelled" }[action], "subscription", s.id, s.code + " " + s.status + ".", "info");
    this.audit("subscriptions", "subscription." + action, "subscription", s.id, s.code);
    return { ok: true, subscription: this.listSubscriptions().find((x) => x.id === s.id) };
  };
  proto.deliverSubscription = function (id) {
    const s = this.t("subscriptions").find((x) => Number(x.id) === Number(id));
    if (!s) throw new Error("Unknown subscription");
    if (s.status !== "active") return { ok: false, message: "Subscription is " + s.status + " — resume it before delivering" };
    const product = this.product(s.product_id);
    const offer = this.t("offers").filter((o) => Number(o.supplier_id) === Number(s.supplier_id) && Number(o.product_id) === Number(product.id)).sort((a, b) => a.unit_price - b.unit_price)[0];
    const sup = this.supplierRow(s.supplier_id);
    if (!offer || !sup) throw new Error("Subscription supplier offer missing");
    const qty = U.num(s.qty, 1), landed = U.landedCost(offer, sup, qty, null), total = U.rnd(landed.total, 2);
    const pol = U.evaluatePolicy(total, sup, "EXACT", this.policyMap(), this.todaySpend());
    if (pol.decision === "BLOCKED") return { ok: false, message: "Blocked by policy: " + pol.reasons.join("; ") };
    const po = this.nextPo(), ste = pol.decision === "AUTO_APPROVED" ? "approved" : "pending_approval", eta = U.nowISO().slice(0, 10);
    const orderId = this.nextId("orders");
    this.t("orders").push({ id: orderId, po_number: po, rfq_id: null, bid_id: null, requirement_id: null, project_id: null, supplier_id: sup.id, product_id: product.id, qty, unit_price: offer.unit_price, landed_cost: total, landed_breakdown: JSON.stringify(landed), match_level: "EXACT", status: ste, approval_required: ste === "pending_approval" ? 1 : 0, approved_by: ste === "approved" ? "policy: auto-approved" : null, created_at: U.nowISO(), eta, received_at: null, notes: "Subscription delivery for " + s.code + " — " + product.name });
    if (ste === "pending_approval") {
      this.t("approvals").push({ id: this.nextId("approvals"), order_id: orderId, reason: pol.reasons.join("; "), status: "pending", requested_by: "Subscription agent", decided_by: null, decided_at: null, notes: null, created_at: U.nowISO() });
      return { ok: true, pending_approval: true, subscription: this.listSubscriptions().find((x) => x.id === s.id), order: this.t("orders").find((o) => o.id === orderId) };
    }
    const days = ({ weekly: 7, fortnightly: 14, monthly: 30, quarterly: 90 })[s.interval || "monthly"] || 30;
    const nxt = addDaysStr(days);
    s.deliveries = U.num(s.deliveries) + 1; s.next_delivery = nxt;
    const shipId = this.nextId("shipments");
    this.t("shipments").push({ id: shipId, tracking_no: "SUB-" + String(s.id).padStart(4, "0") + "-" + (100 + Math.floor(Math.random() * 900)), order_id: orderId, supplier_id: sup.id, project_id: null, carrier: String(sup.name).split(" ")[0] + " Fleet", mode: "Van", origin: sup.city, destination: s.customer_name, status: "scheduled", distance_km: 14, weight_kg: Math.max(0.5, U.rnd(qty * 2, 1)), cost: U.rnd(U.num(landed.delivery)), co2_kg: U.co2(14, "Van"), progress: 0, eta, delay_reason: null, created_at: U.nowISO() });
    this.event("SubscriptionDelivered", "subscription", s.id, s.code + " delivery #" + s.deliveries + " scheduled for " + eta + "; next delivery " + nxt + ".", "success");
    this.audit("subscriptions", "subscription.deliver", "subscription", s.id, s.code);
    return { ok: true, pending_approval: false, subscription: this.listSubscriptions().find((x) => x.id === s.id), order: this.t("orders").find((o) => o.id === orderId), shipment_id: shipId, next_delivery: nxt };
  };

  /* ---------------- returns & recommerce (circular economy) ---------------- */
  const RETURN_COND = { new: { label: "New / unopened" }, opened: { label: "Opened / used" }, damaged: { label: "Damaged / faulty" } };
  const RETURN_GROUNDS = { change_of_mind: "Change of mind", faulty: "Faulty / not as described", warranty: "Warranty claim", transit_damage: "Transit damage", customer_damage: "Customer damage", recall: "Product recall / safety", wrong_item: "Incorrect item delivered", commercial: "Commercial / B2B return" };
  const STATUTORY = ["faulty", "warranty", "transit_damage", "recall", "wrong_item"];
  const CIRC_LABEL = { restock: "Restock", resell: "Resell", reuse: "Reuse", donate: "Donate", recycle: "Recycle", quarantine: "Quarantine / inspect" };
  proto._returnAssessment = function (condition, ground, policies, recyclable) {
    let cond = String(condition || "new").toLowerCase(); if (!RETURN_COND[cond]) cond = "new";
    let gr = String(ground || "change_of_mind").toLowerCase(); if (!RETURN_GROUNDS[gr]) gr = "change_of_mind";
    const pm = policies || {};
    const pnum = (k, d) => { const n = Number(pm[k]); return Number.isFinite(n) ? n : d; };
    const statutory = STATUTORY.includes(gr);
    let pct;
    if (gr === "change_of_mind") pct = pnum("return_refund_change_of_mind_" + cond, cond === "damaged" ? 0 : 1);
    else pct = pnum("return_refund_" + gr, statutory ? 1 : 0);
    pct = Math.round(Math.max(0, Math.min(1, pct)) * 10000) / 10000;
    let action;
    if (["faulty", "warranty", "transit_damage", "recall", "wrong_item", "customer_damage"].includes(gr)) action = "quarantine";
    else if ((gr === "change_of_mind" || gr === "commercial") && cond === "new") action = "restock";
    else if (cond === "opened") action = "resell";
    else action = "quarantine";
    return { condition: cond, ground: gr, ground_label: RETURN_GROUNDS[gr], refund_pct: pct, statutory, action, action_label: CIRC_LABEL[action], requires_inspection: action === "quarantine", policy_driven: true };
  };
  proto._nextDoc = function (table, prefix) { return prefix + "-" + new Date().getFullYear() + "-" + String(this.nextId(table)).padStart(4, "0"); };
  proto._returnView = function (r) { const p = this.product(r.product_id) || {}; return Object.assign({}, r, { product_name: p.name, unit: p.unit, commerce_type: p.commerce_type || "materials" }); };
  proto._returnFull = function (rid) {
    const row = this.t("returns").find((x) => Number(x.id) === Number(rid));
    if (!row) return null;
    const out = this._returnView(row);
    out.listing = row.listing_id ? (this.t("recommerce_listings").find((l) => Number(l.id) === Number(row.listing_id)) || null) : null;
    out.quarantine = row.quarantine_id ? (this.t("stock_quarantine").find((x) => Number(x.id) === Number(row.quarantine_id)) || null) : null;
    return out;
  };
  proto.listReturns = function () { return this.t("returns").map((r) => this._returnFull(r.id)).sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)) || b.id - a.id); };
  proto.listRecommerce = function () { return this.t("recommerce_listings").map((rc) => { const p = this.product(rc.product_id) || {}; return Object.assign({}, rc, { product_name: p.name, unit: p.unit, commerce_type: p.commerce_type }); }).sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)) || b.id - a.id); };
  proto._createListing = function (source, product, qty, unitCost, askingPrice, channel, action, reference, inventoryId, status, published, basis) {
    const code = this._nextDoc("recommerce_listings", "RC");
    const recovery = action === "resell" ? U.rnd(0.55 * U.num(askingPrice) * U.num(qty), 2) : (action === "recycle" ? U.rnd(U.num(askingPrice) * U.num(qty), 2) : 0);
    const id = this.nextId("recommerce_listings");
    const bas = basis || "Estimate: recovery = 55% of asking; CO₂/landfill are modelled estimates, not measured.";
    this.t("recommerce_listings").push({ id, code, source, inventory_id: inventoryId === undefined ? null : inventoryId, product_id: product.id, qty, unit_cost: U.rnd(U.num(unitCost), 2), asking_price: U.rnd(U.num(askingPrice), 2), recovery_estimate: recovery, channel, action, status: status || "listed", published: published ? 1 : 0, basis: bas, reference, created_at: U.nowISO() });
    const row = Object.assign({}, this.t("recommerce_listings").find((x) => x.id === id));
    row.product_name = product.name;
    return row;
  };
  proto._disposeReturn = function (rid) {
    const r = this.t("returns").find((x) => Number(x.id) === Number(rid)); if (!r) return;
    const product = this.product(r.product_id) || {}; const now = U.nowISO(); const pm = this.policyMap();
    if (r.action === "restock") {
      let inv = this.t("inventory").filter((i) => Number(i.product_id) === Number(product.id)).sort((a, b) => (String(b.warehouse).startsWith("Shop") ? 1 : 0) - (String(a.warehouse).startsWith("Shop") ? 1 : 0) || a.id - b.id)[0];
      let invId;
      if (inv) { inv.on_hand = U.num(inv.on_hand) + U.num(r.qty); inv.updated_at = now; invId = inv.id; }
      else { invId = this.nextId("inventory"); this.t("inventory").push({ id: invId, product_id: product.id, warehouse: "Returns Bay — Central Yard", lat: 53.4808, lon: -2.2426, on_hand: r.qty, reserved: 0, reorder_point: 0, safety_stock: 0, max_stock: U.num(r.qty) * 3, unit_cost: U.rnd(U.num(product.sale_price || 10) * 0.8, 2), avg_daily_usage: 0.5, lead_time_days: 2, updated_at: now }); }
      this.t("stock_movements").push({ id: this.nextId("stock_movements"), inventory_id: invId, type: "in", qty: r.qty, reference: r.code, reason: "Customer return — restocked (AVAILABLE)", created_at: now });
    } else if (r.action === "quarantine") {
      const qcode = this._nextDoc("stock_quarantine", "QUA"); const qid = this.nextId("stock_quarantine");
      this.t("stock_quarantine").push({ id: qid, code: qcode, product_id: product.id, qty: r.qty, reason: r.ground + " / " + r.condition, source_code: r.code, status: "quarantined", resolution: null, created_at: now, resolved_at: null });
      r.quarantine_id = qid;
      this.event("ReturnQuarantined", "return", r.id, r.code + " → " + qcode + " quarantined — " + r.qty + " × " + product.name + " held for inspection/safety review (no stock release, resale or donation).", "warning");
    } else if (r.action === "resell") {
      const publish = U.asBool(pm.allow_external_listings, false) ? 1 : 0;
      const base = U.num(r.unit_price || product.sale_price || 0);
      const listing = this._createListing("return", product, r.qty, base * 0.8, U.rnd(base * 0.7, 2), (product.marketplace_ok && publish) ? "eBay" : "Internal recommerce (not published)", "resell", r.code, null, "listed", publish, publish ? "Published via authorised channel; recovery = 55% of asking (estimate)." : "INTERNAL listing record only — not published to any external marketplace (policy allow_external_listings=false).");
      r.listing_id = listing.id;
    }
  };
  proto.createReturn = function (body) {
    body = body || {};
    const ground = String(body.ground || "change_of_mind").toLowerCase();
    if (!RETURN_GROUNDS[ground]) throw new Error("ground must be one of: " + Object.keys(RETURN_GROUNDS).join(", "));
    const condition = String(body.condition || "new").toLowerCase();
    if (!RETURN_COND[condition]) throw new Error("condition must be new, opened or damaged");
    let soItem = null, product;
    if (body.sales_order_item_id !== undefined && body.sales_order_item_id !== null && body.sales_order_item_id !== "") {
      soItem = this.t("sales_order_items").find((x) => Number(x.id) === Number(body.sales_order_item_id));
      if (!soItem) throw new Error("Unknown sales order item");
      product = this.product(soItem.product_id);
    } else product = this.product(body.product_id);
    if (!product) throw new Error("Unknown product");
    const qty = Number(body.qty);
    if (!Number.isFinite(qty)) throw new Error("qty must be numeric");
    if (!(qty > 0)) throw new Error("qty must be greater than zero");
    let unitPrice = null, soId = null, itemId = null;
    if (soItem) { unitPrice = U.num(soItem.unit_price); soId = soItem.sales_order_id; itemId = soItem.id; }
    else { soId = body.sales_order_id || null; if (body.unit_price !== undefined && body.unit_price !== null && body.unit_price !== "") unitPrice = Number(body.unit_price); else if (product.sale_price !== null && product.sale_price !== undefined) unitPrice = U.num(product.sale_price); }
    if (unitPrice === null || !(unitPrice > 0)) throw new Error("Original transaction price is required for a refund — inventory cost is not used");
    let prior = 0;
    if (itemId) prior = this.t("returns").filter((r) => Number(r.sales_order_item_id) === Number(itemId) && ["processed", "pending_approval"].includes(r.status)).reduce((a, r) => a + U.num(r.refund_amount), 0);
    const pm = this.policyMap();
    const recyclable = (product.commerce_type || "materials") !== "food";
    const assess = this._returnAssessment(condition, ground, pm, recyclable);
    const gross = unitPrice * qty * assess.refund_pct;
    let refund = gross;
    if (soItem) refund = Math.min(gross, Math.max(0, unitPrice * U.num(soItem.qty) - prior));
    refund = U.rnd(Math.max(0, refund), 2);
    const limit = U.num(pm.return_approval_limit, 250);
    const requiresApproval = refund > limit;
    const idem = String(body.idempotency_key || "").trim() || null;
    if (idem) { const ex = this.t("returns").find((x) => x.idempotency_key === idem); if (ex) { const out = this._returnFull(ex.id); return { ok: true, idempotent_replay: true, return: out, assessment: assess, refund: out.refund_amount, listing: out.listing, quarantine: out.quarantine }; } }
    const code = this._nextDoc("returns", "RET"), now = U.nowISO();
    const rid = this.nextId("returns");
    this.t("returns").push({ id: rid, code, idempotency_key: idem, refund_execution: "recorded_not_paid", sales_order_id: soId, sales_order_item_id: itemId, product_id: product.id, customer_name: String(body.customer_name || "Customer").trim() || "Customer", qty, unit_price: U.rnd(unitPrice, 2), condition, ground, reason: String(body.reason || "").trim() || null, action: assess.action, refund_amount: refund, refund_status: requiresApproval ? "pending_approval" : (refund > 0 ? "recorded" : "none"), status: requiresApproval ? "pending_approval" : "processed", approved_by: null, listing_id: null, quarantine_id: null, created_at: now, processed_at: requiresApproval ? null : now });
    if (requiresApproval) this.event("ReturnApprovalRequested", "return", rid, code + " — refund " + U.gbp(refund) + " exceeds approval limit " + U.gbp(limit) + "; disposition and refund held pending human approval.", "warning");
    else this._disposeReturn(rid);
    this.audit("returns", "return.create", "return", rid, code + " " + ground + "/" + condition + " refund " + refund);
    const out = this._returnFull(rid);
    return { ok: true, return: out, assessment: assess, refund, prior_refunds: U.rnd(prior, 2), requires_approval: requiresApproval, listing: out.listing, quarantine: out.quarantine };
  };
  proto.approveReturn = function (rid, actor) {
    const r = this.t("returns").find((x) => Number(x.id) === Number(rid));
    if (!r) throw new Error("Unknown return");
    if (r.status !== "pending_approval") return { ok: false, message: "Return is " + r.status + ", not awaiting approval" };
    r.status = "processed"; r.approved_by = actor || "J. Powell"; r.refund_status = U.num(r.refund_amount) > 0 ? "recorded" : "none"; r.processed_at = U.nowISO();
    this._disposeReturn(rid);
    this.event("ReturnApproved", "return", rid, r.code + " approved by " + r.approved_by + " — refund " + U.gbp(r.refund_amount) + " recorded (record only, no payment initiated).", "success");
    return { ok: true, return: this._returnFull(rid) };
  };
  proto.rejectReturn = function (rid, actor, reason) {
    const r = this.t("returns").find((x) => Number(x.id) === Number(rid));
    if (!r) throw new Error("Unknown return");
    if (r.status !== "pending_approval") return { ok: false, message: "Return is " + r.status + ", not awaiting approval" };
    r.status = "rejected"; r.refund_status = "rejected"; r.approved_by = actor || "J. Powell";
    this.event("ReturnRejected", "return", rid, r.code + " rejected by " + r.approved_by + ": " + (reason || "Rejected"), "warning");
    return { ok: true, return: this._returnFull(rid) };
  };

  proto._surplusOptions = function (product, excessQty, unitCost, salePrice) {
    const q = Math.max(0, U.num(excessQty)), cost = U.num(unitCost), sale = salePrice === null || salePrice === undefined ? null : U.num(salePrice);
    const resaleBase = sale !== null ? sale : cost * 1.15;
    const opts = [
      { action: "resell", label: "Resell", recovery: U.rnd(0.55 * resaleBase * q, 2), co2_saved_kg: U.rnd(1.8 * q, 1), landfill_diverted_kg: U.rnd(0.9 * q, 1), note: "List on the recommerce outlet / marketplace as surplus stock (internal record unless external listings are authorised)." },
      { action: "reuse", label: "Reuse", recovery: U.rnd(0.8 * cost * q, 2), co2_saved_kg: U.rnd(1.5 * q, 1), landfill_diverted_kg: U.rnd(1.2 * q, 1), note: "Redeploy to another project or internal use." },
      { action: "donate", label: "Donate", recovery: 0, co2_saved_kg: U.rnd(1.0 * q, 1), landfill_diverted_kg: U.rnd(1.5 * q, 1), note: "Donate to schools, charities or community groups (subject to suitability checks)." },
      { action: "recycle", label: "Recycle", recovery: U.rnd(0.08 * cost * q, 2), co2_saved_kg: U.rnd(0.6 * q, 1), landfill_diverted_kg: U.rnd(2.0 * q, 1), note: "Send to a licensed recycler for material recovery." }
    ];
    const best = opts.slice().sort((a, b) => b.recovery - a.recovery)[0];
    opts.forEach((o) => { o.recommended = o === best; });
    return opts;
  };
  proto.surplusOpportunities = function () {
    const rows = [];
    for (const inv of this.inventoryRows()) {
      const available = U.num(inv.on_hand) - U.num(inv.reserved);
      const maxStock = U.num(inv.max_stock);
      const excess = U.rnd(Math.max(0, available - maxStock), 2);
      if (excess <= 0) continue;
      const product = this.product(inv.product_id);
      const opts = this._surplusOptions(product, excess, inv.unit_cost, product.sale_price);
      const rec = opts.find((o) => o.recommended) || opts[0];
      rows.push({ inventory_id: inv.id, product_id: inv.product_id, product_name: inv.product_name, sku: inv.sku, unit: inv.unit, warehouse: inv.warehouse, available: U.rnd(available, 2), max_stock: maxStock, excess_qty: excess, unit_cost: U.num(inv.unit_cost), sale_price: product.sale_price, options: opts, recommended: rec.action, best_recovery: rec.recovery, days_of_cover: U.num(inv.avg_daily_usage) > 0 ? U.rnd(available / U.num(inv.avg_daily_usage), 1) : null });
    }
    return rows.sort((a, b) => b.best_recovery - a.best_recovery);
  };
  proto.actSurplus = function (inventoryId, body) {
    body = body || {};
    const action = String(body.action || "").toLowerCase();
    if (!["resell", "reuse", "donate", "recycle"].includes(action)) throw new Error("action must be resell, reuse, donate or recycle");
    const inv = this.inventoryRows().find((i) => Number(i.id) === Number(inventoryId));
    if (!inv) throw new Error("Unknown inventory item");
    const product = this.product(inv.product_id);
    const available = U.num(inv.on_hand) - U.num(inv.reserved);
    const excess = U.rnd(Math.max(0, available - U.num(inv.max_stock)), 2);
    if (excess <= 0) return { ok: false, message: "No surplus above maximum stock at this location" };
    const raw = body.qty;
    const qty = raw === undefined || raw === null || raw === "" ? excess : Number(raw);
    if (!Number.isFinite(qty)) throw new Error("qty must be numeric");
    if (!(qty > 0)) throw new Error("qty must be greater than zero");
    if (qty > excess + 1e-9) return { ok: false, message: "Only " + excess + " surplus units available at this location" };
    const chosen = this._surplusOptions(product, qty, inv.unit_cost, product.sale_price).find((o) => o.action === action);
    const now = U.nowISO();
    const row = this.t("inventory").find((i) => Number(i.id) === Number(inventoryId));
    row.on_hand = U.num(row.on_hand) - qty; row.updated_at = now;
    const reasons = { resell: "Surplus recommerce resale", reuse: "Surplus redeployed — internal reuse", donate: "Surplus donated to community", recycle: "Surplus sent for recycling" };
    this.t("stock_movements").push({ id: this.nextId("stock_movements"), inventory_id: row.id, type: "out", qty, reference: "RECOMMERCE", reason: reasons[action], created_at: now });
    let channel = action === "resell" ? (body.channel || (product.marketplace_ok ? "eBay" : "Surplus marketplace")) : ({ reuse: "Internal transfer", donate: "Community partner", recycle: "Licensed recycler" })[action];
    const asking = action === "resell" ? U.rnd((product.sale_price || U.num(inv.unit_cost) * 1.15) * 0.6, 2) : (action === "recycle" ? U.rnd(U.num(inv.unit_cost) * 0.08, 2) : U.rnd(U.num(inv.unit_cost), 2));
    const status = { resell: "listed", reuse: "reused", donate: "donated", recycle: "recycled" }[action];
    const publish = action === "resell" && U.asBool(this.policyMap().allow_external_listings, false);
    if (action === "resell" && !publish) channel = "Internal recommerce (not published)";
    const basis = publish ? "Published via authorised channel; recovery/CO₂/landfill are modelled estimates." : "INTERNAL listing record only — not published externally (policy allow_external_listings=false); recovery/CO₂/landfill are modelled estimates.";
    const listing = this._createListing("surplus", product, qty, U.num(inv.unit_cost), asking, channel, action, inv.warehouse, inv.id, status, publish ? 1 : 0, basis);
    const ev = { resell: "SurplusResold", reuse: "SurplusReused", donate: "SurplusDonated", recycle: "SurplusRecycled" }[action];
    this.event(ev, "inventory", row.id, qty + " × " + product.name + " from " + inv.warehouse + " — " + chosen.label + " (recovery " + U.gbp(chosen.recovery) + ", CO₂ saved " + chosen.co2_saved_kg + " kg).", "success");
    this.audit("circular", "surplus." + action, "inventory", row.id, qty + " → " + listing.code);
    return { ok: true, action, label: chosen.label, qty, recovery: chosen.recovery, co2_saved_kg: chosen.co2_saved_kg, landfill_diverted_kg: chosen.landfill_diverted_kg, listing, inventory: this.inventoryView(this.inventoryRows().find((i) => i.id === row.id)) };
  };

  /* ---------------- route wrappers ---------------- */
  const origGet = proto.get, origPost = proto.post;
  proto.get = async function (path, query) {
    const u = path.replace(/^\/api\//, "").split("?")[0].split("/").filter(Boolean);
    const q = query || {};
    if (u[0] === "channels") return { ok: true, data: this.listChannels() };
    if (u[0] === "marketplace-offers") return { ok: true, data: this.listMarketplaceOffers(q.product_id ? Number(q.product_id) : null) };
    if (u[0] === "workers" && u.length === 1) return { ok: true, data: this.listWorkers() };
    if (u[0] === "labour-bookings") return { ok: true, data: this.listLabourBookings() };
    if (u[0] === "delivery-services") return { ok: true, data: this.listDeliveryServices() };
    if (u[0] === "commerce" && u[1] === "summary") return { ok: true, data: this.commerceSummary() };
    if (u[0] === "market" && u[1] === "signals") return { ok: true, data: this.listMarketSignals() };
    if (u[0] === "market" && u[1] === "advice") {
      if (q.product_id === undefined) throw new Error("product_id is required");
      return { ok: true, data: this.priceAdvice(Number(q.product_id), q.qty === undefined ? 1 : Number(q.qty), q.required_by || null, q.channel_id ? Number(q.channel_id) : null) };
    }
    if (u[0] === "fulfilment" && u[1] === "options") {
      if (q.product_id === undefined) throw new Error("product_id is required");
      return { ok: true, data: this.fulfilmentOptions(Number(q.product_id), Number(q.qty || 1), q.channel_id ? Number(q.channel_id) : null, q.required_by || null, q.lat, q.lon) };
    }
    if (u[0] === "sales-orders" && u.length === 1) return { ok: true, data: this.listSalesOrders() };
    if (u[0] === "rental-agreements" && u.length === 1) return { ok: true, data: this.listRentalAgreements() };
    if (u[0] === "subscriptions" && u.length === 1) return { ok: true, data: this.listSubscriptions() };
    if (u[0] === "contracts" && u.length === 1) return { ok: true, data: this.listContracts() };
    if (u[0] === "returns") return { ok: true, data: this.listReturns() };
    if (u[0] === "recommerce") return { ok: true, data: this.listRecommerce() };
    if (u[0] === "surplus") return { ok: true, data: this.surplusOpportunities() };
    if (u[0] === "sales-orders" && u.length === 2) { const d = this.salesOrderDetail(Number(u[1])); if (!d) throw new Error("Sales order not found"); return { ok: true, data: d }; }
    return origGet.call(this, path, query);
  };
  proto.post = async function (path, body) {
    const u = path.replace(/^\/api\//, "").split("?")[0].split("/").filter(Boolean);
    const b = body || {};
    if (u[0] === "sales-orders" && u.length === 1) return this.createSalesOrder(b);
    if (u[0] === "sales-orders" && u[2] === "fulfil") return this.fulfilSalesOrder(Number(u[1]), b);
    if (u[0] === "workers" && u[2] === "book") return this.bookWorker(Number(u[1]), b);
    if (u[0] === "workers" && u[2] === "release") return this.releaseWorker(Number(u[1]));
    if (u[0] === "rental-agreements" && u[2] === "return") return this.returnRental(Number(u[1]), b);
    if (u[0] === "subscriptions" && u[2] === "status") return this.subscriptionAction(Number(u[1]), b);
    if (u[0] === "subscriptions" && u[2] === "deliver") return this.deliverSubscription(Number(u[1]));
    if (u[0] === "contracts" && u.length === 1) return this.createContract(b);
    if (u[0] === "contracts" && u[2] === "calloff") return this.calloffContract(Number(u[1]), b);
    if (u[0] === "returns" && u.length === 1) return this.createReturn(b);
    if (u[0] === "returns" && u[2] === "approve") return this.approveReturn(Number(u[1]), b.actor);
    if (u[0] === "returns" && u[2] === "reject") return this.rejectReturn(Number(u[1]), b.actor, b.reason);
    if (u[0] === "surplus" && u[2] === "act") return this.actSurplus(Number(u[1]), b);
    return origPost.call(this, path, body);
  };
})();
