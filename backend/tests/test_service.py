import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ascm.service import ServiceError, SupplyChainService  # noqa: E402


class ServiceTestBase(unittest.TestCase):
    def setUp(self):
        self.s = SupplyChainService(":memory:")

    def tearDown(self):
        self.s.close()


class SeedAndQueryTests(ServiceTestBase):
    def test_seed_counts(self):
        self.assertEqual(len(self.s.list_suppliers()), 19)
        self.assertEqual(len(self.s.list_products()), 36)
        self.assertEqual(len(self.s.list_projects()), 4)
        self.assertEqual(len(self.s.list_requirements()), 8)
        self.assertEqual(len(self.s.list_robots()), 6)
        self.assertEqual(len(self.s.list_devices()), 8)
        self.assertEqual(len(self.s.list_protocols()), 19)
        self.assertEqual(len(self.s.list_inventory()), 13)
        self.assertEqual(len(self.s.list_shipments()), 4)

    def test_products_parsed_and_priced(self):
        products = self.s.list_products()
        steel = next(p for p in products if p["sku"] == "STL-BEAM-203")
        self.assertEqual(steel["spec"]["dim_mm"], 203)
        self.assertIsInstance(steel["certifications"], list)
        self.assertEqual(steel["price_range"]["offers"], 3)

    def test_requirements_sorted_with_high_priority_first(self):
        reqs = self.s.list_requirements()
        self.assertEqual(reqs[0]["status"], "open")
        self.assertEqual(reqs[0]["priority"], "high")

    def test_overview_kpis(self):
        o = self.s.overview()
        k = o["kpis"]
        self.assertEqual(k["open_requirements"], 5)
        self.assertEqual(k["active_rfqs"], 1)
        self.assertEqual(k["pending_approvals"], 1)
        self.assertEqual(k["low_stock"], 7)
        self.assertEqual(k["fleet_total"], 6)
        self.assertEqual(k["fleet_ready"], 5)
        self.assertEqual(k["suppliers"], 19)
        self.assertGreater(k["inventory_value"], 0)
        self.assertGreater(k["savings_identified"], 0)
        self.assertEqual(len(o["pipeline"]), 5)
        self.assertTrue(o["spend_by_category"])
        self.assertLessEqual(len(o["events"]), 12)

    def test_report_meta(self):
        meta = self.s.report_meta()
        self.assertEqual(meta["system"], "AI Supply Chain Management System")
        self.assertEqual(meta["stats"]["suppliers"], 19)
        self.assertGreaterEqual(meta["stats"]["protocols"], 15)
        self.assertTrue(meta["endpoints"])


class AnalysisTests(ServiceTestBase):
    def test_steel_requirement_recommends_lowest_landed_compliant_supplier(self):
        a = self.s.analyze_requirement(1)
        rec = a["recommended"]
        self.assertIsNotNone(rec)
        self.assertEqual(rec["supplier"]["name"], "SteelCore Fabrication")
        self.assertEqual(rec["match_level"], "EXACT")
        self.assertAlmostEqual(rec["landed"]["total"], 24602.46, places=1)
        self.assertEqual(rec["rank"], 1)
        self.assertGreater(rec["score"], 0.9)
        self.assertEqual(len(a["agent_trace"]), 7)
        self.assertEqual(a["agent_trace"][0]["agent"], "RequirementAgent")
        self.assertEqual(a["agent_trace"][-1]["agent"], "ProcurementAgent")
        self.assertTrue(any("Lowest total landed cost" in b for b in a["explain"]))

    def test_quality_floor_excludes_budget_supplier(self):
        a = self.s.analyze_requirement(1)
        budget = next(c for c in a["candidates"] if c["supplier"]["name"] == "Budget Trade Direct")
        self.assertIsNone(budget["rank"])
        self.assertIn("Quality", budget["excluded_reason"])
        self.assertIn(budget, a["excluded"])

    def test_substitute_candidate_classified(self):
        a = self.s.analyze_requirement(1)
        heavy = next(c for c in a["candidates"] if c["product_id"] == 1011)
        self.assertEqual(heavy["match_level"], "COMPATIBLE")

    def test_exact_product_has_cheapest_cost_component(self):
        a = self.s.analyze_requirement(1)
        feasible = [c for c in a["candidates"] if c["rank"]]
        self.assertEqual(a["recommended"]["score_components"]["cost"], 1.0)
        self.assertTrue(all(c["landed"]["total"] >= a["recommended"]["landed"]["total"] for c in feasible))

    def test_analysis_unknown_requirement(self):
        self.assertIsNone(self.s.analyze_requirement(9999))

    def test_create_requirement(self):
        a = self.s.create_requirement({"project_id": 1, "product_id": 1003, "qty": 30,
                                       "required_by": "2099-01-01", "priority": "high", "notes": "test"})
        self.assertEqual(a["requirement"]["status"], "open")
        self.assertIsNotNone(a["recommended"])
        self.assertEqual(len(self.s.list_requirements()), 9)

    def test_create_requirement_validation(self):
        with self.assertRaises(ServiceError):
            self.s.create_requirement({"project_id": 1, "product_id": 1003, "qty": -1})
        with self.assertRaises(ServiceError):
            self.s.create_requirement({"project_id": 999, "product_id": 1003, "qty": 1})


class RfqTests(ServiceTestBase):
    def test_rfq_detail_and_bid_ranking(self):
        d = self.s.rfq_detail(1)
        self.assertEqual(d["rfq"]["code"], "RFQ-1001")
        self.assertEqual(d["bid_count"], 3)
        self.assertIsNotNone(d["cheapest_bid_id"])
        self.assertIsNotNone(d["recommended_bid_id"])
        cheapest = next(b for b in d["bids"] if b["is_cheapest"])
        self.assertEqual(cheapest["landed_total"], min(b["landed_total"] for b in d["bids"]))
        self.assertGreater(d["potential_savings"], 0)

    def test_create_rfq_from_requirement(self):
        before = len(self.s.list_rfqs())
        d = self.s.create_rfq(1)
        self.assertEqual(d["rfq"]["status"], "open")
        self.assertEqual(d["rfq"]["requirement_id"], 1)
        self.assertGreaterEqual(d["bid_count"], 2)
        self.assertEqual(len(self.s.list_rfqs()), before + 1)
        # requirement moved to procuring
        req = next(r for r in self.s.list_requirements() if r["id"] == 1)
        self.assertEqual(req["status"], "procuring")
        # calling again returns the same open RFQ
        d2 = self.s.create_rfq(1)
        self.assertEqual(d2["rfq"]["id"], d["rfq"]["id"])

    def test_simulate_bid_supersedes_previous(self):
        before = self.s.rfq_detail(1)
        active_before = before["bid_count"]
        out = self.s.simulate_bid(1)
        self.assertIn("new_bid_id", out)
        active = [b for b in out["bids"] if b["status"] == "received"]
        self.assertEqual(len(active), active_before)
        superseded = [b for b in out["bids"] if b["status"] == "superseded"]
        self.assertEqual(len(superseded), 1)
        new_bid = next(b for b in out["bids"] if b["id"] == out["new_bid_id"])
        self.assertEqual(new_bid["submitted_at"] is not None, True)

    def test_award_creates_order_and_closes_rfq(self):
        # award the cheapest bid of RFQ 1 (Budget is excluded from recommendation but biddable → policy blocks/approves?)
        d = self.s.rfq_detail(1)
        # choose Northwind bid (within quality)
        northwind = next(b for b in d["bids"] if b["supplier_id"] == 1 and b["status"] == "received")
        res = self.s.award_rfq(1, northwind["id"])
        self.assertTrue(res["ok"])
        order = res["order"]
        self.assertEqual(order["supplier_id"], 1)
        self.assertEqual(order["rfq_id"], 1)
        self.assertIn(order["status"], ("approved", "pending_approval"))
        rfq = self.s.rfq_detail(1)["rfq"]
        self.assertEqual(rfq["status"], "awarded")
        self.assertEqual(rfq["awarded_supplier_id"], 1)
        # second award fails
        with self.assertRaises(ServiceError):
            self.s.award_rfq(1, northwind["id"])

    def test_award_auto_approves_small_orders_and_ships(self):
        # make a small RFQ so the total is below the auto-approval threshold
        a = self.s.create_requirement({"project_id": 1, "product_id": 1004, "qty": 2, "min_quality": 0.85})
        req_id = a["requirement"]["id"]
        self.s.update_policy("auto_approve_limit", "5000")
        rfq = self.s.create_rfq(req_id)
        bid = next(b for b in rfq["bids"] if b["status"] == "received" and b["supplier_id"] == 1)
        res = self.s.award_rfq(rfq["rfq"]["id"], bid["id"])
        self.assertTrue(res["ok"])
        self.assertEqual(res["order"]["status"], "approved")
        self.assertEqual(res["policy"]["decision"], "AUTO_APPROVED")
        shipments = [s for s in self.s.list_shipments() if s["order_id"] == res["order"]["id"]]
        self.assertEqual(len(shipments), 1)


class OrderFlowTests(ServiceTestBase):
    def test_approve_pending_order_creates_shipment(self):
        pending = [o for o in self.s.list_orders() if o["status"] == "pending_approval"]
        self.assertGreaterEqual(len(pending), 1)
        order = pending[0]
        res = self.s.approve_order(order["id"], "Tester")
        self.assertTrue(res["ok"])
        self.assertEqual(res["order"]["status"], "approved")
        self.assertEqual(res["order"]["approved_by"], "Tester")
        shipments = [s for s in self.s.list_shipments() if s["order_id"] == order["id"]]
        self.assertEqual(len(shipments), 1)
        approvals = [a for a in self.s.list_approvals() if a["order_id"] == order["id"]]
        self.assertEqual(approvals[0]["status"], "approved")
        # approving again is a no-op
        self.assertFalse(self.s.approve_order(order["id"])["ok"])

    def test_reject_pending_order(self):
        order = next(o for o in self.s.list_orders() if o["status"] == "pending_approval")
        res = self.s.reject_order(order["id"], "Tester", "Budget freeze")
        self.assertTrue(res["ok"])
        self.assertEqual(res["order"]["status"], "rejected")

    def test_receive_order_updates_inventory_and_movement(self):
        order = next(o for o in self.s.list_orders() if o["status"] == "in_transit")
        before = next(i for i in self.s.list_inventory() if i["product_id"] == order["product_id"])
        res = self.s.receive_order(order["id"])
        self.assertTrue(res["ok"])
        self.assertEqual(res["order"]["status"], "delivered")
        after = next(i for i in self.s.list_inventory() if i["id"] == before["id"])
        self.assertAlmostEqual(after["on_hand"], before["on_hand"] + order["qty"])
        moves = self.s.stock_movements(before["id"])
        self.assertEqual(moves[0]["type"], "in")
        self.assertEqual(moves[0]["reference"], order["po_number"])
        # shipment marked delivered
        ship = next(s for s in self.s.list_shipments() if s["order_id"] == order["id"])
        self.assertEqual(ship["status"], "delivered")
        # receiving twice is refused
        self.assertFalse(self.s.receive_order(order["id"])["ok"])


class InventoryFlowTests(ServiceTestBase):
    def test_proposals_cover_all_low_stock_items(self):
        proposals = self.s.inventory_proposals()
        self.assertEqual(len(proposals), 7)
        for p in proposals:
            self.assertTrue(p["suggested_qty"] > 0)
            self.assertIsNotNone(p["best_supply"])
            self.assertIn(p["action"], ("APPROVAL_REQUIRED", "RECOMMENDATION", "MANUAL_REVIEW", "AUTO_APPROVED", "BLOCKED"))
            self.assertGreaterEqual(p["savings_vs_worst"], 0)
        self.assertEqual(proposals[0]["stockout_risk"], "critical")

    def test_replenish_creates_pending_order_by_default(self):
        prop = self.s.inventory_proposals()[0]
        res = self.s.replenish(prop["inventory_id"])
        self.assertTrue(res["ok"])
        self.assertTrue(res["approval_required"])
        self.assertEqual(res["order"]["status"], "pending_approval")
        self.assertEqual(res["order"]["qty"], prop["suggested_qty"])
        approvals = [a for a in self.s.list_approvals() if a["order_id"] == res["order"]["id"]]
        self.assertEqual(approvals[0]["status"], "pending")

    def test_auto_limit_mode_auto_approves_small_replenishment(self):
        self.s.update_policy("automation_mode", "auto_limit")
        self.s.update_policy("auto_approve_limit", "20000")
        prop = next(p for p in self.s.inventory_proposals() if p["product_name"].startswith("PVC Ball Valve"))
        self.assertEqual(prop["action"], "AUTO_APPROVED")
        res = self.s.replenish(prop["inventory_id"])
        self.assertTrue(res["ok"])
        self.assertFalse(res["approval_required"])
        self.assertEqual(res["order"]["status"], "approved")

    def test_replenish_refused_when_stock_healthy(self):
        healthy = next(i for i in self.s.list_inventory() if i["status"] == "ok")
        res = self.s.replenish(healthy["id"])
        self.assertFalse(res["ok"])

    def test_adjust_inventory_records_movement(self):
        inv = next(i for i in self.s.list_inventory() if i["product_id"] == 1003)
        res = self.s.adjust_inventory(inv["id"], -10, "Damaged in yard")
        self.assertTrue(res["ok"])
        self.assertAlmostEqual(res["inventory"]["on_hand"], inv["on_hand"] - 10)
        mv = self.s.stock_movements(inv["id"])[0]
        self.assertEqual(mv["type"], "out")
        self.assertEqual(mv["reason"], "Damaged in yard")

    def test_policy_validation(self):
        with self.assertRaises(ServiceError):
            self.s.update_policy("auto_approve_limit", "abc")
        with self.assertRaises(ServiceError):
            self.s.update_policy("automation_mode", "nonsense")
        with self.assertRaises(ServiceError):
            self.s.update_policy("require_approved_suppliers", "maybe")
        with self.assertRaises(ServiceError):
            self.s.update_policy("does_not_exist", "1")


class TwinAndCommsTests(ServiceTestBase):
    def test_supplier_failure_has_impact_and_mitigations(self):
        out = self.s.twin_simulate({"scenario": "supplier_failure", "target_id": 3, "magnitude": 0.8})
        self.assertEqual(out["scenario"], "supplier_failure")
        self.assertEqual(out["target"]["name"], "SteelCore Fabrication")
        self.assertTrue(out["metrics"])
        self.assertTrue(out["mitigations"])
        self.assertTrue(out["timeline"])
        self.assertLess(out["resilience_score"], 100)

    def test_route_disruption(self):
        out = self.s.twin_simulate({"scenario": "route_disruption", "target_id": 2, "magnitude": 0.6})
        self.assertEqual(out["scenario"], "route_disruption")
        self.assertEqual(out["target"]["id"], 2)
        self.assertGreaterEqual(out["resilience_score"], 0)

    def test_demand_spike_fields(self):
        out = self.s.twin_simulate({"scenario": "demand_spike", "target_id": 1009, "magnitude": 0.5})
        self.assertEqual(out["target"]["name"], "Solar Panel 400W Mono")
        labels = [m["label"] for m in out["metrics"]]
        self.assertIn("Days of cover", labels)
        self.assertIn("Stockout date", labels)

    def test_price_shock(self):
        out = self.s.twin_simulate({"scenario": "price_shock", "target_id": "Structural steel", "magnitude": 0.15})
        self.assertEqual(out["scenario"], "price_shock")
        self.assertIn("Structural steel", out["title"])
        self.assertGreater(len(out["details"]), 0)

    def test_protocol_selection_underwater(self):
        out = self.s.select_protocol({"environment": "underwater", "profile": "balanced"})
        self.assertEqual(out["primary"]["name"], "Optical Underwater")
        self.assertEqual(out["chain"][0], "Optical Underwater")
        self.assertIn("rationale", out)
        self.assertTrue(any(r["name"] == "Acoustic Underwater" for r in out["ranked"]))

    def test_protocol_selection_excludes_future(self):
        out = self.s.select_protocol({"environment": "warehouse", "profile": "throughput"})
        names = [r["name"] for r in out["ranked"]]
        self.assertNotIn("6G", names)
        self.assertEqual(out["primary"]["name"], "Ethernet")

    def test_route_plan_service(self):
        plan = self.s.route_plan({"stops": [
            {"name": "Riverside", "lat": 53.4723, "lon": -2.2540},
            {"name": "Salford", "lat": 53.4897, "lon": -2.3030},
            {"name": "Bolton", "lat": 53.5780, "lon": -2.4210},
        ]})
        self.assertEqual(plan["stops"], 3)
        self.assertGreater(plan["total_km"], 0)
        with self.assertRaises(ServiceError):
            self.s.route_plan({"stops": []})
        with self.assertRaises(ServiceError):
            self.s.route_plan({"stops": [{"name": "bad"}]})


class RoboticsTests(ServiceTestBase):
    def test_assign_robot_success(self):
        res = self.s.assign_robot(2, {"task": "Inspect roof membrane", "project_id": 2, "priority": "high"})
        self.assertTrue(res["ok"])
        self.assertEqual(res["robot"]["status"], "working")
        self.assertEqual(res["robot"]["current_task"], "Inspect roof membrane")
        tasks = self.s.list_robot_tasks()
        self.assertEqual(tasks[0]["task"], "Inspect roof membrane")

    def test_assign_robot_in_maintenance_refused(self):
        res = self.s.assign_robot(6, {"task": "Weld bracket"})
        self.assertFalse(res["ok"])
        self.assertIn("maintenance", res["message"])

    def test_assign_robot_requires_task(self):
        with self.assertRaises(ServiceError):
            self.s.assign_robot(1, {"task": "  "})

    def test_low_battery_guard(self):
        self.s.conn.execute("UPDATE robots SET battery=5 WHERE id=4")
        res = self.s.assign_robot(4, {"task": "Deliver parcel"})
        self.assertFalse(res["ok"])
        self.assertIn("battery", res["message"].lower())


class ResetTests(ServiceTestBase):
    def test_reset_restores_seed(self):
        self.s.create_requirement({"project_id": 1, "product_id": 1003, "qty": 5})
        self.assertEqual(len(self.s.list_requirements()), 9)
        self.s.reset()
        self.assertEqual(len(self.s.list_requirements()), 8)
        self.assertEqual(len(self.s.list_orders()), 5)


if __name__ == "__main__":
    unittest.main()
