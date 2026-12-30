"""Pure decision engines. No database access here so every rule is unit-testable.

Engines:
  * spec matching & substitution classification
  * total landed cost
  * multi-criteria supplier scoring + explainability
  * policy-based approval engine
  * inventory economics (EOQ, reorder, forecasting)
  * route optimisation and CO2 estimation
  * adaptive communications protocol selection
"""
from __future__ import annotations

import json
import math
from datetime import date, datetime, timedelta, timezone
from typing import Any

from .geo import haversine_km

# --------------------------------------------------------------------------- #
# Time helpers
# --------------------------------------------------------------------------- #

def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def now_dt() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def days_from_now(n: int) -> str:
    return (now_dt() + timedelta(days=n)).isoformat()


def today_date() -> date:
    return now_dt().date()


def parse_date(value: Any) -> date | None:
    if not value:
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date()
    except ValueError:
        try:
            return date.fromisoformat(str(value)[:10])
        except ValueError:
            return None


def jloads(value: Any, default: Any = None):
    if value is None or value == "":
        return default if default is not None else []
    if isinstance(value, (list, dict)):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default if default is not None else []


# --------------------------------------------------------------------------- #
# 1. Specification matching & substitution
# --------------------------------------------------------------------------- #

MATCH_LEVELS = [
    "EXACT",
    "COMPATIBLE",
    "APPROVED_SUBSTITUTE",
    "POSSIBLE_SUBSTITUTE",
    "INCOMPATIBLE",
]

# Attributes where a larger candidate value satisfies a lower requirement.
HIGHER_IS_BETTER = (
    "dim_mm", "strength_rank", "strength_class", "grade_rank", "length_m",
    "wattage", "diameter_mm", "conductor_mm2", "thickness_mm", "width_mm",
    "depth_mm", "width_mm_alt", "size_mm", "pack_qty", "pack_kg",
)


def classify_match(req_product: dict, cand_product: dict) -> str:
    """Classify how well a candidate product satisfies the required product.

    EXACT                – same product record
    COMPATIBLE           – same category and every numeric requirement is met or exceeded
    APPROVED_SUBSTITUTE  – explicitly listed as an approved substitute
    POSSIBLE_SUBSTITUTE  – same category but does not dominate every attribute (needs approval)
    INCOMPATIBLE         – different category and not an approved substitute
    """
    if int(req_product["id"]) == int(cand_product["id"]):
        return "EXACT"
    subs_for = [int(x) for x in jloads(cand_product.get("substitutes_for"), [])]
    if int(req_product["id"]) in subs_for:
        return "APPROVED_SUBSTITUTE"
    if req_product.get("category") != cand_product.get("category"):
        return "INCOMPATIBLE"
    req_spec = jloads(req_product.get("spec"), {})
    cand_spec = jloads(cand_product.get("spec"), {})
    numeric_keys = [k for k in req_spec if k in HIGHER_IS_BETTER and isinstance(req_spec[k], (int, float))]
    if not numeric_keys:
        return "POSSIBLE_SUBSTITUTE"
    for key in numeric_keys:
        cv = cand_spec.get(key, 0)
        if not isinstance(cv, (int, float)) or cv < req_spec[key]:
            return "POSSIBLE_SUBSTITUTE"
    return "COMPATIBLE"


# --------------------------------------------------------------------------- #
# 2. Total landed cost
# --------------------------------------------------------------------------- #

DEFAULT_ASSUMPTIONS = {
    "delay_cost_rate_per_day": 0.01,   # 1% of goods value per expected delay day
    "storage_rate_per_day": 0.0008,    # 0.08% of goods value per early-arrival day
    "expected_delay_multiplier": 2.0,
}


def expected_delay_days(supplier: dict, lead_time_days: float) -> float:
    return round(max(0.0, (1.0 - float(supplier.get("on_time_rate", 0.9))) * float(lead_time_days) * 2.0), 2)


def landed_cost(offer: dict, supplier: dict, qty: float, required_by: str | None = None,
                today: date | None = None) -> dict:
    """Total landed cost with a full, human-readable breakdown.

    TLC = goods (after volume discount) + delivery + tax + duty + insurance
          + handling + expected-delay risk cost + early-arrival storage cost
    """
    today = today or today_date()
    unit_price = float(offer["unit_price"])
    qty = float(qty)

    discount_pct = 0.0
    disc_min = float(offer.get("discount_min_qty") or 0)
    if disc_min > 0 and qty >= disc_min:
        discount_pct = float(offer.get("discount_pct") or 0)

    gross_goods = qty * unit_price
    goods = gross_goods * (1.0 - discount_pct)
    delivery = float(offer.get("delivery_cost") or 0) if offer.get("delivery_available", 1) else 0.0
    tax = (goods + delivery) * float(offer.get("tax_rate") or 0)
    duty = goods * float(offer.get("duty_rate") or 0)
    insurance = goods * float(offer.get("insurance_rate") or 0)
    handling = float(offer.get("handling_fee") or 0)

    delay_days = expected_delay_days(supplier, offer.get("lead_time_days", 0))
    risk_cost = goods * DEFAULT_ASSUMPTIONS["delay_cost_rate_per_day"] * delay_days

    eta_days = int(offer.get("lead_time_days") or 0) + int(offer.get("delivery_days") or 0)
    early_days = 0
    req = parse_date(required_by)
    if req:
        eta_date = today + timedelta(days=eta_days)
        early_days = max(0, (req - eta_date).days)
    storage_cost = goods * DEFAULT_ASSUMPTIONS["storage_rate_per_day"] * early_days

    total = goods + delivery + tax + duty + insurance + handling + risk_cost + storage_cost
    return {
        "qty": qty,
        "unit_price": round(unit_price, 2),
        "discount_pct": round(discount_pct, 4),
        "goods": round(goods, 2),
        "delivery": round(delivery, 2),
        "tax": round(tax, 2),
        "duty": round(duty, 2),
        "insurance": round(insurance, 2),
        "handling": round(handling, 2),
        "risk": round(risk_cost, 2),
        "storage": round(storage_cost, 2),
        "total": round(total, 2),
        "landed_unit": round(total / qty, 2) if qty else 0.0,
        "eta_days": eta_days,
        "expected_delay_days": delay_days,
        "early_days": early_days,
    }


# --------------------------------------------------------------------------- #
# 3. Multi-criteria scoring
# --------------------------------------------------------------------------- #

SCORE_WEIGHTS = {
    "cost": 0.40,
    "quality": 0.15,
    "lead_time": 0.12,
    "reliability": 0.12,
    "risk": 0.08,
    "sustainability": 0.06,
    "proximity": 0.03,
    "preference": 0.04,
}

SCORE_LABELS = {
    "cost": "Landed cost efficiency",
    "quality": "Quality",
    "lead_time": "Lead time",
    "reliability": "On-time reliability",
    "risk": "Risk (inverse)",
    "sustainability": "Sustainability",
    "proximity": "Proximity",
    "preference": "Preferred supplier",
}


def score_candidates(candidates: list[dict], weights: dict | None = None,
                     due_days: int | None = None) -> list[dict]:
    """Score feasible candidates in-place (adds score, score_components) and sort.

    Expected candidate keys: feasible(bool), excluded_reason, landed{total}, eta_days,
    quality_score, supplier{}, distance_km.

    ``due_days`` is the time available until the requirement is needed. When given,
    arriving on time scores 1.0 and only lateness is penalised; without it, speed is
    rewarded relative to the fastest option.
    """
    weights = weights or SCORE_WEIGHTS
    feasible = [c for c in candidates if not c.get("excluded_reason")]
    if not feasible:
        return sorted(candidates, key=lambda c: c.get("landed", {}).get("total", float("inf")))
    min_landed = min(c["landed"]["total"] for c in feasible if c["landed"]["total"] > 0)
    min_eta = min(c["eta_days"] for c in feasible)

    for c in feasible:
        s, o = c["supplier"], c["offer"]
        landed = c["landed"]["total"]
        if due_days is not None:
            if c["eta_days"] <= due_days:
                lead_score = 1.0
            else:
                lead_score = max(0.0, 1.0 - (c["eta_days"] - due_days) / max(float(due_days), 1.0))
        else:
            lead_score = (min_eta / c["eta_days"]) if c["eta_days"] > 0 else 1.0
        comp = {
            "cost": (min_landed / landed) if landed > 0 else 0.0,
            "quality": float(c.get("quality_score", o.get("quality_score", 0.9))),
            "lead_time": lead_score,
            "reliability": float(s.get("on_time_rate", 0.9)),
            "risk": max(0.0, 1.0 - float(s.get("risk_score", 0.1))),
            "sustainability": float(s.get("sustainability", 0.5)),
            "proximity": max(0.0, 1.0 - float(c.get("distance_km") or 0) / 250.0),
            "preference": 1.0 if s.get("preferred") else 0.0,
        }
        score = sum(weights[k] * comp[k] for k in weights)
        c["score_components"] = {k: round(v, 4) for k, v in comp.items()}
        c["score"] = round(score, 4)

    for c in candidates:
        if c.get("excluded_reason"):
            c["score"] = 0.0
            c.setdefault("score_components", {})
    return sorted(candidates, key=lambda c: c.get("score", 0.0), reverse=True)


def explain_recommendation(best: dict, candidates: list[dict]) -> list[str]:
    """Deterministic, human-readable rationale for the top-ranked candidate."""
    bullets: list[str] = []
    feasible = [c for c in candidates if not c.get("excluded_reason")]
    cheapest = min(feasible, key=lambda c: c["landed"]["total"]) if feasible else None
    fastest = min(feasible, key=lambda c: c["eta_days"]) if feasible else None
    s = best["supplier"]
    landed = best["landed"]
    if cheapest:
        diff = landed["total"] - cheapest["landed"]["total"]
        if diff <= 0.01:
            bullets.append(f"Lowest total landed cost: £{landed['total']:,.2f}.")
        else:
            bullets.append(
                f"£{diff:,.2f} above the cheapest landed option (£{cheapest['landed']['total']:,.2f} from {cheapest['supplier']['name']}), "
                f"but wins on quality, reliability and risk."
            )
    product = best.get("product") or {}
    bullets.append(
        f"Specification: {str(best.get('match_level', 'EXACT')).replace('_', ' ').title()} — "
        f"{product.get('name', 'selected product')} ({product.get('sku', 'n/a')})."
    )
    bullets.append(
        f"{s['name']} — {int(round(s['on_time_rate'] * 100))}% on-time, quality {best['quality_score']:.2f}, "
        f"risk score {s['risk_score']:.2f}."
    )
    lead_days = best["offer"].get("lead_time_days", 0) if isinstance(best.get("offer"), dict) else best.get("lead_time_days", 0)
    del_days = best["offer"].get("delivery_days", 0) if isinstance(best.get("offer"), dict) else best.get("delivery_days", 0)
    bullets.append(
        f"Arrives in {best['eta_days']} day(s) via {lead_days}d lead + "
        f"{del_days}d delivery; supplier is {best['distance_km']:.1f} km away."
    )
    if fastest and fastest is not best:
        bullets.append(
            f"Fastest option was {fastest['supplier']['name']} at {fastest['eta_days']} day(s)."
        )
    if landed.get("discount_pct"):
        bullets.append(f"Volume discount applied: {landed['discount_pct'] * 100:.0f}%.")
    weights_txt = ", ".join(f"{k} {int(v * 100)}%" for k, v in SCORE_WEIGHTS.items())
    bullets.append(f"Composite score {best['score']:.3f} (weights: {weights_txt}).")
    return bullets


# --------------------------------------------------------------------------- #
# 4. Policy / approval engine
# --------------------------------------------------------------------------- #

def as_bool(value, default=False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def evaluate_policy(total: float, supplier: dict, match_level: str, policies: dict,
                    today_spend: float = 0.0) -> dict:
    """Return decision AUTO_APPROVED | APPROVAL_REQUIRED | BLOCKED with rule checks."""
    auto_limit = float(policies.get("auto_approve_limit", 250))
    max_order = float(policies.get("max_order_value", 25000))
    daily_cap = float(policies.get("max_daily_spend", 10000))
    require_preferred = as_bool(policies.get("require_approved_suppliers", True))
    max_risk = float(policies.get("max_supplier_risk", 0.30))
    allow_sub = as_bool(policies.get("allow_substitution", True))

    checks = []
    blocked = False
    approval = False

    def check(rule: str, passed: bool, detail: str):
        checks.append({"rule": rule, "passed": bool(passed), "detail": detail})

    banned = bool(supplier.get("banned"))
    check("supplier_not_blocked", not banned,
          "Supplier is on the blocked list" if banned else "Supplier is not on the blocked list")
    if banned:
        blocked = True

    ok = total <= max_order
    check("max_order_value", ok, f"£{total:,.2f} vs maximum order £{max_order:,.0f}")
    if not ok:
        blocked = True

    spend_after = today_spend + total
    ok = spend_after <= daily_cap
    check("daily_spend_cap", ok, f"£{spend_after:,.2f} of £{daily_cap:,.0f} daily cap")
    if not ok:
        approval = True

    ok = total <= auto_limit
    check("auto_approve_threshold", ok, f"£{total:,.2f} vs auto-approval limit £{auto_limit:,.0f}")
    if not ok:
        approval = True

    risk = float(supplier.get("risk_score", 0.1))
    ok = risk <= max_risk
    check("supplier_risk", ok, f"risk {risk:.2f} vs max {max_risk:.2f}")
    if not ok:
        approval = True

    ok = (not require_preferred) or bool(supplier.get("preferred"))
    check("approved_supplier", ok,
          "On the approved/preferred supplier list" if ok else "Not on the approved/preferred supplier list — approval needed")
    if not ok:
        approval = True

    if match_level == "INCOMPATIBLE":
        ok = False
    elif match_level == "POSSIBLE_SUBSTITUTE":
        ok = allow_sub
    else:
        ok = True
    check("specification", ok,
          f"{match_level.replace('_', ' ').title()}" + (" — substitution requires approval" if match_level == "POSSIBLE_SUBSTITUTE" else ""))
    if not ok:
        blocked = True
    if match_level == "POSSIBLE_SUBSTITUTE":
        approval = True

    decision = "BLOCKED" if blocked else ("APPROVAL_REQUIRED" if approval else "AUTO_APPROVED")
    reasons = [c["detail"] for c in checks if not c["passed"]]
    return {"decision": decision, "checks": checks, "reasons": reasons, "total": round(total, 2)}


# --------------------------------------------------------------------------- #
# 5. Inventory economics
# --------------------------------------------------------------------------- #

HOLDING_RATE = 0.22       # annual holding cost as a fraction of unit cost
ORDER_COST = 45.0         # fixed cost per purchase order (£)


def economic_order_qty(annual_demand: float, unit_cost: float,
                       order_cost: float = ORDER_COST, holding_rate: float = HOLDING_RATE) -> float:
    if annual_demand <= 0 or unit_cost <= 0:
        return 0.0
    return math.sqrt(2.0 * annual_demand * order_cost / (unit_cost * holding_rate))


def demand_forecast(avg_daily_usage: float, horizon_days: int, trend: float = 0.0) -> float:
    return round(max(0.0, avg_daily_usage * horizon_days * (1.0 + trend)), 2)


def days_of_cover(available: float, avg_daily_usage: float) -> float | None:
    if avg_daily_usage <= 0:
        return None
    return round(max(0.0, available) / avg_daily_usage, 1)


def propose_replenishment(inv: dict, lead_time_days: int | None = None) -> dict:
    """Core replenishment maths for one inventory row (no supplier selection)."""
    available = float(inv["on_hand"]) - float(inv["reserved"])
    reorder_point = float(inv["reorder_point"])
    safety = float(inv["safety_stock"])
    max_stock = float(inv["max_stock"])
    usage = float(inv["avg_daily_usage"])
    lead = int(lead_time_days if lead_time_days is not None else inv["lead_time_days"])
    unit_cost = float(inv["unit_cost"])

    needs_reorder = available <= reorder_point
    gap_to_reorder = max(0.0, reorder_point - available)
    lead_time_demand = usage * lead
    eoq = economic_order_qty(usage * 365, unit_cost)
    target_qty = max(gap_to_reorder + lead_time_demand, eoq, 1.0)
    cap = max(0.0, max_stock - available)
    if cap > 0:
        target_qty = min(target_qty, cap)
    suggested_qty = math.ceil(target_qty)
    cover = days_of_cover(available, usage)
    stockout_risk = None
    if needs_reorder and cover is not None:
        stockout_risk = "critical" if cover < lead + 1 else ("high" if cover < lead * 2 else "moderate")
    return {
        "available": round(available, 2),
        "needs_reorder": needs_reorder,
        "gap_to_reorder": round(gap_to_reorder, 2),
        "lead_time_demand": round(lead_time_demand, 2),
        "eoq": round(eoq, 1),
        "suggested_qty": suggested_qty,
        "days_of_cover": cover,
        "stockout_risk": stockout_risk,
        "forecast_7d": demand_forecast(usage, 7),
        "forecast_30d": demand_forecast(usage, 30),
        "lead_time_days": lead,
    }


# --------------------------------------------------------------------------- #
# 6. Logistics: CO2, routes
# --------------------------------------------------------------------------- #

MODE_CO2_KG_PER_KM = {
    "Van": 0.55,
    "Pallet freight": 0.95,
    "Artic freight": 1.20,
    "Sea freight": 0.02,
    "Air freight": 1.50,
}

ROAD_COST_PER_KM = 1.10
AVG_SPEED_KMH = 35.0


def estimate_co2(distance_km: float, mode: str) -> float:
    return round(float(distance_km) * MODE_CO2_KG_PER_KM.get(mode, 0.75), 2)


def optimise_route(start: dict, stops: list[dict], mode: str = "Van") -> dict:
    """Greedy nearest-neighbour multi-stop route with cost, time and CO2 estimates."""
    remaining = [dict(s) for s in stops]
    cur = {"name": start.get("name", "Depot"), "lat": start["lat"], "lon": start["lon"]}
    total_km = 0.0
    route = []
    while remaining:
        nxt = min(remaining, key=lambda s: haversine_km(cur["lat"], cur["lon"], s["lat"], s["lon"]))
        leg = haversine_km(cur["lat"], cur["lon"], nxt["lat"], nxt["lon"])
        total_km += leg
        route.append({
            "name": nxt.get("name", "Stop"),
            "lat": nxt["lat"], "lon": nxt["lon"],
            "leg_km": round(leg, 1),
            "cumulative_km": round(total_km, 1),
            "eta_minutes": int(round((total_km / AVG_SPEED_KMH) * 60)),
        })
        remaining = [s for s in remaining if s is not nxt]
        cur = nxt
    return {
        "start": {"name": cur["name"] if not route else start.get("name", "Depot")},
        "route": route,
        "stops": len(route),
        "total_km": round(total_km, 1),
        "drive_minutes": int(round((total_km / AVG_SPEED_KMH) * 60)),
        "cost": round(total_km * ROAD_COST_PER_KM, 2),
        "co2_kg": estimate_co2(total_km, mode),
        "mode": mode,
    }


# --------------------------------------------------------------------------- #
# 6b. Fulfilment option scoring (all commerce types)
# --------------------------------------------------------------------------- #

FULFIL_WEIGHTS = {"cost": 0.45, "speed": 0.20, "quality": 0.20, "risk": 0.10, "sustainability": 0.05}


def score_fulfilment_options(options: list[dict], days_available: int | None = None) -> list[dict]:
    """Score fulfilment options (stock, supplier, dropship, marketplace, digital, labour, transport).

    Eligible options are ranked by weighted cost, speed, quality, risk and sustainability;
    ineligible options (with an excluded_reason) are appended after them.
    """
    eligible = [o for o in options if o.get("eligible", True)]
    ineligible = [o for o in options if not o.get("eligible", True)]
    if not eligible:
        return ineligible
    costs = [o["total_cost"] for o in eligible if o.get("total_cost", 0) > 0]
    min_cost = min(costs) if costs else 1.0
    min_eta = min(int(o.get("eta_days") or 0) for o in eligible)
    for o in eligible:
        cost = float(o.get("total_cost") or 0)
        cost_s = (min_cost / cost) if cost > 0 else 1.0
        eta = int(o.get("eta_days") or 0)
        if days_available is not None:
            speed = 1.0 if eta <= days_available else max(0.0, 1.0 - (eta - days_available) / max(float(days_available), 1.0))
        else:
            speed = (min_eta + 1.0) / (eta + 1.0)
        quality = float(o.get("rating", 4.3)) / 5.0
        risk = max(0.0, 1.0 - float(o.get("risk", 0.1)))
        sus = float(o.get("sustainability", 0.5))
        comp = {"cost": cost_s, "speed": speed, "quality": quality, "risk": risk, "sustainability": sus}
        o["score_components"] = {k: round(v, 4) for k, v in comp.items()}
        o["score"] = round(sum(FULFIL_WEIGHTS[k] * comp[k] for k in FULFIL_WEIGHTS), 4)
    eligible.sort(key=lambda o: o["score"], reverse=True)
    return eligible + ineligible


# --------------------------------------------------------------------------- #
# 6c. Market price intelligence & buying advice
# --------------------------------------------------------------------------- #

ADVICE_META = {
    "BUY_NOW": {"label": "Buy now", "tone": "ok"},
    "WAIT": {"label": "Wait", "tone": "info"},
    "LOCK_PRICE": {"label": "Lock price", "tone": "violet"},
    "BUY_BULK": {"label": "Buy bulk", "tone": "warn"},
    "USE_ALTERNATIVE": {"label": "Use alternative", "tone": "warn"},
    "SOURCE_LOCALLY": {"label": "Source locally", "tone": "ok"},
    "USE_CONTRACT": {"label": "Use contract", "tone": "ok"},
}


def price_series(product_id: int, change_pct: float, points: int = 30) -> list[float]:
    """Deterministic synthetic price index series (100 = start of window)."""
    n = max(2, int(points))
    out = []
    chg = float(change_pct) / 100.0
    for i in range(n):
        t = i / (n - 1)
        base = 100.0 * (1.0 + chg * t)
        wiggle = math.sin(product_id * 7 + i * 1.7) * abs(chg) * 0.22 + math.sin(product_id * 3 + i * 0.9) * 0.004
        out.append(round(base * (1.0 + wiggle), 2))
    return out


def price_advice(product: dict, signal: dict, days_available: int | None = None, qty: float = 1.0,
                 bulk: dict | None = None, alt: dict | None = None, local: dict | None = None,
                 contract: dict | None = None) -> dict:
    """Turn market signals + live sourcing facts into a concrete buying recommendation."""
    name = product.get("name", "Item")
    change30 = float(signal.get("change_30d") or 0)
    change90 = float(signal.get("change_90d") or 0)
    forecast = float(signal.get("forecast_30d") or 0)
    vol = float(signal.get("volatility") or 0.08)
    conf = float(signal.get("confidence") or 0.7)
    liquidity = signal.get("liquidity") or "medium"
    reasons: list[str] = []

    if contract and float(contract.get("remaining") or 0) >= qty:
        advice = "USE_CONTRACT"
        reasons.append(f"Framework contract {contract.get('code')} locks {name} at £{float(contract.get('unit_price') or 0):,.2f} with {float(contract.get('remaining') or 0):g} units remaining.")
        reasons.append(f"Calling off draws down committed volume and insulates the order from the {change30:+.1f}% 30-day market move.")
        reasons.append(f"Contract runs to {contract.get('end_date')} — use it before the rate expires or the volume runs out.")
    elif days_available is not None and days_available <= 2:
        advice = "BUY_NOW"
        reasons.append(f"You need it in {max(0, days_available)} day(s) — there is no time to wait for a better price.")
        reasons.append(f"The market moved {change30:+.1f}% over 30 days; securing supply now protects the schedule.")
        reasons.append(f"Liquidity is {liquidity} — confirm stock before ordering.")
    elif bulk:
        advice = "BUY_BULK"
        min_qty = float(bulk.get("min_qty") or 0)
        disc = float(bulk.get("discount_pct") or 0)
        supplier = bulk.get("supplier", "the supplier")
        reasons.append(f"Add {max(0.0, min_qty - qty):.0f} more to reach the {disc * 100:.1f}% volume discount from {supplier}.")
        reasons.append(f"The price break starts at {min_qty:g} units — you are at {qty:g}; the bulk unit price beats today's price.")
        reasons.append(f"30-day trend {change30:+.1f}% — buying through the break also removes future price exposure.")
    elif change30 >= 4.0 or forecast >= 3.0:
        advice = "LOCK_PRICE"
        reasons.append(f"Prices are up {change30:+.1f}% in 30 days and forecast {forecast:+.1f}% over the next 30.")
        reasons.append(f"Volatility {vol * 100:.0f}% — a fixed-rate order or 90-day price lock caps exposure.")
        reasons.append(f"Model confidence {conf * 100:.0f}% · liquidity {liquidity}.")
    elif change30 > 1.0:
        advice = "BUY_NOW"
        reasons.append(f"Prices are drifting up {change30:+.1f}% over 30 days ({change90:+.1f}% over 90).")
        reasons.append("Waiting is unlikely to improve the unit price.")
        reasons.append(f"Model confidence {conf * 100:.0f}%.")
    elif change30 <= -2.0 and vol <= 0.18:
        advice = "WAIT"
        reasons.append(f"Prices are down {change30:+.1f}% over 30 days — the trend is easing.")
        reasons.append(f"Volatility {vol * 100:.0f}% is moderate; suppliers are competing on price.")
        reasons.append("No immediate deadline — re-quote in 5–7 days before committing.")
    elif vol > 0.18:
        advice = "LOCK_PRICE"
        reasons.append(f"High volatility ({vol * 100:.0f}%) makes the next 30 days unpredictable.")
        reasons.append(f"30-day move {change30:+.1f}%; a fixed price or forward buy de-risks the order.")
        reasons.append(f"Forecast {forecast:+.1f}% over 30 days at {conf * 100:.0f}% confidence.")
    elif alt and float(alt.get("saving_pct") or 0) >= 0.015:
        advice = "USE_ALTERNATIVE"
        reasons.append(f"{alt.get('name', 'A compatible alternative')} is {float(alt.get('saving_pct') or 0) * 100:.1f}% cheaper all-in.")
        reasons.append(f"It is a compatible substitute from {alt.get('supplier', 'the alternative supplier')} — qualify it before awarding.")
        reasons.append(f"The current product moved {change30:+.1f}% over 30 days.")
    elif local and float(local.get("premium_pct", 1)) <= 0.04:
        advice = "SOURCE_LOCALLY"
        reasons.append(f"{local.get('supplier')} is {float(local.get('distance_km') or 0):.0f} km away with only a {float(local.get('premium_pct') or 0) * 100:.1f}% landed-cost premium.")
        reasons.append("Local sourcing shortens lead time, lowers disruption risk and cuts delivery emissions.")
        reasons.append(f"30-day market trend {change30:+.1f}%.")
    else:
        advice = "BUY_NOW"
        reasons.append(f"Prices are stable ({change30:+.1f}% over 30 days, forecast {forecast:+.1f}%).")
        reasons.append(f"Volatility {vol * 100:.0f}% — there is no advantage in waiting.")
        reasons.append(f"Model confidence {conf * 100:.0f}%.")

    meta = ADVICE_META[advice]
    return {
        "advice": advice, "label": meta["label"], "tone": meta["tone"],
        "headline": f"{name}: {meta['label'].lower()}",
        "reasons": reasons,
        "change_30d": change30, "change_90d": change90, "forecast_30d": forecast,
        "volatility": vol, "confidence": conf, "liquidity": liquidity,
        "series": price_series(int(product.get("id") or 0), change30 if change30 else forecast),
        "window_days": 30, "qty": qty, "days_available": days_available,
        "bulk": bulk, "alt": alt, "local": local, "contract": contract,
    }


# --------------------------------------------------------------------------- #
# 6d. Returns & circular economy (recommerce)
# --------------------------------------------------------------------------- #

RETURN_GROUNDS = {
    "change_of_mind": "Change of mind",
    "faulty": "Faulty / not as described",
    "warranty": "Warranty claim",
    "transit_damage": "Transit damage",
    "customer_damage": "Customer damage",
    "recall": "Product recall / safety",
    "wrong_item": "Incorrect item delivered",
    "commercial": "Commercial / B2B return",
}
STATUTORY_GROUNDS = ("faulty", "warranty", "transit_damage", "recall", "wrong_item")
RETURN_CONDITIONS = ("new", "opened", "damaged")
INSPECTION_ACTION = "quarantine"
_CIRCULAR_LABELS = {"restock": "Restock", "resell": "Resell", "reuse": "Reuse", "donate": "Donate",
                    "recycle": "Recycle", "quarantine": "Quarantine / inspect"}
_RETURN_NOTES = {
    "restock": "Returns to available stock at full value.",
    "resell": "Serviceable used item — queued for an INTERNAL recommerce listing record.",
    "quarantine": "Not released to stock or resale — held in quarantine for inspection / safety review.",
    "recycle": "Sent for material recovery after safety checks.",
    "donate": "Donated only after suitability and safety checks.",
}


def _pnum(policies: dict, key: str, default: float) -> float:
    try:
        return float((policies or {}).get(key, default))
    except (TypeError, ValueError):
        return default


def return_assessment(condition: str = "new", ground: str = "change_of_mind", policies: dict | None = None,
                      recyclable: bool = True, jurisdiction: dict | None = None,
                      days_since_purchase: int | None = None) -> dict:
    """Policy-driven return assessment.

    Refund percentages live in editable policies (demonstration defaults, not universal law).
    Statutory-style grounds (faulty, warranty, transit damage, recall, wrong item) refund per policy
    regardless of condition, and always route to QUARANTINE for inspection — never straight to stock,
    resale, donation or recycling. Customer-damage grounds quarantine too. Opened change-of-mind
    returns carry no automatic deduction; resale listing is an internal record unless the
    allow_external_listings policy explicitly enables publication.
    """
    policies = policies or {}
    cond = str(condition or "new").lower()
    if cond not in RETURN_CONDITIONS:
        cond = "new"
    gr = str(ground or "change_of_mind").lower()
    if gr not in RETURN_GROUNDS:
        gr = "change_of_mind"
    statutory = gr in STATUTORY_GROUNDS

    statutory_basis = None
    jurisdiction_code = None
    if gr == "change_of_mind":
        defaults = {"new": 1.0, "opened": 1.0, "damaged": 0.0}
        pct = _pnum(policies, f"return_refund_change_of_mind_{cond}", defaults[cond])
        if jurisdiction:
            jurisdiction_code = jurisdiction.get("code")
            if jurisdiction.get("change_of_mind_statutory"):
                wd = int(jurisdiction.get("withdrawal_days") or 0)
                if days_since_purchase is not None and days_since_purchase <= wd:
                    pct = max(pct, 1.0)
                    statutory_basis = (f"{jurisdiction_code}: statutory withdrawal right ({wd} days) — "
                                       f"{jurisdiction.get('source', '')} (v{jurisdiction.get('version', '1.0')}, effective {jurisdiction.get('effective_date', '')})")
    else:
        pct = _pnum(policies, f"return_refund_{gr}", 1.0 if statutory else 0.0)
        if jurisdiction:
            jurisdiction_code = jurisdiction.get("code")
            if statutory:
                fd = int(jurisdiction.get("faulty_refund_days") or 30)
                floor = float(jurisdiction.get("statutory_floor") or 1.0)
                if days_since_purchase is None or days_since_purchase <= fd:
                    pct = max(pct, floor)
                    statutory_basis = (f"{jurisdiction_code}: statutory remedy within {fd} days — "
                                       f"{jurisdiction.get('source', '')} (v{jurisdiction.get('version', '1.0')}, effective {jurisdiction.get('effective_date', '')})")
                else:
                    statutory_basis = f"{jurisdiction_code}: outside the {fd}-day statutory refund window — commercial/contract policy applies"
    pct = round(max(0.0, min(1.0, pct)), 4)

    if gr in ("faulty", "warranty", "transit_damage", "recall", "wrong_item", "customer_damage"):
        action = "quarantine"   # refund eligibility ≠ safe disposition: identity/condition must be verified
    elif (gr in ("change_of_mind", "commercial")) and cond == "new":
        action = "restock"
    elif cond == "opened":
        action = "resell"
    else:
        action = "quarantine"

    return {
        "condition": cond, "ground": gr, "ground_label": RETURN_GROUNDS[gr], "refund_pct": pct,
        "statutory": statutory, "action": action, "action_label": _CIRCULAR_LABELS[action],
        "requires_inspection": action == "quarantine", "note": _RETURN_NOTES[action],
        "policy_driven": True, "statutory_basis": statutory_basis, "jurisdiction": jurisdiction_code,
        "days_since_purchase": days_since_purchase,
    }


ALLOCATION_STRATEGIES = ("fefo", "fifo", "lifo")


def batch_availability(batch: dict, today=None) -> tuple[float, str | None]:
    """Sellable quantity + explicit reason. Invalid legacy data is not stock."""
    today_s = str(today or today_date().isoformat())[:10]
    if batch.get("status") != "available":
        return 0.0, f"status {batch.get('status')}"
    if batch.get("recall_id") or batch.get("active_recall"):
        return 0.0, "recalled"
    expiry = batch.get("expiry_date")
    if expiry is not None and expiry != "":
        try:
            if not isinstance(expiry, str) or date.fromisoformat(expiry).isoformat() != expiry:
                return 0.0, "invalid expiry date"
        except ValueError:
            return 0.0, "invalid expiry date"
        if expiry < today_s:
            return 0.0, "expired"
    try:
        qty, reserved = float(batch.get("qty") or 0), float(batch.get("reserved") or 0)
    except (TypeError, ValueError):
        return 0.0, "invalid quantity"
    if not math.isfinite(qty) or not math.isfinite(reserved) or qty < 0 or reserved < 0 or reserved > qty:
        return 0.0, "invalid quantity"
    remaining = qty - reserved
    return (remaining, None) if remaining > 1e-9 else (0.0, "no remaining qty")


def allocate_batches(batches: list[dict], qty: float, strategy: str = "fefo", today=None,
                     *, warehouse_limits: dict | None = None) -> dict:
    """Pure batch allocator (FEFO default). Eligibility is shared with stock quotes."""
    if isinstance(qty, bool) or not math.isfinite(float(qty)) or float(qty) <= 0:
        raise ValueError("qty must be finite and greater than zero")
    strat = (strategy or "fefo").lower()
    if strat not in ALLOCATION_STRATEGIES:
        strat = "fefo"
    eligible, excluded = [], []
    for b in batches:
        remaining, reason = batch_availability(b, today)
        if reason:
            excluded.append({"batch_id": b.get("id"), "lot_code": b.get("lot_code"), "reason": reason})
        else:
            eligible.append((b, remaining))
    if strat == "fefo":
        eligible.sort(key=lambda x: (str(x[0].get("expiry_date") or "9999-12-31"), str(x[0].get("received_at") or "")))
    elif strat == "fifo":
        eligible.sort(key=lambda x: (str(x[0].get("received_at") or "9999"), x[0].get("id") or 0))
    else:
        eligible.sort(key=lambda x: (str(x[0].get("received_at") or ""), x[0].get("id") or 0), reverse=True)
    need = max(0.0, float(qty))
    allocations = []
    capacity = None if warehouse_limits is None else dict(warehouse_limits)
    for b, remaining in eligible:
        if need <= 1e-9:
            break
        take = min(remaining, need)
        if capacity is not None:
            warehouse = b.get("inventory_id")
            take = min(take, capacity.get(warehouse, 0.0))
            if take <= 1e-9:
                continue
            capacity[warehouse] -= take
        allocations.append({"batch_id": b.get("id"), "lot_code": b.get("lot_code"), "qty": round(take, 4),
                            "expiry_date": b.get("expiry_date")})
        need -= take
    return {"strategy": strat, "requested": float(qty), "allocated": round(float(qty) - need, 4),
            "shortfall": round(need, 4), "allocations": allocations, "excluded": excluded}


def surplus_options(product: dict, excess_qty: float, unit_cost: float, sale_price: float | None = None) -> list[dict]:
    """Circular options for surplus stock with recovery, CO2 and landfill estimates."""
    q = max(0.0, float(excess_qty))
    cost = float(unit_cost or 0)
    sale = float(sale_price) if sale_price else None
    resale_base = sale if sale else cost * 1.15
    opts = [
        {"action": "resell", "label": "Resell", "recovery": round(0.55 * resale_base * q, 2),
         "co2_saved_kg": round(1.8 * q, 1), "landfill_diverted_kg": round(0.9 * q, 1),
         "note": "List on the recommerce outlet / marketplace as surplus stock."},
        {"action": "reuse", "label": "Reuse", "recovery": round(0.8 * cost * q, 2),
         "co2_saved_kg": round(1.5 * q, 1), "landfill_diverted_kg": round(1.2 * q, 1),
         "note": "Redeploy to another project or internal use."},
        {"action": "donate", "label": "Donate", "recovery": 0.0,
         "co2_saved_kg": round(1.0 * q, 1), "landfill_diverted_kg": round(1.5 * q, 1),
         "note": "Donate to schools, charities or community groups."},
        {"action": "recycle", "label": "Recycle", "recovery": round(0.08 * cost * q, 2),
         "co2_saved_kg": round(0.6 * q, 1), "landfill_diverted_kg": round(2.0 * q, 1),
         "note": "Send to a licensed recycler for material recovery."},
    ]
    best = max(opts, key=lambda o: o["recovery"])
    for o in opts:
        o["recommended"] = o is best
    return opts


# --------------------------------------------------------------------------- #
# 6e. Supplier scorecard (evidence-bearing, methodology versioned)
# --------------------------------------------------------------------------- #

SCORECARD_WEIGHTS = {"quality": 0.25, "delivery": 0.20, "price": 0.15, "risk": 0.15,
                     "sustainability": 0.10, "responsiveness": 0.10, "compliance": 0.05}
SCORECARD_METHODOLOGY = "ascm-supplier-scorecard/1.0 (weights quality .25 delivery .20 price .15 risk .15 sustainability .10 responsiveness .10 compliance .05)"


def supplier_scorecard(supplier: dict, price_ratio: float = 1.0, offer_count: int = 0,
                       order_count: int = 0) -> dict:
    """Composite supplier score with explicit evidence, uncertainty and methodology version."""
    lead = float(supplier.get("lead_time_days") or 3)
    certs = supplier.get("certifications") or []
    if isinstance(certs, str):
        certs = jloads(certs, [])
    comp = {
        "quality": max(0.0, min(1.0, float(supplier.get("quality_score") or 0.8))),
        "delivery": max(0.0, min(1.0, float(supplier.get("on_time_rate") or 0.85))),
        "price": max(0.0, min(1.0, float(price_ratio or 1.0))),
        "risk": max(0.0, min(1.0, 1.0 - float(supplier.get("risk_score") or 0.2))),
        "sustainability": max(0.0, min(1.0, float(supplier.get("sustainability") or 0.5))),
        "responsiveness": max(0.0, min(1.0, 1.0 - min(lead, 14.0) / 14.0)),
        "compliance": max(0.0, min(1.0, len(certs) / 3.0)),
    }
    score = round(sum(SCORECARD_WEIGHTS[k] * comp[k] for k in SCORECARD_WEIGHTS), 4)
    grade = "A" if score >= 0.85 else "B" if score >= 0.72 else "C" if score >= 0.58 else "D"
    evidence = [
        {"metric": "quality", "value": comp["quality"], "source": "supplier quality score (platform record)", "verified": False},
        {"metric": "delivery", "value": comp["delivery"], "source": "historical on-time rate (platform record)", "verified": False},
        {"metric": "price", "value": comp["price"], "source": "catalogue offers vs category median", "verified": True, "offers": offer_count},
        {"metric": "risk", "value": comp["risk"], "source": "1 - supplier risk score", "verified": False},
        {"metric": "sustainability", "value": comp["sustainability"], "source": "supplier sustainability score", "verified": False},
        {"metric": "responsiveness", "value": comp["responsiveness"], "source": f"lead time {lead:g} days", "verified": True},
        {"metric": "compliance", "value": comp["compliance"], "source": f"{len(certs)} certification(s) on file — self-declared, not externally audited", "verified": False},
        {"metric": "orders", "value": order_count, "source": "purchase orders fulfilled on platform", "verified": True},
    ]
    verified_share = round(sum(1 for e in evidence if e.get("verified")) / len(evidence), 3)
    confidence = "low" if verified_share < 0.4 else "medium"
    return {"score": score, "grade": grade, "components": {k: round(v, 4) for k, v in comp.items()},
            "weights": SCORECARD_WEIGHTS, "evidence": evidence, "methodology": SCORECARD_METHODOLOGY,
            "verified_share": verified_share, "confidence": confidence,
            "uncertainty": "Supplier-declared quality, delivery, risk and sustainability values are not independently audited; treat as indicative. Confidence is reduced when fewer than 40% of evidence items are platform-verified."}


STATUTORY_REFUND_FLOORS = {
    "return_refund_faulty": 1.0,
    "return_refund_warranty": 1.0,
    "return_refund_transit_damage": 1.0,
    "return_refund_recall": 1.0,
    "return_refund_wrong_item": 1.0,
}


# --------------------------------------------------------------------------- #
# 7. Adaptive communications selection
# --------------------------------------------------------------------------- #

PROFILE_WEIGHTS = {
    "balanced":    {"bandwidth": 0.25, "latency": 0.20, "reliability": 0.25, "energy": 0.15, "cost": 0.15},
    "throughput":  {"bandwidth": 0.55, "latency": 0.15, "reliability": 0.20, "energy": 0.05, "cost": 0.05},
    "latency":     {"bandwidth": 0.15, "latency": 0.55, "reliability": 0.20, "energy": 0.05, "cost": 0.05},
    "reliability": {"bandwidth": 0.15, "latency": 0.15, "reliability": 0.55, "energy": 0.075, "cost": 0.075},
    "energy":      {"bandwidth": 0.20, "latency": 0.10, "reliability": 0.20, "energy": 0.40, "cost": 0.10},
    "cost":        {"bandwidth": 0.20, "latency": 0.10, "reliability": 0.20, "energy": 0.10, "cost": 0.40},
}


def score_protocols(protocols: list[dict], environment: str = "urban",
                    profile: str = "balanced", min_bandwidth_mbps: float = 0.0) -> dict:
    """Rank available link-layer protocols for an environment and traffic profile."""
    weights = PROFILE_WEIGHTS.get(profile, PROFILE_WEIGHTS["balanced"])
    ranked = []
    for p in protocols:
        if not p.get("available", 1) or p.get("layer", "link") != "link":
            continue
        envs = [e.lower() for e in jloads(p.get("environments"), ["any"])]
        if "any" not in envs and environment.lower() not in envs:
            continue
        if float(p.get("bandwidth_mbps") or 0) < float(min_bandwidth_mbps or 0):
            continue
        bw = max(0.0, float(p.get("bandwidth_mbps") or 0))
        comp = {
            "bandwidth": min(1.0, math.log10(1.0 + bw) / 4.0),
            "latency": 1.0 / (1.0 + float(p.get("latency_ms") or 0) / 50.0),
            "reliability": float(p.get("reliability") or 0.9),
            "energy": 1.0 - float(p.get("energy") or 0),
            "cost": 1.0 - float(p.get("cost") or 0),
        }
        score = sum(weights[k] * comp[k] for k in weights)
        ranked.append({
            "id": p["id"], "name": p["name"], "family": p.get("family"), "maturity": p.get("maturity"),
            "bandwidth_mbps": bw, "latency_ms": p.get("latency_ms"), "reliability": p.get("reliability"),
            "score": round(score, 4),
            "components": {k: round(v, 3) for k, v in comp.items()},
        })
    ranked.sort(key=lambda r: r["score"], reverse=True)
    chain = [r["name"] for r in ranked[:3]]
    return {
        "environment": environment, "profile": profile, "min_bandwidth_mbps": min_bandwidth_mbps,
        "ranked": ranked, "chain": chain,
        "primary": ranked[0] if ranked else None,
        "fallbacks": ranked[1:3],
    }
