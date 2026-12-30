/* ASCM core: state, API client, formatters, icons, charts, toasts and sheets. */
(function () {
  "use strict";
  const ASCM = (window.ASCM = window.ASCM || {});
  const state = ASCM.state = {
    view: "overview", params: {}, data: {}, loading: true, error: null, mode: "api",
    busy: {}, sheet: null, refreshKey: 0, lastUpdated: null, history: [], sub: {}
  };
  const memory = {};
  ASCM.mem = memory;

  /* ---------------- formatters ---------------- */
  const esc = (v) => String(v === null || v === undefined ? "" : v).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const num = (v, d = 0) => { const n = Number(v); return Number.isFinite(n) ? n.toLocaleString("en-GB", { minimumFractionDigits: d, maximumFractionDigits: d }) : "—"; };
  const gbp = (v, d = 0) => { if (v === null || v === undefined || v === "" || !Number.isFinite(Number(v))) return "—"; const n = Number(v); return (n < 0 ? "-" : "") + "£" + Math.abs(n).toLocaleString("en-GB", { minimumFractionDigits: d, maximumFractionDigits: d }); };
  const gbp0 = (v) => gbp(v, 0);
  const gbp2 = (v) => gbp(v, 2);
  const pct = (v, d = 0) => (v === null || v === undefined || !Number.isFinite(Number(v))) ? "—" : (Number(v) * 100).toFixed(d) + "%";
  const titleCase = (s) => String(s || "").replace(/[_-]+/g, " ").replace(/\b\w/g, (m) => m.toUpperCase());
  const pad = (n) => String(n).padStart(2, "0");
  function fmtDate(iso, withYear) {
    if (!iso) return "—";
    const d = new Date(/^\d{4}-\d{2}-\d{2}$/.test(iso) ? iso + "T00:00:00" : iso);
    if (isNaN(d)) return String(iso);
    const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    return d.getDate() + " " + months[d.getMonth()] + (withYear ? " " + d.getFullYear() : "");
  }
  function fmtDateTime(iso) {
    if (!iso) return "—";
    const d = new Date(iso); if (isNaN(d)) return String(iso);
    return fmtDate(iso) + ", " + pad(d.getHours()) + ":" + pad(d.getMinutes());
  }
  function daysFromToday(iso) {
    if (!iso) return null;
    const d = new Date(/^\d{4}-\d{2}-\d{2}$/.test(iso) ? iso + "T00:00:00Z" : iso);
    if (isNaN(d)) return null;
    const t = new Date(); const today = Date.UTC(t.getUTCFullYear(), t.getUTCMonth(), t.getUTCDate());
    return Math.round((Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()) - today) / 86400000);
  }
  function dueIn(iso) {
    const n = daysFromToday(iso); if (n === null) return "—";
    if (n === 0) return "today"; if (n === 1) return "tomorrow"; if (n > 1) return "in " + n + " days";
    if (n === -1) return "yesterday"; return Math.abs(n) + " days overdue";
  }
  function timeAgo(iso) {
    if (!iso) return "—";
    const d = new Date(iso); if (isNaN(d)) return "—";
    let s = Math.round((Date.now() - d.getTime()) / 1000);
    const future = s < 0; s = Math.abs(s);
    let out;
    if (s < 60) out = "just now"; else if (s < 3600) out = Math.floor(s / 60) + "m"; else if (s < 86400) out = Math.floor(s / 3600) + "h"; else out = Math.floor(s / 86400) + "d";
    if (out === "just now") return out; return future ? "in " + out : out + " ago";
  }
  const initials = (name) => String(name || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("");
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  ASCM.fmt = { esc, num, gbp, gbp0, gbp2, pct, titleCase, fmtDate, fmtDateTime, dueIn, timeAgo, initials, clamp, daysFromToday };

  /* ---------------- icons ---------------- */
  const P = {
    home: '<path d="M3 9.5 12 3l9 6.5V21a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1z"/>',
    cart: '<circle cx="9" cy="21" r="1"/><circle cx="20" cy="21" r="1"/><path d="M1 1h4l2.7 13.4a2 2 0 0 0 2 1.6h9.7a2 2 0 0 0 2-1.6L23 6H6"/>',
    tool: '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/>',
    truck: '<rect x="1" y="3" width="15" height="13" rx="1"/><path d="M16 8h4l3 3v5h-7z"/><circle cx="5.5" cy="18.5" r="2.5"/><circle cx="18.5" cy="18.5" r="2.5"/>',
    box: '<path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/><path d="m3.3 7 8.7 5 8.7-5"/><path d="M12 22V12"/>',
    cpu: '<rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 1v3M15 1v3M9 20v3M15 20v3M20 9h3M20 14h3M1 9h3M1 14h3"/>',
    layers: '<path d="m12 2 10 5-10 5L2 7z"/><path d="m2 17 10 5 10-5"/><path d="m2 12 10 5 10-5"/>',
    shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
    file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><path d="M16 13H8M16 17H8M10 9H8"/>',
    search: '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.35-4.35"/>',
    bell: '<path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.73 21a2 2 0 0 1-3.46 0"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    arrow: '<path d="M5 12h14M13 6l6 6-6 6"/>',
    chevron: '<path d="m9 18 6-6-6-6"/>',
    chevDown: '<path d="m6 9 6 6 6-6"/>',
    check: '<path d="M20 6 9 17l-5-5"/>',
    x: '<path d="M18 6 6 18M6 6l12 12"/>',
    spark: '<path d="m12 3 1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/><path d="m19 16 .8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8z"/>',
    alert: '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>',
    clock: '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
    pin: '<path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"/><circle cx="12" cy="10" r="3"/>',
    refresh: '<path d="M23 4v6h-6M1 20v-6h6"/><path d="M3.5 9a9 9 0 0 1 14.9-3.4L23 10M1 14l4.6 4.4A9 9 0 0 0 20.5 15"/>',
    send: '<path d="m22 2-7 20-4-9-9-4z"/><path d="M22 2 11 13"/>',
    zap: '<path d="M13 2 3 14h9l-1 8 10-12h-9z"/>',
    activity: '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
    globe: '<circle cx="12" cy="12" r="10"/><path d="M2 12h20M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/>',
    wifi: '<path d="M5 12.55a11 11 0 0 1 14.08 0M1.42 9a16 16 0 0 1 21.16 0M8.53 16.11a6 6 0 0 1 6.95 0"/><path d="M12 20h.01"/>',
    sliders: '<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6"/>',
    db: '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"/>',
    lock: '<rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
    leaf: '<path d="M11 20A7 7 0 0 1 9.8 6.1C15.5 5 17 4.48 19 2c1 2 2 4.18 2 8 0 5.5-4.78 10-10 10z"/><path d="M2 21c0-3 1.85-5.36 5.08-6"/>',
    award: '<circle cx="12" cy="8" r="7"/><path d="M8.21 13.89 7 23l5-3 5 3-1.21-9.12"/>',
    trend: '<path d="m23 6-9.5 9.5-5-5L1 18"/><path d="M17 6h6v6"/>',
    more: '<circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/><circle cx="5" cy="12" r="1"/>',
    user: '<path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
    wallet: '<path d="M20 12V8H6a2 2 0 0 1 0-4h12v4"/><path d="M4 6v12a2 2 0 0 0 2 2h14v-4"/><path d="M18 12a2 2 0 0 0 0 4h4v-4z"/>',
    map: '<polygon points="1 6 1 22 8 18 16 22 23 18 23 2 16 6 8 2 1 6"/><path d="M8 2v16M16 6v16"/>',
    tag: '<path d="M20.59 13.41 12 22 2 12V2h10l8.59 8.59a2 2 0 0 1 0 2.82z"/><circle cx="7" cy="7" r="1"/>'
  };
  function icon(name, cls) {
    const d = P[name] || P.spark;
    return '<svg class="' + (cls || "") + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + d + "</svg>";
  }
  ASCM.icon = icon;

  /* ---------------- charts ---------------- */
  function barChart(items, opts) {
    opts = opts || {};
    const fmt = opts.format || gbp0;
    const max = Math.max(1, ...items.map((i) => Number(i.value) || 0));
    return '<div class="bar-list">' + items.map((i) => {
      const pctW = Math.max(2, Math.round((Math.max(0, Number(i.value) || 0) / max) * 100));
      return '<div class="bar-row"><span class="bar-label truncate">' + esc(i.label) + '</span><div class="bar-track"><div class="bar-fill ' + (opts.cls || "") + '" style="width:' + pctW + '%"></div></div><span class="bar-value">' + esc(fmt(i.value)) + "</span></div>";
    }).join("") + "</div>";
  }
  function sparkline(values, opts) {
    opts = opts || {};
    const w = 120, h = 40, padY = 4;
    if (!values || values.length < 2) values = [0, 0];
    const min = Math.min(...values), max = Math.max(...values), span = max - min || 1;
    const pts = values.map((v, i) => [i * (w / (values.length - 1)), h - padY - ((v - min) / span) * (h - padY * 2)]);
    const line = pts.map((p) => p[0].toFixed(1) + "," + p[1].toFixed(1)).join(" ");
    const id = "sg" + Math.random().toString(36).slice(2, 8);
    const color = opts.color || "#22d3ee";
    return '<svg class="spark" viewBox="0 0 ' + w + " " + h + '" preserveAspectRatio="none" aria-hidden="true"><defs><linearGradient id="' + id + '" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="' + color + '" stop-opacity="0.35"/><stop offset="1" stop-color="' + color + '" stop-opacity="0"/></linearGradient></defs><polygon fill="url(#' + id + ')" points="0,' + h + " " + line + " " + w + "," + h + '"/><polyline fill="none" stroke="' + color + '" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" points="' + line + '"/></svg>';
  }
  function donut(p, label, color, size) {
    const v = clamp(Number(p) || 0, 0, 100);
    return '<div class="donut" style="--p:' + v.toFixed(1) + ';--c:' + (color || "var(--cyan)") + (size ? ";--size:" + size : "") + '"><b>' + esc(label === undefined ? Math.round(v) + "%" : label) + "</b></div>";
  }
  function scoreRing(score, color) {
    const r = 18, c = 2 * Math.PI * r, v = clamp(Number(score) || 0, 0, 1);
    const col = color || (v >= 0.85 ? "#34d399" : v >= 0.7 ? "#22d3ee" : v >= 0.5 ? "#fbbf24" : "#fb7185");
    return '<div class="score-ring"><svg viewBox="0 0 46 46"><circle cx="23" cy="23" r="' + r + '" fill="none" stroke="rgba(148,163,184,0.18)" stroke-width="4"/><circle cx="23" cy="23" r="' + r + '" fill="none" stroke="' + col + '" stroke-width="4" stroke-linecap="round" stroke-dasharray="' + c.toFixed(1) + '" stroke-dashoffset="' + (c * (1 - v)).toFixed(1) + '"/></svg><b>' + Math.round(v * 100) + "</b></div>";
  }
  ASCM.charts = { barChart, sparkline, donut, scoreRing };
  ASCM.barChart = barChart; ASCM.sparkline = sparkline; ASCM.donut = donut; ASCM.scoreRing = scoreRing;

  /* ---------------- API client ---------------- */
  let demo = null;
  function demoBackend() { if (!demo) demo = new window.DemoBackend(window.ASCM_SEED); return demo; }
  function isDemo() { return state.mode === "demo" || window.ASCM_DEMO === true || !/^https?:$/.test(location.protocol) || typeof fetch !== "function"; }
  function qs(query) {
    if (!query) return "";
    const parts = Object.keys(query).filter((k) => query[k] !== undefined && query[k] !== null && query[k] !== "").map((k) => encodeURIComponent(k) + "=" + encodeURIComponent(query[k]));
    return parts.length ? "?" + parts.join("&") : "";
  }
  function unwrap(p) {
    if (p && p.ok === true && "data" in p && !("order" in p) && !("policies" in p) && !("inventory" in p) && !("robot" in p)) return p.data;
    return p;
  }
  async function apiGet(path, query) {
    if (isDemo()) { const r = await demoBackend().get(path, query); return r.data; }
    let res;
    try { res = await fetch("/api" + path + qs(query), { headers: { Accept: "application/json" } }); }
    catch (e) { state.mode = "demo"; const r = await demoBackend().get(path, query); return r.data; }
    const p = await res.json().catch(() => ({ ok: false, error: "Invalid response from server" }));
    if (!res.ok || p.ok === false) throw new Error(p.error || "Request failed (" + res.status + ")");
    return unwrap(p);
  }
  async function apiPost(path, body) {
    if (isDemo()) { const r = await demoBackend().post(path, body || {}); return r; }
    let res;
    try { res = await fetch("/api" + path, { method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" }, body: JSON.stringify(body || {}) }); }
    catch (e) { state.mode = "demo"; const r = await demoBackend().post(path, body || {}); return r; }
    const p = await res.json().catch(() => ({ ok: false, error: "Invalid response from server" }));
    if (!res.ok && p.ok !== false) throw new Error(p.error || "Request failed (" + res.status + ")");
    if (p.ok === false && p.error) throw new Error(p.error);
    return unwrap(p);
  }
  ASCM.api = { get: apiGet, post: apiPost, isDemo };

  /* ---------------- toasts ---------------- */
  let toastSeq = 0;
  function toast(message, type) {
    const wrap = document.getElementById("toasts");
    if (!wrap) return;
    const id = "t" + (++toastSeq);
    const el = document.createElement("div");
    el.className = "toast " + (type || "info");
    el.id = id;
    el.innerHTML = icon(type === "success" ? "check" : type === "error" ? "alert" : "spark") + "<div>" + esc(message) + "</div>";
    wrap.appendChild(el);
    setTimeout(() => { const n = document.getElementById(id); if (n) { n.style.opacity = "0"; n.style.transform = "translateY(6px)"; n.style.transition = "all .25s ease"; setTimeout(() => n.remove(), 260); } }, type === "error" ? 5200 : 3600);
  }
  ASCM.toast = toast;

  /* ---------------- sheet / modal ---------------- */
  ASCM.openSheet = function (sheet, onMount) {
    state.sheet = sheet;
    const host = document.getElementById("overlay");
    if (!host) return;
    const body = typeof sheet.body === "function" ? sheet.body() : (sheet.body || "");
    host.innerHTML = '<div class="backdrop" data-action="close-sheet"><div class="sheet" role="dialog" aria-modal="true" data-sheet-root>' +
      '<div class="sheet-grip mobile-only"></div>' +
      '<div class="sheet-head"><div><h2>' + esc(sheet.title || "") + "</h2>" + (sheet.sub ? "<p>" + esc(sheet.sub) + "</p>" : "") + '</div><button class="icon-btn" data-action="close-sheet" aria-label="Close">' + icon("x") + "</button></div>" +
      '<div class="sheet-body">' + body + "</div>" +
      (sheet.actions ? '<div class="sheet-actions">' + sheet.actions + "</div>" : "") + "</div></div>";
    if (onMount) onMount(host);
  };
  ASCM.closeSheet = function () { state.sheet = null; const host = document.getElementById("overlay"); if (host) host.innerHTML = ""; };
  ASCM.progress = function (value, cls) {
    const v = clamp(Number(value) || 0, 0, 1);
    return '<div class="progress ' + (cls || "") + '"><span style="width:' + (v * 100).toFixed(0) + '%"></span></div>';
  };
  ASCM.pill = function (label, cls, dot) {
    return '<span class="pill ' + (cls || "") + '">' + (dot === false ? "" : "<i></i>") + esc(label) + "</span>";
  };
  ASCM.empty = function (text, ic) {
    return '<div class="empty">' + icon(ic || "box") + "<div>" + esc(text || "Nothing here yet") + "</div></div>";
  };
})();
