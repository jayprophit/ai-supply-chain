/* ASCM views (part 4): Framework contracts & call-off pricing. */
(function () {
  "use strict";
  const ASCM = window.ASCM;
  const { esc, num, gbp0, gbp2, titleCase, fmtDate } = ASCM.fmt;
  const { icon, pill, progress, empty } = ASCM;
  const { head, kpi } = ASCM.ui;
  const apiGet = ASCM.api.get;
  const Views = (window.Views = window.Views || {});
  const mem = ASCM.mem;

  Views.contracts = {
    title: "Contracts",
    async load() {
      const [contracts, products, suppliers] = await Promise.all([apiGet("/contracts"), apiGet("/products"), apiGet("/suppliers")]);
      mem.contracts = { contracts, products, suppliers };
      return { contracts, products, suppliers };
    },
    render(d) {
      const cs = d.contracts || [];
      const active = cs.filter((c) => c.effective_status === "active");
      const remainingValue = active.reduce((a, c) => a + Number(c.remaining_value || 0), 0);
      const calledValue = cs.reduce((a, c) => a + Number(c.called_off_value || 0), 0);
      const expSoon = active.filter((c) => c.days_left !== null && c.days_left !== undefined && c.days_left <= 30).length;
      let html = '<div class="view">' + head("Framework contracts", "Locked prices and committed volumes — call off at contract rates before the market moves.",
        '<button class="btn sm" data-action="new-contract">' + icon("plus") + "New contract</button>");
      html += '<div class="kpi-grid mb-12">' +
        kpi("Active contracts", String(active.length), cs.length + " total · locked prices", "lock", "emerald") +
        kpi("Remaining commitment", gbp0(remainingValue), "value at contract rates", "wallet", "violet") +
        kpi("Called off to date", gbp0(calledValue), "drawn against contracts", "cart", "") +
        kpi("Expiring ≤ 30 days", String(expSoon), expSoon ? "renew or re-tender" : "no renewal cliff", "clock", expSoon ? "amber" : "") +
        "</div>";
      html += cs.length ? cs.map((c) => {
        const st = c.effective_status;
        const stPill = st === "active" ? pill("Active", "ok") : st === "exhausted" ? pill("Exhausted", "warn") : st === "expired" ? pill("Expired", "bad") : pill(titleCase(st), "");
        const usedPct = Math.round(Number(c.used_pct || 0) * 100);
        const days = c.days_left;
        const ends = (days === null || days === undefined) ? "—" : (days >= 0 ? "ends " + fmtDate(c.end_date) + " (" + days + "d)" : "ended " + fmtDate(c.end_date));
        return '<div class="card mt-12" style="padding:14px">' +
          '<div class="row top" style="justify-content:space-between;gap:8px">' +
          '<div class="grow" style="min-width:0">' +
          '<div class="row wrap gap-4"><b style="font-size:14px">' + esc(c.title) + "</b>" + stPill + pill(c.code, "", false) + "</div>" +
          '<div class="xs muted mt-4">' + esc(c.supplier_name) + " · " + esc(c.product_name) + " · locked " + gbp2(c.unit_price) + " / " + esc(c.unit) + "</div>" +
          '<div class="mt-8">' + progress(c.used_pct || 0, usedPct >= 100 ? "rose" : usedPct >= 85 ? "amber" : "") +
          '<div class="xs muted mt-4">' + num(c.called_off_qty) + " of " + num(c.committed_qty) + " " + esc(c.unit) + " called off · " + usedPct + "% · " + num(c.remaining) + " remaining</div></div>" +
          "</div>" +
          '<div class="right" style="flex:none;min-width:104px">' +
          '<div class="cand-price" style="font-size:17px">' + gbp0(c.remaining_value) + "</div>" +
          '<div class="xs muted">remaining value</div>' +
          '<div class="xs ' + (days !== null && days !== undefined && days <= 30 ? "" : "muted") + '" style="margin-top:4px">' + ends + "</div>" +
          (st === "active" ? '<button class="btn sm mt-8" data-action="calloff" data-id="' + c.id + '">' + icon("check") + "Call off</button>" : "") +
          "</div>" +
          "</div>" +
          (c.notes ? '<div class="xs muted mt-8">' + esc(c.notes) + "</div>" : "") +
          "</div>";
      }).join("") : '<div class="card">' + empty("No framework contracts yet — create one to lock prices and volumes.", "lock") + "</div>";
      html += '<p class="faint xs center mt-12">Contract prices override market offers in fulfilment quotes — the quote engine compares contract call-offs, supplier orders, marketplace listings and stock side by side, and advice switches to “Use contract” when an active contract covers the quantity.</p></div>';
      return html;
    }
  };
})();
