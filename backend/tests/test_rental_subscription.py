import os
import sys
import unittest
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ascm import engines  # noqa: E402
from ascm.api import Api  # noqa: E402
from ascm.service import ServiceError, SupplyChainService  # noqa: E402


class RentalSubscriptionBase(unittest.TestCase):
    def setUp(self):
        self.s = SupplyChainService(":memory:")

    def tearDown(self):
        self.s.close()


class RentalCatalogueTests(RentalSubscriptionBase):
    def test_rental_and_subscription_products(self):
        for pid in (2022, 2023, 2024, 2025):
            p = self.s._product(pid)
            self.assertEqual(p["commerce_type"], "rental")
            self.assertIn("deposit", p["spec"])
            self.assertIn("late_fee_per_day", p["spec"])
        for pid in (2026, 2027, 2028):
            p = self.s._product(pid)
            self.assertEqual(p["commerce_type"], "subscription")
            self.assertIn("interval", p["spec"])
        channels = {c["code"]: c for c in self.s.list_channels()}
        self.assertIn("hire_desk", channels)
        self.assertIn("subscription_store", channels)

    def test_rental_options_ignore_fleet_count_as_periods(self):
        # Mini excavator has 3 machines in the fleet; hiring for 5 days must still be eligible.
        fo = self.s.fulfilment_options(2022, 5, channel_id=11)
        rental = [o for o in fo["options"] if o["source"] == "rental"]
        self.assertEqual(len(rental), 1)
        self.assertTrue(rental[0]["eligible"])
        self.assertIsNone(rental[0]["excluded_reason"])
        self.assertEqual(fo["recommended"]["source"], "rental")

    def test_rental_option_terms(self):
        fo = self.s.fulfilment_options(2022, 3, channel_id=11)
        opt = fo["recommended"]
        self.assertEqual(opt["source"], "rental")
        self.assertEqual(opt["title"], "Hire from PlantHire Direct")
        self.assertIn("Rental", opt["badges"])
        self.assertIn("Refundable deposit", opt["badges"])
        d = opt["detail"]
        self.assertEqual(d["deposit"], 300.0)
        self.assertEqual(d["late_fee_per_day"], 60.0)
        self.assertEqual(d["period_units"], 3)
        self.assertEqual(d["rate_unit"], "day")
        self.assertAlmostEqual(opt["total_cost"], 596.52, places=1)
        start = engines.parse_date(d["start_date"])
        ret = engines.parse_date(d["return_date"])
        self.assertEqual((ret - start).days, 3)
        self.assertIn("deposit", opt["subtitle"])

    def test_two_hire_options_for_mixer(self):
        fo = self.s.fulfilment_options(2025, 2, channel_id=11)
        rental = [o for o in fo["options"] if o["source"] == "rental"]
        self.assertEqual({o["provider"] for o in rental}, {"PlantHire Direct", "ToolMart Trade & Retail"})
        self.assertEqual(fo["recommended"]["provider"], "PlantHire Direct")

    def test_subscription_option_terms(self):
        fo = self.s.fulfilment_options(2027, 1, channel_id=12)
        opt = fo["recommended"]
        self.assertEqual(opt["source"], "subscription")
        self.assertEqual(opt["title"], "Subscribe via RoastWorks Coffee Co")
        self.assertIn("Subscription", opt["badges"])
        self.assertEqual(opt["detail"]["interval"], "monthly")
        self.assertEqual(opt["detail"]["qty_per_delivery"], 1)
        milk = self.s.fulfilment_options(2026, 2, channel_id=12)
        self.assertEqual(milk["recommended"]["source"], "subscription")
        self.assertEqual(milk["recommended"]["provider"], "FreshFarm Foods")

    def test_advice_for_rental_and_subscription(self):
        self.assertEqual(self.s.price_advice(2022, 3)["advice"], "USE_CONTRACT")   # plant hire rate card
        self.assertEqual(self.s.price_advice(2022, 50)["advice"], "LOCK_PRICE")    # above remaining 42 -> market
        self.assertEqual(self.s.price_advice(2027, 1)["advice"], "LOCK_PRICE")     # coffee rising
        self.assertEqual(self.s.price_advice(2025, 2)["advice"], "BUY_NOW")


class RentalFlowTests(RentalSubscriptionBase):
    def test_fulfil_rental_order_creates_agreement(self):
        self.s.update_policy("auto_approve_limit", "5000")
        so = self.s.create_sales_order({"channel_id": 11, "customer_name": "Tester Hire",
                                        "items": [{"product_id": 2022, "qty": 2}]})
        self.assertIn(so["items"][0]["preview"]["source"], ("rental", "contract"))
        before = len(self.s.list_rental_agreements())
        res = self.s.fulfil_sales_order(so["id"], {"choices": {str(so["items"][0]["id"]): "rental"}})
        self.assertTrue(res["ok"])
        self.assertEqual(res["status"], "fulfilled")
        item = res["items"][0]
        self.assertEqual(item["option_source"], "rental")
        self.assertEqual(item["status"], "scheduled")
        self.assertIn("RA-", item["ref"])
        ags = self.s.list_rental_agreements()
        self.assertEqual(len(ags), before + 1)
        ag = next(a for a in ags if a["code"] == item["ref"].split(" · ")[0])
        self.assertEqual(ag["status"], "active")
        self.assertEqual(ag["customer_name"], "Tester Hire")
        self.assertEqual(ag["qty"], 2)
        self.assertEqual(ag["rate_unit"], "day")
        self.assertEqual(ag["deposit"], 300.0)
        start = engines.parse_date(ag["start_date"])
        ret = engines.parse_date(ag["return_date"])
        self.assertEqual((ret - start).days, 2)
        ship = next(s for s in self.s.list_shipments() if s["mode"] == "Hire delivery" and "Hire" in s["carrier"])
        self.assertIsNotNone(ship)
        order = next(o for o in self.s.list_orders() if "Rental hire" in (o["notes"] or "") and "Tester" not in (o["notes"] or ""))
        self.assertEqual(order["status"], "approved")

    def test_rental_above_limit_needs_approval(self):
        so = self.s.create_sales_order({"channel_id": 11, "customer_name": "Approval Hire",
                                        "items": [{"product_id": 2022, "qty": 2}]})
        res = self.s.fulfil_sales_order(so["id"], {"choices": {str(so["items"][0]["id"]): "rental"}})
        self.assertTrue(res["ok"])
        self.assertEqual(res["status"], "in_progress")
        item = res["items"][0]
        self.assertEqual(item["status"], "awaiting_approval")
        ag = next(a for a in self.s.list_rental_agreements() if a["customer_name"] == "Approval Hire")
        self.assertEqual(ag["status"], "pending_approval")

    def test_return_rental_on_time(self):
        res = self.s.return_rental(1)
        self.assertTrue(res["ok"])
        self.assertEqual(res["days_late"], 0)
        self.assertEqual(res["late_fee"], 0.0)
        self.assertEqual(res["deposit_refund"], 300.0)
        self.assertEqual(res["agreement"]["status"], "returned")
        self.assertIsNotNone(res["agreement"]["returned_at"])
        again = self.s.return_rental(1)
        self.assertFalse(again["ok"])

    def test_late_return_charges_fee(self):
        due = (engines.now_dt() - timedelta(days=3)).date().isoformat()
        self.s.conn.execute("UPDATE rental_agreements SET return_date=? WHERE id=1", (due,))
        self.s.conn.commit()
        res = self.s.return_rental(1)
        self.assertTrue(res["ok"])
        self.assertEqual(res["days_late"], 3)
        self.assertEqual(res["late_fee"], 180.0)   # 3 days × £60 late fee
        self.assertEqual(res["deposit_refund"], 120.0)
        self.assertEqual(res["agreement"]["late_fee"], 180.0)

    def test_damage_fee_reduces_refund(self):
        res = self.s.return_rental(1, {"damage_fee": 50})
        self.assertTrue(res["ok"])
        self.assertEqual(res["deposit_refund"], 250.0)

    def test_return_unknown_raises(self):
        with self.assertRaises(ServiceError):
            self.s.return_rental(999)


class SubscriptionFlowTests(RentalSubscriptionBase):
    def test_fulfil_subscription_order_creates_subscription(self):
        self.s.update_policy("auto_approve_limit", "5000")
        so = self.s.create_sales_order({"channel_id": 12, "customer_name": "Tester Sub",
                                        "items": [{"product_id": 2027, "qty": 1}]})
        self.assertEqual(so["items"][0]["preview"]["source"], "subscription")
        before = len(self.s.list_subscriptions())
        res = self.s.fulfil_sales_order(so["id"])
        self.assertTrue(res["ok"])
        self.assertEqual(res["status"], "fulfilled")
        item = res["items"][0]
        self.assertEqual(item["option_source"], "subscription")
        self.assertEqual(item["status"], "scheduled")
        self.assertIn("SUB-", item["ref"])
        subs = self.s.list_subscriptions()
        self.assertEqual(len(subs), before + 1)
        sub = next(x for x in subs if x["code"] == item["ref"].split(" · ")[0])
        self.assertEqual(sub["status"], "active")
        self.assertEqual(sub["interval"], "monthly")
        self.assertEqual(sub["deliveries"], 1)
        self.assertEqual(sub["unit_price"], 22.00)
        due = engines.parse_date(sub["next_delivery"])
        self.assertGreaterEqual((due - engines.today_date()).days, 0)

    def test_subscription_above_limit_needs_approval(self):
        # Milk round for 40 deliveries in one order is well above the default auto-approval limit.
        so = self.s.create_sales_order({"channel_id": 12, "customer_name": "Big Milk Order",
                                        "items": [{"product_id": 2026, "qty": 40}]})
        res = self.s.fulfil_sales_order(so["id"])
        self.assertEqual(res["status"], "in_progress")
        self.assertEqual(res["items"][0]["status"], "awaiting_approval")
        sub = next(x for x in self.s.list_subscriptions() if x["customer_name"] == "Big Milk Order")
        self.assertEqual(sub["status"], "pending_approval")

    def test_deliver_subscription_advances_schedule(self):
        sub = next(x for x in self.s.list_subscriptions() if x["id"] == 1)
        before_date = engines.parse_date(sub["next_delivery"])
        before_deliveries = sub["deliveries"]
        res = self.s.deliver_subscription(1)
        self.assertTrue(res["ok"])
        self.assertFalse(res["pending_approval"])
        self.assertEqual(res["subscription"]["deliveries"], before_deliveries + 1)
        after_date = engines.parse_date(res["subscription"]["next_delivery"])
        self.assertEqual((after_date - engines.today_date()).days, 30)
        self.assertGreater(after_date, before_date)
        self.assertIsNotNone(res["order"])
        self.assertIn("Subscription delivery", res["order"]["notes"])
        self.assertIsNotNone(res.get("shipment_id"))

    def test_pause_resume_cancel(self):
        paused = self.s.subscription_action(1, {"action": "pause"})
        self.assertTrue(paused["ok"])
        self.assertEqual(paused["subscription"]["status"], "paused")
        blocked = self.s.deliver_subscription(1)
        self.assertFalse(blocked["ok"])
        self.assertIn("paused", blocked["message"])
        resumed = self.s.subscription_action(1, {"action": "resume"})
        self.assertEqual(resumed["subscription"]["status"], "active")
        cancelled = self.s.subscription_action(1, {"action": "cancel"})
        self.assertEqual(cancelled["subscription"]["status"], "cancelled")
        again = self.s.subscription_action(1, {"action": "cancel"})
        self.assertFalse(again["ok"])
        with self.assertRaises(ServiceError):
            self.s.subscription_action(1, {"action": "explode"})
        with self.assertRaises(ServiceError):
            self.s.subscription_action(999, {"action": "pause"})

    def test_summary_includes_rentals_and_subscriptions(self):
        summary = self.s.commerce_summary()
        self.assertEqual(summary["rental_agreements"]["total"], 1)
        self.assertEqual(summary["rental_agreements"]["active"], 1)
        self.assertEqual(summary["subscriptions"]["total"], 1)
        self.assertEqual(summary["subscriptions"]["active"], 1)
        types = {t["type"] for t in summary["commerce_types"]}
        self.assertIn("rental", types)
        self.assertIn("subscription", types)


class RentalSubscriptionApiTests(unittest.TestCase):
    def setUp(self):
        self.svc = SupplyChainService(":memory:")
        self.api = Api(self.svc)

    def tearDown(self):
        self.svc.close()

    def test_endpoints(self):
        status, payload = self.api.handle("GET", "/api/rental-agreements")
        self.assertEqual(status, 200)
        self.assertEqual(len(payload["data"]), 1)
        self.assertEqual(payload["data"][0]["status"], "active")
        status, payload = self.api.handle("GET", "/api/subscriptions")
        self.assertEqual(status, 200)
        self.assertEqual(payload["data"][0]["interval"], "monthly")
        status, payload = self.api.handle("POST", "/api/rental-agreements/1/return", {}, {})
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["agreement"]["status"], "returned")
        status, payload = self.api.handle("POST", "/api/subscriptions/1/status", {}, {"action": "pause"})
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["subscription"]["status"], "paused")
        status, payload = self.api.handle("POST", "/api/subscriptions/1/status", {}, {"action": "resume"})
        self.assertEqual(payload["subscription"]["status"], "active")
        status, payload = self.api.handle("POST", "/api/subscriptions/1/deliver", {}, {})
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["subscription"]["deliveries"], 3)


if __name__ == "__main__":
    unittest.main()
