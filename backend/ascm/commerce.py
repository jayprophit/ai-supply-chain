"""All-commerce layer: channels, marketplaces (Amazon/eBay/Etsy-style), dropship,
digital delivery, food cold-chain, labour/services and delivery services.

Implemented as a mixin for SupplyChainService so it can reuse lookups, events,
audit, shipments, approvals and the candidate set.
"""
from __future__ import annotations

import json
import math
from datetime import timedelta

from . import engines
from .db import execute, insert, q, q1
from .errors import ServiceError
from .geo import haversine_km

# Marketplace connector accounts are represented as suppliers so purchase orders
# can reference them. They have no rows in the `offers` table.
CONNECTOR_MAP = {"Amazon (FBA)": 21, "Amazon Fresh": 22, "eBay": 23, "Etsy": 24}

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
                        inventory_id=None, status="listed"):
        code = self._next_doc("recommerce_listings", "RC")
        if action == "resell":
            recovery = round(0.55 * float(asking_price) * float(qty), 2)
        elif action == "recycle":
            recovery = round(float(asking_price) * float(qty), 2)
        else:
            recovery = 0.0
        lid = insert(self.conn, "recommerce_listings", dict(
            code=code, source=source, inventory_id=inventory_id, product_id=product["id"], qty=qty,
            unit_cost=round(float(unit_cost), 2), asking_price=round(float(asking_price), 2),
            recovery_estimate=recovery, channel=channel, action=action, status=status, reference=reference,
            created_at=engines.now_iso()))
        row = dict(q1(self.conn, "SELECT * FROM recommerce_listings WHERE id=?", (lid,)))
        row["product_name"] = product["name"]
        return row

    def create_return(self, body):
        product = self._product(body.get("product_id"))
        if not product:
            raise ServiceError("Unknown product", 404)
        try:
            qty = float(body.get("qty") or 0)
        except (TypeError, ValueError):
            raise ServiceError("qty must be numeric", 422)
        if qty <= 0:
            raise ServiceError("qty must be greater than zero", 422)
        condition = str(body.get("condition") or "new").lower()
        if condition not in engines.RETURN_CONDITIONS:
            raise ServiceError("condition must be new, opened or damaged", 422)
        unit_price = body.get("unit_price")
        if unit_price in (None, ""):
            unit_price = product.get("sale_price")
        if unit_price in (None, ""):
            inv = q1(self.conn, "SELECT unit_cost FROM inventory WHERE product_id=? ORDER BY id LIMIT 1", (product["id"],))
            unit_price = float(inv["unit_cost"]) if inv else 0.0
        unit_price = float(unit_price or 0)
        recyclable = (product.get("commerce_type") or "materials") != "food"
        assess = engines.return_assessment(condition, recyclable)
        refund = round(unit_price * qty * assess["refund_pct"], 2)
        code = self._next_doc("returns", "RET")
        now = engines.now_iso()
        rid = insert(self.conn, "returns", dict(
            code=code, sales_order_id=body.get("sales_order_id"), sales_order_item_id=body.get("sales_order_item_id"),
            product_id=product["id"], customer_name=(body.get("customer_name") or "Customer").strip() or "Customer",
            qty=qty, condition=condition, reason=(body.get("reason") or "").strip() or None,
            action=assess["action"], refund_amount=refund, status="processed", listing_id=None,
            created_at=now, processed_at=now))
        listing = None
        if assess["action"] == "restock":
            inv = q1(self.conn, """SELECT * FROM inventory WHERE product_id=?
                                   ORDER BY CASE WHEN warehouse LIKE 'Shop%' THEN 0 ELSE 1 END, id LIMIT 1""", (product["id"],))
            if inv:
                execute(self.conn, "UPDATE inventory SET on_hand = on_hand + ?, updated_at=? WHERE id=?", (qty, now, inv["id"]))
                inv_id = inv["id"]
            else:
                inv_id = insert(self.conn, "inventory", dict(
                    product_id=product["id"], warehouse="Returns Bay — Central Yard", lat=53.4808, lon=-2.2426,
                    on_hand=qty, reserved=0, reorder_point=0, safety_stock=0, max_stock=qty * 3,
                    unit_cost=round(unit_price * 0.8, 2), avg_daily_usage=0.5, lead_time_days=2, updated_at=now))
            insert(self.conn, "stock_movements", dict(inventory_id=inv_id, type="in", qty=qty, reference=code,
                                                     reason="Customer return — restocked", created_at=now))
        elif assess["action"] == "resell":
            listing = self._create_listing("return", product, qty, unit_price * 0.8, round(unit_price * 0.7, 2),
                                           "eBay" if product.get("marketplace_ok") else "Recommerce outlet",
                                           "resell", code)
        else:
            listing = self._create_listing(
                "return", product, qty, unit_price * 0.8,
                round(0.08 * unit_price, 2) if assess["action"] == "recycle" else 0.0,
                "Licensed recycler" if assess["action"] == "recycle" else "Community partner", assess["action"],
                code, status="recycled" if assess["action"] == "recycle" else "donated")
        if listing:
            execute(self.conn, "UPDATE returns SET listing_id=? WHERE id=?", (listing["id"], rid))
        self._event("ReturnProcessed", "return", rid,
                    f"{code} processed — {qty:g} × {product['name']} ({assess['label']}), refund £{refund:,.2f}, action: {assess['action_label']}.",
                    "success")
        self._audit("returns", "return.process", "return", rid, code)
        out = next(x for x in self.list_returns() if x["id"] == rid)
        return {"ok": True, "return": out, "assessment": assess, "refund": refund, "listing": listing}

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
        listing = self._create_listing("surplus", product, qty, float(inv_row["unit_cost"]), asking, channel, action,
                                       inv_row["warehouse"], inventory_id=inventory_id, status=status)
        ev = {"resell": "SurplusResold", "reuse": "SurplusReused", "donate": "SurplusDonated", "recycle": "SurplusRecycled"}[action]
        self._event(ev, "inventory", inventory_id,
                    f"{qty:g} × {product['name']} from {inv_row['warehouse']} — {chosen['label']} (recovery £{chosen['recovery']:,.2f}, CO₂ saved {chosen['co2_saved_kg']:g} kg).",
                    "success")
        self._audit("circular", "surplus." + action, "inventory", inventory_id, f"{qty:g} → {listing['code']}")
        out_inv = next((x for x in self.list_inventory() if x["id"] == inventory_id), None)
        return {"ok": True, "action": action, "label": chosen["label"], "qty": qty, "recovery": chosen["recovery"],
                "co2_saved_kg": chosen["co2_saved_kg"], "landfill_diverted_kg": chosen["landfill_diverted_kg"],
                "listing": listing, "inventory": out_inv}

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
            },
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
                available = float(i["on_hand"]) - float(i["reserved"])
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
                               digital=False, eta_date_override=None, qty=1.0):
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
            progress=1.0 if digital else 0.0, eta=eta, delay_reason=None, created_at=engines.now_iso()))
        return q1(self.conn, "SELECT * FROM shipments WHERE id=?", (sid,))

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
            inv = q1(self.conn, """SELECT * FROM inventory WHERE product_id=? AND COALESCE(on_hand,0)-COALESCE(reserved,0) >= ?
                                   ORDER BY CASE WHEN warehouse LIKE 'Central%' THEN 0 ELSE 1 END, id LIMIT 1""", (product["id"], qty))
            if not inv:
                return {"item_id": it["id"], "ok": False, "message": "Stock no longer available — re-quote and try again", "cost": 0.0, "status": "sourcing"}
            execute(self.conn, "UPDATE inventory SET on_hand = on_hand - ?, updated_at=? WHERE id=?", (qty, now, inv["id"]))
            insert(self.conn, "stock_movements", dict(inventory_id=inv["id"], type="out", qty=qty, reference=so["code"],
                                                      reason=f"Sales order {so['code']} ({channel.get('name', '')})", created_at=now))
            pickup = channel.get("kind") in ("pos_local", "trade_counter")
            if pickup:
                status, ref = "fulfilled", "Collected in store"
            else:
                mode = "Pallet freight" if qty >= 8 else "Van"
                ship = self._create_sales_shipment(so, product, opt, mode, inv["warehouse"],
                                                   f"{str(inv['warehouse']).split('—')[0].strip()} van", int(opt.get("eta_days") or 0), qty=qty)
                status, ref, eta_date = "scheduled", ship["tracking_no"], ship["eta"]
            cost = round(float(opt.get("total_cost") or 0), 2)
        elif source == "contract":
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
        out["ok"] = True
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
