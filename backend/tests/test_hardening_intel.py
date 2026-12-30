import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ascm.api import Api  # noqa: E402
from ascm.service import ServiceError, SupplyChainService  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.s = SupplyChainService(":memory:")

    def tearDown(self):
        self.s.close()


class ReturnsHardeningTests(Base):
    def test_faulty_gets_full_refund_and_quarantine_not_stock(self):
        inv_before = next(i for i in self.s.list_inventory() if i["product_id"] == 2004)
        res = self.s.create_return({"product_id": 2004, "qty": 2, "condition": "damaged", "ground": "faulty",
                                    "customer_name": "T"})
        self.assertEqual(res["assessment"]["refund_pct"], 1.0)
        self.assertTrue(res["assessment"]["statutory"])
        self.assertEqual(res["refund"], round(24.99 * 2, 2))
        self.assertEqual(res["assessment"]["action"], "quarantine")
        self.assertIsNotNone(res["quarantine"])
        self.assertEqual(res["quarantine"]["status"], "quarantined")
        self.assertIsNone(res["listing"])
        inv_after = next(i for i in self.s.list_inventory() if i["id"] == inv_before["id"])
        self.assertEqual(inv_after["on_hand"], inv_before["on_hand"])   # nothing released to stock

    def test_policy_change_controls_refund(self):
        self.s.update_policy("return_refund_change_of_mind_opened", "0.8")
        res = self.s.create_return({"product_id": 2001, "qty": 1, "condition": "opened", "unit_price": 100.0})
        self.assertEqual(res["refund"], 80.0)

    def test_customer_damage_no_refund_by_default(self):
        res = self.s.create_return({"product_id": 2001, "qty": 1, "condition": "damaged", "ground": "customer_damage"})
        self.assertEqual(res["refund"], 0.0)
        self.assertEqual(res["assessment"]["action"], "quarantine")
        self.assertIsNotNone(res["quarantine"])

    def test_no_inventory_cost_fallback_for_refund(self):
        # Construction materials have no sale price — a refund needs an explicit transaction price.
        with self.assertRaises(ServiceError) as ctx:
            self.s.create_return({"product_id": 1004, "qty": 1, "condition": "new", "ground": "change_of_mind"})
        self.assertIn("Original transaction price", ctx.exception.message)

    def test_sales_order_item_transaction_base_and_prior_refund_cap(self):
        so = self.s.create_sales_order({"channel_id": 2, "customer_name": "Ret Buyer",
                                        "items": [{"product_id": 2002, "qty": 4}]})   # hi-vis 12.50 × 4 = 50.00
        item_id = so["items"][0]["id"]
        r1 = self.s.create_return({"sales_order_item_id": item_id, "qty": 2, "condition": "new",
                                   "ground": "change_of_mind", "customer_name": "Ret Buyer"})
        self.assertEqual(r1["refund"], 25.0)   # uses original sale unit price, not inventory cost (8.50)
        self.assertEqual(r1["return"]["sales_order_item_id"], item_id)
        self.assertEqual(r1["return"]["unit_price"], 12.5)
        r2 = self.s.create_return({"sales_order_item_id": item_id, "qty": 2, "condition": "new",
                                   "ground": "change_of_mind", "customer_name": "Ret Buyer"})
        self.assertEqual(r2["prior_refunds"], 25.0)
        self.assertEqual(r2["refund"], 25.0)
        r3 = self.s.create_return({"sales_order_item_id": item_id, "qty": 2, "condition": "new",
                                   "ground": "change_of_mind", "customer_name": "Ret Buyer"})
        self.assertEqual(r3["refund"], 0.0)   # cumulative refund capped at the transaction value

    def test_approval_gate_blocks_disposition_until_approved(self):
        res = self.s.create_return({"product_id": 2001, "qty": 3, "condition": "new", "ground": "change_of_mind",
                                    "customer_name": "Big"})   # 449.97 > 250 limit
        self.assertTrue(res["requires_approval"])
        self.assertEqual(res["return"]["status"], "pending_approval")
        self.assertEqual(res["return"]["refund_status"], "pending_approval")
        self.assertIsNone(res["listing"])
        before = next(i for i in self.s.list_inventory() if i["product_id"] == 2001 and i["warehouse"].startswith("Shop"))["on_hand"]
        after = next(i for i in self.s.list_inventory() if i["product_id"] == 2001 and i["warehouse"].startswith("Shop"))["on_hand"]
        self.assertEqual(before, after)   # no stock movement before approval
        ap = self.s.approve_return(res["return"]["id"], "Finance Lead")
        self.assertTrue(ap["ok"])
        self.assertEqual(ap["return"]["status"], "processed")
        self.assertEqual(ap["return"]["approved_by"], "Finance Lead")
        self.assertEqual(ap["return"]["refund_status"], "recorded")
        now = next(i for i in self.s.list_inventory() if i["product_id"] == 2001 and i["warehouse"].startswith("Shop"))["on_hand"]
        self.assertEqual(now, before + 3)
        again = self.s.approve_return(res["return"]["id"])
        self.assertFalse(again["ok"])

    def test_reject_return_has_no_disposition(self):
        res = self.s.create_return({"product_id": 2001, "qty": 3, "condition": "new", "customer_name": "Big2"})
        rej = self.s.reject_return(res["return"]["id"], "Finance", "Outside returns window")
        self.assertTrue(rej["ok"])
        self.assertEqual(rej["return"]["status"], "rejected")
        self.assertEqual(rej["return"]["refund_status"], "rejected")
        self.assertIsNone(rej["return"]["listing"])

    def test_external_listings_require_authorisation_policy(self):
        self.assertFalse(self.s.invoke_integration({"capability": "genesis.demand_forecast"})["consequential"])
        r1 = self.s.create_return({"product_id": 2001, "qty": 1, "condition": "opened"})
        self.assertEqual(r1["listing"]["published"], 0)
        self.s.update_policy("allow_external_listings", "true")
        r2 = self.s.create_return({"product_id": 2001, "qty": 1, "condition": "opened"})
        self.assertEqual(r2["listing"]["published"], 1)
        self.assertEqual(r2["listing"]["channel"], "eBay")

    def test_quarantine_resolution_workflow(self):
        res = self.s.create_return({"product_id": 2001, "qty": 1, "condition": "damaged", "ground": "faulty"})
        qid = res["quarantine"]["id"]
        self.assertEqual(len(self.s.list_quarantine("quarantined")), 1)
        ok = self.s.resolve_quarantine(qid, {"action": "restock", "note": "Tested OK"})
        self.assertTrue(ok["ok"])
        self.assertEqual(ok["quarantine"]["status"], "released_stock")
        self.assertEqual(ok["quarantine"]["resolution"], "Tested OK")
        again = self.s.resolve_quarantine(qid, {"action": "recycle"})
        self.assertFalse(again["ok"])
        res2 = self.s.create_return({"product_id": 2002, "qty": 1, "condition": "damaged", "ground": "transit_damage"})
        re = self.s.resolve_quarantine(res2["quarantine"]["id"], {"action": "resale"})
        self.assertTrue(re["ok"])
        self.assertEqual(re["listing"]["action"], "resell")
        with self.assertRaises(ServiceError):
            self.s.resolve_quarantine(qid, {"action": "launch"})
        with self.assertRaises(ServiceError):
            self.s.resolve_quarantine(9999, {"action": "restock"})


class SupplierIntelligenceTests(Base):
    def test_scorecards_cover_all_suppliers_and_persist_snapshot(self):
        rows = self.s.list_scorecards()
        self.assertEqual(len(rows), 21)
        self.assertEqual(rows[0]["grade"], "A")
        self.assertTrue(all(0 <= r["score"] <= 1 for r in rows))
        sc = self.s.supplier_scorecard(3)
        self.assertEqual(sc["supplier"]["name"], "SteelCore Fabrication")
        self.assertIn("methodology", sc)
        self.assertIn("uncertainty", sc)
        self.assertEqual(len(sc["evidence"]), 8)
        self.assertTrue(any("self-declared" in e["source"] for e in sc["evidence"]))
        snap = self.s.conn.execute("SELECT COUNT(*) FROM supplier_scorecards WHERE supplier_id=3").fetchone()[0]
        self.assertEqual(snap, 1)
        with self.assertRaises(ServiceError):
            self.s.supplier_scorecard(9999)

    def test_onboard_qualified_supplier(self):
        before = len(self.s.list_suppliers())
        res = self.s.onboard_supplier({"company_name": "Test Cement Co", "category": "Cement", "city": "Leeds",
                                       "certifications": ["ISO 9001"], "capacity_units": 500, "lead_time_days": 5})
        self.assertTrue(res["ok"])
        self.assertEqual(res["application"]["status"], "qualified")
        self.assertIsNotNone(res["supplier"])
        self.assertEqual(res["supplier"]["name"], "Test Cement Co")
        self.assertEqual(len(self.s.list_suppliers()), before + 1)
        self.assertIn("pending verification", res["application"]["decision_note"])

    def test_onboard_incomplete_goes_to_review_then_decided(self):
        res = self.s.onboard_supplier({"company_name": "No Certs Ltd", "category": "Timber", "city": "Hull",
                                       "certifications": [], "capacity_units": 50, "lead_time_days": 20})
        self.assertEqual(res["application"]["status"], "in_review")
        self.assertIsNone(res["supplier"])
        self.assertFalse(all(c["passed"] for c in res["checks"]))
        dec = self.s.decide_supplier_application(res["application"]["id"], {"decision": "qualified", "note": "Manual approval"})
        self.assertTrue(dec["ok"])
        self.assertEqual(dec["application"]["status"], "qualified")
        self.assertIsNotNone(dec["supplier"])
        res2 = self.s.onboard_supplier({"company_name": "Reject Me Ltd", "category": "Timber", "city": "Hull"})
        rej = self.s.decide_supplier_application(res2["application"]["id"], {"decision": "rejected", "note": "No certification"})
        self.assertEqual(rej["application"]["status"], "rejected")
        self.assertIsNone(rej["supplier"])
        with self.assertRaises(ServiceError):
            self.s.onboard_supplier({"company_name": "X"})
        with self.assertRaises(ServiceError):
            self.s.decide_supplier_application(9999, {"decision": "qualified"})

    def test_price_alerts_scan_acknowledge(self):
        hist = self.s.list_price_history()
        self.assertEqual(len(hist), 58)
        res = self.s.scan_price_alerts()
        self.assertGreater(res["created"], 0)
        open_alerts = self.s.list_price_alerts("open")
        self.assertGreaterEqual(len(open_alerts), 2 + res["created"])
        kinds = {a["kind"] for a in open_alerts}
        self.assertTrue(kinds.issubset({"price_rise", "price_drop", "offer_expiring", "market_move"}))
        self.assertTrue(any(a["kind"] == "price_rise" for a in open_alerts))
        # second scan does not duplicate
        again = self.s.scan_price_alerts()
        self.assertEqual(again["created"], 0)
        alert = open_alerts[0]
        ack = self.s.ack_price_alert(alert["id"], {"action": "acknowledge"})
        self.assertEqual(ack["alert"]["status"], "acknowledged")
        self.assertIsNotNone(ack["alert"]["acknowledged_at"])
        na = self.s.ack_price_alert(open_alerts[1]["id"], {"action": "dismiss"})
        self.assertEqual(na["alert"]["status"], "dismissed")
        with self.assertRaises(ServiceError):
            self.s.ack_price_alert(alert["id"], {"action": "explode"})
        with self.assertRaises(ServiceError):
            self.s.ack_price_alert(99999, {})


class IntegrationRegistryTests(Base):
    def test_systems_registry_and_contracts(self):
        systems = self.s.list_integration_systems()
        self.assertEqual(len(systems), 11)
        verified = {s["code"] for s in systems if s["repo_verified"]}
        self.assertEqual(verified, {"genesis", "agent_bridge", "agent_bridge_comm"})
        self.assertTrue(all(s["connected"] == 0 for s in systems))
        genesis = next(s for s in systems if s["code"] == "genesis")
        self.assertEqual(genesis["license"], "AGPL-3.0-only")
        self.assertEqual(genesis["language"], "Python")
        contracts = self.s.integration_contracts()
        self.assertEqual(contracts["contract_version"], "ascm-federation/1.0")
        self.assertGreaterEqual(len(contracts["capabilities"]), 8)

    def test_ping_is_honest_about_connectivity(self):
        p = self.s.ping_integration_system("genesis")
        self.assertTrue(p["ok"])
        self.assertFalse(p["connected"])
        self.assertEqual(p["mode"], "adapter_defined")
        self.assertTrue(p["repo_verified"])
        self.assertIn("No live service endpoint", p["detail"])
        p2 = self.s.ping_integration_system("mat")
        self.assertFalse(p2["repo_verified"])
        with self.assertRaises(ServiceError):
            self.s.ping_integration_system("nope")

    def test_invoke_local_fallback_and_queued_consequential_action(self):
        inv = self.s.invoke_integration({"capability": "genesis.demand_forecast"})
        self.assertEqual(inv["status"], "completed_local_fallback")
        self.assertFalse(inv["connected"])
        self.assertEqual(len(inv["result"]["items"]), 5)
        self.assertTrue(inv["outbox"]["code"].startswith("IOT-"))
        inv2 = self.s.invoke_integration({"capability": "agent_bridge.execute_task", "payload": {"task": "x"}})
        self.assertEqual(inv2["status"], "queued_not_executed")
        self.assertTrue(inv2["consequential"])
        inv3 = self.s.invoke_integration({"capability": "financial.cost_analysis"})
        self.assertIn("total_committed_cost", inv3["result"])
        self.assertEqual(len(self.s.list_integration_outbox()), 3)
        with self.assertRaises(ServiceError):
            self.s.invoke_integration({"capability": "unknown.thing"})


class HardeningApiTests(unittest.TestCase):
    def setUp(self):
        self.svc = SupplyChainService(":memory:")
        self.api = Api(self.svc)

    def tearDown(self):
        self.svc.close()

    def test_endpoints(self):
        checks = [
            ("GET", "/api/quarantine", None), ("GET", "/api/suppliers/scorecards", None),
            ("GET", "/api/suppliers/3/scorecard", None), ("GET", "/api/supplier-applications", None),
            ("GET", "/api/price-alerts", None), ("GET", "/api/integration/systems", None),
            ("GET", "/api/integration/contracts", None), ("GET", "/api/integration/outbox", None),
        ]
        for method, path, body in checks:
            status, payload = self.api.handle(method, path, {}, body or {})
            self.assertEqual(status, 200, path)
            self.assertTrue(payload["ok"], path)
        status, payload = self.api.handle("POST", "/api/integration/systems/genesis/ping", {}, {})
        self.assertEqual(status, 200)
        self.assertFalse(payload["connected"])
        status, payload = self.api.handle("POST", "/api/price-alerts/scan", {}, {})
        self.assertEqual(status, 200)
        self.assertGreater(payload["created"], 0)
        status, payload = self.api.handle("POST", "/api/suppliers/onboard", {}, {
            "company_name": "API Supplies", "category": "Fixings", "city": "Leeds", "certifications": ["ISO 9001"],
            "capacity_units": 200, "lead_time_days": 4})
        self.assertEqual(status, 201)
        self.assertEqual(payload["application"]["status"], "qualified")
        status, payload = self.api.handle("POST", "/api/integration/invoke", {}, {"capability": "mat.material_lookup", "payload": {"product_id": 1001}})
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "completed_local_fallback")


if __name__ == "__main__":
    unittest.main()
