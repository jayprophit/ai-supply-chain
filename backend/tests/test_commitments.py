import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ascm.api import Api  # noqa: E402
from ascm.service import ServiceError, SupplyChainService  # noqa: E402


class CommitmentBase(unittest.TestCase):
    def setUp(self):
        self.s = SupplyChainService(":memory:")

    def tearDown(self):
        self.s.close()

    def _fixture(self):
        """Inventory row with physical 100, warehouse hold 20, one lot with qty 100 and lot reservation 30."""
        inv = next(i for i in self.s.list_inventory() if i["product_id"] == 1002 and i["warehouse"].startswith("Central"))
        self.s.conn.execute("UPDATE inventory SET on_hand=100, reserved=20 WHERE id=?", (inv["id"],))
        batches = self.s.list_stock_batches(1002)
        keep, drop = batches[0]["id"], batches[1]["id"]
        self.s.conn.execute("UPDATE stock_batches SET qty=100, reserved=30 WHERE id=?", (keep,))
        self.s.conn.execute("DELETE FROM stock_batches WHERE id=?", (drop,))
        self.s.conn.commit()
        return inv["id"], keep


class CommitmentModelTests(CommitmentBase):
    def test_review_calculator_example(self):
        inv_id, batch_id = self._fixture()
        rep = self.s.inventory_commitments(inv_id)
        self.assertEqual(rep["physical"], 100.0)
        self.assertEqual(rep["warehouse_hold"], 20.0)
        self.assertEqual(rep["lot_reserved"], 30.0)
        self.assertEqual(rep["verified_overlap"], 0.0)
        self.assertEqual(rep["distinct_committed"], 50.0)     # no overlap verified yet → 20 + 30
        self.assertEqual(rep["uncommitted"], 50.0)
        res = self.s.add_commitment_overlap({"inventory_id": inv_id, "batch_id": batch_id, "qty": 10,
                                             "note": "same units held at warehouse and reserved on lot"})
        self.assertTrue(res["ok"])
        rep = res["report"]
        self.assertEqual(rep["verified_overlap"], 10.0)
        self.assertEqual(rep["distinct_committed"], 40.0)     # 20 + 30 - 10
        self.assertEqual(rep["uncommitted"], 60.0)            # 100 - 40
        self.assertEqual(rep["saleable"], 60.0)               # eligible unreserved lot = 70 → min(60, 70)
        self.assertFalse(rep["oversold"])
        self.assertEqual(rep["overlaps"][0]["code"].split("-")[0], "OVL")

    def test_overlap_limits_and_batch_ownership(self):
        inv_id, batch_id = self._fixture()
        too_much = self.s.add_commitment_overlap({"inventory_id": inv_id, "batch_id": batch_id, "qty": 31})
        self.assertFalse(too_much["ok"])                       # > batch reservation 30
        self.assertIn("30", too_much["message"])
        ok = self.s.add_commitment_overlap({"inventory_id": inv_id, "batch_id": batch_id, "qty": 15})
        self.assertTrue(ok["ok"])
        over_hold = self.s.add_commitment_overlap({"inventory_id": inv_id, "batch_id": batch_id, "qty": 6})
        self.assertFalse(over_hold["ok"])                      # 15 + 6 > warehouse hold 20
        self.assertEqual(self.s.inventory_commitments(inv_id)["verified_overlap"], 15.0)
        other_inv, _ = self._fixture() if False else (next(i for i in self.s.list_inventory() if i["product_id"] == 1003)["id"], None)
        with self.assertRaises(ServiceError) as ctx:
            self.s.add_commitment_overlap({"inventory_id": other_inv, "batch_id": batch_id, "qty": 1})
        self.assertIn("does not belong", ctx.exception.message)
        with self.assertRaises(ServiceError):
            self.s.add_commitment_overlap({"inventory_id": inv_id, "batch_id": 99999, "qty": 1})
        with self.assertRaises(ServiceError):
            self.s.inventory_commitments(99999)

    def test_overlap_release_recomputes_and_is_idempotent(self):
        inv_id, batch_id = self._fixture()
        r = self.s.add_commitment_overlap({"inventory_id": inv_id, "batch_id": batch_id, "qty": 10})
        oid = r["overlap"]["id"]
        rel = self.s.release_commitment_overlap(oid)
        self.assertTrue(rel["ok"])
        self.assertEqual(rel["report"]["verified_overlap"], 0.0)
        self.assertEqual(rel["report"]["distinct_committed"], 50.0)
        self.assertEqual(rel["report"]["uncommitted"], 50.0)
        again = self.s.release_commitment_overlap(oid)
        self.assertFalse(again["ok"])
        with self.assertRaises(ServiceError):
            self.s.release_commitment_overlap(99999)

    def test_oversold_flag_when_commitments_exceed_physical(self):
        inv_id, batch_id = self._fixture()
        self.s.conn.execute("UPDATE inventory SET on_hand=35 WHERE id=?", (inv_id,))
        self.s.conn.commit()
        rep = self.s.inventory_commitments(inv_id)
        self.assertTrue(rep["oversold"])
        self.assertEqual(rep["distinct_committed"], 50.0)
        self.assertEqual(rep["uncommitted"], 0.0)
        self.assertEqual(rep["oversold_by"], 15.0)

    def test_expired_lot_reduces_saleable_below_uncommitted(self):
        inv_id, batch_id = self._fixture()
        self.s.add_commitment_overlap({"inventory_id": inv_id, "batch_id": batch_id, "qty": 10})
        rep = self.s.inventory_commitments(inv_id)
        self.assertEqual(rep["uncommitted"], 60.0)
        self.s.conn.execute("UPDATE stock_batches SET expiry_date='2020-01-01' WHERE id=?", (batch_id,))
        self.s.conn.commit()
        rep2 = self.s.inventory_commitments(inv_id)
        self.assertEqual(rep2["eligible_lot_unreserved"], 0.0)
        self.assertEqual(rep2["saleable"], 0.0)
        self.assertEqual(rep2["uncommitted"], 60.0)   # accounting unchanged; eligibility governs saleability

    def test_reconciliation_report_totals_and_audit(self):
        inv_id, batch_id = self._fixture()
        self.s.add_commitment_overlap({"inventory_id": inv_id, "batch_id": batch_id, "qty": 10})
        rec = self.s.list_commitment_reconciliation()
        self.assertTrue(rec["items"])
        self.assertEqual(rec["totals"]["verified_overlap"], 10.0)
        self.assertEqual(rec["totals"]["oversold_items"], 0)
        self.assertIn("model", rec)
        self.assertIn(inv_id, [r["inventory_id"] for r in rec["items"]])
        ev = [e for e in self.s.events(30) if e["type"] == "CommitmentOverlapVerified"]
        self.assertEqual(len(ev), 1)
        audit = [a for a in self.s.audit(30) if a["action"] == "commitment.overlap"]
        self.assertEqual(len(audit), 1)

    def test_api_endpoints(self):
        inv_id, batch_id = self._fixture()
        api = Api(self.s)
        status, payload = api.handle("GET", "/api/commitment-reconciliation")
        self.assertEqual(status, 200)
        self.assertIn("totals", payload["data"])
        status, payload = api.handle("GET", f"/api/inventory/{inv_id}/commitments")
        self.assertEqual(status, 200)
        self.assertEqual(payload["data"]["distinct_committed"], 50.0)
        status, payload = api.handle("POST", "/api/commitment-overlaps", {}, {"inventory_id": inv_id, "batch_id": batch_id, "qty": 10})
        self.assertEqual(status, 201)
        self.assertEqual(payload["report"]["distinct_committed"], 40.0)
        oid = payload["overlap"]["id"]
        status, payload = api.handle("POST", f"/api/commitment-overlaps/{oid}/release", {}, {})
        self.assertEqual(status, 200)
        self.assertEqual(payload["report"]["distinct_committed"], 50.0)


if __name__ == "__main__":
    unittest.main()
