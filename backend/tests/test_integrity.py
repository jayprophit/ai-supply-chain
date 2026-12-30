import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ascm.api import Api  # noqa: E402
from ascm.service import ServiceError, SupplyChainService  # noqa: E402


class IntegrityBase(unittest.TestCase):
    def setUp(self):
        self.s = SupplyChainService(":memory:")

    def tearDown(self):
        self.s.close()


class ReconciliationTests(IntegrityBase):
    """ASC-F001..F004, F011, F012 reconciled against the implementation."""

    def test_f001_wrong_item_quarantined_not_restocked(self):
        inv_before = {i["id"]: i["on_hand"] for i in self.s.list_inventory() if i["product_id"] == 2003}
        res = self.s.create_return({"product_id": 2003, "qty": 2, "condition": "new", "ground": "wrong_item", "unit_price": 11.99})
        self.assertEqual(res["refund"], 23.98)                     # refund entitlement is 100%
        self.assertEqual(res["assessment"]["action"], "quarantine")  # disposition is separate: verify identity/condition
        self.assertIsNotNone(res["quarantine"])
        self.assertIsNone(res["listing"])
        inv_after = {i["id"]: i["on_hand"] for i in self.s.list_inventory() if i["product_id"] == 2003}
        self.assertEqual(inv_before, inv_after)                    # nothing auto-restocked

    def test_f002_statutory_floors_cannot_be_reduced(self):
        for key in ("return_refund_faulty", "return_refund_warranty", "return_refund_transit_damage",
                    "return_refund_recall", "return_refund_wrong_item"):
            with self.assertRaises(ServiceError) as ctx:
                self.s.update_policy(key, "0.5")
            self.assertIn("statutory", ctx.exception.message.lower())
        # ordinary commercial (change-of-mind) policy stays editable
        ok = self.s.update_policy("return_refund_change_of_mind_opened", "0.85")
        self.assertTrue(ok["ok"])

    def test_f003_atomic_cap_and_idempotency(self):
        so = self.s.create_sales_order({"channel_id": 2, "customer_name": "Cap Buyer", "items": [{"product_id": 2002, "qty": 2}]})
        item_id = so["items"][0]["id"]   # line value 2 × 12.50 = 25.00
        first = self.s.create_return({"sales_order_item_id": item_id, "qty": 2, "condition": "new",
                                      "ground": "change_of_mind", "idempotency_key": "cap-1"})
        self.assertEqual(first["refund"], 25.0)
        replay = self.s.create_return({"sales_order_item_id": item_id, "qty": 2, "condition": "new",
                                       "ground": "change_of_mind", "idempotency_key": "cap-1"})
        self.assertTrue(replay.get("idempotent_replay"))
        self.assertEqual(replay["return"]["id"], first["return"]["id"])
        second = self.s.create_return({"sales_order_item_id": item_id, "qty": 2, "condition": "new",
                                       "ground": "change_of_mind", "idempotency_key": "cap-2"})
        self.assertEqual(second["refund"], 0.0)   # cumulative refunds never exceed the transaction value
        self.assertEqual(len([r for r in self.s.list_returns() if r.get("sales_order_item_id") == item_id]), 2)

    def test_f004_quarantine_never_becomes_available_stock(self):
        res = self.s.create_return({"product_id": 2001, "qty": 1, "condition": "damaged", "ground": "faulty"})
        qid = res["quarantine"]["id"]
        shop = next(i for i in self.s.list_inventory() if i["product_id"] == 2001 and i["warehouse"].startswith("Shop"))
        movements = [m for m in self.s.stock_movements(shop["id"]) if m["reference"] == res["quarantine"]["source_code"]]
        self.assertEqual(movements, [])   # no inbound stock movement for quarantined goods
        # Fulfilment quote/stock options only see on-hand inventory, so quarantined qty is not sellable.
        fo = self.s.fulfilment_options(2001, shop["on_hand"] - shop["reserved"] + 1, channel_id=3)
        stock = [o for o in fo["options"] if o["source"] == "stock"]
        self.assertTrue(all(not o["eligible"] for o in stock))
        # Only an authorised resolution can release it.
        self.s.resolve_quarantine(qid, {"action": "restock", "note": "Verified by warehouse"})
        shop2 = next(i for i in self.s.list_inventory() if i["id"] == shop["id"])
        self.assertEqual(shop2["on_hand"], shop["on_hand"] + 1)

    def test_f005_scorecard_confidence_reflects_verification_share(self):
        sc = self.s.supplier_scorecard(3)
        self.assertIn("verified_share", sc)
        self.assertIn(sc["confidence"], ("low", "medium"))
        self.assertLess(sc["verified_share"], 0.5)
        self.assertEqual(sc["confidence"], "low")

    def test_f006_price_history_labelled_synthetic(self):
        hist = self.s.list_price_history()
        self.assertEqual(len(hist), 58)
        self.assertTrue(all(h["data_class"] == "synthetic_seed" for h in hist))
        self.assertTrue(all("SYNTHETIC" in (h["note"] or "") for h in hist))

    def test_f007_fallback_flags_explicit(self):
        inv = self.s.invoke_integration({"capability": "genesis.demand_forecast"})
        self.assertFalse(inv["external_inference_performed"])
        self.assertFalse(inv["genesis_reasoning_used"])
        self.assertEqual(inv["inference_source"], "deterministic_local_fallback")

    def test_f011_refund_is_recorded_not_paid(self):
        res = self.s.create_return({"product_id": 2002, "qty": 1, "condition": "new", "ground": "change_of_mind", "unit_price": 12.5})
        self.assertEqual(res["return"]["refund_execution"], "recorded_not_paid")
        self.assertEqual(res["refund_execution"], "recorded_not_paid")

    def test_f012_listing_reconciliation_and_duplicate_prevention(self):
        r1 = self.s.create_return({"product_id": 2001, "qty": 1, "condition": "opened", "unit_price": 149.99})
        lid = r1["listing"]["id"]
        # duplicate open resell listing for same reference is prevented
        dup = self.s._create_listing("return", self.s._product(2001), 1, 100, 100, "Internal", "resell", r1["return"]["code"])
        self.assertTrue(dup.get("duplicate_prevented"))
        self.assertEqual(dup["id"], lid)
        # sold requires an external reference
        with self.assertRaises(ServiceError):
            self.s.reconcile_listing(lid, {"status": "sold"})
        rec = self.s.reconcile_listing(lid, {"status": "sold", "external_ref": "EBAY-12345"})
        self.assertTrue(rec["ok"])
        self.assertEqual(rec["listing"]["status"], "sold")
        self.assertEqual(rec["listing"]["external_ref"], "EBAY-12345")
        self.assertIsNotNone(rec["listing"]["reconciled_at"])
        again = self.s.reconcile_listing(lid, {"status": "withdrawn"})
        self.assertFalse(again["ok"])
        with self.assertRaises(ServiceError):
            self.s.reconcile_listing(9999, {"status": "stale"})

    def test_api_reconcile_endpoint(self):
        api = Api(self.s)
        status, payload = api.handle("POST", "/api/returns", {}, {"product_id": 2001, "qty": 1, "condition": "opened", "unit_price": 149.99})
        self.assertEqual(status, 201)
        lid = payload["listing"]["id"]
        status, payload = api.handle("POST", f"/api/recommerce/{lid}/reconcile", {}, {"status": "stale"})
        self.assertEqual(status, 200)
        self.assertEqual(payload["listing"]["status"], "stale")
        status, _ = api.handle("POST", "/api/policies", {}, {"key": "return_refund_faulty", "value": "0.2"})
        self.assertEqual(status, 422)


if __name__ == "__main__":
    unittest.main()
