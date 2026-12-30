import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from ascm import engines  # noqa: E402


def offer(**kw):
    base = dict(id=1, supplier_id=1, product_id=1, unit_price=100.0, stock_qty=100, min_order_qty=1,
                lead_time_days=2, delivery_cost=100.0, delivery_days=1, tax_rate=0.2, duty_rate=0.0,
                insurance_rate=0.0, handling_fee=0.0, discount_pct=0.0, discount_min_qty=0,
                quality_score=0.9, delivery_available=1, valid_until="2099-01-01")
    base.update(kw)
    return base


def supplier(**kw):
    base = dict(id=1, name="Acme", on_time_rate=1.0, quality_score=0.9, risk_score=0.1, preferred=1,
                banned=0, sustainability=0.7, lat=53.48, lon=-2.24, city="Manchester")
    base.update(kw)
    return base


class MatchTests(unittest.TestCase):
    def test_exact_match(self):
        p = {"id": 1, "category": "Timber", "spec": '{"grade_rank": 2}', "substitutes_for": "[]"}
        self.assertEqual(engines.classify_match(p, p), "EXACT")

    def test_compatible_when_attributes_dominate(self):
        req = {"id": 1, "category": "Structural steel", "spec": '{"dim_mm": 203, "strength_rank": 3}'}
        cand = {"id": 2, "category": "Structural steel", "spec": '{"dim_mm": 254, "strength_rank": 3}', "substitutes_for": "[]"}
        self.assertEqual(engines.classify_match(req, cand), "COMPATIBLE")

    def test_approved_substitute(self):
        req = {"id": 1, "category": "Cement", "spec": "{}"}
        cand = {"id": 3, "category": "Cement", "spec": "{}", "substitutes_for": "[1]"}
        self.assertEqual(engines.classify_match(req, cand), "APPROVED_SUBSTITUTE")

    def test_possible_substitute_when_under_spec(self):
        req = {"id": 1, "category": "Structural steel", "spec": '{"dim_mm": 254}'}
        cand = {"id": 2, "category": "Structural steel", "spec": '{"dim_mm": 203}', "substitutes_for": "[]"}
        self.assertEqual(engines.classify_match(req, cand), "POSSIBLE_SUBSTITUTE")

    def test_incompatible_different_category(self):
        req = {"id": 1, "category": "Timber", "spec": "{}"}
        cand = {"id": 2, "category": "Electrical", "spec": "{}", "substitutes_for": "[]"}
        self.assertEqual(engines.classify_match(req, cand), "INCOMPATIBLE")


class LandedCostTests(unittest.TestCase):
    def test_basic_breakdown(self):
        lc = engines.landed_cost(offer(), supplier(), 10)
        self.assertEqual(lc["goods"], 1000.0)
        self.assertEqual(lc["delivery"], 100.0)
        self.assertEqual(lc["tax"], 220.0)
        self.assertEqual(lc["risk"], 0.0)
        self.assertEqual(lc["total"], 1320.0)
        self.assertEqual(lc["landed_unit"], 132.0)

    def test_volume_discount_and_risk_and_duty(self):
        lc = engines.landed_cost(
            offer(discount_pct=0.1, discount_min_qty=5, duty_rate=0.05, insurance_rate=0.01, handling_fee=20),
            supplier(on_time_rate=0.9), 10)
        self.assertEqual(lc["discount_pct"], 0.1)
        self.assertAlmostEqual(lc["goods"], 900.0)
        self.assertAlmostEqual(lc["duty"], 45.0)
        self.assertAlmostEqual(lc["insurance"], 9.0)
        self.assertEqual(lc["handling"], 20.0)
        # expected delay = (1-0.9)*2*2 = 0.4 days -> 0.4% of goods
        self.assertAlmostEqual(lc["risk"], 3.6)
        self.assertGreater(lc["total"], lc["goods"])

    def test_discount_threshold_not_reached(self):
        lc = engines.landed_cost(offer(discount_pct=0.2, discount_min_qty=50), supplier(), 10)
        self.assertEqual(lc["discount_pct"], 0.0)
        self.assertEqual(lc["goods"], 1000.0)

    def test_early_arrival_storage(self):
        lc = engines.landed_cost(offer(lead_time_days=0, delivery_days=0), supplier(), 10,
                                 required_by=engines.days_from_now(10))
        self.assertEqual(lc["early_days"], 10)
        self.assertAlmostEqual(lc["storage"], 1000 * 0.0008 * 10)

    def test_delivery_unavailable(self):
        lc = engines.landed_cost(offer(delivery_available=0, delivery_cost=250), supplier(), 10)
        self.assertEqual(lc["delivery"], 0.0)


class ScoringTests(unittest.TestCase):
    def _cands(self):
        return [
            {"supplier": supplier(id=1, on_time_rate=0.95, risk_score=0.1, preferred=1), "offer": {},
             "landed": {"total": 1000.0}, "eta_days": 4, "quality_score": 0.9, "distance_km": 10, "excluded_reason": None},
            {"supplier": supplier(id=2, on_time_rate=0.8, risk_score=0.3, preferred=0), "offer": {},
             "landed": {"total": 1200.0}, "eta_days": 6, "quality_score": 0.8, "distance_km": 120, "excluded_reason": None},
            {"supplier": supplier(id=3), "offer": {}, "landed": {"total": 500.0}, "eta_days": 1,
             "quality_score": 0.9, "distance_km": 5, "excluded_reason": "Quality too low"},
        ]

    def test_best_candidate_wins_and_excluded_ranked_last(self):
        scored = engines.score_candidates(self._cands())
        self.assertEqual(scored[0]["supplier"]["id"], 1)
        self.assertGreater(scored[0]["score"], scored[1]["score"])
        self.assertIsNotNone(scored[-1]["excluded_reason"])
        self.assertEqual(scored[-1]["score"], 0.0)

    def test_due_days_removes_speed_bonus_when_on_time(self):
        cands = [
            {"supplier": supplier(), "offer": {}, "landed": {"total": 1000.0}, "eta_days": 4, "quality_score": 0.9, "distance_km": 10},
            {"supplier": supplier(), "offer": {}, "landed": {"total": 1000.0}, "eta_days": 7, "quality_score": 0.9, "distance_km": 10},
        ]
        scored = engines.score_candidates(cands, due_days=8)
        self.assertEqual(scored[0]["score_components"]["lead_time"], 1.0)
        self.assertEqual(scored[1]["score_components"]["lead_time"], 1.0)
        scored_no_due = engines.score_candidates([dict(c) for c in cands])
        self.assertGreater(scored_no_due[0]["score_components"]["lead_time"], scored_no_due[1]["score_components"]["lead_time"])

    def test_late_candidate_is_penalised(self):
        cands = [
            {"supplier": supplier(), "offer": {}, "landed": {"total": 1000.0}, "eta_days": 3, "quality_score": 0.9, "distance_km": 10},
            {"supplier": supplier(), "offer": {}, "landed": {"total": 1000.0}, "eta_days": 10, "quality_score": 0.9, "distance_km": 10},
        ]
        scored = engines.score_candidates(cands, due_days=5)
        self.assertEqual(scored[0]["score_components"]["lead_time"], 1.0)
        self.assertEqual(scored[1]["score_components"]["lead_time"], 0.0)

    def test_explanation_mentions_landed_cost(self):
        cands = self._cands()
        scored = engines.score_candidates(cands)
        bullets = engines.explain_recommendation(scored[0], scored)
        self.assertTrue(any("landed" in b.lower() for b in bullets))


class PolicyTests(unittest.TestCase):
    BASE = {"auto_approve_limit": "250", "max_order_value": "25000", "max_daily_spend": "10000",
            "require_approved_suppliers": "true", "max_supplier_risk": "0.3", "allow_substitution": "true"}

    def test_small_order_auto_approved(self):
        res = engines.evaluate_policy(200, supplier(preferred=1), "EXACT", self.BASE)
        self.assertEqual(res["decision"], "AUTO_APPROVED")

    def test_over_auto_limit_needs_approval(self):
        res = engines.evaluate_policy(400, supplier(preferred=1), "EXACT", self.BASE)
        self.assertEqual(res["decision"], "APPROVAL_REQUIRED")
        self.assertTrue(any("auto-approval" in r for r in res["reasons"]))

    def test_banned_supplier_blocked(self):
        res = engines.evaluate_policy(100, supplier(banned=1), "EXACT", self.BASE)
        self.assertEqual(res["decision"], "BLOCKED")

    def test_beyond_max_order_blocked(self):
        res = engines.evaluate_policy(30000, supplier(), "EXACT", self.BASE)
        self.assertEqual(res["decision"], "BLOCKED")

    def test_high_risk_supplier_needs_approval(self):
        res = engines.evaluate_policy(100, supplier(risk_score=0.5, preferred=1), "EXACT", self.BASE)
        self.assertEqual(res["decision"], "APPROVAL_REQUIRED")

    def test_non_preferred_supplier_needs_approval(self):
        res = engines.evaluate_policy(100, supplier(risk_score=0.2, preferred=0), "EXACT", self.BASE)
        self.assertEqual(res["decision"], "APPROVAL_REQUIRED")

    def test_possible_substitute_needs_approval(self):
        res = engines.evaluate_policy(100, supplier(preferred=1), "POSSIBLE_SUBSTITUTE", self.BASE)
        self.assertEqual(res["decision"], "APPROVAL_REQUIRED")

    def test_substitution_disallowed_blocks(self):
        pol = dict(self.BASE, allow_substitution="false")
        res = engines.evaluate_policy(100, supplier(preferred=1), "POSSIBLE_SUBSTITUTE", pol)
        self.assertEqual(res["decision"], "BLOCKED")

    def test_daily_cap_triggers_approval(self):
        res = engines.evaluate_policy(100, supplier(preferred=1), "EXACT", self.BASE, today_spend=9950)
        self.assertEqual(res["decision"], "APPROVAL_REQUIRED")

    def test_incompatible_blocked(self):
        res = engines.evaluate_policy(100, supplier(preferred=1), "INCOMPATIBLE", self.BASE)
        self.assertEqual(res["decision"], "BLOCKED")


class InventoryTests(unittest.TestCase):
    def test_eoq_formula(self):
        self.assertAlmostEqual(engines.economic_order_qty(1000, 1.0, 50, 0.2), 707.11, places=1)
        self.assertEqual(engines.economic_order_qty(0, 10), 0.0)

    def test_replenishment_needed(self):
        inv = dict(on_hand=8, reserved=0, reorder_point=12, safety_stock=6, max_stock=60,
                   unit_cost=860, avg_daily_usage=2, lead_time_days=4)
        p = engines.propose_replenishment(inv)
        self.assertTrue(p["needs_reorder"])
        self.assertEqual(p["gap_to_reorder"], 4.0)
        self.assertEqual(p["lead_time_demand"], 8.0)
        self.assertGreaterEqual(p["suggested_qty"], 12)
        self.assertLessEqual(p["suggested_qty"], 52)
        self.assertEqual(p["days_of_cover"], 4.0)
        self.assertEqual(p["stockout_risk"], "critical")

    def test_no_reorder_when_stock_high(self):
        inv = dict(on_hand=100, reserved=10, reorder_point=20, safety_stock=10, max_stock=200,
                   unit_cost=10, avg_daily_usage=5, lead_time_days=3)
        p = engines.propose_replenishment(inv)
        self.assertFalse(p["needs_reorder"])
        self.assertIsNone(p["stockout_risk"])

    def test_zero_demand(self):
        inv = dict(on_hand=0, reserved=0, reorder_point=1, safety_stock=1, max_stock=10,
                   unit_cost=10, avg_daily_usage=0, lead_time_days=3)
        p = engines.propose_replenishment(inv)
        self.assertIsNone(p["days_of_cover"])
        self.assertGreaterEqual(p["suggested_qty"], 1)


class LogisticsTests(unittest.TestCase):
    def test_co2_factor(self):
        self.assertEqual(engines.estimate_co2(100, "Van"), 55.0)
        self.assertEqual(engines.estimate_co2(100, "Unknown"), 75.0)

    def test_route_visits_all_stops(self):
        start = {"name": "Depot", "lat": 53.4808, "lon": -2.2426}
        stops = [
            {"name": "A", "lat": 53.4723, "lon": -2.2540},
            {"name": "B", "lat": 53.7997, "lon": -1.5492},
            {"name": "C", "lat": 53.4084, "lon": -2.9916},
        ]
        plan = engines.optimise_route(start, stops, "Van")
        self.assertEqual(plan["stops"], 3)
        self.assertEqual({r["name"] for r in plan["route"]}, {"A", "B", "C"})
        self.assertAlmostEqual(plan["total_km"], sum(r["leg_km"] for r in plan["route"]), places=1)
        self.assertAlmostEqual(plan["co2_kg"], round(plan["total_km"] * 0.55, 2), places=1)
        self.assertGreater(plan["drive_minutes"], 0)


class ProtocolTests(unittest.TestCase):
    PROTOCOLS = [
        dict(id=1, name="Ethernet", layer="link", bandwidth_mbps=10000, latency_ms=0.5, reliability=0.99,
             energy=0.1, cost=0.1, environments='["warehouse","indoor"]', available=1, family="Wired"),
        dict(id=2, name="Wi-Fi 6", layer="link", bandwidth_mbps=1200, latency_ms=4, reliability=0.94,
             energy=0.4, cost=0.2, environments='["warehouse","urban"]', available=1, family="Wi-Fi"),
        dict(id=3, name="Satellite", layer="link", bandwidth_mbps=200, latency_ms=40, reliability=0.93,
             energy=0.7, cost=0.9, environments='["remote"]', available=1, family="Sat"),
        dict(id=4, name="Acoustic", layer="link", bandwidth_mbps=0.02, latency_ms=2500, reliability=0.75,
             energy=0.3, cost=0.3, environments='["underwater"]', available=1, family="Acoustic"),
        dict(id=5, name="Optical UW", layer="link", bandwidth_mbps=10, latency_ms=10, reliability=0.85,
             energy=0.2, cost=0.4, environments='["underwater"]', available=1, family="Optical"),
        dict(id=6, name="5G", layer="link", bandwidth_mbps=400, latency_ms=18, reliability=0.95,
             energy=0.6, cost=0.6, environments='["urban","remote"]', available=1, family="Cellular"),
        dict(id=7, name="6G", layer="link", bandwidth_mbps=10000, latency_ms=1, reliability=0.97,
             energy=0.4, cost=0.5, environments='["any"]', available=0, family="Cellular"),
        dict(id=8, name="MQTT", layer="application", bandwidth_mbps=0, latency_ms=1, reliability=0.95,
             energy=0.1, cost=0.0, environments='["any"]', available=1, family="IoT"),
    ]

    def test_environment_filters_and_future_hidden(self):
        res = engines.score_protocols(self.PROTOCOLS, "underwater", "balanced")
        names = [r["name"] for r in res["ranked"]]
        self.assertEqual(set(names), {"Acoustic", "Optical UW"})
        self.assertEqual(res["primary"]["name"], "Optical UW")
        self.assertNotIn("6G", names)

    def test_warehouse_prefers_wired(self):
        res = engines.score_protocols(self.PROTOCOLS, "warehouse", "balanced")
        self.assertEqual(res["primary"]["name"], "Ethernet")
        self.assertIn("Wi-Fi 6", [r["name"] for r in res["ranked"]])

    def test_profile_changes_winner(self):
        res = engines.score_protocols(self.PROTOCOLS, "urban", "energy")
        self.assertEqual(res["ranked"][0]["name"], "Wi-Fi 6")

    def test_min_bandwidth_filter(self):
        res = engines.score_protocols(self.PROTOCOLS, "urban", "balanced", min_bandwidth_mbps=500)
        self.assertEqual({r["name"] for r in res["ranked"]}, {"Wi-Fi 6"})

    def test_chain_has_at_most_three(self):
        res = engines.score_protocols(self.PROTOCOLS, "urban", "balanced")
        self.assertLessEqual(len(res["chain"]), 3)
        self.assertEqual(res["chain"][0], res["primary"]["name"])


if __name__ == "__main__":
    unittest.main()
