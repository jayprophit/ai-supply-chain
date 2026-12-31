"""All-commerce layer: channels, marketplaces (Amazon/eBay/Etsy-style), dropship,
digital delivery, food cold-chain, labour/services and delivery services.

Implemented as a mixin for SupplyChainService so it can reuse lookups, events,
audit, shipments, approvals and the candidate set.
"""
from __future__ import annotations

import json
import math
from datetime import date, timedelta

from . import engines
from .db import execute, insert, q, q1
from .errors import ServiceError
from .geo import haversine_km

# Marketplace connector accounts are represented as suppliers so purchase orders
# can reference them. They have no rows in the `offers` table.
CONNECTOR_MAP = {"Amazon (FBA)": 21, "Amazon Fresh": 22, "eBay": 23, "Etsy": 24}

BATCH_ROWS = """SELECT sb.*, EXISTS(SELECT 1 FROM recalls r WHERE r.product_id=sb.product_id
    AND r.status='open' AND (r.lot_code IS NULL OR r.lot_code=sb.lot_code)) AS active_recall
    FROM stock_batches sb"""

SHIPMENT_MODE_KEYS = ("Van", "Pallet freight", "Artic freight", "Sea freight", "Air freight")


class CommerceMixin:
    # ------------------------------------------------------------------ #
    # Small helpers
    # ------------------------------------------------------------------ #
    def _parse_worker(self, w):
        row = dict(w)
        row["skills"] = engines.jloads(row.get("skills"), [])
        row["certifications"] = engines.jloads(row.get("certifications"), [])
        return row

    def _channel(self, channel_id):
        if channel_id in (None, "", 0, "0"):
            return None
        return q1(self.conn, "SELECT * FROM channels WHERE id=?", (int(channel_id),))

    def _connector_supplier(self, marketplace):
        sid = CONNECTOR_MAP.get(marketplace)
        row = q1(self.conn, "SELECT * FROM suppliers WHERE id=?", (sid,)) if sid else None
        if row:
            return row
        return {"id": sid, "name": marketplace, "category": "Marketplace connector", "city": "Online",
                "region": "", "country": "UK", "lat": None, "lon": None, "rating": 4.5, "on_time_rate": 0.94,
                "quality_score": 0.9, "risk_score": 0.08, "preferred": 0, "banned": 0, "lead_time_days": 1,
                "delivery": 1, "pickup": 0, "certifications": [], "sustainability": 0.42,
                "monthly_capacity_units": 0, "contact": None, "since": None}

    def _extra_candidate_base(self, product, offer, supplier_full, source, source_id, source_name,
                              lat, lon, qty, required_by, excluded_reason=None, meta=None):
        pub = self._public_supplier(supplier_full)
        pub["rating"] = float(supplier_full.get("rating") or 4.3)
        landed = engines.landed_cost(offer, supplier_full, qty, required_by)
        distance = round(haversine_km(supplier_full.get("lat"), supplier_full.get("lon"), lat, lon), 1) \
            if supplier_full.get("lat") is not None else 30.0
        return {
            "offer_id": None, "offer": offer, "supplier": pub, "product": product,
            "supplier_id": supplier_full.get("id"), "product_id": product["id"],
            "match_level": "EXACT", "distance_km": distance, "eta_days": landed["eta_days"],
            "quality_score": float(offer.get("quality_score") or 0.9), "landed": landed,
            "feasible": excluded_reason is None, "excluded_reason": excluded_reason,
            "source": source, "source_id": source_id, "source_name": source_name, "meta": meta or {},
        }

    # ------------------------------------------------------------------ #
    # Extra candidate sources (marketplace, workers, delivery services)
    # ------------------------------------------------------------------ #
    def _extra_candidates(self, product, qty, required_by, lat, lon, today):
        p = product
        ct = p.get("commerce_type") or "materials"
        extras = []
        if p.get("marketplace_ok"):
            for m in q(self.conn, "SELECT * FROM marketplace_offers WHERE product_id=? AND active=1 ORDER BY price", (p["id"],)):
                sup = self._connector_supplier(m["marketplace"])
                sup = dict(sup)
                rating = float(m.get("rating") or 4.4)
                sup.update({
                    "rating": rating,
                    "on_time_rate": 0.97 if int(m.get("delivery_days") or 0) <= 1 else 0.88,
                    "quality_score": min(1.0, rating / 5.0),
                    "risk_score": round(max(0.04, (5.0 - rating) * 0.06), 2),
                    "preferred": 0, "sustainability": 0.42,
                    "lead_time_days": int(m.get("delivery_days") or 0),
                })
                offer = {
                    "id": None, "supplier_id": sup.get("id"), "product_id": p["id"],
                    "unit_price": float(m["price"]), "stock_qty": int(m["stock_qty"]), "min_order_qty": 1,
                    "lead_time_days": int(m.get("delivery_days") or 0), "delivery_cost": float(m.get("shipping_cost") or 0),
                    "delivery_days": 0, "tax_rate": 0.0, "duty_rate": 0.0, "insurance_rate": 0.0,
                    "handling_fee": 0.0, "discount_pct": 0.0, "discount_min_qty": 0,
                    "quality_score": min(1.0, rating / 5.0), "delivery_available": 1, "valid_until": None,
                    "cold_chain": int(m.get("cold_chain") or 0),
                }
                reason = None
                shelf = p.get("shelf_life_days")
                if p.get("cold_chain") and not m.get("cold_chain"):
                    reason = "Cold-chain capability required"
                elif shelf is not None and int(m.get("delivery_days") or 0) > max(0, int(shelf) - 1):
                    reason = f"Shelf life ({int(shelf)}d) too short for a {int(m.get('delivery_days') or 0)}d delivery"
                elif int(m["stock_qty"]) < qty:
                    reason = f"Insufficient marketplace stock ({int(m['stock_qty'])} available)"
                cand = self._extra_candidate_base(p, offer, sup, "marketplace", m["id"], m["marketplace"],
                                                  lat, lon, qty, required_by, reason, meta=dict(m))
                extras.append(cand)

        if ct == "labour":
            skill = p.get("service_skill")
            req_certs = p.get("required_certs") or []
            for w in q(self.conn, "SELECT * FROM workers"):
                wk = self._parse_worker(w)
                if skill and skill not in wk["skills"]:
                    continue
                rating = float(wk.get("rating") or 4.5)
                distance = round(haversine_km(wk["lat"], wk["lon"], lat, lon), 1)
                travel = round(0.45 * distance * 2, 2)
                sup = {
                    "id": None, "name": wk["name"], "category": wk["trade"], "city": wk["city"],
                    "region": "", "rating": rating, "on_time_rate": float(wk.get("on_time_rate") or 0.93),
                    "quality_score": min(1.0, rating / 5.0),
                    "risk_score": round(max(0.04, (5.0 - rating) * 0.06), 2),
                    "preferred": 0, "banned": 0, "sustainability": 0.55, "lead_time_days": 1,
                    "delivery": 1, "pickup": 0, "lat": wk["lat"], "lon": wk["lon"],
                    "monthly_capacity_units": int(30 * float(wk.get("radius_km") or 40) / 40),
                }
                offer = {
                    "id": None, "supplier_id": None, "product_id": p["id"],
                    "unit_price": float(wk["day_rate"]), "stock_qty": 60, "min_order_qty": 1,
                    "lead_time_days": 1, "delivery_cost": travel, "delivery_days": 0,
                    "tax_rate": 0.2, "duty_rate": 0.0, "insurance_rate": 0.0, "handling_fee": 0.0,
                    "discount_pct": 0.0, "discount_min_qty": 0, "quality_score": min(1.0, rating / 5.0),
                    "delivery_available": 1, "valid_until": None, "cold_chain": 0,
                }
                missing = [c for c in req_certs if c not in wk["certifications"]]
                reason = None
                if not wk["available"]:
                    reason = "Worker currently booked"
                elif missing:
                    reason = "Missing certification: " + ", ".join(missing)
                cand = self._extra_candidate_base(p, offer, sup, "worker", wk["id"], wk["name"], lat, lon,
                                                  qty, required_by, reason, meta=wk)
                cand["supplier"]["id"] = None
                extras.append(cand)

        if ct == "transport":
            spec = engines.jloads(p.get("spec"), {})
            dtype = spec.get("delivery_type")
            for ds in q(self.conn, "SELECT * FROM delivery_services WHERE available=1"):
                if dtype and ds["service_type"] != dtype:
                    continue
                if p.get("cold_chain") and not ds.get("cold_chain"):
                    continue
                distance = 15.0
                unit_cost = round(float(ds["base_cost"]) + float(ds["per_km"]) * distance, 2)
                sup = {
                    "id": None, "name": ds["carrier"], "category": "Delivery service", "city": "Local",
                    "region": "", "rating": 4.5, "on_time_rate": 0.94, "quality_score": 0.9,
                    "risk_score": 0.08, "preferred": 1, "banned": 0, "sustainability": 0.55,
                    "lead_time_days": int(ds["speed_days"]), "delivery": 1, "pickup": 0, "lat": None, "lon": None,
                }
                offer = {
                    "id": None, "supplier_id": None, "product_id": p["id"], "unit_price": unit_cost,
                    "stock_qty": 999, "min_order_qty": 1, "lead_time_days": int(ds["speed_days"]),
                    "delivery_cost": 0.0, "delivery_days": 0, "tax_rate": 0.2, "duty_rate": 0.0,
                    "insurance_rate": 0.0, "handling_fee": 0.0, "discount_pct": 0.0, "discount_min_qty": 0,
                    "quality_score": 0.9, "delivery_available": 1, "valid_until": None, "cold_chain": int(ds.get("cold_chain") or 0),
                }
                cand = self._extra_candidate_base(p, offer, sup, "delivery", ds["id"], ds["name"], lat, lon,
                                                  qty, required_by, None, meta=dict(ds))
                extras.append(cand)
        return extras

    # ------------------------------------------------------------------ #
    # Reference data endpoints
    # ------------------------------------------------------------------ #
    def list_channels(self):
        return q(self.conn, "SELECT * FROM channels ORDER BY id")

    def list_marketplace_offers(self, product_id=None):
        sql = ("SELECT m.*, p.name AS product_name, p.unit, p.commerce_type, p.cold_chain AS product_cold_chain "
               "FROM marketplace_offers m JOIN products p ON p.id = m.product_id")
        if product_id:
            return q(self.conn, sql + " WHERE m.product_id=? AND m.active=1 ORDER BY m.delivery_days, m.price", (int(product_id),))
        return q(self.conn, sql + " ORDER BY m.product_id, m.price")

    def list_workers(self):
        rows = [self._parse_worker(r) for r in q(self.conn, "SELECT * FROM workers ORDER BY available DESC, rating DESC, name")]
        return rows

    def list_delivery_services(self):
        return q(self.conn, "SELECT * FROM delivery_services ORDER BY service_type, base_cost")

    def list_labour_bookings(self):
        return q(self.conn, """
            SELECT b.*, w.name AS worker_name, w.trade, w.city FROM labour_bookings b
            JOIN workers w ON w.id = b.worker_id ORDER BY b.created_at DESC, b.id DESC""")

    def list_market_signals(self):
        return q(self.conn, """
            SELECT m.*, p.name AS product_name, p.unit, p.commerce_type
            FROM market_signals m JOIN products p ON p.id = m.product_id
            ORDER BY m.product_id""")

    def price_advice(self, product_id, qty=1.0, required_by=None, channel_id=None, lat=None, lon=None):
        """Combine market signals with live sourcing facts into a buying-advice brief."""
        product = self._product(int(product_id))
        if not product:
            raise ServiceError("Unknown product", 404)
        try:
            qty = float(qty if qty not in (None, "") else 1)
        except (TypeError, ValueError):
            raise ServiceError("qty must be numeric", 422)
        if qty <= 0:
            raise ServiceError("qty must be greater than zero", 422)
        signal = q1(self.conn, "SELECT * FROM market_signals WHERE product_id=?", (product["id"],)) or {}
        today = engines.today_date()
        due = engines.parse_date(required_by)
        days_avail = (due - today).days if due else None
        # nearest volume price break (within reach of the requested quantity)
        bulk = None
        for o in q(self.conn, """
                SELECT o.*, s.name AS supplier_name FROM offers o JOIN suppliers s ON s.id = o.supplier_id
                WHERE o.product_id=? AND s.banned=0 AND o.discount_min_qty>0
                  AND o.discount_min_qty>? AND o.discount_min_qty*0.65<=?
                ORDER BY o.discount_pct DESC""", (product["id"], qty, qty)):
            bulk = {"supplier": o["supplier_name"], "discount_pct": float(o["discount_pct"] or 0),
                    "min_qty": float(o["discount_min_qty"] or 0), "offer_id": o["id"]}
            break
        lat = float(lat) if lat not in (None, "") else 53.4808
        lon = float(lon) if lon not in (None, "") else -2.2426
        min_q = float(self.policies().get("default_min_quality", 0.8))
        cands = self._candidate_set(product, qty, required_by, lat, lon, min_q, allow_substitutes=True)
        feasible = [c for c in cands if not c.get("excluded_reason")]
        own = [c for c in feasible if c["product_id"] == product["id"]]
        other = [c for c in feasible if c["product_id"] != product["id"]
                 and c.get("match_level") in ("COMPATIBLE", "APPROVED_SUBSTITUTE")
                 and c.get("source") == "supplier"]
        alt = None
        local = None
        if own:
            best_own = min(own, key=lambda c: c["landed"]["total"])
            if other and best_own["landed"]["total"] > 0:
                best_alt = min(other, key=lambda c: c["landed"]["total"])
                saving = 1.0 - best_alt["landed"]["total"] / best_own["landed"]["total"]
                if saving >= 0.015:
                    alt = {"name": best_alt["product"]["name"], "supplier": best_alt["supplier"]["name"],
                           "saving_pct": round(saving, 3), "total": best_alt["landed"]["total"]}
            near = [c for c in own if float(c.get("distance_km") or 999) <= 25]
            if near and float(best_own.get("distance_km") or 0) > 40:
                nb = min(near, key=lambda c: c["landed"]["total"])
                premium = (nb["landed"]["total"] / best_own["landed"]["total"]) - 1 if best_own["landed"]["total"] else 1
                if premium <= 0.04:
                    local = {"supplier": nb["supplier"]["name"], "distance_km": nb["distance_km"],
                             "premium_pct": round(max(0.0, premium), 3)}
        contract = self._contract_for(product["id"], qty)
        contract_arg = None
        if contract:
            contract_arg = {"code": contract["code"], "unit_price": float(contract["unit_price"]),
                            "remaining": contract["remaining"], "end_date": contract["end_date"],
                            "supplier": contract.get("supplier_name")}
        out = engines.price_advice(product, signal, days_avail, qty, bulk=bulk, alt=alt, local=local,
                                   contract=contract_arg)
        out["product_id"] = product["id"]
        out["product_name"] = product["name"]
        out["unit"] = product["unit"]
        out["commerce_type"] = product.get("commerce_type") or "materials"
        out["query"] = {"qty": qty, "required_by": required_by, "channel_id": channel_id, "lat": lat, "lon": lon}
        out["signal_note"] = signal.get("note")
        out["price_index"] = float(signal.get("price_index") or 100)
        out["generated_at"] = engines.now_iso()
        return out

    _INTERVAL_DAYS = {"weekly": 7, "fortnightly": 14, "monthly": 30, "quarterly": 90}

    def list_rental_agreements(self):
        return q(self.conn, """
            SELECT r.*, p.name AS product_name, p.unit, p.spec AS product_spec, s.name AS supplier_name
            FROM rental_agreements r JOIN products p ON p.id = r.product_id
            LEFT JOIN suppliers s ON s.id = r.supplier_id
            ORDER BY CASE r.status WHEN 'active' THEN 0 WHEN 'pending_approval' THEN 1 ELSE 2 END, r.return_date""")

    def return_rental(self, rental_id, body=None):
        body = body or {}
        r = q1(self.conn, "SELECT * FROM rental_agreements WHERE id=?", (rental_id,))
        if not r:
            raise ServiceError("Unknown rental agreement", 404)
        if r["status"] == "returned":
            return {"ok": False, "message": "Rental agreement is already returned"}
        today = engines.today_date()
        due = engines.parse_date(r["return_date"])
        days_late = max(0, (today - due).days) if due else 0
        spec = engines.jloads(self._product(r["product_id"]).get("spec"), {})
        per_day = float(spec.get("late_fee_per_day") or 0)
        late_fee = round(per_day * days_late, 2)
        damage = round(max(0.0, float(body.get("damage_fee") or 0)), 2)
        deposit = float(r["deposit"] or 0)
        refund = round(max(0.0, deposit - late_fee - damage), 2)
        execute(self.conn, "UPDATE rental_agreements SET status='returned', late_fee=?, returned_at=? WHERE id=?",
                (round(late_fee + damage, 2), engines.now_iso(), rental_id))
        self._event("RentalReturned", "rental", rental_id,
                    f"{r['code']} returned — {days_late} day(s) late, late fee £{late_fee:,.2f}, deposit refund £{refund:,.2f}.",
                    "success" if days_late == 0 else "warning")
        self._audit("hire", "rental.return", "rental", rental_id, r["code"])
        out = next((x for x in self.list_rental_agreements() if x["id"] == rental_id), None)
        return {"ok": True, "agreement": out, "days_late": days_late, "late_fee": late_fee,
                "damage_fee": damage, "deposit": deposit, "deposit_refund": refund}

    def list_subscriptions(self):
        return q(self.conn, """
            SELECT s.*, p.name AS product_name, p.unit, p.spec AS product_spec, sup.name AS supplier_name
            FROM subscriptions s JOIN products p ON p.id = s.product_id
            LEFT JOIN suppliers sup ON sup.id = s.supplier_id
            ORDER BY CASE s.status WHEN 'active' THEN 0 WHEN 'paused' THEN 1 ELSE 2 END, s.next_delivery""")

    def subscription_action(self, sub_id, body):
        action = str((body or {}).get("action") or "").lower()
        s = q1(self.conn, "SELECT * FROM subscriptions WHERE id=?", (sub_id,))
        if not s:
            raise ServiceError("Unknown subscription", 404)
        if action not in ("pause", "resume", "cancel"):
            raise ServiceError("action must be pause, resume or cancel", 422)
        if action == "cancel" and s["status"] == "cancelled":
            return {"ok": False, "message": "Subscription is already cancelled"}
        new_status = {"pause": "paused", "resume": "active", "cancel": "cancelled"}[action]
        execute(self.conn, "UPDATE subscriptions SET status=? WHERE id=?", (new_status, sub_id))
        ev = {"pause": "SubscriptionPaused", "resume": "SubscriptionResumed", "cancel": "SubscriptionCancelled"}[action]
        self._event(ev, "subscription", sub_id, f"{s['code']} {new_status}.", "info")
        self._audit("subscriptions", "subscription." + action, "subscription", sub_id, s["code"])
        return {"ok": True, "subscription": next((x for x in self.list_subscriptions() if x["id"] == sub_id), None)}

    def deliver_subscription(self, sub_id):
        s = q1(self.conn, "SELECT * FROM subscriptions WHERE id=?", (sub_id,))
        if not s:
            raise ServiceError("Unknown subscription", 404)
        if s["status"] != "active":
            return {"ok": False, "message": f"Subscription is {s['status']} — resume it before delivering"}
        product = self._product(s["product_id"])
        offer = q1(self.conn, "SELECT * FROM offers WHERE supplier_id=? AND product_id=? ORDER BY unit_price LIMIT 1",
                   (s["supplier_id"], product["id"]))
        sup = q1(self.conn, "SELECT * FROM suppliers WHERE id=?", (s["supplier_id"],))
        if not offer or not sup:
            raise ServiceError("Subscription supplier offer missing", 409)
        qty = float(s["qty"] or 1)
        landed = engines.landed_cost(offer, sup, qty)
        total = round(landed["total"], 2)
        pol = engines.evaluate_policy(total, sup, "EXACT", self.policies(), today_spend=self._today_spend())
        if pol["decision"] == "BLOCKED":
            return {"ok": False, "message": "Blocked by policy: " + "; ".join(pol["reasons"])}
        po = self._next_po()
        ste = "approved" if pol["decision"] == "AUTO_APPROVED" else "pending_approval"
        eta_iso = engines.now_iso()[:10]
        order_id = insert(self.conn, "orders", dict(
            po_number=po, rfq_id=None, bid_id=None, requirement_id=None, project_id=None, supplier_id=sup["id"],
            product_id=product["id"], qty=qty, unit_price=offer["unit_price"], landed_cost=total,
            landed_breakdown=json.dumps(dict(landed)), match_level="EXACT", status=ste,
            approval_required=1 if ste == "pending_approval" else 0,
            approved_by="policy: auto-approved" if ste == "approved" else None, created_at=engines.now_iso(),
            eta=eta_iso, notes=f"Subscription delivery for {s['code']} — {product['name']}"))
        if ste == "pending_approval":
            self._approval_row(order_id, "; ".join(pol["reasons"]), "Subscription agent")
            return {"ok": True, "pending_approval": True, "subscription": next((x for x in self.list_subscriptions() if x["id"] == sub_id), None),
                    "order": q1(self.conn, "SELECT * FROM orders WHERE id=?", (order_id,))}
        days = self._INTERVAL_DAYS.get(s["interval"] or "monthly", 30)
        nxt = (engines.now_dt() + timedelta(days=days)).date().isoformat()
        execute(self.conn, "UPDATE subscriptions SET deliveries = COALESCE(deliveries,0) + 1, next_delivery=? WHERE id=?", (nxt, sub_id))
        ship_id = insert(self.conn, "shipments", dict(
            tracking_no=f"SUB-{sub_id:04d}-{self.random.randint(100, 999)}", order_id=order_id,
            supplier_id=sup["id"], project_id=None, carrier=f"{str(sup['name']).split()[0]} Fleet", mode="Van",
            origin=sup["city"], destination=s["customer_name"], status="scheduled", distance_km=14.0,
            weight_kg=max(0.5, round(qty * 2.0, 1)), cost=round(float(landed.get("delivery") or 0), 2),
            co2_kg=engines.estimate_co2(14.0, "Van"), progress=0.0, eta=eta_iso, delay_reason=None,
            created_at=engines.now_iso()))
        self._event("SubscriptionDelivered", "subscription", sub_id,
                    f"{s['code']} delivery #{int(s['deliveries'] or 0) + 1} scheduled for {eta_iso}; next delivery {nxt}.", "success")
        self._audit("subscriptions", "subscription.deliver", "subscription", sub_id, s["code"])
        return {"ok": True, "pending_approval": False,
                "subscription": next((x for x in self.list_subscriptions() if x["id"] == sub_id), None),
                "order": q1(self.conn, "SELECT * FROM orders WHERE id=?", (order_id,)),
                "shipment_id": ship_id, "next_delivery": nxt}

    # ------------------------------------------------------------------ #
    # Framework contracts & call-offs
    # ------------------------------------------------------------------ #
    def _contract_view(self, c):
        row = dict(c)
        today = engines.today_date()
        end = engines.parse_date(row.get("end_date"))
        committed = float(row.get("committed_qty") or 0)
        called = float(row.get("called_off_qty") or 0)
        remaining = round(max(0.0, committed - called), 2)
        status = row.get("status") or "active"
        if status == "active" and end and end < today:
            status = "expired"
        if status == "active" and remaining <= 1e-9:
            status = "exhausted"
        row["remaining"] = remaining
        row["effective_status"] = status
        row["used_pct"] = round(min(1.0, called / committed), 3) if committed else 0.0
        row["days_left"] = (end - today).days if end else None
        row["called_off_value"] = round(called * float(row.get("unit_price") or 0), 2)
        row["remaining_value"] = round(remaining * float(row.get("unit_price") or 0), 2)
        return row

    def list_contracts(self):
        rows = q(self.conn, """
            SELECT c.*, s.name AS supplier_name, p.name AS product_name, p.unit, p.category, p.commerce_type
            FROM contracts c LEFT JOIN suppliers s ON s.id = c.supplier_id
            LEFT JOIN products p ON p.id = c.product_id
            ORDER BY CASE c.status WHEN 'active' THEN 0 ELSE 1 END, c.end_date""")
        return [self._contract_view(r) for r in rows]

    def _contract_for(self, product_id, qty):
        today_s = engines.today_date().isoformat()
        row = q1(self.conn, """
            SELECT c.*, s.name AS supplier_name FROM contracts c JOIN suppliers s ON s.id = c.supplier_id
            WHERE c.product_id=? AND c.status='active' AND c.end_date>=?
              AND (c.committed_qty - c.called_off_qty) >= ?
            ORDER BY c.unit_price ASC, c.end_date LIMIT 1""", (product_id, today_s, qty))
        return self._contract_view(row) if row else None

    def _contract_offer(self, contract, product):
        sup = q1(self.conn, "SELECT * FROM suppliers WHERE id=?", (contract["supplier_id"],)) or {}
        return {
            "id": None, "supplier_id": contract["supplier_id"], "product_id": product["id"],
            "unit_price": float(contract["unit_price"]), "stock_qty": 1e9, "min_order_qty": 1,
            "lead_time_days": 2, "delivery_cost": 0.0 if contract.get("delivery_included") else 35.0,
            "delivery_days": 0, "tax_rate": 0.2, "duty_rate": 0.0, "insurance_rate": 0.004,
            "handling_fee": 0.0, "discount_pct": 0.0, "discount_min_qty": 0,
            "quality_score": float(sup.get("quality_score") or 0.9), "delivery_available": 1,
            "valid_until": None, "cold_chain": 1 if product.get("cold_chain") else 0,
        }

    def create_contract(self, body):
        try:
            supplier_id = int(body.get("supplier_id"))
            product_id = int(body.get("product_id"))
            unit_price = float(body.get("unit_price"))
            committed = float(body.get("committed_qty"))
        except (TypeError, ValueError):
            raise ServiceError("supplier_id, product_id, unit_price and committed_qty are required", 422)
        if unit_price <= 0 or committed <= 0:
            raise ServiceError("unit_price and committed_qty must be greater than zero", 422)
        sup = q1(self.conn, "SELECT * FROM suppliers WHERE id=?", (supplier_id,))
        product = self._product(product_id)
        if not sup:
            raise ServiceError("Unknown supplier", 404)
        if not product:
            raise ServiceError("Unknown product", 404)
        start = body.get("start_date") or engines.today_date().isoformat()
        end = body.get("end_date") or (engines.now_dt() + timedelta(days=90)).date().isoformat()
        sd, ed = engines.parse_date(start), engines.parse_date(end)
        if not sd or not ed or ed <= sd:
            raise ServiceError("end_date must be after start_date", 422)
        next_id = (q1(self.conn, "SELECT COALESCE(MAX(id), 0) AS m FROM contracts")["m"]) + 1
        code = f"CT-{engines.now_dt().year}-{next_id:04d}"
        cid = insert(self.conn, "contracts", dict(
            code=code, title=(body.get("title") or f"{product['name']} supply agreement").strip(),
            supplier_id=supplier_id, product_id=product_id, unit_price=round(unit_price, 2),
            committed_qty=committed, called_off_qty=0.0, start_date=sd.isoformat(), end_date=ed.isoformat(),
            status="active", delivery_included=1 if body.get("delivery_included", True) else 0,
            notes=(body.get("notes") or "").strip() or None, created_at=engines.now_iso()))
        self._event("ContractSigned", "contract", cid,
                    f"{code} signed with {sup['name']} — {committed:g} {product['unit']} of {product['name']} at £{unit_price:,.2f} until {ed.isoformat()}.",
                    "success")
        self._audit("procurement", "contract.create", "contract", cid, code)
        return next(x for x in self.list_contracts() if x["id"] == cid)

    def calloff_contract(self, contract_id, body):
        body = body or {}
        row = q1(self.conn, "SELECT * FROM contracts WHERE id=?", (contract_id,))
        if not row:
            raise ServiceError("Unknown contract", 404)
        contract = self._contract_view(row)
        if contract["effective_status"] != "active":
            msg = {"expired": "Contract has expired", "exhausted": "Contract volume is exhausted — fully called off",
                   "cancelled": "Contract is cancelled"}.get(contract["effective_status"], "Contract is not active")
            return {"ok": False, "message": msg}
        try:
            qty = float(body.get("qty") or 0)
        except (TypeError, ValueError):
            raise ServiceError("qty must be numeric", 422)
        if qty <= 0:
            raise ServiceError("qty must be greater than zero", 422)
        if qty > contract["remaining"] + 1e-9:
            return {"ok": False, "message": f"Only {contract['remaining']:g} remaining on {contract['code']}"}
        product = self._product(row["product_id"])
        sup = q1(self.conn, "SELECT * FROM suppliers WHERE id=?", (row["supplier_id"],))
        offer = self._contract_offer(contract, product)
        landed = engines.landed_cost(offer, sup, qty)
        total = round(landed["total"], 2)
        pol = engines.evaluate_policy(total, sup, "EXACT", self.policies(), today_spend=self._today_spend())
        if pol["decision"] == "BLOCKED":
            return {"ok": False, "message": "Blocked by policy: " + "; ".join(pol["reasons"]), "policy": pol}
        po = self._next_po()
        ste = "approved" if pol["decision"] == "AUTO_APPROVED" else "pending_approval"
        eta = (engines.now_dt() + timedelta(days=2)).date().isoformat()
        order_id = insert(self.conn, "orders", dict(
            po_number=po, rfq_id=None, bid_id=None, requirement_id=None, project_id=None,
            supplier_id=row["supplier_id"], product_id=row["product_id"], qty=qty, unit_price=row["unit_price"],
            landed_cost=total, landed_breakdown=json.dumps(dict(landed)), match_level="EXACT", status=ste,
            approval_required=1 if ste == "pending_approval" else 0,
            approved_by="policy: auto-approved" if ste == "approved" else None, created_at=engines.now_iso(),
            eta=eta, contract_id=row["id"],
            notes=f"Call-off against {row['code']} — {qty:g} {product['unit']} at locked £{float(row['unit_price']):,.2f}."))
        new_called = round(float(row["called_off_qty"] or 0) + qty, 2)
        new_status = "exhausted" if new_called >= float(row["committed_qty"] or 0) - 1e-9 else "active"
        execute(self.conn, "UPDATE contracts SET called_off_qty=?, status=? WHERE id=?",
                (new_called, new_status, contract_id))
        if ste == "approved":
            self._create_shipment(self._order(order_id), dict(sup), None, landed)
            self._event("ContractCalledOff", "contract", contract_id,
                        f"{row['code']} called off — {qty:g} {product['unit']} at £{float(row['unit_price']):,.2f} ({po} approved, {new_called:g}/{float(row['committed_qty']):g} used).",
                        "success")
        else:
            self._approval_row(order_id, "; ".join(pol["reasons"]), "Contract agent")
            self._event("ContractCalledOff", "contract", contract_id,
                        f"{row['code']} called off — {qty:g} {product['unit']} at £{float(row['unit_price']):,.2f} ({po} awaiting approval, {new_called:g}/{float(row['committed_qty']):g} used).",
                        "warning")
        self._audit("procurement", "contract.calloff", "contract", contract_id, f"{qty:g} → {po}")
        out = next(x for x in self.list_contracts() if x["id"] == contract_id)
        return {"ok": True, "order": self._order(order_id), "policy": pol, "contract": out}

    # ------------------------------------------------------------------ #
    # Returns & recommerce (circular economy)
    # ------------------------------------------------------------------ #
    def _next_doc(self, table, prefix):
        next_id = (q1(self.conn, f"SELECT COALESCE(MAX(id), 0) AS m FROM {table}")["m"]) + 1
        return f"{prefix}-{engines.now_dt().year}-{next_id:04d}"

    def _return_view(self, r):
        p = self._product(r["product_id"]) or {}
        row = dict(r)
        row["product_name"] = p.get("name")
        row["unit"] = p.get("unit")
        row["commerce_type"] = p.get("commerce_type") or "materials"
        return row

    def list_returns(self):
        return [self._return_view(r) for r in q(self.conn, "SELECT * FROM returns ORDER BY created_at DESC, id DESC")]

    def list_recommerce(self):
        return q(self.conn, """
            SELECT rc.*, p.name AS product_name, p.unit, p.commerce_type
            FROM recommerce_listings rc LEFT JOIN products p ON p.id = rc.product_id
            ORDER BY rc.created_at DESC, rc.id DESC""")

    def _create_listing(self, source, product, qty, unit_cost, asking_price, channel, action, reference,
                        inventory_id=None, status="listed", published=0, basis=""):
        if action == "resell" and reference:
            dup = q1(self.conn, """SELECT * FROM recommerce_listings WHERE product_id=? AND reference=? AND action='resell'
                                   AND status='listed' ORDER BY id LIMIT 1""", (product["id"], reference))
            if dup:
                dup = dict(dup)
                dup["product_name"] = product["name"]
                dup["duplicate_prevented"] = True
                return dup
        code = self._next_doc("recommerce_listings", "RC")
        if action == "resell":
            recovery = round(0.55 * float(asking_price) * float(qty), 2)
        elif action == "recycle":
            recovery = round(float(asking_price) * float(qty), 2)
        else:
            recovery = 0.0
        basis = basis or ("Estimate: expected recovery = 55% of asking price; CO₂/landfill figures are modelled estimates, not measured." if action == "resell" else "Record only — subject to safety/suitability checks.")
        lid = insert(self.conn, "recommerce_listings", dict(
            code=code, source=source, inventory_id=inventory_id, product_id=product["id"], qty=qty,
            unit_cost=round(float(unit_cost), 2), asking_price=round(float(asking_price), 2),
            recovery_estimate=recovery, channel=channel, action=action, status=status, reference=reference,
            published=int(published), basis=basis, created_at=engines.now_iso()))
        row = dict(q1(self.conn, "SELECT * FROM recommerce_listings WHERE id=?", (lid,)))
        row["product_name"] = product["name"]
        return row

    def _return_full(self, rid):
        row = q1(self.conn, "SELECT * FROM returns WHERE id=?", (rid,))
        if not row:
            return None
        out = self._return_view(row)
        out["listing"] = q1(self.conn, "SELECT * FROM recommerce_listings WHERE id=?", (row["listing_id"],)) if row.get("listing_id") else None
        out["quarantine"] = q1(self.conn, "SELECT * FROM stock_quarantine WHERE id=?", (row["quarantine_id"],)) if row.get("quarantine_id") else None
        return out

    def _dispose_return(self, rid):
        """Execute the disposition for an authorised return (restock / quarantine / internal listing)."""
        r = q1(self.conn, "SELECT * FROM returns WHERE id=?", (rid,))
        if not r:
            return
        product = self._product(r["product_id"])
        now = engines.now_iso()
        policies = self.policies()
        action = r["action"]
        if action == "restock":
            inv = q1(self.conn, """SELECT * FROM inventory WHERE product_id=?
                                   ORDER BY CASE WHEN warehouse LIKE 'Shop%' THEN 0 ELSE 1 END, id LIMIT 1""", (product["id"],))
            if inv:
                execute(self.conn, "UPDATE inventory SET on_hand = on_hand + ?, updated_at=? WHERE id=?", (r["qty"], now, inv["id"]))
                inv_id = inv["id"]
            else:
                inv_id = insert(self.conn, "inventory", dict(
                    product_id=product["id"], warehouse="Returns Bay — Central Yard", lat=53.4808, lon=-2.2426,
                    on_hand=r["qty"], reserved=0, reorder_point=0, safety_stock=0, max_stock=r["qty"] * 3,
                    unit_cost=round(float(product.get("sale_price") or 10) * 0.8, 2), avg_daily_usage=0.5,
                    lead_time_days=2, updated_at=now))
            insert(self.conn, "stock_movements", dict(inventory_id=inv_id, type="in", qty=r["qty"], reference=r["code"],
                                                     reason="Customer return — restocked (AVAILABLE)", created_at=now))
        elif action == "quarantine":
            qcode = self._next_doc("stock_quarantine", "QUA")
            qid = insert(self.conn, "stock_quarantine", dict(
                code=qcode, product_id=product["id"], qty=r["qty"],
                reason=f"{r['ground']} / {r['condition']}", source_code=r["code"], status="quarantined",
                resolution=None, created_at=now, resolved_at=None))
            execute(self.conn, "UPDATE returns SET quarantine_id=? WHERE id=?", (qid, rid))
            self._event("ReturnQuarantined", "return", rid,
                        f"{r['code']} → {qcode} quarantined — {r['qty']:g} × {product['name']} held for inspection/safety review (no stock release, resale or donation).",
                        "warning")
        elif action == "resell":
            publish = 1 if engines.as_bool(policies.get("allow_external_listings"), False) else 0
            base = float(r.get("unit_price") or product.get("sale_price") or 0)
            listing = self._create_listing(
                "return", product, r["qty"], base * 0.8, round(base * 0.7, 2),
                "eBay" if product.get("marketplace_ok") and publish else "Internal recommerce (not published)",
                "resell", r["code"], status="listed", published=publish,
                basis=("Published via authorised channel; recovery = 55% of asking (estimate)." if publish
                       else "INTERNAL listing record only — not published to any external marketplace (policy allow_external_listings=false)."))
            execute(self.conn, "UPDATE returns SET listing_id=? WHERE id=?", (listing["id"], rid))

    def _quantity_rejection(self, rid, replay=False):
        # Replays must not repeat a disposition or present an approval.
        return {"ok": False, "code": "RETURN_QUANTITY_EXCEEDED",
                "error": "Return quantity exceeds the remaining order line quantity",
                "idempotent_replay": replay, "return": self._return_full(rid),
                "refund": 0.0, "refund_execution": "recorded_not_paid",
                "requires_approval": False, "listing": None, "quarantine": None,
                "assessment": {"action": "rejected", "refund_pct": 0.0,
                               "note": "No units accepted. Check previously processed or pending returns."}}

    def create_return(self, body):
        ground = str(body.get("ground") or "change_of_mind").lower()
        if ground not in engines.RETURN_GROUNDS:
            raise ServiceError("ground must be one of: " + ", ".join(engines.RETURN_GROUNDS.keys()), 422)
        condition = str(body.get("condition") or "new").lower()
        if condition not in engines.RETURN_CONDITIONS:
            raise ServiceError("condition must be new, opened or damaged", 422)
        so_item = None
        if body.get("sales_order_item_id") not in (None, ""):
            so_item = q1(self.conn, "SELECT * FROM sales_order_items WHERE id=?", (int(body["sales_order_item_id"]),))
            if not so_item:
                raise ServiceError("Unknown sales order item", 404)
            product = self._product(so_item["product_id"])
            so_id = so_item["sales_order_id"]
            item_id = so_item["id"]
            unit_price = float(so_item["unit_price"])
        else:
            product = self._product(body.get("product_id"))
            so_id = body.get("sales_order_id")
            item_id = None
            unit_price = float(body["unit_price"]) if body.get("unit_price") not in (None, "") else (product.get("sale_price") if product else None)
        if not product:
            raise ServiceError("Unknown product", 404)
        try:
            qty = float(body.get("qty") or 0)
        except (TypeError, ValueError):
            raise ServiceError("qty must be numeric", 422)
        if isinstance(body.get("qty"), bool) or not math.isfinite(qty) or qty <= 0:
            raise ServiceError("qty must be finite and greater than zero", 422)
        if unit_price is None or not math.isfinite(unit_price) or unit_price <= 0:
            raise ServiceError("Original transaction price is required for a refund — inventory cost is not used", 422)
        unit_price = float(unit_price)
        today_d = engines.today_date()
        days_since = body.get("days_since_purchase")
        if days_since in (None, "") and so_item is not None and so_id:
            so_row = q1(self.conn, "SELECT created_at FROM sales_orders WHERE id=?", (so_id,))
            created = engines.parse_date(so_row["created_at"]) if so_row else None
            days_since = max(0, (today_d - created).days) if created else None
        days_since = int(days_since) if days_since not in (None, "") else None
        policies = self.policies()
        jur_code = str(body.get("jurisdiction") or policies.get("jurisdiction") or "UK")
        jurisdiction = q1(self.conn, "SELECT * FROM jurisdictions WHERE code=?", (jur_code,))
        recyclable = (product.get("commerce_type") or "materials") != "food"
        assess = engines.return_assessment(condition, ground, policies, recyclable,
                                           jurisdiction=jurisdiction, days_since_purchase=days_since)
        recall = q1(self.conn, "SELECT * FROM recalls WHERE product_id=? AND status='open' LIMIT 1", (product["id"],))
        if recall:
            assess["action"] = "quarantine"
            assess["action_label"] = engines._CIRCULAR_LABELS["quarantine"]
            assess["requires_inspection"] = True
            assess["note"] = f"Open recall {recall['code']} — goods must be quarantined for safety review."
        idem = (str(body.get("idempotency_key") or "").strip() or None)
        # ASC-F013 — atomic cumulative-refund invariant + idempotency under one IMMEDIATE write transaction.
        self.conn.commit()
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            if idem:
                ex = self.conn.execute("SELECT id FROM returns WHERE idempotency_key=?", (idem,)).fetchone()
                if ex:
                    self.conn.commit()
                    out = self._return_full(ex["id"])
                    if out["status"] == "rejected" and out["action"] == "rejected":
                        return self._quantity_rejection(ex["id"], replay=True)
                    return {"ok": True, "idempotent_replay": True, "return": out, "assessment": assess,
                            "refund": out["refund_amount"], "listing": out.get("listing"), "quarantine": out.get("quarantine")}
            prior = 0.0
            remaining_refundable = None
            excess_units = False
            if item_id:
                # Both money and physical units are bounded by this line. Pending
                # approvals hold their units. Rejected requests do not consume any.
                current = q1(self.conn, "SELECT * FROM sales_order_items WHERE id=?", (item_id,))
                if not current or any(current[k] != so_item[k] for k in
                                      ("qty", "unit_price", "product_id", "sales_order_id")):
                    raise ServiceError("Original order line changed during assessment", 409)
                totals = q1(self.conn, """SELECT COALESCE(SUM(refund_amount),0) AS amount,
                    COALESCE(SUM(qty),0) AS units FROM returns WHERE sales_order_item_id=?
                    AND status IN ('processed','pending_approval')""", (item_id,))
                prior = float(totals["amount"])
                ordered = float(current["qty"] or 0)
                remaining = max(0.0, ordered - float(totals["units"]))
                excess_units = remaining <= 0 or (qty > remaining and not math.isclose(
                    qty, remaining, rel_tol=1e-12, abs_tol=0.0))
                remaining_refundable = max(0.0, unit_price * ordered - prior)
            gross = unit_price * qty * assess["refund_pct"]
            refund = min(gross, remaining_refundable) if remaining_refundable is not None else gross
            refund = 0.0 if excess_units else round(max(0.0, refund), 2)
            limit = float(policies.get("return_approval_limit", 250) or 0)
            requires_approval = refund > limit
            code = self._next_doc("returns", "RET")
            now = engines.now_iso()
            status = "pending_approval" if requires_approval else "processed"
            refund_status = "pending_approval" if requires_approval else ("recorded" if refund > 0 else "none")
            if excess_units:
                status = refund_status = "rejected"
                requires_approval = False
                assess["action"] = "rejected"
            cur = self.conn.execute(
                "INSERT INTO returns (code, sales_order_id, sales_order_item_id, product_id, customer_name, qty, unit_price, condition, ground, reason, action, refund_amount, refund_status, status, approved_by, listing_id, quarantine_id, idempotency_key, refund_execution, created_at, processed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (code, so_id, item_id, product["id"], (body.get("customer_name") or "Customer").strip() or "Customer",
                 qty, round(unit_price, 2), condition, ground, (body.get("reason") or "").strip() or None,
                 assess["action"], refund, refund_status, status, None, None, None, idem, "recorded_not_paid", now,
                 None if requires_approval else now))
            rid = cur.lastrowid
            if excess_units:
                insert(self.conn, "audit_log", dict(actor="returns", action="return.quantity_rejected",
                    entity_type="return", entity_id=rid, detail=f"{code} line={item_id} requested={qty:g} remaining={remaining:g}",
                    created_at=now), commit=False)
            self.conn.commit()
        except Exception:
            try:
                self.conn.rollback()
            except Exception:
                pass
            raise
        if excess_units:
            return self._quantity_rejection(rid)
        if requires_approval:
            self._event("ReturnApprovalRequested", "return", rid,
                        f"{code} — refund £{refund:,.2f} exceeds approval limit £{limit:,.0f}; disposition and refund held pending human approval.",
                        "warning")
        else:
            self._dispose_return(rid)
        self._audit("returns", "return.create", "return", rid, f"{code} {ground}/{condition} refund {refund}")
        out = self._return_full(rid)
        return {"ok": True, "return": out, "assessment": assess, "refund": refund, "prior_refunds": round(prior, 2),
                "requires_approval": requires_approval, "refund_execution": "recorded_not_paid",
                "listing": out.get("listing"), "quarantine": out.get("quarantine")}

    def approve_return(self, rid, actor="J. Powell"):
        r = q1(self.conn, "SELECT * FROM returns WHERE id=?", (rid,))
        if not r:
            raise ServiceError("Unknown return", 404)
        if r["status"] != "pending_approval":
            return {"ok": False, "message": f"Return is {r['status']}, not awaiting approval"}
        execute(self.conn, "UPDATE returns SET status='processed', approved_by=?, refund_status=?, processed_at=? WHERE id=?",
                (actor, "recorded" if float(r["refund_amount"] or 0) > 0 else "none", engines.now_iso(), rid))
        self._dispose_return(rid)
        self._event("ReturnApproved", "return", rid,
                    f"{r['code']} approved by {actor} — refund £{float(r['refund_amount'] or 0):,.2f} recorded (record only, no payment initiated).",
                    "success")
        self._audit(actor, "return.approve", "return", rid, r["code"])
        return {"ok": True, "return": self._return_full(rid)}

    def reject_return(self, rid, actor="J. Powell", reason="Rejected"):
        r = q1(self.conn, "SELECT * FROM returns WHERE id=?", (rid,))
        if not r:
            raise ServiceError("Unknown return", 404)
        if r["status"] != "pending_approval":
            return {"ok": False, "message": f"Return is {r['status']}, not awaiting approval"}
        execute(self.conn, "UPDATE returns SET status='rejected', refund_status='rejected', approved_by=? WHERE id=?", (actor, rid))
        self._event("ReturnRejected", "return", rid, f"{r['code']} rejected by {actor}: {reason}", "warning")
        self._audit(actor, "return.reject", "return", rid, reason)
        return {"ok": True, "return": self._return_full(rid)}

    def list_quarantine(self, status=None):
        sql = "SELECT q.*, p.name AS product_name, p.unit FROM stock_quarantine q LEFT JOIN products p ON p.id = q.product_id"
        if status:
            return q(self.conn, sql + " WHERE q.status=? ORDER BY q.id DESC", (status,))
        return q(self.conn, sql + " ORDER BY q.id DESC")

    def resolve_quarantine(self, qid, body):
        body = body or {}
        action = str(body.get("action") or "").lower()
        if action not in ("restock", "repair", "refurbish", "resale", "donate", "recycle", "dispose"):
            raise ServiceError("action must be restock, repair, refurbish, resale, donate, recycle or dispose", 422)
        row = q1(self.conn, "SELECT * FROM stock_quarantine WHERE id=?", (qid,))
        if not row:
            raise ServiceError("Unknown quarantine item", 404)
        if row["status"] != "quarantined":
            return {"ok": False, "message": f"Quarantine item is already {row['status']}"}
        product = self._product(row["product_id"])
        now = engines.now_iso()
        policies = self.policies()
        listing = None
        if action == "restock":
            inv = q1(self.conn, "SELECT * FROM inventory WHERE product_id=? ORDER BY id LIMIT 1", (product["id"],))
            if inv:
                execute(self.conn, "UPDATE inventory SET on_hand = on_hand + ?, updated_at=? WHERE id=?", (row["qty"], now, inv["id"]))
                inv_id = inv["id"]
            else:
                inv_id = insert(self.conn, "inventory", dict(product_id=product["id"], warehouse="Returns Bay — Central Yard",
                                                               lat=53.4808, lon=-2.2426, on_hand=row["qty"], reserved=0,
                                                               reorder_point=0, safety_stock=0, max_stock=row["qty"] * 3,
                                                               unit_cost=round(float(product.get("sale_price") or 10) * 0.8, 2),
                                                               avg_daily_usage=0.5, lead_time_days=2, updated_at=now))
            insert(self.conn, "stock_movements", dict(inventory_id=inv_id, type="in", qty=row["qty"], reference=row["code"],
                                                     reason="Quarantine released — restocked (AVAILABLE)", created_at=now))
        elif action == "resale":
            publish = 1 if engines.as_bool(policies.get("allow_external_listings"), False) else 0
            base = float(product.get("sale_price") or 0) or 10.0
            listing = self._create_listing("quarantine", product, row["qty"], base * 0.6, round(base * 0.6, 2),
                                           "eBay" if product.get("marketplace_ok") and publish else "Internal recommerce (not published)",
                                           "resell", row["code"], published=publish)
        status = {"restock": "released_stock", "repair": "released_repair", "refurbish": "released_refurbish",
                  "resale": "resolved_resale", "donate": "resolved_donate", "recycle": "resolved_recycle",
                  "dispose": "resolved_dispose"}[action]
        execute(self.conn, "UPDATE stock_quarantine SET status=?, resolution=?, resolved_at=? WHERE id=?",
                (status, (body.get("note") or action).strip() or action, now, qid))
        self._event("QuarantineResolved", "quarantine", qid, f"{row['code']} resolved — {action} ({status}); {row['qty']:g} × {product['name']}.", "success")
        self._audit("warehouse", "quarantine.resolve", "quarantine", qid, f"{row['code']} → {action}")
        out = q1(self.conn, "SELECT * FROM stock_quarantine WHERE id=?", (qid,))
        return {"ok": True, "quarantine": out, "listing": listing, "action": action}

    def list_returns_full(self):
        return [self._return_full(r["id"]) for r in q(self.conn, "SELECT id FROM returns ORDER BY created_at DESC, id DESC")]

    def surplus_opportunities(self):
        rows = []
        for inv in self._inventory_rows():
            available = float(inv["on_hand"]) - float(inv["reserved"])
            max_stock = float(inv["max_stock"] or 0)
            excess = round(max(0.0, available - max_stock), 2)
            if excess <= 0:
                continue
            product = self._product(inv["product_id"])
            opts = engines.surplus_options(product, excess, inv["unit_cost"], product.get("sale_price"))
            rec = next((o for o in opts if o["recommended"]), opts[0])
            rows.append({
                "inventory_id": inv["id"], "product_id": inv["product_id"], "product_name": inv["product_name"],
                "sku": inv.get("sku"), "unit": inv["unit"], "warehouse": inv["warehouse"],
                "available": round(available, 2), "max_stock": max_stock, "excess_qty": excess,
                "unit_cost": float(inv["unit_cost"]), "sale_price": product.get("sale_price"),
                "options": opts, "recommended": rec["action"], "best_recovery": rec["recovery"],
                "days_of_cover": engines.days_of_cover(available, inv["avg_daily_usage"]),
            })
        rows.sort(key=lambda r: r["best_recovery"], reverse=True)
        return rows

    def act_surplus(self, inventory_id, body):
        body = body or {}
        action = str(body.get("action") or "").lower()
        if action not in ("resell", "reuse", "donate", "recycle"):
            raise ServiceError("action must be resell, reuse, donate or recycle", 422)
        inv_row = q1(self.conn, """
            SELECT i.*, p.name AS product_name, p.sku, p.unit, p.category, p.brand
            FROM inventory i JOIN products p ON p.id = i.product_id WHERE i.id=?""", (inventory_id,))
        if not inv_row:
            raise ServiceError("Unknown inventory item", 404)
        product = self._product(inv_row["product_id"])
        available = float(inv_row["on_hand"]) - float(inv_row["reserved"])
        excess = round(max(0.0, available - float(inv_row["max_stock"] or 0)), 2)
        if excess <= 0:
            return {"ok": False, "message": "No surplus above maximum stock at this location"}
        try:
            qty = float(body.get("qty") if body.get("qty") not in (None, "") else excess)
        except (TypeError, ValueError):
            raise ServiceError("qty must be numeric", 422)
        if qty <= 0:
            raise ServiceError("qty must be greater than zero", 422)
        if qty > excess + 1e-9:
            return {"ok": False, "message": f"Only {excess:g} surplus units available at this location"}
        chosen = next(o for o in engines.surplus_options(product, qty, inv_row["unit_cost"], product.get("sale_price"))
                      if o["action"] == action)
        now = engines.now_iso()
        execute(self.conn, "UPDATE inventory SET on_hand = on_hand - ?, updated_at=? WHERE id=?", (qty, now, inventory_id))
        reasons = {"resell": "Surplus recommerce resale", "reuse": "Surplus redeployed — internal reuse",
                   "donate": "Surplus donated to community", "recycle": "Surplus sent for recycling"}
        insert(self.conn, "stock_movements", dict(inventory_id=inventory_id, type="out", qty=qty,
                                                 reference="RECOMMERCE", reason=reasons[action], created_at=now))
        channel = {"resell": body.get("channel") or ("eBay" if product.get("marketplace_ok") else "Surplus marketplace"),
                   "reuse": "Internal transfer", "donate": "Community partner", "recycle": "Licensed recycler"}[action]
        if action == "resell":
            asking = round(float(product.get("sale_price") or float(inv_row["unit_cost"]) * 1.15) * 0.6, 2)
        elif action == "recycle":
            asking = round(float(inv_row["unit_cost"]) * 0.08, 2)
        else:
            asking = round(float(inv_row["unit_cost"]), 2)
        status = {"resell": "listed", "reuse": "reused", "donate": "donated", "recycle": "recycled"}[action]
        basis = ("Estimate: recovery/CO₂/landfill are modelled estimates (see option method), not measured; internal record only (policy allow_external_listings=false)."
                 if not engines.as_bool(self.policies().get("allow_external_listings"), False)
                 else "Published via authorised channel; recovery/CO₂/landfill are modelled estimates.")
        listing = self._create_listing("surplus", product, qty, float(inv_row["unit_cost"]), asking, channel, action,
                                       inv_row["warehouse"], inventory_id=inventory_id, status=status,
                                       published=1 if (action == "resell" and engines.as_bool(self.policies().get("allow_external_listings"), False)) else 0,
                                       basis=basis)
        ev = {"resell": "SurplusResold", "reuse": "SurplusReused", "donate": "SurplusDonated", "recycle": "SurplusRecycled"}[action]
        self._event(ev, "inventory", inventory_id,
                    f"{qty:g} × {product['name']} from {inv_row['warehouse']} — {chosen['label']} (recovery £{chosen['recovery']:,.2f}, CO₂ saved {chosen['co2_saved_kg']:g} kg).",
                    "success")
        self._audit("circular", "surplus." + action, "inventory", inventory_id, f"{qty:g} → {listing['code']}")
        out_inv = next((x for x in self.list_inventory() if x["id"] == inventory_id), None)
        return {"ok": True, "action": action, "label": chosen["label"], "qty": qty, "recovery": chosen["recovery"],
                "co2_saved_kg": chosen["co2_saved_kg"], "landfill_diverted_kg": chosen["landfill_diverted_kg"],
                "listing": listing, "inventory": out_inv}

    # ------------------------------------------------------------------ #
    # Supplier onboarding & scorecards (WP-ASCM-002)
    # ------------------------------------------------------------------ #
    def _cat_median_price(self, product_id):
        rows = q(self.conn, "SELECT unit_price FROM offers WHERE product_id=?", (product_id,))
        prices = sorted(float(r["unit_price"]) for r in rows)
        if not prices:
            return None
        return prices[len(prices) // 2]

    def supplier_scorecard(self, supplier_id, persist=True):
        s = self._supplier(int(supplier_id))
        if not s:
            raise ServiceError("Unknown supplier", 404)
        sup_offers = q(self.conn, "SELECT * FROM offers WHERE supplier_id=?", (s["id"],))
        ratios = []
        for o in sup_offers:
            med = self._cat_median_price(o["product_id"])
            if med and float(o["unit_price"]) > 0:
                ratios.append(min(1.0, med / float(o["unit_price"])))
        price_ratio = round(sum(ratios) / len(ratios), 4) if ratios else 0.5
        order_count = q1(self.conn, "SELECT COUNT(*) AS c FROM orders WHERE supplier_id=?", (s["id"],))["c"]
        sc = engines.supplier_scorecard(s, price_ratio, len(sup_offers), order_count)
        now = engines.now_iso()
        if persist:
            sid = insert(self.conn, "supplier_scorecards", dict(
                supplier_id=s["id"], score=sc["score"], grade=sc["grade"], components=json.dumps(sc["components"]),
                evidence=json.dumps(sc["evidence"]), methodology=sc["methodology"], computed_at=now))
            sc["snapshot_id"] = sid
        sc["computed_at"] = now
        sc["supplier"] = {"id": s["id"], "name": s["name"], "city": s["city"], "category": s["category"],
                          "preferred": s["preferred"], "offers": len(sup_offers), "orders": order_count}
        return sc

    def list_scorecards(self):
        rows = []
        for s in q(self.conn, "SELECT id FROM suppliers ORDER BY id"):
            try:
                sc = self.supplier_scorecard(s["id"], persist=False)
            except Exception:
                continue
            rows.append({"supplier_id": s["id"], "name": sc["supplier"]["name"], "city": sc["supplier"]["city"],
                         "category": sc["supplier"]["category"], "preferred": sc["supplier"]["preferred"],
                         "score": sc["score"], "grade": sc["grade"], "components": sc["components"],
                         "offers": sc["supplier"]["offers"], "orders": sc["supplier"]["orders"]})
        rows.sort(key=lambda r: r["score"], reverse=True)
        return rows

    def list_supplier_applications(self):
        out = []
        for r in q(self.conn, "SELECT * FROM supplier_applications ORDER BY id DESC"):
            row = dict(r)
            row["certifications"] = engines.jloads(row.get("certifications"), [])
            row["capabilities"] = engines.jloads(row.get("capabilities"), [])
            out.append(row)
        return out

    def _qualification_checks(self, app):
        checks = []
        def chk(rule, passed, detail): checks.append({"rule": rule, "passed": bool(passed), "detail": detail})
        certs = app.get("certifications") or []
        chk("at_least_one_certification", len(certs) >= 1, f"{len(certs)} certification(s)")
        chk("capacity_declared", int(app.get("capacity_units") or 0) >= 100, f"capacity {app.get('capacity_units') or 0} units/month (min 100)")
        chk("lead_time_within_14d", int(app.get("lead_time_days") or 3) <= 14, f"lead time {app.get('lead_time_days') or 3} day(s) (max 14)")
        return checks

    def onboard_supplier(self, body):
        name = str(body.get("company_name") or "").strip()
        category = str(body.get("category") or "").strip()
        city = str(body.get("city") or "").strip()
        if not name or not category or not city:
            raise ServiceError("company_name, category and city are required", 422)
        certs = engines.jloads(body.get("certifications"), []) if isinstance(body.get("certifications"), str) else (body.get("certifications") or [])
        caps = engines.jloads(body.get("capabilities"), []) if isinstance(body.get("capabilities"), str) else (body.get("capabilities") or [])
        try:
            cap = int(body.get("capacity_units") or 0)
            lead = int(body.get("lead_time_days") or 3)
        except (TypeError, ValueError):
            raise ServiceError("capacity_units and lead_time_days must be integers", 422)
        code = self._next_doc("supplier_applications", "SA")
        app = dict(code=code, company_name=name, category=category, city=city, region=body.get("region") or "",
                   country=body.get("country") or "UK", contact=body.get("contact") or None,
                   certifications=json.dumps(certs), capabilities=json.dumps(caps), capacity_units=cap,
                   payment_terms=body.get("payment_terms") or "30 days net", lead_time_days=lead,
                   status="submitted", decision_note=None, submitted_at=engines.now_iso(), decided_at=None)
        checks = self._qualification_checks({"certifications": certs, "capacity_units": cap, "lead_time_days": lead})
        passed = all(c["passed"] for c in checks)
        app["status"] = "qualified" if passed else "in_review"
        app["decision_note"] = "Auto-qualified on declared evidence — claims pending verification." if passed else "Awaiting review: " + "; ".join(c["detail"] for c in checks if not c["passed"])
        app["decided_at"] = engines.now_iso() if passed else None
        aid = insert(self.conn, "supplier_applications", app)
        supplier = self._create_supplier_from_app(aid, app) if passed else None
        self._event("SupplierApplicationReceived" if not passed else "SupplierQualified", "supplier", supplier["id"] if supplier else aid,
                    f"{code} {name} — {'qualified and added to supply base (declared claims unverified)' if passed else 'submitted for review'}.", "success" if passed else "info")
        self._audit("procurement", "supplier.onboard", "supplier_application", aid, code)
        out = next(x for x in self.list_supplier_applications() if x["id"] == aid)
        return {"ok": True, "application": out, "checks": checks, "supplier": supplier}

    def _create_supplier_from_app(self, aid, app):
        if app.get("supplier_id"):
            return self._supplier(app["supplier_id"])
        nid = (q1(self.conn, "SELECT COALESCE(MAX(id), 0) AS m FROM suppliers")["m"]) + 1
        certs = engines.jloads(app.get("certifications"), [])
        row = dict(id=nid, name=app["company_name"], category=app["category"], city=app["city"], region=app.get("region") or "",
                   country=app.get("country") or "UK", lat=None, lon=None, rating=3.8, on_time_rate=0.85, quality_score=0.84,
                   risk_score=0.22, preferred=0, banned=0, lead_time_days=int(app.get("lead_time_days") or 3), delivery=1,
                   pickup=1, certifications=json.dumps(certs), sustainability=0.5, monthly_capacity_units=int(app.get("capacity_units") or 0),
                   contact=app.get("contact"), since=str(engines.now_dt().year))
        insert(self.conn, "suppliers", row)
        execute(self.conn, "UPDATE supplier_applications SET status='qualified', decided_at=COALESCE(decided_at, ?) WHERE id=?", (engines.now_iso(), aid))
        return self._supplier(nid)

    def decide_supplier_application(self, aid, body):
        body = body or {}
        decision = str(body.get("decision") or "").lower()
        if decision not in ("qualified", "rejected"):
            raise ServiceError("decision must be qualified or rejected", 422)
        app = q1(self.conn, "SELECT * FROM supplier_applications WHERE id=?", (aid,))
        if not app:
            raise ServiceError("Unknown supplier application", 404)
        if app["status"] == "rejected":
            return {"ok": False, "message": "Application already rejected"}
        note = (body.get("note") or "").strip() or decision
        supplier = None
        if decision == "qualified":
            supplier = self._create_supplier_from_app(aid, app)
            execute(self.conn, "UPDATE supplier_applications SET decision_note=?, decided_at=? WHERE id=?", (note, engines.now_iso(), aid))
            self._event("SupplierQualified", "supplier", supplier["id"], f"{app['code']} {app['company_name']} qualified by {body.get('actor') or 'reviewer'}.", "success")
        else:
            execute(self.conn, "UPDATE supplier_applications SET status='rejected', decision_note=?, decided_at=? WHERE id=?", (note, engines.now_iso(), aid))
            self._event("SupplierRejected", "supplier_application", aid, f"{app['code']} {app['company_name']} rejected: {note}", "warning")
        self._audit(body.get("actor") or "reviewer", "supplier.decide", "supplier_application", aid, decision)
        out = next(x for x in self.list_supplier_applications() if x["id"] == aid)
        return {"ok": True, "application": out, "supplier": supplier}

    # ------------------------------------------------------------------ #
    # Price intelligence & alerts (WP-ASCM-003)
    # ------------------------------------------------------------------ #
    def list_price_history(self, product_id=None, limit=100):
        # data_class distinguishes synthetic seeded snapshots from future observed market feeds
        if product_id:
            return q(self.conn, "SELECT * FROM price_history WHERE product_id=? ORDER BY recorded_at DESC, id DESC LIMIT ?", (int(product_id), limit))
        return q(self.conn, "SELECT * FROM price_history ORDER BY recorded_at DESC, id DESC LIMIT ?", (limit,))

    def list_price_alerts(self, status=None):
        sql = """SELECT a.*, p.name AS product_name, p.unit, p.sku FROM price_alerts a
                 LEFT JOIN products p ON p.id = a.product_id"""
        if status:
            return q(self.conn, sql + " WHERE a.status=? ORDER BY a.created_at DESC, a.id DESC", (status,))
        return q(self.conn, sql + " ORDER BY CASE a.status WHEN 'open' THEN 0 ELSE 1 END, a.created_at DESC, a.id DESC")

    def scan_price_alerts(self):
        policies = self.policies()
        threshold = float(policies.get("price_alert_threshold_pct", 5) or 5)
        created = []
        existing = q(self.conn, "SELECT product_id, kind, new_price, title, status FROM price_alerts WHERE status='open'")
        def dup(product_id, kind, new_price, title_part=""):
            for e in existing:
                if e["product_id"] == product_id and e["kind"] == kind and (title_part and title_part in (e["title"] or "") or not title_part and e["new_price"] is not None and new_price is not None and abs(float(e["new_price"]) - float(new_price)) < 0.005):
                    return True
            return False
        now = engines.now_iso()
        today = engines.today_date()
        for o in q(self.conn, """SELECT o.*, s.name AS supplier_name, p.name AS product_name, p.unit FROM offers o
                                 JOIN suppliers s ON s.id=o.supplier_id JOIN products p ON p.id=o.product_id
                                 WHERE s.banned=0"""):
            hist = q1(self.conn, "SELECT * FROM price_history WHERE product_id=? AND supplier_id=? AND source='offer' ORDER BY recorded_at DESC, id DESC LIMIT 1", (o["product_id"], o["supplier_id"]))
            if hist and float(hist["unit_price"] or 0) > 0:
                old = float(hist["unit_price"]); new = float(o["unit_price"])
                pct = round((new - old) / old * 100.0, 2)
                if abs(pct) >= threshold and not dup(o["product_id"], "price_rise" if pct > 0 else "price_drop", new, o["supplier_name"]):
                    kind = "price_rise" if pct > 0 else "price_drop"
                    title = f"{o['supplier_name']}: {o['product_name']} {'+' if pct > 0 else ''}{pct:.1f}%"
                    sev = "warning" if pct > 0 else "success"
                    aid = insert(self.conn, "price_alerts", dict(product_id=o["product_id"], kind=kind, severity=sev, title=title,
                        message=f"{o['supplier_name']} moved {o['product_name']} from £{old:,.2f} to £{new:,.2f} ({pct:+.1f}%) vs recorded history ({hist['recorded_at'][:10]}). Source: supplier offer feed.",
                        change_pct=pct, old_price=old, new_price=new, source="offer_feed", status="open", created_at=now))
                    created.append(aid)
            exp = engines.parse_date(o.get("valid_until"))
            if exp and 0 <= (exp - today).days <= 14 and not dup(o["product_id"], "offer_expiring", None, o["supplier_name"]):
                aid = insert(self.conn, "price_alerts", dict(product_id=o["product_id"], kind="offer_expiring", severity="warning",
                    title=f"Offer expiring: {o['supplier_name']} — {o['product_name']}",
                    message=f"{o['supplier_name']}'s offer for {o['product_name']} expires {o['valid_until']} ({(exp - today).days} day(s)). Source: offer validity date.",
                    change_pct=0, old_price=None, new_price=float(o["unit_price"]), source="offer_feed", status="open", created_at=now))
                created.append(aid)
        for m in q(self.conn, """SELECT m.*, p.name AS product_name FROM market_signals m JOIN products p ON p.id=m.product_id"""):
            c30 = float(m.get("change_30d") or 0)
            if abs(c30) >= 8 and not dup(m["product_id"], "market_move", None, "market trend"):
                kind = "market_move"
                aid = insert(self.conn, "price_alerts", dict(product_id=m["product_id"], kind=kind, severity="warning" if c30 > 0 else "info",
                    title=f"Market trend: {m['product_name']} {c30:+.1f}% (30d)",
                    message=f"{m['product_name']} market index moved {c30:+.1f}% over 30 days (forecast {float(m.get('forecast_30d') or 0):+.1f}%). Source: market_signals (modelled).",
                    change_pct=c30, old_price=None, new_price=None, source="market_signals", status="open", created_at=now))
                created.append(aid)
        self._event("PriceAlertsScanned", "pricing", 0, f"Price scan complete — {len(created)} new alert(s) at ±{threshold:g}% threshold.", "info")
        self._audit("pricing", "price_alerts.scan", "pricing", 0, f"{len(created)} created")
        return {"ok": True, "created": len(created), "threshold_pct": threshold, "alerts": self.list_price_alerts("open")}

    def ack_price_alert(self, alert_id, body):
        body = body or {}
        action = str(body.get("action") or "acknowledge").lower()
        if action not in ("acknowledge", "dismiss"):
            raise ServiceError("action must be acknowledge or dismiss", 422)
        a = q1(self.conn, "SELECT * FROM price_alerts WHERE id=?", (alert_id,))
        if not a:
            raise ServiceError("Unknown price alert", 404)
        status = "acknowledged" if action == "acknowledge" else "dismissed"
        execute(self.conn, "UPDATE price_alerts SET status=?, acknowledged_at=?, acknowledged_by=? WHERE id=?",
                (status, engines.now_iso(), body.get("actor") or "user", alert_id))
        return {"ok": True, "alert": q1(self.conn, "SELECT * FROM price_alerts WHERE id=?", (alert_id,))}

    # ------------------------------------------------------------------ #
    # Ecosystem integration contracts (WP-ASCM-007/008) — honest mode
    # ------------------------------------------------------------------ #
    def list_integration_systems(self):
        out = []
        for r in q(self.conn, "SELECT * FROM ecosystem_systems ORDER BY id"):
            row = dict(r); row["capabilities"] = engines.jloads(row.get("capabilities"), [])
            out.append(row)
        return out

    def integration_contracts(self):
        return {
            "contract_version": "ascm-federation/1.0",
            "service_identity": {"service": "ai-supply-chain", "version": __import__("ascm").__version__, "tenant": "demo"},
            "principles": ["AI proposes; policy and humans authorise.", "External systems are never treated as connected without a verified endpoint.",
                           "Consequential actions (purchases, refunds, contracts, listings) require authorisation."],
            "capabilities": [
                {"code": "genesis.demand_forecast", "system": "genesis", "fallback": "deterministic local forecast from inventory usage", "consequential": False},
                {"code": "genesis.supplier_compare", "system": "genesis", "fallback": "local supplier scorecards", "consequential": False},
                {"code": "genesis.risk_assessment", "system": "genesis", "fallback": "local supplier/twin risk metrics", "consequential": False},
                {"code": "mat.material_lookup", "system": "mat", "fallback": "local product spec + certifications catalogue only", "consequential": False},
                {"code": "financial.cost_analysis", "system": "financial_ai", "fallback": "local spend summary from orders", "consequential": False},
                {"code": "agent_bridge.execute_task", "system": "agent_bridge", "fallback": "queued outbox request — NOT executed (no live Agent Bridge endpoint)", "consequential": True},
                {"code": "agent_bridge_comm.publish_event", "system": "agent_bridge_comm", "fallback": "recorded locally — not published to the comms queue", "consequential": True},
                {"code": "passive_incomes.recommerce_opportunity", "system": "passive_incomes", "fallback": "local surplus recovery options", "consequential": False},
                {"code": "blockchain.anchor_attestation", "system": "blockchain_3d", "fallback": "local audit hash only — nothing written on-chain", "consequential": True},
            ],
        }

    def ping_integration_system(self, code):
        row = q1(self.conn, "SELECT * FROM ecosystem_systems WHERE code=?", (code,))
        if not row:
            raise ServiceError("Unknown ecosystem system", 404)
        if row["repo_verified"]:
            detail = (f"Repository artefact verified ({row['language']}, {row['license']}). "
                      "No live service endpoint is configured or reachable from this deployment — integration mode: adapter_defined.")
        else:
            detail = "Repository not verified and no live endpoint configured — integration mode: adapter_defined."
        return {"ok": True, "system": code, "name": row["name"], "connected": False, "mode": "adapter_defined",
                "repo_verified": bool(row["repo_verified"]), "detail": detail,
                "contract_version": row["contract_version"], "checked_at": engines.now_iso()}

    def invoke_integration(self, body):
        body = body or {}
        code = str(body.get("capability") or "")
        system_code = str(body.get("system_code") or "")
        contracts = self.integration_contracts()["capabilities"]
        cap = next((c for c in contracts if c["code"] == code), None)
        if not cap:
            raise ServiceError("Unknown integration capability", 404)
        payload = body.get("payload") or {}
        result = None; status = "completed_local_fallback"; honest = "Local deterministic fallback — external system not contacted."
        if code == "genesis.demand_forecast":
            rows = []
            for inv in self._inventory_rows()[:5]:
                usage = float(inv["avg_daily_usage"] or 0)
                rows.append({"product": inv["product_name"], "warehouse": inv["warehouse"], "avg_daily_usage": usage,
                             "forecast_7d": engines.demand_forecast(usage, 7), "forecast_30d": engines.demand_forecast(usage, 30),
                             "days_of_cover": engines.days_of_cover(float(inv["on_hand"]) - float(inv["reserved"]), usage)})
            result = {"method": "deterministic_moving_average", "items": rows}
        elif code == "genesis.supplier_compare":
            result = {"method": "local_scorecards", "suppliers": self.list_scorecards()[:6]}
        elif code == "genesis.risk_assessment":
            result = {"method": "local_signals", "suppliers": [{"name": s["name"], "risk_score": s["risk_score"], "on_time_rate": s["on_time_rate"]} for s in q(self.conn, "SELECT name, risk_score, on_time_rate FROM suppliers ORDER BY risk_score DESC LIMIT 5")]}
        elif code == "mat.material_lookup":
            pid = payload.get("product_id")
            p = self._product(pid) if pid else None
            result = {"method": "local_catalogue_only", "material": ({"id": p["id"], "name": p["name"], "spec": p["spec"], "certifications": p["certifications"]} if p else None),
                      "note": "MAT material science database not connected."}
        elif code == "financial.cost_analysis":
            orders = q(self.conn, "SELECT COALESCE(SUM(landed_cost),0) AS total, COUNT(*) AS n FROM orders WHERE status NOT IN ('rejected','cancelled')")
            result = {"method": "local_orders_summary", "total_committed_cost": round(float(orders[0]["total"] or 0), 2), "orders": orders[0]["n"]}
        elif code == "passive_incomes.recommerce_opportunity":
            result = {"method": "local_surplus", "surplus": self.surplus_opportunities()}
        elif code in ("agent_bridge.execute_task", "agent_bridge_comm.publish_event", "blockchain.anchor_attestation"):
            status = "queued_not_executed"; honest = "Consequential external action is NOT executed — recorded in outbox only; requires an authorised live endpoint."
            result = {"queued": True, "reason": "no live endpoint configured", "capability": code, "payload_keys": sorted(list(payload.keys()))}
        else:
            status = "unavailable"; result = None
        ocode = self._next_doc("integration_outbox", "IOT")
        oid = insert(self.conn, "integration_outbox", dict(code=ocode, system_code=cap["system"], capability=code,
                     request=json.dumps(payload), response=json.dumps(result or {}), status=status, created_at=engines.now_iso()))
        self._event("IntegrationInvoked", "integration", oid, f"{ocode} {code} → {status} ({honest})", "info")
        return {"ok": True, "outbox": {"id": oid, "code": ocode, "status": status, "system": cap["system"], "capability": code},
                "status": status, "result": result, "connected": False, "honest_note": honest, "consequential": cap["consequential"],
                "inference_source": "deterministic_local_fallback", "external_inference_performed": False,
                "genesis_reasoning_used": False}

    def list_integration_outbox(self, limit=40):
        rows = q(self.conn, "SELECT * FROM integration_outbox ORDER BY id DESC LIMIT ?", (limit,))
        for r in rows:
            r["request"] = engines.jloads(r.get("request"), {}); r["response"] = engines.jloads(r.get("response"), {})
        return rows

    def reconcile_listing(self, listing_id, body):
        """Record an authorised listing reconciliation (sold / withdrawn / stale) with an external reference."""
        body = body or {}
        status = str(body.get("status") or "").lower()
        if status not in ("sold", "withdrawn", "stale"):
            raise ServiceError("status must be sold, withdrawn or stale", 422)
        l = q1(self.conn, "SELECT * FROM recommerce_listings WHERE id=?", (listing_id,))
        if not l:
            raise ServiceError("Unknown listing", 404)
        if l["status"] != "listed":
            return {"ok": False, "message": f"Listing is already {l['status']}"}
        if status == "sold" and not body.get("external_ref"):
            raise ServiceError("external_ref (marketplace sale reference) is required to mark a listing sold", 422)
        execute(self.conn, "UPDATE recommerce_listings SET status=?, reconciled_at=?, external_ref=? WHERE id=?",
                (status, engines.now_iso(), (body.get("external_ref") or "").strip() or None, listing_id))
        self._event("ListingReconciled", "recommerce", listing_id, f"{l['code']} reconciled — {status}" + (f" (external ref {body.get('external_ref')})" if body.get("external_ref") else "") + ".", "success")
        self._audit("recommerce", "listing.reconcile", "recommerce", listing_id, f"{status}")
        return {"ok": True, "listing": q1(self.conn, "SELECT * FROM recommerce_listings WHERE id=?", (listing_id,))}

    # ------------------------------------------------------------------ #
    # WP-004: product lifecycle, batch/serial tracking, recalls, allocation
    # ------------------------------------------------------------------ #
    def list_jurisdictions(self):
        return q(self.conn, "SELECT * FROM jurisdictions ORDER BY code")

    def get_product_lifecycle(self, product_id):
        product = self._product(int(product_id))
        if not product:
            raise ServiceError("Unknown product", 404)
        profile = q1(self.conn, "SELECT * FROM product_lifecycle WHERE product_id=?", (product["id"],)) or {}
        batches = q(self.conn, BATCH_ROWS + " WHERE sb.product_id=? ORDER BY sb.expiry_date, sb.id", (product["id"],))
        recalls = q(self.conn, "SELECT * FROM recalls WHERE product_id=? ORDER BY id DESC", (product["id"],))
        today = engines.today_date()
        today_s = today.isoformat()
        out_batches = []
        for b in batches:
            row = dict(b)
            exp = engines.parse_date(b.get("expiry_date"))
            row["remaining_days"] = (exp - today).days if exp else None
            row["expired"] = bool(exp and exp < today)
            row["remaining_qty"] = round(max(0.0, float(b["qty"] or 0) - float(b["reserved"] or 0)), 2)
            row["eligible_qty"], row["blocked_reason"] = engines.batch_availability(b, today)
            out_batches.append(row)
        return {
            "product": {"id": product["id"], "sku": product["sku"], "name": product["name"], "unit": product["unit"],
                        "commerce_type": product.get("commerce_type") or "materials",
                        "shelf_life_days": product.get("shelf_life_days"), "cold_chain": product.get("cold_chain")},
            "profile": profile, "batches": out_batches, "recalls": recalls,
            "open_recall": any(r["status"] == "open" for r in recalls),
            "lifecycle_fields": ["manufacture_date", "expiry_date", "best_before", "warranty_months",
                                 "service_life_months", "condition", "storage_condition", "hazmat_class",
                                 "recall_status", "end_of_life_plan"],
        }

    def list_stock_batches(self, product_id=None):
        sql = BATCH_ROWS.replace("SELECT sb.*,", "SELECT sb.*, p.name AS product_name, p.unit,") + " JOIN products p ON p.id=sb.product_id"
        rows = (q(self.conn, sql + " WHERE sb.product_id=? ORDER BY sb.expiry_date, sb.id", (int(product_id),))
                if product_id else q(self.conn, sql + " ORDER BY sb.product_id, sb.expiry_date, sb.id"))
        for row in rows:
            row["eligible_qty"], row["blocked_reason"] = engines.batch_availability(row)
        return rows

    @staticmethod
    def _batch_date(value, field):
        if value is None or value == "":
            return None
        try:
            if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
                raise ValueError(field)
        except ValueError:
            raise ServiceError(f"{field} must be an ISO date (YYYY-MM-DD)", 422)
        return value

    def add_stock_batch(self, body):
        try:
            raw_id, raw_qty = body.get("inventory_id"), body.get("qty")
            if isinstance(raw_id, bool) or isinstance(raw_qty, bool) or not (type(raw_id) is int or isinstance(raw_id, str)):
                raise ValueError("invalid inventory_id or qty")
            inv_id, qty = int(raw_id), float(raw_qty)
        except (TypeError, ValueError, OverflowError):
            raise ServiceError("inventory_id and qty are required", 422)
        if inv_id <= 0 or not math.isfinite(qty) or qty <= 0:
            raise ServiceError("inventory_id and finite qty must be greater than zero", 422)
        mfg, expiry, best = (self._batch_date(body.get(f), f) for f in ("mfg_date", "expiry_date", "best_before"))
        if (mfg and expiry and mfg > expiry) or (mfg and best and mfg > best) or (best and expiry and best > expiry):
            raise ServiceError("batch dates must be ordered manufacture, best-before, expiry", 422)
        lot = str(body.get("lot_code") or f"LOT-{engines.now_dt().strftime('%y%m%d')}-{self.random.randint(100, 999)}").strip()
        if not lot:
            raise ServiceError("lot_code must not be empty", 422)
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            inv = q1(self.conn, "SELECT * FROM inventory WHERE id=?", (inv_id,))
            if not inv:
                raise ServiceError("Unknown inventory item", 404)
            product = self._product(inv["product_id"])
            recall = q1(self.conn, """SELECT id FROM recalls WHERE product_id=? AND status='open'
                         AND (lot_code IS NULL OR lot_code=?) ORDER BY id DESC LIMIT 1""", (product["id"], lot))
            serial_no = (str(body.get("serial_no")).strip() or None) if body.get("serial_no") not in (None, "") else None
            if serial_no and q1(self.conn, "SELECT id FROM stock_batches WHERE serial_no=?", (serial_no,)):
                raise ServiceError(f"Serial number {serial_no} already exists — serials must be unique", 409)
            row = dict(inventory_id=inv["id"], product_id=product["id"], lot_code=lot, serial_no=serial_no,
                       qty=qty, reserved=0, mfg_date=mfg, expiry_date=expiry, best_before=best,
                       received_at=engines.now_iso(), condition=body.get("condition") or "new",
                       status="recalled" if recall else (body.get("status") or "available"),
                       recall_id=recall["id"] if recall else None)
            cols = ", ".join(row)
            placeholders = ", ".join("?" for _ in row)
            bid = self.conn.execute(f"INSERT INTO stock_batches ({cols}) VALUES ({placeholders})", tuple(row.values())).lastrowid
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        self._event("StockBatchAdded", "inventory", inv["id"], f"Batch {lot} — {qty:g} × {product['name']} added" + (f" (expires {expiry})" if expiry else "") + ("; blocked by open recall" if recall else "") + ".", "info")
        self._audit("warehouse", "batch.add", "stock_batch", bid, lot)
        return {"ok": True, "batch": q1(self.conn, "SELECT * FROM stock_batches WHERE id=?", (bid,)), "batch_id": bid}

    def list_recalls(self):
        return q(self.conn, """SELECT r.*, p.name AS product_name, p.unit FROM recalls r LEFT JOIN products p ON p.id=r.product_id
                               ORDER BY CASE r.status WHEN 'open' THEN 0 ELSE 1 END, r.id DESC""")

    def issue_recall(self, body):
        body = body or {}
        product = self._product(body.get("product_id"))
        if not product:
            raise ServiceError("Unknown product", 404)
        reason = str(body.get("reason") or "").strip()
        if not reason:
            raise ServiceError("reason is required for a recall", 422)
        lot_code = (str(body.get("lot_code") or "").strip() or None)
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            code = self._next_doc("recalls", "RCL")
            now = engines.now_iso()
            rid = self.conn.execute("""INSERT INTO recalls(code,product_id,lot_code,reason,severity,status,issued_at,closed_at)
                VALUES (?,?,?,?,?,'open',?,NULL)""", (code, product["id"], lot_code, reason, body.get("severity") or "high", now)).lastrowid
            if lot_code:
                affected = q(self.conn, "SELECT * FROM stock_batches WHERE product_id=? AND lot_code=? AND status='available'", (product["id"], lot_code))
            else:
                affected = q(self.conn, "SELECT * FROM stock_batches WHERE product_id=? AND status='available'", (product["id"],))
            for batch in affected:
                self.conn.execute("UPDATE reservations SET status='released' WHERE batch_id=? AND status='reserved'", (batch["id"],))
                self.conn.execute("UPDATE stock_batches SET status='recalled', recall_id=?, reserved=0 WHERE id=?", (rid, batch["id"]))
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        self._event("RecallIssued", "recall", rid,
                    f"{code} — {product['name']}{(' lot ' + lot_code) if lot_code else ''}: {len(affected)} batch(es) blocked from allocation/fulfilment. Reason: {reason}", "critical")
        self._audit("quality", "recall.issue", "recall", rid, code)
        return {"ok": True, "recall": q1(self.conn, "SELECT * FROM recalls WHERE id=?", (rid,)),
                "affected_batches": [{"id": b["id"], "lot_code": b["lot_code"], "qty": b["qty"]} for b in affected]}

    def close_recall(self, recall_id):
        r = q1(self.conn, "SELECT * FROM recalls WHERE id=?", (recall_id,))
        if not r:
            raise ServiceError("Unknown recall", 404)
        if r["status"] == "closed":
            return {"ok": False, "message": "Recall is already closed"}
        execute(self.conn, "UPDATE recalls SET status='closed', closed_at=? WHERE id=?", (engines.now_iso(), recall_id))
        self._event("RecallClosed", "recall", recall_id, f"{r['code']} closed (batches remain blocked until manually dispositioned).", "info")
        return {"ok": True, "recall": q1(self.conn, "SELECT * FROM recalls WHERE id=?", (recall_id,))}

    def _product_recalled(self, product_id):
        return bool(q1(self.conn, """SELECT 1 FROM recalls WHERE product_id=?
            AND lot_code IS NULL AND status='open' LIMIT 1""", (product_id,)))

    def _dispatch_capacity(self, inv):
        """Return free units and their lot records at this specific warehouse.

        The pre-existing inventory holds and the newer per-lot reservations
        are separate ledgers. Cap lot eligibility by the uncommitted balance.
        """
        batches = q(self.conn, BATCH_ROWS + " WHERE sb.inventory_id=? ORDER BY sb.id", (inv["id"],))
        if self._product_recalled(inv["product_id"]):
            return 0.0, batches
        if not batches and q1(self.conn, """SELECT 1 FROM recalls WHERE product_id=?
                AND status='open' LIMIT 1""", (inv["product_id"],)):
            # A lot-specific exclusion cannot be checked against untracked stock.
            return 0.0, batches
        if any(b["product_id"] != inv["product_id"] for b in batches):
            return 0.0, batches
        try:
            on_hand = float(inv["on_hand"])
            holds = [float(inv["reserved"])] + [float(b["reserved"]) for b in batches]
        except (TypeError, ValueError, OverflowError):
            return 0.0, batches
        if not all(math.isfinite(n) and n >= 0 for n in [on_hand, *holds]):
            return 0.0, batches
        free = max(0.0, on_hand - sum(holds))
        if batches:
            free = min(free, sum(engines.batch_availability(b)[0] for b in batches))
        return free, batches

    @staticmethod
    def _complete_batch_plan(plan, qty):
        # The allocator returns four decimal places. Never commit a rounded
        # shortfall or a zero-quantity reservation.
        parts = plan["allocations"]
        return (bool(parts) and not plan["shortfall"] and all(a["qty"] > 0 for a in parts)
                and math.isclose(math.fsum(a["qty"] for a in parts), qty, rel_tol=0, abs_tol=1e-9))

    def allocate_stock(self, body):
        """Atomic, strategy-driven batch allocation/reservation (FEFO default). All-or-nothing under BEGIN IMMEDIATE."""
        body = body or {}
        product = self._product(body.get("product_id"))
        if not product:
            raise ServiceError("Unknown product", 404)
        try:
            if isinstance(body.get("qty"), bool):
                raise ValueError("invalid quantity")
            qty = float(body.get("qty") or 0)
        except (TypeError, ValueError, OverflowError):
            raise ServiceError("qty must be numeric", 422)
        if not math.isfinite(qty) or qty <= 0:
            raise ServiceError("qty must be finite and greater than zero", 422)
        strategy = str(body.get("strategy") or "fefo").lower()
        if strategy not in engines.ALLOCATION_STRATEGIES:
            raise ServiceError("strategy must be fefo, fifo or lifo", 422)
        reference = body.get("reference") or "ALLOC"
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            batches, limits = [], {}
            for inv in q(self.conn, "SELECT * FROM inventory WHERE product_id=? ORDER BY id", (product["id"],)):
                limits[inv["id"]], rows = self._dispatch_capacity(inv)
                batches.extend(rows)
            plan = engines.allocate_batches(batches, qty, strategy, warehouse_limits=limits)
            if not self._complete_batch_plan(plan, qty):
                self.conn.rollback()
                return {"ok": False, "message": f"Insufficient eligible stock — allocated {plan['allocated']:g}, shortfall {plan['shortfall']:g}",
                        "plan": plan}
            codes = []
            for a in plan["allocations"]:
                changed = self.conn.execute("""UPDATE stock_batches SET reserved = MIN(qty, reserved + ?)
                    WHERE id=? AND product_id=? AND qty - reserved >= ? - 1e-9""",
                    (a["qty"], a["batch_id"], product["id"], a["qty"]))
                if changed.rowcount != 1:
                    raise ServiceError("Insufficient lot balance for reservation", 409)
                rcode = self._next_doc("reservations", "RES")
                self.conn.execute("INSERT INTO reservations (code, batch_id, product_id, qty, reference, status, created_at) VALUES (?,?,?,?,?,?,?)",
                                  (rcode, a["batch_id"], product["id"], a["qty"], reference, "reserved", engines.now_iso()))
                codes.append(rcode)
            self.conn.commit()
        except ServiceError:
            self.conn.rollback()
            raise
        except Exception:
            self.conn.rollback()
            raise
        self._event("StockAllocated", "inventory", product["id"],
                    f"{qty:g} × {product['name']} reserved via {strategy.upper()} — batches: " + ", ".join(f"{a['lot_code']}×{a['qty']:g}" for a in plan["allocations"]) + ".", "info")
        self._audit("warehouse", "stock.allocate", "product", product["id"], f"{qty:g} {strategy}")
        return {"ok": True, "strategy": strategy, "allocations": plan["allocations"], "reservation_codes": codes,
                "excluded": plan["excluded"], "requested": qty, "allocated": plan["allocated"]}

    def release_reservation(self, res_id):
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            r = q1(self.conn, "SELECT * FROM reservations WHERE id=?", (res_id,))
            if not r:
                raise ServiceError("Unknown reservation", 404)
            if r["status"] != "reserved":
                self.conn.rollback()
                return {"ok": False, "message": f"Reservation is already {r['status']}"}
            self.conn.execute("UPDATE reservations SET status='released' WHERE id=? AND status='reserved'", (res_id,))
            self.conn.execute("UPDATE stock_batches SET reserved = MAX(0, COALESCE(reserved,0) - ?) WHERE id=?", (r["qty"], r["batch_id"]))
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        self._event("ReservationReleased", "inventory", r["product_id"], f"{r['code']} released ({r['qty']:g}).", "info")
        batch_row = q1(self.conn, "SELECT inventory_id FROM stock_batches WHERE id=?", (r["batch_id"],))
        adjustments = self._reconcile_overlaps(batch_row["inventory_id"]) if batch_row else []
        return {"ok": True, "reservation": q1(self.conn, "SELECT * FROM reservations WHERE id=?", (res_id,)), "overlap_adjustments": adjustments}

    # ------------------------------------------------------------------ #
    # WP004-B: inventory commitment accounting (warehouse holds vs lot reservations)
    # ------------------------------------------------------------------ #
    def _commitment_report(self, inv_row):
        inv_id = inv_row["id"]
        physical = float(inv_row["on_hand"] or 0)
        warehouse_hold = float(inv_row["reserved"] or 0)
        batches = q(self.conn, "SELECT * FROM stock_batches WHERE inventory_id=?", (inv_id,))
        lot_reserved = round(sum(float(b["reserved"] or 0) for b in batches), 2)
        overlaps = q(self.conn, "SELECT * FROM commitment_overlaps WHERE inventory_id=? AND status='active' ORDER BY id", (inv_id,))
        verified_overlap = round(min(sum(float(o["qty"] or 0) for o in overlaps), warehouse_hold, lot_reserved), 2)
        distinct = round(warehouse_hold + lot_reserved - verified_overlap, 2)
        oversold = distinct > physical + 1e-9
        uncommitted = round(max(0.0, physical - distinct), 2)
        today_s = engines.today_date().isoformat()
        eligible = [b for b in batches if b["status"] == "available" and not b.get("recall_id")
                    and (not b.get("expiry_date") or str(b["expiry_date"])[:10] >= today_s)]
        if batches:
            eligible_unreserved = round(sum(max(0.0, float(b["qty"] or 0) - float(b["reserved"] or 0)) for b in eligible), 2)
            saleable = round(min(uncommitted, eligible_unreserved), 2)
        else:
            eligible_unreserved = None
            saleable = uncommitted
        return {
            "inventory_id": inv_id, "product_id": inv_row["product_id"], "warehouse": inv_row["warehouse"],
            "physical": round(physical, 2), "warehouse_hold": round(warehouse_hold, 2), "lot_reserved": lot_reserved,
            "verified_overlap": verified_overlap, "distinct_committed": distinct, "uncommitted": uncommitted,
            "oversold": oversold, "oversold_by": round(max(0.0, distinct - physical), 2),
            "eligible_lot_unreserved": eligible_unreserved, "saleable": saleable,
            "overlaps": overlaps,
            "batches": [{"id": b["id"], "lot_code": b["lot_code"], "qty": b["qty"], "reserved": b["reserved"],
                         "status": b["status"], "expiry_date": b.get("expiry_date")} for b in batches],
            "model": "distinct_committed = warehouse_hold + lot_reserved - verified_overlap; uncommitted = max(0, physical - distinct_committed); saleable = min(uncommitted, eligible_lot_unreserved)",
        }

    def inventory_commitments(self, inventory_id):
        inv = q1(self.conn, """SELECT i.*, p.name AS product_name, p.sku, p.unit FROM inventory i
                               JOIN products p ON p.id = i.product_id WHERE i.id=?""", (int(inventory_id),))
        if not inv:
            raise ServiceError("Unknown inventory item", 404)
        row = dict(inv)
        row.pop("product_name", None)
        rep = self._commitment_report(row)
        rep["product_name"] = inv["product_name"]
        return rep

    def list_commitment_reconciliation(self):
        rows = []
        for inv in self._inventory_rows():
            r = self._commitment_report(dict(inv))
            r["product_name"] = inv["product_name"]
            r["sku"] = inv["sku"]
            r["unit"] = inv["unit"]
            if r["warehouse_hold"] or r["lot_reserved"] or r["overlaps"] or r["oversold"]:
                rows.append(r)
        totals = {
            "physical": round(sum(r["physical"] for r in rows), 2),
            "warehouse_hold": round(sum(r["warehouse_hold"] for r in rows), 2),
            "lot_reserved": round(sum(r["lot_reserved"] for r in rows), 2),
            "verified_overlap": round(sum(r["verified_overlap"] for r in rows), 2),
            "distinct_committed": round(sum(r["distinct_committed"] for r in rows), 2),
            "uncommitted": round(sum(r["uncommitted"] for r in rows), 2),
            "saleable": round(sum(r["saleable"] for r in rows), 2),
            "oversold_items": sum(1 for r in rows if r["oversold"]),
        }
        return {"items": rows, "totals": totals, "generated_at": engines.now_iso(),
                "model": "warehouse holds and lot reservations are separate commitments; verified_overlap records explicit overlap relationships so the same commitment is never counted twice."}

    def _reconcile_overlaps(self, inventory_id):
        """Trim/release active overlaps so verified overlap never exceeds current hold or lot reservations."""
        self.conn.commit()
        self.conn.execute("BEGIN IMMEDIATE")
        adjustments = []
        try:
            inv_row = self.conn.execute("SELECT * FROM inventory WHERE id=?", (inventory_id,)).fetchone()
            if not inv_row:
                self.conn.commit()
                return []
            hold = float(inv_row["reserved"] or 0)
            batch_res = {r["id"]: float(r["reserved"] or 0) for r in self.conn.execute("SELECT id, reserved FROM stock_batches WHERE inventory_id=?", (inventory_id,)).fetchall()}
            rows = [dict(r) for r in self.conn.execute("SELECT * FROM commitment_overlaps WHERE inventory_id=? AND status='active' ORDER BY id DESC", (inventory_id,)).fetchall()]
            used = 0.0
            per_batch = {}
            for o in rows:  # newest trimmed first
                b_res = batch_res.get(o["batch_id"], 0.0)
                b_used = per_batch.get(o["batch_id"], 0.0)
                allowed = max(0.0, min(o["qty"], hold - used, b_res - b_used))
                if allowed < o["qty"] - 1e-9:
                    adjustments.append({"overlap_id": o["id"], "code": o["code"], "from": o["qty"], "to": round(allowed, 4)})
                    if allowed <= 1e-9:
                        self.conn.execute("UPDATE commitment_overlaps SET status='released', released_at=? WHERE id=?", (engines.now_iso(), o["id"]))
                    else:
                        self.conn.execute("UPDATE commitment_overlaps SET qty=? WHERE id=?", (round(allowed, 4), o["id"]))
                used += allowed
                per_batch[o["batch_id"]] = b_used + allowed
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        for a in adjustments:
            self._event("CommitmentOverlapAdjusted", "inventory", inventory_id,
                        f"{a['code']} reconciled — verified overlap {a['from']:g} → {a['to']:g} after commitment change.", "warning")
            self._audit("warehouse", "commitment.overlap.adjust", "inventory", inventory_id, f"{a['code']} {a['from']:g}->{a['to']:g}")
        return adjustments

    def set_warehouse_hold(self, inventory_id, body):
        body = body or {}
        inv = q1(self.conn, "SELECT * FROM inventory WHERE id=?", (int(inventory_id),))
        if not inv:
            raise ServiceError("Unknown inventory item", 404)
        try:
            qty = float(body.get("qty"))
        except (TypeError, ValueError):
            raise ServiceError("qty is required", 422)
        if qty < 0:
            raise ServiceError("Hold qty cannot be negative", 422)
        execute(self.conn, "UPDATE inventory SET reserved=?, updated_at=? WHERE id=?", (round(qty, 4), engines.now_iso(), inventory_id))
        adjustments = self._reconcile_overlaps(inventory_id)
        self._event("WarehouseHoldSet", "inventory", inventory_id, f"Warehouse hold set to {qty:g} (was {float(inv['reserved'] or 0):g}).", "info")
        self._audit("warehouse", "hold.set", "inventory", inventory_id, f"{qty:g}")
        rep = self.inventory_commitments(inventory_id)
        rep["overlap_adjustments"] = adjustments
        return {"ok": True, "report": rep}

    def add_commitment_overlap(self, body):
        body = body or {}
        try:
            inv = q1(self.conn, "SELECT * FROM inventory WHERE id=?", (int(body.get("inventory_id")),))
            batch = q1(self.conn, "SELECT * FROM stock_batches WHERE id=?", (int(body.get("batch_id")),))
            qty = float(body.get("qty") or 0)
        except (TypeError, ValueError):
            raise ServiceError("inventory_id, batch_id and qty are required", 422)
        if not inv or not batch:
            raise ServiceError("Unknown inventory item or batch", 404)
        if int(batch["inventory_id"]) != int(inv["id"]):
            raise ServiceError("Batch does not belong to that inventory item", 422)
        if qty <= 0:
            raise ServiceError("qty must be greater than zero", 422)
        idem = (str(body.get("idempotency_key") or "").strip() or None)
        self.conn.commit()
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            if idem:
                ex = self.conn.execute("SELECT * FROM commitment_overlaps WHERE idempotency_key=?", (idem,)).fetchone()
                if ex:
                    self.conn.commit()
                    return {"ok": True, "idempotent_replay": True, "overlap": dict(ex), "report": None}
            inv = dict(self.conn.execute("SELECT * FROM inventory WHERE id=?", (inv["id"],)).fetchone())
            batch = dict(self.conn.execute("SELECT * FROM stock_batches WHERE id=?", (batch["id"],)).fetchone())
            hold = float(inv["reserved"] or 0)
            lot_res = float(batch["reserved"] or 0)
            eb = float(self.conn.execute("SELECT COALESCE(SUM(qty),0) FROM commitment_overlaps WHERE batch_id=? AND status='active'", (batch["id"],)).fetchone()[0] or 0)
            ei = float(self.conn.execute("SELECT COALESCE(SUM(qty),0) FROM commitment_overlaps WHERE inventory_id=? AND status='active'", (inv["id"],)).fetchone()[0] or 0)
            if eb + qty > lot_res + 1e-9:
                self.conn.rollback()
                return {"ok": False, "message": f"Verified overlap cannot exceed the batch's lot reservation ({lot_res:g}; already verified {eb:g})"}
            if ei + qty > hold + 1e-9:
                self.conn.rollback()
                return {"ok": False, "message": f"Verified overlap cannot exceed the warehouse hold ({hold:g}; already verified {ei:g})"}
            code = self._next_doc("commitment_overlaps", "OVL")
            cur = self.conn.execute("INSERT INTO commitment_overlaps (code, inventory_id, batch_id, qty, note, status, idempotency_key, created_at, released_at) VALUES (?,?,?,?,?,?,?,?,?)",
                                    (code, inv["id"], batch["id"], round(qty, 4), (body.get("note") or "").strip() or None, "active", idem, engines.now_iso(), None))
            oid = cur.lastrowid
            self.conn.commit()
        except Exception:
            try:
                self.conn.rollback()
            except Exception:
                pass
            raise
        self._event("CommitmentOverlapVerified", "inventory", inv["id"],
                    f"{code}: {qty:g} units of warehouse hold verified as overlapping lot {batch['lot_code']} reservation — counted once.", "info")
        self._audit("warehouse", "commitment.overlap", "inventory", inv["id"], f"{code} {qty:g}")
        return {"ok": True, "overlap": q1(self.conn, "SELECT * FROM commitment_overlaps WHERE id=?", (oid,)),
                "report": self.inventory_commitments(inv["id"])}

    def release_commitment_overlap(self, oid):
        o = q1(self.conn, "SELECT * FROM commitment_overlaps WHERE id=?", (oid,))
        if not o:
            raise ServiceError("Unknown commitment overlap", 404)
        if o["status"] != "active":
            return {"ok": False, "message": f"Overlap is already {o['status']}"}
        execute(self.conn, "UPDATE commitment_overlaps SET status='released', released_at=? WHERE id=?", (engines.now_iso(), oid))
        self._event("CommitmentOverlapReleased", "inventory", o["inventory_id"], f"{o['code']} released ({o['qty']:g}) — overlap no longer counted.", "info")
        return {"ok": True, "overlap": q1(self.conn, "SELECT * FROM commitment_overlaps WHERE id=?", (oid,)),
                "report": self.inventory_commitments(o["inventory_id"])}

    # ------------------------------------------------------------------ #
    # WP004-C: atomic multi-line dispatch, proof of dispatch & receipt reconciliation
    # ------------------------------------------------------------------ #
    @staticmethod
    def _hash_payload(obj):
        import hashlib
        return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()

    def _dispatch_plan(self, lines, strategy):
        """Validate every line and allocate lots. Called INSIDE the write transaction (ASC-DSP-F001)."""
        errors, plan = [], []
        for idx, ln in enumerate(lines):
            try:
                inv = q1(self.conn, "SELECT * FROM inventory WHERE id=?", (int(ln.get("inventory_id")),))
                qty = float(ln.get("qty") or 0)
            except (TypeError, ValueError):
                errors.append({"line": idx + 1, "error": "inventory_id and qty are required"}); continue
            if not inv:
                errors.append({"line": idx + 1, "error": "unknown inventory item"}); continue
            if ln.get("product_id") not in (None, "") and int(ln["product_id"]) != int(inv["product_id"]):
                errors.append({"line": idx + 1, "error": "inventory item does not hold that product"}); continue
            if qty <= 0:
                errors.append({"line": idx + 1, "error": "qty must be greater than zero"}); continue
            batches = q(self.conn, "SELECT * FROM stock_batches WHERE inventory_id=?", (inv["id"],))
            if not batches:
                free = float(inv["on_hand"] or 0) - float(inv["reserved"] or 0)
                if qty > free + 1e-9:
                    errors.append({"line": idx + 1, "error": f"insufficient uncommitted stock: free {free:g}, requested {qty:g}"}); continue
                plan.append({"line": idx + 1, "inv": dict(inv), "qty": qty,
                             "allocations": [{"batch_id": None, "lot_code": None, "qty": round(qty, 4), "expiry_date": None}],
                             "product": self._product(inv["product_id"])})
                continue
            alloc = engines.allocate_batches(batches, qty, strategy)
            if alloc["shortfall"] > 1e-6:
                errors.append({"line": idx + 1, "error": f"insufficient eligible stock: allocated {alloc['allocated']:g}, shortfall {alloc['shortfall']:g}",
                               "excluded": alloc["excluded"]}); continue
            by_id = {b["id"]: b for b in batches}
            serial_err = None
            for al in alloc["allocations"]:
                bb = by_id.get(al["batch_id"])
                if bb and bb.get("serial_no"):
                    rem = float(bb["qty"] or 0) - float(bb["reserved"] or 0)
                    if abs(al["qty"] - rem) > 1e-6:
                        serial_err = f"serial-tracked batch {bb['serial_no']} must be dispatched in full ({rem:g}), not {al['qty']:g}"
            if serial_err:
                errors.append({"line": idx + 1, "error": serial_err}); continue
            plan.append({"line": idx + 1, "inv": dict(inv), "qty": qty, "allocations": alloc["allocations"],
                         "product": self._product(inv["product_id"])})
        return errors, plan

    def dispatch_stock(self, body):
        body = body or {}
        lines = body.get("lines") or []
        if not lines:
            raise ServiceError("At least one dispatch line is required", 422)
        dispatched_by = str(body.get("dispatched_by") or "warehouse").strip() or "warehouse"
        reference = str(body.get("reference") or "").strip() or None
        evidence_ref = str(body.get("evidence_ref") or "").strip() or None
        strategy = str(body.get("strategy") or "fefo").lower()
        if strategy not in engines.ALLOCATION_STRATEGIES:
            raise ServiceError("strategy must be fefo, fifo or lifo", 422)
        idem = (str(body.get("idempotency_key") or "").strip() or None)
        req_sig = sorted([(int(l.get("inventory_id") or 0), round(float(l.get("qty") or 0), 6)) for l in lines if isinstance(l, dict)])
        request_digest = self._hash_payload({"lines": req_sig, "reference": reference, "dispatched_by": dispatched_by,
                                             "evidence_ref": evidence_ref, "strategy": strategy})
        # ASC-DSP-F001: acquire the write transaction BEFORE reading, validating or allocating any stock.
        self.conn.commit()
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            if idem:
                ex = self.conn.execute("SELECT * FROM dispatch_proofs WHERE idempotency_key=?", (idem,)).fetchone()
                if ex:
                    if (ex["request_digest"] or "") != request_digest:   # ASC-DSP-F002: payload-bound idempotency
                        self.conn.rollback()
                        raise ServiceError("Idempotency key conflict: this key was already used with a different dispatch payload", 409)
                    row = dict(ex); row["lines"] = engines.jloads(ex["lines"], [])
                    self.conn.commit()
                    return {"ok": True, "idempotent_replay": True, "dispatch": row}
            errors, plan = self._dispatch_plan(lines, strategy)
            if errors:
                self.conn.rollback()
                return {"ok": False, "message": "Dispatch rejected as a whole — no stock was consumed", "errors": errors}
            now = engines.now_iso()
            dcode = self._next_doc("dispatch_proofs", "DSP")
            saved_lines = []
            for p in plan:
                inv = p["inv"]
                for a in p["allocations"]:
                    if a["batch_id"] is None:
                        continue
                    # defence in depth: conditional update inside the same transaction
                    cur = self.conn.execute("UPDATE stock_batches SET qty = MAX(0, qty - ?), status = CASE WHEN serial_no IS NOT NULL AND qty - ? <= 0 THEN 'dispatched' ELSE status END WHERE id=? AND status='available' AND qty >= ?", (a["qty"], a["qty"], a["batch_id"], a["qty"]))
                    if cur.rowcount != 1:
                        raise ServiceError(f"Line {p['line']}: batch {a['lot_code']} changed during dispatch — transaction aborted")
                self.conn.execute("UPDATE inventory SET on_hand = MAX(0, on_hand - ?), updated_at=? WHERE id=?", (p["qty"], now, inv["id"]))
                self.conn.execute("INSERT INTO stock_movements (inventory_id, type, qty, reference, reason, created_at) VALUES (?,?,?,?,?,?)",
                                  (inv["id"], "out", p["qty"], dcode, f"Dispatch {reference or dcode} — lots: " + ", ".join(f"{a['lot_code']}×{a['qty']:g}" for a in p["allocations"]), now))
                saved_lines.append({"line": p["line"], "product_id": inv["product_id"], "product_name": p["product"]["name"],
                                    "inventory_id": inv["id"], "warehouse": inv["warehouse"], "qty": p["qty"],
                                    "allocations": [{"batch_id": a["batch_id"], "lot_code": a["lot_code"], "qty": a["qty"], "expiry_date": a["expiry_date"]} for a in p["allocations"]]})
            total_qty = round(sum(p["qty"] for p in plan), 4)
            payload_hash = self._hash_payload({"lines": saved_lines, "reference": reference, "dispatched_by": dispatched_by,
                                               "evidence_ref": evidence_ref, "total_qty": total_qty})
            cur = self.conn.execute("INSERT INTO dispatch_proofs (code, reference, dispatched_by, evidence_ref, payload_hash, request_digest, lines, total_qty, status, idempotency_key, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                                    (dcode, reference, dispatched_by, evidence_ref, payload_hash, request_digest, json.dumps(saved_lines), total_qty, "dispatched", idem, now))
            did = cur.lastrowid
            self.conn.commit()
        except ServiceError:
            try:
                self.conn.rollback()
            except Exception:
                pass
            raise
        except Exception as exc:
            try:
                self.conn.rollback()
            except Exception:
                pass
            if idem:
                ex = q1(self.conn, "SELECT * FROM dispatch_proofs WHERE idempotency_key=?", (idem,))
                if ex and (ex["request_digest"] or "") == request_digest:
                    row = dict(ex); row["lines"] = engines.jloads(ex["lines"], [])
                    return {"ok": True, "idempotent_replay": True, "dispatch": row}
            raise exc
        self._event("DispatchRecorded", "dispatch", did, f"{dcode} dispatched {total_qty:g} unit(s) across {len(saved_lines)} line(s) by {dispatched_by}; proof hash {payload_hash[:12]}…", "success")
        self._audit(dispatched_by, "dispatch.record", "dispatch", did, f"{dcode} {payload_hash[:12]}")
        return {"ok": True, "dispatch": {"id": did, "code": dcode, "reference": reference, "dispatched_by": dispatched_by,
                                         "evidence_ref": evidence_ref, "payload_hash": payload_hash, "request_digest": request_digest,
                                         "lines": saved_lines, "total_qty": total_qty, "status": "dispatched", "created_at": now}}

    def record_receipt(self, dispatch_id, body):
        """ASC-DSP-F005/F006: partial/multiple receipts, payload-bound idempotency, atomic destination restocking."""
        body = body or {}
        d = q1(self.conn, "SELECT * FROM dispatch_proofs WHERE id=?", (int(dispatch_id),))
        if not d:
            raise ServiceError("Unknown dispatch", 404)
        try:
            received = float(body.get("received_qty") if body.get("received_qty") not in (None, "") else 0)
            damaged = float(body.get("damaged_qty") or 0)
            missing = float(body.get("missing_qty") or 0)
        except (TypeError, ValueError):
            raise ServiceError("received_qty, damaged_qty and missing_qty must be numeric", 422)
        if min(received, damaged, missing) < 0:
            raise ServiceError("Quantities cannot be negative", 422)
        if received + damaged + missing <= 0:
            raise ServiceError("Receipt event must contain a positive quantity", 422)
        idem = (str(body.get("idempotency_key") or "").strip() or None)
        restock_inv_id = body.get("restock_inventory_id")
        try:
            restock_int = int(restock_inv_id) if restock_inv_id not in (None, "") else None
        except (TypeError, ValueError):
            raise ServiceError("restock_inventory_id must be an integer", 422)
        req_digest = self._hash_payload({"dispatch_id": int(dispatch_id), "received": round(received, 4), "damaged": round(damaged, 4),
                                         "missing": round(missing, 4), "received_by": str(body.get("received_by") or "customer"),
                                         "condition": body.get("condition") or "as dispatched",
                                         "restock_inventory_id": restock_int})
        if idem:
            ex = q1(self.conn, "SELECT * FROM receipt_proofs WHERE idempotency_key=?", (idem,))
            if ex:
                if (ex.get("request_digest") or "") != req_digest:
                    raise ServiceError("Receipt idempotency conflict: key already used with a different receipt payload", 409)
                return {"ok": True, "idempotent_replay": True, "receipt": ex,
                        "dispatch": q1(self.conn, "SELECT id, code, status FROM dispatch_proofs WHERE id=?", (ex["dispatch_id"],))}
        if d["status"] in ("received", "discrepancy"):
            raise ServiceError(f"Dispatch {d['code']} is already closed ({d['status']})", 409)
        self.conn.commit()
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            cur_d = self.conn.execute("SELECT * FROM dispatch_proofs WHERE id=?", (int(dispatch_id),)).fetchone()
            if cur_d["status"] in ("received", "discrepancy"):
                raise ServiceError(f"Dispatch {cur_d['code']} is already closed ({cur_d['status']})", 409)
            prior = self.conn.execute("SELECT COALESCE(SUM(received_qty),0), COALESCE(SUM(damaged_qty),0), COALESCE(SUM(missing_qty),0) FROM receipt_proofs WHERE dispatch_id=?", (int(dispatch_id),)).fetchone()
            cum_r = float(prior[0] or 0) + received
            cum_d = float(prior[1] or 0) + damaged
            cum_m = float(prior[2] or 0) + missing
            total_disp = float(cur_d["total_qty"] or 0)
            cum_total = round(cum_r + cum_d + cum_m, 4)
            if cum_total > total_disp + 1e-6:
                raise ServiceError(f"Cumulative receipts {cum_total:g} would exceed dispatched quantity {total_disp:g}", 422)
            outstanding = round(total_disp - cum_total, 4)
            # destination binding: the restock destination nominated on earlier partial receipts cannot be changed
            prior_dests = {r[0] for r in self.conn.execute("SELECT DISTINCT restock_inventory_id FROM receipt_proofs WHERE dispatch_id=? AND restock_inventory_id IS NOT NULL", (int(dispatch_id),)).fetchall()}
            if prior_dests and restock_int is not None and restock_int not in prior_dests:
                raise ServiceError("Restock destination conflicts with the destination bound by an earlier receipt for this dispatch", 409)
            if prior_dests and restock_int is None and outstanding <= 1e-6:
                raise ServiceError("Final settlement must repeat the restock destination bound by earlier receipts", 409)
            if outstanding <= 1e-6:
                dt_status = "received" if (cum_d + cum_m) <= 1e-6 else "discrepancy"
                rec_status = dt_status
            else:
                dt_status = "partially_received"
                rec_status = "partially_received"
            restocked_qty = 0.0
            if outstanding <= 1e-6 and restock_int is not None and cum_r > 0:
                # ASC-DSP-F006: restock received (undamaged, non-missing) quantity only, inside the same transaction
                dest_inv = self.conn.execute("SELECT * FROM inventory WHERE id=?", (restock_int,)).fetchone()
                if not dest_inv:
                    raise ServiceError("Unknown restock destination inventory item", 404)
                restocked_qty = round(cum_r, 4)
                now_r = engines.now_iso()
                self.conn.execute("UPDATE inventory SET on_hand = on_hand + ?, updated_at=? WHERE id=?", (restocked_qty, now_r, restock_int))
                self.conn.execute("INSERT INTO stock_movements (inventory_id, type, qty, reference, reason, created_at) VALUES (?,?,?,?,?,?)",
                                  (restock_int, "in", restocked_qty, self._next_doc("receipt_proofs", "RCP"), f"Receipt restock for dispatch {cur_d['code']} (received qty only; damaged/missing excluded)", now_r))
            rcode = self._next_doc("receipt_proofs", "RCP")
            received_by = str(body.get("received_by") or "customer").strip() or "customer"
            cur = self.conn.execute("INSERT INTO receipt_proofs (code, dispatch_id, received_qty, damaged_qty, missing_qty, condition, received_by, notes, evidence_ref, status, idempotency_key, request_digest, restock_inventory_id, restocked_qty, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                    (rcode, int(dispatch_id), round(received, 4), round(damaged, 4), round(missing, 4),
                                     body.get("condition") or "as dispatched", received_by, (body.get("notes") or "").strip() or None,
                                     body.get("evidence_ref"), rec_status, idem, req_digest, restock_int, restocked_qty, engines.now_iso()))
            rid = cur.lastrowid
            self.conn.execute("UPDATE dispatch_proofs SET status=? WHERE id=?", (dt_status, int(dispatch_id)))
            self.conn.commit()
        except ServiceError:
            try:
                self.conn.rollback()
            except Exception:
                pass
            raise
        except Exception:
            try:
                self.conn.rollback()
            except Exception:
                pass
            raise
        self._event("ReceiptRecorded", "dispatch", d["id"],
                    f"{rcode} for {d['code']} — received {received:g}, damaged {damaged:g}, missing {missing:g}; outstanding {outstanding:g} ({dt_status}).",
                    "success" if dt_status == "received" else "warning")
        self._audit(received_by, "receipt.record", "dispatch", d["id"], rcode)
        return {"ok": True, "receipt": q1(self.conn, "SELECT * FROM receipt_proofs WHERE id=?", (rid,)),
                "dispatch": q1(self.conn, "SELECT id, code, status FROM dispatch_proofs WHERE id=?", (d["id"],)),
                "restocked_qty": restocked_qty,
                "cumulative": {"received": round(cum_r, 4), "damaged": round(cum_d, 4), "missing": round(cum_m, 4), "outstanding": outstanding}}

    def list_dispatches(self):
        rows = q(self.conn, "SELECT * FROM dispatch_proofs ORDER BY id DESC LIMIT 50")
        for r in rows:
            r["lines"] = engines.jloads(r.get("lines"), [])
            r["receipt"] = q1(self.conn, "SELECT * FROM receipt_proofs WHERE dispatch_id=? ORDER BY id DESC LIMIT 1", (r["id"],))
        return rows

    def commerce_summary(self):
        prod_rows = q(self.conn, "SELECT * FROM products")
        by_type: dict[str, int] = {}
        for r in prod_rows:
            ct = r.get("commerce_type") or "materials"
            by_type[ct] = by_type.get(ct, 0) + 1
        return {
            "commerce_types": [{"type": k, "count": by_type[k]} for k in sorted(by_type)],
            "channels": self.list_channels(),
            "marketplace_offers": q1(self.conn, "SELECT COUNT(*) AS c FROM marketplace_offers WHERE active=1")["c"],
            "marketplaces": [r["marketplace"] for r in q(self.conn, "SELECT DISTINCT marketplace FROM marketplace_offers ORDER BY marketplace")],
            "workers": {
                "total": q1(self.conn, "SELECT COUNT(*) AS c FROM workers")["c"],
                "available": q1(self.conn, "SELECT COUNT(*) AS c FROM workers WHERE available=1")["c"],
            },
            "delivery_services": q1(self.conn, "SELECT COUNT(*) AS c FROM delivery_services WHERE available=1")["c"],
            "sales_orders": {
                "total": q1(self.conn, "SELECT COUNT(*) AS c FROM sales_orders")["c"],
                "open": q1(self.conn, "SELECT COUNT(*) AS c FROM sales_orders WHERE status IN ('sourcing','in_progress')")["c"],
            },
            "bookings": q1(self.conn, "SELECT COUNT(*) AS c FROM labour_bookings")["c"],
            "rental_agreements": {
                "total": q1(self.conn, "SELECT COUNT(*) AS c FROM rental_agreements")["c"],
                "active": q1(self.conn, "SELECT COUNT(*) AS c FROM rental_agreements WHERE status='active'")["c"],
            },
            "subscriptions": {
                "total": q1(self.conn, "SELECT COUNT(*) AS c FROM subscriptions")["c"],
                "active": q1(self.conn, "SELECT COUNT(*) AS c FROM subscriptions WHERE status='active'")["c"],
            },
            "contracts": {
                "total": q1(self.conn, "SELECT COUNT(*) AS c FROM contracts")["c"],
                "active": q1(self.conn, "SELECT COUNT(*) AS c FROM contracts WHERE status='active' AND date(end_date) >= date('now')")["c"],
            },
            "returns": {"total": q1(self.conn, "SELECT COUNT(*) AS c FROM returns")["c"]},
            "recommerce": {
                "listings": q1(self.conn, "SELECT COUNT(*) AS c FROM recommerce_listings")["c"],
                "surplus_items": len(self.surplus_opportunities()),
                "quarantine_open": q1(self.conn, "SELECT COUNT(*) AS c FROM stock_quarantine WHERE status='quarantined'")["c"],
            },
            "price_alerts_open": q1(self.conn, "SELECT COUNT(*) AS c FROM price_alerts WHERE status='open'")["c"],
            "supplier_applications": q1(self.conn, "SELECT COUNT(*) AS c FROM supplier_applications")["c"],
        }

    # ------------------------------------------------------------------ #
    # Fulfilment options (stock / supplier / dropship / marketplace / digital / labour / transport)
    # ------------------------------------------------------------------ #
    def _all_delivery(self):
        return q(self.conn, "SELECT * FROM delivery_services WHERE available=1 ORDER BY base_cost")

    def _delivery_services_for(self, product, channel, qty):
        ct = product.get("commerce_type") or "materials"
        ds_all = self._all_delivery()
        if channel and channel.get("kind") in ("pos_local", "trade_counter"):
            return []
        if product.get("instant") or ct == "digital":
            return [d for d in ds_all if d["service_type"] == "digital"]
        if product.get("cold_chain") or ct == "food":
            return [d for d in ds_all if d["cold_chain"] and d["service_type"] in ("cold_chain", "food")]
        if ct == "labour":
            return [d for d in ds_all if d["service_type"] == "labour_visit"]
        return [d for d in ds_all if d["service_type"] in ("parcel", "same_day", "pallet", "freight")]

    def fulfilment_options(self, product_id, qty=1.0, channel_id=None, required_by=None, lat=None, lon=None):
        product = self._product(int(product_id))
        if not product:
            raise ServiceError("Unknown product", 404)
        try:
            qty = float(qty)
        except (TypeError, ValueError):
            raise ServiceError("qty must be numeric", 422)
        if qty <= 0:
            raise ServiceError("qty must be greater than zero", 422)
        channel = self._channel(channel_id)
        ct = product.get("commerce_type") or "materials"
        lat = float(lat) if lat not in (None, "") else 53.4808
        lon = float(lon) if lon not in (None, "") else -2.2426
        today = engines.today_date()
        due = engines.parse_date(required_by)
        days_avail = (due - today).days if due else None
        options = []

        def add(opt):
            opt.setdefault("eligible", True)
            opt.setdefault("excluded_reason", None)
            options.append(opt)

        # 1) Stock in a warehouse -------------------------------------------------
        if ct not in ("labour", "transport", "rental", "subscription") and not product.get("instant"):
            pickup = bool(channel and channel.get("kind") in ("pos_local", "trade_counter"))
            for i in q(self.conn, "SELECT * FROM inventory WHERE product_id=?", (product["id"],)):
                available, _ = self._dispatch_capacity(i)
                eligible = available >= qty
                reason = None if eligible else f"Insufficient stock ({available:g} available)"
                ds_list = self._delivery_services_for(product, channel, qty) if eligible else []
                del_cost, eta, del_name, co2 = 0.0, 0, ("Customer collection" if pickup else "Local delivery"), 0.0
                if not pickup and ds_list:
                    dist = 15.0
                    ds = min(ds_list, key=lambda d: d["base_cost"] + d["per_km"] * dist)
                    del_cost = round(float(ds["base_cost"]) + float(ds["per_km"]) * dist, 2)
                    eta = int(ds["speed_days"])
                    del_name = ds["name"]
                    co2 = 0.0 if product.get("instant") else round(0.55 * dist, 2) if ds["service_type"] != "digital" else 0.0
                cogs = round(qty * float(i["unit_cost"]), 2)
                fees = 0.0 if product.get("instant") else round(max(2.5, cogs * 0.02), 2)
                total = round(cogs + fees + del_cost, 2)
                add({
                    "id": f"stock-{i['id']}", "source": "stock", "title": f"Ship from {i['warehouse']}",
                    "provider": i["warehouse"], "subtitle": del_name, "unit_price": round(total / qty, 2),
                    "goods_cost": cogs, "delivery_cost": del_cost, "fees": fees, "total_cost": total,
                    "eta_days": eta, "eligible": eligible, "excluded_reason": reason, "rating": 4.6,
                    "risk": 0.04, "sustainability": 0.6, "co2_kg": co2,
                    "badges": ["In stock"] + (["Collection"] if pickup else [del_name]),
                    "detail": {"warehouse": i["warehouse"], "inventory_id": i["id"], "delivery_service": del_name,
                               "stock_available": round(available, 2)},
                })

        # candidates power supplier / dropship / marketplace / digital / labour / transport options
        cands = self._candidate_set(product, qty, required_by, lat, lon, 0.0, allow_substitutes=False)
        sup_c = sorted([c for c in cands if c.get("source") == "supplier"],
                       key=lambda c: (c.get("excluded_reason") is not None, c["landed"]["total"]))
        contract = self._contract_for(product["id"], qty)
        if contract:
            csup = q1(self.conn, "SELECT * FROM suppliers WHERE id=?", (contract["supplier_id"],)) or {}
            coff = self._contract_offer(contract, product)
            clanded = engines.landed_cost(coff, csup, qty)
            add({
                "id": f"contract-{contract['id']}", "source": "contract",
                "title": f"Call off from {contract['code']}",
                "provider": contract.get("supplier_name") or csup.get("name", "Supplier"),
                "subtitle": f"Framework price £{float(contract['unit_price']):,.2f}/{product['unit']} locked · {contract['remaining']:g} {product['unit']} remaining · ends {contract['end_date']}",
                "unit_price": round(clanded["landed_unit"], 2), "goods_cost": clanded["goods"],
                "delivery_cost": clanded["delivery"],
                "fees": round(clanded["total"] - clanded["goods"] - clanded["delivery"], 2),
                "total_cost": clanded["total"], "eta_days": clanded["eta_days"], "eligible": True,
                "excluded_reason": None, "rating": float(csup.get("rating") or 4.4),
                "risk": round(float(csup.get("risk_score") or 0.1) * 0.75, 2),
                "sustainability": float(csup.get("sustainability") or 0.5), "co2_kg": 0.66,
                "badges": ["Contract", "Price locked"],
                "detail": {"contract_id": contract["id"], "code": contract["code"],
                           "supplier_id": contract["supplier_id"], "unit_price": float(contract["unit_price"]),
                           "remaining": contract["remaining"], "end_date": contract["end_date"],
                           "landed": clanded, "eta_days": clanded["eta_days"]},
            })
        rental_spec = engines.jloads(product.get("spec"), {}) if ct == "rental" else {}
        sub_spec = engines.jloads(product.get("spec"), {}) if ct == "subscription" else {}
        for c in sup_c[:3]:
            landed = c["landed"]
            eligible = not c.get("excluded_reason")
            base_opt = {
                "unit_price": round(landed["landed_unit"], 2), "goods_cost": landed["goods"],
                "delivery_cost": landed["delivery"], "fees": round(landed["total"] - landed["goods"] - landed["delivery"], 2),
                "total_cost": landed["total"], "eta_days": c["eta_days"], "eligible": eligible,
                "excluded_reason": c.get("excluded_reason"), "rating": c["supplier"].get("rating", 4.3),
                "risk": c["supplier"].get("risk_score", 0.1), "sustainability": c["supplier"].get("sustainability", 0.5),
                "co2_kg": engines.estimate_co2(c["distance_km"] or 15, "Van"),
            }
            if ct == "rental":
                rate_unit = rental_spec.get("hire_unit") or product["unit"]
                deposit = float(rental_spec.get("deposit") or 0)
                late_fee = float(rental_spec.get("late_fee_per_day") or 0)
                start_d = (today + timedelta(days=1))
                days = max(1, int(round(qty))) * (1 if rate_unit == "day" else 7)
                ret_d = start_d + timedelta(days=days)
                opt = dict(base_opt)
                opt.update({
                    "id": f"rental-{c['offer_id']}", "source": "rental",
                    "title": f"Hire from {c['supplier']['name']}",
                    "provider": c["supplier"]["name"],
                    "subtitle": f"{qty:g} {rate_unit}(s) · deposit £{deposit:,.0f} refundable · late fee £{late_fee:,.0f}/{rate_unit} · due back {ret_d.isoformat()}",
                    "badges": ["Rental", "Refundable deposit"] + (["Cold chain"] if c["offer"].get("cold_chain") else []),
                    "detail": {"supplier_id": c["supplier_id"], "offer_id": c["offer_id"], "landed": landed,
                               "eta_days": c["eta_days"], "match": c["match_level"], "period_units": qty,
                               "rate_unit": rate_unit, "deposit": deposit, "late_fee_per_day": late_fee,
                               "start_date": start_d.isoformat(), "return_date": ret_d.isoformat()},
                })
                add(opt)
                continue
            if ct == "subscription":
                interval = sub_spec.get("interval") or "monthly"
                opt = dict(base_opt)
                opt.update({
                    "id": f"sub-{c['offer_id']}", "source": "subscription",
                    "title": f"Subscribe via {c['supplier']['name']}",
                    "provider": c["supplier"]["name"],
                    "subtitle": f"{str(interval).title()} delivery · {qty:g} × {product['unit']} per delivery · £{landed['total']:,.2f} per delivery",
                    "badges": ["Subscription", str(interval).title()],
                    "detail": {"supplier_id": c["supplier_id"], "offer_id": c["offer_id"], "landed": landed,
                               "eta_days": c["eta_days"], "match": c["match_level"], "interval": interval,
                               "qty_per_delivery": qty},
                })
                add(opt)
                continue
            add({
                "id": f"supplier-{c['offer_id']}", "source": "supplier",
                "title": f"Order from {c['supplier']['name']}",
                "provider": c["supplier"]["name"], "subtitle": f"Purchase order · ETA {c['eta_days']}d",
                **base_opt,
                "badges": ["Supplier"] + (["Cold chain"] if c["offer"].get("cold_chain") else []),
                "detail": {"supplier_id": c["supplier_id"], "offer_id": c["offer_id"], "landed": landed,
                           "eta_days": c["eta_days"], "match": c["match_level"]},
            })
            if eligible and ct in ("retail", "materials", "food") and not product.get("instant"):
                if product.get("cold_chain") and not c["offer"].get("cold_chain"):
                    continue
                ds_fee = 3.50
                add({
                    "id": f"dropship-{c['offer_id']}", "source": "dropship",
                    "title": f"Dropship direct from {c['supplier']['name']}",
                    "provider": c["supplier"]["name"], "subtitle": "Supplier ships straight to the customer",
                    "unit_price": round((landed["total"] + ds_fee) / qty, 2), "goods_cost": landed["goods"],
                    "delivery_cost": round(landed["delivery"] + ds_fee, 2),
                    "fees": round(landed["total"] - landed["goods"] - landed["delivery"], 2),
                    "total_cost": round(landed["total"] + ds_fee, 2), "eta_days": c["eta_days"] + 1,
                    "eligible": True, "excluded_reason": None, "rating": c["supplier"].get("rating", 4.3),
                    "risk": round(min(1.0, float(c["supplier"].get("risk_score", 0.1)) + 0.04), 2),
                    "sustainability": c["supplier"].get("sustainability", 0.5),
                    "co2_kg": engines.estimate_co2(c["distance_km"] or 15, "Van"),
                    "badges": ["Dropship"],
                    "detail": {"supplier_id": c["supplier_id"], "offer_id": c["offer_id"], "dropship_fee": ds_fee},
                })

        for c in cands:
            if c.get("source") != "marketplace":
                continue
            m = c.get("meta") or {}
            price = float(m.get("price") or c["offer"]["unit_price"])
            shipping = float(m.get("shipping_cost") or 0)
            total = round(price * qty + shipping, 2)
            rating = float(m.get("rating") or 4.4)
            add({
                "id": f"market-{c['source_id']}", "source": "marketplace",
                "title": f"Buy from {m.get('marketplace')} — {m.get('seller')}",
                "provider": m.get("marketplace"), "subtitle": f"{m.get('title') or product['name']} · {int(m.get('delivery_days') or 0)}d delivery",
                "unit_price": round(total / qty, 2), "goods_cost": round(price * qty, 2),
                "delivery_cost": shipping, "fees": 0.0, "total_cost": total,
                "eta_days": int(m.get("delivery_days") or 0), "eligible": not c.get("excluded_reason"),
                "excluded_reason": c.get("excluded_reason"), "rating": rating,
                "risk": round(max(0.04, (5.0 - rating) * 0.06), 2), "sustainability": 0.42,
                "co2_kg": 0.0 if product.get("instant") else 0.66,
                "badges": ["Marketplace"] + (["Fast"] if m.get("fast") else []) + (["Cold chain"] if m.get("cold_chain") else []),
                "detail": {"marketplace": m.get("marketplace"), "seller": m.get("seller"),
                           "marketplace_offer_id": c["source_id"], "rating": m.get("rating"),
                           "reviews": m.get("reviews"), "supplier_id": c.get("supplier_id")},
            })

        if product.get("instant") or ct == "digital":
            dig = [c for c in sup_c if not c.get("excluded_reason")]
            for c in dig[:1]:
                total = round(c["landed"]["total"], 2)
                add({
                    "id": f"digital-{c['offer_id']}", "source": "digital", "title": "Instant digital delivery",
                    "provider": c["supplier"]["name"],
                    "subtitle": "Licence / download delivered immediately — no shipping",
                    "unit_price": round(total / qty, 2), "goods_cost": c["landed"]["goods"],
                    "delivery_cost": 0.0, "fees": round(total - c["landed"]["goods"], 2),
                    "total_cost": total, "eta_days": 0, "eligible": True, "excluded_reason": None,
                    "rating": c["supplier"].get("rating", 4.6), "risk": 0.03, "sustainability": 0.8,
                    "co2_kg": 0.0, "badges": ["Digital", "Instant"],
                    "detail": {"supplier_id": c["supplier_id"], "offer_id": c["offer_id"], "licence": True},
                })

        for c in cands:
            if c.get("source") != "worker":
                continue
            w = c.get("meta") or {}
            landed = c["landed"]
            rating = float(w.get("rating") or 4.5)
            add({
                "id": f"labour-{c['source_id']}", "source": "labour",
                "title": f"{w.get('name')} — {w.get('trade')}", "provider": w.get("name"),
                "subtitle": f"★ {rating:.1f} · {int(w.get('completed_jobs') or 0)} jobs · {w.get('city')} · £{float(w.get('day_rate') or 0):,.2f}/day",
                "unit_price": round(landed["landed_unit"], 2), "goods_cost": landed["goods"],
                "delivery_cost": landed["delivery"],
                "fees": round(landed["total"] - landed["goods"] - landed["delivery"], 2),
                "total_cost": landed["total"], "eta_days": c["eta_days"], "eligible": not c.get("excluded_reason"),
                "excluded_reason": c.get("excluded_reason"), "rating": rating,
                "risk": round(max(0.05, (5.0 - rating) * 0.06), 2), "sustainability": 0.55,
                "co2_kg": round(0.55 * (c.get("distance_km") or 0), 1),
                "badges": ["Labour"] + list((w.get("certifications") or [])[:2]),
                "detail": {"worker_id": c["source_id"], "skills": w.get("skills") or [],
                           "certifications": w.get("certifications") or [], "day_rate": w.get("day_rate"),
                           "trade": w.get("trade")},
            })

        for c in cands:
            if c.get("source") != "delivery":
                continue
            ds = c.get("meta") or {}
            landed = c["landed"]
            add({
                "id": f"transport-{c['source_id']}", "source": "transport",
                "title": ds.get("name") or "Delivery service", "provider": ds.get("carrier") or ds.get("name"),
                "subtitle": f"{str(ds.get('service_type') or '').replace('_', ' ').title()} · ETA {c['eta_days']}d · up to {float(ds.get('capacity_kg') or 0):g} kg",
                "unit_price": round(landed["landed_unit"], 2), "goods_cost": landed["goods"],
                "delivery_cost": 0.0, "fees": round(landed["total"] - landed["goods"], 2),
                "total_cost": landed["total"], "eta_days": c["eta_days"], "eligible": not c.get("excluded_reason"),
                "excluded_reason": c.get("excluded_reason"), "rating": 4.5, "risk": 0.1, "sustainability": 0.55,
                "co2_kg": round(float(ds.get("co2_per_km") or 0.3) * 15, 1),
                "badges": ["Delivery service"] + (["Cold chain"] if ds.get("cold_chain") else []),
                "detail": {"delivery_service_id": c["source_id"], "carrier": ds.get("carrier"),
                           "service_type": ds.get("service_type")},
            })

        if self._product_recalled(product["id"]):
            for option in options:
                option.update(eligible=False, excluded_reason="Open product recall")
                option["badges"] = ["Recall hold"]
        scored = engines.score_fulfilment_options(options, days_available=days_avail)
        eligible = [o for o in scored if o.get("eligible")]
        recommended = eligible[0] if eligible else None
        if recommended:
            recommended["recommended"] = True
        try:
            advice = self.price_advice(product["id"], qty, required_by)
        except Exception:
            advice = None
        return {
            "product": product, "qty": qty, "channel": channel, "required_by": required_by,
            "generated_at": engines.now_iso(), "days_available": days_avail,
            "options": scored, "eligible_count": len(eligible), "recommended": recommended,
            "channel_fee_pct": float(channel.get("fee_pct") or 0) if channel else None,
            "advice": advice,
        }

    # ------------------------------------------------------------------ #
    # Sales orders (unified across channels)
    # ------------------------------------------------------------------ #
    def _next_so(self):
        year = engines.now_dt().year
        mx = 0
        for r in q(self.conn, "SELECT code FROM sales_orders WHERE code LIKE ?", (f"SO-{year}-%",)):
            try:
                mx = max(mx, int(r["code"].rsplit("-", 1)[1]))
            except (ValueError, IndexError):
                pass
        return f"SO-{year}-{mx + 1:04d}"

    def _so_item_view(self, it, product=None):
        p = product or self._product(it["product_id"]) or {}
        opt = engines.jloads(it.get("option"), {})
        row = dict(it)
        row.update({"product_name": p.get("name"), "unit": p.get("unit"),
                    "commerce_type": p.get("commerce_type") or "materials", "option": opt,
                    "margin": round(float(it.get("unit_price") or 0) * float(it.get("qty") or 0) - float(it.get("cost") or 0), 2)
                    if it.get("cost") is not None else None})
        return row

    def _sales_order_detail(self, order_id):
        o = q1(self.conn, "SELECT * FROM sales_orders WHERE id=?", (order_id,))
        if not o:
            return None
        ch = q1(self.conn, "SELECT * FROM channels WHERE id=?", (o["channel_id"],)) or {}
        items = []
        for raw in q(self.conn, "SELECT * FROM sales_order_items WHERE sales_order_id=? ORDER BY id", (order_id,)):
            p = self._product(raw["product_id"]) or {}
            it = self._so_item_view(raw, p)
            if raw["status"] == "sourcing":
                if not it["option"]:
                    try:
                        fo = self.fulfilment_options(p["id"], float(raw["qty"]), ch.get("id"))
                        rec = fo.get("recommended")
                        if rec:
                            it["option"] = {k: rec.get(k) for k in ("id", "source", "title", "provider", "subtitle", "total_cost", "eta_days", "badges", "score", "detail")}
                    except Exception:
                        pass
                it["preview"] = it["option"] or None
            items.append(it)
        row = dict(o)
        row["plan"] = engines.jloads(o.get("plan"), {})
        row.update({"channel_name": ch.get("name"), "channel_kind": ch.get("kind"),
                    "fee_pct": ch.get("fee_pct"), "items": items, "item_count": len(items)})
        return row

    def list_sales_orders(self):
        return q(self.conn, """
            SELECT so.*, c.name AS channel_name, c.kind AS channel_kind, c.fee_pct AS fee_pct,
              (SELECT COUNT(*) FROM sales_order_items i WHERE i.sales_order_id = so.id) AS item_count
            FROM sales_orders so LEFT JOIN channels c ON c.id = so.channel_id
            ORDER BY so.created_at DESC, so.id DESC""")

    def create_sales_order(self, body):
        channel = self._channel(body.get("channel_id"))
        if not channel:
            raise ServiceError("A valid channel_id is required", 422)
        items_in = body.get("items") or []
        if not items_in:
            raise ServiceError("At least one item is required", 422)
        customer = str(body.get("customer_name") or "Walk-in customer").strip() or "Walk-in customer"
        ctype = body.get("customer_type") or "consumer"
        priority = body.get("priority") or "medium"
        prepared = []
        subtotal = 0.0
        for it in items_in:
            product = self._product(it.get("product_id"))
            if not product:
                raise ServiceError(f"Unknown product {it.get('product_id')}", 404)
            try:
                qty = float(it.get("qty"))
            except (TypeError, ValueError):
                raise ServiceError("Each item needs a numeric qty", 422)
            if qty <= 0:
                raise ServiceError("Each item needs a qty greater than zero", 422)
            unit_price = it.get("unit_price")
            if unit_price in (None, ""):
                unit_price = product.get("sale_price")
            if unit_price in (None, "") or float(unit_price) <= 0:
                raise ServiceError(f"A unit price is required for {product['name']}", 422)
            unit_price = round(float(unit_price), 2)
            subtotal += unit_price * qty
            prepared.append((product, qty, unit_price, it.get("required_by") or body.get("required_by")))
        fee_pct = float(channel.get("fee_pct") or 0)
        subtotal = round(subtotal, 2)
        fee = round(subtotal * fee_pct, 2)
        code = self._next_so()
        so_id = insert(self.conn, "sales_orders", dict(
            code=code, channel_id=channel["id"], customer_name=customer, customer_type=ctype,
            status="sourcing", priority=priority, subtotal=subtotal, channel_fee=fee, total_cost=0.0,
            margin=round(subtotal - fee, 2), note=(body.get("note") or "").strip() or None, plan="{}",
            created_at=engines.now_iso(), fulfilled_at=None))
        for product, qty, unit_price, req_by in prepared:
            rec = None
            try:
                fo = self.fulfilment_options(product["id"], qty, channel["id"], req_by)
                rec = fo.get("recommended")
            except Exception:
                rec = None
            snap = {k: rec.get(k) for k in ("id", "source", "title", "provider", "subtitle", "unit_price",
                                            "total_cost", "eta_days", "badges", "detail", "score") if k in rec} if rec else {}
            insert(self.conn, "sales_order_items", dict(
                sales_order_id=so_id, product_id=product["id"], qty=qty, unit_price=unit_price,
                status="sourcing", option_source=(rec or {}).get("source"), option_title=(rec or {}).get("title"),
                cost=(rec or {}).get("total_cost"), option=json.dumps(snap), ref=None, created_at=engines.now_iso()))
        self._event("SalesOrderCreated", "sales_order", so_id,
                    f"{code} created on {channel['name']} for {customer} — {len(prepared)} item(s), £{subtotal:,.2f}.", "info")
        self._audit("sales", "sales_order.create", "sales_order", so_id, code)
        return self._sales_order_detail(so_id)

    # -- fulfilment execution ------------------------------------------------
    def _create_sales_shipment(self, so, product, opt, mode, origin, carrier, eta_days,
                               digital=False, eta_date_override=None, qty=1.0, *, commit=True):
        eta = eta_date_override or (engines.now_dt() + timedelta(days=int(eta_days))).date().isoformat()
        distance = 0.0 if digital else 14.0
        weight = 0.0 if digital else max(0.5, round(qty * 3.0, 1))
        co2 = 0.0 if digital else engines.estimate_co2(distance, mode if mode in SHIPMENT_MODE_KEYS else ("Pallet freight" if mode == "Pallet freight" else "Van"))
        tracking = ("DIG-" if digital else "SO-") + f"{so['id']:04d}-{self.random.randint(100, 999)}"
        status = "delivered" if digital else "scheduled"
        sid = insert(self.conn, "shipments", dict(
            tracking_no=tracking, order_id=None, supplier_id=None, project_id=None, carrier=carrier, mode=mode,
            origin=origin, destination=so["customer_name"], status=status, distance_km=distance,
            weight_kg=weight, cost=round(float(opt.get("delivery_cost") or 0), 2), co2_kg=co2,
            progress=1.0 if digital else 0.0, eta=eta, delay_reason=None, created_at=engines.now_iso()), commit=commit)
        return q1(self.conn, "SELECT * FROM shipments WHERE id=?", (sid,))

    def _dispatch_stock_line(self, so, it, product, channel, opt, qty):
        """Consume eligible stock once, with shipment, trace and line in one write."""
        inventory_id = (opt.get("detail") or {}).get("inventory_id")
        if (not math.isfinite(qty) or qty <= 0 or type(inventory_id) is not int
                or opt.get("id") != f"stock-{inventory_id}" or not opt.get("eligible")):
            raise ServiceError("Invalid stock selection", 409)
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            now = engines.now_iso()
            line = q1(self.conn, """SELECT i.qty FROM sales_order_items i
                JOIN sales_orders o ON o.id=i.sales_order_id
                WHERE i.id=? AND o.id=? AND i.product_id=? AND i.status='sourcing'
                AND o.status NOT IN ('cancelled','fulfilled')""", (it["id"], so["id"], product["id"]))
            inv = q1(self.conn, "SELECT * FROM inventory WHERE id=? AND product_id=?",
                     (inventory_id, product["id"]))
            if not line or line["qty"] != qty or not inv:
                raise ServiceError("Sales line or stock selection has changed", 409)
            available, batches = self._dispatch_capacity(inv)
            if available < qty:
                raise ServiceError("Stock no longer eligible at selected warehouse", 409)

            allocations = []
            if batches:
                plan = engines.allocate_batches(batches, qty, "fefo")
                if not self._complete_batch_plan(plan, qty):
                    raise ServiceError("Cannot fulfil exact quantity from eligible lots", 409)
                allocations = plan["allocations"]
                serials = {b["id"]: b["serial_no"] for b in batches}
                for part in allocations:
                    part["serial_no"] = serials[part["batch_id"]]
                    changed = self.conn.execute("""UPDATE stock_batches SET qty=MAX(reserved, qty-?)
                        WHERE id=? AND inventory_id=? AND product_id=? AND status='available'
                        AND qty-reserved >= ? - 1e-9""",
                        (part["qty"], part["batch_id"], inventory_id, product["id"], part["qty"]))
                    if changed.rowcount != 1:
                        raise ServiceError("Insufficient free lot balance", 409)
            changed = self.conn.execute("""UPDATE inventory SET on_hand=on_hand-?, updated_at=?
                WHERE id=? AND product_id=? AND on_hand-reserved >= ?""",
                (qty, now, inventory_id, product["id"], qty))
            if changed.rowcount != 1:
                raise ServiceError("Insufficient free inventory", 409)
            movement = insert(self.conn, "stock_movements", dict(
                inventory_id=inventory_id, type="out", qty=qty, reference=so["code"],
                reason=f"Sales order {so['code']} ({channel.get('name', '')})", created_at=now), commit=False)
            status, ref, eta = "fulfilled", "Collected in store", None
            if channel.get("kind") not in ("pos_local", "trade_counter"):
                mode = "Pallet freight" if qty >= 8 else "Van"
                ship = self._create_sales_shipment(so, product, opt, mode, inv["warehouse"],
                    f"{str(inv['warehouse']).split('—')[0].strip()} van",
                    int(opt.get("eta_days") or 0), qty=qty, commit=False)
                status, ref, eta = "scheduled", ship["tracking_no"], ship["eta"]
            trace = {"inventory_id": inventory_id, "stock_movement_id": movement,
                     "warehouse": inv["warehouse"], "lot_allocations": allocations}
            snap = {k: opt.get(k) for k in ("id", "source", "title", "provider", "subtitle",
                    "unit_price", "total_cost", "eta_days", "badges", "score", "score_components")}
            snap["detail"] = {**opt["detail"], **trace}
            cost = round(float(opt["total_cost"]), 2)
            line_change = self.conn.execute("""UPDATE sales_order_items SET status=?, option_source='stock',
                option_title=?, cost=?, option=?, ref=? WHERE id=? AND status='sourcing'""",
                (status, opt["title"], cost, json.dumps(snap), ref, it["id"]))
            if line_change.rowcount != 1:
                raise ServiceError("Sales line already processed", 409)
            insert(self.conn, "audit_log", dict(actor="sales", action="stock.dispatch",
                entity_type="sales_order_item", entity_id=it["id"], detail=json.dumps(trace),
                created_at=now), commit=False)
        return {"item_id": it["id"], "ok": True, "status": status, "source": "stock",
                "title": opt["title"], "cost": cost, "ref": ref, "eta": eta, **trace}

    def _execute_fulfilment(self, so, it, product, channel, opt, qty=None):
        now = engines.now_iso()
        source = opt["source"]
        detail = opt.get("detail") or {}
        qty = float(it["qty"]) if qty is None else float(qty)
        cost = round(float(opt.get("total_cost") or 0), 2)
        snap = json.dumps({k: opt.get(k) for k in ("id", "source", "title", "provider", "subtitle", "unit_price",
                                                   "total_cost", "eta_days", "badges", "detail", "score", "score_components")})
        ref, status, eta_date = "", "fulfilled", None
        carrier_mode = "Van"
        if source == "stock":
            return self._dispatch_stock_line(so, it, product, channel, opt, qty)
        if self._product_recalled(product["id"]):
            raise ServiceError("Open product recall", 409)
        if source == "contract":
            crow = q1(self.conn, """SELECT c.*, s.name AS supplier_name FROM contracts c
                                    JOIN suppliers s ON s.id = c.supplier_id WHERE c.id=?""", (detail.get("contract_id"),))
            if not crow:
                return {"item_id": it["id"], "ok": False, "message": "Contract not found", "cost": 0.0, "status": "sourcing"}
            contract = self._contract_view(crow)
            if contract["effective_status"] != "active":
                return {"item_id": it["id"], "ok": False, "message": f"Contract is {contract['effective_status']}", "cost": 0.0, "status": "sourcing"}
            if qty > contract["remaining"] + 1e-9:
                return {"item_id": it["id"], "ok": False, "message": f"Only {contract['remaining']:g} remaining on {crow['code']}", "cost": 0.0, "status": "sourcing"}
            sup = q1(self.conn, "SELECT * FROM suppliers WHERE id=?", (crow["supplier_id"],))
            offer = self._contract_offer(contract, product)
            landed = engines.landed_cost(offer, sup, qty)
            total = round(landed["total"], 2)
            breakdown = dict(landed)
            breakdown["total"] = total
            breakdown["source"] = "contract"
            breakdown["contract"] = crow["code"]
            pol = engines.evaluate_policy(total, sup, "EXACT", self.policies(), today_spend=self._today_spend())
            if pol["decision"] == "BLOCKED":
                return {"item_id": it["id"], "ok": False, "message": "Blocked by policy: " + "; ".join(pol["reasons"]), "cost": 0.0, "status": "sourcing"}
            po = self._next_po()
            ste = "approved" if pol["decision"] == "AUTO_APPROVED" else "pending_approval"
            eta_iso = (engines.now_dt() + timedelta(days=2)).date().isoformat()
            order_id = insert(self.conn, "orders", dict(
                po_number=po, rfq_id=None, bid_id=None, requirement_id=None, project_id=None,
                supplier_id=crow["supplier_id"], product_id=product["id"], qty=qty,
                unit_price=crow["unit_price"], landed_cost=total, landed_breakdown=json.dumps(breakdown),
                match_level="EXACT", status=ste, approval_required=1 if ste == "pending_approval" else 0,
                approved_by="policy: auto-approved" if ste == "approved" else None, created_at=now, eta=eta_iso,
                contract_id=crow["id"],
                notes=f"Call-off against {crow['code']} from {so['code']} — {qty:g} {product['unit']} at locked £{float(crow['unit_price']):,.2f}."))
            new_called = round(float(crow["called_off_qty"] or 0) + qty, 2)
            new_status = "exhausted" if new_called >= float(crow["committed_qty"] or 0) - 1e-9 else "active"
            execute(self.conn, "UPDATE contracts SET called_off_qty=?, status=? WHERE id=?",
                    (new_called, new_status, crow["id"]))
            if ste == "approved":
                ship = self._create_sales_shipment(so, product, opt, "Pallet freight" if qty >= 8 else "Van",
                                                   sup["city"], f"{str(sup['name']).split()[0]} Fleet", 2, False, eta_iso, qty)
                status = "ordered"
                ref = f"{crow['code']} · {po} · {ship['tracking_no']}"
            else:
                self._approval_row(order_id, "; ".join(pol["reasons"]), "Contract agent")
                status = "awaiting_approval"
                ref = f"{crow['code']} · {po}"
            eta_date = eta_iso
            cost = total
            self._event("ContractCalledOff", "contract", crow["id"],
                        f"{crow['code']} called off for {so['code']} — {qty:g} {product['unit']} at £{float(crow['unit_price']):,.2f} ({new_called:g}/{float(crow['committed_qty']):g} used).",
                        "success" if ste == "approved" else "warning")
        elif source in ("rental", "subscription"):
            sup = q1(self.conn, "SELECT * FROM suppliers WHERE id=?", (detail.get("supplier_id"),))
            offer = q1(self.conn, "SELECT * FROM offers WHERE id=?", (detail.get("offer_id"),))
            if not sup or not offer:
                return {"item_id": it["id"], "ok": False, "message": "Supplier offer unavailable", "cost": 0.0, "status": "sourcing"}
            landed = engines.landed_cost(offer, sup, qty)
            total = round(landed["total"], 2)
            breakdown = dict(landed)
            breakdown["total"] = total
            breakdown["source"] = source
            pol = engines.evaluate_policy(total, sup, "EXACT", self.policies(), today_spend=self._today_spend())
            if pol["decision"] == "BLOCKED":
                return {"item_id": it["id"], "ok": False, "message": "Blocked by policy: " + "; ".join(pol["reasons"]), "cost": 0.0, "status": "sourcing"}
            po = self._next_po()
            ste = "approved" if pol["decision"] == "AUTO_APPROVED" else "pending_approval"
            spec = engines.jloads(product.get("spec"), {})
            if source == "rental":
                rate_unit = spec.get("hire_unit") or product["unit"]
                start_dt = engines.now_dt() + timedelta(days=1)
                days = max(1, int(round(qty))) * (1 if rate_unit == "day" else 7)
                ret = (start_dt + timedelta(days=days)).date().isoformat()
                deposit = round(float(spec.get("deposit") or 0), 2)
                start_iso = start_dt.date().isoformat()
                order_id = insert(self.conn, "orders", dict(
                    po_number=po, rfq_id=None, bid_id=None, requirement_id=None, project_id=None, supplier_id=sup["id"],
                    product_id=product["id"], qty=qty, unit_price=offer["unit_price"], landed_cost=total,
                    landed_breakdown=json.dumps(breakdown), match_level="EXACT", status=ste,
                    approval_required=1 if ste == "pending_approval" else 0,
                    approved_by="policy: auto-approved" if ste == "approved" else None, created_at=now, eta=start_iso,
                    notes=f"Rental hire for {so['code']} — {qty:g} {rate_unit}(s), due back {ret}"))
                next_id = (q1(self.conn, "SELECT COALESCE(MAX(id), 0) AS m FROM rental_agreements")["m"]) + 1
                ra_code = f"RA-{engines.now_dt().year}-{next_id:04d}"
                ra_id = insert(self.conn, "rental_agreements", dict(
                    code=ra_code, sales_order_id=so["id"], product_id=product["id"], supplier_id=sup["id"],
                    customer_name=so["customer_name"], qty=qty, rate_unit=rate_unit,
                    rate=round(float(it["unit_price"]), 2), deposit=deposit, start_date=start_iso,
                    return_date=ret, status="active" if ste == "approved" else "pending_approval",
                    late_fee=0.0, created_at=now, returned_at=None))
                if ste == "approved":
                    ship = self._create_sales_shipment(so, product, opt, "Hire delivery", sup["city"],
                                                       f"{str(sup['name']).split()[0]} Hire", 1, eta_date_override=start_iso, qty=qty)
                    ref = f"{ra_code} · {po} · {ship['tracking_no']}"
                    status = "scheduled"
                else:
                    self._approval_row(order_id, "; ".join(pol["reasons"]), "Rental agent")
                    ref = f"{ra_code} · {po}"
                    status = "awaiting_approval"
                eta_date = ret
                self._event("RentalBooked", "rental", ra_id,
                            f"{ra_code} {'active' if ste == 'approved' else 'pending approval'} — {product['name']} for {qty:g} {rate_unit}(s), due back {ret}, deposit £{deposit:,.2f}.",
                            "info" if ste == "approved" else "warning")
            else:
                interval = spec.get("interval") or "monthly"
                eta_iso = (engines.now_dt() + timedelta(days=int(breakdown["eta_days"]))).date().isoformat()
                order_id = insert(self.conn, "orders", dict(
                    po_number=po, rfq_id=None, bid_id=None, requirement_id=None, project_id=None, supplier_id=sup["id"],
                    product_id=product["id"], qty=qty, unit_price=offer["unit_price"], landed_cost=total,
                    landed_breakdown=json.dumps(breakdown), match_level="EXACT", status=ste,
                    approval_required=1 if ste == "pending_approval" else 0,
                    approved_by="policy: auto-approved" if ste == "approved" else None, created_at=now, eta=eta_iso,
                    notes=f"Subscription first delivery for {so['code']} — {product['name']}"))
                next_id = (q1(self.conn, "SELECT COALESCE(MAX(id), 0) AS m FROM subscriptions")["m"]) + 1
                sub_code = f"SUB-{engines.now_dt().year}-{next_id:04d}"
                sub_id = insert(self.conn, "subscriptions", dict(
                    code=sub_code, sales_order_id=so["id"], customer_name=so["customer_name"],
                    product_id=product["id"], supplier_id=sup["id"], qty=qty,
                    unit_price=round(float(it["unit_price"]), 2), interval=interval, next_delivery=eta_iso,
                    status="active" if ste == "approved" else "pending_approval", deliveries=1, created_at=now))
                if ste == "approved":
                    ship = self._create_sales_shipment(so, product, opt, "Van", sup["city"],
                                                       f"{str(sup['name']).split()[0]} Fleet", int(breakdown["eta_days"]), qty=qty)
                    ref = f"{sub_code} · {po} · {ship['tracking_no']}"
                    status = "scheduled"
                else:
                    self._approval_row(order_id, "; ".join(pol["reasons"]), "Subscription agent")
                    ref = f"{sub_code} · {po}"
                    status = "awaiting_approval"
                eta_date = eta_iso
                self._event("SubscriptionCreated", "subscription", sub_id,
                            f"{sub_code} {'active' if ste == 'approved' else 'pending approval'} — {product['name']} for {so['customer_name']}, {interval}, next delivery {eta_iso}.",
                            "info" if ste == "approved" else "warning")
            cost = total
        elif source in ("supplier", "dropship"):
            sup = q1(self.conn, "SELECT * FROM suppliers WHERE id=?", (detail.get("supplier_id"),))
            offer = q1(self.conn, "SELECT * FROM offers WHERE id=?", (detail.get("offer_id"),))
            if not sup or not offer:
                return {"item_id": it["id"], "ok": False, "message": "Supplier offer unavailable", "cost": 0.0, "status": "sourcing"}
            landed = engines.landed_cost(offer, sup, qty)
            extra = 3.5 if source == "dropship" else 0.0
            total = round(landed["total"] + extra, 2)
            breakdown = dict(landed)
            breakdown["dropship_fee"] = extra
            breakdown["total"] = total
            pol = engines.evaluate_policy(total, sup, "EXACT", self.policies(), today_spend=self._today_spend())
            if pol["decision"] == "BLOCKED":
                return {"item_id": it["id"], "ok": False, "message": "Blocked by policy: " + "; ".join(pol["reasons"]), "cost": 0.0, "status": "sourcing"}
            po = self._next_po()
            ste = "approved" if pol["decision"] == "AUTO_APPROVED" else "pending_approval"
            eta = (engines.now_dt() + timedelta(days=int(breakdown["eta_days"]))).date().isoformat()
            order_id = insert(self.conn, "orders", dict(
                po_number=po, rfq_id=None, bid_id=None, requirement_id=None, project_id=None,
                supplier_id=sup["id"], product_id=product["id"], qty=qty, unit_price=offer["unit_price"],
                landed_cost=total, landed_breakdown=json.dumps(breakdown), match_level="EXACT", status=ste,
                approval_required=1 if ste == "pending_approval" else 0,
                approved_by="policy: auto-approved" if ste == "approved" else None, created_at=now, eta=eta,
                notes=f"{'Dropship' if source == 'dropship' else 'Sales order'} for {so['code']} — {channel.get('name', '')}"))
            if ste == "approved":
                mode = "Pallet freight" if qty >= 8 else "Van"
                ship = self._create_sales_shipment(so, product, opt, mode, sup["city"],
                                                   f"{str(sup['name']).split()[0]} Fleet", int(breakdown["eta_days"]), qty=qty)
                status, ref, eta_date = "ordered", po, ship["eta"]
            else:
                self._approval_row(order_id, "; ".join(pol["reasons"]), "Sales fulfilment agent")
                status, ref = "awaiting_approval", po
            cost = total
        elif source == "marketplace":
            mo = q1(self.conn, "SELECT * FROM marketplace_offers WHERE id=?", (detail.get("marketplace_offer_id"),))
            if not mo:
                return {"item_id": it["id"], "ok": False, "message": "Marketplace listing unavailable", "cost": 0.0, "status": "sourcing"}
            sid = detail.get("supplier_id") or CONNECTOR_MAP.get(mo["marketplace"])
            po = self._next_po()
            eta = (engines.now_dt() + timedelta(days=int(mo.get("delivery_days") or 0))).date().isoformat()
            insert(self.conn, "orders", dict(
                po_number=po, rfq_id=None, bid_id=None, requirement_id=None, project_id=None, supplier_id=sid,
                product_id=product["id"], qty=qty, unit_price=mo["price"], landed_cost=cost,
                landed_breakdown=json.dumps({"goods": round(float(mo["price"]) * qty, 2),
                                             "delivery": float(mo.get("shipping_cost") or 0), "total": cost,
                                             "eta_days": int(mo.get("delivery_days") or 0), "source": "marketplace",
                                             "marketplace": mo["marketplace"]}),
                match_level="EXACT", status="approved", approval_required=0,
                approved_by="sales: marketplace purchase", created_at=now, eta=eta,
                notes=f"Marketplace order for {so['code']} — {mo['marketplace']} ({mo['seller']})"))
            ship = self._create_sales_shipment(so, product, opt, "Parcel", mo["marketplace"],
                                               f"{mo['marketplace']} Logistics", int(mo.get("delivery_days") or 0), qty=qty)
            status, ref, eta_date = "ordered", f"{po} · {ship['tracking_no']}", ship["eta"]
        elif source == "digital":
            supplier_id, offer_id = detail.get("supplier_id"), detail.get("offer_id")
            refs = []
            if offer_id:
                po = self._next_po()
                insert(self.conn, "orders", dict(
                    po_number=po, rfq_id=None, bid_id=None, requirement_id=None, project_id=None, supplier_id=supplier_id,
                    product_id=product["id"], qty=qty, unit_price=round(cost / qty, 2), landed_cost=cost,
                    landed_breakdown=json.dumps({"goods": cost, "delivery": 0.0, "total": cost, "eta_days": 0, "source": "digital"}),
                    match_level="EXACT", status="approved", approval_required=0, approved_by="policy: instant digital",
                    created_at=now, eta=eta_date or engines.now_iso()[:10],
                    notes=f"Digital licence for {so['code']} — instant delivery"))
                refs.append(po)
            ship = self._create_sales_shipment(so, product, opt, "Digital", opt.get("provider") or "Digital delivery",
                                               "Digital delivery", 0, digital=True, qty=qty)
            refs.append(ship["tracking_no"])
            status, ref, eta_date = "fulfilled", " · ".join(refs), engines.now_iso()[:10]
        elif source == "labour":
            wid = detail.get("worker_id")
            w = q1(self.conn, "SELECT * FROM workers WHERE id=?", (wid,))
            if not w or not w["available"]:
                return {"item_id": it["id"], "ok": False, "message": "Worker is no longer available", "cost": 0.0, "status": "sourcing"}
            days = qty
            day_rate = float(detail.get("day_rate") or w["day_rate"])
            bdate = (engines.now_dt() + timedelta(days=1)).date().isoformat()
            booking_id = insert(self.conn, "labour_bookings", dict(
                worker_id=wid, sales_order_id=so["id"], task=f"{product['name']} — {so['code']}",
                booking_date=bdate, days=days, day_rate=day_rate, total=cost, status="confirmed", created_at=now))
            execute(self.conn, "UPDATE workers SET available=0 WHERE id=?", (wid,))
            ship = self._create_sales_shipment(so, product, opt, "Labour visit", w["city"], w["name"], 1,
                                               eta_date_override=bdate, qty=qty)
            status, ref, eta_date = "booked", f"Booking #{booking_id} · {ship['tracking_no']}", bdate
            self._event("WorkerBooked", "worker", wid, f"{w['name']} booked for {days:g} day(s) on {so['code']} ({bdate}).", "info")
        elif source == "transport":
            ds = q1(self.conn, "SELECT * FROM delivery_services WHERE id=?", (detail.get("delivery_service_id"),))
            if not ds:
                return {"item_id": it["id"], "ok": False, "message": "Delivery service unavailable", "cost": 0.0, "status": "sourcing"}
            ship = self._create_sales_shipment(so, product, opt, "Pallet freight" if ds["service_type"] == "pallet" else "Van",
                                               "Central Yard — Manchester", ds["carrier"], int(ds["speed_days"]), qty=qty)
            status, ref, eta_date = "scheduled", ship["tracking_no"], ship["eta"]
        else:
            return {"item_id": it["id"], "ok": False, "message": "Unsupported fulfilment source", "cost": 0.0, "status": "sourcing"}
        execute(self.conn, "UPDATE sales_order_items SET status=?, option_source=?, option_title=?, cost=?, option=?, ref=? WHERE id=?",
                (status, source, opt.get("title"), cost, snap, ref, it["id"]))
        return {"item_id": it["id"], "ok": True, "status": status, "source": source, "title": opt.get("title"),
                "cost": cost, "ref": ref, "eta": eta_date}

    def fulfil_sales_order(self, order_id, body=None):
        body = body or {}
        so = q1(self.conn, "SELECT * FROM sales_orders WHERE id=?", (order_id,))
        if not so:
            raise ServiceError("Unknown sales order", 404)
        if so["status"] in ("fulfilled", "cancelled"):
            return {"ok": False, "message": f"Sales order is already {so['status']}"}
        channel = self._channel(so["channel_id"]) or {}
        choices = body.get("choices") or {}
        items = q(self.conn, "SELECT * FROM sales_order_items WHERE sales_order_id=? ORDER BY id", (order_id,))
        results = []
        total_cost = 0.0
        awaiting = 0
        unresolved = 0
        for it in items:
            if it["status"] in ("fulfilled", "ordered", "awaiting_approval", "booked", "scheduled"):
                total_cost += float(it["cost"] or 0)
                continue
            product = self._product(it["product_id"])
            fo = self.fulfilment_options(product["id"], float(it["qty"]), channel.get("id"))
            eligible = [o for o in fo["options"] if o.get("eligible")]
            chosen = None
            want = choices.get(str(it["id"])) or choices.get(it["id"])
            if want:
                chosen = next((o for o in eligible if o["id"] == want or o["source"] == want), None)
            if want and not chosen and (want == "stock" or str(want).startswith("stock-")):
                unresolved += 1
                results.append({"item_id": it["id"], "ok": False, "message": "Selected stock no longer eligible. Re-quote."})
                continue
            if not chosen:
                chosen = fo.get("recommended")
            if not chosen:
                unresolved += 1
                results.append({"item_id": it["id"], "ok": False, "message": "No eligible fulfilment option for this quantity — split the order or restock"})
                continue
            res = self._execute_fulfilment(so, it, product, channel, chosen)
            results.append(res)
            if not res.get("ok"):
                unresolved += 1
                continue
            total_cost += float(res.get("cost") or 0)
            if res.get("status") == "awaiting_approval":
                awaiting += 1
        status = "in_progress" if (awaiting or unresolved) else "fulfilled"
        margin = round(float(so["subtotal"] or 0) - float(so["channel_fee"] or 0) - round(total_cost, 2), 2)
        execute(self.conn, """UPDATE sales_orders SET status=?, total_cost=?, margin=?, fulfilled_at=?,
                              plan=? WHERE id=?""",
                (status, round(total_cost, 2), margin, engines.now_iso() if status == "fulfilled" else None,
                 json.dumps({"results": results}), order_id))
        self._event("SalesOrderFulfilled" if status == "fulfilled" else "SalesOrderInProgress", "sales_order", order_id,
                    f"{so['code']} {'fulfilled' if status == 'fulfilled' else 'part-fulfilled — awaiting approval'} · cost £{total_cost:,.2f} · margin £{margin:,.2f}.",
                    "success" if status == "fulfilled" else "warning")
        self._audit("sales", "sales_order.fulfil", "sales_order", order_id, status)
        out = self._sales_order_detail(order_id)
        out["results"] = results
        out["ok"] = not unresolved
        return out

    # ------------------------------------------------------------------ #
    # Labour bookings
    # ------------------------------------------------------------------ #
    def book_worker(self, worker_id, body):
        w = q1(self.conn, "SELECT * FROM workers WHERE id=?", (worker_id,))
        if not w:
            raise ServiceError("Unknown worker", 404)
        if not w["available"]:
            return {"ok": False, "message": f"{w['name']} is currently booked"}
        task = str(body.get("task") or "General labour booking").strip() or "General labour booking"
        raw_days = body.get("days")
        try:
            days = float(raw_days) if raw_days not in (None, "") else 1.0
        except (TypeError, ValueError):
            raise ServiceError("days must be numeric", 422)
        if days <= 0:
            raise ServiceError("days must be greater than zero", 422)
        bdate = body.get("booking_date") or (engines.now_dt() + timedelta(days=1)).date().isoformat()
        day_rate = float(w["day_rate"])
        total = round(day_rate * days, 2)
        bid = insert(self.conn, "labour_bookings", dict(
            worker_id=worker_id, sales_order_id=body.get("sales_order_id"), task=task, booking_date=bdate,
            days=days, day_rate=day_rate, total=total, status="confirmed", created_at=engines.now_iso()))
        execute(self.conn, "UPDATE workers SET available=0 WHERE id=?", (worker_id,))
        self._event("WorkerBooked", "worker", worker_id, f"{w['name']} booked for {days:g} day(s) — {task} ({bdate}).", "info")
        self._audit("labour", "worker.book", "worker", worker_id, task)
        booking = q1(self.conn, """SELECT b.*, w.name AS worker_name, w.trade FROM labour_bookings b
                                   JOIN workers w ON w.id = b.worker_id WHERE b.id=?""", (bid,))
        worker = next(x for x in self.list_workers() if x["id"] == worker_id)
        return {"ok": True, "booking": booking, "worker": worker}

    def release_worker(self, worker_id):
        w = q1(self.conn, "SELECT * FROM workers WHERE id=?", (worker_id,))
        if not w:
            raise ServiceError("Unknown worker", 404)
        execute(self.conn, "UPDATE workers SET available=1 WHERE id=?", (worker_id,))
        execute(self.conn, "UPDATE labour_bookings SET status='completed' WHERE worker_id=? AND status='confirmed'", (worker_id,))
        self._event("WorkerReleased", "worker", worker_id, f"{w['name']} is available again.", "info")
        self._audit("labour", "worker.release", "worker", worker_id, "")
        return {"ok": True, "worker": next(x for x in self.list_workers() if x["id"] == worker_id)}
