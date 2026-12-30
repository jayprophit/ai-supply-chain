import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ascm import engines  # noqa: E402
from ascm.api import Api  # noqa: E402
from ascm.service import ServiceError, SupplyChainService  # noqa: E402


class PriceIntelligenceEngineTests(unittest.TestCase):
    def test_series_shape_and_trend(self):
        up = engines.price_series(1001, 6.5)
        self.assertEqual(len(up), 30)
        self.assertTrue(95 <= up[0] <= 105)
        self.assertAlmostEqual(up[-1], 100 * 1.065, delta=1.0)
        down = engines.price_series(2001, -10.0)
        self.assertLess(down[-1], down[0])
        self.assertEqual(up, engines.price_series(1001, 6.5))  # deterministic

    def test_urgent_need_buys_now(self):
        a = engines.price_advice({"id": 1, "name": "Steel"}, {"change_30d": 8.0}, days_available=1, qty=10)
        self.assertEqual(a["advice"], "BUY_NOW")
        self.assertTrue(any("1 day" in r for r in a["reasons"]))

    def test_price_break_triggers_buy_bulk(self):
        bulk = {"supplier": "ToolMart", "discount_pct": 0.08, "min_qty": 40}
        a = engines.price_advice({"id": 1, "name": "Vest"}, {"change_30d": 0.4}, None, 30, bulk=bulk)
        self.assertEqual(a["advice"], "BUY_BULK")
        self.assertEqual(a["label"], "Buy bulk")
        self.assertTrue(any("10 more" in r for r in a["reasons"]))

    def test_rising_market_locks_price(self):
        a = engines.price_advice({"id": 1, "name": "Steel"}, {"change_30d": 6.5, "forecast_30d": 4.2})
        self.assertEqual(a["advice"], "LOCK_PRICE")
        self.assertEqual(a["tone"], "violet")
        b = engines.price_advice({"id": 1, "name": "Steel"}, {"change_30d": 2.2})
        self.assertEqual(b["advice"], "BUY_NOW")

    def test_falling_market_waits_unless_volatile(self):
        calm = engines.price_advice({"id": 1, "name": "Drill"}, {"change_30d": -2.1, "volatility": 0.09})
        self.assertEqual(calm["advice"], "WAIT")
        wild = engines.price_advice({"id": 1, "name": "Drill"}, {"change_30d": -3.0, "volatility": 0.25})
        self.assertEqual(wild["advice"], "LOCK_PRICE")

    def test_alternative_and_local_rules(self):
        alt = {"name": "CEM I", "supplier": "EcoCrete", "saving_pct": 0.02}
        a = engines.price_advice({"id": 1, "name": "Cement"}, {"change_30d": -1.0}, None, 100, alt=alt)
        self.assertEqual(a["advice"], "USE_ALTERNATIVE")
        local = {"supplier": "Northwind", "distance_km": 12, "premium_pct": 0.02}
        b = engines.price_advice({"id": 1, "name": "Timber"}, {"change_30d": 0.2}, None, 10, local=local)
        self.assertEqual(b["advice"], "SOURCE_LOCALLY")

    def test_stable_market_defaults_to_buy_now(self):
        a = engines.price_advice({"id": 1, "name": "Licence"}, {"change_30d": 0.0, "volatility": 0.01})
        self.assertEqual(a["advice"], "BUY_NOW")
        self.assertIn("stable", " ".join(a["reasons"]))


class PriceIntelligenceServiceTests(unittest.TestCase):
    def setUp(self):
        self.s = SupplyChainService(":memory:")

    def tearDown(self):
        self.s.close()

    def test_signals_seeded_for_every_product(self):
        sig = self.s.list_market_signals()
        self.assertEqual(len(sig), 43)
        self.assertTrue(all(x["product_name"] for x in sig))

    def test_steel_rising_market_locks_price(self):
        a = self.s.price_advice(1001, 24)
        self.assertEqual(a["advice"], "LOCK_PRICE")
        self.assertEqual(a["change_30d"], 6.5)
        self.assertEqual(len(a["series"]), 30)
        self.assertTrue(a["reasons"])

    def test_steel_near_price_break_goes_bulk(self):
        a = self.s.price_advice(1001, 18)
        self.assertEqual(a["advice"], "BUY_BULK")
        self.assertEqual(a["bulk"]["supplier"], "SteelCore Fabrication")
        self.assertEqual(a["bulk"]["min_qty"], 20)

    def test_retail_discount_curve_advises_bulk(self):
        a = self.s.price_advice(2002, 30)
        self.assertEqual(a["advice"], "BUY_BULK")
        self.assertEqual(a["bulk"]["discount_pct"], 0.08)
        small = self.s.price_advice(2002, 5)
        self.assertEqual(small["advice"], "BUY_NOW")

    def test_consumer_retail_and_solar_wait(self):
        self.assertEqual(self.s.price_advice(2001, 1)["advice"], "WAIT")
        self.assertEqual(self.s.price_advice(1009, 200)["advice"], "WAIT")

    def test_coffee_contract_and_copper_lock_price(self):
        self.assertEqual(self.s.price_advice(2006, 3)["advice"], "USE_CONTRACT")   # active coffee framework
        self.assertEqual(self.s.price_advice(1005, 10)["advice"], "LOCK_PRICE")

    def test_cement_suggests_compatible_alternative(self):
        a = self.s.price_advice(1002, 100)
        self.assertEqual(a["advice"], "USE_ALTERNATIVE")
        self.assertIsNotNone(a["alt"])
        self.assertIn("CEM I", a["alt"]["name"])
        self.assertGreaterEqual(a["alt"]["saving_pct"], 0.015)

    def test_new_car_sales_order_bulk_beats_alternative(self):
        a = self.s.price_advice(1002, 400)
        self.assertEqual(a["advice"], "BUY_BULK")

    def test_digital_and_services_flat_market_buy_now(self):
        self.assertEqual(self.s.price_advice(2009, 1)["advice"], "BUY_NOW")
        self.assertEqual(self.s.price_advice(2013, 3)["advice"], "BUY_NOW")

    def test_urgent_requirement_overrides_market(self):
        a = self.s.price_advice(1001, 24, engines.days_from_now(0)[:10])
        self.assertEqual(a["advice"], "BUY_NOW")
        self.assertEqual(a["days_available"], 0)

    def test_fulfilment_options_carry_advice(self):
        fo = self.s.fulfilment_options(1001, 24, channel_id=3)
        self.assertIn("advice", fo)
        self.assertEqual(fo["advice"]["advice"], "LOCK_PRICE")
        self.assertEqual(fo["advice"]["product_id"], 1001)

    def test_validation(self):
        with self.assertRaises(ServiceError):
            self.s.price_advice(99999, 1)
        with self.assertRaises(ServiceError):
            self.s.price_advice(1001, 0)
        with self.assertRaises(ServiceError):
            self.s.price_advice(1001, "abc")


class MarketApiTests(unittest.TestCase):
    def setUp(self):
        self.svc = SupplyChainService(":memory:")
        self.api = Api(self.svc)

    def tearDown(self):
        self.svc.close()

    def test_market_endpoints(self):
        status, payload = self.api.handle("GET", "/api/market/signals")
        self.assertEqual(status, 200)
        self.assertEqual(len(payload["data"]), 43)
        status, payload = self.api.handle("GET", "/api/market/advice", {"product_id": "1001", "qty": "24"})
        self.assertEqual(status, 200)
        self.assertEqual(payload["data"]["advice"], "LOCK_PRICE")
        status, payload = self.api.handle("GET", "/api/market/advice", {"product_id": "2002", "qty": "30"})
        self.assertEqual(payload["data"]["advice"], "BUY_BULK")
        status, payload = self.api.handle("GET", "/api/market/advice", {})
        self.assertEqual(status, 422)


if __name__ == "__main__":
    unittest.main()
