import os
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ascm import engines  # noqa: E402
from ascm.api import Api  # noqa: E402
from ascm.service import ServiceError, SupplyChainService  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.s = SupplyChainService(":memory:")

    def tearDown(self):
        self.s.close()


class JurisdictionTests(Base):
    def test_jurisdictions_seeded_and_versioned(self):
        js = {j["code"]: j for j in self.s.list_jurisdictions()}
        self.assertEqual(set(js), {"UK", "EU", "US-CA"})
        for j in js.values():
            self.assertTrue(j["source"])
            self.assertTrue(j["effective_date"])
            self.assertTrue(j["version"])

    def test_uk_faulty_within_window_statutory_basis(self):
        r = self.s.create_return({"product_id": 2001, "qty": 1, "condition": "damaged", "ground": "faulty",
                                  "days_since_purchase": 5})
        self.assertEqual(r["refund"], 149.99)
        self.assertEqual(r["assessment"]["action"], "quarantine")
        self.assertIn("UK", r["assessment"]["statutory_basis"])
        self.assertIn("30 days", r["assessment"]["statutory_basis"])

    def test_uk_faulty_outside_window_uses_commercial_policy(self):
        r = self.s.create_return({"product_id": 2001, "qty": 1, "condition": "opened", "ground": "faulty",
                                  "days_since_purchase": 90})
        self.assertEqual(r["refund"], 149.99)   # commercial policy value applies outside the statutory window
        self.assertIn("outside the 30-day", r["assessment"]["statutory_basis"])
        self.assertEqual(r["assessment"]["action"], "quarantine")

    def test_eu_change_of_mind_withdrawal_right(self):
        self.s.update_policy("return_refund_change_of_mind_opened", "0.8")
        uk = self.s.create_return({"product_id": 2002, "qty": 1, "condition": "opened", "ground": "change_of_mind",
                                   "unit_price": 12.5, "days_since_purchase": 3, "jurisdiction": "UK"})
        self.assertEqual(uk["refund"], 10.0)          # commercial policy only in UK
        eu = self.s.create_return({"product_id": 2002, "qty": 1, "condition": "opened", "ground": "change_of_mind",
                                   "unit_price": 12.5, "days_since_purchase": 3, "jurisdiction": "EU"})
        self.assertEqual(eu["refund"], 12.5)          # 14-day statutory withdrawal
        self.assertIn("EU", eu["assessment"]["statutory_basis"])
        late = self.s.create_return({"product_id": 2002, "qty": 1, "condition": "opened", "ground": "change_of_mind",
                                     "unit_price": 12.5, "days_since_purchase": 30, "jurisdiction": "EU"})
        self.assertEqual(late["refund"], 10.0)        # outside 14-day withdrawal window


class LifecycleBatchTests(Base):
    def test_lifecycle_profiles_and_cement_batches(self):
        lc = self.s.get_product_lifecycle(1002)
        self.assertEqual(lc["profile"]["category_profile"], "construction_cement")
        self.assertEqual(len(lc["batches"]), 2)
        self.assertTrue(all(b["status"] == "available" for b in lc["batches"]))
        self.assertTrue(all(b["remaining_qty"] == 70 for b in lc["batches"]))
        tool = self.s.get_product_lifecycle(2001)
        self.assertEqual(tool["profile"]["category_profile"], "electronics_power_tool")
        self.assertIn("Li-ion", tool["profile"]["hazmat_class"] or "")
        with self.assertRaises(ServiceError):
            self.s.get_product_lifecycle(9999)

    def test_fefo_fifo_lifo_ordering(self):
        self.s.update_policy("allow_external_listings", "false")
        f1 = self.s.allocate_stock({"product_id": 1002, "qty": 60, "strategy": "fefo", "reference": "FEFO-1"})
        self.assertTrue(f1["ok"])
        self.assertEqual(f1["allocations"][0]["lot_code"], "CEM-2601-A")   # earliest expiry first
        f2 = self.s.allocate_stock({"product_id": 1002, "qty": 20, "strategy": "lifo", "reference": "LIFO-1"})
        self.assertEqual(f2["allocations"][0]["lot_code"], "CEM-2601-B")   # latest received first
        f3 = self.s.allocate_stock({"product_id": 1002, "qty": 10, "strategy": "fifo", "reference": "FIFO-1"})
        self.assertEqual(f3["allocations"][0]["lot_code"], "CEM-2601-A")   # oldest received first

    def test_allocation_atomic_and_shortfall_rolls_back(self):
        # remaining: A 70, B 70 → request 150 is more than eligible stock
        res = self.s.allocate_stock({"product_id": 1002, "qty": 150, "strategy": "fefo"})
        self.assertFalse(res["ok"])
        self.assertIn("shortfall", res["message"])
        self.assertEqual(sum(b["reserved"] for b in self.s.list_stock_batches(1002)), 0)
        self.assertEqual(len(self.s.conn.execute("SELECT * FROM reservations WHERE status='reserved'").fetchall()), 0)

    def test_reservation_release_restores_capacity(self):
        # Isolate release of the full 140 units from the separate 20-unit warehouse hold.
        # test_warehouse_hold_caps_new_reservations exercises the original seeded balance.
        self.s.conn.execute("UPDATE inventory SET reserved=0 WHERE product_id=1002")
        self.s.conn.commit()
        a = self.s.allocate_stock({"product_id": 1002, "qty": 140, "strategy": "fefo"})
        self.assertTrue(a["ok"])
        again = self.s.allocate_stock({"product_id": 1002, "qty": 1, "strategy": "fefo"})
        self.assertFalse(again["ok"])
        rel = self.s.release_reservation(1)
        self.assertTrue(rel["ok"])
        self.assertEqual(rel["reservation"]["status"], "released")
        self.assertEqual(sum(b["reserved"] for b in self.s.list_stock_batches(1002)), 70.0)
        self.assertFalse(self.s.release_reservation(1)["ok"])

    def test_expired_batch_excluded_from_allocation_and_stock_availability(self):
        inv = next(i for i in self.s.list_inventory() if i["product_id"] == 1002 and i["warehouse"].startswith("Central"))
        self.s.add_stock_batch({"inventory_id": inv["id"], "qty": 15, "lot_code": "CEM-EXP", "expiry_date": "2020-01-01"})
        plan = engines.allocate_batches(self.s.list_stock_batches(1002), 140, "fefo")
        self.assertEqual(plan["allocated"], 140)
        self.assertTrue(any(e["lot_code"] == "CEM-EXP" and e["reason"] == "expired" for e in plan["excluded"]))
        # available stock drops because expired batch qty is not sellable: 140 on_hand - 20 reserved = 120; expired 15 → 120-? 
        # on_hand is still 140 (batch split,) so sellable = min(120, 140-15=125) = 120 → qty 121 now ineligible
        fo = self.s.fulfilment_options(1002, 121, channel_id=2)
        stock = [o for o in fo["options"] if o["source"] == "stock"]
        self.assertTrue(all(not o["eligible"] for o in stock))

    def test_recall_propagates_to_batches_and_fulfilment(self):
        rc = self.s.issue_recall({"product_id": 1002, "lot_code": "CEM-2601-A", "reason": "Moisture ingress risk", "severity": "critical"})
        self.assertEqual(len(rc["affected_batches"]), 1)
        batches = {b["lot_code"]: b for b in self.s.list_stock_batches(1002)}
        self.assertEqual(batches["CEM-2601-A"]["status"], "recalled")
        self.assertEqual(batches["CEM-2601-B"]["status"], "available")
        # lot A no longer allocatable
        al = self.s.allocate_stock({"product_id": 1002, "qty": 80, "strategy": "fefo"})
        self.assertFalse(al["ok"])   # only lot B (70) remains eligible
        # returns of a recalled product are forced to quarantine regardless of ground
        r = self.s.create_return({"product_id": 1002, "qty": 1, "condition": "new", "ground": "change_of_mind", "unit_price": 6.2})
        self.assertEqual(r["assessment"]["action"], "quarantine")
        self.assertIn("recall", (r["assessment"]["note"] or "").lower())
        closed = self.s.close_recall(rc["recall"]["id"])
        self.assertEqual(closed["recall"]["status"], "closed")
        self.assertFalse(self.s.close_recall(rc["recall"]["id"])["ok"])
        with self.assertRaises(ServiceError):
            self.s.issue_recall({"product_id": 1002, "reason": ""})

    def test_recall_blocks_stock_option_when_all_batches_recalled(self):
        self.s.issue_recall({"product_id": 1002, "reason": "Whole product recall"})
        fo = self.s.fulfilment_options(1002, 1, channel_id=2)
        stock = [o for o in fo["options"] if o["source"] == "stock"]
        self.assertTrue(all(not o["eligible"] for o in stock))


class LifecycleIntegrityTests(Base):
    def _batch_a(self):
        return next(b for b in self.s.list_stock_batches(1002) if b["lot_code"] == "CEM-2601-A")

    def test_recall_releases_reservations_without_phantom_reserved_quantity(self):
        self.assertTrue(self.s.allocate_stock({"product_id": 1002, "qty": 10, "strategy": "fefo"})["ok"])
        batch = self._batch_a()
        self.assertEqual(batch["reserved"], 10)
        recall = self.s.issue_recall({"product_id": 1002, "lot_code": batch["lot_code"], "reason": "fixture review"})
        blocked = self._batch_a()
        self.assertEqual(blocked["status"], "recalled")
        self.assertEqual(blocked["reserved"], 0)
        self.assertEqual(blocked["eligible_qty"], 0)
        reservation = dict(self.s.conn.execute("SELECT * FROM reservations WHERE batch_id=?", (batch["id"],)).fetchone())
        self.assertEqual(reservation["status"], "released")
        self.assertFalse(self.s.release_reservation(reservation["id"])["ok"])
        self.s.close_recall(recall["recall"]["id"])
        self.assertEqual(self._batch_a()["eligible_qty"], 0)

    def test_new_lot_in_open_recall_is_blocked_on_registration(self):
        batch = self._batch_a()
        recall = self.s.issue_recall({"product_id": 1002, "lot_code": batch["lot_code"], "reason": "fixture review"})
        registered = self.s.add_stock_batch({"inventory_id": batch["inventory_id"], "lot_code": batch["lot_code"], "qty": 2})["batch"]
        self.assertEqual(registered["status"], "recalled")
        self.assertEqual(registered["recall_id"], recall["recall"]["id"])
        other = self.s.add_stock_batch({"inventory_id": batch["inventory_id"], "lot_code": "UNRELATED", "qty": 3})["batch"]
        self.assertEqual(other["status"], "available")
        self.s.issue_recall({"product_id": 1002, "reason": "whole product fixture"})
        later = self.s.add_stock_batch({"inventory_id": batch["inventory_id"], "lot_code": "AFTER-RECALL", "qty": 4})["batch"]
        self.assertEqual(later["status"], "recalled")
        self.assertFalse(self.s.allocate_stock({"product_id": 1002, "qty": 1})["ok"])

    def test_invalid_quantities_and_dates_rejected_without_writes(self):
        api = Api(self.s)
        before = len(self.s.list_stock_batches())
        inventory = self._batch_a()["inventory_id"]
        for fields in ({"qty": "NaN"}, {"qty": "Infinity"}, {"qty": True}, {"expiry_date": "not-a-date"},
                       {"mfg_date": "2030-02-30"}, {"mfg_date": "2030-03-01", "expiry_date": "2030-02-28"}):
            with self.subTest(fields=fields):
                status, _ = api.handle("POST", "/api/stock-batches", {}, {"inventory_id": inventory, "qty": 1, **fields})
                self.assertEqual(status, 422)
        self.assertEqual(len(self.s.list_stock_batches()), before)
        for qty in ("NaN", "Infinity", True, -1):
            status, _ = api.handle("POST", "/api/inventory/allocate", {}, {"product_id": 1002, "qty": qty})
            self.assertEqual(status, 422)
        self.assertEqual(sum(b["reserved"] for b in self.s.list_stock_batches(1002)), 0)

    def test_invalid_legacy_expiry_and_open_recall_are_not_sellable(self):
        batch = self._batch_a()
        self.s.conn.execute("UPDATE stock_batches SET expiry_date='invalid' WHERE id=?", (batch["id"],))
        self.s.conn.commit()
        self.assertEqual(self._batch_a()["blocked_reason"], "invalid expiry date")
        self.assertFalse(self.s.allocate_stock({"product_id": 1002, "qty": 71})["ok"])
        self.s.issue_recall({"product_id": 1002, "reason": "legacy fixture"})
        # Simulate a pre-fix row with inconsistent label; active recall remains authoritative.
        self.s.conn.execute("UPDATE stock_batches SET status='available', recall_id=NULL, expiry_date='2030-01-01'")
        self.s.conn.commit()
        self.assertTrue(all(b["eligible_qty"] == 0 and b["blocked_reason"] == "recalled" for b in self.s.list_stock_batches(1002)))
        self.assertFalse(self.s.allocate_stock({"product_id": 1002, "qty": 1})["ok"])
        stock = [o for o in self.s.fulfilment_options(1002, 1, channel_id=2)["options"] if o["source"] == "stock"]
        self.assertTrue(stock and all(not o["eligible"] for o in stock))

    def test_recall_and_reservation_status_changes_rollback_together(self):
        import sqlite3
        self.assertTrue(self.s.allocate_stock({"product_id": 1002, "qty": 10})["ok"])
        self.s.conn.execute("""CREATE TRIGGER fixture_abort_recall BEFORE UPDATE OF status ON stock_batches
            WHEN NEW.status='recalled' BEGIN SELECT RAISE(ABORT, 'fixture'); END""")
        self.s.conn.commit()
        with self.assertRaises(sqlite3.IntegrityError):
            self.s.issue_recall({"product_id": 1002, "lot_code": "CEM-2601-A", "reason": "fixture review"})
        self.assertEqual(self.s.list_recalls(), [])
        self.assertEqual(self._batch_a()["reserved"], 10)
        self.assertEqual(self.s.conn.execute("SELECT status FROM reservations").fetchone()[0], "reserved")

    def test_concurrent_matching_lot_registration_and_recall_serialize(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "fixture.db")
            a, b = SupplyChainService(path, reset=True), SupplyChainService(path)
            try:
                inv_id = a.list_stock_batches(1002)[0]["inventory_id"]
                gate = threading.Barrier(2)
                problems = []
                def worker(fn):
                    try:
                        gate.wait(timeout=5)
                        fn()
                    except Exception as exc:
                        problems.append(exc)
                t1 = threading.Thread(target=worker, args=(lambda: a.add_stock_batch({"inventory_id": inv_id, "lot_code": "CEM-2601-A", "qty": 2}),))
                t2 = threading.Thread(target=worker, args=(lambda: b.issue_recall({"product_id": 1002, "lot_code": "CEM-2601-A", "reason": "fixture review"}),))
                t1.start(); t2.start(); t1.join(10); t2.join(10)
                self.assertFalse(t1.is_alive() or t2.is_alive())
                self.assertEqual(problems, [])
                lots = [x for x in a.list_stock_batches(1002) if x["lot_code"] == "CEM-2601-A"]
                self.assertEqual(len(lots), 2)
                self.assertTrue(all(x["status"] == "recalled" and x["eligible_qty"] == 0 for x in lots))
            finally:
                a.close(); b.close()


class ConcurrentRefundTests(unittest.TestCase):
    """ASC-F013: cumulative refund invariant holds when two requests with DIFFERENT idempotency keys race."""

    def test_concurrent_refunds_never_exceed_transaction_value(self):
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            a = SupplyChainService(path, reset=True)
            b = SupplyChainService(path)
            so = a.create_sales_order({"channel_id": 2, "customer_name": "Race Buyer", "items": [{"product_id": 2002, "qty": 4}]})
            item_id = so["items"][0]["id"]      # line total 4 × 12.50 = 50.00
            results, errors = [], []
            barrier = threading.Barrier(2)

            def worker(svc, key):
                try:
                    barrier.wait(timeout=5)
                    results.append(svc.create_return({"sales_order_item_id": item_id, "qty": 2, "condition": "new",
                                                      "ground": "change_of_mind", "idempotency_key": key}))
                except Exception as exc:  # pragma: no cover
                    errors.append(exc)

            t1 = threading.Thread(target=worker, args=(a, "race-A"))
            t2 = threading.Thread(target=worker, args=(b, "race-B"))
            t1.start(); t2.start(); t1.join(10); t2.join(10)
            self.assertEqual(errors, [])
            self.assertEqual(len(results), 2)
            total_refunded = sum(float(r["refund"]) for r in results)
            self.assertLessEqual(total_refunded, 50.0 + 1e-6)
            self.assertAlmostEqual(total_refunded, 50.0)
            rets = a.list_returns()
            self.assertEqual(len([r for r in rets if r["sales_order_item_id"] == item_id]), 2)
            self.assertEqual(len({r["code"] for r in rets if r["sales_order_item_id"] == item_id}), 2)
            a.close(); b.close()
        finally:
            if os.path.exists(path):
                os.unlink(path)


class LifecycleApiTests(unittest.TestCase):
    def setUp(self):
        self.svc = SupplyChainService(":memory:")
        self.api = Api(self.svc)

    def tearDown(self):
        self.svc.close()

    def test_endpoints(self):
        for path in ("/api/jurisdictions", "/api/products/1002/lifecycle", "/api/stock-batches", "/api/recalls"):
            status, payload = self.api.handle("GET", path)
            self.assertEqual(status, 200, path)
            self.assertTrue(payload["ok"], path)
        status, payload = self.api.handle("POST", "/api/inventory/allocate", {}, {"product_id": 1002, "qty": 70, "strategy": "fefo"})
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        status, payload = self.api.handle("POST", "/api/recalls", {}, {"product_id": 1002, "reason": "API recall"})
        self.assertEqual(status, 201)
        self.assertTrue(payload["ok"])
        status, payload = self.api.handle("POST", "/api/stock-batches", {}, {"inventory_id": 2, "qty": 5, "expiry_date": "2030-01-01"})
        self.assertEqual(status, 201)


if __name__ == "__main__":
    unittest.main()
