import os
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ascm.api import Api  # noqa: E402
from ascm.service import ServiceError, SupplyChainService  # noqa: E402


class DispatchBase(unittest.TestCase):
    def setUp(self):
        self.s = SupplyChainService(":memory:")

    def tearDown(self):
        self.s.close()

    def _cement(self):
        inv = next(i for i in self.s.list_inventory() if i["product_id"] == 1002 and i["warehouse"].startswith("Central"))
        return inv["id"], {b["lot_code"]: b for b in self.s.list_stock_batches(1002)}

    def _cable(self):
        inv = next(i for i in self.s.list_inventory() if i["product_id"] == 1005 and i["warehouse"].startswith("Central"))
        return inv["id"]


class DispatchTests(DispatchBase):
    def test_multiline_dispatch_consumes_correct_lots_and_records_proof(self):
        c_inv, before = self._cement()
        wire_inv = self._cable()
        res = self.s.dispatch_stock({"reference": "SO-TEST-1", "dispatched_by": "warehouse.lead", "evidence_ref": "POD-photo-1",
                                     "strategy": "fefo", "lines": [
                                         {"inventory_id": c_inv, "qty": 60},
                                         {"inventory_id": wire_inv, "qty": 3}]})
        self.assertTrue(res["ok"])
        d = res["dispatch"]
        self.assertEqual(d["total_qty"], 63.0)
        self.assertEqual(len(d["payload_hash"]), 64)
        self.assertEqual(d["status"], "dispatched")
        cement_line = d["lines"][0]
        self.assertEqual(cement_line["allocations"][0]["lot_code"], "CEM-2601-A")   # FEFO: earliest expiry
        self.assertEqual(cement_line["allocations"][0]["qty"], 60.0)
        after = {b["lot_code"]: b for b in self.s.list_stock_batches(1002)}
        self.assertEqual(after["CEM-2601-A"]["qty"], before["CEM-2601-A"]["qty"] - 60)  # 70 -> 10
        self.assertEqual(after["CEM-2601-B"]["qty"], before["CEM-2601-B"]["qty"])
        inv_after = next(i for i in self.s.list_inventory() if i["id"] == c_inv)
        self.assertEqual(inv_after["on_hand"], 80.0)   # 140 -> 80
        wire_inv_row = next(i for i in self.s.list_inventory() if i["id"] == wire_inv)
        self.assertEqual(wire_inv_row["on_hand"], 11.0)  # 14 -> 11 (unbatched line, warehouse-only)
        mv = self.s.stock_movements(c_inv)[0]
        self.assertEqual(mv["type"], "out")
        self.assertEqual(mv["reference"], d["code"])

    def test_failed_line_rejects_whole_dispatch_atomically(self):
        c_inv, _ = self._cement()
        res = self.s.dispatch_stock({"lines": [{"inventory_id": c_inv, "qty": 60},
                                              {"inventory_id": self._cable(), "qty": 9999}]})
        self.assertFalse(res["ok"])
        self.assertEqual(len(res["errors"]), 1)
        self.assertEqual(res["errors"][0]["line"], 2)
        self.assertIn("insufficient", res["errors"][0]["error"])
        after = {b["lot_code"]: b for b in self.s.list_stock_batches(1002)}
        self.assertEqual(after["CEM-2601-A"]["qty"], 70.0)   # nothing consumed
        inv = next(i for i in self.s.list_inventory() if i["id"] == c_inv)
        self.assertEqual(inv["on_hand"], 140.0)
        self.assertEqual(self.s.list_dispatches(), [])

    def test_dispatch_respects_recall_and_expiry(self):
        c_inv, _ = self._cement()
        self.s.issue_recall({"product_id": 1002, "lot_code": "CEM-2601-A", "reason": "test recall"})
        bad = self.s.dispatch_stock({"lines": [{"inventory_id": c_inv, "qty": 80}]})
        self.assertFalse(bad["ok"])           # only lot B (70) eligible after recall
        self.assertEqual(bad["errors"][0]["line"], 1)
        ok = self.s.dispatch_stock({"lines": [{"inventory_id": c_inv, "qty": 50}]})
        self.assertTrue(ok["ok"])
        self.assertEqual(ok["dispatch"]["lines"][0]["allocations"][0]["lot_code"], "CEM-2601-B")
        self.s.issue_recall({"product_id": 1002, "reason": "whole product recall"})
        none = self.s.dispatch_stock({"lines": [{"inventory_id": c_inv, "qty": 1}]})
        self.assertFalse(none["ok"])

    def test_serial_number_uniqueness(self):
        c_inv, _ = self._cement()
        self.s.add_stock_batch({"inventory_id": c_inv, "qty": 1, "lot_code": "SN-LOT-1", "serial_no": "SN-UNIQ-001"})
        with self.assertRaises(ServiceError) as ctx:
            self.s.add_stock_batch({"inventory_id": c_inv, "qty": 1, "lot_code": "SN-LOT-2", "serial_no": "SN-UNIQ-001"})
        self.assertEqual(ctx.exception.status, 409)

    def test_dispatch_idempotency_prevents_duplicate_consumption(self):
        c_inv, _ = self._cement()
        body = {"idempotency_key": "DSP-KEY-1", "lines": [{"inventory_id": c_inv, "qty": 20}]}
        r1 = self.s.dispatch_stock(body)
        r2 = self.s.dispatch_stock(body)
        self.assertTrue(r1["ok"] and r2["ok"])
        self.assertTrue(r2.get("idempotent_replay"))
        self.assertEqual(r2["dispatch"]["id"], r1["dispatch"]["id"])
        inv = next(i for i in self.s.list_inventory() if i["id"] == c_inv)
        self.assertEqual(inv["on_hand"], 120.0)   # deducted once only
        with self.assertRaises(ServiceError) as ctx:
            self.s.dispatch_stock({"idempotency_key": "DSP-KEY-1", "lines": [{"inventory_id": c_inv, "qty": 25}]})
        self.assertEqual(ctx.exception.status, 409)
        self.assertIn("conflict", ctx.exception.message.lower())
        self.assertEqual(next(i for i in self.s.list_inventory() if i["id"] == c_inv)["on_hand"], 120.0)
        self.assertEqual(len(self.s.list_dispatches()), 1)

    def test_concurrent_dispatch_race_never_oversells(self):
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            a = SupplyChainService(path, reset=True)
            b = SupplyChainService(path)
            c_inv = next(i for i in a.list_inventory() if i["product_id"] == 1002 and i["warehouse"].startswith("Central"))["id"]
            results, errors = [], []
            barrier = threading.Barrier(2)

            def worker(svc, ref):
                try:
                    barrier.wait(timeout=5)
                    results.append(svc.dispatch_stock({"reference": ref, "lines": [{"inventory_id": c_inv, "qty": 80}]}))
                except Exception as exc:
                    errors.append(exc)

            t1 = threading.Thread(target=worker, args=(a, "RACE-A")); t2 = threading.Thread(target=worker, args=(b, "RACE-B"))
            t1.start(); t2.start(); t1.join(15); t2.join(15)
            self.assertEqual(errors, [])
            self.assertEqual(len(results), 2)
            self.assertEqual(sum(1 for r in results if r.get("ok")), 1)
            inv = next(i for i in a.list_inventory() if i["id"] == c_inv)
            self.assertEqual(inv["on_hand"], 60.0)
            batches = a.list_stock_batches(1002)
            self.assertEqual(sum(float(x["qty"]) for x in batches), 60.0)
            self.assertTrue(all(float(x["qty"]) >= 0 for x in batches))
            self.assertEqual(len(a.list_dispatches()), 1)
            a.close(); b.close()
        finally:
            if os.path.exists(path):
                os.unlink(path)

    def test_receipt_reconciliation_and_discrepancy(self):
        c_inv, _ = self._cement()
        d1 = self.s.dispatch_stock({"reference": "SO-R1", "lines": [{"inventory_id": c_inv, "qty": 30}]})["dispatch"]
        rec = self.s.record_receipt(d1["id"], {"received_qty": 30, "received_by": "site.manager", "evidence_ref": "POD-77"})
        self.assertTrue(rec["ok"])
        self.assertEqual(rec["receipt"]["status"], "received")
        self.assertEqual(rec["dispatch"]["status"], "received")
        with self.assertRaises(ServiceError) as ctx:
            self.s.record_receipt(d1["id"], {"received_qty": 30})
        self.assertEqual(ctx.exception.status, 409)   # duplicate receipt refused
        d2 = self.s.dispatch_stock({"lines": [{"inventory_id": c_inv, "qty": 20}]})["dispatch"]
        disc = self.s.record_receipt(d2["id"], {"received_qty": 16, "damaged_qty": 2, "missing_qty": 2, "condition": "damaged", "notes": "2 crushed, 2 short"})
        self.assertEqual(disc["receipt"]["status"], "discrepancy")
        self.assertEqual(disc["dispatch"]["status"], "discrepancy")
        d3 = self.s.dispatch_stock({"lines": [{"inventory_id": c_inv, "qty": 10}]})["dispatch"]
        part = self.s.record_receipt(d3["id"], {"received_qty": 6})
        self.assertEqual(part["dispatch"]["status"], "partially_received")
        self.assertEqual(part["cumulative"]["outstanding"], 4.0)
        with self.assertRaises(ServiceError) as ctx2:
            self.s.record_receipt(d3["id"], {"received_qty": 5})   # 6 + 5 > 10
        self.assertEqual(ctx2.exception.status, 422)
        self.assertIn("exceed", ctx2.exception.message)
        rest = self.s.record_receipt(d3["id"], {"received_qty": 4})
        self.assertEqual(rest["dispatch"]["status"], "received")
        self.assertEqual(rest["cumulative"]["outstanding"], 0.0)
        with self.assertRaises(ServiceError) as ctx3:
            self.s.record_receipt(d3["id"], {"received_qty": 1})   # already closed
        self.assertEqual(ctx3.exception.status, 409)
        d4 = self.s.dispatch_stock({"lines": [{"inventory_id": c_inv, "qty": 3}]})["dispatch"]
        rr1 = self.s.record_receipt(d4["id"], {"received_qty": 3, "idempotency_key": "RCP-K1"})
        rr2 = self.s.record_receipt(d4["id"], {"received_qty": 3, "idempotency_key": "RCP-K1"})
        self.assertTrue(rr2.get("idempotent_replay"))
        self.assertEqual(rr2["receipt"]["id"], rr1["receipt"]["id"])
        with self.assertRaises(ServiceError):
            self.s.record_receipt(99999, {"received_qty": 1})
        # receipt idempotency is payload-bound (ASC-DSP-F002 receipt principle)
        d5 = self.s.dispatch_stock({"lines": [{"inventory_id": c_inv, "qty": 4}]})["dispatch"]
        self.s.record_receipt(d5["id"], {"received_qty": 4, "idempotency_key": "RCP-PB-1"})
        with self.assertRaises(ServiceError) as ctx4:
            self.s.record_receipt(d5["id"], {"received_qty": 4, "condition": "damaged_all", "idempotency_key": "RCP-PB-1"})
        self.assertEqual(ctx4.exception.status, 409)
        self.assertIn("conflict", ctx4.exception.message.lower())
        # ASC-DSP-F006: restock received only on completion; partial never restocks; closed blocks duplicates
        d6 = self.s.dispatch_stock({"lines": [{"inventory_id": c_inv, "qty": 6}]})["dispatch"]
        before = next(i for i in self.s.list_inventory() if i["id"] == c_inv)["on_hand"]
        p1 = self.s.record_receipt(d6["id"], {"received_qty": 3, "restock_inventory_id": c_inv})
        self.assertEqual(p1["restocked_qty"], 0.0)
        self.assertEqual(next(i for i in self.s.list_inventory() if i["id"] == c_inv)["on_hand"], before)
        other_inv = next(i for i in self.s.list_inventory() if i["id"] != c_inv)["id"]
        with self.assertRaises(ServiceError) as ctxd:
            self.s.record_receipt(d6["id"], {"received_qty": 3, "restock_inventory_id": other_inv})
        self.assertEqual(ctxd.exception.status, 409)
        with self.assertRaises(ServiceError) as ctxd2:
            self.s.record_receipt(d6["id"], {"received_qty": 3})
        self.assertEqual(ctxd2.exception.status, 409)
        p2 = self.s.record_receipt(d6["id"], {"received_qty": 2, "missing_qty": 1, "restock_inventory_id": c_inv})
        self.assertEqual(p2["restocked_qty"], 5.0)
        self.assertEqual(next(i for i in self.s.list_inventory() if i["id"] == c_inv)["on_hand"], before + 5.0)
        self.assertEqual(p2["dispatch"]["status"], "discrepancy")
        with self.assertRaises(ServiceError) as ctx5:
            self.s.record_receipt(d6["id"], {"received_qty": 1, "restock_inventory_id": c_inv})
        self.assertEqual(ctx5.exception.status, 409)

    def test_dispatch_api(self):
        c_inv, _ = self._cement()
        api = Api(self.s)
        status, payload = api.handle("POST", "/api/dispatch", {}, {"reference": "SO-API", "lines": [{"inventory_id": c_inv, "qty": 5}]})
        self.assertEqual(status, 201)
        self.assertTrue(payload["ok"])
        did = payload["dispatch"]["id"]
        status, payload = api.handle("POST", f"/api/dispatches/{did}/receipt", {}, {"received_qty": 5})
        self.assertEqual(status, 201)
        self.assertEqual(payload["receipt"]["status"], "received")
        status, payload = api.handle("GET", "/api/dispatches")
        self.assertEqual(status, 200)
        self.assertEqual(len(payload["data"]), 1)


class CommitmentHardeningTests(unittest.TestCase):
    def setUp(self):
        self.s = SupplyChainService(":memory:")

    def tearDown(self):
        self.s.close()

    def _fixture(self):
        inv = next(i for i in self.s.list_inventory() if i["product_id"] == 1002 and i["warehouse"].startswith("Central"))
        self.s.conn.execute("UPDATE inventory SET on_hand=100, reserved=20 WHERE id=?", (inv["id"],))
        batches = self.s.list_stock_batches(1002)
        keep, drop = batches[0]["id"], batches[1]["id"]
        self.s.conn.execute("UPDATE stock_batches SET qty=100, reserved=30 WHERE id=?", (keep,))
        self.s.conn.execute("DELETE FROM stock_batches WHERE id=?", (drop,))
        self.s.conn.commit()
        return inv["id"], keep

    def test_hold_reduction_auto_trims_overlaps(self):
        inv_id, batch_id = self._fixture()
        self.s.add_commitment_overlap({"inventory_id": inv_id, "batch_id": batch_id, "qty": 10})
        res = self.s.set_warehouse_hold(inv_id, {"qty": 5})
        self.assertTrue(res["ok"])
        self.assertEqual(res["report"]["verified_overlap"], 5.0)
        self.assertEqual(res["report"]["distinct_committed"], 30.0)   # 5 + 30 - 5
        self.assertEqual(res["report"]["uncommitted"], 70.0)
        self.assertEqual(len(res["report"]["overlap_adjustments"]), 1)
        self.assertEqual(res["report"]["overlap_adjustments"][0]["to"], 5.0)
        res0 = self.s.set_warehouse_hold(inv_id, {"qty": 0})
        self.assertEqual(res0["report"]["verified_overlap"], 0.0)
        self.assertEqual(res0["report"]["overlaps"], [])
        self.assertEqual(self.s.conn.execute("SELECT status FROM commitment_overlaps WHERE id=?", (res["report"]["overlap_adjustments"][0]["overlap_id"],)).fetchone()[0], "released")
        with self.assertRaises(ServiceError):
            self.s.set_warehouse_hold(inv_id, {"qty": -1})

    def test_reservation_cancel_auto_releases_overlaps(self):
        inv_id, batch_id = self._fixture()
        self.s.add_commitment_overlap({"inventory_id": inv_id, "batch_id": batch_id, "qty": 10})
        al = self.s.allocate_stock({"product_id": 1002, "qty": 20, "strategy": "fefo", "reference": "RES-TEST"})
        # lot reserved is now 30 + 20 = 50; overlap 10 still valid; releasing the 20 reservation leaves 30 → still valid
        self.assertTrue(al["ok"])
        rel = self.s.release_reservation(1)
        self.assertTrue(rel["ok"])
        self.assertEqual(rel["overlap_adjustments"], [])
        # now reduce the legacy lot reservation itself and release again style: cancel via release of remaining? simulate by lowering batch reserved
        self.s.conn.execute("UPDATE stock_batches SET reserved=4 WHERE id=?", (batch_id,))
        self.s.conn.commit()
        adj = self.s._reconcile_overlaps(inv_id)
        self.assertEqual(len(adj), 1)
        rep = self.s.inventory_commitments(inv_id)
        self.assertEqual(rep["verified_overlap"], 4.0)
        self.assertEqual(rep["lot_reserved"], 4.0)

    def test_overlap_idempotency(self):
        inv_id, batch_id = self._fixture()
        r1 = self.s.add_commitment_overlap({"inventory_id": inv_id, "batch_id": batch_id, "qty": 10, "idempotency_key": "OVL-K1"})
        r2 = self.s.add_commitment_overlap({"inventory_id": inv_id, "batch_id": batch_id, "qty": 10, "idempotency_key": "OVL-K1"})
        self.assertTrue(r2.get("idempotent_replay"))
        self.assertEqual(r2["overlap"]["id"], r1["overlap"]["id"])
        self.assertEqual(self.s.inventory_commitments(inv_id)["verified_overlap"], 10.0)

    def test_concurrent_overlap_creation_never_exceeds_bounds(self):
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            a = SupplyChainService(path, reset=True)
            b = SupplyChainService(path)
            inv_id, batch_id = self._fixture_for(a)
            results = []
            barrier = threading.Barrier(2)

            def worker(svc, key):
                barrier.wait(timeout=5)
                results.append(svc.add_commitment_overlap({"inventory_id": inv_id, "batch_id": batch_id, "qty": 15, "idempotency_key": key}))

            t1 = threading.Thread(target=worker, args=(a, "C-1")); t2 = threading.Thread(target=worker, args=(b, "C-2"))
            t1.start(); t2.start(); t1.join(10); t2.join(10)
            accepted = [r for r in results if r.get("ok")]
            self.assertEqual(len(accepted), 1)   # 15 + 15 would exceed hold 20 → exactly one succeeds
            self.assertEqual(a.inventory_commitments(inv_id)["verified_overlap"], 15.0)
            a.close(); b.close()
        finally:
            if os.path.exists(path):
                os.unlink(path)

    def _fixture_for(self, svc):
        inv = next(i for i in svc.list_inventory() if i["product_id"] == 1002 and i["warehouse"].startswith("Central"))
        svc.conn.execute("UPDATE inventory SET on_hand=100, reserved=20 WHERE id=?", (inv["id"],))
        batches = svc.list_stock_batches(1002)
        keep, drop = batches[0]["id"], batches[1]["id"]
        svc.conn.execute("UPDATE stock_batches SET qty=100, reserved=30 WHERE id=?", (keep,))
        svc.conn.execute("DELETE FROM stock_batches WHERE id=?", (drop,))
        svc.conn.commit()
        return inv["id"], keep


if __name__ == "__main__":
    unittest.main()
