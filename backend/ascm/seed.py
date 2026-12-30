"""Seed dataset: suppliers, products, offers, projects, inventory, fleet, policies."""
from __future__ import annotations

import json
from datetime import timedelta

from . import engines
from .db import insert
from .geo import haversine_km


def _stamp(hours_ago: float) -> str:
    return (engines.now_dt() - timedelta(hours=hours_ago)).isoformat()


def _day(offset: int) -> str:
    return (engines.now_dt() + timedelta(days=offset)).date().isoformat()


def _j(obj) -> str:
    return json.dumps(obj)


SUPPLIERS = [
    dict(id=1, name="Northwind Timber & Build", category="Timber & building materials", city="Manchester",
         region="Greater Manchester", country="UK", lat=53.4808, lon=-2.2426, rating=4.8, on_time_rate=0.97,
         quality_score=0.94, risk_score=0.08, preferred=1, banned=0, lead_time_days=2, delivery=1, pickup=1,
         certifications=_j(["FSC", "PEFC", "ISO 9001"]), sustainability=0.82, monthly_capacity_units=2500,
         contact="orders@northwind-timber.example", since="2008"),
    dict(id=2, name="BuildBase Supplies Ltd", category="General builders' merchant", city="Leeds",
         region="West Yorkshire", country="UK", lat=53.7997, lon=-1.5492, rating=4.5, on_time_rate=0.93,
         quality_score=0.90, risk_score=0.12, preferred=0, banned=0, lead_time_days=3, delivery=1, pickup=1,
         certifications=_j(["ISO 9001", "BM TRADA"]), sustainability=0.61, monthly_capacity_units=1800,
         contact="trade@buildbase-supplies.example", since="2012"),
    dict(id=3, name="SteelCore Fabrication", category="Structural steel & reinforcement", city="Sheffield",
         region="South Yorkshire", country="UK", lat=53.3811, lon=-1.4701, rating=4.7, on_time_rate=0.95,
         quality_score=0.96, risk_score=0.10, preferred=1, banned=0, lead_time_days=4, delivery=1, pickup=1,
         certifications=_j(["ISO 9001", "CEX-EN 1090-2", "UKCA"]), sustainability=0.66, monthly_capacity_units=3000,
         contact="quotes@steelcore.example", since="2003"),
    dict(id=4, name="EcoCrete Materials", category="Concrete & cement", city="Birmingham",
         region="West Midlands", country="UK", lat=52.4862, lon=-1.8904, rating=4.4, on_time_rate=0.90,
         quality_score=0.88, risk_score=0.14, preferred=1, banned=0, lead_time_days=3, delivery=1, pickup=1,
         certifications=_j(["ISO 14001", "BS EN 206"]), sustainability=0.88, monthly_capacity_units=6000,
         contact="sales@ecocrete.example", since="2016"),
    dict(id=5, name="VoltLine Electrical", category="Electrical wholesaler", city="Salford",
         region="Greater Manchester", country="UK", lat=53.4875, lon=-2.2901, rating=4.6, on_time_rate=0.96,
         quality_score=0.93, risk_score=0.09, preferred=1, banned=0, lead_time_days=2, delivery=1, pickup=1,
         certifications=_j(["ISO 9001", "BS 7671", "UKCA"]), sustainability=0.59, monthly_capacity_units=1500,
         contact="trade@voltline.example", since="2010"),
    dict(id=6, name="Harbour Fasteners", category="Fixings & fasteners", city="Liverpool",
         region="Merseyside", country="UK", lat=53.4084, lon=-2.9916, rating=4.3, on_time_rate=0.91,
         quality_score=0.89, risk_score=0.15, preferred=0, banned=0, lead_time_days=4, delivery=1, pickup=1,
         certifications=_j(["ISO 9001", "CE Marking"]), sustainability=0.48, monthly_capacity_units=4000,
         contact="orders@harbour-fasteners.example", since="2009"),
    dict(id=7, name="Rapid Plumbing Wholesale", category="Plumbing & drainage", city="Stockport",
         region="Greater Manchester", country="UK", lat=53.4106, lon=-2.1575, rating=4.2, on_time_rate=0.89,
         quality_score=0.86, risk_score=0.16, preferred=0, banned=0, lead_time_days=2, delivery=1, pickup=1,
         certifications=_j(["WRAS", "ISO 9001"]), sustainability=0.45, monthly_capacity_units=1200,
         contact="desk@rapid-plumbing.example", since="2014"),
    dict(id=8, name="GreenGrid Renewables", category="Renewable energy equipment", city="Bolton",
         region="Greater Manchester", country="UK", lat=53.5769, lon=-2.4282, rating=4.6, on_time_rate=0.94,
         quality_score=0.92, risk_score=0.11, preferred=1, banned=0, lead_time_days=5, delivery=1, pickup=1,
         certifications=_j(["MCS", "ISO 9001", "IEC 61215"]), sustainability=0.90, monthly_capacity_units=900,
         contact="projects@greengrid.example", since="2018"),
    dict(id=9, name="Budget Trade Direct", category="Discount trade supplies", city="Oldham",
         region="Greater Manchester", country="UK", lat=53.5409, lon=-2.1114, rating=3.6, on_time_rate=0.78,
         quality_score=0.72, risk_score=0.38, preferred=0, banned=0, lead_time_days=6, delivery=1, pickup=1,
         certifications=_j(["ISO 9001"]), sustainability=0.35, monthly_capacity_units=5000,
         contact="sales@budget-trade.example", since="2021"),
    dict(id=10, name="Meridian Offshore Logistics", category="Logistics & marine services", city="Aberdeen",
         region="Scotland", country="UK", lat=57.1497, lon=-2.0943, rating=4.5, on_time_rate=0.92,
         quality_score=0.90, risk_score=0.13, preferred=0, banned=0, lead_time_days=7, delivery=1, pickup=1,
         certifications=_j(["ISO 9001", "ISO 45001"]), sustainability=0.60, monthly_capacity_units=500,
         contact="ops@meridian-offshore.example", since="2015"),
]


def _product(pid, sku, name, category, unit, brand, spec, certs, description):
    return dict(id=pid, sku=sku, name=name, category=category, unit=unit, brand=brand, spec=_j(spec),
                certifications=_j(certs), description=description, substitutes_for="[]")


PRODUCTS = [
    _product(1001, "STL-BEAM-203", "Structural Steel I-Beam 203×133×25", "Structural steel", "tonne", "SteelCore",
             {"dim_mm": 203, "strength_rank": 3, "length_m": 6}, ["CE", "EN 10365"],
             "S355JR hot-rolled I-beam, 6 m lengths."),
    _product(1011, "STL-BEAM-254", "Structural Steel I-Beam 254×146×31", "Structural steel", "tonne", "SteelCore",
             {"dim_mm": 254, "strength_rank": 3, "length_m": 6}, ["CE", "EN 10365"],
             "Heavier S355JR section — compatible over-spec substitute."),
    _product(1010, "STL-REBAR-16", "Rebar B500B 16mm × 12m", "Reinforcement", "tonne", "SteelCore",
             {"diameter_mm": 16, "strength_rank": 3, "length_m": 12}, ["CE", "BS 4449"],
             "B500B ribbed reinforcement bar, 12 m stock lengths."),
    _product(1013, "STL-REBAR-20", "Rebar B500B 20mm × 12m", "Reinforcement", "tonne", "SteelCore",
             {"diameter_mm": 20, "strength_rank": 3, "length_m": 12}, ["CE", "BS 4449"],
             "Heavier bar diameter — compatible over-spec substitute."),
    _product(1002, "CEM-II-425", "Portland Cement CEM II 42.5 — 25kg", "Cement", "bag", "EcoCrete",
             {"strength_class": 42.5, "pack_kg": 25}, ["BS EN 197-1"],
             "General-purpose CEM II/A-LL 42.5N bagged cement."),
    _product(1015, "CEM-I-425", "Portland Cement CEM I 42.5R — 25kg", "Cement", "bag", "EcoCrete",
             {"strength_class": 42.5, "pack_kg": 25}, ["BS EN 197-1"],
             "Higher early-strength CEM I 42.5R — compatible equivalent."),
    _product(1003, "TMB-C16-47X100", "Timber C16 47×100×2.4m", "Timber", "length", "Northwind",
             {"grade_rank": 2, "width_mm": 47, "depth_mm": 100, "length_m": 2.4}, ["FSC", "BS 4978"],
             "Kiln-dried C16 structural timber, 2.4 m lengths."),
    _product(1014, "TMB-C24-47X100", "Timber C24 47×100×2.4m", "Timber", "length", "Northwind",
             {"grade_rank": 3, "width_mm": 47, "depth_mm": 100, "length_m": 2.4}, ["FSC", "BS 4978"],
             "Higher-grade C24 timber — compatible upgrade substitute."),
    _product(1004, "OSB3-18-2400", "OSB3 Board 18mm 2400×1200", "Sheet materials", "sheet", "Northwind",
             {"thickness_mm": 18, "width_mm": 1200, "length_mm": 2400}, ["FSC", "EN 13986"],
             "Moisture-resistant OSB3 structural board."),
    _product(1005, "CBL-CU-4MM-100", "Copper Cable 4mm² 100m Drum", "Electrical", "drum", "VoltLine",
             {"conductor_mm2": 4, "length_m": 100}, ["BS EN 50525", "UKCA"],
             "6491X single-core twin-and-earth style building cable."),
    _product(1006, "LED-FLOOD-100", "LED Site Floodlight 100W", "Electrical", "unit", "VoltLine",
             {"wattage": 100}, ["UKCA", "IP66", "IK08"], "IP66 site floodlight, 100W, 4000K."),
    _product(1016, "LED-FLOOD-150", "LED Site Floodlight 150W", "Electrical", "unit", "VoltLine",
             {"wattage": 150}, ["UKCA", "IP66", "IK08"], "Higher-output 150W floodlight — compatible substitute."),
    _product(1007, "FIX-M12-BOLT", "Structural Bolts M12 (Box of 100)", "Fixings", "box", "Harbour",
             {"size_mm": 12, "pack_qty": 100}, ["CE", "EN 14399"],
             "High-strength structural bolt assemblies, hot-dip galvanised."),
    _product(1008, "PLB-VALVE-32", "PVC Ball Valve 32mm", "Plumbing", "unit", "Rapid",
             {"diameter_mm": 32}, ["WRAS"], "Compact PVC isolation valve, 32 mm solvent-weld."),
    _product(1009, "SOL-PANEL-400", "Solar Panel 400W Mono", "Renewable energy", "unit", "GreenGrid",
             {"wattage": 400}, ["MCS", "IEC 61215"], "400W monocrystalline PV module, 25-year performance warranty."),
]


def _offer(supplier_id, product_id, unit_price, stock_qty, lead_time_days, delivery_cost, delivery_days,
           quality_score, discount_pct=0.0, discount_min_qty=0, min_order_qty=1, handling_fee=0.0,
           valid_days=90, tax_rate=0.2, duty_rate=0.0, insurance_rate=0.004, delivery_available=1):
    return dict(supplier_id=supplier_id, product_id=product_id, unit_price=unit_price, currency="GBP",
                stock_qty=stock_qty, min_order_qty=min_order_qty, lead_time_days=lead_time_days,
                delivery_cost=delivery_cost, delivery_days=delivery_days, tax_rate=tax_rate, duty_rate=duty_rate,
                insurance_rate=insurance_rate, handling_fee=handling_fee, discount_pct=discount_pct,
                discount_min_qty=discount_min_qty, quality_score=quality_score,
                delivery_available=delivery_available, valid_until=_day(valid_days))


OFFERS = [
    # Structural steel I-beams
    _offer(3, 1001, 860.00, 180, 4, 140, 3, 0.96, 0.02, 20),
    _offer(1, 1001, 915.00, 60, 2, 95, 2, 0.92),
    _offer(9, 1001, 795.00, 140, 6, 70, 5, 0.72),
    _offer(3, 1011, 940.00, 90, 4, 140, 3, 0.95),
    # Rebar
    _offer(3, 1010, 640.00, 120, 4, 110, 3, 0.96),
    _offer(1, 1010, 690.00, 40, 3, 90, 2, 0.91),
    _offer(9, 1010, 590.00, 150, 6, 65, 5, 0.71),
    _offer(3, 1013, 655.00, 80, 4, 110, 3, 0.95),
    # Cement
    _offer(4, 1002, 6.20, 2400, 3, 150, 2, 0.90, 0.05, 500),
    _offer(2, 1002, 6.80, 800, 2, 110, 1, 0.88),
    _offer(9, 1002, 5.40, 3000, 5, 95, 4, 0.72),
    _offer(4, 1015, 6.05, 1800, 3, 150, 2, 0.90),
    _offer(2, 1015, 6.70, 700, 2, 105, 1, 0.88),
    # Timber
    _offer(1, 1003, 8.90, 900, 2, 120, 1, 0.94, 0.03, 300),
    _offer(2, 1003, 9.60, 400, 3, 100, 2, 0.90),
    _offer(9, 1003, 7.80, 1200, 6, 90, 4, 0.70),
    _offer(1, 1014, 10.40, 500, 2, 110, 1, 0.96),
    _offer(2, 1014, 11.20, 260, 3, 95, 2, 0.91),
    # OSB
    _offer(1, 1004, 14.50, 320, 2, 90, 1, 0.93),
    _offer(2, 1004, 15.20, 150, 3, 85, 2, 0.90),
    # Cable
    _offer(5, 1005, 148.00, 45, 2, 35, 1, 0.93),
    _offer(2, 1005, 162.00, 30, 3, 40, 2, 0.88),
    _offer(9, 1005, 129.00, 60, 5, 30, 4, 0.70),
    # Floodlights
    _offer(5, 1006, 79.00, 80, 2, 20, 1, 0.94),
    _offer(8, 1006, 88.00, 40, 4, 25, 2, 0.92),
    _offer(9, 1006, 62.00, 100, 5, 20, 4, 0.70),
    _offer(5, 1016, 96.00, 55, 2, 22, 1, 0.94),
    _offer(8, 1016, 104.00, 30, 4, 25, 2, 0.90),
    # Bolts
    _offer(6, 1007, 38.00, 220, 4, 18, 2, 0.90),
    _offer(2, 1007, 42.00, 90, 3, 22, 1, 0.89),
    _offer(1, 1007, 45.00, 60, 2, 25, 1, 0.90),
    _offer(9, 1007, 31.00, 500, 7, 15, 5, 0.68),
    # Valves
    _offer(7, 1008, 22.50, 140, 2, 12, 1, 0.90),
    _offer(2, 1008, 24.00, 60, 3, 15, 2, 0.88),
    _offer(9, 1008, 17.80, 200, 6, 10, 4, 0.68),
    # Solar panels
    _offer(8, 1009, 172.00, 260, 5, 60, 3, 0.93, 0.04, 150),
    _offer(5, 1009, 189.00, 70, 2, 45, 2, 0.92),
    _offer(9, 1009, 149.00, 50, 8, 35, 6, 0.66),
]

PROJECTS = [
    dict(id=1, code="PRJ-001", name="Riverside Medical Centre — Phase 2",
         description="Three-storey clinical wing: steel frame, façade and MEP first fix.",
         status="active", site_address="Riverside Way, Manchester M15 4FL", lat=53.4723, lon=-2.2540,
         deadline=_day(21), budget=120000, priority="high", created_at=_stamp(24 * 30)),
    dict(id=2, code="PRJ-002", name="Salford School Roof Refurbishment",
         description="Strip and replace roof decking, insulation and rainwater goods across two blocks.",
         status="active", site_address="Eccles Old Road, Salford M6 8GL", lat=53.4897, lon=-2.3030,
         deadline=_day(14), budget=45000, priority="medium", created_at=_stamp(24 * 16)),
    dict(id=3, code="PRJ-003", name="Solar Carport Canopy — Logistics Hub",
         description="Design and install an 80 kWp solar carport canopy with battery storage.",
         status="planning", site_address="Logistics Way, Bolton BL2 2AA", lat=53.5780, lon=-2.4210,
         deadline=_day(30), budget=80000, priority="medium", created_at=_stamp(24 * 9)),
    dict(id=4, code="PRJ-004", name="Harbour Walkway Structural Repair",
         description="Replace corroded walkway decking and fixings in a marine environment.",
         status="active", site_address="Dock Road, Liverpool L3 4AA", lat=53.3980, lon=-2.9960,
         deadline=_day(10), budget=30000, priority="high", created_at=_stamp(24 * 6)),
]

REQUIREMENTS = [
    dict(id=1, project_id=1, product_id=1001, qty=24, required_by=_day(7), max_unit_price=None, min_quality=0.85,
         priority="high", status="open", notes="Steel frame — Phase 2 wing. S355JR required.",
         created_at=_stamp(26)),
    dict(id=2, project_id=1, product_id=1002, qty=400, required_by=_day(5), max_unit_price=None, min_quality=0.80,
         priority="high", status="ordered", notes="Superstructure concrete — 400 bags.",
         created_at=_stamp(24 * 3)),
    dict(id=3, project_id=2, product_id=1003, qty=150, required_by=_day(3), max_unit_price=None, min_quality=0.85,
         priority="high", status="ordered", notes="Roof decking battens and trimmers.",
         created_at=_stamp(24 * 4)),
    dict(id=4, project_id=2, product_id=1004, qty=90, required_by=_day(4), max_unit_price=None, min_quality=0.85,
         priority="medium", status="open", notes="Roof deck overlay — 90 sheets.",
         created_at=_stamp(30)),
    dict(id=5, project_id=3, product_id=1009, qty=200, required_by=_day(18), max_unit_price=None, min_quality=0.88,
         priority="medium", status="open", notes="80 kWp carport canopy — 200 × 400W modules.",
         created_at=_stamp(12)),
    dict(id=6, project_id=4, product_id=1010, qty=6, required_by=_day(4), max_unit_price=None, min_quality=0.85,
         priority="high", status="procuring", notes="Walkway deck replacement — B500B rebar.",
         created_at=_stamp(20)),
    dict(id=7, project_id=1, product_id=1007, qty=20, required_by=_day(6), max_unit_price=None, min_quality=0.80,
         priority="medium", status="fulfilled", notes="M12 structural bolts for steel connections.",
         created_at=_stamp(24 * 6)),
    dict(id=8, project_id=4, product_id=1008, qty=12, required_by=_day(2), max_unit_price=None, min_quality=0.80,
         priority="medium", status="open", notes="Isolation valves for deck drainage.",
         created_at=_stamp(8)),
]

WAREHOUSES = {
    "Central Yard — Manchester": (53.4808, -2.2426),
    "Site Store — Riverside": (53.4723, -2.2540),
    "Bolton Site Store": (53.5780, -2.4210),
    "Liverpool Site Store": (53.3980, -2.9960),
}

INVENTORY = [
    dict(product_id=1001, warehouse="Central Yard — Manchester", on_hand=8, reserved=0, reorder_point=12,
         safety_stock=6, max_stock=60, unit_cost=860, avg_daily_usage=2.0, lead_time_days=4),
    dict(product_id=1002, warehouse="Central Yard — Manchester", on_hand=140, reserved=20, reorder_point=150,
         safety_stock=80, max_stock=600, unit_cost=6.4, avg_daily_usage=40, lead_time_days=3),
    dict(product_id=1003, warehouse="Central Yard — Manchester", on_hand=420, reserved=60, reorder_point=200,
         safety_stock=100, max_stock=800, unit_cost=8.6, avg_daily_usage=35, lead_time_days=2),
    dict(product_id=1004, warehouse="Central Yard — Manchester", on_hand=85, reserved=10, reorder_point=60,
         safety_stock=30, max_stock=300, unit_cost=14.2, avg_daily_usage=12, lead_time_days=2),
    dict(product_id=1005, warehouse="Central Yard — Manchester", on_hand=14, reserved=2, reorder_point=12,
         safety_stock=6, max_stock=40, unit_cost=150, avg_daily_usage=1.5, lead_time_days=2),
    dict(product_id=1007, warehouse="Central Yard — Manchester", on_hand=65, reserved=5, reorder_point=40,
         safety_stock=20, max_stock=200, unit_cost=40, avg_daily_usage=6, lead_time_days=4),
    dict(product_id=1006, warehouse="Site Store — Riverside", on_hand=18, reserved=4, reorder_point=20,
         safety_stock=10, max_stock=60, unit_cost=82, avg_daily_usage=3, lead_time_days=2),
    dict(product_id=1008, warehouse="Site Store — Riverside", on_hand=30, reserved=8, reorder_point=25,
         safety_stock=12, max_stock=80, unit_cost=22, avg_daily_usage=2.5, lead_time_days=2),
    dict(product_id=1009, warehouse="Bolton Site Store", on_hand=0, reserved=0, reorder_point=10,
         safety_stock=8, max_stock=220, unit_cost=170, avg_daily_usage=10, lead_time_days=5),
    dict(product_id=1010, warehouse="Liverpool Site Store", on_hand=2.5, reserved=0.5, reorder_point=3,
         safety_stock=1.5, max_stock=15, unit_cost=640, avg_daily_usage=0.3, lead_time_days=4),
]

MOVEMENTS = [
    (1001, "out", 4, "WO-2291", "Issued to Riverside steel frame", 26),
    (1001, "in", 12, "PO-2026-0097", "Goods receipt — SteelCore", 24 * 5),
    (1002, "out", 60, "WO-2288", "Concrete pour — pile caps", 24 * 2),
    (1003, "out", 30, "WO-2284", "Roof battens — Block A", 22),
    (1005, "out", 2, "WO-2279", "MEP first fix — level 1", 9),
    (1009, "out", 16, "WO-2260", "Canopy mock-up bay", 24 * 3),
    (1010, "out", 0.5, "WO-2293", "Walkway deck starter bars", 14),
    (1007, "in", 20, "PO-2026-0099", "Goods receipt — Harbour Fasteners", 24 * 2),
]

PROTOCOLS = [
    dict(id=1, name="Ethernet", layer="link", family="Wired", range_class="Local", bandwidth_mbps=10000,
         latency_ms=0.5, reliability=0.99, energy=0.1, cost=0.1, environments=_j(["warehouse", "industrial", "indoor", "urban"]),
         maturity="production", available=1, notes="Deterministic industrial backbone."),
    dict(id=2, name="Wi-Fi 6", layer="link", family="Local wireless", range_class="~100 m", bandwidth_mbps=1200,
         latency_ms=4, reliability=0.94, energy=0.4, cost=0.2, environments=_j(["warehouse", "industrial", "indoor", "urban", "site"]),
         maturity="production", available=1, notes="Primary site and yard connectivity."),
    dict(id=3, name="5G", layer="link", family="Cellular", range_class="km", bandwidth_mbps=400,
         latency_ms=18, reliability=0.95, energy=0.6, cost=0.6, environments=_j(["urban", "site", "remote", "field"]),
         maturity="production", available=1, notes="Wide-area fallback with URLLC slices."),
    dict(id=4, name="4G LTE", layer="link", family="Cellular", range_class="km", bandwidth_mbps=80,
         latency_ms=45, reliability=0.92, energy=0.5, cost=0.5, environments=_j(["urban", "site", "remote", "field"]),
         maturity="production", available=1, notes="Broad coverage fallback."),
    dict(id=5, name="LoRaWAN", layer="link", family="LPWAN", range_class="City", bandwidth_mbps=0.05,
         latency_ms=1200, reliability=0.90, energy=0.05, cost=0.05, environments=_j(["urban", "site", "remote", "field", "warehouse"]),
         maturity="production", available=1, notes="Low-power sensors: silo levels, weightbridges."),
    dict(id=6, name="Satellite LEO", layer="link", family="Non-terrestrial", range_class="Global", bandwidth_mbps=200,
         latency_ms=40, reliability=0.93, energy=0.7, cost=0.9, environments=_j(["remote", "field", "marine", "disaster"]),
         maturity="production", available=1, notes="Remote sites and maritime fallback."),
    dict(id=7, name="Bluetooth LE", layer="link", family="Local wireless", range_class="~30 m", bandwidth_mbps=2,
         latency_ms=12, reliability=0.90, energy=0.1, cost=0.0, environments=_j(["warehouse", "indoor", "urban", "site"]),
         maturity="production", available=1, notes="Wearables, tool tags."),
    dict(id=8, name="UWB", layer="link", family="Local wireless", range_class="~50 m", bandwidth_mbps=27,
         latency_ms=2, reliability=0.95, energy=0.1, cost=0.1, environments=_j(["warehouse", "industrial", "indoor"]),
         maturity="production", available=1, notes="Centimetre-level asset and robot positioning."),
    dict(id=9, name="Zigbee / Thread", layer="link", family="Mesh", range_class="~100 m", bandwidth_mbps=0.5,
         latency_ms=25, reliability=0.90, energy=0.05, cost=0.0, environments=_j(["warehouse", "indoor"]),
         maturity="production", available=1, notes="Building sensors and lighting."),
    dict(id=10, name="Acoustic Underwater", layer="link", family="Specialized", range_class="km (water)", bandwidth_mbps=0.02,
         latency_ms=2500, reliability=0.75, energy=0.3, cost=0.3, environments=_j(["underwater"]),
         maturity="research", available=1, notes="Diver ↔ robot ↔ surface telemetry only; not for control loops."),
    dict(id=11, name="Optical Underwater", layer="link", family="Specialized", range_class="~100 m", bandwidth_mbps=10,
         latency_ms=10, reliability=0.85, energy=0.2, cost=0.4, environments=_j(["underwater"]),
         maturity="experimental", available=1, notes="Short-range high-bandwidth optical link in clear water."),
    dict(id=12, name="Li-Fi (VLC)", layer="link", family="Specialized", range_class="~10 m", bandwidth_mbps=224,
         latency_ms=3, reliability=0.90, energy=0.2, cost=0.3, environments=_j(["indoor", "industrial"]),
         maturity="experimental", available=1, notes="RF-restricted environments; line-of-sight required."),
    dict(id=13, name="Mesh / Ad-hoc", layer="link", family="Specialized", range_class="Swarm", bandwidth_mbps=50,
         latency_ms=15, reliability=0.88, energy=0.3, cost=0.1, environments=_j(["field", "disaster", "site", "urban"]),
         maturity="beta", available=1, notes="Robot and device swarm relay when infrastructure is absent."),
    dict(id=14, name="NFC", layer="link", family="Local wireless", range_class="~4 cm", bandwidth_mbps=0.0004,
         latency_ms=80, reliability=0.95, energy=0.0, cost=0.0, environments=_j(["warehouse", "indoor", "urban"]),
         maturity="production", available=1, notes="Asset check-in and proof of delivery."),
    dict(id=15, name="6G", layer="link", family="Cellular", range_class="km", bandwidth_mbps=10000,
         latency_ms=1, reliability=0.97, energy=0.4, cost=0.5, environments=_j(["any"]),
         maturity="future", available=0, notes="Standards roadmap only — interface reserved, not selectable."),
    dict(id=16, name="Quantum link", layer="link", family="Experimental", range_class="Metro", bandwidth_mbps=0,
         latency_ms=0, reliability=0.99, energy=0.5, cost=1.0, environments=_j(["any"]),
         maturity="future", available=0, notes="Research interface only."),
    dict(id=17, name="MQTT 5.0", layer="application", family="IoT messaging", range_class="—", bandwidth_mbps=0,
         latency_ms=1, reliability=0.95, energy=0.1, cost=0.0, environments=_j(["any"]),
         maturity="production", available=1, notes="Pub/sub telemetry over any IP link."),
    dict(id=18, name="CoAP", layer="application", family="IoT messaging", range_class="—", bandwidth_mbps=0,
         latency_ms=1, reliability=0.93, energy=0.05, cost=0.0, environments=_j(["any"]),
         maturity="production", available=1, notes="Constrained-device REST over UDP."),
    dict(id=19, name="OPC UA", layer="application", family="Industrial", range_class="—", bandwidth_mbps=0,
         latency_ms=1, reliability=0.97, energy=0.1, cost=0.1, environments=_j(["industrial", "warehouse"]),
         maturity="production", available=1, notes="Shop-floor interoperability and robot cell integration."),
]

POLICIES = [
    dict(key="automation_mode", value="approval_required", label="Replenishment automation mode",
         description="MANUAL · RECOMMEND · APPROVAL_REQUIRED · AUTO_LIMIT · FULL_AUTO",
         kind="select:manual,recommend,approval_required,auto_limit,full_auto"),
    dict(key="auto_approve_limit", value="250", label="Auto-approval limit (£)",
         description="Orders at or below this landed cost may be approved without a human.", kind="money"),
    dict(key="max_order_value", value="25000", label="Maximum order value (£)",
         description="Hard ceiling — orders above this are blocked by policy.", kind="money"),
    dict(key="max_daily_spend", value="25000", label="Daily spend cap (£)",
         description="Rolling 24-hour autonomous + approved spend ceiling.", kind="money"),
    dict(key="max_supplier_risk", value="0.30", label="Maximum supplier risk score",
         description="Suppliers above this risk score trigger an approval.", kind="number"),
    dict(key="require_approved_suppliers", value="true", label="Prefer approved suppliers",
         description="Non-preferred suppliers require human approval.", kind="bool"),
    dict(key="allow_substitution", value="true", label="Allow product substitution",
         description="Compatible substitutes may be proposed; possible substitutes need approval.", kind="bool"),
    dict(key="default_min_quality", value="0.80", label="Default minimum quality",
         description="Minimum offer quality score applied to new requirements.", kind="number"),
    dict(key="local_preference_radius_km", value="60", label="Local sourcing radius (km)",
         description="Suppliers inside this radius receive the proximity score bonus.", kind="number"),
    dict(key="max_price_deviation_pct", value="15", label="Max price deviation (%)",
         description="Deviation from the cheapest landed option before an approval is required.", kind="number"),
    dict(key="sustainability_weight", value="0.06", label="Sustainability weighting",
         description="Weight applied to the supplier sustainability score.", kind="number"),
    dict(key="return_refund_change_of_mind_new", value="1.0", label="Refund — change of mind (unopened)",
         description="Demonstration return policy. Applies only where consumer law allows; change to fit jurisdiction.", kind="number"),
    dict(key="return_refund_change_of_mind_opened", value="1.0", label="Refund — change of mind (opened)",
         description="Demonstration policy — no automatic deduction solely for opened packaging.", kind="number"),
    dict(key="return_refund_change_of_mind_damaged", value="0.0", label="Refund — change of mind (customer damage)",
         description="No refund entitlement for change-of-mind items damaged by the customer.", kind="number"),
    dict(key="return_refund_faulty", value="1.0", label="Refund — faulty / not as described",
         description="Statutory-style full refund; overrides condition-based deductions.", kind="number"),
    dict(key="return_refund_warranty", value="1.0", label="Refund — warranty claim", description="Warranty refund percentage.", kind="number"),
    dict(key="return_refund_transit_damage", value="1.0", label="Refund — transit damage", description="Carrier transit damage refund.", kind="number"),
    dict(key="return_refund_wrong_item", value="1.0", label="Refund — incorrect item delivered", description="Fulfilment error refund.", kind="number"),
    dict(key="return_refund_recall", value="1.0", label="Refund — product recall / safety", description="Safety recall refund.", kind="number"),
    dict(key="return_refund_customer_damage", value="0.0", label="Refund — customer damage (gesture)",
         description="Optional goodwill percentage for customer-damaged goods (default none).", kind="number"),
    dict(key="return_refund_commercial", value="0.9", label="Refund — commercial / B2B return", description="Contract-dependent commercial return percentage.", kind="number"),
    dict(key="return_approval_limit", value="250", label="Return refund approval limit (£)",
         description="Refunds above this value wait for human approval before any stock disposition.", kind="money"),
    dict(key="allow_external_listings", value="false", label="Allow external marketplace listings",
         description="When off, recommerce listings are INTERNAL records only — nothing is published externally.", kind="bool"),
    dict(key="price_alert_threshold_pct", value="5", label="Price alert threshold (%)",
         description="Trigger a price alert when an offer moves by at least this percentage vs recorded history.", kind="number"),
    dict(key="jurisdiction", value="UK", label="Consumer-rights jurisdiction",
         description="Jurisdiction profile applied to returns (UK / EU / US-CA). Demonstration rules only — not legal advice.", kind="select:UK,EU,US-CA"),
]

IP_REGISTRY = [
    ("REST / OpenAPI 3.1", "Interface", "production", "OPEN STANDARD", "OpenAPI Initiative", "API surface is described with OpenAPI; adapters isolate vendor APIs."),
    ("MQTT 5.0", "IoT messaging", "production", "OPEN STANDARD", "OASIS", "Used for device telemetry ingestion."),
    ("CoAP", "IoT messaging", "production", "OPEN STANDARD", "IETF RFC 7252", "Constrained sensor fallback."),
    ("OPC UA", "Industrial interoperability", "production", "OPEN STANDARD", "IEC 62541", "Shop-floor and robot cell integration."),
    ("ROS 2", "Robotics middleware", "production", "OPEN SOURCE", "Apache 2.0 — Open Robotics", "Robot abstraction layer; fleet adapters connect via ROS 2 bridges."),
    ("Nav2 / SLAM implementations", "Robotics navigation", "beta", "OPEN SOURCE", "Apache 2.0 / BSD", "Referenced as interchangeable implementations; no code copied."),
    ("TLS 1.3 / AES-256-GCM", "Security", "production", "OPEN STANDARD", "IETF / NIST", "Transport and at-rest encryption via platform crypto."),
    ("ML-KEM / ML-DSA (post-quantum)", "Security", "beta", "STANDARDISING", "NIST FIPS 203 / 204", "Adopt through vetted crypto libraries only — never custom crypto."),
    ("Landed-cost optimisation", "Procurement", "production", "INTERNALLY DEVELOPED", "ASCM", "Deterministic and explainable; unit tested."),
    ("Multi-criteria supplier scoring", "Procurement", "production", "INTERNALLY DEVELOPED", "ASCM", "Weighted, explainable, configurable by policy."),
    ("Reverse-auction engine", "Procurement", "production", "INTERNALLY DEVELOPED", "ASCM", "RFQ → normalised bids → award."),
    ("Digital-twin disruption simulation", "Simulation", "beta", "INTERNALLY DEVELOPED", "ASCM", "Scenario engine over live data snapshots."),
    ("Permissioned provenance anchoring", "Traceability", "experimental", "OPEN SOURCE DEPENDENCY", "Hyperledger / EVM-compatible ledgers", "Hash-anchor audit batches only; no personal data on chain."),
    ("Underwater acoustic communications", "Communications", "research", "PATENT LANDSCAPE REVIEW REQUIRED", "Mixed vendors", "Interfaces defined; no production dependency."),
    ("Li-Fi / visible light communication", "Communications", "experimental", "STANDARD + PATENT REVIEW", "IEEE 802.11bb", "Optional adapter; legal review before commercial deployment."),
    ("Quantum annealing optimisation", "Optimisation", "research", "PATENT / VENDOR REVIEW REQUIRED", "Mixed", "Classical solver remains the production baseline."),
    ("6G / non-terrestrial networks", "Communications", "future", "STANDARDISATION IN PROGRESS", "3GPP", "Capability registry entry only."),
    ("Differential privacy", "Privacy", "experimental", "OPEN RESEARCH", "Academic literature", "Analytics exports only; parameter reviewed by DPO."),
    ("Zero-knowledge proofs", "Privacy", "research", "PATENT LANDSCAPE REVIEW REQUIRED", "Open standards + academic", "No production use."),
    ("Homomorphic encryption", "Privacy", "research", "PATENT LANDSCAPE REVIEW REQUIRED", "Academic / vendors", "Research interface only."),
    ("Federated learning", "AI", "experimental", "OPEN RESEARCH", "Academic literature", "Supplier-side forecasting research."),
    ("Swarm / multi-robot coordination", "Robotics", "research", "PATENT LANDSCAPE REVIEW REQUIRED", "Academic", "Simulation only; safety case required before physical deployment."),
    ("WebRTC teleoperation", "Robotics", "beta", "OPEN STANDARD", "W3C / IETF", "Low-latency supervisory control channel."),
]


ROBOTS = [
    dict(id=1, code="RB-01", name="Atlas", model="SiteBot HX-2", sector="Construction", status="working", battery=78,
         health=0.92, location="Riverside site", lat=53.4723, lon=-2.2540,
         capabilities=_j(["material-handling", "inspection", "survey"]),
         current_task="Moving steel beams to laydown area", comms="Wi-Fi 6 / 5G", last_seen=_stamp(0.02)),
    dict(id=2, code="RB-02", name="Gazelle", model="Quadruped Q4", sector="Inspection", status="idle", battery=91,
         health=0.88, location="Salford roof", lat=53.4897, lon=-2.3030,
         capabilities=_j(["inspection", "survey", "thermal"]), current_task=None, comms="Wi-Fi 6", last_seen=_stamp(0.2)),
    dict(id=3, code="RB-03", name="DeepSeeker", model="AUV-3", sector="Underwater", status="charging", battery=64,
         health=0.90, location="Liverpool dock", lat=53.3980, lon=-2.9960,
         capabilities=_j(["underwater-inspection", "mapping", "sonar"]), current_task=None,
         comms="Acoustic / tethered fibre", last_seen=_stamp(1.5)),
    dict(id=4, code="RB-04", name="Halo", model="CivicHelper R1", sector="Public services", status="working", battery=55,
         health=0.81, location="Manchester city centre", lat=53.4808, lon=-2.2426,
         capabilities=_j(["delivery", "guidance", "patrol"]), current_task="Delivering accessibility equipment",
         comms="5G / Wi-Fi", last_seen=_stamp(0.05)),
    dict(id=5, code="RB-05", name="Kestrel", model="CargoDrone D2", sector="Logistics", status="idle", battery=83,
         health=0.77, location="Central Yard", lat=53.4808, lon=-2.2426,
         capabilities=_j(["aerial-survey", "light-delivery"]), current_task=None, comms="5G / LoRa", last_seen=_stamp(0.8)),
    dict(id=6, code="RB-06", name="Forge", model="Manipulator M5", sector="Manufacturing", status="maintenance",
         battery=42, health=0.63, location="Sheffield workshop", lat=53.3811, lon=-1.4701,
         capabilities=_j(["welding", "material-handling"]), current_task="Scheduled bearing replacement",
         comms="Ethernet / Wi-Fi 6", last_seen=_stamp(0.4)),
]

DEVICES = [
    dict(id=1, code="DEV-101", name="Yard Weighbridge", kind="weight sensor", protocol="LoRaWAN", status="online",
         location="Central Yard", last_reading="Last reading 18.4 t · 12 min ago", battery=86),
    dict(id=2, code="DEV-102", name="Riverside RFID Gate", kind="RFID reader", protocol="MQTT / Wi-Fi 6", status="online",
         location="Riverside site", last_reading="14 pallets scanned today", battery=None),
    dict(id=3, code="DEV-103", name="Cement Silo Level", kind="ultrasonic level", protocol="LoRaWAN", status="warning",
         location="Central Yard", last_reading="12% remaining — reorder suggested", battery=34),
    dict(id=4, code="DEV-104", name="Cold Store Temperature", kind="temperature", protocol="Zigbee", status="online",
         location="Central Yard", last_reading="4.1 °C · stable", battery=71),
    dict(id=5, code="DEV-105", name="Dock Sonar Buoy", kind="sonar", protocol="Acoustic", status="online",
         location="Liverpool dock", last_reading="Depth 6.8 m · visibility 4 m", battery=58),
    dict(id=6, code="DEV-106", name="Worksite Camera 3", kind="camera", protocol="Wi-Fi 6", status="offline",
         location="Salford roof", last_reading="No heartbeat for 2 h", battery=None),
    dict(id=7, code="DEV-107", name="Pallet Tracker 014", kind="UWB tag", protocol="UWB", status="online",
         location="Central Yard", last_reading="Zone B-12 · stationary 3 h", battery=64),
    dict(id=8, code="DEV-108", name="Solar Canopy Irradiance", kind="light sensor", protocol="LoRaWAN", status="online",
         location="Bolton site", last_reading="512 W/m² · clear sky", battery=92),
]


def seed_all(conn, reset: bool = False) -> bool:
    """Populate an empty database. Returns True if seeding happened."""
    existing = conn.execute("SELECT COUNT(*) AS c FROM suppliers").fetchone()["c"]
    if existing and not reset:
        return False
    if reset:
        tables = [r["name"] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        conn.commit()
        conn.execute("PRAGMA foreign_keys = OFF")
        for t in tables:
            if t != "sqlite_sequence":
                conn.execute(f"DELETE FROM {t}")
        conn.commit()
        conn.execute("PRAGMA foreign_keys = ON")

    for row in SUPPLIERS:
        insert(conn, "suppliers", row)
    for row in PRODUCTS:
        insert(conn, "products", row)
    offer_ids: dict[tuple[int, int], int] = {}
    for o in OFFERS:
        oid = insert(conn, "offers", o)
        offer_ids[(o["supplier_id"], o["product_id"])] = oid
    for row in PROJECTS:
        insert(conn, "projects", row)
    for row in REQUIREMENTS:
        insert(conn, "requirements", row)

    inv_ids: dict[int, int] = {}
    for idx, inv in enumerate(INVENTORY):
        lat, lon = WAREHOUSES[inv["warehouse"]]
        row = dict(inv, lat=lat, lon=lon, updated_at=_stamp(0.5))
        inv_id = insert(conn, "inventory", row)
        inv_ids[inv["product_id"]] = inv_id
    for product_id, mtype, qty, ref, reason, hours in MOVEMENTS:
        insert(conn, "stock_movements", dict(
            inventory_id=inv_ids[product_id], type=mtype, qty=qty, reference=ref, reason=reason,
            created_at=_stamp(hours)))

    suppliers = {r["id"]: r for r in conn.execute("SELECT * FROM suppliers").fetchall()}
    suppliers = {k: dict(v) for k, v in suppliers.items()}
    products = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM products").fetchall()}
    projects = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM projects").fetchall()}

    # ---- seeded orders -----------------------------------------------------
    def make_order(po, req_id, project_id, supplier_id, product_id, qty, status, hours_ago,
                   approval_required=0, approved_by=None, notes=None, rfq_id=None, bid_id=None):
        offer = {k: v for k, v in OFFERS_INDEX[(supplier_id, product_id)].items() if k != "valid_until"}
        req = next((r for r in REQUIREMENTS if r["id"] == req_id), None)
        landed = engines.landed_cost(offer, suppliers[supplier_id], qty,
                                     required_by=req["required_by"] if req else None)
        created = engines.now_dt() - timedelta(hours=hours_ago)
        eta = (created + timedelta(days=landed["eta_days"])).date().isoformat()
        return insert(conn, "orders", dict(
            po_number=po, rfq_id=rfq_id, bid_id=bid_id, requirement_id=req_id, project_id=project_id,
            supplier_id=supplier_id, product_id=product_id, qty=qty, unit_price=offer["unit_price"],
            landed_cost=landed["total"], landed_breakdown=_j(landed), match_level="EXACT",
            status=status, approval_required=approval_required, approved_by=approved_by,
            created_at=created.isoformat(), eta=eta,
            received_at=(engines.now_dt() - timedelta(days=2)).isoformat() if status == "delivered" else None,
            notes=notes or ""))

    year = engines.now_dt().year
    o1 = make_order(f"PO-{year}-0101", 3, 2, 1, 1003, 150, "in_transit", 48, approved_by="policy: auto-approved")
    o2 = make_order(f"PO-{year}-0102", 2, 1, 4, 1002, 400, "in_transit", 24, approved_by="policy: auto-approved")
    o3 = make_order(f"PO-{year}-0103", 7, 1, 6, 1007, 20, "delivered", 24 * 5, approved_by="J. Powell")
    o4 = make_order(f"PO-{year}-0104", None, 4, 3, 1010, 4, "pending_approval", 3, approval_required=1,
                    notes="Urgent walkway starter bars — raised by replenishment agent")
    o5 = make_order(f"PO-{year}-0105", None, 2, 5, 1005, 20, "approved", 5, approved_by="J. Powell")

    # ---- seeded RFQ + bids (reverse auction in progress) ---------------------
    rfq_id = insert(conn, "rfqs", dict(
        code="RFQ-1001", requirement_id=6, project_id=4, product_id=1010, qty=6,
        target_delivery=_day(4), status="open", created_at=_stamp(5)))
    for supplier_id in (3, 1, 9):
        offer = OFFERS_INDEX[(supplier_id, 1010)]
        landed = engines.landed_cost(offer, suppliers[supplier_id], 6, required_by=_day(4))
        insert(conn, "bids", dict(
            rfq_id=rfq_id, supplier_id=supplier_id, offer_id=offer_ids[(supplier_id, 1010)], product_id=1010,
            unit_price=offer["unit_price"], qty=6, lead_time_days=offer["lead_time_days"],
            delivery_cost=offer["delivery_cost"], delivery_days=offer["delivery_days"],
            quality_score=offer["quality_score"], match_level="EXACT", landed_total=landed["total"],
            landed_breakdown=_j(landed), status="received", notes="Initial quotation",
            submitted_at=_stamp({"3": 4.6, "1": 3.8, "9": 2.4}[str(supplier_id)])))

    # ---- shipments -----------------------------------------------------------
    def make_shipment(tracking, order_id, supplier_id, project_id, carrier, mode, status, hours_ago,
                      progress, delay_reason=None, eta_offset=0):
        sup = suppliers[supplier_id]
        proj = projects[project_id]
        distance = round(haversine_km(sup["lat"], sup["lon"], proj["lat"], proj["lon"]), 1)
        order = conn.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        return insert(conn, "shipments", dict(
            tracking_no=tracking, order_id=order_id, supplier_id=supplier_id, project_id=project_id,
            carrier=carrier, mode=mode, origin=f"{sup['city']}", destination=proj["site_address"],
            status=status, distance_km=distance, weight_kg=round(order["qty"] * 12.0, 1),
            cost=round(order["landed_breakdown"] and json.loads(order["landed_breakdown"]).get("delivery", 0) or 0, 2),
            co2_kg=engines.estimate_co2(distance, mode), progress=progress,
            eta=_day(eta_offset), delay_reason=delay_reason,
            created_at=_stamp(hours_ago)))

    make_shipment("NW-88421", o1, 1, 2, "Northwind Fleet", "Van", "in_transit", 20, 0.62, eta_offset=0)
    make_shipment("PL-55210", o2, 4, 1, "PalletLine", "Pallet freight", "in_transit", 14, 0.38, eta_offset=1)
    make_shipment("VL-30217", o3, 6, 1, "Harbour Express", "Van", "delivered", 40, 1.0, eta_offset=-2)
    make_shipment("PL-55231", o5, 5, 2, "PalletLine", "Pallet freight", "delayed", 6, 0.55,
                  delay_reason="Vehicle breakdown — replacement van dispatched, +1 day", eta_offset=1)

    insert(conn, "approvals", dict(
        order_id=o4, reason="Order value £%s exceeds auto-approval limit £250; supplier risk 0.10 is within policy."
        % f"{json.loads(conn.execute('SELECT landed_breakdown FROM orders WHERE id=?', (o4,)).fetchone()[0])['total']:,.2f}",
        status="pending", requested_by="Procurement Agent", created_at=_stamp(3)))

    for row in ROBOTS:
        insert(conn, "robots", row)
    insert(conn, "robot_tasks", dict(robot_id=1, task="Moving steel beams to laydown area", project_id=1,
                                     priority="high", status="in_progress", created_at=_stamp(2)))
    insert(conn, "robot_tasks", dict(robot_id=6, task="Scheduled bearing replacement", project_id=None,
                                     priority="medium", status="in_progress", created_at=_stamp(6)))
    for row in DEVICES:
        insert(conn, "devices", row)
    for row in PROTOCOLS:
        insert(conn, "protocols", row)
    for row in POLICIES:
        insert(conn, "policies", row)
    for tech, cat, mat, ip_status, ref, notes in IP_REGISTRY:
        insert(conn, "ip_registry", dict(technology=tech, category=cat, maturity=mat, ip_status=ip_status,
                                         reference=ref, notes=notes))

    # ---- events, audit -------------------------------------------------------
    seeded_events = [
        ("InventoryLow", "inventory", inv_ids[1001], "warning", "Structural Steel I-Beam at Central Yard below reorder point (available 8 vs 12).", 26),
        ("PurchaseOrderApproved", "order", o3, "success", f"PO-{year}-0103 approved by J. Powell.", 24 * 5),
        ("ShipmentDelayed", "shipment", 4, "warning", "PL-55231 delayed — vehicle breakdown; replacement van dispatched.", 5),
        ("ShipmentDispatched", "shipment", 1, "info", "NW-88421 dispatched from Manchester for Salford roof.", 20),
        ("PurchaseOrderCreated", "order", o4, "warning", "PO for 4 t rebar raised by replenishment agent — awaiting approval.", 3),
        ("RFQOpened", "rfq", rfq_id, "info", "RFQ-1001 opened for 6 t rebar; 3 suppliers invited.", 5),
        ("BidReceived", "rfq", rfq_id, "info", "Budget Trade Direct submitted a bid at £590.00/t.", 2.4),
        ("RobotFaultDetected", "robot", 6, "warning", "Forge (RB-06) scheduled for bearing replacement; health 63%.", 6),
        ("SensorOffline", "device", 6, "warning", "Worksite Camera 3 offline for 2 h — last known on Salford roof.", 2),
        ("DeliveryCompleted", "shipment", 3, "success", "VL-30217 delivered — 20 boxes structural bolts.", 40),
        ("DemandForecastUpdated", "inventory", inv_ids[1009], "info", "Solar panel 7-day forecast: 70 units; stock 0.", 12),
    ]
    for etype, agg, agg_id, sev, msg, hours in seeded_events:
        insert(conn, "events", dict(type=etype, aggregate_type=agg, aggregate_id=agg_id, severity=sev,
                                    message=msg, payload="{}", created_at=_stamp(hours)))
    for actor, action, ent, eid, detail, hours in [
        ("system", "seed", "database", 0, "Demo dataset loaded.", 48),
        ("procurement_agent", "rfq.create", "rfq", rfq_id, "Created RFQ-1001 for requirement #6.", 5),
        ("finance", "order.approve", "order", o3, f"Approved PO-{year}-0103.", 24 * 5),
        ("replenishment_agent", "order.create", "order", o4, "Draft PO raised; routed to approval queue.", 3),
    ]:
        insert(conn, "audit_log", dict(actor=actor, action=action, entity_type=ent, entity_id=eid,
                                       detail=detail, created_at=_stamp(hours)))

    conn.commit()
    from . import seed_commerce
    seed_commerce.seed_commerce(conn)
    conn.commit()
    return True


# Lookup of offer dicts by (supplier_id, product_id) used during seeding orders.
OFFERS_INDEX = {(o["supplier_id"], o["product_id"]): o for o in OFFERS}
