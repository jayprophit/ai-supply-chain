/* ASCM views (part 5): Recommerce — returns, surplus stock and circular recovery. */
(function () {
  "use strict";
  const ASCM = window.ASCM;
  const { esc, num, gbp, gbp0, gbp2, titleCase, timeAgo } = ASCM.fmt;
  const { icon, pill, empty } = ASCM;
  const { head, kpi } = ASCM.ui;
  const apiGet = ASCM.api.get;
  const Views = (window.Views = window.Views || {});
  const mem = ASCM.mem;

  const COND_CLASS = { new: "ok", opened: "warn", damaged: "bad" };
  const ACT_CLASS = { restock: "ok", resell: "warn", reuse: "cyan", donate: "violet", recycle: "ok" };
  const ACT_LABEL = { restock: "Restock", resell: "Resell", reuse: "Reuse", donate: "Donate", recycle: "Recycle", quarantine: "Quarantine" };

  Views.recommerce = {
    title: "Recommerce",
    async load() {
      const [surplus, returns, listings, products] = await Promise.all([apiGet("/surplus"), apiGet("/returns"), apiGet("/recommerce"), apiGet("/products")]);
      mem.recommerce = { surplus, returns, listings, products };
      return { surplus, returns, listings, products };
    },
    render(d) {
      const surplus = d.surplus || [], returns = d.returns || [], listings = d.listings || [];
      const recoverable = surplus.reduce((a, r) => a + Number(r.best_recovery || 0), 0);
      const co2 = surplus.reduce((a, r) => { const o = (r.options || []).find((x) => x.recommended); return a + Number((o && o.co2_saved_kg) || 0); }, 0);
      let html = '<div class="view">' + head("Recommerce", "Returns, surplus stock and circular recovery — restock, resell, reuse, donate or recycle.",
        '<button class="btn sm" data-action="new-return">' + icon("plus") + "New return</button>");
      html += '<div class="kpi-grid mb-12">' +
        kpi("Surplus lines", String(surplus.length), "stock above maximum", "box", "amber") +
        kpi("Recoverable value", gbp0(recoverable), "best circular option per line", "wallet", "emerald") +
        kpi("Returns processed", String(returns.length), "restocked · resold · recycled", "refresh", "violet") +
        kpi("CO₂ avoided", num(co2, 1) + " kg", "if recommendations are taken", "leaf", "") +
        "</div>";

      // surplus ---------------------------------------------------------------
      html += '<div class="section-title"><span>Surplus stock · ' + surplus.length + '</span><span class="faint" style="text-transform:none;letter-spacing:0;font-weight:600">held above max stock at a location</span></div>';
      html += surplus.length ? surplus.map((r) => {
        const opts = r.options || [];
        const recOpt = opts.find((o) => o.recommended) || {};
        const recCls = ACT_CLASS[r.recommended] || "";
        return '<div class="card mt-12" style="padding:14px">' +
          '<div class="row top" style="justify-content:space-between;gap:8px"><div class="grow" style="min-width:0">' +
          '<div class="row wrap gap-4"><b style="font-size:14px">' + esc(r.product_name) + "</b>" + pill("Recommended: " + (ACT_LABEL[r.recommended] || titleCase(r.recommended)), recCls, false) + '</div>' +
          '<div class="xs muted mt-4">' + esc(r.warehouse) + " · " + esc(r.sku || "") + " · " + num(r.available) + " available vs max " + num(r.max_stock) + (r.days_of_cover !== null && r.days_of_cover !== undefined ? " · " + num(r.days_of_cover, 0) + " days cover" : "") + "</div>" +
          '<div class="metric-row mt-8">' +
          '<div class="metric-chip"><span class="mc-label">Excess</span><span class="mc-value" style="color:var(--amber)">' + num(r.excess_qty) + " " + esc(r.unit) + '</span></div>' +
          '<div class="metric-chip"><span class="mc-label">Unit cost</span><span class="mc-value">' + gbp2(r.unit_cost) + '</span></div>' +
          '<div class="metric-chip"><span class="mc-label">Best recovery</span><span class="mc-value" style="color:var(--emerald)">' + gbp0(r.best_recovery) + '</span></div>' +
          "</div></div></div>" +
          '<div class="grid grid-2 mt-12" style="gap:8px">' + opts.map((o) => {
            const isRec = !!o.recommended;
            return '<div class="tile" style="border-color:' + (isRec ? "rgba(52,211,153,.45)" : "var(--line)") + ';padding:9px 10px">' +
              '<div class="row" style="justify-content:space-between"><b style="font-size:12px">' + esc(o.label) + "</b>" + (isRec ? pill("Best", "ok", false) : "") + "</div>" +
              '<div class="xs" style="color:#cbd6ec;margin-top:3px">' + gbp0(o.recovery) + " recovery · CO₂ " + num(o.co2_saved_kg, 1) + " kg</div>" +
              '<div class="xs faint">landfill −' + num(o.landfill_diverted_kg, 1) + " kg</div>" +
              '<button class="btn xs ' + (isRec ? "" : "ghost") + ' mt-8" style="width:100%" data-action="surplus-act" data-id="' + r.inventory_id + '" data-op="' + o.action + '">' + icon("arrow") + esc(o.label) + "</button>" +
              "</div>";
          }).join("") + "</div>" +
          '<div class="xs muted mt-8">' + esc(recOpt.note || "") + '</div></div>';
      }).join("") : '<div class="card">' + empty("No surplus stock — every location is at or below maximum stock.", "box") + "</div>";

      // returns ---------------------------------------------------------------
      html += '<div class="section-title"><span>Returns · ' + returns.length + "</span></div>";
      html += returns.length ? '<div class="card tight"><div class="list">' + returns.map((r) => '<div class="list-item" style="align-items:flex-start"><div class="avatar ' + (r.action === "restock" ? "emerald" : r.action === "resell" ? "amber" : "violet") + '" style="width:32px;height:32px">' + icon("refresh") + '</div><div class="li-main"><div class="row wrap gap-4"><span class="li-title" style="font-size:12.5px">' + esc(r.product_name) + " × " + num(r.qty) + " " + esc(r.unit || "") + "</span>" + pill(COND_CLASS[r.condition] || "", (r.condition === "new" ? "New" : r.condition === "opened" ? "Opened" : "Damaged"), false) + pill(ACT_LABEL[r.action] || titleCase(r.action), ACT_CLASS[r.action] || "", false) + pill(titleCase(String(r.ground || "change_of_mind").replace(/_/g, " ")), "outline", false) + (r.status === "pending_approval" ? pill("Awaiting approval", "warn", false) : r.status === "rejected" ? pill("Rejected", "bad", false) : "") + '</div><div class="li-sub">' + esc(r.code) + " · " + esc(r.customer_name) + " · refund " + gbp2(r.refund_amount) + (r.reason ? " · " + esc(r.reason) : "") + "</div></div><span class=\"xs muted\" style=\"flex:none\">" + timeAgo(r.created_at) + "</span></div>").join("") + "</div></div>" : '<div class="card">' + empty("No returns yet", "refresh") + "</div>";

      // listings ---------------------------------------------------------------
      html += '<div class="section-title"><span>Recommerce listings · ' + listings.length + "</span></div>";
      html += listings.length ? listings.map((l) => '<div class="card tight mb-8"><div class="row top" style="justify-content:space-between;gap:8px"><div class="grow" style="min-width:0"><div class="row wrap gap-4"><b style="font-size:12.5px">' + esc(l.code) + " · " + esc(l.product_name) + " × " + num(l.qty) + '</b>' + pill(ACT_LABEL[l.action] || titleCase(l.action), ACT_CLASS[l.action] || "", false) + pill(titleCase(l.status), l.status === "listed" ? "ok" : l.status === "donated" ? "violet" : "cyan", false) + (l.action === "resell" && !l.published ? pill("Internal — not published", "warn", false) : "") + '</div><div class="xs muted mt-4">' + esc(l.channel) + " · " + (l.action === "resell" ? "asking " + gbp2(l.asking_price) + " · est. recovery " + gbp0(l.recovery_estimate) : l.action === "recycle" ? "scrap recovery " + gbp0(l.recovery_estimate) : l.action === "donate" ? "community donation" : "internal reuse") + " · " + esc(l.source) + " · " + timeAgo(l.created_at) + "</div></div>" + (l.action === "resell" ? '<div class="right" style="flex:none"><div class="cand-price" style="font-size:15px">' + gbp2(l.asking_price) + '</div><div class="xs muted">asking</div></div>' : "") + "</div></div>").join("") : '<div class="card">' + empty("No recommerce listings yet", "tag") + "</div>";

      html += '<p class="faint xs center mt-12">Returns are assessed by condition — new restocks at 100% refund, opened is resold at 90%, damaged is recycled (or donated for food) at 50%. Surplus above maximum stock is scored across resell, reuse, donate and recycle by recovery, CO₂ saved and landfill diverted.</p></div>';
      return html;
    }
  };
})();
