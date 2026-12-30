"""WP-004 dispatch and return invariants using the seeded local service only."""
import json
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ascm.api import Api
from ascm.service import ServiceError, SupplyChainService


def sale(s, pid, qty, channel=1, price=5):
    return s.create_sales_order({"channel_id": channel, "customer_name": "Fixture",
        "items": [{"product_id": pid, "qty": qty, "unit_price": price}]})


def choose(s, order, source="stock"):
    return s.fulfil_sales_order(order["id"], {"choices": {str(order["items"][0]["id"]): source}})


def stock(s, pid):
    return [o for o in s.fulfilment_options(pid, 1, 1)["options"] if o["source"] == "stock"]


def qty(s, pid):
    return s.conn.execute("SELECT SUM(on_hand) FROM inventory WHERE product_id=?", (pid,)).fetchone()[0]


def race(fn):
    gate = threading.Barrier(2)
    def invoke(i):
        gate.wait(timeout=8)
        return fn(i)
    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(invoke, range(2), timeout=20))


class DispatchTests(unittest.TestCase):
    def setUp(self):
        self.s = SupplyChainService()
        self.addCleanup(self.s.close)

    def lots(self):
        return {b["lot_code"]: (b["qty"], b["reserved"]) for b in self.s.list_stock_batches(1002)}

    def test_recalled_lot_skipped_and_sale_consumes_only_remaining_lot(self):
        s = self.s
        s.issue_recall({"product_id": 1002, "lot_code": "CEM-2601-A", "reason": "fixture"})
        self.assertEqual(stock(s, 1002)[0]["detail"]["stock_available"], 70)
        out = choose(s, sale(s, 1002, 60))
        self.assertTrue(out["ok"])
        self.assertEqual(stock(s, 1002)[0]["detail"]["stock_available"], 10)
        self.assertFalse(s.allocate_stock({"product_id": 1002, "qty": 20})["ok"])
        self.assertEqual(self.lots(), {"CEM-2601-A": (70, 0), "CEM-2601-B": (10, 0)})
        self.assertEqual(out["items"][0]["option"]["detail"]["lot_allocations"][0]["lot_code"], "CEM-2601-B")

    def test_split_fefo_dispatch_preserves_holds_and_has_audit_trace(self):
        s = self.s
        s.allocate_stock({"product_id": 1002, "qty": 15})
        order = sale(s, 1002, 75, channel=2)
        res = choose(s, order)
        self.assertEqual(res["items"][0]["status"], "scheduled")
        self.assertEqual(self.lots(), {"CEM-2601-A": (15, 15), "CEM-2601-B": (50, 0)})
        detail = res["items"][0]["option"]["detail"]
        self.assertEqual([x["qty"] for x in detail["lot_allocations"]], [55,20])
        movement = s.conn.execute("SELECT qty, reference FROM stock_movements WHERE id=?",
                                  (detail["stock_movement_id"],)).fetchone()
        self.assertEqual(tuple(movement), (75,order["code"]))
        audit = s.conn.execute("SELECT detail FROM audit_log WHERE action='stock.dispatch' AND entity_id=?",
                               (order["items"][0]["id"],)).fetchone()
        self.assertEqual(json.loads(audit[0])["lot_allocations"], detail["lot_allocations"])
        self.assertFalse(choose(s, order)["ok"])
        self.assertEqual(qty(s,1002), 65)

    def test_warehouse_hold_caps_new_reservations(self):
        s = self.s
        self.assertEqual(stock(s,1002)[0]["detail"]["stock_available"],120)
        self.assertFalse(s.allocate_stock({"product_id":1002,"qty":140})["ok"])
        self.assertTrue(s.allocate_stock({"product_id":1002,"qty":120})["ok"])
        self.assertFalse(s.allocate_stock({"product_id":1002,"qty":1})["ok"])
        self.assertFalse(stock(s,1002)[0]["eligible"])
        self.assertTrue(s.release_reservation(1)["ok"])
        self.assertEqual(stock(s,1002)[0]["detail"]["stock_available"],70)

    def test_selected_store_and_no_silent_warehouse_substitution(self):
        s = self.s
        bolton = next(o for o in stock(s,1004) if "Bolton" in o["provider"])
        bid = bolton["detail"]["inventory_id"]
        so = sale(s,1004,5)
        self.assertTrue(choose(s,so,bolton["id"])["ok"])
        row = s.conn.execute("SELECT inventory_id FROM stock_movements WHERE reference=?", (so["code"],)).fetchone()
        self.assertEqual(row[0],bid)
        another = sale(s,1004,5)
        s.conn.execute("UPDATE inventory SET on_hand=0 WHERE id=?",(bid,))
        s.conn.commit()
        left = qty(s,1004)
        self.assertGreaterEqual(left,5)
        self.assertFalse(choose(s,another,bolton["id"])["ok"])
        self.assertEqual(qty(s,1004),left)

    def test_recall_without_batches_suppresses_all_offers_and_auto_selection(self):
        s = self.s
        self.assertFalse(s.list_stock_batches(2001))
        order = sale(s,2001,1)
        s.issue_recall({"product_id":2001,"reason":"fixture"})
        options = s.fulfilment_options(2001,1,1)
        self.assertTrue(options["options"])
        self.assertIsNone(options["recommended"])
        self.assertEqual(options["eligible_count"],0)
        self.assertFalse(s.fulfil_sales_order(order["id"])["ok"])
        self.assertEqual(qty(s,2001),6)

    def test_untraceable_warehouse_held_during_lot_recall(self):
        self.s.issue_recall({"product_id":2001,"lot_code":"fixture","reason":"test"})
        self.assertFalse(stock(self.s,2001)[0]["eligible"])

    def test_expired_lot_ignored_at_dispatch(self):
        s = self.s
        s.conn.execute("UPDATE stock_batches SET expiry_date='2020-01-01' WHERE lot_code='CEM-2601-A'")
        s.conn.commit()
        self.assertTrue(choose(s,sale(s,1002,3.25))["ok"])
        self.assertEqual(self.lots()["CEM-2601-B"],(66.75,0))
        self.assertEqual(self.lots()["CEM-2601-A"],(70,0))

    def test_recall_between_quote_and_write_cancels_dispatch(self):
        s = self.s
        so = sale(s,1002,2)
        quote = stock(s,1002)[0]
        s.issue_recall({"product_id":1002,"reason":"fixture"})
        with self.assertRaises(ServiceError) as err:
            s._execute_fulfilment(so,so["items"][0],s._product(1002),s._channel(1),quote)
        self.assertEqual(err.exception.status,409)
        self.assertEqual(qty(s,1002),140)
        self.assertFalse(s.conn.in_transaction)

    def test_late_audit_failure_rolls_back_lots_shipment_movement_and_line(self):
        s = self.s
        order = sale(s,1002,80,channel=2)
        def snapshot():
            return [list(map(tuple,s.conn.execute("SELECT * FROM "+table+" ORDER BY id")))
                    for table in ("inventory","stock_batches","shipments","stock_movements",
                                  "sales_order_items","sales_orders","audit_log")]
        before = snapshot()
        s.conn.execute("""CREATE TRIGGER fixture_abort BEFORE INSERT ON audit_log
                       WHEN NEW.action='stock.dispatch' BEGIN SELECT RAISE(ABORT, 'fixture'); END""")
        s.conn.commit()
        with self.assertRaises(sqlite3.IntegrityError):
            choose(s,order)
        self.assertEqual(before,snapshot())
        self.assertFalse(s.conn.in_transaction)

    def test_subprecision_request_does_not_create_zero_reservations(self):
        s = self.s
        self.assertFalse(s.allocate_stock({"product_id":1002,"qty":0.00001})["ok"])
        self.assertEqual(s.conn.execute("SELECT count(*) FROM reservations").fetchone()[0],0)

    def test_partial_excess_rejected_as_a_whole_and_replay_is_stable(self):
        s = self.s
        api = Api(s)
        order = sale(s,2002,4,price=12.5)
        choose(s,order)
        data = {"sales_order_item_id":order["items"][0]["id"],"qty":3,
                "condition":"new","ground":"change_of_mind"}
        self.assertEqual(s.create_return(data)["refund"],37.5)
        code, res = api.handle("POST","/api/returns",{},dict(data,qty=2,idempotency_key="over"))
        self.assertEqual(code,409)
        self.assertEqual(res["return"]["status"],"rejected")
        self.assertFalse(s.approve_return(res["return"]["id"])["ok"])
        code, replay = api.handle("POST","/api/returns",{},dict(data,qty=2,idempotency_key="over"))
        self.assertEqual(code,409)
        self.assertTrue(replay["idempotent_replay"])
        self.assertEqual(replay["return"]["id"],res["return"]["id"])
        self.assertEqual(qty(s,2002),39)
        self.assertEqual(s.create_return(dict(data,qty=1))["refund"],12.5)
        self.assertEqual(qty(s,2002),40)

    def test_pending_approval_holds_units_until_rejected(self):
        s = self.s
        order = sale(s,2001,3,price=130)
        choose(s,order)
        data = {"sales_order_item_id":order["items"][0]["id"],"qty":3,
                "condition":"new","ground":"change_of_mind"}
        pending = s.create_return(data)
        self.assertTrue(pending["requires_approval"])
        self.assertFalse(s.create_return(dict(data,qty=1))["ok"])
        self.assertTrue(s.reject_return(pending["return"]["id"])["ok"])
        self.assertEqual(s.create_return(dict(data,qty=1))["refund"],130)
        self.assertEqual(qty(s,2001),4)


class TwoConnectionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.pair = [SupplyChainService(os.path.join(folder.name,"fixture.db")) for _ in range(2)]
        for svc in self.pair:
            self.addCleanup(svc.close)

    def test_concurrent_full_line_returns_do_not_create_extra_inventory(self):
        a = self.pair[0]
        order = sale(a,2002,4,price=12.5)
        self.assertTrue(choose(a,order)["ok"])
        self.assertEqual(qty(a,2002),36)
        def request(i):
            return self.pair[i].create_return({"sales_order_item_id":order["items"][0]["id"],
                    "qty":4,"condition":"new","ground":"change_of_mind","idempotency_key":f"item-{i}"})
        results = race(request)
        self.assertEqual(sum(r["refund"] for r in results),50)
        self.assertEqual(qty(a,2002),40)
        self.assertEqual(sorted(r["return"]["status"] for r in results),["processed","rejected"])
        self.assertEqual(a.conn.execute("SELECT count(*) FROM audit_log WHERE action='return.quantity_rejected'").fetchone()[0],1)

    def test_concurrent_dispatch_of_same_line_has_one_movement(self):
        a = self.pair[0]
        order = sale(a,1002,8,channel=2)
        before = len(a.list_shipments())
        quote = stock(a,1002)[0]
        def submit(i):
            s = self.pair[i]
            try:
                return s._execute_fulfilment(order,order["items"][0],s._product(1002),s._channel(2),quote)["ok"]
            except ServiceError as exc:
                self.assertEqual(exc.status,409)
                return False
        self.assertEqual(sorted(race(submit)),[False,True])
        self.assertEqual(qty(a,1002),132)
        self.assertEqual(len(a.list_shipments()),before+1)
        self.assertEqual(a.conn.execute("SELECT count(*) FROM stock_movements WHERE reference=?",(order["code"],)).fetchone()[0],1)

    def test_distinct_lines_cannot_both_consume_one_remaining_lot(self):
        a = self.pair[0]
        a.issue_recall({"product_id":1002,"lot_code":"CEM-2601-A","reason":"fixture"})
        orders = [sale(a,1002,50) for _ in range(2)]
        def submit(i):
            try:
                return choose(self.pair[i],orders[i])["ok"]
            except ServiceError as exc:
                self.assertEqual(exc.status,409)
                return False
        self.assertEqual(sorted(race(submit)),[False,True])
        self.assertEqual(qty(a,1002),90)
        self.assertEqual(stock(a,1002)[0]["detail"]["stock_available"],20)
