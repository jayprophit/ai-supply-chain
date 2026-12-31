"""Business service layer: orchestration of engines over SQLite.

Every public method returns plain JSON-serialisable dicts/lists so the HTTP API
and tests share the same contract.
"""
from __future__ import annotations

import json
import math
import random
from datetime import datetime, timedelta

from . import engines
from . import seed as seed_mod
from .commerce import CommerceMixin
from .errors import ServiceError
from .db import connect, execute, init_schema, insert, q, q1
from .geo import haversine_km

ACTIVE_ORDER_STATUSES = ("approved", "in_transit", "pending_approval", "delivered", "received")
OPEN_REQ_STATUSES = ("open", "procuring")


def _j(v):
    return json.dumps(v)


class SupplyChainService(CommerceMixin):
    def __init__(self, db_path: str = ":memory:", reset: bool = False):
        self.conn = connect(db_path)
        init_schema(self.conn)
        seed_mod.seed_all(self.conn, reset=reset)
        self.random = random.Random(42)

    def close(self):
        self.conn.close()

    def _has_table(self, name):
        row = q1(self.conn, "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (name,))
        return row is not None

    def reset(self):
        """Re-seed the database with the demo dataset."""
        seed_mod.seed_all(self.conn, reset=True)

    # ------------------------------------------------------------------ #
    # Shared lookups / helpers
    # ------------------------------------------------------------------ #

    def _event(self, etype, aggregate_type, aggregate_id, message, severity="info", payload=None):
        insert(self.conn, "events", dict(
            type=etype, aggregate_type=aggregate_type, aggregate_id=aggregate_id, severity=severity,
            message=message, payload=_j(payload or {}), created_at=engines.now_iso()))

    def _audit(self, actor, action, entity_type, entity_id, detail):
        insert(self.conn, "audit_log", dict(
            actor=actor, action=action, entity_type=entity_type, entity_id=entity_id,
            detail=detail, created_at=engines.now_iso()))

    def _product(self, product_id):
        row = q1(self.conn, "SELECT * FROM products WHERE id=?", (product_id,))
        return self._parse_product(row) if row else None

    @staticmethod
    def _parse_product(row):
        row = dict(row)
        row["spec"] = engines.jloads(row.get("spec"), {})
        row["certifications"] = engines.jloads(row.get("certifications"), [])
        row["substitutes_for"] = engines.jloads(row.get("substitutes_for"), [])
        row["required_certs"] = engines.jloads(row.get("required_certs"), [])
        row.setdefault("commerce_type", "materials")
        return row

    @staticmethod
    def _public_supplier(s):
        s = dict(s)
        keys = ("id", "name", "category", "city", "region", "rating", "on_time_rate", "quality_score",
                "risk_score", "preferred", "banned", "sustainability", "lead_time_days", "delivery", "pickup",
                "monthly_capacity_units")
        return {k: s.get(k) for k in keys}

    def _supplier(self, supplier_id):
        row = q1(self.conn, "SELECT * FROM suppliers WHERE id=?", (supplier_id,))
        if row:
            row["certifications"] = engines.jloads(row.get("certifications"), [])
        return row

    def _project(self, project_id):
        return q1(self.conn, "SELECT * FROM projects WHERE id=?", (project_id,)) if project_id else None

    def policy_rows(self):
        return q(self.conn, "SELECT * FROM policies ORDER BY rowid")

    def policies(self) -> dict:
        return {r["key"]: r["value"] for r in self.policy_rows()}

    def _today_spend(self) -> float:
        cutoff = engines.now_dt() - timedelta(hours=24)
        total = 0.0
        for o in q(self.conn, "SELECT landed_cost, status, created_at FROM orders"):
            if o["status"] not in ("rejected", "cancelled"):
                try:
                    created = datetime.fromisoformat(o["created_at"])
                except (TypeError, ValueError):
                    continue
                if created.tzinfo is None:
                    created = created.replace(tzinfo=cutoff.tzinfo)
                if created >= cutoff:
                    total += float(o["landed_cost"] or 0)
        return round(total, 2)

    def _next_po(self) -> str:
        year = engines.now_dt().year
        rows = q(self.conn, "SELECT po_number FROM orders WHERE po_number LIKE ?", (f"PO-{year}-%",))
        max_seq = 0
        for r in rows:
            try:
                max_seq = max(max_seq, int(r["po_number"].rsplit("-", 1)[1]))
            except (ValueError, IndexError):
                pass
        return f"PO-{year}-{max_seq + 1:04d}"

    # ------------------------------------------------------------------ #
    # Catalogue: suppliers / products / projects / requirements
    # ------------------------------------------------------------------ #

    def list_suppliers(self):
        rows = q(self.conn, """
            SELECT s.*, (SELECT COUNT(*) FROM offers o WHERE o.supplier_id = s.id) AS offer_count
            FROM suppliers s ORDER BY s.preferred DESC, s.rating DESC""")
        for r in rows:
            r["certifications"] = engines.jloads(r.get("certifications"), [])
        return rows

    def list_products(self):
        out = []
        for r in q(self.conn, "SELECT * FROM products ORDER BY category, name"):
            p = self._parse_product(r)
            best = q1(self.conn, "SELECT MIN(unit_price) AS lo, MAX(unit_price) AS hi, COUNT(*) AS n FROM offers WHERE product_id=?", (p["id"],))
            p["price_range"] = {"min": best["lo"], "max": best["hi"], "offers": best["n"]}
            out.append(p)
        return out

    def list_projects(self):
        return q(self.conn, """
            SELECT p.*,
              (SELECT COUNT(*) FROM requirements r WHERE r.project_id = p.id) AS requirement_count,
              (SELECT COUNT(*) FROM requirements r WHERE r.project_id = p.id AND r.status IN ('open','procuring')) AS open_count,
              (SELECT COALESCE(SUM(o.landed_cost), 0) FROM orders o WHERE o.project_id = p.id AND o.status NOT IN ('rejected','cancelled')) AS spend
            FROM projects p ORDER BY p.deadline""")

    def list_requirements(self):
        return q(self.conn, """
            SELECT r.*, p.name AS product_name, p.sku, p.unit, p.category,
                   pr.code AS project_code, pr.name AS project_name,
                   (SELECT f.id FROM rfqs f WHERE f.requirement_id = r.id ORDER BY f.id DESC LIMIT 1) AS rfq_id
            FROM requirements r
            LEFT JOIN products p ON p.id = r.product_id
            LEFT JOIN projects pr ON pr.id = r.project_id
            ORDER BY CASE r.status WHEN 'open' THEN 0 WHEN 'procuring' THEN 1 WHEN 'ordered' THEN 2 ELSE 3 END,
                     CASE r.priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, r.required_by""")

    def create_requirement(self, body: dict):
        try:
            project_id = int(body.get("project_id"))
            product_id = int(body.get("product_id"))
            qty = float(body.get("qty"))
        except (TypeError, ValueError):
            raise ServiceError("project_id, product_id and qty are required", 422)
        if qty <= 0:
            raise ServiceError("qty must be greater than zero", 422)
        if not self._project(project_id):
            raise ServiceError("Unknown project", 404)
        if not self._product(product_id):
            raise ServiceError("Unknown product", 404)
        policies = self.policies()
        row = dict(
            project_id=project_id, product_id=product_id, qty=qty,
            required_by=body.get("required_by") or engines.days_from_now(7),
            max_unit_price=body.get("max_unit_price"),
            min_quality=body.get("min_quality") if body.get("min_quality") is not None else float(policies.get("default_min_quality", 0.8)),
            priority=body.get("priority") or "medium", status="open",
            notes=(body.get("notes") or "").strip() or None, created_at=engines.now_iso())
        req_id = insert(self.conn, "requirements", row)
        self._event("RequirementCreated", "requirement", req_id,
                    f"Requirement created: {row['qty']:g} × {self._product(product_id)['name']} for {self._project(project_id)['code']}.",
                    "info")
        self._audit("user", "requirement.create", "requirement", req_id, f"qty {qty:g}")
        return self.analyze_requirement(req_id)

    # ------------------------------------------------------------------ #
    # Analysis pipeline
    # ------------------------------------------------------------------ #

    def _candidate_set(self, product, qty, required_by, lat, lon, min_quality,
                       allow_substitutes=True, max_unit_price=None):
        products = [self._parse_product(r) for r in q(self.conn, "SELECT * FROM products")]
        if allow_substitutes:
            cand_products = [p for p in products
                             if p["id"] == product["id"] or p["category"] == product["category"]
                             or product["id"] in p.get("substitutes_for", [])]
        else:
            cand_products = [p for p in products if p["id"] == product["id"]]
        prod_by_id = {p["id"]: p for p in cand_products}
        cand_ids = list(prod_by_id.keys())
        sup_by_id = {s["id"]: s for s in q(self.conn, "SELECT * FROM suppliers")}
        marks = ",".join("?" for _ in cand_ids)
        offers = q(self.conn, f"SELECT * FROM offers WHERE product_id IN ({marks})", cand_ids) if cand_ids else []
        today = engines.today_date()
        cands = []
        for o in offers:
            s = sup_by_id[o["supplier_id"]]
            cp = prod_by_id[o["product_id"]]
            match = engines.classify_match(product, cp)
            distance = round(haversine_km(s["lat"], s["lon"], lat, lon), 1)
            landed = engines.landed_cost(o, s, qty, required_by)
            eta = landed["eta_days"]
            qscore = float(o["quality_score"])
            reason = None
            valid = engines.parse_date(o.get("valid_until"))
            if s["banned"]:
                reason = "Supplier is on the blocked list"
            elif match == "INCOMPATIBLE":
                reason = "Incompatible specification"
            elif valid and valid < today:
                reason = "Offer has expired"
            elif qscore < min_quality:
                reason = f"Quality {qscore:.2f} below minimum {min_quality:.2f}"
            elif float(o["stock_qty"]) < qty and product.get("commerce_type") not in ("rental", "subscription"):
                reason = f"Insufficient stock ({float(o['stock_qty']):g} {cp['unit']} available)"
            elif product.get("cold_chain") and not o.get("cold_chain"):
                reason = "Cold-chain capability required"
            elif product.get("shelf_life_days") is not None and eta > max(0, int(product["shelf_life_days"]) - 1):
                reason = f"Shelf life ({int(product['shelf_life_days'])}d) too short for delivery window ({eta}d)"
            elif max_unit_price is not None and float(o["unit_price"]) > float(max_unit_price):
                reason = f"Unit price above maximum £{float(max_unit_price):,.2f}"
            pub = self._public_supplier(s)
            pub["rating"] = float(s.get("rating") or 4.3)
            cands.append({
                "offer_id": o["id"], "offer": o, "supplier": pub,
                "product": cp, "supplier_id": s["id"], "product_id": cp["id"],
                "match_level": match, "distance_km": distance, "eta_days": eta,
                "quality_score": qscore, "landed": landed,
                "feasible": reason is None, "excluded_reason": reason,
                "source": "supplier", "source_id": o["id"], "source_name": s["name"], "meta": {},
            })
        if hasattr(self, "_extra_candidates"):
            cands.extend(self._extra_candidates(product, qty, required_by, lat, lon, today))
        due_days = None
        req_date = engines.parse_date(required_by)
        if req_date:
            due_days = (req_date - today).days
        scored = engines.score_candidates(cands, due_days=due_days)
        rank = 0
        for c in scored:
            if not c.get("excluded_reason"):
                rank += 1
                c["rank"] = rank
            else:
                c["rank"] = None
        return scored

    def analyze_requirement(self, requirement_id):
        req = q1(self.conn, "SELECT * FROM requirements WHERE id=?", (requirement_id,))
        if not req:
            return None
        product = self._product(req["product_id"])
        project = self._project(req["project_id"])
        policies = self.policies()
        min_q = float(req["min_quality"] if req["min_quality"] is not None else policies.get("default_min_quality", 0.8))
        lat = project["lat"] if project else 53.4808
        lon = project["lon"] if project else -2.2426
        cands = self._candidate_set(product, req["qty"], req["required_by"], lat, lon, min_q,
                                    allow_substitutes=True, max_unit_price=req.get("max_unit_price"))
        feasible = [c for c in cands if not c.get("excluded_reason")]
        best = feasible[0] if feasible else None
        explain = engines.explain_recommendation(best, cands) if best else []
        totals = [c["landed"]["total"] for c in feasible]
        match_counts = {}
        for c in cands:
            match_counts[c["match_level"]] = match_counts.get(c["match_level"], 0) + 1
        trace = [
            {"agent": "RequirementAgent", "status": "done",
             "summary": f"Validated {req['qty']:g} {product['unit']} of {product['name']} for {project['code'] if project else '—'} by {req['required_by']}."},
            {"agent": "ProductMatchingAgent", "status": "done",
             "summary": f"Checked {len(cands)} offers across {len({c['product_id'] for c in cands})} products — "
                        + ", ".join(f"{k.replace('_', ' ').lower()} {v}" for k, v in match_counts.items()) + "."},
            {"agent": "SupplierDiscoveryAgent", "status": "done",
             "summary": f"Discovered {len({c['supplier_id'] for c in cands})} suppliers; {len({c['supplier_id'] for c in feasible})} eligible after filters."},
            {"agent": "QualityAgent", "status": "done",
             "summary": f"Minimum quality {min_q:.2f}; {sum(1 for c in cands if 'Quality' in (c.get('excluded_reason') or ''))} offer(s) excluded on quality."},
            {"agent": "PriceIntelligenceAgent", "status": "done",
             "summary": (f"Total landed cost computed for {len(cands)} offers — lowest £{min(totals):,.2f}, highest £{max(totals):,.2f}."
                         if totals else "No feasible landed-cost calculations.")},
            {"agent": "RiskAgent", "status": "done",
             "summary": "Expected-delay cost, on-time reliability and supplier risk included in scoring."},
            {"agent": "ProcurementAgent", "status": "done" if best else "blocked",
             "summary": (f"Recommended {best['supplier']['name']} at £{best['landed']['total']:,.2f} landed (score {best['score']:.3f})."
                         if best else "No feasible offer — relax quality, widen the search or raise stock.")},
        ]
        excluded = [c for c in cands if c.get("excluded_reason")]
        return {
            "requirement": dict(req, product_name=product["name"], sku=product["sku"], unit=product["unit"],
                                category=product["category"],
                                project_code=project["code"] if project else None,
                                project_name=project["name"] if project else None,
                                site_address=project["site_address"] if project else None),
            "product": product,
            "project": project,
            "candidates": cands,
            "excluded": excluded,
            "recommended": best,
            "explain": explain,
            "agent_trace": trace,
            "min_quality": min_q,
            "match_counts": match_counts,
            "savings": {
                "vs_worst": round(max(totals) - min(totals), 2) if totals else 0,
                "vs_cheapest": round(best["landed"]["total"] - min(totals), 2) if best else 0,
                "recommended_total": best["landed"]["total"] if best else None,
                "cheapest_total": min(totals) if totals else None,
            },
            "assumptions": {
                "delay_cost_rate_per_day": engines.DEFAULT_ASSUMPTIONS["delay_cost_rate_per_day"],
                "storage_rate_per_day": engines.DEFAULT_ASSUMPTIONS["storage_rate_per_day"],
                "weights": engines.SCORE_WEIGHTS,
            },
        }

    # ------------------------------------------------------------------ #
    # RFQ / reverse auction
    # ------------------------------------------------------------------ #

    def _bid_view(self, b, supplier, product, project, scored_map):
        sc = scored_map.get(b["id"], {})
        return {
            "id": b["id"], "rfq_id": b["rfq_id"], "supplier_id": b["supplier_id"],
            "supplier": self._public_supplier(supplier), "offer_id": b["offer_id"],
            "product_id": b["product_id"], "product_name": product["name"], "unit": product["unit"],
            "unit_price": b["unit_price"], "qty": b["qty"], "lead_time_days": b["lead_time_days"],
            "delivery_cost": b["delivery_cost"], "delivery_days": b["delivery_days"],
            "quality_score": b["quality_score"], "match_level": b["match_level"],
            "landed_total": round(float(b["landed_total"] or 0), 2),
            "landed": engines.jloads(b.get("landed_breakdown"), {}),
            "eta_days": int(b["lead_time_days"] or 0) + int(b["delivery_days"] or 0),
            "status": b["status"], "notes": b["notes"], "submitted_at": b["submitted_at"],
            "score": sc.get("score"), "score_components": sc.get("score_components", {}),
        }

    def rfq_detail(self, rfq_id):
        rfq = q1(self.conn, "SELECT * FROM rfqs WHERE id=?", (rfq_id,))
        if not rfq:
            return None
        product = self._product(rfq["product_id"])
        project = self._project(rfq["project_id"])
        sup_by_id = {s["id"]: s for s in q(self.conn, "SELECT * FROM suppliers")}
        prod_by_id = {p["id"]: p for p in [self._parse_product(r) for r in q(self.conn, "SELECT * FROM products")]}
        raw_bids = q(self.conn, "SELECT * FROM bids WHERE rfq_id=? ORDER BY landed_total ASC, id ASC", (rfq_id,))
        cands = []
        for b in raw_bids:
            if b["status"] not in ("received", "approved", "awarded"):
                continue
            s = sup_by_id[b["supplier_id"]]
            p = prod_by_id[b["product_id"]]
            proj = project
            distance = round(haversine_km(s["lat"], s["lon"], proj["lat"], proj["lon"]), 1) if proj else 0
            cands.append({
                "bid_id": b["id"], "supplier": self._public_supplier(s), "product": p,
                "offer": {}, "supplier_id": s["id"], "product_id": p["id"],
                "match_level": b["match_level"], "distance_km": distance,
                "eta_days": int(b["lead_time_days"] or 0) + int(b["delivery_days"] or 0),
                "quality_score": b["quality_score"],
                "landed": {"total": float(b["landed_total"] or 0)},
                "feasible": True, "excluded_reason": None,
            })
        due_days = None
        if rfq.get("target_delivery"):
            target = engines.parse_date(rfq["target_delivery"])
            if target:
                due_days = (target - engines.today_date()).days
        engines.score_candidates(cands, due_days=due_days)
        scored_map = {c["bid_id"]: c for c in cands}
        bids = [self._bid_view(b, sup_by_id[b["supplier_id"]], prod_by_id[b["product_id"]], project, scored_map)
                for b in raw_bids]
        active = [b for b in bids if b["status"] in ("received", "approved", "awarded")]
        cheapest = min(active, key=lambda b: b["landed_total"]) if active else None
        recommended = max(active, key=lambda b: b["score"] or 0) if active else None
        for b in bids:
            b["is_cheapest"] = bool(cheapest and b["id"] == cheapest["id"])
            b["is_recommended"] = bool(recommended and b["id"] == recommended["id"])
        potential = round(max(b["landed_total"] for b in active) - min(b["landed_total"] for b in active), 2) if len(active) > 1 else 0.0
        return {
            "rfq": dict(rfq, product_name=product["name"], sku=product["sku"], unit=product["unit"],
                        project_code=project["code"] if project else None,
                        project_name=project["name"] if project else None,
                        site_address=project["site_address"] if project else None),
            "product": product, "project": project, "bids": bids,
            "invited_suppliers": len({b["supplier_id"] for b in bids}),
            "bid_count": len(active),
            "cheapest_bid_id": cheapest["id"] if cheapest else None,
            "recommended_bid_id": recommended["id"] if recommended else None,
            "potential_savings": potential,
        }

    def list_rfqs(self):
        rows = q(self.conn, "SELECT * FROM rfqs ORDER BY id DESC")
        out = []
        for r in rows:
            d = self.rfq_detail(r["id"])
            active = [b for b in d["bids"] if b["status"] in ("received", "approved", "awarded")]
            cheapest = next((b for b in active if b["is_cheapest"]), None)
            rec = next((b for b in active if b["is_recommended"]), None)
            out.append({
                **d["rfq"],
                "invited_suppliers": d["invited_suppliers"], "bid_count": d["bid_count"],
                "cheapest_total": cheapest["landed_total"] if cheapest else None,
                "cheapest_supplier": cheapest["supplier"]["name"] if cheapest else None,
                "cheapest_unit_price": cheapest["unit_price"] if cheapest else None,
                "recommended_total": rec["landed_total"] if rec else None,
                "recommended_supplier": rec["supplier"]["name"] if rec else None,
                "potential_savings": d["potential_savings"],
            })
        return out

    def create_rfq(self, requirement_id):
        req = q1(self.conn, "SELECT * FROM requirements WHERE id=?", (requirement_id,))
        if not req:
            raise ServiceError("Unknown requirement", 404)
        existing = q1(self.conn, "SELECT id FROM rfqs WHERE requirement_id=? AND status='open' ORDER BY id DESC LIMIT 1", (requirement_id,))
        if existing:
            return self.rfq_detail(existing["id"])
        analysis = self.analyze_requirement(requirement_id)
        if not analysis or not analysis["recommended"]:
            raise ServiceError("No feasible supplier offers — cannot create an RFQ", 409)
        product = analysis["product"]
        next_id = (q1(self.conn, "SELECT COALESCE(MAX(id), 0) AS m FROM rfqs")["m"]) + 1
        rfq_id = insert(self.conn, "rfqs", dict(
            code=f"RFQ-{1000 + next_id}", requirement_id=requirement_id, project_id=req["project_id"],
            product_id=req["product_id"], qty=req["qty"], target_delivery=req["required_by"], status="open",
            created_at=engines.now_iso()))
        per_supplier = {}
        for c in analysis["candidates"]:
            if c.get("excluded_reason") or c.get("source") != "supplier" or not c.get("supplier_id"):
                continue
            per_supplier.setdefault(c["supplier_id"], c)
        if not per_supplier:
            raise ServiceError("No supplier offers are eligible for an RFQ — use the Commerce workspace fulfilment options instead", 409)
        for sid, c in per_supplier.items():
            o = c["offer"]
            insert(self.conn, "bids", dict(
                rfq_id=rfq_id, supplier_id=sid, offer_id=o["id"], product_id=o["product_id"],
                unit_price=o["unit_price"], qty=req["qty"], lead_time_days=o["lead_time_days"],
                delivery_cost=o["delivery_cost"], delivery_days=o["delivery_days"],
                quality_score=o["quality_score"], match_level=c["match_level"],
                landed_total=c["landed"]["total"], landed_breakdown=_j(c["landed"]),
                status="received", notes="Initial quotation", submitted_at=engines.now_iso()))
        if req["status"] == "open":
            execute(self.conn, "UPDATE requirements SET status='procuring' WHERE id=?", (requirement_id,))
        self._event("RFQOpened", "rfq", rfq_id,
                    f"{'RFQ-' + str(1000 + next_id)} opened for {req['qty']:g} {product['unit']} {product['name']}; {len(per_supplier)} suppliers invited.",
                    "info")
        self._audit("procurement_agent", "rfq.create", "rfq", rfq_id, f"requirement #{requirement_id}")
        return self.rfq_detail(rfq_id)

    def simulate_bid(self, rfq_id):
        """Sandbox helper: one invited supplier submits a revised bid (price or lead time)."""
        rfq = q1(self.conn, "SELECT * FROM rfqs WHERE id=?", (rfq_id,))
        if not rfq:
            raise ServiceError("Unknown RFQ", 404)
        if rfq["status"] != "open":
            raise ServiceError("RFQ is closed", 409)
        detail = self.rfq_detail(rfq_id)
        active = [b for b in detail["bids"] if b["status"] == "received"]
        if not active:
            raise ServiceError("No active bids to revise", 409)
        cheapest = min(active, key=lambda b: b["landed_total"])
        candidates = [b for b in active if b["supplier_id"] != cheapest["supplier_id"]] or active
        pick = self.random.choice(candidates)
        orig_offer = q1(self.conn, "SELECT * FROM offers WHERE id=?", (pick["offer_id"],))
        supplier = q1(self.conn, "SELECT * FROM suppliers WHERE id=?", (pick["supplier_id"],))
        if not orig_offer or not supplier:
            raise ServiceError("Cannot revise bid — original offer missing", 409)
        floor = float(orig_offer["unit_price"]) * 0.72
        proposed = round(max(floor, cheapest["unit_price"] * self.random.uniform(0.955, 0.992)), 2)
        lead = int(orig_offer["lead_time_days"])
        new_unit = pick["unit_price"]
        note = "Revised bid"
        if proposed < float(pick["unit_price"]) - 0.01:
            new_unit = proposed
            note = "Revised bid — price improved"
        else:
            lead = max(1, int(pick["lead_time_days"]) - 1)
            note = "Revised bid — expedited lead time"
        offer_sim = dict(orig_offer)
        offer_sim["unit_price"] = new_unit
        offer_sim["lead_time_days"] = lead
        landed = engines.landed_cost(offer_sim, supplier, rfq["qty"], rfq["target_delivery"])
        execute(self.conn, "UPDATE bids SET status='superseded' WHERE id=?", (pick["id"],))
        bid_id = insert(self.conn, "bids", dict(
            rfq_id=rfq_id, supplier_id=pick["supplier_id"], offer_id=pick["offer_id"],
            product_id=pick["product_id"], unit_price=new_unit, qty=rfq["qty"], lead_time_days=lead,
            delivery_cost=orig_offer["delivery_cost"], delivery_days=orig_offer["delivery_days"],
            quality_score=orig_offer["quality_score"], match_level=pick["match_level"],
            landed_total=landed["total"], landed_breakdown=_j(landed), status="received",
            notes=note, submitted_at=engines.now_iso()))
        self._event("BidReceived", "rfq", rfq_id,
                    f"{supplier['name']} submitted a revised bid at £{new_unit:,.2f} ({note.lower()}) — landed £{landed['total']:,.2f}.",
                    "info")
        self._audit("supplier", "bid.submit", "rfq", rfq_id, f"bid #{bid_id} £{new_unit}")
        out = self.rfq_detail(rfq_id)
        out["new_bid_id"] = bid_id
        out["new_bid_supplier"] = supplier["name"]
        out["new_bid_message"] = f"{supplier['name']}: £{new_unit:,.2f}/{product_unit(detail)} — {note}"
        return out

    # ------------------------------------------------------------------ #
    # Orders, approvals, receipts
    # ------------------------------------------------------------------ #

    def _order_view(self, o):
        row = dict(o)
        row["landed_breakdown"] = engines.jloads(row.get("landed_breakdown"), {})
        return row

    def list_orders(self):
        rows = q(self.conn, """
            SELECT o.*, s.name AS supplier_name, p.name AS product_name, p.unit, p.category,
                   pr.code AS project_code, pr.name AS project_name,
                   a.status AS approval_status, a.reason AS approval_reason, a.id AS approval_id
            FROM orders o
            LEFT JOIN suppliers s ON s.id = o.supplier_id
            LEFT JOIN products p ON p.id = o.product_id
            LEFT JOIN projects pr ON pr.id = o.project_id
            LEFT JOIN approvals a ON a.order_id = o.id
            ORDER BY o.created_at DESC""")
        return [self._order_view(r) for r in rows]

    def _order(self, order_id):
        row = q1(self.conn, "SELECT * FROM orders WHERE id=?", (order_id,))
        return self._order_view(row) if row else None

    def _create_shipment(self, order: dict, supplier: dict, project: dict | None, breakdown: dict):
        weight = max(10.0, round(float(order["qty"]) * 12.0, 1))
        mode = "Van" if weight <= 1500 else "Pallet freight"
        carrier = f"{supplier['name'].split()[0]} Fleet" if mode == "Van" else "PalletLine"
        if project and project.get("lat") is not None and supplier.get("lat") is not None:
            distance = round(haversine_km(supplier["lat"], supplier["lon"], project["lat"], project["lon"]), 1)
            destination = project["site_address"]
        else:
            distance, destination = 12.0, "Central Yard — Manchester"
        eta = (engines.now_dt() + timedelta(days=int(breakdown.get("eta_days", 3)))).date().isoformat()
        tracking = f"ASC-{order['id']:04d}-{self.random.randint(100, 999)}"
        ship_id = insert(self.conn, "shipments", dict(
            tracking_no=tracking, order_id=order["id"], supplier_id=order["supplier_id"],
            project_id=order["project_id"], carrier=carrier, mode=mode, origin=supplier["city"],
            destination=destination, status="scheduled", distance_km=distance, weight_kg=weight,
            cost=round(float(breakdown.get("delivery") or 0), 2),
            co2_kg=engines.estimate_co2(distance, mode), progress=0.0, eta=eta, delay_reason=None,
            created_at=engines.now_iso()))
        self._event("ShipmentDispatched", "shipment", ship_id,
                    f"{tracking} scheduled with {carrier} from {supplier['city']} — ETA {eta}.", "info")
        return ship_id

    def _approval_row(self, order_id, reason, requested_by):
        insert(self.conn, "approvals", dict(
            order_id=order_id, reason=reason, status="pending", requested_by=requested_by,
            created_at=engines.now_iso()))

    def award_rfq(self, rfq_id, bid_id):
        rfq = q1(self.conn, "SELECT * FROM rfqs WHERE id=?", (rfq_id,))
        if not rfq:
            raise ServiceError("Unknown RFQ", 404)
        if rfq["status"] != "open":
            raise ServiceError("RFQ is already closed", 409)
        bid = q1(self.conn, "SELECT * FROM bids WHERE id=? AND rfq_id=?", (bid_id, rfq_id))
        if not bid or bid["status"] != "received":
            raise ServiceError("Bid is not available for award", 409)
        supplier = q1(self.conn, "SELECT * FROM suppliers WHERE id=?", (bid["supplier_id"],))
        project = self._project(rfq["project_id"])
        policies = self.policies()
        pol = engines.evaluate_policy(float(bid["landed_total"]), supplier, bid["match_level"], policies,
                                      today_spend=self._today_spend())
        if pol["decision"] == "BLOCKED":
            return {"ok": False, "message": "Award blocked by policy", "policy": pol}
        breakdown = engines.jloads(bid["landed_breakdown"], {})
        po = self._next_po()
        status = "approved" if pol["decision"] == "AUTO_APPROVED" else "pending_approval"
        eta = (engines.now_dt() + timedelta(days=int(breakdown.get("eta_days", 3)))).date().isoformat()
        order_id = insert(self.conn, "orders", dict(
            po_number=po, rfq_id=rfq_id, bid_id=bid_id, requirement_id=rfq["requirement_id"],
            project_id=rfq["project_id"], supplier_id=bid["supplier_id"], product_id=bid["product_id"],
            qty=rfq["qty"], unit_price=bid["unit_price"], landed_cost=bid["landed_total"],
            landed_breakdown=bid["landed_breakdown"], match_level=bid["match_level"], status=status,
            approval_required=1 if status == "pending_approval" else 0,
            approved_by="policy: auto-approved" if status == "approved" else None,
            created_at=engines.now_iso(), eta=eta, notes=f"Awarded from RFQ {rfq['code']}"))
        execute(self.conn, "UPDATE rfqs SET status='awarded', awarded_bid_id=?, awarded_supplier_id=?, closed_at=? WHERE id=?",
                (bid_id, bid["supplier_id"], engines.now_iso(), rfq_id))
        execute(self.conn, "UPDATE bids SET status='awarded' WHERE id=?", (bid_id,))
        execute(self.conn, "UPDATE bids SET status='declined' WHERE rfq_id=? AND id<>? AND status='received'", (rfq_id, bid_id))
        if rfq["requirement_id"]:
            execute(self.conn, "UPDATE requirements SET status='ordered' WHERE id=?", (rfq["requirement_id"],))
        if status == "approved":
            order = self._order(order_id)
            self._create_shipment(order, dict(supplier), project, breakdown)
            self._event("PurchaseOrderApproved", "order", order_id,
                        f"{po} auto-approved by policy after RFQ {rfq['code']} award.", "success")
        else:
            self._approval_row(order_id, "; ".join(pol["reasons"]), "Procurement Agent")
            self._event("PurchaseOrderCreated", "order", order_id,
                        f"{po} raised from RFQ {rfq['code']} — awaiting approval ({'; '.join(pol['reasons'])}).", "warning")
        self._event("RFQAwarded", "rfq", rfq_id,
                    f"{rfq['code']} awarded to {supplier['name']} at £{float(bid['landed_total']):,.2f} landed.", "success")
        self._audit("procurement_agent", "rfq.award", "rfq", rfq_id, f"bid #{bid_id} → {po}")
        return {"ok": True, "order": self._order(order_id), "policy": pol}

    def approve_order(self, order_id, actor="J. Powell"):
        order = self._order(order_id)
        if not order:
            raise ServiceError("Unknown order", 404)
        if order["status"] != "pending_approval":
            return {"ok": False, "message": f"Order is '{order['status']}', not awaiting approval"}
        execute(self.conn, "UPDATE orders SET status='approved', approved_by=? WHERE id=?", (actor, order_id))
        execute(self.conn, "UPDATE approvals SET status='approved', decided_by=?, decided_at=? WHERE order_id=? AND status='pending'",
                (actor, engines.now_iso(), order_id))
        supplier = q1(self.conn, "SELECT * FROM suppliers WHERE id=?", (order["supplier_id"],))
        project = self._project(order["project_id"])
        self._create_shipment(order, dict(supplier), project, order["landed_breakdown"])
        self._event("PurchaseOrderApproved", "order", order_id, f"{order['po_number']} approved by {actor}.", "success")
        self._audit(actor, "order.approve", "order", order_id, order["po_number"])
        return {"ok": True, "order": self._order(order_id)}

    def reject_order(self, order_id, actor="J. Powell", reason="Rejected by approver"):
        order = self._order(order_id)
        if not order:
            raise ServiceError("Unknown order", 404)
        if order["status"] not in ("pending_approval", "approved"):
            return {"ok": False, "message": f"Order is '{order['status']}' and cannot be rejected"}
        execute(self.conn, "UPDATE orders SET status='rejected' WHERE id=?", (order_id,))
        execute(self.conn, "UPDATE approvals SET status='rejected', decided_by=?, decided_at=?, notes=? WHERE order_id=? AND status='pending'",
                (actor, engines.now_iso(), reason, order_id))
        self._event("PurchaseOrderRejected", "order", order_id, f"{order['po_number']} rejected by {actor}: {reason}", "warning")
        self._audit(actor, "order.reject", "order", order_id, reason)
        return {"ok": True, "order": self._order(order_id)}

    def receive_order(self, order_id, actor="warehouse"):
        order = self._order(order_id)
        if not order:
            raise ServiceError("Unknown order", 404)
        if order["status"] not in ("approved", "in_transit"):
            return {"ok": False, "message": f"Order is '{order['status']}' and cannot be received"}
        execute(self.conn, "UPDATE orders SET status='delivered', received_at=? WHERE id=?",
                (engines.now_iso(), order_id))
        inv = q1(self.conn, "SELECT * FROM inventory WHERE product_id=? ORDER BY CASE WHEN warehouse LIKE 'Central%' THEN 0 ELSE 1 END, id LIMIT 1",
                 (order["product_id"],))
        if inv:
            execute(self.conn, "UPDATE inventory SET on_hand = on_hand + ?, updated_at=? WHERE id=?",
                    (order["qty"], engines.now_iso(), inv["id"]))
            inv_id = inv["id"]
        else:
            inv_id = insert(self.conn, "inventory", dict(
                product_id=order["product_id"], warehouse="Central Yard — Manchester", lat=53.4808, lon=-2.2426,
                on_hand=order["qty"], reserved=0, reorder_point=0, safety_stock=0, max_stock=order["qty"] * 3,
                unit_cost=order["unit_price"], avg_daily_usage=1, lead_time_days=3, updated_at=engines.now_iso()))
        insert(self.conn, "stock_movements", dict(
            inventory_id=inv_id, type="in", qty=order["qty"], reference=order["po_number"],
            reason="Goods receipt", created_at=engines.now_iso()))
        execute(self.conn, "UPDATE shipments SET status='delivered', progress=1.0 WHERE order_id=?", (order_id,))
        if order.get("requirement_id"):
            execute(self.conn, "UPDATE requirements SET status='fulfilled' WHERE id=?", (order["requirement_id"],))
        self._event("DeliveryCompleted", "order", order_id,
                    f"{order['po_number']} received into stock (+{order['qty']:g} {order.get('unit') or 'units'}).", "success")
        self._audit(actor, "order.receive", "order", order_id, order["po_number"])
        return {"ok": True, "order": self._order(order_id), "inventory_id": inv_id}

    def list_approvals(self):
        return q(self.conn, """
            SELECT a.*, o.po_number, o.landed_cost, o.qty, o.product_id, o.project_id,
                   s.name AS supplier_name, p.name AS product_name, p.unit
            FROM approvals a
            LEFT JOIN orders o ON o.id = a.order_id
            LEFT JOIN suppliers s ON s.id = o.supplier_id
            LEFT JOIN products p ON p.id = o.product_id
            ORDER BY CASE a.status WHEN 'pending' THEN 0 ELSE 1 END, a.created_at DESC""")

    # ------------------------------------------------------------------ #
    # Inventory & replenishment
    # ------------------------------------------------------------------ #

    def _inventory_rows(self):
        rows = q(self.conn, """
            SELECT i.*, p.name AS product_name, p.sku, p.unit, p.category, p.brand
            FROM inventory i JOIN products p ON p.id = i.product_id
            ORDER BY i.warehouse, p.name""")
        return rows

    def _inventory_view(self, inv):
        row = dict(inv)
        core = engines.propose_replenishment(row)
        available = core["available"]
        row["available"] = available
        row["value"] = round(float(row["on_hand"]) * float(row["unit_cost"]), 2)
        row["health"] = round(min(1.0, available / max(float(row["reorder_point"]), 1) * 0.75), 3) if float(row["reorder_point"]) > 0 else 1.0
        if available <= float(row["reorder_point"]):
            row["status"] = "reorder"
        elif available <= float(row["reorder_point"]) * 1.5:
            row["status"] = "watch"
        else:
            row["status"] = "ok"
        row["core"] = core
        return row

    def list_inventory(self):
        return [self._inventory_view(r) for r in self._inventory_rows()]

    def _best_supply(self, product, qty, lat, lon, required_by=None, policies=None):
        policies = policies or self.policies()
        cands = self._candidate_set(product, qty, required_by, lat, lon, min_quality=0.0,
                                    allow_substitutes=False)
        # replenishment ignores requirement-level quality floors; policy floor 0.70 applies
        for c in cands:
            if not c.get("excluded_reason") and float(c["quality_score"]) < 0.70:
                c["excluded_reason"] = "Quality below replenishment floor 0.70"
                c["feasible"] = False
                c["rank"] = None
                c["score"] = 0.0
        feasible = [c for c in cands if not c.get("excluded_reason")]
        feasible.sort(key=lambda c: c.get("score", 0), reverse=True)
        return cands, (feasible[0] if feasible else None)

    def _proposal_for(self, inv_row, policies=None, today_spend=None):
        policies = policies or self.policies()
        view = self._inventory_view(inv_row)
        core = view["core"]
        if not core["needs_reorder"]:
            return None
        product = self._product(view["product_id"])
        cands, best = self._best_supply(product, core["suggested_qty"], view["lat"], view["lon"])
        feasible = [c for c in cands if not c.get("excluded_reason")]
        mode = str(policies.get("automation_mode", "approval_required"))
        auto_limit = float(policies.get("auto_approve_limit", 250))
        proposal = {
            "inventory_id": view["id"], "product_id": view["product_id"], "product_name": view["product_name"],
            "sku": view["sku"], "unit": view["unit"], "category": view["category"],
            "warehouse": view["warehouse"], "on_hand": view["on_hand"], "reserved": view["reserved"],
            "available": view["available"], "reorder_point": view["reorder_point"],
            "safety_stock": view["safety_stock"], "max_stock": view["max_stock"],
            "avg_daily_usage": view["avg_daily_usage"], "unit_cost": view["unit_cost"],
            "gap_to_reorder": core["gap_to_reorder"], "lead_time_demand": core["lead_time_demand"],
            "eoq": core["eoq"], "suggested_qty": core["suggested_qty"], "days_of_cover": core["days_of_cover"],
            "stockout_risk": core["stockout_risk"], "forecast_7d": core["forecast_7d"],
            "forecast_30d": core["forecast_30d"], "lead_time_days": core["lead_time_days"],
            "automation_mode": mode, "best_supply": None, "landed": None,
            "action": None, "policy_preview": None, "savings_vs_worst": 0.0, "urgency_score": 0,
        }
        if best:
            landed = best["landed"]
            total = landed["total"]
            supplier = q1(self.conn, "SELECT * FROM suppliers WHERE id=?", (best["supplier_id"],))
            preview = engines.evaluate_policy(total, supplier, best["match_level"], policies,
                                              today_spend=self._today_spend() if today_spend is None else today_spend)
            if mode == "manual":
                action = "MANUAL_REVIEW"
            elif mode == "recommend":
                action = "RECOMMENDATION"
            elif mode == "approval_required":
                action = "APPROVAL_REQUIRED"
            elif mode == "auto_limit":
                action = "AUTO_APPROVED" if total <= auto_limit and preview["decision"] != "BLOCKED" else ("BLOCKED" if preview["decision"] == "BLOCKED" else "APPROVAL_REQUIRED")
            elif mode == "full_auto":
                action = "BLOCKED" if preview["decision"] == "BLOCKED" else "AUTO_APPROVED"
            else:
                action = "APPROVAL_REQUIRED"
            proposal.update({
                "best_supply": {
                    "supplier_id": best["supplier_id"], "supplier": best["supplier"],
                    "offer_id": best["offer_id"], "product_id": best["product_id"],
                    "product_name": best["product"]["name"], "unit_price": best["offer"]["unit_price"],
                    "eta_days": best["eta_days"], "match_level": best["match_level"],
                    "distance_km": best["distance_km"], "score": best["score"],
                },
                "landed": landed, "action": action, "policy_preview": preview,
                "savings_vs_worst": round(max(c["landed"]["total"] for c in feasible) - total, 2) if len(feasible) > 1 else 0.0,
            })
        else:
            proposal["action"] = "NO_SUPPLY"
        cover = core["days_of_cover"]
        urgency = 0
        if cover is not None:
            urgency = max(0, 100 - int(min(100, cover / max(core["lead_time_days"], 1) * 50)))
        if core["available"] <= 0:
            urgency = 100
        proposal["urgency_score"] = urgency
        return proposal

    def inventory_proposals(self):
        policies = self.policies()
        spend = self._today_spend()
        out = []
        for row in self._inventory_rows():
            p = self._proposal_for(row, policies, spend)
            if p:
                out.append(p)
        order = {"critical": 0, "high": 1, "moderate": 2, None: 3}
        out.sort(key=lambda p: (order.get(p["stockout_risk"], 3), -p["urgency_score"]))
        return out

    def replenish(self, inventory_id):
        inv = q1(self.conn, "SELECT * FROM inventory WHERE id=?", (inventory_id,))
        if not inv:
            raise ServiceError("Unknown inventory item", 404)
        inv_row = q1(self.conn, """
            SELECT i.*, p.name AS product_name, p.sku, p.unit, p.category, p.brand
            FROM inventory i JOIN products p ON p.id = i.product_id WHERE i.id=?""", (inventory_id,))
        proposal = self._proposal_for(inv_row)
        if not proposal:
            return {"ok": False, "message": "Stock is above the reorder point — no replenishment needed"}
        if proposal["action"] == "NO_SUPPLY":
            return {"ok": False, "message": "No feasible supplier offer for this product"}
        if proposal["action"] == "BLOCKED":
            return {"ok": False, "message": "Blocked by policy", "policy": proposal["policy_preview"]}
        best = proposal["best_supply"]
        landed = proposal["landed"]
        policies = self.policies()
        auto = proposal["action"] == "AUTO_APPROVED"
        po = self._next_po()
        eta = (engines.now_dt() + timedelta(days=int(landed["eta_days"]))).date().isoformat()
        order_id = insert(self.conn, "orders", dict(
            po_number=po, rfq_id=None, bid_id=None, requirement_id=None, project_id=None,
            supplier_id=best["supplier_id"], product_id=inv_row["product_id"], qty=proposal["suggested_qty"],
            unit_price=best["unit_price"], landed_cost=landed["total"], landed_breakdown=_j(landed),
            match_level=best["match_level"], status="approved" if auto else "pending_approval",
            approval_required=0 if auto else 1,
            approved_by="policy: auto-replenishment" if auto else None,
            created_at=engines.now_iso(), eta=eta,
            notes=f"Auto-replenishment: {proposal['warehouse']} below reorder point"))
        if auto:
            order = self._order(order_id)
            supplier = q1(self.conn, "SELECT * FROM suppliers WHERE id=?", (best["supplier_id"],))
            self._create_shipment(order, dict(supplier), None, landed)
            self._event("InventoryReplenishmentOrdered", "order", order_id,
                        f"{po} auto-created for {proposal['suggested_qty']} {proposal['unit']} {proposal['product_name']} — landed £{landed['total']:,.2f}.",
                        "success")
        else:
            self._approval_row(order_id, "; ".join(proposal["policy_preview"]["reasons"]) or "Replenishment policy requires approval",
                               "Replenishment Agent")
            self._event("PurchaseOrderCreated", "order", order_id,
                        f"{po} raised for {proposal['suggested_qty']} {proposal['unit']} {proposal['product_name']} — awaiting approval.",
                        "warning")
        self._audit("replenishment_agent", "inventory.replenish", "inventory", inventory_id,
                    f"{proposal['suggested_qty']} units → {po}")
        return {"ok": True, "order": self._order(order_id),
                "approval_required": not auto, "proposal": proposal}

    def adjust_inventory(self, inventory_id, delta, reason="Manual adjustment", actor="user"):
        inv = q1(self.conn, "SELECT * FROM inventory WHERE id=?", (inventory_id,))
        if not inv:
            raise ServiceError("Unknown inventory item", 404)
        try:
            delta = float(delta)
        except (TypeError, ValueError):
            raise ServiceError("delta must be a number", 422)
        new_on_hand = max(0.0, float(inv["on_hand"]) + delta)
        execute(self.conn, "UPDATE inventory SET on_hand=?, updated_at=? WHERE id=?",
                (new_on_hand, engines.now_iso(), inventory_id))
        insert(self.conn, "stock_movements", dict(
            inventory_id=inventory_id, type="in" if delta >= 0 else "out", qty=abs(delta),
            reference="MANUAL", reason=reason, created_at=engines.now_iso()))
        available = new_on_hand - float(inv["reserved"])
        row = q1(self.conn, """
            SELECT i.*, p.name AS product_name, p.sku, p.unit, p.category, p.brand
            FROM inventory i JOIN products p ON p.id = i.product_id WHERE i.id=?""", (inventory_id,))
        if available <= float(inv["reorder_point"]):
            self._event("InventoryLow", "inventory", inventory_id,
                        f"{row['product_name']} at {row['warehouse']} below reorder point (available {available:g} vs {row['reorder_point']:g}).",
                        "warning")
        self._audit(actor, "inventory.adjust", "inventory", inventory_id, f"delta {delta:+g}: {reason}")
        return {"ok": True, "inventory": self._inventory_view(row)}

    def stock_movements(self, inventory_id=None, limit=40):
        if inventory_id:
            return q(self.conn, """
                SELECT m.*, p.name AS product_name, p.unit, i.warehouse FROM stock_movements m
                JOIN inventory i ON i.id = m.inventory_id JOIN products p ON p.id = i.product_id
                WHERE m.inventory_id=? ORDER BY m.created_at DESC LIMIT ?""", (inventory_id, limit))
        return q(self.conn, """
            SELECT m.*, p.name AS product_name, p.unit, i.warehouse FROM stock_movements m
            JOIN inventory i ON i.id = m.inventory_id JOIN products p ON p.id = i.product_id
            ORDER BY m.created_at DESC LIMIT ?""", (limit,))

    # ------------------------------------------------------------------ #
    # Logistics
    # ------------------------------------------------------------------ #

    def list_shipments(self):
        return q(self.conn, """
            SELECT sh.*, s.name AS supplier_name, pr.code AS project_code, pr.name AS project_name,
                   o.po_number, o.landed_cost AS order_value
            FROM shipments sh
            LEFT JOIN suppliers s ON s.id = sh.supplier_id
            LEFT JOIN projects pr ON pr.id = sh.project_id
            LEFT JOIN orders o ON o.id = sh.order_id
            ORDER BY CASE sh.status WHEN 'delayed' THEN 0 WHEN 'in_transit' THEN 1 WHEN 'scheduled' THEN 2 ELSE 3 END,
                     sh.eta""")

    def route_plan(self, body: dict):
        start = body.get("start") or {"name": "Central Yard — Manchester", "lat": 53.4808, "lon": -2.2426}
        stops = body.get("stops") or []
        if not stops:
            raise ServiceError("At least one stop is required", 422)
        clean = []
        for s in stops:
            try:
                clean.append({"name": str(s.get("name") or "Stop"), "lat": float(s["lat"]), "lon": float(s["lon"])})
            except (KeyError, TypeError, ValueError):
                raise ServiceError("Each stop needs numeric lat and lon", 422)
        mode = body.get("mode") or "Van"
        return engines.optimise_route({"name": start.get("name", "Depot"), "lat": float(start["lat"]), "lon": float(start["lon"])},
                                      clean, mode)

    # ------------------------------------------------------------------ #
    # Robotics / devices / protocols
    # ------------------------------------------------------------------ #

    def list_robots(self):
        rows = q(self.conn, "SELECT * FROM robots ORDER BY id")
        for r in rows:
            r["capabilities"] = engines.jloads(r.get("capabilities"), [])
        return rows

    def assign_robot(self, robot_id, body: dict):
        robot = q1(self.conn, "SELECT * FROM robots WHERE id=?", (robot_id,))
        if not robot:
            raise ServiceError("Unknown robot", 404)
        task = (body.get("task") or "").strip()
        if not task:
            raise ServiceError("task is required", 422)
        if robot["status"] in ("maintenance", "offline"):
            return {"ok": False, "message": f"{robot['name']} is {robot['status']} and cannot accept tasks"}
        if float(robot["battery"]) < 15:
            return {"ok": False, "message": f"{robot['name']} battery too low ({robot['battery']}%)"}
        project_id = body.get("project_id")
        priority = body.get("priority") or "medium"
        execute(self.conn, "UPDATE robots SET status='working', current_task=?, last_seen=? WHERE id=?",
                (task, engines.now_iso(), robot_id))
        insert(self.conn, "robot_tasks", dict(robot_id=robot_id, task=task, project_id=project_id,
                                              priority=priority, status="assigned", created_at=engines.now_iso()))
        self._event("RobotTaskAssigned", "robot", robot_id, f"{robot['name']} assigned: {task}.", "info")
        self._audit("dispatcher", "robot.assign", "robot", robot_id, task)
        out = q1(self.conn, "SELECT * FROM robots WHERE id=?", (robot_id,))
        out["capabilities"] = engines.jloads(out.get("capabilities"), [])
        return {"ok": True, "robot": out}

    def list_robot_tasks(self):
        return q(self.conn, """
            SELECT t.*, r.name AS robot_name, r.code AS robot_code FROM robot_tasks t
            LEFT JOIN robots r ON r.id = t.robot_id ORDER BY t.created_at DESC LIMIT 30""")

    def list_devices(self):
        return q(self.conn, "SELECT * FROM devices ORDER BY id")

    def list_protocols(self):
        rows = q(self.conn, "SELECT * FROM protocols ORDER BY layer, id")
        for r in rows:
            r["environments"] = engines.jloads(r.get("environments"), ["any"])
        return rows

    def select_protocol(self, body: dict):
        environment = str(body.get("environment") or "urban").lower()
        profile = str(body.get("profile") or "balanced").lower()
        try:
            min_bw = float(body.get("min_bandwidth_mbps") or 0)
        except (TypeError, ValueError):
            min_bw = 0.0
        links = [p for p in self.list_protocols() if p["layer"] == "link"]
        out = engines.score_protocols(links, environment, profile, min_bw)
        if out["primary"]:
            p = out["primary"]
            out["rationale"] = (
                f"{p['name']} ranks first for a {profile} profile in a {environment} environment "
                f"(score {p['score']:.3f}); {p['bandwidth_mbps']:g} Mbps, {p['latency_ms']:g} ms latency, "
                f"{int(p['reliability'] * 100)}% reliability."
            )
            out["adaptive_chain"] = out["chain"]
        else:
            out["rationale"] = "No available link meets the constraints — relax the minimum bandwidth or environment."
        return out

    # ------------------------------------------------------------------ #
    # Digital twin: disruption simulation
    # ------------------------------------------------------------------ #

    def twin_simulate(self, body: dict):
        scenario = str(body.get("scenario") or "supplier_failure")
        magnitude = float(body.get("magnitude") or 0.5)
        magnitude = max(0.05, min(1.5, magnitude))
        target_id = body.get("target_id")
        if scenario == "route_disruption":
            return self._twin_route(target_id, magnitude)
        if scenario == "demand_spike":
            return self._twin_demand(target_id, magnitude)
        if scenario == "price_shock":
            return self._twin_price(target_id, magnitude)
        return self._twin_supplier(target_id, magnitude)

    def _twin_supplier(self, target_id, magnitude):
        if target_id is None:
            row = q1(self.conn, "SELECT id FROM suppliers WHERE banned=0 AND id IN (SELECT supplier_id FROM offers) ORDER BY risk_score DESC LIMIT 1")
            target_id = row["id"]
        supplier = self._supplier(int(target_id))
        if not supplier:
            raise ServiceError("Unknown supplier", 404)
        affected = []
        exposed_value = 0.0
        extra_cost = 0.0
        max_delay = 0
        for req in q(self.conn, "SELECT * FROM requirements WHERE status IN ('open','procuring')"):
            analysis = self.analyze_requirement(req["id"])
            rec = analysis["recommended"]
            if not rec:
                continue
            if rec["supplier_id"] == supplier["id"]:
                alt = next((c for c in analysis["candidates"]
                            if not c.get("excluded_reason") and c["supplier_id"] != supplier["id"]), None)
                item = dict(kind="requirement", ref=f"REQ-{req['id']:03d}", name=analysis["product"]["name"],
                            qty=req["qty"], unit=analysis["product"]["unit"], current=rec["landed"]["total"],
                            supplier=supplier["name"])
                if alt:
                    item.update(alternative=alt["supplier"]["name"], alternative_total=alt["landed"]["total"],
                                extra_cost=round(alt["landed"]["total"] - rec["landed"]["total"], 2),
                                delay_days=max(0, alt["eta_days"] - rec["eta_days"]))
                    extra_cost += item["extra_cost"]
                    max_delay = max(max_delay, item["delay_days"])
                else:
                    item.update(alternative=None, alternative_total=None, extra_cost=0.0, delay_days=0)
                exposed_value += rec["landed"]["total"]
                affected.append(item)
        for o in q(self.conn, "SELECT * FROM orders WHERE supplier_id=? AND status IN ('approved','in_transit','pending_approval')", (supplier["id"],)):
            product = self._product(o["product_id"])
            obj = self._project(o["project_id"]) or {"lat": 53.4808, "lon": -2.2426}
            _, best = self._best_supply(product, o["qty"], obj["lat"], obj["lon"])
            cur = float(o["landed_cost"] or 0)
            item = dict(kind="order", ref=o["po_number"], name=product["name"], qty=o["qty"], unit=product["unit"],
                        current=round(cur, 2), supplier=supplier["name"])
            alt_c = None
            cands = self._candidate_set(product, o["qty"], None, obj["lat"], obj["lon"], 0.0, allow_substitutes=True)
            alt_c = next((c for c in cands if not c.get("excluded_reason") and c["supplier_id"] != supplier["id"] and c["product_id"] == product["id"]), None)
            if alt_c:
                item.update(alternative=alt_c["supplier"]["name"], alternative_total=alt_c["landed"]["total"],
                            extra_cost=round(alt_c["landed"]["total"] - cur, 2),
                            delay_days=max(0, alt_c["eta_days"] - int((engines.jloads(o["landed_breakdown"], {}) or {}).get("eta_days", alt_c["eta_days"]))))
                extra_cost += max(0.0, item["extra_cost"])
                max_delay = max(max_delay, item["delay_days"])
            else:
                item.update(alternative=None, alternative_total=None, extra_cost=0.0, delay_days=0)
            exposed_value += cur
            affected.append(item)
        open_rfqs = q(self.conn, "SELECT * FROM rfqs WHERE status='open'")
        affected_rfqs = 0
        for rfq in open_rfqs:
            d = self.rfq_detail(rfq["id"])
            active = [b for b in d["bids"] if b["status"] == "received"]
            if active and all(b["supplier_id"] == supplier["id"] for b in active):
                affected_rfqs += 1
        extra_cost = round(extra_cost * magnitude, 2)
        exposed = round(exposed_value * magnitude, 2)
        risk_points = min(100, 25 * len(affected) + extra_cost / 50 + max_delay * 6)
        resilience = int(max(0, 100 - risk_points))
        severity = "critical" if not affected else ("high" if resilience < 55 else ("medium" if resilience < 75 else "low"))
        mitigations = [
            {"action": f"Fail over affected items to backup suppliers", "impact": f"Restores supply; est. extra cost £{extra_cost:,.2f}, up to +{max_delay} day(s).", "confidence": 0.9},
            {"action": "Split future awards 70/30 across two qualified suppliers", "impact": "Removes single-source exposure on steel, cement and timber.", "confidence": 0.85},
            {"action": f"Raise safety stock cover for critical SKUs by {int(round(magnitude * 100))}%", "impact": "Adds buffer ahead of the next disruption window.", "confidence": 0.78},
            {"action": "Enable auto-approval for failover orders under £2,500", "impact": "Cuts switch-over time from hours to minutes.", "confidence": 0.8},
        ]
        timeline = [
            {"t": "T+0", "label": "Disruption declared", "detail": f"{supplier['name']} loses {int(round(magnitude * 100))}% capacity."},
            {"t": "T+1h", "label": "Impact assessed", "detail": f"{len(affected)} open item(s) exposed; £{exposed:,.2f} at risk."},
            {"t": "T+4h", "label": "Alternatives sourced", "detail": f"Backup quotes generated for every affected item."},
            {"t": "T+1d", "label": "Failover orders placed", "detail": f"Extra spend £{extra_cost:,.2f}; longest delay +{max_delay} day(s)."},
        ]
        return {
            "scenario": "supplier_failure", "title": f"Supplier failure — {supplier['name']}",
            "target": {"type": "supplier", "id": supplier["id"], "name": supplier["name"], "city": supplier["city"], "risk_score": supplier["risk_score"]},
            "magnitude": magnitude, "severity": severity, "resilience_score": resilience,
            "summary": f"If {supplier['name']} loses {int(round(magnitude * 100))}% capacity, {len(affected)} open item(s) worth £{exposed:,.2f} are exposed; failover costs about £{extra_cost:,.2f} with up to {max_delay} day(s) delay.",
            "metrics": [
                {"label": "Items exposed", "value": str(len(affected)), "tone": "warn" if affected else "ok"},
                {"label": "Exposed value", "value": f"£{exposed:,.2f}", "tone": "warn" if exposed else "ok"},
                {"label": "Failover extra cost", "value": f"£{extra_cost:,.2f}", "tone": "bad" if extra_cost > 0 else "ok"},
                {"label": "Max delay", "value": f"+{max_delay} day(s)", "tone": "bad" if max_delay > 2 else ("warn" if max_delay else "ok")},
                {"label": "Open RFQs at risk", "value": str(affected_rfqs), "tone": "warn" if affected_rfqs else "ok"},
                {"label": "Resilience", "value": f"{resilience}/100", "tone": "ok" if resilience >= 75 else ("warn" if resilience >= 50 else "bad")},
            ],
            "details": affected, "timeline": timeline, "mitigations": mitigations,
        }

    def _twin_route(self, target_id, magnitude):
        if target_id is None:
            row = q1(self.conn, "SELECT id FROM shipments WHERE status IN ('in_transit','delayed','scheduled') ORDER BY CASE status WHEN 'in_transit' THEN 0 ELSE 1 END, eta LIMIT 1")
            target_id = row["id"] if row else None
        ship = q1(self.conn, "SELECT * FROM shipments WHERE id=?", (int(target_id),)) if target_id else None
        if not ship:
            raise ServiceError("Unknown shipment", 404)

        def ship_value(s):
            o = q1(self.conn, "SELECT landed_cost FROM orders WHERE id=?", (s["order_id"],)) if s.get("order_id") else None
            return float(o["landed_cost"] or 0) if o else 0.0

        delay_days = max(1, int(round(magnitude * 5)))
        order_value = ship_value(ship)
        related = q(self.conn, "SELECT * FROM shipments WHERE carrier=? AND id<>? AND status IN ('in_transit','scheduled','delayed')",
                    (ship["carrier"], ship["id"]))
        related_ids = [ship["id"]] + [r["id"] for r in related]
        total_value = order_value + sum(ship_value(r) for r in related)
        late_penalty = round(total_value * 0.005 * delay_days, 2)
        co2_alt = round(engines.estimate_co2(ship["distance_km"] * 1.12, ship["mode"]), 2)
        resilience = int(max(0, 100 - (delay_days * 18) - (10 if related else 0) - (8 if ship["status"] == "delayed" else 0)))
        severity = "critical" if delay_days >= 4 else ("high" if delay_days >= 3 else ("medium" if delay_days >= 2 else "low"))
        details = []
        for s in [ship] + related:
            proj = self._project(s["project_id"]) if s.get("project_id") else None
            details.append(dict(kind="shipment", ref=s["tracking_no"],
                                name=f"{s['origin']} → {proj['code'] if proj else 'Central Yard'}",
                                current=round(ship_value(s), 2), delay_days=delay_days,
                                status=s["status"], carrier=s["carrier"]))
        return {
            "scenario": "route_disruption", "title": f"Route disruption — {ship['carrier']}",
            "target": {"type": "shipment", "id": ship["id"], "name": ship["tracking_no"], "carrier": ship["carrier"]},
            "magnitude": magnitude, "severity": severity, "resilience_score": resilience,
            "summary": f"A {delay_days}-day disruption on {ship['carrier']} delays {len(related_ids)} shipment(s) worth £{total_value:,.2f} and adds about £{late_penalty:,.2f} in late-delivery exposure.",
            "metrics": [
                {"label": "Shipments affected", "value": str(len(related_ids)), "tone": "warn"},
                {"label": "Value in transit", "value": f"£{total_value:,.2f}", "tone": "warn"},
                {"label": "Delay", "value": f"+{delay_days} day(s)", "tone": "bad" if delay_days >= 3 else "warn"},
                {"label": "Late-delivery exposure", "value": f"£{late_penalty:,.2f}", "tone": "warn" if late_penalty else "ok"},
                {"label": "Alternative CO₂/mode", "value": f"{co2_alt:g} kg", "tone": "ok"},
                {"label": "Resilience", "value": f"{resilience}/100", "tone": "ok" if resilience >= 70 else "warn"},
            ],
            "details": details,
            "timeline": [
                {"t": "T+0", "label": "Carrier disruption", "detail": f"{ship['carrier']} reports a {delay_days}-day impact on its network."},
                {"t": "T+2h", "label": "Shipments re-planned", "detail": f"{len(related_ids)} shipment(s) re-routed or split."},
                {"t": "T+1d", "label": "Alternative dispatch", "detail": "Consolidated van dispatched from Central Yard for urgent lines."},
                {"t": "T+3d", "label": "Recovery", "detail": "Carrier network restored; remaining backlog clears."},
            ],
            "mitigations": [
                {"action": "Re-route via an alternative carrier (Meridian Offshore Logistics)", "impact": f"Cuts delay by ~{max(1, delay_days - 1)} day(s); adds ~12% to cost.", "confidence": 0.87},
                {"action": "Part-dispatch urgent lines from Central Yard stock", "impact": "Keeps the project critical path moving for 48 hours.", "confidence": 0.9},
                {"action": "Consolidate future loads by project site", "impact": "Reduces exposure to single-carrier network events.", "confidence": 0.75},
            ],
        }

    def _twin_demand(self, target_id, magnitude):
        if target_id is None:
            row = q1(self.conn, "SELECT product_id FROM inventory ORDER BY avg_daily_usage * unit_cost DESC LIMIT 1")
            target_id = row["product_id"]
        inv = q1(self.conn, "SELECT i.*, p.name AS product_name, p.unit, p.category, p.sku FROM inventory i JOIN products p ON p.id=i.product_id WHERE i.product_id=? LIMIT 1", (int(target_id),))
        if not inv:
            raise ServiceError("Unknown product inventory", 404)
        product = self._product(inv["product_id"])
        available = float(inv["on_hand"]) - float(inv["reserved"])
        base_usage = float(inv["avg_daily_usage"])
        new_usage = round(base_usage * (1 + magnitude), 2)
        cover_before = engines.days_of_cover(available, base_usage)
        cover_after = engines.days_of_cover(available, new_usage)
        lead = int(inv["lead_time_days"])
        util = (new_usage * lead) / max(available, 1) if available > 0 else 99.0
        resilience = int(max(0, 100 - (util * 55) - (25 if cover_after is not None and cover_after < lead + 1 else 0)))
        resilience = min(100, resilience)
        core = engines.propose_replenishment(dict(inv, avg_daily_usage=new_usage))
        qty = core["suggested_qty"] if core["needs_reorder"] else max(1, math.ceil(new_usage * 7))
        cands, best = self._best_supply(product, qty, inv["lat"], inv["lon"])
        extra_cost = best["landed"]["total"] if best else round(qty * float(inv["unit_cost"]) * 1.08, 2)
        stockout_date = None
        if cover_after is not None:
            stockout_date = (engines.now_dt() + timedelta(days=cover_after)).date().isoformat()
        severity = "critical" if (cover_after is not None and cover_after < lead) else ("high" if (cover_after is not None and cover_after < lead * 2) else "medium")
        return {
            "scenario": "demand_spike", "title": f"Demand spike — {inv['product_name']}",
            "target": {"type": "product", "id": inv["product_id"], "name": inv["product_name"], "warehouse": inv["warehouse"]},
            "magnitude": magnitude, "severity": severity, "resilience_score": resilience,
            "summary": f"Demand rises {int(round(magnitude * 100))}% to {new_usage:g} {inv['unit']}/day at {inv['warehouse']}. Cover falls from {cover_before if cover_before is not None else '—'} to {cover_after if cover_after is not None else '—'} days; stockout expected {stockout_date or 'immediately'}.",
            "metrics": [
                {"label": "New daily demand", "value": f"{new_usage:g} {inv['unit']}/day", "tone": "warn"},
                {"label": "Available stock", "value": f"{available:g} {inv['unit']}", "tone": "ok" if available > 0 else "bad"},
                {"label": "Days of cover", "value": f"{cover_after if cover_after is not None else '—'} d", "tone": "bad" if (cover_after is not None and cover_after < lead) else "warn"},
                {"label": "Stockout date", "value": stockout_date or "now", "tone": "bad" if (cover_after is not None and cover_after < lead) else "warn"},
                {"label": "Suggested order", "value": f"{qty} {inv['unit']}", "tone": "ok"},
                {"label": "Resilience", "value": f"{resilience}/100", "tone": "ok" if resilience >= 70 else "warn"},
            ],
            "details": [dict(kind="inventory", ref=inv["warehouse"], name=inv["product_name"], current=round(available, 2),
                             new_usage=new_usage, suggested_qty=qty,
                             supplier=best["supplier"]["name"] if best else None,
                             landed_total=best["landed"]["total"] if best else extra_cost)],
            "timeline": [
                {"t": "T+0", "label": "Demand signal", "detail": f"Forecast lifts to {new_usage:g} {inv['unit']}/day ({int(round(magnitude * 100))}% above plan)."},
                {"t": "T+0", "label": "Reorder trigger", "detail": f"Reorder point {inv['reorder_point']:g}; order {qty} {inv['unit']} from {best['supplier']['name'] if best else 'preferred supplier'}."},
                {"t": f"T+{lead}d", "label": "Delivery arrives", "detail": "Stock restored; cover extends to next review cycle."},
            ],
            "mitigations": [
                {"action": f"Place an expedited order for {qty} {inv['unit']} with {best['supplier']['name'] if best else 'the preferred supplier'}", "impact": f"Estimated landed cost £{extra_cost:,.2f}; ETA {best['eta_days'] if best else lead} day(s).", "confidence": 0.92},
                {"action": f"Raise reorder point from {inv['reorder_point']:g} to {math.ceil(inv['reorder_point'] * (1 + magnitude)):g}", "impact": "Protects service level against the higher run-rate.", "confidence": 0.85},
                {"action": "Reserve stock for project #1 and project #4 critical lines", "impact": "Prevents lower-priority consumption of scarce units.", "confidence": 0.8},
            ],
        }

    def _twin_price(self, target_id, magnitude):
        products = [self._parse_product(r) for r in q(self.conn, "SELECT * FROM products")]
        category = None
        if target_id not in (None, ""):
            if str(target_id).isdigit():
                p = next((x for x in products if x["id"] == int(target_id)), None)
                category = p["category"] if p else None
            else:
                category = str(target_id)
        if not category:
            category = "Structural steel"
        open_items = []
        exposure = 0.0
        for req in q(self.conn, "SELECT * FROM requirements WHERE status IN ('open','procuring')"):
            prod = self._product(req["product_id"])
            if prod["category"] != category:
                continue
            analysis = self.analyze_requirement(req["id"])
            rec = analysis["recommended"]
            if not rec:
                continue
            exposure += rec["landed"]["total"]
            open_items.append(dict(kind="requirement", ref=f"REQ-{req['id']:03d}", name=prod["name"], qty=req["qty"],
                                   unit=prod["unit"], current=rec["landed"]["total"],
                                   supplier=rec["supplier"]["name"]))
        for prop in self.inventory_proposals():
            if prop["category"] == category and prop.get("landed"):
                exposure += prop["landed"]["total"]
                open_items.append(dict(kind="replenishment", ref=prop["warehouse"], name=prop["product_name"],
                                       qty=prop["suggested_qty"], unit=prop["unit"], current=prop["landed"]["total"],
                                       supplier=prop["best_supply"]["supplier"]["name"]))
        impact = round(exposure * magnitude, 2)
        resilience = int(max(0, 100 - magnitude * 100 * 2.2))
        severity = "high" if magnitude >= 0.2 else ("medium" if magnitude >= 0.08 else "low")
        category_products = [p for p in products if p["category"] == category]
        return {
            "scenario": "price_shock", "title": f"Price shock — {category}",
            "target": {"type": "category", "id": category, "name": category},
            "magnitude": magnitude, "severity": severity, "resilience_score": resilience,
            "summary": f"A {int(round(magnitude * 100))}% {category.lower()} price rise costs about £{impact:,.2f} across £{exposure:,.2f} of open demand ({len(open_items)} line(s)).",
            "metrics": [
                {"label": "Open exposure", "value": f"£{exposure:,.2f}", "tone": "warn"},
                {"label": "Cost impact", "value": f"+£{impact:,.2f}", "tone": "bad" if impact > 0 else "ok"},
                {"label": "Lines affected", "value": str(len(open_items)), "tone": "warn"},
                {"label": "Resilience", "value": f"{resilience}/100", "tone": "ok" if resilience >= 70 else "warn"},
            ],
            "details": open_items,
            "timeline": [
                {"t": "T+0", "label": "Market signal", "detail": f"{category} prices up {int(round(magnitude * 100))}%."},
                {"t": "T+1d", "label": "Contracts reviewed", "detail": "Framework price locks and index-linked clauses checked."},
                {"t": "T+3d", "label": "Sourcing plan updated", "detail": "Forward-buy and substitute options evaluated."},
            ],
            "mitigations": [
                {"action": "Lock prices with a 90-day framework call-off", "impact": f"Caps exposure at today's rates; protects £{exposure:,.2f} of demand.", "confidence": 0.86},
                {"action": f"Forward-buy the highest-spend line", "impact": f"Hedges the {int(round(magnitude * 100))}% rise; requires approval above auto-approval limit.", "confidence": 0.8},
                {"action": "Qualify an approved substitute", "impact": f"Adds price competition across {len(category_products)} catalogue product(s).", "confidence": 0.74},
            ],
        }

    # ------------------------------------------------------------------ #
    # Policies / governance / events / overview
    # ------------------------------------------------------------------ #

    def update_policy(self, key, value, actor="admin"):
        row = q1(self.conn, "SELECT * FROM policies WHERE key=?", (key,))
        if not row:
            raise ServiceError("Unknown policy", 404)
        kind = row.get("kind") or "number"
        val = str(value)
        if kind == "bool":
            if val.lower() not in ("true", "false"):
                raise ServiceError("Value must be true or false", 422)
            val = val.lower()
        elif kind in ("number", "money"):
            try:
                number = float(val)
            except ValueError:
                raise ServiceError("Value must be numeric", 422)
            if number < 0:
                raise ServiceError("Value cannot be negative", 422)
            floor = engines.STATUTORY_REFUND_FLOORS.get(key)
            if floor is not None and number < floor:
                raise ServiceError(f"'{key}' is protected by the statutory consumer-rights floor ({floor:.0%}) and cannot be reduced by an ordinary commercial policy", 422)
            val = str(number)
        elif kind.startswith("select:"):
            allowed = kind.split(":", 1)[1].split(",")
            if val not in allowed:
                raise ServiceError(f"Value must be one of: {', '.join(allowed)}", 422)
        execute(self.conn, "UPDATE policies SET value=? WHERE key=?", (val, key))
        self._event("PolicyUpdated", "policy", 0, f"Policy '{row['label']}' set to {val}.", "info")
        self._audit(actor, "policy.update", "policy", 0, f"{key}={val}")
        return {"ok": True, "policies": self.policy_rows()}

    def events(self, limit=60):
        rows = q(self.conn, "SELECT * FROM events ORDER BY created_at DESC, id DESC LIMIT ?", (limit,))
        for r in rows:
            r["payload"] = engines.jloads(r.get("payload"), {})
        return rows

    def audit(self, limit=60):
        return q(self.conn, "SELECT * FROM audit_log ORDER BY created_at DESC, id DESC LIMIT ?", (limit,))

    def ip_registry(self):
        return q(self.conn, "SELECT * FROM ip_registry ORDER BY id")

    def overview(self):
        reqs = self.list_requirements()
        proposals = self.inventory_proposals()
        inventory = self.list_inventory()
        orders = self.list_orders()
        shipments = self.list_shipments()
        robots = self.list_robots()
        rfqs = self.list_rfqs()
        approvals = self.list_approvals()
        suppliers = self.list_suppliers()
        policies = self.policies()

        pipeline = []
        savings = 0.0
        for req in reqs:
            if req["status"] in ("open", "procuring"):
                a = self.analyze_requirement(req["id"])
                rec = a["recommended"]
                savings += a["savings"]["vs_worst"]
                pipeline.append({
                    "requirement_id": req["id"], "project_code": req["project_code"], "product_name": req["product_name"],
                    "qty": req["qty"], "unit": req["unit"], "required_by": req["required_by"],
                    "priority": req["priority"], "status": req["status"], "rfq_id": req["rfq_id"],
                    "recommended_supplier": rec["supplier"]["name"] if rec else None,
                    "recommended_supplier_id": rec["supplier_id"] if rec else None,
                    "landed_total": rec["landed"]["total"] if rec else None,
                    "eta_days": rec["eta_days"] if rec else None,
                    "score": rec["score"] if rec else None,
                    "match_level": rec["match_level"] if rec else None,
                    "savings": a["savings"]["vs_worst"],
                    "agent_count": len(a["agent_trace"]),
                })
        for p in proposals:
            savings += p.get("savings_vs_worst") or 0

        active_orders = [o for o in orders if o["status"] not in ("rejected", "cancelled")]
        spend_total = round(sum(float(o["landed_cost"] or 0) for o in active_orders), 2)
        spend_by_category: dict[str, float] = {}
        for o in active_orders:
            spend_by_category[o.get("category") or "Other"] = round(spend_by_category.get(o.get("category") or "Other", 0.0) + float(o["landed_cost"] or 0), 2)

        inv_value = round(sum(i["value"] for i in inventory), 2)
        low = [i for i in inventory if i["status"] == "reorder"]
        watch = [i for i in inventory if i["status"] == "watch"]
        ok = [i for i in inventory if i["status"] == "ok"]
        pending_approvals = [a for a in approvals if a["status"] == "pending"]
        ot_rows = [(float(s["on_time_rate"]), int(s["offer_count"] or 0)) for s in suppliers if (s["offer_count"] or 0) > 0]
        on_time = round(sum(rate * cnt for rate, cnt in ot_rows) / sum(cnt for _, cnt in ot_rows), 4) if ot_rows else 0.0
        fleet_ready = sum(1 for r in robots if r["status"] not in ("maintenance", "offline"))
        co2 = round(sum(float(s["co2_kg"] or 0) for s in shipments if s["status"] != "delivered"), 2)

        sales_open = q1(self.conn, "SELECT COUNT(*) AS c FROM sales_orders WHERE status IN ('sourcing','in_progress')")["c"] if self._has_table("sales_orders") else 0
        workers_available = q1(self.conn, "SELECT COUNT(*) AS c FROM workers WHERE available=1")["c"] if self._has_table("workers") else 0
        mp_offers = q1(self.conn, "SELECT COUNT(*) AS c FROM marketplace_offers WHERE active=1")["c"] if self._has_table("marketplace_offers") else 0
        supplier_perf = sorted(suppliers, key=lambda s: s["rating"], reverse=True)[:6]
        supplier_perf = [dict(id=s["id"], name=s["name"], city=s["city"], rating=s["rating"], on_time_rate=s["on_time_rate"],
                              quality_score=s["quality_score"], risk_score=s["risk_score"], preferred=s["preferred"]) for s in supplier_perf]

        order_status = {}
        for o in orders:
            order_status[o["status"]] = order_status.get(o["status"], 0) + 1
        shipment_status = {}
        for s in shipments:
            shipment_status[s["status"]] = shipment_status.get(s["status"], 0) + 1

        return {
            "generated_at": engines.now_iso(),
            "kpis": {
                "open_requirements": sum(1 for r in reqs if r["status"] in ("open", "procuring")),
                "active_rfqs": sum(1 for r in rfqs if r["status"] == "open"),
                "open_orders": sum(1 for o in active_orders if o["status"] in ("approved", "in_transit", "pending_approval")),
                "pending_approvals": len(pending_approvals),
                "inventory_value": inv_value,
                "low_stock": len(low),
                "watch_stock": len(watch),
                "spend_total": spend_total,
                "savings_identified": round(savings, 2),
                "on_time_rate": on_time,
                "fleet_ready": fleet_ready,
                "fleet_total": len(robots),
                "co2_in_flight_kg": co2,
                "automation_mode": policies.get("automation_mode", "approval_required"),
                "suppliers": len(suppliers),
                "products": len(self.list_products()),
                "commerce_open_orders": sales_open,
                "workers_available": workers_available,
                "marketplace_offers": mp_offers,
            },
            "pipeline": pipeline,
            "proposals": proposals[:6],
            "low_stock": [dict(id=i["id"], product_id=i["product_id"], product_name=i["product_name"], warehouse=i["warehouse"],
                               available=i["available"], reorder_point=i["reorder_point"], unit=i["unit"],
                               status=i["status"], days_of_cover=i["core"]["days_of_cover"]) for i in low[:6]],
            "spend_by_category": [{"label": k, "value": v} for k, v in sorted(spend_by_category.items(), key=lambda kv: kv[1], reverse=True)],
            "supplier_performance": supplier_perf,
            "inventory_health": {"ok": len(ok), "watch": len(watch), "reorder": len(low)},
            "order_status": order_status,
            "shipment_status": shipment_status,
            "rfqs": rfqs,
            "approvals": pending_approvals,
            "shipments": [dict(id=s["id"], tracking_no=s["tracking_no"], status=s["status"], eta=s["eta"],
                               supplier_name=s["supplier_name"], destination=s["destination"], progress=s["progress"],
                               delay_reason=s["delay_reason"], carrier=s["carrier"]) for s in shipments],
            "robots": [dict(id=r["id"], name=r["name"], code=r["code"], status=r["status"], battery=r["battery"],
                            sector=r["sector"], current_task=r["current_task"]) for r in robots],
            "events": self.events(12),
        }

    def report_meta(self):
        ip = self.ip_registry()
        maturity = {}
        for row in ip:
            maturity[row["maturity"]] = maturity.get(row["maturity"], 0) + 1
        return {
            "system": "AI Supply Chain Management System",
            "version": "1.7.2",
            "generated_at": engines.now_iso(),
            "stats": {
                "suppliers": q1(self.conn, "SELECT COUNT(*) AS c FROM suppliers")["c"],
                "products": q1(self.conn, "SELECT COUNT(*) AS c FROM products")["c"],
                "offers": q1(self.conn, "SELECT COUNT(*) AS c FROM offers")["c"],
                "projects": q1(self.conn, "SELECT COUNT(*) AS c FROM projects")["c"],
                "requirements": q1(self.conn, "SELECT COUNT(*) AS c FROM requirements")["c"],
                "inventory_locations": q1(self.conn, "SELECT COUNT(DISTINCT warehouse) AS c FROM inventory")["c"],
                "robots": q1(self.conn, "SELECT COUNT(*) AS c FROM robots")["c"],
                "iot_devices": q1(self.conn, "SELECT COUNT(*) AS c FROM devices")["c"],
                "protocols": q1(self.conn, "SELECT COUNT(*) AS c FROM protocols")["c"],
                "policies": q1(self.conn, "SELECT COUNT(*) AS c FROM policies")["c"],
                "technologies_reviewed": len(ip),
                "sales_orders": q1(self.conn, "SELECT COUNT(*) AS c FROM sales_orders")["c"] if self._has_table("sales_orders") else 0,
                "channels": q1(self.conn, "SELECT COUNT(*) AS c FROM channels")["c"] if self._has_table("channels") else 0,
                "workers": q1(self.conn, "SELECT COUNT(*) AS c FROM workers")["c"] if self._has_table("workers") else 0,
                "marketplace_offers": q1(self.conn, "SELECT COUNT(*) AS c FROM marketplace_offers WHERE active=1")["c"] if self._has_table("marketplace_offers") else 0,
            },
            "maturity": maturity,
            "endpoints": [
                "GET /api/health", "GET /api/overview", "GET /api/suppliers", "GET /api/products",
                "GET /api/projects", "GET /api/requirements", "GET /api/requirements/{id}/analysis",
                "POST /api/requirements", "POST /api/requirements/{id}/procure", "GET /api/rfqs",
                "GET /api/rfqs/{id}", "POST /api/rfqs/{id}/simulate-bid", "POST /api/rfqs/{id}/award",
                "GET /api/orders", "POST /api/orders/{id}/approve", "POST /api/orders/{id}/reject",
                "POST /api/orders/{id}/receive", "GET /api/approvals", "GET /api/inventory",
                "GET /api/inventory/proposals", "POST /api/inventory/{id}/replenish",
                "POST /api/inventory/{id}/adjust", "GET /api/stock-movements", "GET /api/shipments",
                "POST /api/logistics/route", "GET /api/robots", "POST /api/robots/{id}/assign",
                "GET /api/robot-tasks", "GET /api/devices", "GET /api/protocols", "POST /api/protocols/select",
                "POST /api/twin/simulate", "GET /api/policies", "POST /api/policies", "GET /api/events",
                "GET /api/audit", "GET /api/ip-registry", "GET /api/report", "POST /api/demo/reset",
                "GET /api/channels", "GET /api/marketplace-offers", "GET /api/workers", "GET /api/labour-bookings",
                "GET /api/delivery-services", "GET /api/commerce/summary", "GET /api/fulfilment/options",
                "GET /api/sales-orders", "GET /api/sales-orders/{id}", "POST /api/sales-orders",
                "POST /api/sales-orders/{id}/fulfil", "POST /api/workers/{id}/book", "POST /api/workers/{id}/release",
                "GET /api/market/signals", "GET /api/market/advice",
                "GET /api/rental-agreements", "POST /api/rental-agreements/{id}/return",
                "GET /api/subscriptions", "POST /api/subscriptions/{id}/status", "POST /api/subscriptions/{id}/deliver",
                "GET /api/contracts", "POST /api/contracts", "POST /api/contracts/{id}/calloff",
                "GET /api/returns", "POST /api/returns", "GET /api/recommerce", "GET /api/surplus",
                "POST /api/surplus/{id}/act", "POST /api/returns/{id}/approve", "POST /api/returns/{id}/reject",
                "GET /api/quarantine", "POST /api/quarantine/{id}/resolve",
                "GET /api/suppliers/scorecards", "GET /api/suppliers/{id}/scorecard", "POST /api/suppliers/onboard",
                "GET /api/supplier-applications", "POST /api/supplier-applications/{id}/decide",
                "GET /api/price-alerts", "POST /api/price-alerts/scan", "POST /api/price-alerts/{id}/ack", "GET /api/price-history",
                "GET /api/integration/systems", "GET /api/integration/contracts", "POST /api/integration/systems/{code}/ping",
                "POST /api/integration/invoke", "GET /api/integration/outbox", "POST /api/recommerce/{id}/reconcile",
                "GET /api/jurisdictions", "GET /api/products/{id}/lifecycle", "GET/POST /api/stock-batches",
                "GET/POST /api/recalls", "POST /api/recalls/{id}/close", "POST /api/inventory/allocate",
                "POST /api/reservations/{id}/release",
                "GET /api/commitment-reconciliation", "GET /api/inventory/{id}/commitments",
                "POST /api/commitment-overlaps", "POST /api/commitment-overlaps/{id}/release",
                "POST /api/inventory/{id}/hold", "POST /api/dispatch", "POST /api/dispatches/{id}/receipt", "GET /api/dispatches",
            ],
            "maturity_labels": {
                "production": "Production ready", "beta": "Beta", "experimental": "Experimental",
                "research": "Research", "future": "Future / interface only",
            },
        }


def product_unit(detail: dict) -> str:
    p = detail.get("product") or {}
    return p.get("unit") or "unit"
