import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ascm import engines  # noqa: E402
from ascm.api import Api  # noqa: E402
from ascm.service import ServiceError, SupplyChainService  # noqa: E402


class RecommerceEngineTests(unittest.TestCase):
    def test_return_assessment_rules(self):
        new = engines.return_assessment("new", "change_of_mind")
        self.assertEqual(new["refund_pct"], 1.0)
        self.assertEqual(new["action"], "restock")
        opened = engines.return_assessment("opened", "change_of_mind")
        self.assertEqual(opened["refund_pct"], 1.0)   # no automatic deduction purely for opened packaging
        self.assertEqual(opened["action"], "resell")
        damaged = engines.return_assessment("damaged", "change_of_mind")
        self.assertEqual(damaged["refund_pct"], 0.0)
        self.assertEqual(damaged["action"], "quarantine")
        faulty = engines.return_assessment("damaged", "faulty")
        self.assertEqual(faulty["refund_pct"], 1.0)
        self.assertTrue(faulty["statutory"])
        self.assertEqual(faulty["action"], "quarantine")
        custom = engines.return_assessment("opened", "change_of_mind", {"return_refund_change_of_mind_opened": "0.8"})
        self.assertEqual(custom["refund_pct"], 0.8)
        cust_dmg = engines.return_assessment("damaged", "customer_damage")
        self.assertEqual(cust_dmg["action"], "quarantine")
        self.assertEqual(cust_dmg["refund_pct"], 0.0)
        unknown = engines.return_assessment("weird", "bogus")
        self.assertEqual(unknown["condition"], "new")
        self.assertEqual(unknown["ground"], "change_of_mind")

    def test_surplus_options_recommend_by_recovery(self):
        retail = engines.surplus_options({"id": 2001, "marketplace_ok": 1}, 4, 78.0, 149.99)
        by = {o["action"]: o for o in retail}
        self.assertEqual(len(retail), 4)
        self.assertEqual(by["resell"]["recovery"], round(0.55 * 149.99 * 4, 2))
        self.assertTrue(by["resell"]["recommended"])
        self.assertFalse(by["reuse"]["recommended"])
        self.assertGreater(by["resell"]["co2_saved_kg"], 0)
        material = engines.surplus_options({"id": 1004}, 100, 13.5, None)
        mb = {o["action"]: o for o in material}
        self.assertTrue(mb["reuse"]["recommended"])
        self.assertEqual(mb["reuse"]["recovery"], round(0.8 * 13.5 * 100, 2))
        self.assertEqual(mb["resell"]["recovery"], round(0.55 * 13.5 * 1.15 * 100, 2))
        self.assertEqual(mb["donate"]["recovery"], 0.0)
        self.assertGreater(mb["recycle"]["landfill_diverted_kg"], mb["resell"]["landfill_diverted_kg"])


class RecommerceBase(unittest.TestCase):
    def setUp(self):
        self.s = SupplyChainService(":memory:")

    def tearDown(self):
        self.s.close()


class SurplusTests(RecommerceBase):
    def test_surplus_opportunities(self):
        rows = self.s.surplus_opportunities()
        self.assertEqual(len(rows), 2)
        by_name = {r["product_name"]: r for r in rows}
        osb = next(r for n, r in by_name.items() if n.startswith("OSB3"))
        drill = next(r for n, r in by_name.items() if n.startswith("Hammer Drill"))
        self.assertEqual(osb["excess_qty"], 140.0)
        self.assertEqual(osb["recommended"], "reuse")
        self.assertEqual(osb["best_recovery"], 1512.0)
        self.assertEqual(drill["excess_qty"], 16.0)
        self.assertEqual(drill["recommended"], "resell")
        self.assertEqual(drill["best_recovery"], round(0.55 * 24.99 * 16, 2))
        self.assertEqual(len(drill["options"]), 4)

    def test_act_surplus_resell_creates_listing_and_draws_stock(self):
        drill_row = next(r for r in self.s.surplus_opportunities() if r["product_name"].startswith("Hammer Drill"))
        before = next(i for i in self.s.list_inventory() if i["id"] == drill_row["inventory_id"])
        res = self.s.act_surplus(drill_row["inventory_id"], {"action": "resell", "qty": 2})
        self.assertTrue(res["ok"])
        self.assertEqual(res["action"], "resell")
        self.assertEqual(res["qty"], 2.0)
        self.assertEqual(res["listing"]["action"], "resell")
        self.assertEqual(res["listing"]["status"], "listed")
        self.assertEqual(res["listing"]["channel"], "eBay")
        self.assertAlmostEqual(res["listing"]["asking_price"], round(24.99 * 0.6, 2), places=2)
        self.assertEqual(res["listing"]["source"], "surplus")
        after = next(i for i in self.s.list_inventory() if i["id"] == drill_row["inventory_id"])
        self.assertAlmostEqual(after["on_hand"], before["on_hand"] - 2)
        mv = self.s.stock_movements(drill_row["inventory_id"])[0]
        self.assertEqual(mv["type"], "out")
        self.assertEqual(mv["reason"], "Surplus recommerce resale")
        self.assertGreater(res["co2_saved_kg"], 0)

    def test_act_surplus_reuse_and_limits(self):
        osb_row = next(r for r in self.s.surplus_opportunities() if r["product_name"].startswith("OSB3"))
        over = self.s.act_surplus(osb_row["inventory_id"], {"action": "reuse", "qty": 999})
        self.assertFalse(over["ok"])
        self.assertIn("Only 140", over["message"])
        res = self.s.act_surplus(osb_row["inventory_id"], {"action": "reuse"})
        self.assertTrue(res["ok"])
        self.assertEqual(res["recovery"], 1512.0)
        self.assertEqual(res["listing"]["status"], "reused")
        self.assertEqual(res["listing"]["channel"], "Internal transfer")
        again = self.s.act_surplus(osb_row["inventory_id"], {"action": "resell", "qty": 1})
        self.assertFalse(again["ok"])
        self.assertIn("No surplus", again["message"])

    def test_act_surplus_validation(self):
        drill_row = next(r for r in self.s.surplus_opportunities() if r["product_name"].startswith("Hammer Drill"))
        with self.assertRaises(ServiceError):
            self.s.act_surplus(drill_row["inventory_id"], {"action": "burn"})
        with self.assertRaises(ServiceError):
            self.s.act_surplus(99999, {"action": "resell"})
        normal = next(i for i in self.s.list_inventory() if i["product_id"] == 1003 and i["warehouse"].startswith("Central"))
        res = self.s.act_surplus(normal["id"], {"action": "resell"})
        self.assertFalse(res["ok"])


class ReturnTests(RecommerceBase):
    def test_new_return_restocks(self):
        inv_before = next(i for i in self.s.list_inventory() if i["product_id"] == 2003)
        res = self.s.create_return({"product_id": 2003, "qty": 2, "condition": "new", "customer_name": "Tester",
                                    "unit_price": 11.99, "reason": "Changed mind"})
        self.assertTrue(res["ok"])
        self.assertEqual(res["assessment"]["action"], "restock")
        self.assertEqual(res["refund"], 23.98)
        self.assertIsNone(res["listing"])
        self.assertEqual(res["return"]["code"].split("-")[0], "RET")
        inv_after = next(i for i in self.s.list_inventory() if i["product_id"] == 2003)
        self.assertAlmostEqual(inv_after["on_hand"], inv_before["on_hand"] + 2)
        mv = self.s.stock_movements(inv_before["id"])[0]
        self.assertEqual(mv["type"], "in")
        self.assertEqual(mv["reference"], res["return"]["code"])
        self.assertEqual(mv["reason"], "Customer return — restocked (AVAILABLE)")

    def test_opened_return_creates_internal_listing_full_refund(self):
        res = self.s.create_return({"product_id": 2001, "qty": 1, "condition": "opened", "customer_name": "Tester"})
        self.assertEqual(res["assessment"]["action"], "resell")
        self.assertEqual(res["refund"], 149.99)   # policy-driven, no automatic 10% deduction
        self.assertIsNotNone(res["listing"])
        self.assertEqual(res["listing"]["source"], "return")
        self.assertEqual(res["listing"]["status"], "listed")
        self.assertEqual(res["listing"]["published"], 0)   # internal record only
        self.assertIn("not published", res["listing"]["channel"].lower())
        self.assertEqual(res["return"]["listing_id"], res["listing"]["id"])

    def test_damaged_returns_go_to_quarantine(self):
        timber = self.s.create_return({"product_id": 1003, "qty": 2, "condition": "damaged", "unit_price": 8.6})
        self.assertEqual(timber["assessment"]["action"], "quarantine")
        self.assertIsNone(timber["listing"])
        self.assertIsNotNone(timber["quarantine"])
        self.assertEqual(timber["quarantine"]["status"], "quarantined")
        self.assertEqual(timber["refund"], 0.0)
        food = self.s.create_return({"product_id": 2005, "qty": 1, "condition": "damaged", "ground": "faulty"})
        self.assertEqual(food["assessment"]["action"], "quarantine")
        self.assertEqual(food["refund"], 36.00)   # statutory faulty refund regardless of condition
        self.assertIsNotNone(food["quarantine"])

    def test_return_validation(self):
        with self.assertRaises(ServiceError):
            self.s.create_return({"product_id": 99999, "qty": 1})
        with self.assertRaises(ServiceError):
            self.s.create_return({"product_id": 2001, "qty": 0})
        with self.assertRaises(ServiceError):
            self.s.create_return({"product_id": 2001, "qty": 1, "condition": "melted"})
        with self.assertRaises(ServiceError):
            self.s.create_return({"product_id": 2001, "qty": "abc"})

    def test_seeded_return_and_listing_and_summary(self):
        rets = self.s.list_returns()
        self.assertEqual(len(rets), 1)
        self.assertEqual(rets[0]["action"], "restock")
        self.assertEqual(rets[0]["refund_amount"], 62.50)
        listings = self.s.list_recommerce()
        self.assertEqual(len(listings), 1)
        self.assertEqual(listings[0]["action"], "resell")
        self.assertEqual(listings[0]["published"], 0)   # internal record, not published externally
        self.assertIn("not published", listings[0]["channel"].lower())
        summary = self.s.commerce_summary()
        self.assertEqual(summary["returns"]["total"], 1)
        self.assertEqual(summary["recommerce"]["listings"], 1)
        self.assertEqual(summary["recommerce"]["surplus_items"], 2)


class RecommerceApiTests(unittest.TestCase):
    def setUp(self):
        self.svc = SupplyChainService(":memory:")
        self.api = Api(self.svc)

    def tearDown(self):
        self.svc.close()

    def test_endpoints(self):
        status, payload = self.api.handle("GET", "/api/returns")
        self.assertEqual(status, 200)
        self.assertEqual(len(payload["data"]), 1)
        status, payload = self.api.handle("GET", "/api/surplus")
        self.assertEqual(status, 200)
        self.assertEqual(len(payload["data"]), 2)
        row = payload["data"][0]
        status, payload = self.api.handle("POST", f"/api/surplus/{row['inventory_id']}/act", {}, {"action": "donate", "qty": 1})
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["listing"]["status"], "donated")
        status, payload = self.api.handle("POST", "/api/returns", {}, {"product_id": 2001, "qty": 1, "condition": "opened", "unit_price": 149.99})
        self.assertEqual(status, 201)
        self.assertEqual(payload["assessment"]["action"], "resell")
        status, payload = self.api.handle("GET", "/api/recommerce")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(payload["data"]), 3)


if __name__ == "__main__":
    unittest.main()
