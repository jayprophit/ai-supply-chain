import os
import sys
import unittest
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ascm import engines  # noqa: E402
from ascm.api import Api  # noqa: E402
from ascm.service import ServiceError, SupplyChainService  # noqa: E402


class ContractAdviceEngineTests(unittest.TestCase):
    def test_contract_cover_triggers_use_contract(self):
        contract = {"code": "CT-2026-0001", "unit_price": 842.8, "remaining": 10, "end_date": "2099-01-01",
                    "supplier": "SteelCore"}
        a = engines.price_advice({"id": 1001, "name": "Steel"}, {"change_30d": 6.5}, None, 5, contract=contract)
        self.assertEqual(a["advice"], "USE_CONTRACT")
        self.assertEqual(a["label"], "Use contract")
        self.assertTrue(any("CT-2026-0001" in r for r in a["reasons"]))

    def test_contract_short_of_quantity_falls_back(self):
        contract = {"code": "CT-2026-0001", "unit_price": 842.8, "remaining": 10, "end_date": "2099-01-01"}
        a = engines.price_advice({"id": 1001, "name": "Steel"}, {"change_30d": 6.5}, None, 24, contract=contract)
        self.assertEqual(a["advice"], "LOCK_PRICE")


class ContractBase(unittest.TestCase):
    def setUp(self):
        self.s = SupplyChainService(":memory:")

    def tearDown(self):
        self.s.close()


class ContractServiceTests(ContractBase):
    def test_seeded_contracts(self):
        cs = self.s.list_contracts()
        self.assertEqual(len(cs), 3)
        by_id = {c["id"]: c for c in cs}
        self.assertEqual(by_id[1]["remaining"], 10.0)
        self.assertEqual(by_id[1]["unit_price"], 842.8)
        self.assertEqual(by_id[1]["effective_status"], "active")
        self.assertAlmostEqual(by_id[1]["used_pct"], 0.917, places=2)
        self.assertEqual(by_id[2]["remaining"], 180.0)
        self.assertEqual(by_id[3]["remaining"], 42.0)
        self.assertTrue(all(c["supplier_name"] and c["product_name"] for c in cs))

    def test_contract_lookup_respects_remaining(self):
        self.assertIsNotNone(self.s._contract_for(1001, 10))
        self.assertIsNone(self.s._contract_for(1001, 11))
        self.assertIsNotNone(self.s._contract_for(2006, 100))
        self.assertIsNone(self.s._contract_for(1005, 1))

    def test_advice_prefers_contract_when_covered(self):
        a = self.s.price_advice(1001, 5)
        self.assertEqual(a["advice"], "USE_CONTRACT")
        self.assertEqual(a["contract"]["code"].split("-")[0], "CT")
        self.assertEqual(self.s.price_advice(1001, 24)["advice"], "LOCK_PRICE")
        self.assertEqual(self.s.price_advice(2006, 10)["advice"], "USE_CONTRACT")

    def test_fulfilment_options_include_contract(self):
        fo = self.s.fulfilment_options(2006, 10, channel_id=3)
        contract_opts = [o for o in fo["options"] if o["source"] == "contract"]
        self.assertEqual(len(contract_opts), 1)
        self.assertIn("Contract", contract_opts[0]["badges"])
        self.assertIn("Price locked", contract_opts[0]["badges"])
        self.assertEqual(contract_opts[0]["detail"]["unit_price"], 13.8)
        supplier_opts = [o for o in fo["options"] if o["source"] == "supplier"]
        self.assertTrue(supplier_opts)
        self.assertLess(contract_opts[0]["total_cost"], min(o["total_cost"] for o in supplier_opts))
        self.assertEqual(fo["advice"]["advice"], "USE_CONTRACT")
        self.assertIsNotNone(fo["recommended"])
        self.assertIn(fo["recommended"]["source"], ("contract", "marketplace"))
        # Quantity above the remaining contract volume must not offer the contract.
        fo_big = self.s.fulfilment_options(1001, 24, channel_id=3)
        self.assertFalse(any(o["source"] == "contract" for o in fo_big["options"]))

    def test_calloff_auto_approved_small(self):
        before = next(c for c in self.s.list_contracts() if c["id"] == 2)
        res = self.s.calloff_contract(2, {"qty": 10})
        self.assertTrue(res["ok"])
        self.assertEqual(res["order"]["status"], "approved")
        self.assertEqual(res["order"]["unit_price"], 13.8)
        self.assertEqual(res["order"]["contract_id"], 2)
        self.assertIn("Call-off against", res["order"]["notes"])
        self.assertIn("CT-", res["order"]["notes"])
        self.assertEqual(res["policy"]["decision"], "AUTO_APPROVED")
        self.assertEqual(res["contract"]["called_off_qty"], before["called_off_qty"] + 10)
        self.assertEqual(res["contract"]["remaining"], before["remaining"] - 10)
        ships = [s for s in self.s.list_shipments() if s["order_id"] == res["order"]["id"]]
        self.assertEqual(len(ships), 1)
        self.assertEqual(ships[0]["carrier"], "FreshFarm Fleet")

    def test_calloff_large_goes_to_approval_and_exhausts(self):
        res = self.s.calloff_contract(1, {"qty": 10})
        self.assertTrue(res["ok"])
        self.assertEqual(res["order"]["status"], "pending_approval")
        self.assertEqual(res["contract"]["effective_status"], "exhausted")
        self.assertEqual(res["contract"]["remaining"], 0.0)
        approvals = [a for a in self.s.list_approvals() if a["order_id"] == res["order"]["id"]]
        self.assertEqual(len(approvals), 1)
        again = self.s.calloff_contract(1, {"qty": 1})
        self.assertFalse(again["ok"])
        self.assertIn("exhausted", again["message"].lower())

    def test_calloff_rejects_over_remaining(self):
        res = self.s.calloff_contract(1, {"qty": 11})
        self.assertFalse(res["ok"])
        self.assertIn("Only 10", res["message"])
        self.assertEqual(next(c for c in self.s.list_contracts() if c["id"] == 1)["called_off_qty"], 110)

    def test_expired_contract_cannot_be_called_off(self):
        past = (engines.now_dt() - timedelta(days=2)).date().isoformat()
        self.s.conn.execute("UPDATE contracts SET end_date=? WHERE id=2", (past,))
        self.s.conn.commit()
        c = next(x for x in self.s.list_contracts() if x["id"] == 2)
        self.assertEqual(c["effective_status"], "expired")
        res = self.s.calloff_contract(2, {"qty": 1})
        self.assertFalse(res["ok"])
        self.assertIn("expired", res["message"].lower())
        self.assertIsNone(self.s._contract_for(2006, 1))

    def test_create_contract(self):
        c = self.s.create_contract({"supplier_id": 11, "product_id": 2002, "unit_price": 7.20,
                                    "committed_qty": 100, "title": "Hi-vis deal",
                                    "end_date": engines.days_from_now(60)[:10]})
        self.assertTrue(c["code"].startswith("CT-"))
        self.assertEqual(c["title"], "Hi-vis deal")
        self.assertEqual(c["remaining"], 100.0)
        self.assertEqual(c["effective_status"], "active")
        self.assertEqual(len(self.s.list_contracts()), 4)
        self.assertIsNotNone(self.s._contract_for(2002, 50))

    def test_create_contract_validation(self):
        with self.assertRaises(ServiceError):
            self.s.create_contract({"supplier_id": 999, "product_id": 2002, "unit_price": 5, "committed_qty": 10})
        with self.assertRaises(ServiceError):
            self.s.create_contract({"supplier_id": 11, "product_id": 9999, "unit_price": 5, "committed_qty": 10})
        with self.assertRaises(ServiceError):
            self.s.create_contract({"supplier_id": 11, "product_id": 2002, "unit_price": 0, "committed_qty": 10})
        with self.assertRaises(ServiceError):
            self.s.create_contract({"supplier_id": 11, "product_id": 2002, "unit_price": 5, "committed_qty": 10,
                                    "end_date": "2020-01-01"})
        with self.assertRaises(ServiceError):
            self.s.calloff_contract(999, {"qty": 1})
        with self.assertRaises(ServiceError):
            self.s.calloff_contract(2, {"qty": 0})

    def test_sales_order_uses_contract_and_draws_it_down(self):
        so = self.s.create_sales_order({"channel_id": 3, "customer_name": "Contract Buyer",
                                        "items": [{"product_id": 2006, "qty": 10}]})
        self.assertIsNotNone(so["items"][0]["preview"])
        before = next(c for c in self.s.list_contracts() if c["id"] == 2)["called_off_qty"]
        res = self.s.fulfil_sales_order(so["id"], {"choices": {str(so["items"][0]["id"]): "contract"}})
        self.assertTrue(res["ok"])
        self.assertEqual(res["status"], "fulfilled")
        item = res["items"][0]
        self.assertEqual(item["option_source"], "contract")
        self.assertEqual(item["status"], "ordered")
        self.assertIn("CT-", item["ref"])
        after = next(c for c in self.s.list_contracts() if c["id"] == 2)["called_off_qty"]
        self.assertEqual(after, before + 10)
        orders = [o for o in self.s.list_orders() if o["contract_id"] == 2 and o["quantity" if False else "qty"] == 10]
        self.assertTrue(any("Contract Buyer" not in (o["notes"] or "") and "Call-off against" in (o["notes"] or "") for o in orders))

    def test_summary_includes_contracts(self):
        summary = self.s.commerce_summary()
        self.assertEqual(summary["contracts"]["total"], 3)
        self.assertEqual(summary["contracts"]["active"], 3)


class ContractApiTests(unittest.TestCase):
    def setUp(self):
        self.svc = SupplyChainService(":memory:")
        self.api = Api(self.svc)

    def tearDown(self):
        self.svc.close()

    def test_contract_endpoints(self):
        status, payload = self.api.handle("GET", "/api/contracts")
        self.assertEqual(status, 200)
        self.assertEqual(len(payload["data"]), 3)
        status, payload = self.api.handle("POST", "/api/contracts", {}, {
            "supplier_id": 11, "product_id": 2003, "unit_price": 6.10, "committed_qty": 80})
        self.assertEqual(status, 201)
        self.assertTrue(payload["data"]["code"].startswith("CT-"))
        status, payload = self.api.handle("POST", "/api/contracts/2/calloff", {}, {"qty": 5})
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["contract"]["called_off_qty"], 65)
        status, payload = self.api.handle("POST", "/api/contracts/1/calloff", {}, {"qty": 999})
        self.assertEqual(status, 200)
        self.assertFalse(payload["ok"])


if __name__ == "__main__":
    unittest.main()
