/* ASCM offline demo engine — mirrors backend/ascm (service + engines) for the in-browser demo.
   Exposes window.DemoBackend with async get(path) / post(path, body) returning API-shaped payloads. */
(function () {
  "use strict";

  const HB = ["dim_mm", "strength_rank", "strength_class", "grade_rank", "length_m", "wattage", "diameter_mm",
    "conductor_mm2", "thickness_mm", "width_mm", "depth_mm", "size_mm", "pack_qty", "pack_kg"];
  const W = { cost: 0.40, quality: 0.15, lead_time: 0.12, reliability: 0.12, risk: 0.08, sustainability: 0.06, proximity: 0.03, preference: 0.04 };
  const PW = {
    balanced: { bandwidth: 0.25, latency: 0.20, reliability: 0.25, energy: 0.15, cost: 0.15 },
    throughput: { bandwidth: 0.55, latency: 0.15, reliability: 0.20, energy: 0.05, cost: 0.05 },
    latency: { bandwidth: 0.15, latency: 0.55, reliability: 0.20, energy: 0.05, cost: 0.05 },
    reliability: { bandwidth: 0.15, latency: 0.15, reliability: 0.55, energy: 0.075, cost: 0.075 },
    energy: { bandwidth: 0.20, latency: 0.10, reliability: 0.20, energy: 0.40, cost: 0.10 },
    cost: { bandwidth: 0.20, latency: 0.10, reliability: 0.20, energy: 0.10, cost: 0.40 }
  };
  const CO2_KM = { "Van": 0.55, "Pallet freight": 0.95, "Artic freight": 1.20, "Sea freight": 0.02, "Air freight": 1.50 };
  const AVG_SPEED = 35.0;
  const ORDER_COST = 45.0, HOLDING = 0.22;

  const clone = (o) => JSON.parse(JSON.stringify(o));
  const jl = (v, d) => { if (v === null || v === undefined || v === "") return d; if (typeof v !== "string") return v; try { return JSON.parse(v); } catch (e) { return d; } };
  const num = (v, d = 0) => { const n = Number(v); return Number.isFinite(n) ? n : d; };
  const rnd = (v, p = 2) => { const m = Math.pow(10, p); return Math.round((v + Number.EPSILON) * m) / m; };
  const gbp = (v) => "£" + Number(v || 0).toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

  function nowISO() { return new Date().toISOString().slice(0, 19) + "+00:00"; }
  function todayUTC() { return new Date(new Date().toISOString().slice(0, 10) + "T00:00:00+00:00"); }
  function addDaysISO(n) { const d = new Date(Date.now() + n * 86400000); return d.toISOString().slice(0, 10); }
  function addDays(d, n) { return new Date(d.getTime() + n * 86400000); }
  function parseDate(s) {
    if (!s) return null;
    let t = String(s);
    if (/^\d{4}-\d{2}-\d{2}$/.test(t)) t += "T00:00:00+00:00";
    const d = new Date(t);
    return isNaN(d.getTime()) ? null : d;
  }
  function haversine(lat1, lon1, lat2, lon2) {
    if ([lat1, lon1, lat2, lon2].some((v) => v === null || v === undefined)) return 0;
    const R = 6371.0088, rad = Math.PI / 180;
    const p1 = lat1 * rad, p2 = lat2 * rad, dp = (lat2 - lat1) * rad, dl = (lon2 - lon1) * rad;
    const a = Math.sin(dp / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) ** 2;
    return 2 * R * Math.asin(Math.sqrt(Math.min(1, a)));
  }
  const asBool = (v, d = false) => { if (typeof v === "boolean") return v; if (v === null || v === undefined) return d; return ["1", "true", "yes", "on"].includes(String(v).trim().toLowerCase()); };
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

  /* ------------------------- pure engines ------------------------- */

  function classifyMatch(req, cand) {
    if (Number(req.id) === Number(cand.id)) return "EXACT";
    const subs = jl(cand.substitutes_for, []).map(Number);
    if (subs.includes(Number(req.id))) return "APPROVED_SUBSTITUTE";
    if (req.category !== cand.category) return "INCOMPATIBLE";
    const rs = jl(req.spec, {}), cs = jl(cand.spec, {});
    const keys = Object.keys(rs).filter((k) => HB.includes(k) && typeof rs[k] === "number");
    if (!keys.length) return "POSSIBLE_SUBSTITUTE";
    for (const k of keys) {
      const cv = cs[k];
      if (typeof cv !== "number" || cv < rs[k]) return "POSSIBLE_SUBSTITUTE";
    }
    return "COMPATIBLE";
  }

  function landedCost(offer, supplier, qty, requiredBy) {
    const today = todayUTC();
    const unit = num(offer.unit_price), q = num(qty);
    let disc = 0;
    const dmin = num(offer.discount_min_qty);
    if (dmin > 0 && q >= dmin) disc = num(offer.discount_pct);
    const goods = q * unit * (1 - disc);
    const delivery = offer.delivery_available ? num(offer.delivery_cost) : 0;
    const tax = (goods + delivery) * num(offer.tax_rate);
    const duty = goods * num(offer.duty_rate);
    const insurance = goods * num(offer.insurance_rate);
    const handling = num(offer.handling_fee);
    const delayDays = rnd(Math.max(0, (1 - num(supplier.on_time_rate, 0.9)) * num(offer.lead_time_days) * 2), 2);
    const risk = goods * 0.01 * delayDays;
    const etaDays = num(offer.lead_time_days) + num(offer.delivery_days);
    let earlyDays = 0;
    const req = parseDate(requiredBy);
    if (req) earlyDays = Math.max(0, Math.round((req - addDays(today, etaDays)) / 86400000));
    const storage = goods * 0.0008 * earlyDays;
    const total = goods + delivery + tax + duty + insurance + handling + risk + storage;
    return {
      qty: q, unit_price: rnd(unit), discount_pct: rnd(disc, 4), goods: rnd(goods), delivery: rnd(delivery),
      tax: rnd(tax), duty: rnd(duty), insurance: rnd(insurance), handling: rnd(handling), risk: rnd(risk),
      storage: rnd(storage), total: rnd(total), landed_unit: q ? rnd(total / q) : 0, eta_days: etaDays,
      expected_delay_days: delayDays, early_days: earlyDays
    };
  }

  function scoreCandidates(cands, dueDays, weights) {
    weights = weights || W;
    const feasible = cands.filter((c) => !c.excluded_reason);
    if (!feasible.length) return cands.slice().sort((a, b) => num(a.landed && a.landed.total, Infinity) - num(b.landed && b.landed.total, Infinity));
    const minLanded = Math.min(...feasible.filter((c) => c.landed.total > 0).map((c) => c.landed.total));
    const minEta = Math.min(...feasible.map((c) => c.eta_days));
    for (const c of feasible) {
      const s = c.supplier, landed = c.landed.total;
      let lead;
      if (dueDays !== null && dueDays !== undefined) {
        lead = c.eta_days <= dueDays ? 1.0 : Math.max(0, 1 - (c.eta_days - dueDays) / Math.max(dueDays, 1));
      } else {
        lead = c.eta_days > 0 ? minEta / c.eta_days : 1.0;
      }
      const comp = {
        cost: landed > 0 ? minLanded / landed : 0,
        quality: num(c.quality_score !== undefined ? c.quality_score : (c.offer && c.offer.quality_score), 0.9),
        lead_time: lead,
        reliability: num(s.on_time_rate, 0.9),
        risk: Math.max(0, 1 - num(s.risk_score, 0.1)),
        sustainability: num(s.sustainability, 0.5),
        proximity: Math.max(0, 1 - num(c.distance_km, 0) / 250),
        preference: s.preferred ? 1 : 0
      };
      let score = 0;
      for (const k of Object.keys(weights)) score += weights[k] * comp[k];
      c.score_components = {}; Object.keys(comp).forEach((k) => { c.score_components[k] = rnd(comp[k], 4); });
      c.score = rnd(score, 4);
    }
    for (const c of cands) if (c.excluded_reason) { c.score = 0; c.score_components = c.score_components || {}; }
    return cands.slice().sort((a, b) => num(b.score) - num(a.score));
  }

  function explainRecommendation(best, cands) {
    const out = [];
    const feasible = cands.filter((c) => !c.excluded_reason);
    const cheapest = feasible.length ? feasible.reduce((a, b) => a.landed.total <= b.landed.total ? a : b) : null;
    const fastest = feasible.length ? feasible.reduce((a, b) => a.eta_days <= b.eta_days ? a : b) : null;
    const s = best.supplier, landed = best.landed;
    if (cheapest) {
      const diff = landed.total - cheapest.landed.total;
      if (diff <= 0.01) out.push("Lowest total landed cost: " + gbp(landed.total) + ".");
      else out.push(gbp(diff) + " above the cheapest landed option (" + gbp(cheapest.landed.total) + " from " + cheapest.supplier.name + "), but wins on quality, reliability and risk.");
    }
    const p = best.product || {};
    out.push("Specification: " + String(best.match_level || "EXACT").replace(/_/g, " ").toLowerCase().replace(/\b\w/g, (m) => m.toUpperCase()) + " — " + (p.name || "selected product") + " (" + (p.sku || "n/a") + ").");
    out.push(s.name + " — " + Math.round(num(s.on_time_rate) * 100) + "% on-time, quality " + num(best.quality_score).toFixed(2) + ", risk score " + num(s.risk_score).toFixed(2) + ".");
    const lead = best.offer && best.offer.lead_time_days !== undefined ? best.offer.lead_time_days : (best.lead_time_days || 0);
    const del = best.offer && best.offer.delivery_days !== undefined ? best.offer.delivery_days : (best.delivery_days || 0);
    out.push("Arrives in " + best.eta_days + " day(s) via " + lead + "d lead + " + del + "d delivery; supplier is " + num(best.distance_km).toFixed(1) + " km away.");
    if (fastest && fastest !== best) out.push("Fastest option was " + fastest.supplier.name + " at " + fastest.eta_days + " day(s).");
    if (landed.discount_pct) out.push("Volume discount applied: " + Math.round(landed.discount_pct * 100) + "%.");
    out.push("Composite score " + num(best.score).toFixed(3) + " (weights: " + Object.keys(W).map((k) => k + " " + Math.round(W[k] * 100) + "%").join(", ") + ").");
    return out;
  }

  function evaluatePolicy(total, supplier, matchLevel, pm, todaySpend) {
    const autoLimit = num(pm.auto_approve_limit, 250), maxOrder = num(pm.max_order_value, 25000);
    const dailyCap = num(pm.max_daily_spend, 25000), maxRisk = num(pm.max_supplier_risk, 0.30);
    const requirePreferred = asBool(pm.require_approved_suppliers, true), allowSub = asBool(pm.allow_substitution, true);
    const checks = []; let blocked = false, approval = false;
    const chk = (rule, passed, detail) => checks.push({ rule, passed: !!passed, detail });
    const banned = !!supplier.banned;
    chk("supplier_not_blocked", !banned, banned ? "Supplier is on the blocked list" : "Supplier is not on the blocked list");
    if (banned) blocked = true;
    let ok = total <= maxOrder;
    chk("max_order_value", ok, gbp(total) + " vs maximum order £" + maxOrder.toLocaleString());
    if (!ok) blocked = true;
    const after = todaySpend + total; ok = after <= dailyCap;
    chk("daily_spend_cap", ok, gbp(after) + " of £" + dailyCap.toLocaleString() + " daily cap");
    if (!ok) approval = true;
    ok = total <= autoLimit;
    chk("auto_approve_threshold", ok, gbp(total) + " vs auto-approval limit £" + autoLimit.toLocaleString());
    if (!ok) approval = true;
    const risk = num(supplier.risk_score, 0.1); ok = risk <= maxRisk;
    chk("supplier_risk", ok, "risk " + risk.toFixed(2) + " vs max " + maxRisk.toFixed(2));
    if (!ok) approval = true;
    ok = !requirePreferred || !!supplier.preferred;
    chk("approved_supplier", ok, ok ? "On the approved/preferred supplier list" : "Not on the approved/preferred supplier list — approval needed");
    if (!ok) approval = true;
    if (matchLevel === "INCOMPATIBLE") ok = false;
    else if (matchLevel === "POSSIBLE_SUBSTITUTE") ok = allowSub;
    else ok = true;
    chk("specification", ok, String(matchLevel).replace(/_/g, " ").toLowerCase().replace(/\b\w/g, (m) => m.toUpperCase()) + (matchLevel === "POSSIBLE_SUBSTITUTE" ? " — substitution requires approval" : ""));
    if (!ok) blocked = true;
    if (matchLevel === "POSSIBLE_SUBSTITUTE") approval = true;
    return {
      decision: blocked ? "BLOCKED" : (approval ? "APPROVAL_REQUIRED" : "AUTO_APPROVED"),
      checks, reasons: checks.filter((c) => !c.passed).map((c) => c.detail), total: rnd(total)
    };
  }

  const eoq = (annualDemand, unitCost) => (annualDemand <= 0 || unitCost <= 0) ? 0 : Math.sqrt(2 * annualDemand * ORDER_COST / (unitCost * HOLDING));
  const daysCover = (available, usage) => usage <= 0 ? null : rnd(Math.max(0, available) / usage, 1);

  function proposeCore(inv, leadOverride) {
    const available = num(inv.on_hand) - num(inv.reserved);
    const reorder = num(inv.reorder_point), safety = num(inv.safety_stock), maxStock = num(inv.max_stock);
    const usage = num(inv.avg_daily_usage), lead = leadOverride !== undefined ? leadOverride : num(inv.lead_time_days);
    const unitCost = num(inv.unit_cost);
    const needs = available <= reorder;
    const gap = Math.max(0, reorder - available);
    const leadDemand = usage * lead;
    const e = eoq(usage * 365, unitCost);
    let target = Math.max(gap + leadDemand, e, 1.0);
    const cap = Math.max(0, maxStock - available);
    if (cap > 0) target = Math.min(target, cap);
    const suggested = Math.ceil(target);
    const cover = daysCover(available, usage);
    let risk = null;
    if (needs && cover !== null) risk = cover < lead + 1 ? "critical" : (cover < lead * 2 ? "high" : "moderate");
    return {
      available: rnd(available), needs_reorder: needs, gap_to_reorder: rnd(gap), lead_time_demand: rnd(leadDemand),
      eoq: rnd(e, 1), suggested_qty: suggested, days_of_cover: cover, stockout_risk: risk,
      forecast_7d: rnd(Math.max(0, usage * 7), 2), forecast_30d: rnd(Math.max(0, usage * 30), 2), lead_time_days: lead
    };
  }

  const co2 = (dist, mode) => rnd(num(dist) * (CO2_KM[mode] !== undefined ? CO2_KM[mode] : 0.75), 2);

  function optimiseRoute(start, stops, mode) {
    const remaining = stops.map((s) => Object.assign({}, s));
    let cur = { name: start.name || "Depot", lat: start.lat, lon: start.lon };
    let total = 0; const route = [];
    while (remaining.length) {
      let bi = 0, bd = Infinity;
      remaining.forEach((s, i) => { const d = haversine(cur.lat, cur.lon, s.lat, s.lon); if (d < bd) { bd = d; bi = i; } });
      const nx = remaining.splice(bi, 1)[0];
      total += bd;
      route.push({ name: nx.name || "Stop", lat: nx.lat, lon: nx.lon, leg_km: rnd(bd, 1), cumulative_km: rnd(total, 1), eta_minutes: Math.round(total / AVG_SPEED * 60) });
      cur = nx;
    }
    return {
      start: { name: start.name || "Depot" }, route, stops: route.length, total_km: rnd(total, 1),
      drive_minutes: Math.round(total / AVG_SPEED * 60), cost: rnd(total * 1.10), co2_kg: co2(total, mode || "Van"), mode: mode || "Van"
    };
  }

  function scoreProtocols(protocols, env, profile, minBw) {
    const weights = PW[profile] || PW.balanced;
    const ranked = [];
    for (const p of protocols) {
      if (!p.available || (p.layer || "link") !== "link") continue;
      const envs = jl(p.environments, ["any"]).map((x) => String(x).toLowerCase());
      if (!envs.includes("any") && !envs.includes(env)) continue;
      if (num(p.bandwidth_mbps) < minBw) continue;
      const bw = Math.max(0, num(p.bandwidth_mbps));
      const comp = {
        bandwidth: Math.min(1, Math.log10(1 + bw) / 4),
        latency: 1 / (1 + num(p.latency_ms) / 50),
        reliability: num(p.reliability, 0.9),
        energy: 1 - num(p.energy),
        cost: 1 - num(p.cost)
      };
      let score = 0; Object.keys(weights).forEach((k) => { score += weights[k] * comp[k]; });
      const c2 = {}; Object.keys(comp).forEach((k) => { c2[k] = rnd(comp[k], 3); });
      ranked.push({ id: p.id, name: p.name, family: p.family, maturity: p.maturity, bandwidth_mbps: bw, latency_ms: p.latency_ms, reliability: p.reliability, score: rnd(score, 4), components: c2 });
    }
    ranked.sort((a, b) => b.score - a.score);
    return { environment: env, profile, min_bandwidth_mbps: minBw, ranked, chain: ranked.slice(0, 3).map((r) => r.name), primary: ranked[0] || null, fallbacks: ranked.slice(1, 3) };
  }

  /* ------------------------- service mirror ------------------------- */

  class DemoBackend {
    constructor(seed) {
      this.seed = seed;
      this.reset();
    }
    reset() {
      this.db = clone(this.seed);
      delete this.db.exported_at;
      // re-baseline relative timestamps so the demo never looks stale
      const hash = {}; const now = Date.now();
      (this.db.policies || []).forEach((p) => { hash[p.key] = p.value; });
      this._seedStamp = now;
    }

    /* ---- lookups ---- */
    t(name) { return this.db[name] || []; }
    nextId(name) { return this.t(name).reduce((m, r) => Math.max(m, Number(r.id) || 0), 0) + 1; }
    product(id) {
      const p = this.t("products").find((x) => Number(x.id) === Number(id));
      return p ? this._parseProduct(p) : null;
    }
    _parseProduct(p) {
      return Object.assign({}, p, { spec: jl(p.spec, {}), certifications: jl(p.certifications, []), substitutes_for: jl(p.substitutes_for, []), required_certs: jl(p.required_certs, []), commerce_type: p.commerce_type || "materials" });
    }
    parsedProducts() { return this.t("products").map((p) => this._parseProduct(p)); }
    supplierRow(id) { return this.t("suppliers").find((s) => Number(s.id) === Number(id)) || null; }
    project(id) { return this.t("projects").find((p) => Number(p.id) === Number(id)) || null; }
    publicSupplier(s) {
      const keys = ["id", "name", "category", "city", "region", "rating", "on_time_rate", "quality_score", "risk_score", "preferred", "banned", "sustainability", "lead_time_days", "delivery", "pickup", "monthly_capacity_units"];
      const o = {}; keys.forEach((k) => { o[k] = s[k]; }); return o;
    }
    policyMap() { const m = {}; this.t("policies").forEach((p) => { m[p.key] = p.value; }); return m; }
    todaySpend() {
      const cutoff = Date.now() - 24 * 3600 * 1000; let total = 0;
      for (const o of this.t("orders")) {
        if (["rejected", "cancelled"].includes(o.status)) continue;
        const d = parseDate(o.created_at);
        if (d && d.getTime() >= cutoff) total += num(o.landed_cost);
      }
      return rnd(total);
    }
    nextPo() {
      const year = new Date().getFullYear(); let max = 0;
      for (const o of this.t("orders")) {
        const m = String(o.po_number || "").match(new RegExp("^PO-" + year + "-(\\d+)$"));
        if (m) max = Math.max(max, Number(m[1]));
      }
      return "PO-" + year + "-" + String(max + 1).padStart(4, "0");
    }
    event(type, aggregate_type, aggregate_id, message, severity) {
      this.t("events").push({ id: this.nextId("events"), type, aggregate_type, aggregate_id, severity: severity || "info", message, payload: "{}", created_at: nowISO() });
    }
    audit(actor, action, entity_type, entity_id, detail) {
      this.t("audit_log").push({ id: this.nextId("audit_log"), actor, action, entity_type, entity_id, detail, created_at: nowISO() });
    }

    /* ---- catalogue ---- */
    listSuppliers() {
      const offers = this.t("offers");
      return this.t("suppliers").map((s) => Object.assign({}, s, {
        certifications: jl(s.certifications, []),
        offer_count: offers.filter((o) => Number(o.supplier_id) === Number(s.id)).length
      })).sort((a, b) => (b.preferred - a.preferred) || (b.rating - a.rating));
    }
    listProducts() {
      return this.parsedProducts().map((p) => {
        const offs = this.t("offers").filter((o) => Number(o.product_id) === Number(p.id));
        const prices = offs.map((o) => num(o.unit_price));
        return Object.assign(p, { price_range: { min: prices.length ? Math.min(...prices) : null, max: prices.length ? Math.max(...prices) : null, offers: offs.length } });
      }).sort((a, b) => (a.category + a.name).localeCompare(b.category + b.name));
    }
    listProjects() {
      return this.t("projects").map((p) => {
        const reqs = this.t("requirements").filter((r) => Number(r.project_id) === Number(p.id));
        const spend = this.t("orders").filter((o) => Number(o.project_id) === Number(p.id) && !["rejected", "cancelled"].includes(o.status)).reduce((s, o) => s + num(o.landed_cost), 0);
        return Object.assign({}, p, { requirement_count: reqs.length, open_count: reqs.filter((r) => ["open", "procuring"].includes(r.status)).length, spend: rnd(spend) });
      }).sort((a, b) => String(a.deadline).localeCompare(String(b.deadline)));
    }
    listRequirements() {
      const rank = { open: 0, procuring: 1, ordered: 2 };
      const prank = { high: 0, medium: 1, low: 2 };
      return this.t("requirements").map((r) => {
        const p = this.product(r.product_id) || {};
        const pr = this.project(r.project_id) || {};
        const rfqs = this.t("rfqs").filter((f) => Number(f.requirement_id) === Number(r.id)).sort((a, b) => b.id - a.id);
        return Object.assign({}, r, { product_name: p.name, sku: p.sku, unit: p.unit, category: p.category, project_code: pr.code, project_name: pr.name, rfq_id: rfqs.length ? rfqs[0].id : null });
      }).sort((a, b) => (rank[a.status] !== undefined ? rank[a.status] : 9) - (rank[b.status] !== undefined ? rank[b.status] : 9)
        || (prank[a.priority] !== undefined ? prank[a.priority] : 9) - (prank[b.priority] !== undefined ? prank[b.priority] : 9)
        || String(a.required_by).localeCompare(String(b.required_by)));
    }

    /* ---- analysis ---- */
    candidateSet(product, qty, requiredBy, lat, lon, minQuality, allowSubs, maxUnit) {
      let candProducts;
      if (allowSubs) {
        candProducts = this.parsedProducts().filter((p) => Number(p.id) === Number(product.id) || p.category === product.category || (p.substitutes_for || []).map(Number).includes(Number(product.id)));
      } else {
        candProducts = [product];
      }
      const pMap = {}; candProducts.forEach((p) => { pMap[p.id] = p; });
      const ids = candProducts.map((p) => p.id);
      const sMap = {}; this.t("suppliers").forEach((s) => { sMap[s.id] = s; });
      const offers = this.t("offers").filter((o) => ids.includes(Number(o.product_id)));
      const today = todayUTC();
      const todayStr = today.toISOString().slice(0, 10);
      const cands = [];
      for (const o of offers) {
        const s = sMap[o.supplier_id], cp = pMap[o.product_id];
        if (!s || !cp) continue;
        const match = classifyMatch(product, cp);
        const distance = rnd(haversine(s.lat, s.lon, lat, lon), 1);
        const landed = landedCost(o, s, qty, requiredBy);
        const qscore = num(o.quality_score);
        let reason = null;
        const valid = o.valid_until ? String(o.valid_until).slice(0, 10) : null;
        if (s.banned) reason = "Supplier is on the blocked list";
        else if (match === "INCOMPATIBLE") reason = "Incompatible specification";
        else if (valid && valid < todayStr) reason = "Offer has expired";
        else if (qscore < minQuality) reason = "Quality " + qscore.toFixed(2) + " below minimum " + minQuality.toFixed(2);
        else if (num(o.stock_qty) < qty && !["rental", "subscription"].includes(product.commerce_type || "materials")) reason = "Insufficient stock (" + num(o.stock_qty) + " " + cp.unit + " available)";
        else if (product.cold_chain && !num(o.cold_chain)) reason = "Cold-chain capability required";
        else if (product.shelf_life_days !== null && product.shelf_life_days !== undefined && landed.eta_days > Math.max(0, num(product.shelf_life_days) - 1)) reason = "Shelf life (" + num(product.shelf_life_days) + "d) too short for delivery window (" + landed.eta_days + "d)";
        else if (maxUnit !== null && maxUnit !== undefined && num(o.unit_price) > num(maxUnit)) reason = "Unit price above maximum £" + num(maxUnit).toLocaleString();
        const pub = this.publicSupplier(s); pub.rating = num(s.rating, 4.3);
        cands.push({
          offer_id: o.id, offer: o, supplier: pub, product: cp, supplier_id: s.id, product_id: cp.id,
          match_level: match, distance_km: distance, eta_days: landed.eta_days, quality_score: qscore,
          landed, feasible: reason === null, excluded_reason: reason,
          source: "supplier", source_id: o.id, source_name: s.name, meta: {}
        });
      }
      if (typeof this._extraCandidates === "function") {
        const extras = this._extraCandidates(product, qty, requiredBy, lat, lon, today, minQuality, maxUnit);
        if (extras && extras.length) for (const ex of extras) cands.push(ex);
      }
      let dueDays = null;
      const rd = parseDate(requiredBy);
      if (rd) dueDays = Math.round((rd - today) / 86400000);
      const scored = scoreCandidates(cands, dueDays);
      let rank = 0;
      for (const c of scored) { if (!c.excluded_reason) { rank += 1; c.rank = rank; } else c.rank = null; }
      return scored;
    }

    analyzeRequirement(reqId) {
      const req = this.t("requirements").find((r) => Number(r.id) === Number(reqId));
      if (!req) return null;
      const product = this.product(req.product_id), project = this.project(req.project_id);
      const pm = this.policyMap();
      const minQ = req.min_quality !== null && req.min_quality !== undefined ? num(req.min_quality) : num(pm.default_min_quality, 0.8);
      const lat = project ? project.lat : 53.4808, lon = project ? project.lon : -2.2426;
      const cands = this.candidateSet(product, num(req.qty), req.required_by, lat, lon, minQ, true, req.max_unit_price);
      const feasible = cands.filter((c) => !c.excluded_reason);
      const best = feasible[0] || null;
      const explain = best ? explainRecommendation(best, cands) : [];
      const totals = feasible.map((c) => c.landed.total);
      const matchCounts = {}; cands.forEach((c) => { matchCounts[c.match_level] = (matchCounts[c.match_level] || 0) + 1; });
      const trace = [
        { agent: "RequirementAgent", status: "done", summary: "Validated " + num(req.qty) + " " + product.unit + " of " + product.name + " for " + (project ? project.code : "—") + " by " + req.required_by + "." },
        { agent: "ProductMatchingAgent", status: "done", summary: "Checked " + cands.length + " offers across " + new Set(cands.map((c) => c.product_id)).size + " products — " + Object.keys(matchCounts).map((k) => k.replace(/_/g, " ").toLowerCase() + " " + matchCounts[k]).join(", ") + "." },
        { agent: "SupplierDiscoveryAgent", status: "done", summary: "Discovered " + new Set(cands.map((c) => c.supplier_id)).size + " suppliers; " + new Set(feasible.map((c) => c.supplier_id)).size + " eligible after filters." },
        { agent: "QualityAgent", status: "done", summary: "Minimum quality " + minQ.toFixed(2) + "; " + cands.filter((c) => (c.excluded_reason || "").includes("Quality")).length + " offer(s) excluded on quality." },
        { agent: "PriceIntelligenceAgent", status: "done", summary: totals.length ? "Total landed cost computed for " + cands.length + " offers — lowest " + gbp(Math.min(...totals)) + ", highest " + gbp(Math.max(...totals)) + "." : "No feasible landed-cost calculations." },
        { agent: "RiskAgent", status: "done", summary: "Expected-delay cost, on-time reliability and supplier risk included in scoring." },
        { agent: "ProcurementAgent", status: best ? "done" : "blocked", summary: best ? "Recommended " + best.supplier.name + " at " + gbp(best.landed.total) + " landed (score " + best.score.toFixed(3) + ")." : "No feasible offer — relax quality, widen the search or raise stock." }
      ];
      return {
        requirement: Object.assign({}, req, { product_name: product.name, sku: product.sku, unit: product.unit, category: product.category, project_code: project ? project.code : null, project_name: project ? project.name : null, site_address: project ? project.site_address : null }),
        product, project, candidates: cands, excluded: cands.filter((c) => c.excluded_reason), recommended: best, explain, agent_trace: trace,
        min_quality: minQ, match_counts: matchCounts,
        savings: {
          vs_worst: totals.length ? rnd(Math.max(...totals) - Math.min(...totals)) : 0,
          vs_cheapest: best ? rnd(best.landed.total - Math.min(...totals)) : 0,
          recommended_total: best ? best.landed.total : null, cheapest_total: totals.length ? Math.min(...totals) : null
        },
        assumptions: { delay_cost_rate_per_day: 0.01, storage_rate_per_day: 0.0008, weights: W }
      };
    }

    createRequirement(body) {
      const project = this.project(body.project_id); const product = this.product(body.product_id);
      if (!project || !product) throw new Error("Unknown project or product");
      const qty = Number(body.qty);
      if (!(qty > 0)) throw new Error("qty must be greater than zero");
      const pm = this.policyMap();
      const row = {
        id: this.nextId("requirements"), project_id: Number(body.project_id), product_id: Number(body.product_id), qty,
        required_by: body.required_by || addDaysISO(7), max_unit_price: body.max_unit_price || null,
        min_quality: body.min_quality !== undefined && body.min_quality !== null && body.min_quality !== "" ? num(body.min_quality) : num(pm.default_min_quality, 0.8),
        priority: body.priority || "medium", status: "open", notes: (body.notes || "").trim() || null, created_at: nowISO()
      };
      this.t("requirements").push(row);
      this.event("RequirementCreated", "requirement", row.id, "Requirement created: " + qty + " × " + product.name + " for " + project.code + ".", "info");
      this.audit("user", "requirement.create", "requirement", row.id, "qty " + qty);
      return this.analyzeRequirement(row.id);
    }

    /* ---- RFQ ---- */
    bidView(b, s, p, project, scored) {
      const sc = scored[b.id] || {};
      return {
        id: b.id, rfq_id: b.rfq_id, supplier_id: b.supplier_id, supplier: this.publicSupplier(s), offer_id: b.offer_id,
        product_id: b.product_id, product_name: p.name, unit: p.unit,
        unit_price: num(b.unit_price), qty: num(b.qty), lead_time_days: num(b.lead_time_days), delivery_cost: num(b.delivery_cost),
        delivery_days: num(b.delivery_days), quality_score: num(b.quality_score), match_level: b.match_level,
        landed_total: rnd(num(b.landed_total)), landed: jl(b.landed_breakdown, {}),
        eta_days: num(b.lead_time_days) + num(b.delivery_days), status: b.status, notes: b.notes, submitted_at: b.submitted_at,
        score: sc.score !== undefined ? sc.score : null, score_components: sc.score_components || {}
      };
    }
    rfqDetail(rfqId) {
      const rfq = this.t("rfqs").find((r) => Number(r.id) === Number(rfqId));
      if (!rfq) return null;
      const product = this.product(rfq.product_id), project = this.project(rfq.project_id);
      const raw = this.t("bids").filter((b) => Number(b.rfq_id) === Number(rfqId)).sort((a, b) => num(a.landed_total) - num(b.landed_total) || a.id - b.id);
      const cands = [];
      for (const b of raw) {
        if (!["received", "approved", "awarded"].includes(b.status)) continue;
        const s = this.supplierRow(b.supplier_id); const p = this.product(b.product_id);
        if (!s || !p) continue;
        const distance = project ? rnd(haversine(s.lat, s.lon, project.lat, project.lon), 1) : 0;
        cands.push({ bid_id: b.id, supplier: this.publicSupplier(s), product: p, offer: {}, supplier_id: s.id, product_id: p.id, match_level: b.match_level, distance_km: distance, eta_days: num(b.lead_time_days) + num(b.delivery_days), quality_score: num(b.quality_score), landed: { total: num(b.landed_total) }, feasible: true, excluded_reason: null });
      }
      let dueDays = null; const td = parseDate(rfq.target_delivery);
      if (td) dueDays = Math.round((td - todayUTC()) / 86400000);
      scoreCandidates(cands, dueDays);
      const scored = {}; cands.forEach((c) => { scored[c.bid_id] = c; });
      const bids = raw.map((b) => this.bidView(b, this.supplierRow(b.supplier_id), this.product(b.product_id), project, scored));
      const active = bids.filter((b) => ["received", "approved", "awarded"].includes(b.status));
      let cheapest = null, rec = null;
      active.forEach((b) => { if (!cheapest || b.landed_total < cheapest.landed_total) cheapest = b; if (!rec || num(b.score) > num(rec.score)) rec = b; });
      bids.forEach((b) => { b.is_cheapest = !!cheapest && b.id === cheapest.id; b.is_recommended = !!rec && b.id === rec.id; });
      const potential = active.length > 1 ? rnd(Math.max(...active.map((b) => b.landed_total)) - Math.min(...active.map((b) => b.landed_total))) : 0;
      return {
        rfq: Object.assign({}, rfq, { product_name: product.name, sku: product.sku, unit: product.unit, project_code: project ? project.code : null, project_name: project ? project.name : null, site_address: project ? project.site_address : null }),
        product, project, bids, invited_suppliers: new Set(bids.map((b) => b.supplier_id)).size, bid_count: active.length,
        cheapest_bid_id: cheapest ? cheapest.id : null, recommended_bid_id: rec ? rec.id : null, potential_savings: potential
      };
    }
    listRfqs() {
      return this.t("rfqs").slice().sort((a, b) => b.id - a.id).map((r) => {
        const d = this.rfqDetail(r.id);
        const active = d.bids.filter((b) => ["received", "approved", "awarded"].includes(b.status));
        const ch = active.find((b) => b.is_cheapest) || null, rec = active.find((b) => b.is_recommended) || null;
        return Object.assign({}, d.rfq, {
          invited_suppliers: d.invited_suppliers, bid_count: d.bid_count,
          cheapest_total: ch ? ch.landed_total : null, cheapest_supplier: ch ? ch.supplier.name : null, cheapest_unit_price: ch ? ch.unit_price : null,
          recommended_total: rec ? rec.landed_total : null, recommended_supplier: rec ? rec.supplier.name : null, potential_savings: d.potential_savings
        });
      });
    }
    createRfq(reqId) {
      const req = this.t("requirements").find((r) => Number(r.id) === Number(reqId));
      if (!req) throw new Error("Unknown requirement");
      const existing = this.t("rfqs").find((f) => Number(f.requirement_id) === Number(reqId) && f.status === "open");
      if (existing) return this.rfqDetail(existing.id);
      const analysis = this.analyzeRequirement(reqId);
      if (!analysis || !analysis.recommended) throw new Error("No feasible supplier offers — cannot create an RFQ");
      const per = {};
      analysis.candidates.forEach((c) => { if (!c.excluded_reason && c.source === "supplier" && c.supplier_id && !per[c.supplier_id]) per[c.supplier_id] = c; });
      if (!Object.keys(per).length) throw new Error("No supplier offers are eligible for an RFQ — use the Commerce workspace fulfilment options instead");
      const nextId = this.nextId("rfqs");
      const rfq = { id: nextId, code: "RFQ-" + (1000 + nextId), requirement_id: Number(reqId), project_id: req.project_id, product_id: req.product_id, qty: req.qty, target_delivery: req.required_by, status: "open", awarded_bid_id: null, awarded_supplier_id: null, created_at: nowISO(), closed_at: null };
      this.t("rfqs").push(rfq);
      Object.keys(per).forEach((sid) => {
        const c = per[sid], o = c.offer;
        this.t("bids").push({ id: this.nextId("bids"), rfq_id: rfq.id, supplier_id: Number(sid), offer_id: o.id, product_id: o.product_id, unit_price: o.unit_price, qty: req.qty, lead_time_days: o.lead_time_days, delivery_cost: o.delivery_cost, delivery_days: o.delivery_days, quality_score: o.quality_score, match_level: c.match_level, landed_total: c.landed.total, landed_breakdown: JSON.stringify(c.landed), status: "received", notes: "Initial quotation", submitted_at: nowISO() });
      });
      if (req.status === "open") req.status = "procuring";
      this.event("RFQOpened", "rfq", rfq.id, rfq.code + " opened for " + req.qty + " " + analysis.product.unit + " " + analysis.product.name + "; " + Object.keys(per).length + " suppliers invited.", "info");
      this.audit("procurement_agent", "rfq.create", "rfq", rfq.id, "requirement #" + reqId);
      return this.rfqDetail(rfq.id);
    }
    simulateBid(rfqId) {
      const rfq = this.t("rfqs").find((r) => Number(r.id) === Number(rfqId));
      if (!rfq) throw new Error("Unknown RFQ");
      if (rfq.status !== "open") throw new Error("RFQ is closed");
      const detail = this.rfqDetail(rfqId);
      const active = detail.bids.filter((b) => b.status === "received");
      if (!active.length) throw new Error("No active bids to revise");
      const cheapest = active.reduce((a, b) => a.landed_total <= b.landed_total ? a : b);
      let pool = active.filter((b) => b.supplier_id !== cheapest.supplier_id);
      if (!pool.length) pool = active;
      const pick = pool[Math.floor(Math.random() * pool.length)];
      const orig = this.t("offers").find((o) => Number(o.id) === Number(pick.offer_id));
      const sup = this.supplierRow(pick.supplier_id);
      if (!orig || !sup) throw new Error("Cannot revise bid — original offer missing");
      const floor = num(orig.unit_price) * 0.72;
      const proposed = rnd(Math.max(floor, cheapest.unit_price * (0.955 + Math.random() * 0.037)));
      let lead = num(orig.lead_time_days), newUnit = pick.unit_price, note;
      if (proposed < pick.unit_price - 0.01) { newUnit = proposed; note = "Revised bid — price improved"; }
      else { lead = Math.max(1, pick.lead_time_days - 1); note = "Revised bid — expedited lead time"; }
      const simOffer = Object.assign({}, orig, { unit_price: newUnit, lead_time_days: lead });
      const landed = landedCost(simOffer, sup, rfq.qty, rfq.target_delivery);
      pick.status = "superseded";
      const oldRow = this.t("bids").find((b) => Number(b.id) === Number(pick.id)); if (oldRow) oldRow.status = "superseded";
      const newId = this.nextId("bids");
      this.t("bids").push({ id: newId, rfq_id: rfq.id, supplier_id: pick.supplier_id, offer_id: pick.offer_id, product_id: pick.product_id, unit_price: newUnit, qty: rfq.qty, lead_time_days: lead, delivery_cost: orig.delivery_cost, delivery_days: orig.delivery_days, quality_score: orig.quality_score, match_level: pick.match_level, landed_total: landed.total, landed_breakdown: JSON.stringify(landed), status: "received", notes: note, submitted_at: nowISO() });
      this.event("BidReceived", "rfq", rfq.id, sup.name + " submitted a revised bid at " + gbp(newUnit) + " (" + note.toLowerCase() + ") — landed " + gbp(landed.total) + ".", "info");
      this.audit("supplier", "bid.submit", "rfq", rfq.id, "bid #" + newId + " £" + newUnit);
      const out = this.rfqDetail(rfqId);
      out.new_bid_id = newId;
      out.new_bid_supplier = sup.name;
      out.new_bid_message = sup.name + ": " + gbp(newUnit) + "/" + detail.product.unit + " — " + note;
      return out;
    }

    /* ---- orders ---- */
    orderView(o) {
      const s = this.supplierRow(o.supplier_id) || {}, p = this.product(o.product_id) || {}, pr = this.project(o.project_id) || {};
      const a = this.t("approvals").find((x) => Number(x.order_id) === Number(o.id));
      return Object.assign({}, o, {
        landed_breakdown: jl(o.landed_breakdown, {}), supplier_name: s.name, product_name: p.name, unit: p.unit, category: p.category,
        project_code: pr.code, project_name: pr.name, approval_status: a ? a.status : null, approval_reason: a ? a.reason : null, approval_id: a ? a.id : null
      });
    }
    getOrder(id) { const o = this.t("orders").find((x) => Number(x.id) === Number(id)); return o ? this.orderView(o) : null; }
    listOrders() {
      return this.t("orders").slice().sort((a, b) => String(b.created_at).localeCompare(String(a.created_at))).map((o) => this.orderView(o));
    }
    createShipment(order, supplier, project, breakdown) {
      const weight = Math.max(10, rnd(num(order.qty) * 12, 1));
      const mode = weight <= 1500 ? "Van" : "Pallet freight";
      const carrier = mode === "Van" ? (supplier.name.split(" ")[0] + " Fleet") : "PalletLine";
      let distance = 12, destination = "Central Yard — Manchester";
      if (project && project.lat !== null && supplier.lat !== null) {
        distance = rnd(haversine(supplier.lat, supplier.lon, project.lat, project.lon), 1);
        destination = project.site_address;
      }
      const eta = addDaysISO(num(breakdown.eta_days, 3));
      const tracking = "ASC-" + String(order.id).padStart(4, "0") + "-" + (100 + Math.floor(Math.random() * 900));
      const id = this.nextId("shipments");
      this.t("shipments").push({ id, tracking_no: tracking, order_id: order.id, supplier_id: order.supplier_id, project_id: order.project_id, carrier, mode, origin: supplier.city, destination, status: "scheduled", distance_km: distance, weight_kg: weight, cost: rnd(num(breakdown.delivery)), co2_kg: co2(distance, mode), progress: 0, eta, delay_reason: null, created_at: nowISO() });
      this.event("ShipmentDispatched", "shipment", id, tracking + " scheduled with " + carrier + " from " + supplier.city + " — ETA " + eta + ".", "info");
      return id;
    }
    awardRfq(rfqId, bidId) {
      const rfq = this.t("rfqs").find((r) => Number(r.id) === Number(rfqId));
      if (!rfq) throw new Error("Unknown RFQ");
      if (rfq.status !== "open") throw new Error("RFQ is already closed");
      const bid = this.t("bids").find((b) => Number(b.id) === Number(bidId) && Number(b.rfq_id) === Number(rfqId));
      if (!bid || bid.status !== "received") throw new Error("Bid is not available for award");
      const supplier = this.supplierRow(bid.supplier_id), project = this.project(rfq.project_id);
      const pol = evaluatePolicy(num(bid.landed_total), supplier, bid.match_level, this.policyMap(), this.todaySpend());
      if (pol.decision === "BLOCKED") return { ok: false, message: "Award blocked by policy", policy: pol };
      const breakdown = jl(bid.landed_breakdown, {});
      const po = this.nextPo();
      const status = pol.decision === "AUTO_APPROVED" ? "approved" : "pending_approval";
      const eta = addDaysISO(num(breakdown.eta_days, 3));
      const orderId = this.nextId("orders");
      const order = { id: orderId, po_number: po, rfq_id: rfq.id, bid_id: bid.id, requirement_id: rfq.requirement_id, project_id: rfq.project_id, supplier_id: bid.supplier_id, product_id: bid.product_id, qty: rfq.qty, unit_price: bid.unit_price, landed_cost: bid.landed_total, landed_breakdown: bid.landed_breakdown, match_level: bid.match_level, status, approval_required: status === "pending_approval" ? 1 : 0, approved_by: status === "approved" ? "policy: auto-approved" : null, created_at: nowISO(), eta, received_at: null, notes: "Awarded from RFQ " + rfq.code };
      this.t("orders").push(order);
      rfq.status = "awarded"; rfq.awarded_bid_id = bid.id; rfq.awarded_supplier_id = bid.supplier_id; rfq.closed_at = nowISO();
      bid.status = "awarded";
      this.t("bids").forEach((b) => { if (Number(b.rfq_id) === rfq.id && b.id !== bid.id && b.status === "received") b.status = "declined"; });
      if (rfq.requirement_id) { const r = this.t("requirements").find((x) => Number(x.id) === Number(rfq.requirement_id)); if (r) r.status = "ordered"; }
      if (status === "approved") {
        this.createShipment(order, supplier, project, breakdown);
        this.event("PurchaseOrderApproved", "order", orderId, po + " auto-approved by policy after " + rfq.code + " award.", "success");
      } else {
        this.t("approvals").push({ id: this.nextId("approvals"), order_id: orderId, reason: pol.reasons.join("; "), status: "pending", requested_by: "Procurement Agent", decided_by: null, decided_at: null, notes: null, created_at: nowISO() });
        this.event("PurchaseOrderCreated", "order", orderId, po + " raised from " + rfq.code + " — awaiting approval (" + pol.reasons.join("; ") + ").", "warning");
      }
      this.event("RFQAwarded", "rfq", rfq.id, rfq.code + " awarded to " + supplier.name + " at " + gbp(bid.landed_total) + " landed.", "success");
      this.audit("procurement_agent", "rfq.award", "rfq", rfq.id, "bid #" + bid.id + " → " + po);
      return { ok: true, order: this.getOrder(orderId), policy: pol };
    }
    approveOrder(orderId, actor) {
      actor = actor || "J. Powell";
      const o = this.t("orders").find((x) => Number(x.id) === Number(orderId));
      if (!o) throw new Error("Unknown order");
      if (o.status !== "pending_approval") return { ok: false, message: "Order is '" + o.status + "', not awaiting approval" };
      o.status = "approved"; o.approved_by = actor;
      this.t("approvals").forEach((a) => { if (Number(a.order_id) === Number(orderId) && a.status === "pending") { a.status = "approved"; a.decided_by = actor; a.decided_at = nowISO(); } });
      const sup = this.supplierRow(o.supplier_id), proj = this.project(o.project_id);
      this.createShipment(o, sup, proj, jl(o.landed_breakdown, {}));
      this.event("PurchaseOrderApproved", "order", o.id, o.po_number + " approved by " + actor + ".", "success");
      this.audit(actor, "order.approve", "order", o.id, o.po_number);
      return { ok: true, order: this.getOrder(o.id) };
    }
    rejectOrder(orderId, actor, reason) {
      actor = actor || "J. Powell"; reason = reason || "Rejected by approver";
      const o = this.t("orders").find((x) => Number(x.id) === Number(orderId));
      if (!o) throw new Error("Unknown order");
      if (!["pending_approval", "approved"].includes(o.status)) return { ok: false, message: "Order is '" + o.status + "' and cannot be rejected" };
      o.status = "rejected";
      this.t("approvals").forEach((a) => { if (Number(a.order_id) === Number(orderId) && a.status === "pending") { a.status = "rejected"; a.decided_by = actor; a.decided_at = nowISO(); a.notes = reason; } });
      this.event("PurchaseOrderRejected", "order", o.id, o.po_number + " rejected by " + actor + ": " + reason, "warning");
      this.audit(actor, "order.reject", "order", o.id, reason);
      return { ok: true, order: this.getOrder(o.id) };
    }
    receiveOrder(orderId) {
      const o = this.t("orders").find((x) => Number(x.id) === Number(orderId));
      if (!o) throw new Error("Unknown order");
      if (!["approved", "in_transit"].includes(o.status)) return { ok: false, message: "Order is '" + o.status + "' and cannot be received" };
      o.status = "delivered"; o.received_at = nowISO();
      let inv = this.t("inventory").filter((i) => Number(i.product_id) === Number(o.product_id)).sort((a, b) => (String(b.warehouse).startsWith("Central") ? 1 : 0) - (String(a.warehouse).startsWith("Central") ? 1 : 0) || a.id - b.id)[0];
      let invId;
      if (inv) { inv.on_hand = num(inv.on_hand) + num(o.qty); inv.updated_at = nowISO(); invId = inv.id; }
      else { invId = this.nextId("inventory"); this.t("inventory").push({ id: invId, product_id: o.product_id, warehouse: "Central Yard — Manchester", lat: 53.4808, lon: -2.2426, on_hand: o.qty, reserved: 0, reorder_point: 0, safety_stock: 0, max_stock: num(o.qty) * 3, unit_cost: o.unit_price, avg_daily_usage: 1, lead_time_days: 3, updated_at: nowISO() }); }
      this.t("stock_movements").push({ id: this.nextId("stock_movements"), inventory_id: invId, type: "in", qty: num(o.qty), reference: o.po_number, reason: "Goods receipt", created_at: nowISO() });
      this.t("shipments").forEach((s) => { if (Number(s.order_id) === Number(o.id)) { s.status = "delivered"; s.progress = 1; } });
      if (o.requirement_id) { const r = this.t("requirements").find((x) => Number(x.id) === Number(o.requirement_id)); if (r) r.status = "fulfilled"; }
      const p = this.product(o.product_id) || {};
      this.event("DeliveryCompleted", "order", o.id, o.po_number + " received into stock (+" + num(o.qty) + " " + (p.unit || "units") + ").", "success");
      this.audit("warehouse", "order.receive", "order", o.id, o.po_number);
      return { ok: true, order: this.getOrder(o.id), inventory_id: invId };
    }
    listApprovals() {
      return this.t("approvals").map((a) => {
        const o = this.t("orders").find((x) => Number(x.id) === Number(a.order_id)) || {};
        const s = this.supplierRow(o.supplier_id) || {}, p = this.product(o.product_id) || {};
        return Object.assign({}, a, { po_number: o.po_number, landed_cost: o.landed_cost, qty: o.qty, product_id: o.product_id, project_id: o.project_id, supplier_name: s.name, product_name: p.name, unit: p.unit });
      }).sort((a, b) => ((a.status === "pending" ? 0 : 1) - (b.status === "pending" ? 0 : 1)) || String(b.created_at).localeCompare(String(a.created_at)));
    }

    /* ---- inventory ---- */
    inventoryRows() {
      return this.t("inventory").map((i) => { const p = this.product(i.product_id) || {}; return Object.assign({}, i, { product_name: p.name, sku: p.sku, unit: p.unit, category: p.category, brand: p.brand }); });
    }
    inventoryView(inv) {
      const core = proposeCore(inv); const available = core.available;
      const reorder = num(inv.reorder_point);
      return Object.assign({}, inv, {
        available, value: rnd(num(inv.on_hand) * num(inv.unit_cost)),
        health: reorder > 0 ? rnd(Math.min(1, available / reorder * 0.75), 3) : 1,
        status: available <= reorder ? "reorder" : (available <= reorder * 1.5 ? "watch" : "ok"), core
      });
    }
    listInventory() { return this.inventoryRows().map((i) => this.inventoryView(i)); }
    bestSupply(product, qty, lat, lon, requiredBy) {
      const cands = this.candidateSet(product, qty, requiredBy || null, lat, lon, 0, false, null);
      cands.forEach((c) => { if (!c.excluded_reason && num(c.quality_score) < 0.70) { c.excluded_reason = "Quality below replenishment floor 0.70"; c.feasible = false; c.rank = null; c.score = 0; } });
      const feasible = cands.filter((c) => !c.excluded_reason).sort((a, b) => num(b.score) - num(a.score));
      return { cands, best: feasible[0] || null };
    }
    proposalFor(invRow, pm, spend) {
      pm = pm || this.policyMap(); spend = spend === undefined ? this.todaySpend() : spend;
      const view = this.inventoryView(invRow), core = view.core;
      if (!core.needs_reorder) return null;
      const product = this.product(view.product_id);
      const res = this.bestSupply(product, core.suggested_qty, view.lat, view.lon);
      const feasible = res.cands.filter((c) => !c.excluded_reason);
      const mode = String(pm.automation_mode || "approval_required");
      const autoLimit = num(pm.auto_approve_limit, 250);
      const prop = {
        inventory_id: view.id, product_id: view.product_id, product_name: view.product_name, sku: view.sku, unit: view.unit, category: view.category,
        warehouse: view.warehouse, on_hand: view.on_hand, reserved: view.reserved, available: view.available, reorder_point: view.reorder_point,
        safety_stock: view.safety_stock, max_stock: view.max_stock, avg_daily_usage: view.avg_daily_usage, unit_cost: view.unit_cost,
        gap_to_reorder: core.gap_to_reorder, lead_time_demand: core.lead_time_demand, eoq: core.eoq, suggested_qty: core.suggested_qty,
        days_of_cover: core.days_of_cover, stockout_risk: core.stockout_risk, forecast_7d: core.forecast_7d, forecast_30d: core.forecast_30d,
        lead_time_days: core.lead_time_days, automation_mode: mode, best_supply: null, landed: null, action: null, policy_preview: null, savings_vs_worst: 0, urgency_score: 0
      };
      if (res.best) {
        const b = res.best, total = b.landed.total;
        const sup = this.supplierRow(b.supplier_id);
        const preview = evaluatePolicy(total, sup, b.match_level, pm, spend);
        let action;
        if (mode === "manual") action = "MANUAL_REVIEW";
        else if (mode === "recommend") action = "RECOMMENDATION";
        else if (mode === "approval_required") action = "APPROVAL_REQUIRED";
        else if (mode === "auto_limit") action = (total <= autoLimit && preview.decision !== "BLOCKED") ? "AUTO_APPROVED" : (preview.decision === "BLOCKED" ? "BLOCKED" : "APPROVAL_REQUIRED");
        else if (mode === "full_auto") action = preview.decision === "BLOCKED" ? "BLOCKED" : "AUTO_APPROVED";
        else action = "APPROVAL_REQUIRED";
        prop.best_supply = { supplier_id: b.supplier_id, supplier: b.supplier, offer_id: b.offer_id, product_id: b.product_id, product_name: b.product.name, unit_price: b.offer.unit_price, eta_days: b.eta_days, match_level: b.match_level, distance_km: b.distance_km, score: b.score };
        prop.landed = b.landed; prop.action = action; prop.policy_preview = preview;
        prop.savings_vs_worst = feasible.length > 1 ? rnd(Math.max(...feasible.map((c) => c.landed.total)) - total) : 0;
      } else prop.action = "NO_SUPPLY";
      const cover = core.days_of_cover; let urgency = 0;
      if (cover !== null) urgency = Math.max(0, 100 - Math.round(Math.min(100, cover / Math.max(core.lead_time_days, 1) * 50)));
      if (core.available <= 0) urgency = 100;
      prop.urgency_score = urgency;
      return prop;
    }
    inventoryProposals() {
      const pm = this.policyMap(), spend = this.todaySpend(); const out = [];
      this.inventoryRows().forEach((r) => { const p = this.proposalFor(r, pm, spend); if (p) out.push(p); });
      const order = { critical: 0, high: 1, moderate: 2 };
      out.sort((a, b) => ((order[a.stockout_risk] !== undefined ? order[a.stockout_risk] : 3) - (order[b.stockout_risk] !== undefined ? order[b.stockout_risk] : 3)) || (b.urgency_score - a.urgency_score));
      return out;
    }
    replenish(inventoryId) {
      const inv = this.t("inventory").find((i) => Number(i.id) === Number(inventoryId));
      if (!inv) throw new Error("Unknown inventory item");
      const row = this.inventoryRows().find((i) => Number(i.id) === Number(inventoryId));
      const prop = this.proposalFor(row);
      if (!prop) return { ok: false, message: "Stock is above the reorder point — no replenishment needed" };
      if (prop.action === "NO_SUPPLY") return { ok: false, message: "No feasible supplier offer for this product" };
      if (prop.action === "BLOCKED") return { ok: false, message: "Blocked by policy", policy: prop.policy_preview };
      const best = prop.best_supply, landed = prop.landed, auto = prop.action === "AUTO_APPROVED";
      const po = this.nextPo(), eta = addDaysISO(num(landed.eta_days));
      const orderId = this.nextId("orders");
      const order = { id: orderId, po_number: po, rfq_id: null, bid_id: null, requirement_id: null, project_id: null, supplier_id: best.supplier_id, product_id: row.product_id, qty: prop.suggested_qty, unit_price: best.unit_price, landed_cost: landed.total, landed_breakdown: JSON.stringify(landed), match_level: best.match_level, status: auto ? "approved" : "pending_approval", approval_required: auto ? 0 : 1, approved_by: auto ? "policy: auto-replenishment" : null, created_at: nowISO(), eta, received_at: null, notes: "Auto-replenishment: " + prop.warehouse + " below reorder point" };
      this.t("orders").push(order);
      if (auto) {
        this.createShipment(order, this.supplierRow(best.supplier_id), null, landed);
        this.event("InventoryReplenishmentOrdered", "order", orderId, po + " auto-created for " + prop.suggested_qty + " " + prop.unit + " " + prop.product_name + " — landed " + gbp(landed.total) + ".", "success");
      } else {
        this.t("approvals").push({ id: this.nextId("approvals"), order_id: orderId, reason: prop.policy_preview.reasons.join("; ") || "Replenishment policy requires approval", status: "pending", requested_by: "Replenishment Agent", decided_by: null, decided_at: null, notes: null, created_at: nowISO() });
        this.event("PurchaseOrderCreated", "order", orderId, po + " raised for " + prop.suggested_qty + " " + prop.unit + " " + prop.product_name + " — awaiting approval.", "warning");
      }
      this.audit("replenishment_agent", "inventory.replenish", "inventory", Number(inventoryId), prop.suggested_qty + " units → " + po);
      return { ok: true, order: this.getOrder(orderId), approval_required: !auto, proposal: prop };
    }
    adjustInventory(inventoryId, delta, reason) {
      const inv = this.t("inventory").find((i) => Number(i.id) === Number(inventoryId));
      if (!inv) throw new Error("Unknown inventory item");
      delta = Number(delta); if (!Number.isFinite(delta)) throw new Error("delta must be a number");
      inv.on_hand = Math.max(0, num(inv.on_hand) + delta); inv.updated_at = nowISO();
      this.t("stock_movements").push({ id: this.nextId("stock_movements"), inventory_id: inv.id, type: delta >= 0 ? "in" : "out", qty: Math.abs(delta), reference: "MANUAL", reason: reason || "Manual adjustment", created_at: nowISO() });
      const row = this.inventoryRows().find((i) => Number(i.id) === Number(inventoryId));
      const view = this.inventoryView(row);
      if (view.available <= num(inv.reorder_point)) this.event("InventoryLow", "inventory", inv.id, row.product_name + " at " + row.warehouse + " below reorder point (available " + view.available + " vs " + inv.reorder_point + ").", "warning");
      this.audit("user", "inventory.adjust", "inventory", inv.id, "delta " + delta + ": " + (reason || ""));
      return { ok: true, inventory: view };
    }
    stockMovements(inventoryId, limit) {
      limit = limit || 40;
      const rows = this.t("stock_movements").filter((m) => !inventoryId || Number(m.inventory_id) === Number(inventoryId)).slice().sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)));
      return rows.slice(0, limit).map((m) => { const inv = this.t("inventory").find((i) => Number(i.id) === Number(m.inventory_id)) || {}; const p = this.product(inv.product_id) || {}; return Object.assign({}, m, { product_name: p.name, unit: p.unit, warehouse: inv.warehouse }); });
    }

    /* ---- logistics ---- */
    listShipments() {
      const rank = { delayed: 0, in_transit: 1, scheduled: 2 };
      return this.t("shipments").map((s) => {
        const sup = this.supplierRow(s.supplier_id) || {}, pr = this.project(s.project_id) || {}, o = this.t("orders").find((x) => Number(x.id) === Number(s.order_id)) || {};
        return Object.assign({}, s, { supplier_name: sup.name, project_code: pr.code, project_name: pr.name, po_number: o.po_number, order_value: o.landed_cost });
      }).sort((a, b) => ((rank[a.status] !== undefined ? rank[a.status] : 3) - (rank[b.status] !== undefined ? rank[b.status] : 3)) || String(a.eta).localeCompare(String(b.eta)));
    }
    routePlan(body) { return optimiseRoute(body.start || { name: "Central Yard — Manchester", lat: 53.4808, lon: -2.2426 }, body.stops || [], body.mode || "Van"); }

    /* ---- robots / devices / protocols ---- */
    listRobots() { return this.t("robots").slice().sort((a, b) => a.id - b.id).map((r) => Object.assign({}, r, { capabilities: jl(r.capabilities, []) })); }
    listRobotTasks() { return this.t("robot_tasks").slice().sort((a, b) => String(b.created_at).localeCompare(String(a.created_at))).slice(0, 30).map((t) => { const r = this.t("robots").find((x) => Number(x.id) === Number(t.robot_id)) || {}; return Object.assign({}, t, { robot_name: r.name, robot_code: r.code }); }); }
    assignRobot(robotId, body) {
      const r = this.t("robots").find((x) => Number(x.id) === Number(robotId));
      if (!r) throw new Error("Unknown robot");
      const task = String(body.task || "").trim();
      if (!task) throw new Error("task is required");
      if (["maintenance", "offline"].includes(r.status)) return { ok: false, message: r.name + " is " + r.status + " and cannot accept tasks" };
      if (num(r.battery) < 15) return { ok: false, message: r.name + " battery too low (" + r.battery + "%)" };
      r.status = "working"; r.current_task = task; r.last_seen = nowISO();
      this.t("robot_tasks").push({ id: this.nextId("robot_tasks"), robot_id: r.id, task, project_id: body.project_id || null, priority: body.priority || "medium", status: "assigned", created_at: nowISO(), completed_at: null });
      this.event("RobotTaskAssigned", "robot", r.id, r.name + " assigned: " + task + ".", "info");
      this.audit("dispatcher", "robot.assign", "robot", r.id, task);
      return { ok: true, robot: Object.assign({}, r, { capabilities: jl(r.capabilities, []) }) };
    }
    listDevices() { return this.t("devices").slice().sort((a, b) => a.id - b.id); }
    listProtocols() { return this.t("protocols").slice().sort((a, b) => (a.layer || "").localeCompare(b.layer || "") || a.id - b.id).map((p) => Object.assign({}, p, { environments: jl(p.environments, ["any"]) })); }
    selectProtocol(body) {
      const env = String(body.environment || "urban").toLowerCase(), profile = String(body.profile || "balanced").toLowerCase();
      const minBw = num(body.min_bandwidth_mbps, 0);
      const links = this.listProtocols().filter((p) => p.layer === "link");
      const out = scoreProtocols(links, env, profile, minBw);
      if (out.primary) {
        const p = out.primary;
        out.rationale = p.name + " ranks first for a " + profile + " profile in a " + env + " environment (score " + p.score.toFixed(3) + "); " + p.bandwidth_mbps + " Mbps, " + p.latency_ms + " ms latency, " + Math.round(p.reliability * 100) + "% reliability.";
        out.adaptive_chain = out.chain;
      } else out.rationale = "No available link meets the constraints — relax the minimum bandwidth or environment.";
      return out;
    }

    /* ---- digital twin ---- */
    twinSimulate(body) {
      const scenario = body.scenario || "supplier_failure";
      const mag = clamp(num(body.magnitude, 0.5), 0.05, 1.5);
      if (scenario === "route_disruption") return this.twinRoute(body.target_id, mag);
      if (scenario === "demand_spike") return this.twinDemand(body.target_id, mag);
      if (scenario === "price_shock") return this.twinPrice(body.target_id, mag);
      return this.twinSupplier(body.target_id, mag);
    }
    twinSupplier(targetId, mag) {
      if (targetId === null || targetId === undefined) {
        const elig = this.t("suppliers").filter((s) => !s.banned && this.t("offers").some((o) => Number(o.supplier_id) === Number(s.id))).sort((a, b) => num(b.risk_score) - num(a.risk_score));
        targetId = elig[0].id;
      }
      const supplier = this.supplierRow(Number(targetId));
      if (!supplier) throw new Error("Unknown supplier");
      const affected = []; let exposedValue = 0, extraCost = 0, maxDelay = 0;
      for (const req of this.t("requirements").filter((r) => ["open", "procuring"].includes(r.status))) {
        const analysis = this.analyzeRequirement(req.id); const rec = analysis.recommended;
        if (!rec || rec.supplier_id !== supplier.id) continue;
        const alt = analysis.candidates.find((c) => !c.excluded_reason && c.supplier_id !== supplier.id);
        const item = { kind: "requirement", ref: "REQ-" + String(req.id).padStart(3, "0"), name: analysis.product.name, qty: req.qty, unit: analysis.product.unit, current: rec.landed.total, supplier: supplier.name };
        if (alt) { item.alternative = alt.supplier.name; item.alternative_total = alt.landed.total; item.extra_cost = rnd(alt.landed.total - rec.landed.total); item.delay_days = Math.max(0, alt.eta_days - rec.eta_days); extraCost += item.extra_cost; maxDelay = Math.max(maxDelay, item.delay_days); }
        else { item.alternative = null; item.alternative_total = null; item.extra_cost = 0; item.delay_days = 0; }
        exposedValue += rec.landed.total; affected.push(item);
      }
      for (const o of this.t("orders").filter((x) => Number(x.supplier_id) === Number(supplier.id) && ["approved", "in_transit", "pending_approval"].includes(x.status))) {
        const product = this.product(o.product_id); const proj = this.project(o.project_id) || { lat: 53.4808, lon: -2.2426 };
        const cur = num(o.landed_cost);
        const item = { kind: "order", ref: o.po_number, name: product.name, qty: o.qty, unit: product.unit, current: rnd(cur), supplier: supplier.name };
        const cands = this.candidateSet(product, num(o.qty), null, proj.lat, proj.lon, 0, true, null);
        const alt = cands.find((c) => !c.excluded_reason && c.supplier_id !== supplier.id && c.product_id === product.id);
        if (alt) { item.alternative = alt.supplier.name; item.alternative_total = alt.landed.total; item.extra_cost = rnd(alt.landed.total - cur); item.delay_days = Math.max(0, alt.eta_days - num(jl(o.landed_breakdown, {}).eta_days, alt.eta_days)); extraCost += Math.max(0, item.extra_cost); maxDelay = Math.max(maxDelay, item.delay_days); }
        else { item.alternative = null; item.alternative_total = null; item.extra_cost = 0; item.delay_days = 0; }
        exposedValue += cur; affected.push(item);
      }
      let affectedRfqs = 0;
      for (const rfq of this.t("rfqs").filter((r) => r.status === "open")) {
        const d = this.rfqDetail(rfq.id); const active = d.bids.filter((b) => b.status === "received");
        if (active.length && active.every((b) => b.supplier_id === supplier.id)) affectedRfqs += 1;
      }
      const ec = rnd(extraCost * mag), ex = rnd(exposedValue * mag);
      const riskPoints = Math.min(100, 25 * affected.length + ec / 50 + maxDelay * 6);
      const resilience = Math.max(0, Math.round(100 - riskPoints));
      const severity = !affected.length ? "critical" : (resilience < 55 ? "high" : (resilience < 75 ? "medium" : "low"));
      return {
        scenario: "supplier_failure", title: "Supplier failure — " + supplier.name,
        target: { type: "supplier", id: supplier.id, name: supplier.name, city: supplier.city, risk_score: supplier.risk_score },
        magnitude: mag, severity, resilience_score: resilience,
        summary: "If " + supplier.name + " loses " + Math.round(mag * 100) + "% capacity, " + affected.length + " open item(s) worth " + gbp(ex) + " are exposed; failover costs about " + gbp(ec) + " with up to " + maxDelay + " day(s) delay.",
        metrics: [
          { label: "Items exposed", value: String(affected.length), tone: affected.length ? "warn" : "ok" },
          { label: "Exposed value", value: gbp(ex), tone: ex ? "warn" : "ok" },
          { label: "Failover extra cost", value: gbp(ec), tone: ec > 0 ? "bad" : "ok" },
          { label: "Max delay", value: "+" + maxDelay + " day(s)", tone: maxDelay > 2 ? "bad" : (maxDelay ? "warn" : "ok") },
          { label: "Open RFQs at risk", value: String(affectedRfqs), tone: affectedRfqs ? "warn" : "ok" },
          { label: "Resilience", value: resilience + "/100", tone: resilience >= 75 ? "ok" : (resilience >= 50 ? "warn" : "bad") }
        ],
        details: affected,
        timeline: [
          { t: "T+0", label: "Disruption declared", detail: supplier.name + " loses " + Math.round(mag * 100) + "% capacity." },
          { t: "T+1h", label: "Impact assessed", detail: affected.length + " open item(s) exposed; " + gbp(ex) + " at risk." },
          { t: "T+4h", label: "Alternatives sourced", detail: "Backup quotes generated for every affected item." },
          { t: "T+1d", label: "Failover orders placed", detail: "Extra spend " + gbp(ec) + "; longest delay +" + maxDelay + " day(s)." }
        ],
        mitigations: [
          { action: "Fail over affected items to backup suppliers", impact: "Restores supply; est. extra cost " + gbp(ec) + ", up to +" + maxDelay + " day(s).", confidence: 0.9 },
          { action: "Split future awards 70/30 across two qualified suppliers", impact: "Removes single-source exposure on steel, cement and timber.", confidence: 0.85 },
          { action: "Raise safety stock cover for critical SKUs by " + Math.round(mag * 100) + "%", impact: "Adds buffer ahead of the next disruption window.", confidence: 0.78 },
          { action: "Enable auto-approval for failover orders under £2,500", impact: "Cuts switch-over time from hours to minutes.", confidence: 0.8 }
        ]
      };
    }
    twinRoute(targetId, mag) {
      if (targetId === null || targetId === undefined) { const c = this.t("shipments").filter((s) => ["in_transit", "delayed", "scheduled"].includes(s.status)).sort((a, b) => ((a.status === "in_transit" ? 0 : 1) - (b.status === "in_transit" ? 0 : 1)) || String(a.eta).localeCompare(String(b.eta))); targetId = c.length ? c[0].id : null; }
      const ship = this.t("shipments").find((s) => Number(s.id) === Number(targetId));
      if (!ship) throw new Error("Unknown shipment", 404);
      const shipValue = (s) => { const o = this.t("orders").find((x) => Number(x.id) === Number(s.order_id)); return o ? num(o.landed_cost) : 0; };
      const delay = Math.max(1, Math.round(mag * 5));
      const orderValue = shipValue(ship);
      const related = this.t("shipments").filter((s) => s.carrier === ship.carrier && Number(s.id) !== Number(ship.id) && ["in_transit", "scheduled", "delayed"].includes(s.status));
      const ids = [ship.id, ...related.map((r) => r.id)];
      const totalValue = orderValue + related.reduce((s, r) => s + shipValue(r), 0);
      const latePenalty = rnd(totalValue * 0.005 * delay);
      const co2Alt = rnd(num(ship.distance_km) * 1.12 * (CO2_KM[ship.mode] || 0.75), 2);
      const resilience = Math.max(0, 100 - delay * 18 - (related.length ? 10 : 0) - (ship.status === "delayed" ? 8 : 0));
      const severity = delay >= 4 ? "critical" : (delay >= 3 ? "high" : (delay >= 2 ? "medium" : "low"));
      const details = [ship, ...related].map((s) => { const pr = this.project(s.project_id) || {}; return { kind: "shipment", ref: s.tracking_no, name: s.origin + " → " + (pr.code || "Central Yard"), current: rnd(shipValue(s)), delay_days: delay, status: s.status, carrier: s.carrier }; });
      return {
        scenario: "route_disruption", title: "Route disruption — " + ship.carrier,
        target: { type: "shipment", id: ship.id, name: ship.tracking_no, carrier: ship.carrier }, magnitude: mag, severity, resilience_score: resilience,
        summary: "A " + delay + "-day disruption on " + ship.carrier + " delays " + ids.length + " shipment(s) worth " + gbp(totalValue) + " and adds about " + gbp(latePenalty) + " in late-delivery exposure.",
        metrics: [
          { label: "Shipments affected", value: String(ids.length), tone: "warn" },
          { label: "Value in transit", value: gbp(totalValue), tone: "warn" },
          { label: "Delay", value: "+" + delay + " day(s)", tone: delay >= 3 ? "bad" : "warn" },
          { label: "Late-delivery exposure", value: gbp(latePenalty), tone: latePenalty ? "warn" : "ok" },
          { label: "Alternative CO₂/mode", value: co2Alt + " kg", tone: "ok" },
          { label: "Resilience", value: resilience + "/100", tone: resilience >= 70 ? "ok" : "warn" }
        ],
        details,
        timeline: [
          { t: "T+0", label: "Carrier disruption", detail: ship.carrier + " reports a " + delay + "-day impact on its network." },
          { t: "T+2h", label: "Shipments re-planned", detail: ids.length + " shipment(s) re-routed or split." },
          { t: "T+1d", label: "Alternative dispatch", detail: "Consolidated van dispatched from Central Yard for urgent lines." },
          { t: "T+3d", label: "Recovery", detail: "Carrier network restored; remaining backlog clears." }
        ],
        mitigations: [
          { action: "Re-route via an alternative carrier (Meridian Offshore Logistics)", impact: "Cuts delay by ~" + Math.max(1, delay - 1) + " day(s); adds ~12% to cost.", confidence: 0.87 },
          { action: "Part-dispatch urgent lines from Central Yard stock", impact: "Keeps the project critical path moving for 48 hours.", confidence: 0.9 },
          { action: "Consolidate future loads by project site", impact: "Reduces exposure to single-carrier network events.", confidence: 0.75 }
        ]
      };
    }
    twinDemand(targetId, mag) {
      if (targetId === null || targetId === undefined) { const c = this.t("inventory").slice().sort((a, b) => (num(b.avg_daily_usage) * num(b.unit_cost)) - (num(a.avg_daily_usage) * num(a.unit_cost))); targetId = c[0].product_id; }
      const inv = this.inventoryRows().find((i) => Number(i.product_id) === Number(targetId));
      if (!inv) throw new Error("Unknown product inventory");
      const product = this.product(inv.product_id);
      const available = num(inv.on_hand) - num(inv.reserved), base = num(inv.avg_daily_usage), newUsage = rnd(base * (1 + mag), 2);
      const coverBefore = daysCover(available, base), coverAfter = daysCover(available, newUsage), lead = num(inv.lead_time_days);
      const util = available > 0 ? (newUsage * lead) / available : 99;
      const resilience = Math.min(100, Math.max(0, Math.round(100 - util * 55 - (coverAfter !== null && coverAfter < lead + 1 ? 25 : 0))));
      const core = proposeCore(Object.assign({}, inv, { avg_daily_usage: newUsage }));
      const qty = core.needs_reorder ? core.suggested_qty : Math.max(1, Math.ceil(newUsage * 7));
      const res = this.bestSupply(product, qty, inv.lat, inv.lon);
      const extraCost = res.best ? res.best.landed.total : rnd(qty * num(inv.unit_cost) * 1.08);
      const stockoutDate = coverAfter !== null ? addDaysISO(Math.ceil(coverAfter)) : null;
      const severity = (coverAfter !== null && coverAfter < lead) ? "critical" : ((coverAfter !== null && coverAfter < lead * 2) ? "high" : "medium");
      return {
        scenario: "demand_spike", title: "Demand spike — " + inv.product_name,
        target: { type: "product", id: inv.product_id, name: inv.product_name, warehouse: inv.warehouse }, magnitude: mag, severity, resilience_score: resilience,
        summary: "Demand rises " + Math.round(mag * 100) + "% to " + newUsage + " " + inv.unit + "/day at " + inv.warehouse + ". Cover falls from " + (coverBefore === null ? "—" : coverBefore) + " to " + (coverAfter === null ? "—" : coverAfter) + " days; stockout expected " + (stockoutDate || "immediately") + ".",
        metrics: [
          { label: "New daily demand", value: newUsage + " " + inv.unit + "/day", tone: "warn" },
          { label: "Available stock", value: available + " " + inv.unit, tone: available > 0 ? "ok" : "bad" },
          { label: "Days of cover", value: (coverAfter === null ? "—" : coverAfter) + " d", tone: (coverAfter !== null && coverAfter < lead) ? "bad" : "warn" },
          { label: "Stockout date", value: stockoutDate || "now", tone: (coverAfter !== null && coverAfter < lead) ? "bad" : "warn" },
          { label: "Suggested order", value: qty + " " + inv.unit, tone: "ok" },
          { label: "Resilience", value: resilience + "/100", tone: resilience >= 70 ? "ok" : "warn" }
        ],
        details: [{ kind: "inventory", ref: inv.warehouse, name: inv.product_name, current: rnd(available), new_usage: newUsage, suggested_qty: qty, supplier: res.best ? res.best.supplier.name : null, landed_total: extraCost }],
        timeline: [
          { t: "T+0", label: "Demand signal", detail: "Forecast lifts to " + newUsage + " " + inv.unit + "/day (" + Math.round(mag * 100) + "% above plan)." },
          { t: "T+0", label: "Reorder trigger", detail: "Reorder point " + inv.reorder_point + "; order " + qty + " " + inv.unit + " from " + (res.best ? res.best.supplier.name : "preferred supplier") + "." },
          { t: "T+" + lead + "d", label: "Delivery arrives", detail: "Stock restored; cover extends to next review cycle." }
        ],
        mitigations: [
          { action: "Place an expedited order for " + qty + " " + inv.unit + " with " + (res.best ? res.best.supplier.name : "the preferred supplier"), impact: "Estimated landed cost " + gbp(extraCost) + "; ETA " + (res.best ? res.best.eta_days : lead) + " day(s).", confidence: 0.92 },
          { action: "Raise reorder point from " + inv.reorder_point + " to " + Math.ceil(num(inv.reorder_point) * (1 + mag)), impact: "Protects service level against the higher run-rate.", confidence: 0.85 },
          { action: "Reserve stock for project #1 and project #4 critical lines", impact: "Prevents lower-priority consumption of scarce units.", confidence: 0.8 }
        ]
      };
    }
    twinPrice(targetId, mag) {
      const products = this.parsedProducts(); let category = null;
      if (targetId !== null && targetId !== undefined && targetId !== "") {
        if (/^\d+$/.test(String(targetId)) && this.product(Number(targetId))) category = this.product(Number(targetId)).category;
        else category = String(targetId);
      }
      if (!category) category = "Structural steel";
      const items = []; let exposure = 0;
      for (const req of this.t("requirements").filter((r) => ["open", "procuring"].includes(r.status))) {
        const prod = this.product(req.product_id); if (prod.category !== category) continue;
        const a = this.analyzeRequirement(req.id); const rec = a.recommended; if (!rec) continue;
        exposure += rec.landed.total;
        items.push({ kind: "requirement", ref: "REQ-" + String(req.id).padStart(3, "0"), name: prod.name, qty: req.qty, unit: prod.unit, current: rec.landed.total, supplier: rec.supplier.name });
      }
      for (const prop of this.inventoryProposals()) {
        if (prop.category === category && prop.landed) { exposure += prop.landed.total; items.push({ kind: "replenishment", ref: prop.warehouse, name: prop.product_name, qty: prop.suggested_qty, unit: prop.unit, current: prop.landed.total, supplier: prop.best_supply.supplier.name }); }
      }
      const impact = rnd(exposure * mag), resilience = Math.max(0, Math.round(100 - mag * 100 * 2.2));
      const severity = mag >= 0.2 ? "high" : (mag >= 0.08 ? "medium" : "low");
      const catProducts = products.filter((p) => p.category === category);
      return {
        scenario: "price_shock", title: "Price shock — " + category,
        target: { type: "category", id: category, name: category }, magnitude: mag, severity, resilience_score: resilience,
        summary: "A " + Math.round(mag * 100) + "% " + category.toLowerCase() + " price rise costs about " + gbp(impact) + " across " + gbp(exposure) + " of open demand (" + items.length + " line(s)).",
        metrics: [
          { label: "Open exposure", value: gbp(exposure), tone: "warn" },
          { label: "Cost impact", value: "+" + gbp(impact), tone: impact > 0 ? "bad" : "ok" },
          { label: "Lines affected", value: String(items.length), tone: "warn" },
          { label: "Resilience", value: resilience + "/100", tone: resilience >= 70 ? "ok" : "warn" }
        ],
        details: items,
        timeline: [
          { t: "T+0", label: "Market signal", detail: category + " prices up " + Math.round(mag * 100) + "%." },
          { t: "T+1d", label: "Contracts reviewed", detail: "Framework price locks and index-linked clauses checked." },
          { t: "T+3d", label: "Sourcing plan updated", detail: "Forward-buy and substitute options evaluated." }
        ],
        mitigations: [
          { action: "Lock prices with a 90-day framework call-off", impact: "Caps exposure at today's rates; protects " + gbp(exposure) + " of demand.", confidence: 0.86 },
          { action: "Forward-buy the highest-spend line", impact: "Hedges the " + Math.round(mag * 100) + "% rise; requires approval above auto-approval limit.", confidence: 0.8 },
          { action: "Qualify an approved substitute", impact: "Adds price competition across " + catProducts.length + " catalogue product(s).", confidence: 0.74 }
        ]
      };
    }

    /* ---- governance ---- */
    updatePolicy(key, value) {
      const row = this.t("policies").find((p) => p.key === key);
      if (!row) throw new Error("Unknown policy");
      let val = String(value), kind = row.kind || "number";
      if (kind === "bool") { if (!["true", "false"].includes(val.toLowerCase())) throw new Error("Value must be true or false"); val = val.toLowerCase(); }
      else if (kind === "number" || kind === "money") { const n = Number(val); if (!Number.isFinite(n)) throw new Error("Value must be numeric"); if (n < 0) throw new Error("Value cannot be negative"); val = String(n); }
      else if (kind.indexOf("select:") === 0) { const allowed = kind.slice(7).split(","); if (!allowed.includes(val)) throw new Error("Value must be one of: " + allowed.join(", ")); }
      row.value = val;
      this.event("PolicyUpdated", "policy", 0, "Policy '" + row.label + "' set to " + val + ".", "info");
      this.audit("admin", "policy.update", "policy", 0, key + "=" + val);
      return { ok: true, policies: this.t("policies").slice() };
    }
    events(limit) { return this.t("events").slice().sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)) || b.id - a.id).slice(0, limit || 60).map((e) => Object.assign({}, e, { payload: jl(e.payload, {}) })); }
    auditLog(limit) { return this.t("audit_log").slice().sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)) || b.id - a.id).slice(0, limit || 60); }
    ipRegistry() { return this.t("ip_registry").slice().sort((a, b) => a.id - b.id); }
    reportMeta() {
      const maturity = {}; this.ipRegistry().forEach((r) => { maturity[r.maturity] = (maturity[r.maturity] || 0) + 1; });
      const c = (name) => this.t(name).length;
      return {
        system: "AI Supply Chain Management System", version: "1.0.0", generated_at: nowISO(),
        stats: {
          suppliers: c("suppliers"), products: c("products"), offers: c("offers"), projects: c("projects"), requirements: c("requirements"),
          inventory_locations: new Set(this.t("inventory").map((i) => i.warehouse)).size, robots: c("robots"), iot_devices: c("devices"),
          protocols: c("protocols"), policies: c("policies"), technologies_reviewed: this.ipRegistry().length,
          sales_orders: c("sales_orders"), channels: c("channels"), workers: c("workers"), marketplace_offers: (this.t("marketplace_offers") || []).filter((m) => m.active).length
        },
        maturity,
        endpoints: [
          "GET /api/health", "GET /api/overview", "GET /api/suppliers", "GET /api/products", "GET /api/projects", "GET /api/requirements",
          "GET /api/requirements/{id}/analysis", "POST /api/requirements", "POST /api/requirements/{id}/procure", "GET /api/rfqs", "GET /api/rfqs/{id}",
          "POST /api/rfqs/{id}/simulate-bid", "POST /api/rfqs/{id}/award", "GET /api/orders", "POST /api/orders/{id}/approve",
          "POST /api/orders/{id}/reject", "POST /api/orders/{id}/receive", "GET /api/approvals", "GET /api/inventory",
          "GET /api/inventory/proposals", "POST /api/inventory/{id}/replenish", "POST /api/inventory/{id}/adjust", "GET /api/stock-movements",
          "GET /api/shipments", "POST /api/logistics/route", "GET /api/robots", "POST /api/robots/{id}/assign", "GET /api/robot-tasks",
          "GET /api/devices", "GET /api/protocols", "POST /api/protocols/select", "POST /api/twin/simulate", "GET /api/policies",
          "POST /api/policies", "GET /api/events", "GET /api/audit", "GET /api/ip-registry", "GET /api/report", "POST /api/demo/reset"
        ],
        maturity_labels: { production: "Production ready", beta: "Beta", experimental: "Experimental", research: "Research", future: "Future / interface only" }
      };
    }

    /* ---- overview ---- */
    overview() {
      const reqs = this.listRequirements(), proposals = this.inventoryProposals(), inventory = this.listInventory();
      const orders = this.listOrders(), shipments = this.listShipments(), robots = this.listRobots(), rfqs = this.listRfqs();
      const approvals = this.listApprovals(), suppliers = this.listSuppliers(), pm = this.policyMap();
      const pipeline = []; let savings = 0;
      for (const req of reqs) {
        if (!["open", "procuring"].includes(req.status)) continue;
        const a = this.analyzeRequirement(req.id), rec = a.recommended;
        savings += a.savings.vs_worst;
        pipeline.push({
          requirement_id: req.id, project_code: req.project_code, product_name: req.product_name, qty: req.qty, unit: req.unit,
          required_by: req.required_by, priority: req.priority, status: req.status, rfq_id: req.rfq_id,
          recommended_supplier: rec ? rec.supplier.name : null, recommended_supplier_id: rec ? rec.supplier_id : null,
          landed_total: rec ? rec.landed.total : null, eta_days: rec ? rec.eta_days : null, score: rec ? rec.score : null,
          match_level: rec ? rec.match_level : null, savings: a.savings.vs_worst, agent_count: a.agent_trace.length
        });
      }
      proposals.forEach((p) => { savings += num(p.savings_vs_worst); });
      const activeOrders = orders.filter((o) => !["rejected", "cancelled"].includes(o.status));
      const spendTotal = rnd(activeOrders.reduce((s, o) => s + num(o.landed_cost), 0));
      const byCat = {}; activeOrders.forEach((o) => { const k = o.category || "Other"; byCat[k] = rnd((byCat[k] || 0) + num(o.landed_cost)); });
      const low = inventory.filter((i) => i.status === "reorder"), watch = inventory.filter((i) => i.status === "watch"), ok = inventory.filter((i) => i.status === "ok");
      const pending = approvals.filter((a) => a.status === "pending");
      const otRows = suppliers.filter((x) => (x.offer_count || 0) > 0);
      const offCount = otRows.reduce((s, x) => s + x.offer_count, 0);
      const onTime = rnd(offCount ? otRows.reduce((s, x) => s + x.on_time_rate * x.offer_count, 0) / offCount : 0, 4);
      const orderStatus = {}; orders.forEach((o) => { orderStatus[o.status] = (orderStatus[o.status] || 0) + 1; });
      const shipStatus = {}; shipments.forEach((s) => { shipStatus[s.status] = (shipStatus[s.status] || 0) + 1; });
      return {
        generated_at: nowISO(),
        kpis: {
          open_requirements: reqs.filter((r) => ["open", "procuring"].includes(r.status)).length,
          active_rfqs: rfqs.filter((r) => r.status === "open").length,
          open_orders: activeOrders.filter((o) => ["approved", "in_transit", "pending_approval"].includes(o.status)).length,
          pending_approvals: pending.length,
          inventory_value: rnd(inventory.reduce((s, i) => s + i.value, 0)),
          low_stock: low.length, watch_stock: watch.length, spend_total: spendTotal, savings_identified: rnd(savings),
          on_time_rate: onTime, fleet_ready: robots.filter((r) => !["maintenance", "offline"].includes(r.status)).length,
          fleet_total: robots.length, co2_in_flight_kg: rnd(shipments.filter((s) => s.status !== "delivered").reduce((a, s) => a + num(s.co2_kg), 0)),
          automation_mode: pm.automation_mode || "approval_required", suppliers: suppliers.length, products: this.t("products").length,
          commerce_open_orders: (this.t("sales_orders") || []).filter((o) => ["sourcing", "in_progress"].includes(o.status)).length,
          workers_available: (this.t("workers") || []).filter((w) => w.available).length,
          marketplace_offers: (this.t("marketplace_offers") || []).filter((m) => m.active).length
        },
        pipeline,
        proposals: proposals.slice(0, 6),
        low_stock: low.slice(0, 6).map((i) => ({ id: i.id, product_id: i.product_id, product_name: i.product_name, warehouse: i.warehouse, available: i.available, reorder_point: i.reorder_point, unit: i.unit, status: i.status, days_of_cover: i.core.days_of_cover })),
        spend_by_category: Object.keys(byCat).map((k) => ({ label: k, value: byCat[k] })).sort((a, b) => b.value - a.value),
        supplier_performance: suppliers.slice().sort((a, b) => b.rating - a.rating).slice(0, 6).map((s) => ({ id: s.id, name: s.name, city: s.city, rating: s.rating, on_time_rate: s.on_time_rate, quality_score: s.quality_score, risk_score: s.risk_score, preferred: s.preferred })),
        inventory_health: { ok: ok.length, watch: watch.length, reorder: low.length },
        order_status: orderStatus, shipment_status: shipStatus, rfqs, approvals: pending,
        shipments: shipments.map((s) => ({ id: s.id, tracking_no: s.tracking_no, status: s.status, eta: s.eta, supplier_name: s.supplier_name, destination: s.destination, progress: s.progress, delay_reason: s.delay_reason, carrier: s.carrier })),
        robots: robots.map((r) => ({ id: r.id, name: r.name, code: r.code, status: r.status, battery: r.battery, sector: r.sector, current_task: r.current_task })),
        events: this.events(12)
      };
    }

    /* ---- router ---- */
    async get(path, query) {
      const u = path.replace(/^\/api\//, "").split("?")[0].split("/").filter(Boolean);
      const q = query || {};
      let r;
      switch (true) {
        case u[0] === "health": r = { ok: true, status: "healthy", service: "ascm-demo", version: "1.0.0" }; break;
        case u[0] === "overview": r = this.overview(); break;
        case u[0] === "suppliers": r = this.listSuppliers(); break;
        case u[0] === "products": r = this.listProducts(); break;
        case u[0] === "projects": r = this.listProjects(); break;
        case u[0] === "requirements" && u.length === 1: r = this.listRequirements(); break;
        case u[0] === "requirements" && u[2] === "analysis": r = this.analyzeRequirement(Number(u[1])); if (!r) throw new Error("Requirement not found"); break;
        case u[0] === "rfqs" && u.length === 1: r = this.listRfqs(); break;
        case u[0] === "rfqs" && u.length === 2: r = this.rfqDetail(Number(u[1])); if (!r) throw new Error("RFQ not found"); break;
        case u[0] === "orders": r = this.listOrders(); break;
        case u[0] === "approvals": r = this.listApprovals(); break;
        case u[0] === "inventory" && u[1] === "proposals": r = this.inventoryProposals(); break;
        case u[0] === "inventory": r = this.listInventory(); break;
        case u[0] === "stock-movements": r = this.stockMovements(q.inventory_id ? Number(q.inventory_id) : null, 40); break;
        case u[0] === "stock-batches": r = (this.seed.stock_batches || []).map(b => {
          const p = this.product(b.product_id);
          return Object.assign({}, b, {product_name: p ? p.name : "Unknown product", unit: p ? p.unit : "",
            eligible_qty: null, blocked_reason: "Seed snapshot only", snapshot: true});
        }); break;
        case u[0] === "recalls": r = (this.seed.recalls || []).map(b => {
          const p = this.product(b.product_id);
          return Object.assign({}, b, {product_name: p ? p.name : "Unknown product", snapshot: true});
        }); break;
        case u[0] === "shipments": r = this.listShipments(); break;
        case u[0] === "robots": r = this.listRobots(); break;
        case u[0] === "robot-tasks": r = this.listRobotTasks(); break;
        case u[0] === "devices": r = this.listDevices(); break;
        case u[0] === "protocols": r = this.listProtocols(); break;
        case u[0] === "policies": r = this.t("policies").slice(); break;
        case u[0] === "events": r = this.events(Number(q.limit || 60)); break;
        case u[0] === "audit": r = this.auditLog(Number(q.limit || 60)); break;
        case u[0] === "ip-registry": r = this.ipRegistry(); break;
        case u[0] === "report": r = this.reportMeta(); break;
        default: throw new Error("Endpoint not found: " + path);
      }
      return { ok: true, data: r };
    }

    async post(path, body) {
      const u = path.replace(/^\/api\//, "").split("?")[0].split("/").filter(Boolean);
      const b = body || {};
      let r;
      switch (true) {
        case u[0] === "requirements" && u.length === 1: r = this.createRequirement(b); break;
        case u[0] === "requirements" && u[2] === "procure": r = this.createRfq(Number(u[1])); break;
        case u[0] === "rfqs" && u[2] === "simulate-bid": r = this.simulateBid(Number(u[1])); break;
        case u[0] === "rfqs" && u[2] === "award": r = this.awardRfq(Number(u[1]), Number(b.bid_id)); break;
        case u[0] === "orders" && u[2] === "approve": r = this.approveOrder(Number(u[1]), b.actor); break;
        case u[0] === "orders" && u[2] === "reject": r = this.rejectOrder(Number(u[1]), b.actor, b.reason); break;
        case u[0] === "orders" && u[2] === "receive": r = this.receiveOrder(Number(u[1])); break;
        case u[0] === "inventory" && u[2] === "replenish": r = this.replenish(Number(u[1])); break;
        case u[0] === "inventory" && u[2] === "adjust": r = this.adjustInventory(Number(u[1]), b.delta, b.reason); break;
        case u[0] === "robots" && u[2] === "assign": r = this.assignRobot(Number(u[1]), b); break;
        case u[0] === "protocols" && u[1] === "select": r = this.selectProtocol(b); break;
        case u[0] === "twin" && u[1] === "simulate": r = this.twinSimulate(b); break;
        case u[0] === "policies": r = this.updatePolicy(b.key, b.value); break;
        case u[0] === "logistics" && u[1] === "route": r = this.routePlan(b); break;
        case u[0] === "demo" && u[1] === "reset": this.reset(); r = { ok: true, message: "Demo data reset" }; break;
        default: throw new Error("Endpoint not found: " + path);
      }
      if (r && r.ok === false && r.message) return r;
      return r;
    }
  }

  window.DemoBackend = DemoBackend;
  window.DemoBackendUtil = { landedCost, classifyMatch, scoreCandidates, evaluatePolicy, proposeCore, eoq, co2, haversine, optimiseRoute, scoreProtocols, nowISO, todayUTC, addDaysISO, parseDate, rnd, num, jl, asBool, clamp, gbp };
})();
