"use strict";
// No browser or external services: test actual view and offline seed adapter.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
global.window = global;
global.location = { protocol: "file:" };
const front = path.join(__dirname, "..", "frontend");
for (const file of ["demo-data.js","demo-backend.js","demo-commerce.js","core.js","views-main.js","views-ops.js"]) {
  vm.runInThisContext(fs.readFileSync(path.join(front, file), "utf8"), { filename: file });
}
(async function() {
  const d = await Views.inventory.load();
  assert(d.lifecycle.available);
  assert(d.lifecycle.batches.length > 0);
  assert(d.lifecycle.batches.every(row => row.snapshot && row.eligible_qty === null));
  const html = Views.inventory.render(d);
  assert(html.includes("Offline seed snapshot only"));
  assert(html.includes("Eligible quantity: Not verified"));
  assert(html.includes("Recorded recalls"));
  global.location.protocol = "http:";
  ASCM.state.mode = "api";
  d.lifecycle = {available: true, batches: [{product_name:"<test>", lot_code:"lot-1", status:"recalled", reserved:0, eligible_qty:0, unit:"kg", blocked_reason:"open recall"}], recalls: [{product_name:"<test>", status:"open", lot_code:"lot-1", reason:"<reason>"}]};
  const live = Views.inventory.render(d);
  assert(live.includes("Eligible quantity: 0 kg"));
  assert(live.includes("open recall"));
  assert(live.includes("&lt;test&gt;"));
  assert(live.includes("&lt;reason&gt;"));
  assert(!live.includes("<test>"));
  assert(!live.includes("Offline seed snapshot only"));
  d.lifecycle = {available: false};
  assert(Views.inventory.render(d).includes("Lifecycle records unavailable"));
  const rows = [
    {product_name:"Fractional", lot_code:"lot-small", status:"available", reserved:0.25, eligible_qty:0.125, unit:"kg"},
    {product_name:"Malformed", reserved:null, eligible_qty:-1, unit:"kg"}
  ];
  d.lifecycle = {available:true, batches:rows, recalls:[{product_name:"Closed first",status:"closed"},{product_name:"Open first",status:"open"}]};
  const precise = Views.inventory.render(d);
  assert(precise.includes('aria-labelledby="lifecycle-title"'));
  assert(precise.includes('role="listitem"'));
  assert(precise.indexOf("Open first") < precise.indexOf("Closed first"));
  assert(precise.includes("Reserved: 0.25 kg · Eligible quantity: 0.125 kg"));
  assert(precise.includes("Reserved: Not verified kg · Eligible quantity: Not verified"));
  assert(precise.includes("1 open recall records"));
  d.lifecycle = {available:true,batches:[{...rows[0],snapshot:true}],recalls:[{product_name:"Live data",status:"open"}]};
  assert(Views.inventory.render(d).includes("unavailable or from mixed sources"));
  assert(!Views.inventory.render(d).includes("Live data"));
  d.lifecycle = {available:true,batches:[null],recalls:[]};
  assert(Views.inventory.render(d).includes("unavailable or from mixed sources"));
  global.fetch = async url => {
    if (url.includes("/stock-batches")) throw Error("Synthetic network interruption");
    return {ok:true,json:async()=>({ok:true,data:[]})};
  };
  ASCM.state.mode = "api";
  const mixed = await Views.inventory.load();
  assert.equal(mixed.lifecycle.available,false);
  assert(Views.inventory.render(mixed).includes("unavailable or from mixed sources"));
  console.log("Lifecycle view: 23 assertions passed (offline seed, live source, accessible status, fractional/missing quantities, mixed-source rejection)");
})().catch(err => { console.error(err); process.exitCode=1; });
