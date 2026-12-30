import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ascm import engines  # noqa: E402
from ascm.service import ServiceError, SupplyChainService  # noqa: E402


class FulfilmentScoringTests(unittest.TestCase):
    def test_scoring_prefers_efficient_eligible_options(self):
        opts = [
            {"id": "a", "total_cost": 100.0, "eta_days": 1, "rating": 4.6, "risk": 0.05, "sustainability": 0.6, "eligible": True},
            {"id": "b", "total_cost": 160.0, "eta_days": 3, "rating": 4.2, "risk": 0.15, "sustainability": 0.4, "eligible": True},
            {"id": "c", "total_cost": 50.0, "eta_days": 0, "rating": 5.0, "risk": 0.0, "sustainability": 1.0, "eligible": False, "excluded_reason": "nope"},
        ]
        out = engines.score_fulfilment_options(opts, days_available=2)
        self.assertEqual(out[0]["id"], "a")
        self.assertEqual(out[-1]["id"], "c")
        self.assertTrue(out[0]["score"] > out[1]["score"])
        self.assertIn("score_components", out[0])

    def test_due_date_penalises_late_options(self):
        opts = [
            {"id": "fast", "total_cost": 100.0, "eta_days": 1, "rating": 4.5, "risk": 0.1, "sustainability": 0.5, "eligible": True},
            {"id": "late", "total_cost": 100.0, "eta_days": 6, "rating": 4.5, "risk": 0.1, "sustainability": 0.5, "eligible": True},
        ]
        out = engines.score_fulfilment_options(opts, days_available=3)
        self.assertEqual(out[0]["id"], "fast")
        self.assertLess(out[1]["score_components"]["speed"], out[0]["score_components"]["speed"])


class CommerceBase(unittest.TestCase):
    def setUp(self):
        self.s = SupplyChainService(":memory:")

    def tearDown(self):
        self.s.close()


class CommerceCatalogueTests(CommerceBase):
    def test_reference_data(self):
        self.assertEqual(len(self.s.list_channels()), 10)
        self.assertEqual(len(self.s.list_workers()), 8)
        self.assertEqual(len(self.s.list_delivery_services()), 8)
        self.assertEqual(len(self.s.list_marketplace_offers()), 13)
        self.assertEqual(len([w for w in self.s.list_workers() if w["available"]]), 7)
        self.assertEqual(len(self.s.list_labour_bookings()), 1)
        self.assertEqual(len(self.s.list_sales_orders()), 2)

    def test_commerce_summary(self):
        summary = self.s.commerce_summary()
        types = {t["type"]: t["count"] for t in summary["commerce_types"]}
        for t in ("materials", "retail", "food", "digital", "labour", "transport"):
            self.assertIn(t, types)
        self.assertEqual(summary["marketplace_offers"], 13)
        self.assertEqual(summary["workers"]["total"], 8)
        self.assertEqual(summary["workers"]["available"], 7)
        self.assertEqual(summary["delivery_services"], 8)
        self.assertEqual(summary["sales_orders"]["total"], 2)
        self.assertEqual(summary["sales_orders"]["open"], 1)
        self.assertEqual(summary["bookings"], 1)

    def test_product_commerce_fields_parsed(self):
        ret = self.s._product(2001)
        self.assertEqual(ret["commerce_type"], "retail")
        self.assertEqual(ret["marketplace_ok"], 1)
        self.assertEqual(ret["sale_price"], 149.99)
        bricky = self.s._product(2013)
        self.assertEqual(bricky["commerce_type"], "labour")
        self.assertEqual(bricky["service_skill"], "bricklayer")
        self.assertEqual(bricky["required_certs"], ["CSCS"])
        food = self.s._product(2005)
        self.assertEqual(food["shelf_life_days"], 1)
        self.assertEqual(food["cold_chain"], 1)
        digi = self.s._product(2009)
        self.assertEqual(digi["instant"], 1)


class CommerceAnalysisTests(CommerceBase):
    def test_retail_analysis_includes_marketplace_and_supplier_sources(self):
        a = self.s.analyze_requirement(1)  # warm up
        req = self.s.create_requirement({"project_id": 1, "product_id": 2001, "qty": 1, "min_quality": 0.5})
        sources = {c["source"] for c in req["candidates"]}
        self.assertIn("supplier", sources)
        self.assertIn("marketplace", sources)
        self.assertIsNotNone(req["recommended"])
        red = next(c for c in req["candidates"] if c["product_id"] == 2001 and c["source"] == "supplier")
        self.assertEqual(red["supplier"]["name"], "ToolMart Trade & Retail")

    def test_marketplace_only_product_is_sourceable(self):
        req = self.s.create_requirement({"project_id": 1, "product_id": 2021, "qty": 1, "min_quality": 0.5})
        own = [c for c in req["candidates"] if c["product_id"] == 2021]
        self.assertEqual(len(own), 2)
        self.assertTrue(all(c["source"] == "marketplace" for c in own))
        self.assertIsNotNone(req["recommended"])
        rec = req["recommended"]
        if rec["product_id"] == 2021:
            self.assertIn(rec["supplier"]["name"], ("Amazon (FBA)", "eBay"))

    def test_food_cold_chain_and_shelf_life_exclusions(self):
        milk = self.s.create_requirement({"project_id": 1, "product_id": 2007, "qty": 50, "min_quality": 0.5})
        toolmart = next(c for c in milk["candidates"] if c["source"] == "supplier" and c["supplier"]["name"] == "ToolMart Trade & Retail")
        self.assertIsNotNone(toolmart["excluded_reason"])
        self.assertIn("Cold-chain", toolmart["excluded_reason"])
        fresh = next(c for c in milk["candidates"] if c["source"] == "supplier" and c["supplier"]["name"] == "FreshFarm Foods")
        self.assertIsNone(fresh["excluded_reason"])
        platter = self.s.create_requirement({"project_id": 1, "product_id": 2005, "qty": 2, "min_quality": 0.5})
        ebay = next(c for c in platter["candidates"] if c["source"] == "marketplace" and c["supplier"]["name"] == "eBay")
        self.assertIsNotNone(ebay["excluded_reason"])
        fresh_mp = next(c for c in platter["candidates"] if c["source"] == "marketplace" and c["supplier"]["name"] == "Amazon Fresh")
        self.assertIsNone(fresh_mp["excluded_reason"])

    def test_digital_product_is_instant(self):
        req = self.s.create_requirement({"project_id": 1, "product_id": 2009, "qty": 1, "min_quality": 0.5})
        rec = req["recommended"]
        self.assertEqual(rec["supplier"]["name"], "DigiSupply Licences")
        self.assertEqual(rec["eta_days"], 0)
        self.assertEqual(rec["landed"]["delivery"], 0.0)

    def test_labour_matching_skills_and_certifications(self):
        req = self.s.create_requirement({"project_id": 1, "product_id": 2014, "qty": 1, "min_quality": 0.5})
        self.assertTrue(all(c["source"] == "worker" for c in req["candidates"]))
        names = {c["supplier"]["name"] for c in req["candidates"]}
        self.assertEqual(names, {"Tom Okafor", "Raj Patel"})
        raj = next(c for c in req["candidates"] if c["supplier"]["name"] == "Raj Patel")
        self.assertIn("Missing certification: JIB", raj["excluded_reason"])
        self.assertEqual(req["recommended"]["supplier"]["name"], "Tom Okafor")

    def test_labour_unavailable_worker_is_excluded(self):
        req = self.s.create_requirement({"project_id": 1, "product_id": 2017, "qty": 1, "min_quality": 0.5})
        danny = next(c for c in req["candidates"] if c["supplier"]["name"] == "Danny Lowe")
        self.assertIn("booked", danny["excluded_reason"])
        self.assertEqual(req["recommended"]["supplier"]["name"], "Marcus Reid")

    def test_transport_service_candidates(self):
        req = self.s.create_requirement({"project_id": 1, "product_id": 2018, "qty": 1, "min_quality": 0.5})
        self.assertEqual(len(req["candidates"]), 1)
        self.assertEqual(req["candidates"][0]["source"], "delivery")
        self.assertEqual(req["recommended"]["supplier"]["name"], "UrgentVan")
        self.assertEqual(req["recommended"]["eta_days"], 0)

    def test_rfq_not_available_for_labour_only_product(self):
        req = self.s.create_requirement({"project_id": 1, "product_id": 2013, "qty": 1, "min_quality": 0.5})
        self.assertIsNotNone(req["recommended"])
        with self.assertRaises(ServiceError) as ctx:
            self.s.create_rfq(req["requirement"]["id"])
        self.assertIn("supplier offers", ctx.exception.message)


class FulfilmentOptionTests(CommerceBase):
    def test_options_cover_all_sources_for_retail(self):
        fo = self.s.fulfilment_options(2001, 1, channel_id=3)
        sources = {o["source"] for o in fo["options"]}
        for s in ("stock", "supplier", "dropship", "marketplace"):
            self.assertIn(s, sources)
        self.assertIsNotNone(fo["recommended"])
        self.assertEqual(fo["channel_fee_pct"], 0.15)
        self.assertTrue(fo["recommended"]["eligible"])
        self.assertTrue(all(o.get("eligible") for o in fo["options"][:fo["eligible_count"]]))

    def test_stock_option_respects_availability(self):
        fo1 = self.s.fulfilment_options(2001, 1, channel_id=1)
        stock = next(o for o in fo1["options"] if o["source"] == "stock")
        self.assertTrue(stock["eligible"])
        self.assertIn("Collection", stock["badges"])
        fo10 = self.s.fulfilment_options(2001, 10, channel_id=3)
        stock10 = next(o for o in fo10["options"] if o["source"] == "stock")
        self.assertFalse(stock10["eligible"])
        self.assertIn("Insufficient stock", stock10["excluded_reason"])

    def test_digital_options_are_instant(self):
        fo = self.s.fulfilment_options(2009, 1, channel_id=2)
        self.assertIn("digital", {o["source"] for o in fo["options"]})
        self.assertEqual(fo["recommended"]["source"], "digital")
        self.assertEqual(fo["recommended"]["eta_days"], 0)
        self.assertEqual(fo["recommended"]["total_cost"], 222.74)

    def test_labour_options_list_workers(self):
        fo = self.s.fulfilment_options(2013, 1, channel_id=7)
        labour = [o for o in fo["options"] if o["source"] == "labour"]
        self.assertEqual({o["provider"] for o in labour}, {"Aisha Khan", "Sofia Berg"})
        self.assertIn("labour", {o["source"] for o in fo["options"] if o["eligible"]})

    def test_food_options_prefer_cold_chain(self):
        fo = self.s.fulfilment_options(2005, 2, channel_id=10)
        eligible = [o for o in fo["options"] if o["eligible"]]
        self.assertTrue(any("Cold chain" in o["badges"] for o in eligible))
        bad = [o for o in fo["options"] if not o["eligible"]]
        self.assertTrue(all(o.get("excluded_reason") for o in bad))

    def test_transport_options_and_due_date(self):
        fo = self.s.fulfilment_options(2018, 1, channel_id=2)
        self.assertEqual({o["source"] for o in fo["options"]}, {"transport"})
        self.assertIsNotNone(fo["recommended"])
        with self.assertRaises(ServiceError):
            self.s.fulfilment_options(2001, 0, channel_id=2)


class SalesOrderTests(CommerceBase):
    def _order(self, channel_id, items, customer="Test Customer"):
        return self.s.create_sales_order({"channel_id": channel_id, "customer_name": customer, "items": items})

    def test_create_sales_order_with_preview(self):
        so = self._order(3, [{"product_id": 2001, "qty": 1}, {"product_id": 2002, "qty": 2}])
        self.assertEqual(so["status"], "sourcing")
        self.assertEqual(so["channel_name"], "Amazon (FBA)")
        self.assertAlmostEqual(so["subtotal"], 149.99 + 25.00, places=2)
        self.assertAlmostEqual(so["channel_fee"], round(so["subtotal"] * 0.15, 2), places=2)
        self.assertEqual(so["item_count"], 2)
        self.assertTrue(all(it["status"] == "sourcing" for it in so["items"]))
        self.assertTrue(all(it["preview"] is not None for it in so["items"]))

    def test_fulfil_sales_order_from_stock_and_marketplace(self):
        so = self._order(3, [{"product_id": 2001, "qty": 1}, {"product_id": 2002, "qty": 2}])
        before = next(i for i in self.s.list_inventory() if i["product_id"] == 2001)
        shipments_before = len(self.s.list_shipments())
        res = self.s.fulfil_sales_order(so["id"])
        self.assertTrue(res["ok"])
        self.assertEqual(res["status"], "fulfilled")
        self.assertTrue(all(it["status"] in ("fulfilled", "ordered", "scheduled") for it in res["items"]))
        self.assertIsNotNone(res["fulfilled_at"])
        self.assertAlmostEqual(res["margin"], round(res["subtotal"] - res["channel_fee"] - res["total_cost"], 2), places=2)
        self.assertGreater(len(self.s.list_shipments()), shipments_before)
        drill = next(i for i in res["items"] if i["product_id"] == 2001)
        self.assertEqual(drill["option_source"], "stock")
        after = next(i for i in self.s.list_inventory() if i["product_id"] == 2001)
        self.assertAlmostEqual(after["on_hand"], before["on_hand"] - 1)
        mv = self.s.stock_movements(before["id"])[0]
        self.assertEqual(mv["type"], "out")
        self.assertEqual(mv["reference"], so["code"])
        # fulfilling again is refused
        res2 = self.s.fulfil_sales_order(so["id"])
        self.assertFalse(res2["ok"])

    def test_fulfil_food_order_uses_cold_chain(self):
        so = self._order(10, [{"product_id": 2005, "qty": 2}, {"product_id": 2007, "qty": 2}])
        res = self.s.fulfil_sales_order(so["id"])
        self.assertTrue(res["ok"])
        self.assertEqual(res["status"], "fulfilled")
        self.assertTrue(all(it["option_source"] in ("supplier", "marketplace", "stock") for it in res["items"]))
        self.assertTrue(all(it["status"] in ("fulfilled", "ordered", "scheduled", "awaiting_approval") for it in res["items"]))
        self.assertTrue(any("Cold chain" in (it["option"].get("badges") or []) for it in res["items"]) or
                        any(it["option_source"] == "supplier" for it in res["items"]))

    def test_fulfil_digital_order_instant(self):
        so = self._order(2, [{"product_id": 2009, "qty": 1}, {"product_id": 2010, "qty": 3}])
        res = self.s.fulfil_sales_order(so["id"])
        self.assertTrue(res["ok"])
        self.assertEqual(res["status"], "fulfilled")
        for it in res["items"]:
            self.assertEqual(it["status"], "fulfilled")
            self.assertEqual(it["option_source"], "digital")
            self.assertEqual(it["option"]["eta_days"], 0)
        shipments = [s for s in self.s.list_shipments() if s["mode"] == "Digital"]
        self.assertGreaterEqual(len(shipments), 2)

    def test_fulfil_labour_order_books_worker(self):
        before = len(self.s.list_labour_bookings())
        so = self._order(7, [{"product_id": 2013, "qty": 2}])
        res = self.s.fulfil_sales_order(so["id"])
        self.assertTrue(res["ok"])
        item = res["items"][0]
        self.assertEqual(item["option_source"], "labour")
        self.assertEqual(item["status"], "booked")
        self.assertEqual(len(self.s.list_labour_bookings()), before + 1)
        booking = self.s.list_labour_bookings()[0]
        self.assertEqual(booking["days"], 2)
        self.assertEqual(booking["worker_name"], "Aisha Khan")
        aisha = next(w for w in self.s.list_workers() if w["name"] == "Aisha Khan")
        self.assertEqual(aisha["available"], 0)

    def test_fulfil_transport_service_creates_shipment(self):
        so = self._order(7, [{"product_id": 2019, "qty": 1}])
        res = self.s.fulfil_sales_order(so["id"])
        self.assertTrue(res["ok"])
        item = res["items"][0]
        self.assertEqual(item["option_source"], "transport")
        self.assertEqual(item["status"], "scheduled")
        self.assertIn("PalletLine", str(item["option"]))

    def test_large_supplier_order_goes_to_approval_queue(self):
        so = self._order(7, [{"product_id": 2006, "qty": 300}])
        res = self.s.fulfil_sales_order(so["id"])
        self.assertTrue(res["ok"])
        self.assertEqual(res["status"], "in_progress")
        item = res["items"][0]
        self.assertEqual(item["option_source"], "supplier")
        self.assertEqual(item["status"], "awaiting_approval")
        approvals = [a for a in self.s.list_approvals() if a["status"] == "pending"]
        self.assertTrue(any(a["product_id"] == 2006 for a in approvals))
        # approving the purchase order completes the link
        pending_order = next(o for o in self.s.list_orders() if o["id"] == approvals[0]["order_id"])
        ap = self.s.approve_order(pending_order["id"], "Tester")
        self.assertTrue(ap["ok"])

    def test_sales_order_validation(self):
        with self.assertRaises(ServiceError):
            self.s.create_sales_order({"channel_id": 999, "items": [{"product_id": 2001, "qty": 1}]})
        with self.assertRaises(ServiceError):
            self.s.create_sales_order({"channel_id": 2, "items": []})
        with self.assertRaises(ServiceError):
            self.s.create_sales_order({"channel_id": 2, "items": [{"product_id": 1001, "qty": 1}]})  # no sale price
        with self.assertRaises(ServiceError):
            self.s.create_sales_order({"channel_id": 2, "items": [{"product_id": 2001, "qty": 0}]})

    def test_sales_order_detail_for_seeded_order(self):
        detail = self.s._sales_order_detail(1)
        self.assertEqual(detail["code"].split("-")[-1], "0001")
        self.assertEqual(detail["channel_name"], "Food delivery app")
        self.assertEqual(detail["item_count"], 3)
        self.assertTrue(all(it["preview"] is not None for it in detail["items"]))


class WorkerTests(CommerceBase):
    def test_book_and_release_worker(self):
        res = self.s.book_worker(1, {"task": "Assist bricklayers", "days": 2})
        self.assertTrue(res["ok"])
        self.assertEqual(res["booking"]["worker_name"], "Marcus Reid")
        self.assertAlmostEqual(res["booking"]["total"], 270.0)
        self.assertEqual(res["worker"]["available"], 0)
        again = self.s.book_worker(1, {"task": "Again"})
        self.assertFalse(again["ok"])
        rel = self.s.release_worker(1)
        self.assertTrue(rel["ok"])
        self.assertEqual(rel["worker"]["available"], 1)

    def test_book_validation(self):
        with self.assertRaises(ServiceError):
            self.s.book_worker(999, {})
        with self.assertRaises(ServiceError):
            self.s.book_worker(2, {"days": 0})
        self.assertFalse(self.s.book_worker(6, {"task": "x"})["ok"])


if __name__ == "__main__":
    unittest.main()
