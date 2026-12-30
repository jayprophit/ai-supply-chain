"""Seed data for all-commerce support: channels, marketplaces, food, digital,
labour/services, transport services, sales orders and worker bookings."""
from __future__ import annotations

import json
from datetime import timedelta

from . import engines
from .db import insert, q, q1


def _j(v):
    return json.dumps(v)


def _stamp(hours_ago):
    return (engines.now_dt() - timedelta(hours=hours_ago)).isoformat()


def _day(offset):
    return (engines.now_dt() + timedelta(days=offset)).date().isoformat()


def _supplier(sid, name, category, city, lat, lon, rating, on_time, quality, risk, preferred, lead, certs, sus, cap, since):
    return dict(id=sid, name=name, category=category, city=city, region="", country="UK", lat=lat, lon=lon,
                rating=rating, on_time_rate=on_time, quality_score=quality, risk_score=risk, preferred=preferred,
                banned=0, lead_time_days=lead, delivery=1, pickup=1, certifications=_j(certs), sustainability=sus,
                monthly_capacity_units=cap, contact=f"orders@{name.lower().replace(' ', '').replace('(', '').replace(')', '')[:18]}.example",
                since=since)


RETAIL_SUPPLIERS = [
    _supplier(11, "ToolMart Trade & Retail", "Retail, tools & workwear", "Manchester", 53.4705, -2.2390,
              4.4, 0.93, 0.90, 0.10, 1, 1, ["ISO 9001", "UKCA"], 0.50, 800, "2007"),
    _supplier(12, "FreshFarm Foods", "Food & catering supply", "Manchester", 53.4550, -2.2200,
              4.6, 0.94, 0.93, 0.10, 1, 1, ["BRCGS", "Cold Chain", "Food Hygiene"], 0.72, 1200, "2015"),
    _supplier(13, "DigiSupply Licences", "Digital software & learning", "Online", 51.5074, -0.1278,
              4.7, 0.99, 0.95, 0.06, 1, 0, ["ISO 27001"], 0.78, 9999, "2019"),
    _supplier(14, "SwiftCourier Network", "Courier & delivery services", "Manchester", 53.4750, -2.2450,
              4.5, 0.93, 0.90, 0.12, 1, 0, ["ISO 9001", "FORS"], 0.55, 400, "2013"),
    _supplier(15, "CraftTemp Labour Agency", "Labour & trades staffing", "Manchester", 53.4750, -2.2300,
              4.3, 0.90, 0.87, 0.16, 0, 1, ["REC", "CSCS Partner"], 0.50, 300, "2017"),
]

CONNECTOR_SUPPLIERS = [
    _supplier(21, "Amazon (FBA)", "Marketplace connector", "Online", 51.5074, -0.1278, 4.6, 0.96, 0.90, 0.06, 0, 1,
              ["Marketplace"], 0.42, 0, "1994"),
    _supplier(22, "Amazon Fresh", "Marketplace connector", "Online", 51.5074, -0.1278, 4.5, 0.94, 0.90, 0.08, 0, 0,
              ["Marketplace", "Cold Chain"], 0.45, 0, "2007"),
    _supplier(23, "eBay", "Marketplace connector", "Online", 51.5074, -0.1278, 4.4, 0.87, 0.84, 0.12, 0, 2,
              ["Marketplace"], 0.40, 0, "1995"),
    _supplier(24, "Etsy", "Marketplace connector", "Online", 51.5074, -0.1278, 4.7, 0.93, 0.90, 0.07, 0, 2,
              ["Marketplace"], 0.48, 0, "2005"),
]

RETAIL_SUPPLIERS += [
    _supplier(16, "PlantHire Direct", "Plant & tool hire", "Manchester", 53.4950, -2.2100,
              4.5, 0.92, 0.90, 0.12, 1, 1, ["CPA", "ISO 9001"], 0.50, 200, "2011"),
    _supplier(17, "RoastWorks Coffee Co", "Coffee & pantry subscription", "Manchester", 53.4700, -2.2500,
              4.7, 0.96, 0.94, 0.08, 1, 2, ["Fairtrade", "BRCGS"], 0.80, 500, "2018"),
]

COMMERCE_SUPPLIERS = RETAIL_SUPPLIERS + CONNECTOR_SUPPLIERS


def _product(pid, sku, name, category, unit, brand, spec, certs, description, commerce_type="materials",
             shelf_life_days=None, cold_chain=0, instant=0, service_skill=None, required_certs=None,
             marketplace_ok=0, sale_price=None):
    return dict(id=pid, sku=sku, name=name, category=category, unit=unit, brand=brand, spec=_j(spec),
                certifications=_j(certs), description=description, substitutes_for="[]",
                commerce_type=commerce_type, shelf_life_days=shelf_life_days, cold_chain=cold_chain,
                instant=instant, service_skill=service_skill, required_certs=_j(required_certs or []),
                marketplace_ok=marketplace_ok, sale_price=sale_price)


COMMERCE_PRODUCTS = [
    # ---------------- retail (local shop / online / marketplace) ----------------
    _product(2001, "PWR-DRILL-18V", "Cordless Drill 18V (2×4Ah)", "Power tools", "unit", "ToolMart",
             {"voltage": 18}, ["UKCA", "CE"], "Brushless 18V combi drill with two 4Ah batteries and charger.",
             commerce_type="retail", marketplace_ok=1, sale_price=149.99),
    _product(2002, "WRK-HIVIS-C2", "Hi-Vis Vest Class 2", "Workwear", "unit", "ToolMart",
             {"size": "L"}, ["EN ISO 20471"], "Class 2 high-visibility waistcoat, yellow.",
             commerce_type="retail", marketplace_ok=1, sale_price=12.50),
    _product(2003, "WRK-GLOVES-CUT", "Cut-Resistant Safety Gloves (L)", "Workwear", "pair", "ToolMart",
             {"level": "E"}, ["EN 388"], "Level E cut-resistant gloves, PU coated palm.",
             commerce_type="retail", marketplace_ok=1, sale_price=11.99),
    _product(2004, "PWR-BITS-20", "Hammer Drill Bit Set (20pc)", "Power tool accessories", "set", "ToolMart",
             {"pieces": 20}, ["CE"], "Tungsten carbide masonry bit set, 20 pieces.",
             commerce_type="retail", marketplace_ok=1, sale_price=24.99),
    _product(2021, "WRK-KNEES-PRO", "Ergonomic Knee Pads Pro", "Workwear", "pair", "KneelEasy",
             {"size": "universal"}, ["EN 14404"], "Gel knee pads — marketplace-only range, no local stock.",
             commerce_type="retail", marketplace_ok=1, sale_price=29.99),
    # ---------------- food (shelf life, cold chain) ----------------
    _product(2005, "FOD-PLATTER-12", "Fresh Sandwich Platter (12pc)", "Catering", "platter", "FreshFarm",
             {"serves": 12}, ["Food Hygiene"], "Assorted freshly made sandwiches — same-day chilled delivery.",
             commerce_type="food", shelf_life_days=1, cold_chain=1, marketplace_ok=1, sale_price=36.00),
    _product(2006, "FOD-COFFEE-1KG", "Arabica Coffee Beans 1kg", "Food", "bag", "FreshFarm",
             {"weight_g": 1000}, ["Fairtrade"], "Medium roast 100% Arabica beans.",
             commerce_type="food", shelf_life_days=120, marketplace_ok=1, sale_price=19.50),
    _product(2007, "FOD-MILK-12L", "Semi-Skimmed Milk 12×1L", "Food", "pack", "FreshFarm",
             {"volume_l": 12}, ["BRCGS"], "Fresh semi-skimmed milk, 12 one-litre cartons.",
             commerce_type="food", shelf_life_days=5, cold_chain=1, marketplace_ok=1, sale_price=15.99),
    _product(2008, "FOD-FRUIT-BOX", "Fresh Fruit Selection Box", "Food", "box", "FreshFarm",
             {"serves": 10}, ["Food Hygiene"], "Seasonal fruit selection — chilled, same-day.",
             commerce_type="food", shelf_life_days=3, cold_chain=1, marketplace_ok=1, sale_price=27.50),
    # ---------------- digital (instant fulfilment) ----------------
    _product(2009, "DIG-AUTOCAD-LT", "AutoCAD LT Annual Licence", "Software licence", "licence", "Autodesk",
             {"term_months": 12}, ["Vendor licence"], "Annual subscription licence — delivered electronically.",
             commerce_type="digital", instant=1, sale_price=229.00),
    _product(2010, "DIG-SAFETY-SEAT", "Site Safety Induction (e-learning seat)", "Digital learning", "seat", "SafeSite",
             {"duration_min": 45}, ["CPD"], "Online induction seat with certificate on completion.",
             commerce_type="digital", instant=1, sale_price=18.00),
    _product(2011, "DIG-CAD-HOUSING", "3D CAD Model Pack: Modular Housing", "Digital download", "download", "ModuForm",
             {"files": 24}, ["Royalty-free licence"], "24 editable CAD models and drawings — instant download.",
             commerce_type="digital", instant=1, marketplace_ok=1, sale_price=69.00),
    # ---------------- labour & services (workers pool) ----------------
    _product(2012, "LAB-GENERAL-DAY", "General Labourer — 8-hour day", "Labour & trades", "day", "CraftTemp",
             {}, ["Right to work"], "Site labourer for general duties — 8 hours on site.",
             commerce_type="labour", service_skill="general-labor", sale_price=195.00),
    _product(2013, "LAB-BRICKLAYER-DAY", "CSCS Bricklayer — day", "Labour & trades", "day", "CraftTemp",
             {}, ["CSCS"], "Qualified bricklayer with a CSCS card.",
             commerce_type="labour", service_skill="bricklayer", required_certs=["CSCS"], sale_price=295.00),
    _product(2014, "LAB-ELECTRICIAN-DAY", "Electrician (JIB Gold) — day", "Labour & trades", "day", "CraftTemp",
             {}, ["JIB"], "JIB Gold electrician for installation and testing.",
             commerce_type="labour", service_skill="electrician", required_certs=["JIB"], sale_price=385.00),
    _product(2015, "LAB-DRIVER-DAY", "Delivery Driver (van provided) — day", "Labour & trades", "day", "CraftTemp",
             {}, ["Driving Licence"], "Multi-drop delivery driver with a van.",
             commerce_type="labour", service_skill="driver", required_certs=["Driving Licence"], sale_price=220.00),
    _product(2016, "LAB-CHEF-DAY", "Event Chef — day", "Labour & catering", "day", "CraftTemp",
             {}, ["Food Hygiene"], "Event chef for catering and hospitality.",
             commerce_type="labour", service_skill="chef", required_certs=["Food Hygiene"], sale_price=320.00),
    _product(2017, "LAB-CLEANER-DAY", "Site Cleaner — day", "Labour & trades", "day", "CraftTemp",
             {}, ["COSHH"], "Site cleaning and welfare maintenance.",
             commerce_type="labour", service_skill="cleaner", sale_price=180.00),
    # ---------------- transport & delivery services ----------------
    _product(2018, "TRN-COURIER-SAME", "Same-Day Courier Van (per job)", "Transport & delivery", "job", "SwiftCourier",
             {"delivery_type": "same_day"}, ["FORS"], "Dedicated van for same-day collections and deliveries.",
             commerce_type="transport", sale_price=45.00),
    _product(2019, "TRN-PALLET-FRT", "Pallet Freight (per pallet)", "Transport & delivery", "job", "SwiftCourier",
             {"delivery_type": "pallet"}, ["FORS"], "Next-day pallet freight across the UK.",
             commerce_type="transport", sale_price=95.00),
    _product(2020, "TRN-COLD-CHAIN", "Cold-Chain Delivery (per job)", "Transport & delivery", "job", "SwiftCourier",
             {"delivery_type": "cold_chain"}, ["BRCGS"], "Temperature-controlled same-day delivery.",
             commerce_type="transport", sale_price=55.00),
    # ---------------- rental / hire (deposit + return date + late fee) ----------------
    _product(2022, "HIR-EXC-15", "Mini Excavator 1.5t — day hire", "Plant hire", "day", "PlantHire",
             {"hire_unit": "day", "deposit": 300, "late_fee_per_day": 60}, ["CPA", "CE"],
             "1.5 t mini excavator with operator handover — hire per day, delivered and collected.",
             commerce_type="rental", sale_price=185.00),
    _product(2023, "HIR-SCAF-6", "Scaffold Tower 6m — week hire", "Plant hire", "week", "PlantHire",
             {"hire_unit": "week", "deposit": 200, "late_fee_per_day": 40}, ["PASMA", "ISO 9001"],
             "6 m alloy scaffold tower — hire per week, delivery and collection included.",
             commerce_type="rental", sale_price=240.00),
    _product(2024, "HIR-LIFT-8", "Electric Scissor Lift 8m — week hire", "Plant hire", "week", "PlantHire",
             {"hire_unit": "week", "deposit": 400, "late_fee_per_day": 75}, ["CE", "IPAF"],
             "8 m electric scissor lift — indoor use, hire per week.",
             commerce_type="rental", sale_price=310.00),
    _product(2025, "HIR-MIX-130", "Concrete Mixer 130L — day hire", "Tool hire", "day", "PlantHire",
             {"hire_unit": "day", "deposit": 80, "late_fee_per_day": 12}, ["CE"],
             "130 litre electric concrete mixer — hire per day.",
             commerce_type="rental", sale_price=38.00),
    # ---------------- subscriptions (recurring deliveries) ----------------
    _product(2026, "SUB-MILK-12", "Daily Milk Round — 12×1L", "Subscription", "delivery", "FreshFarm",
             {"interval": "weekly", "min_term_weeks": 4}, ["BRCGS"],
             "Weekly chilled milk delivery for site canteens and offices.",
             commerce_type="subscription", shelf_life_days=5, cold_chain=1, sale_price=13.50),
    _product(2027, "SUB-COFFEE-1KG", "Coffee Subscription — 1kg RoastWorks", "Subscription", "delivery", "RoastWorks",
             {"interval": "monthly", "min_term_months": 3}, ["Fairtrade"],
             "Freshly roasted 1 kg bean subscription delivered monthly.",
             commerce_type="subscription", shelf_life_days=90, sale_price=22.00),
    _product(2028, "SUB-PPE-BOX", "PPE Box Subscription — monthly", "Subscription", "delivery", "ToolMart",
             {"interval": "monthly"}, ["EN 388", "EN ISO 20471"],
             "Monthly replenishment box of gloves, hi-vis and safety glasses.",
             commerce_type="subscription", sale_price=34.00),
]


def _offer(supplier_id, product_id, unit_price, stock_qty, lead_time_days, delivery_cost, delivery_days,
           quality_score, cold_chain=0, tax_rate=0.2, discount_pct=0.0, discount_min_qty=0.0):
    return dict(supplier_id=supplier_id, product_id=product_id, unit_price=unit_price, currency="GBP",
                stock_qty=stock_qty, min_order_qty=1, lead_time_days=lead_time_days, delivery_cost=delivery_cost,
                delivery_days=delivery_days, tax_rate=tax_rate, duty_rate=0.0, insurance_rate=0.004,
                handling_fee=0.0, discount_pct=discount_pct, discount_min_qty=discount_min_qty, quality_score=quality_score,
                delivery_available=1, cold_chain=cold_chain, valid_until=_day(120))


COMMERCE_OFFERS = [
    # ToolMart Trade & Retail (local shop / trade counter)
    _offer(11, 2001, 119.00, 40, 1, 5.0, 1, 0.90),
    _offer(11, 2002, 8.50, 300, 1, 3.0, 1, 0.88, discount_pct=0.08, discount_min_qty=40),
    _offer(11, 2003, 6.90, 250, 1, 3.0, 1, 0.89),
    _offer(11, 2004, 18.00, 120, 1, 4.0, 1, 0.87),
    _offer(11, 2007, 10.40, 80, 2, 5.0, 1, 0.85, cold_chain=0),   # excluded: cold-chain required
    # FreshFarm Foods (cold chain capable)
    _offer(12, 2005, 24.00, 60, 0, 6.0, 0, 0.92, cold_chain=1),
    _offer(12, 2006, 14.50, 600, 1, 5.0, 1, 0.93),
    _offer(12, 2007, 11.20, 90, 0, 6.0, 0, 0.92, cold_chain=1),
    _offer(12, 2008, 18.00, 45, 0, 6.0, 0, 0.90, cold_chain=1),
    # DigiSupply Licences (digital, instant)
    _offer(13, 2009, 185.00, 9999, 0, 0.0, 0, 0.95),
    _offer(13, 2010, 12.00, 9999, 0, 0.0, 0, 0.94),
    _offer(13, 2011, 49.00, 9999, 0, 0.0, 0, 0.93),
    # PlantHire Direct (rental fleet — stock_qty is machine count, not hire periods)
    _offer(16, 2022, 150.00, 3, 1, 45.0, 0, 0.90),
    _offer(16, 2023, 190.00, 6, 1, 35.0, 0, 0.90),
    _offer(16, 2024, 260.00, 2, 2, 55.0, 0, 0.92),
    _offer(16, 2025, 28.00, 8, 1, 20.0, 0, 0.88),
    _offer(11, 2025, 32.00, 4, 1, 15.0, 0, 0.86),
    # Subscriptions (per delivery)
    _offer(12, 2026, 9.50, 9999, 2, 0.0, 0, 0.93, cold_chain=1),
    _offer(17, 2027, 15.50, 9999, 3, 0.0, 0, 0.94),
    _offer(11, 2028, 24.00, 9999, 2, 0.0, 0, 0.90),
]

_COMMERCE_WAREHOUSE = {"warehouse": "Shop Stockroom — Central Yard", "lat": 53.4808, "lon": -2.2426}
COMMERCE_INVENTORY = [
    dict(product_id=2001, warehouse=_COMMERCE_WAREHOUSE["warehouse"], lat=53.4808, lon=-2.2426, on_hand=6, reserved=0,
         reorder_point=4, safety_stock=2, max_stock=30, unit_cost=92.0, avg_daily_usage=0.5, lead_time_days=1),
    dict(product_id=2002, warehouse=_COMMERCE_WAREHOUSE["warehouse"], lat=53.4808, lon=-2.2426, on_hand=40, reserved=4,
         reorder_point=20, safety_stock=10, max_stock=150, unit_cost=5.8, avg_daily_usage=4, lead_time_days=1),
    dict(product_id=2003, warehouse=_COMMERCE_WAREHOUSE["warehouse"], lat=53.4808, lon=-2.2426, on_hand=18, reserved=2,
         reorder_point=15, safety_stock=8, max_stock=80, unit_cost=4.6, avg_daily_usage=2, lead_time_days=1),
    # surplus stock held above maximum — feeds recommerce proposals
    dict(product_id=1004, warehouse="Bolton Site Store", lat=53.5780, lon=-2.4210, on_hand=260, reserved=0,
         reorder_point=20, safety_stock=10, max_stock=120, unit_cost=13.5, avg_daily_usage=1.0, lead_time_days=3),
    dict(product_id=2004, warehouse="Returns Bay — Central Yard", lat=53.4808, lon=-2.2426, on_hand=24, reserved=0,
         reorder_point=4, safety_stock=2, max_stock=8, unit_cost=12.5, avg_daily_usage=0.8, lead_time_days=1),
]

CHANNELS = [
    dict(id=1, code="local_shop", name="Local shop / POS", kind="pos_local", fee_pct=0.0,
         description="Walk-in counter sales — fulfil from the shelf, click & collect or order in.", enabled=1),
    dict(id=2, code="online_store", name="Online store", kind="online", fee_pct=0.029,
         description="Own website — sells with payment fee 2.9%; ship, dropship or digital.", enabled=1),
    dict(id=3, code="amazon_fba", name="Amazon (FBA)", kind="marketplace", fee_pct=0.15,
         description="Marketplace listing fulfilled from Amazon's network; 15% referral fee.", enabled=1),
    dict(id=4, code="amazon_sfp", name="Amazon (seller fulfilled)", kind="marketplace", fee_pct=0.15,
         description="Marketplace listing shipped by us, dropshipped or fulfilled by a 3PL.", enabled=1),
    dict(id=5, code="ebay", name="eBay", kind="marketplace", fee_pct=0.13,
         description="Marketplace listing — 13% final value fee.", enabled=1),
    dict(id=6, code="etsy", name="Etsy", kind="marketplace", fee_pct=0.065,
         description="Handmade / digital downloads ; 6.5% transaction fee.", enabled=1),
    dict(id=7, code="wholesale", name="Wholesale / B2B", kind="wholesale", fee_pct=0.0,
         description="Trade accounts, bulk orders and pallet volumes.", enabled=1),
    dict(id=8, code="trade_counter", name="Trade counter", kind="trade_counter", fee_pct=0.0,
         description="Over-the-counter trade sales collected on site.", enabled=1),
    dict(id=9, code="phone", name="Phone / account order", kind="phone", fee_pct=0.0,
         description="Telephone and account-managed orders.", enabled=1),
    dict(id=10, code="food_app", name="Food delivery app", kind="marketplace", fee_pct=0.25,
         description="Food delivery marketplace — 25% commission, same-day cold chain.", enabled=1),
    dict(id=11, code="hire_desk", name="Hire desk", kind="trade_counter", fee_pct=0.0,
         description="Plant and tool hire counter — deposits, return dates and late fees tracked.", enabled=1),
    dict(id=12, code="subscription_store", name="Subscription store", kind="online", fee_pct=0.029,
         description="Recurring deliveries — milk round, coffee and PPE boxes.", enabled=1),
]


def _mp(mid, marketplace, seller, product_id, title, price, shipping, days, stock, rating, reviews, fast=0, cold=0):
    return dict(id=mid, marketplace=marketplace, seller=seller, product_id=product_id, title=title, price=price,
                shipping_cost=shipping, delivery_days=days, stock_qty=stock, rating=rating, reviews=reviews,
                fast=fast, cold_chain=cold, active=1)


MP_OFFERS = [
    _mp(1, "Amazon (FBA)", "Amazon", 2001, "Cordless Drill 18V with 2 batteries", 109.00, 0.0, 1, 50, 4.6, 2841, fast=1),
    _mp(2, "eBay", "ToolDeals UK", 2001, "18V Combi Drill + 2×4Ah", 98.50, 4.99, 3, 30, 4.4, 612),
    _mp(3, "Amazon (FBA)", "Amazon", 2002, "Hi-Vis Vest Class 2 (L)", 8.99, 0.0, 1, 120, 4.5, 1120, fast=1),
    _mp(4, "eBay", "SafetyFirst", 2003, "Cut-Resistant Gloves L", 6.20, 2.50, 2, 200, 4.3, 430),
    _mp(5, "Amazon (FBA)", "Amazon", 2004, "Hammer Drill Bit Set 20pc", 16.75, 0.0, 1, 80, 4.7, 944, fast=1),
    _mp(6, "Amazon Fresh", "FreshDirect", 2005, "Fresh Sandwich Platter 12pc", 26.50, 3.99, 0, 25, 4.4, 318, fast=1, cold=1),
    _mp(7, "eBay", "LocalCatering", 2005, "Party Sandwich Platter", 22.00, 6.00, 3, 10, 4.2, 41, cold=0),
    _mp(8, "Amazon Fresh", "FreshDirect", 2006, "Arabica Coffee Beans 1kg", 13.80, 0.0, 1, 150, 4.6, 780, fast=1),
    _mp(9, "Amazon Fresh", "FreshDirect", 2007, "Semi-Skimmed Milk 12×1L", 11.80, 3.99, 1, 80, 4.5, 455, fast=1, cold=1),
    _mp(10, "Amazon Fresh", "FreshDirect", 2008, "Fresh Fruit Box", 19.50, 3.99, 1, 40, 4.4, 210, fast=1, cold=1),
    _mp(11, "Etsy", "ModuForm Studio", 2011, "Modular Housing CAD Pack (24 files)", 39.00, 0.0, 0, 999, 4.8, 164, fast=1),
    _mp(12, "Amazon (FBA)", "KneelEasy", 2021, "Ergonomic Knee Pads Pro", 21.50, 0.0, 1, 100, 4.5, 523, fast=1),
    _mp(13, "eBay", "WorkGear Outlet", 2021, "Gel Knee Pads — Universal", 17.99, 3.00, 3, 60, 4.2, 98),
]


def _worker(wid, name, trade, skills, certs, day_rate, rating, on_time, city, lat, lon, available, radius, jobs, notes=""):
    return dict(id=wid, name=name, trade=trade, skills=_j(skills), certifications=_j(certs), day_rate=day_rate,
                rating=rating, on_time_rate=on_time, city=city, lat=lat, lon=lon, available=available,
                radius_km=radius, completed_jobs=jobs, notes=notes)


WORKERS = [
    _worker(1, "Marcus Reid", "General labourer", ["general-labor", "cleaner"], ["CSCS", "PPE Awareness"], 135, 4.6, 0.94,
            "Manchester", 53.4780, -2.2400, 1, 40, 148, "Site labouring, lifting and welfare duties."),
    _worker(2, "Aisha Khan", "Bricklayer", ["bricklayer"], ["CSCS", "NVQ Level 2"], 210, 4.8, 0.96,
            "Manchester", 53.4660, -2.2300, 1, 50, 212, "Block and beam, facing brickwork."),
    _worker(3, "Tom Okafor", "Electrician", ["electrician"], ["JIB", "18th Edition", "ECS"], 285, 4.7, 0.95,
            "Salford", 53.4880, -2.2900, 1, 45, 176, "Commercial and domestic installation and testing."),
    _worker(4, "Elena Costa", "Delivery driver", ["driver", "general-labor"], ["Driving Licence", "FORS Van"], 150, 4.5, 0.93,
            "Manchester", 53.4720, -2.2500, 1, 35, 96, "Multi-drop van driver, own vehicle optional."),
    _worker(5, "Priya Shah", "Event chef", ["chef"], ["Food Hygiene", "Allergen Awareness"], 240, 4.9, 0.97,
            "Manchester", 53.4600, -2.2600, 1, 30, 88, "Corporate and event catering."),
    _worker(6, "Danny Lowe", "Site cleaner", ["cleaner"], ["CSCS", "COSHH"], 125, 4.2, 0.90,
            "Stockport", 53.4106, -2.1575, 0, 30, 57, "Booked on Riverside Block A this week."),
    _worker(7, "Sofia Berg", "Bricklayer", ["bricklayer", "general-labor"], ["CSCS", "First Aid"], 205, 4.5, 0.92,
            "Bolton", 53.5780, -2.4210, 1, 45, 64, "Restoration and new-build brickwork."),
    _worker(8, "Raj Patel", "Electrician", ["electrician"], ["ECS", "17th Edition"], 265, 4.4, 0.91,
            "Leeds", 53.7997, -1.5492, 1, 40, 120, "Lighting and power installation."),
]


def _ds(did, name, service_type, carrier, base_cost, per_km, speed_days, co2_per_km, capacity_kg, cold_chain, notes):
    return dict(id=did, name=name, service_type=service_type, carrier=carrier, base_cost=base_cost, per_km=per_km,
                speed_days=speed_days, co2_per_km=co2_per_km, capacity_kg=capacity_kg, cold_chain=cold_chain,
                available=1, notes=notes)


DELIVERY_SERVICES = [
    _ds(1, "Parcel courier (next day)", "parcel", "SwiftCourier", 3.50, 0.05, 1, 0.25, 25, 0, "Next-day parcel, tracked."),
    _ds(2, "Same-day courier van", "same_day", "UrgentVan", 12.00, 1.10, 0, 0.55, 500, 0, "Dedicated van within 4 hours."),
    _ds(3, "Pallet freight (next day)", "pallet", "PalletLine", 35.00, 0.85, 1, 0.95, 1200, 0, "Palletised distribution."),
    _ds(4, "Artic freight (2–3 days)", "freight", "Meridian Freight", 110.00, 1.20, 3, 1.20, 24000, 0, "Full and part loads."),
    _ds(5, "Cold-chain van (same day)", "cold_chain", "FreshFleet", 14.00, 1.20, 0, 0.60, 400, 1, "Temperature-controlled 0–5 °C."),
    _ds(6, "Food courier (45 min)", "food", "QuickBite Riders", 4.50, 0.90, 0, 0.35, 15, 1, "Insulated bag courier for hot and chilled food."),
    _ds(7, "Digital delivery", "digital", "DigiSupply", 0.00, 0.00, 0, 0.00, 0, 0, "Instant licence or download delivery."),
    _ds(8, "Labour visit / mobile service", "labour_visit", "CraftTemp Mobile", 8.00, 0.45, 1, 0.35, 0, 0, "Worker travel to site."),
]


# 30-day % price change, 90-day % change, 30-day forecast %, volatility, confidence, liquidity, note
MARKET_SIGNALS = [
    # construction materials
    (1001, 6.5, 12.8, 4.2, 0.12, 0.82, "medium", "Section prices rising on mill increases."),
    (1011, 6.8, 13.1, 4.4, 0.12, 0.80, "medium", "Heavier sections tracking the same mill increases."),
    (1010, 5.9, 11.4, 3.8, 0.11, 0.80, "medium", "Reinforcement prices firm on scrap costs."),
    (1013, 6.1, 11.7, 3.9, 0.11, 0.80, "medium", "Reinforcement prices firm on scrap costs."),
    (1002, -1.2, -2.6, -0.8, 0.06, 0.78, "high", "Cement broadly flat — slower seasonal demand."),
    (1015, -1.0, -2.2, -0.6, 0.06, 0.78, "high", "Cement broadly flat — slower seasonal demand."),
    (1003, 1.8, 4.1, 1.2, 0.09, 0.72, "high", "Timber edging higher after import cost rises."),
    (1014, 2.1, 4.6, 1.4, 0.09, 0.72, "high", "Graded timber edging higher."),
    (1004, -3.2, -5.5, -2.4, 0.07, 0.70, "high", "Panel prices easing as capacity returns."),
    (1005, 4.6, 9.8, 3.1, 0.20, 0.76, "medium", "Copper price swings are driving cable volatility."),
    (1006, -1.4, -3.1, -0.8, 0.05, 0.70, "high", "LED pricing continuing gradual deflation."),
    (1016, -1.2, -2.9, -0.7, 0.05, 0.70, "high", "LED pricing continuing gradual deflation."),
    (1007, 0.6, 1.2, 0.4, 0.04, 0.80, "high", "Fixings stable."),
    (1008, -0.8, -1.5, -0.5, 0.05, 0.74, "high", "Plumbing plastics softening."),
    (1009, -5.5, -11.2, -3.6, 0.17, 0.74, "medium", "Solar module oversupply — prices falling."),
    # retail
    (2001, -2.1, -4.8, -1.3, 0.09, 0.72, "high", "Power tools discounted ahead of new models."),
    (2002, 0.4, 0.9, 0.2, 0.03, 0.80, "high", "Workwear prices stable."),
    (2003, -0.5, -1.1, -0.3, 0.04, 0.76, "high", "PPE stable to slightly softer."),
    (2004, -1.0, -2.2, -0.6, 0.06, 0.72, "high", "Accessories easing."),
    (2021, -1.6, -3.4, -0.9, 0.08, 0.70, "medium", "Marketplace competition pushing knee-pad prices down."),
    # food
    (2005, 1.4, 3.0, 1.0, 0.08, 0.66, "medium", "Catering input costs creeping up."),
    (2006, 5.8, 12.4, 4.1, 0.19, 0.78, "medium", "Coffee futures spiking on poor harvests."),
    (2007, 2.4, 5.6, 1.7, 0.07, 0.72, "high", "Dairy prices rising seasonally."),
    (2008, 1.6, 3.8, 1.1, 0.09, 0.66, "medium", "Seasonal fruit costs rising."),
    # digital
    (2009, 0.0, 0.0, 0.0, 0.01, 0.92, "high", "Vendor list price fixed for the year."),
    (2010, 0.0, 0.0, 0.0, 0.01, 0.92, "high", "Fixed list price."),
    (2011, -2.5, -5.0, -1.5, 0.06, 0.68, "medium", "More sellers listing comparable CAD packs."),
    # labour & trades (day rates)
    (2012, 2.2, 4.8, 1.6, 0.05, 0.74, "medium", "Labour rates rising with site demand."),
    (2013, 3.2, 7.4, 2.2, 0.06, 0.76, "medium", "Bricklayer day rates climbing."),
    (2014, 2.8, 6.1, 1.9, 0.06, 0.74, "medium", "Electrician rates firm."),
    (2015, 1.4, 3.2, 0.9, 0.05, 0.72, "medium", "Driver pay tracking fuel and demand."),
    (2016, 1.0, 2.4, 0.7, 0.05, 0.70, "medium", "Chef day rates steady."),
    (2017, 0.8, 1.9, 0.5, 0.04, 0.72, "medium", "Cleaning rates steady."),
    # transport & delivery services
    (2018, 2.0, 4.4, 1.4, 0.07, 0.70, "medium", "Fuel costs lifting courier rates."),
    (2019, 1.5, 3.6, 1.0, 0.06, 0.70, "medium", "Pallet capacity tightening."),
    (2020, 3.6, 7.8, 2.4, 0.08, 0.72, "medium", "Fuel and refrigeration costs climbing."),
    # rental / hire rates
    (2022, 4.4, 9.2, 2.8, 0.07, 0.72, "medium", "Plant hire rates rising on strong site demand."),
    (2023, 2.0, 4.4, 1.2, 0.05, 0.72, "medium", "Access hire rates firm."),
    (2024, 3.1, 6.8, 1.9, 0.06, 0.72, "medium", "Powered access rates climbing."),
    (2025, 1.2, 2.8, 0.7, 0.04, 0.74, "high", "Small tool hire rates steady."),
    # subscriptions
    (2026, 2.4, 5.0, 1.5, 0.05, 0.72, "high", "Dairy subscription prices rising seasonally."),
    (2027, 5.8, 12.0, 3.9, 0.16, 0.78, "medium", "Coffee futures lifting subscription prices."),
    (2028, -1.0, -1.8, -0.5, 0.04, 0.76, "high", "PPE box pricing slightly softer."),
]


def _contract(cid, code, title, supplier_id, product_id, unit_price, committed, called_off, start_offset, end_offset,
              delivery_included, notes):
    return dict(id=cid, code=code, title=title, supplier_id=supplier_id, product_id=product_id,
                unit_price=unit_price, committed_qty=committed, called_off_qty=called_off,
                start_date=_day(start_offset), end_date=_day(end_offset), status="active",
                delivery_included=delivery_included, notes=notes, created_at=_stamp(24 * 30))


CONTRACTS = [
    _contract(1, "CT-{year}-0001", "Structural steel framework 2027", 3, 1001, 842.80, 120, 110, -60, 90, 1,
              "2% below list for 120 t committed volume; delivery included to Greater Manchester sites."),
    _contract(2, "CT-{year}-0002", "Arabica coffee supply agreement", 12, 2006, 13.80, 240, 60, -20, 60, 1,
              "Fixed bag price for 240 bags over the year; next-day delivery included."),
    _contract(3, "CT-{year}-0003", "Plant hire rate card 2027", 16, 2022, 142.00, 60, 18, -10, 120, 1,
              "Discounted day rate for 60 committed hire days, delivery and collection included."),
]


def seed_commerce(conn):
    for row in COMMERCE_SUPPLIERS:
        insert(conn, "suppliers", row)
    for row in COMMERCE_PRODUCTS:
        insert(conn, "products", row)
    for o in COMMERCE_OFFERS:
        insert(conn, "offers", o)
    for inv in COMMERCE_INVENTORY:
        insert(conn, "inventory", dict(inv, updated_at=_stamp(0.5)))
    for row in CHANNELS:
        insert(conn, "channels", row)
    for row in MP_OFFERS:
        insert(conn, "marketplace_offers", row)
    for row in WORKERS:
        insert(conn, "workers", row)
    for row in DELIVERY_SERVICES:
        insert(conn, "delivery_services", row)
    for c in CONTRACTS:
        yc = dict(c)
        yc["code"] = yc["code"].format(year=engines.now_dt().year)
        insert(conn, "contracts", yc)
    for pid, c30, c90, f30, vol, conf, liq, note in MARKET_SIGNALS:
        insert(conn, "market_signals", dict(product_id=pid, price_index=round(100 * (1 + c30 / 100.0), 2),
                                            change_30d=c30, change_90d=c90, forecast_30d=f30, volatility=vol,
                                            confidence=conf, liquidity=liq, note=note))

    year = engines.now_dt().year
    # ---- seeded sales order 1: food account, awaiting fulfilment --------------
    so1_items = [
        (2005, 2, 36.00), (2006, 3, 19.50), (2007, 2, 15.99),
    ]
    sub1 = round(sum(q_ * p_ for _, q_, p_ in so1_items), 2)
    fee1 = round(sub1 * 0.25, 2)
    so1 = insert(conn, "sales_orders", dict(
        code=f"SO-{year}-0001", channel_id=10, customer_name="Riverside Site Canteen", customer_type="business",
        status="sourcing", priority="high", subtotal=sub1, channel_fee=fee1, total_cost=0.0,
        margin=round(sub1 - fee1, 2), note="Lunch service for the Phase 2 site team — deliver chilled by 11:30.",
        plan="{}", created_at=_stamp(2), fulfilled_at=None))
    for pid, qty, price in so1_items:
        insert(conn, "sales_order_items", dict(
            sales_order_id=so1, product_id=pid, qty=qty, unit_price=price, status="sourcing",
            option_source=None, option_title=None, cost=None, option="{}", ref=None, created_at=_stamp(2)))

    # ---- seeded sales order 2: online store, already fulfilled ----------------
    so2_items = [
        dict(product_id=2001, qty=1, unit_price=149.99, status="fulfilled", option_source="marketplace",
             option_title="Buy from Amazon (FBA) — Amazon", cost=109.00,
             option=_j({"source": "marketplace", "title": "Buy from Amazon (FBA) — Amazon", "total_cost": 109.0, "eta_days": 1,
                        "badges": ["Marketplace", "Fast"]}),
             ref="Marketplace order Amazon (FBA)"),
        dict(product_id=2002, qty=2, unit_price=12.50, status="scheduled", option_source="stock",
             option_title="Ship from Shop Stockroom — Central Yard", cost=22.90,
             option=_j({"source": "stock", "title": "Ship from Shop Stockroom — Central Yard", "total_cost": 22.9, "eta_days": 1,
                        "badges": ["In stock", "Parcel courier (next day)"]}),
             ref="SO-0002 courier"),
    ]
    sub2 = round(sum(i["qty"] * i["unit_price"] for i in so2_items), 2)
    fee2 = round(sub2 * 0.029, 2)
    total_cost2 = round(sum(i["cost"] for i in so2_items), 2)
    so2 = insert(conn, "sales_orders", dict(
        code=f"SO-{year}-0002", channel_id=2, customer_name="H. Bennett", customer_type="consumer",
        status="fulfilled", priority="medium", subtotal=sub2, channel_fee=fee2, total_cost=total_cost2,
        margin=round(sub2 - fee2 - total_cost2, 2), note="Online order — mixed fulfilment (marketplace + stock).",
        plan=_j({"mixed": True}), created_at=_stamp(34), fulfilled_at=_stamp(20)))
    for it in so2_items:
        insert(conn, "sales_order_items", dict(sales_order_id=so2, created_at=_stamp(34), **it))

    # ---- seeded labour booking for the unavailable worker ---------------------
    insert(conn, "labour_bookings", dict(
        worker_id=6, sales_order_id=None, task="Site clean — Riverside Block A", booking_date=_day(1), days=2,
        day_rate=125, total=250, status="confirmed", created_at=_stamp(5)))

    # ---- seeded rental agreement + subscription --------------------------------
    ra_code = f"RA-{year}-0001"
    ra_id = insert(conn, "rental_agreements", dict(
        code=ra_code, sales_order_id=None, product_id=2022, supplier_id=16, customer_name="Riverside Contracting Ltd",
        qty=3, rate_unit="day", rate=185.00, deposit=300.0, start_date=_day(0), return_date=_day(2),
        status="active", late_fee=0.0, created_at=_stamp(6), returned_at=None))
    sub_code = f"SUB-{year}-0001"
    sub_id = insert(conn, "subscriptions", dict(
        code=sub_code, sales_order_id=None, customer_name="H. Bennett", product_id=2027, supplier_id=17,
        qty=1, unit_price=22.00, interval="monthly", next_delivery=_day(12), status="active",
        deliveries=2, created_at=_stamp(24 * 20)))

    # ---- price history snapshots (30 days ago) — baseline for price alerts ----------
    for o in q(conn, "SELECT * FROM offers ORDER BY id"):
        factor = 1.0 + (((int(o["product_id"]) * 37 + int(o["supplier_id"]) * 11) % 13) - 6) / 100.0
        insert(conn, "price_history", dict(product_id=o["product_id"], supplier_id=o["supplier_id"], source="offer",
                                           unit_price=round(float(o["unit_price"]) / factor, 2), currency="GBP",
                                           data_class="synthetic_seed",
                                           note="SYNTHETIC seeded snapshot — NOT observed market data; for demo of price alerts only.",
                                           recorded_at=_stamp(24 * 30)))
    insert(conn, "price_alerts", dict(product_id=1001, kind="price_rise", severity="warning",
                                      title="Market trend: Structural Steel I-Beam 203×133×25 +6.5% (30d)",
                                      message="Steel I-beam market index moved +6.5% over 30 days (forecast +4.2%). Source: market_signals (modelled).",
                                      change_pct=6.5, old_price=100.0, new_price=106.5, source="market_signals", status="open",
                                      created_at=_stamp(5)))
    insert(conn, "price_alerts", dict(product_id=1006, kind="offer_expiring", severity="warning",
                                      title="Offer expiring: VoltLine Electrical — LED Site Floodlight 100W",
                                      message="VoltLine Electrical's offer for LED Site Floodlight 100W expires in 10 days. Source: offer validity date.",
                                      change_pct=0, old_price=None, new_price=79.0, source="offer_feed", status="open",
                                      created_at=_stamp(3)))
    # ---- ecosystem registry (verified against GitHub metadata 2026-12-30) ----------
    for code, name, role, repo_url, verified, lang, lic, branch, pushed, caps, notes in [
        ("agent_bridge", "Agent Bridge", "Governed operational execution", "https://github.com/jayprophit/Agent-Bridge", 1, "Python", "AGPL-3.0-only", "main", "2026-12-30T04:40:00Z",
         ["agent_bridge.execute_task"], "Repository metadata verified via GitHub API; no live endpoint configured — adapter contract only."),
        ("agent_bridge_comm", "Agent Bridge Comm", "Communication, events and acknowledgements", "https://github.com/jayprophit/agent-bridge-comm", 1, "Python", "AGPL-3.0-only", "main", "2026-12-30T05:41:15Z",
         ["agent_bridge_comm.publish_event"], "Owner-attended comms queue; repository verified; NOT written to by this deployment."),
        ("genesis", "Genesis", "Forecasting, reasoning and intelligent recommendations", "https://github.com/jayprophit/Genesis", 1, "Python", "AGPL-3.0-only", "main", "2026-12-30T05:42:35Z",
         ["genesis.demand_forecast", "genesis.supplier_compare", "genesis.risk_assessment"], "Repository metadata verified; reasoning calls use local deterministic fallbacks until an endpoint is configured."),
        ("hive_mind", "Hive Mind", "Collaborative research and supply chain optimisation", "https://github.com/jayprophit/Hive-Mind", 0, None, None, None, None, [], "Repository not verified; adapter contract defined."),
        ("aetherius_one", "Aetherius ONE", "Engineering and product development", "https://github.com/jayprophit/Aetherius-ONE", 0, None, None, None, None, [], "Repository not verified; adapter contract defined."),
        ("aetherius_os", "Aetherius OS", "Native application and shared platform services", "https://github.com/jayprophit/Aetherius-OS", 0, None, None, None, None, [], "Repository not verified; adapter contract defined."),
        ("ergynth", "Ergynth", "Autonomous business and operational management", "https://github.com/jayprophit/Ergynth", 0, None, None, None, None, [], "Repository not verified; adapter contract defined."),
        ("financial_ai", "Financial AI System", "Costs, accounting, financial analysis and budgets", "https://github.com/jayprophit/Financial-AI-System", 0, None, None, None, None,
         ["financial.cost_analysis"], "Repository not verified; local deterministic spend analysis fallback."),
        ("passive_incomes", "Passive Incomes", "Commercial opportunities, products and recommerce", "https://github.com/jayprophit/Passive-Incomes", 0, None, None, None, None,
         ["passive_incomes.recommerce_opportunity"], "Repository not verified; local surplus/recommerce fallback."),
        ("blockchain_3d", "3D Blockchain", "Product provenance, attestations and custody records", "https://github.com/jayprophit/3D-Blockchain", 0, None, None, None, None,
         ["blockchain.anchor_attestation"], "Repository not verified; no on-chain writes; never place personal data on immutable ledgers."),
        ("mat", "MAT", "Material properties, alternatives and sustainable material selection", "https://github.com/jayprophit/MAT", 0, None, None, None, None,
         ["mat.material_lookup"], "Repository not verified; local product spec/certification catalogue fallback."),
    ]:
        insert(conn, "ecosystem_systems", dict(code=code, name=name, role=role, repo_url=repo_url, repo_verified=verified,
                                                language=lang, license=lic, default_branch=branch, last_pushed=pushed,
                                                integration_mode="adapter_defined", connected=0, capabilities=_j(caps),
                                                contract_version="ascm-federation/1.0", notes=notes))

    # ---- jurisdictions (demonstration profiles — versioned, not legal advice) ----
    for code, name, cr, wd, frd, opened, com_stat, src, eff in [
        ("UK", "United Kingdom", 30, 0, 30, 1, 0, "Consumer Rights Act 2015 (30-day short-term right to reject faulty goods); no general change-of-mind right", "2015-10-01"),
        ("EU", "European Union", 24, 14, 30, 1, 1, "Consumer Rights Directive 2011/83/EU (14-day withdrawal) + Sale of Goods Directive (EU) 2019/771", "2022-01-01"),
        ("US-CA", "United States — California", 30, 0, 30, 1, 0, "California Civil Code implied warranty provisions; no general change-of-mind right", "2024-01-01"),
    ]:
        insert(conn, "jurisdictions", dict(code=code, name=name, consumer_rights_days=cr, withdrawal_days=wd, faulty_refund_days=frd,
                                           statutory_floor=1.0, opened_return_allowed=opened, change_of_mind_statutory=com_stat,
                                           source=src, effective_date=eff, version="1.0"))
    for pid, prof, sl, bb, wm, slm, stor, tmin, tmax, haz, rec, rep, eol in [
        (2005, "food_chilled", 1, 0, 0, 0, "Chilled 0–5 °C", 0, 5, None, 0, 0, "Compost / anaerobic digestion after safety check"),
        (2006, "food_ambient", 120, 90, 0, 0, "Cool dry", None, None, None, 1, 0, "Recycle packaging; compost grounds"),
        (2007, "food_chilled", 5, 3, 0, 0, "Chilled 0–5 °C", 0, 5, None, 0, 0, "Return to supplier for safe disposal"),
        (2008, "food_chilled", 3, 0, 0, 0, "Chilled 0–5 °C", 0, 5, None, 0, 0, "Compost after safety check"),
        (1002, "construction_cement", 90, 0, 12, 24, "Dry, sealed, off ground", 5, 30, None, 0, 0, "Use within shelf life; hardened waste to licensed recycler"),
        (2001, "electronics_power_tool", None, None, 24, 60, "Dry", None, None, "Li-ion battery (UN3481)", 1, 1, "Battery take-back; refurbishment/resale"),
        (2022, "machinery_plant", None, None, 12, 120, "Outdoor (returned clean)", -5, 40, None, 1, 1, "Refurbish/re-rent; scrap steel recycle"),
        (2009, "digital_licence", None, None, 12, 12, "Digital", None, None, None, 0, 0, "Licence expiry; no physical disposal"),
    ]:
        insert(conn, "product_lifecycle", dict(product_id=pid, category_profile=prof, shelf_life_days=sl, best_before_days=bb,
                                               warranty_months=wm, service_life_months=slm, storage_condition=stor,
                                               temp_min_c=tmin, temp_max_c=tmax, hazmat_class=haz, recyclable=rec,
                                               repairable=rep, end_of_life_plan=eol))
    cement_inv = q1(conn, "SELECT * FROM inventory WHERE product_id=1002 AND warehouse LIKE 'Central%'")
    if cement_inv:
        for lot, qty, mfg, exp, hrs in [("CEM-2601-A", 70, _day(-45), _day(12), 24 * 40), ("CEM-2601-B", 70, _day(-10), _day(75), 24 * 5)]:
            insert(conn, "stock_batches", dict(inventory_id=cement_inv["id"], product_id=1002, lot_code=lot, serial_no=None,
                                               qty=qty, reserved=0, mfg_date=mfg, expiry_date=exp, best_before=None,
                                               received_at=_stamp(hrs), condition="new", status="available", recall_id=None))

    # ---- seeded return + recommerce listing -------------------------------------
    ret_code = f"RET-{year}-0001"
    ret_id = insert(conn, "returns", dict(
        code=ret_code, sales_order_id=None, sales_order_item_id=None, product_id=2002,
        customer_name="H. Bennett", qty=5, condition="new", reason="Wrong size ordered", action="restock",
        refund_amount=62.50, status="processed", listing_id=None, created_at=_stamp(26),
        processed_at=_stamp(25)))
    rc_code = f"RC-{year}-0001"
    rc_id = insert(conn, "recommerce_listings", dict(
        code=rc_code, source="return", inventory_id=None, product_id=2001, qty=1, unit_cost=78.0,
        asking_price=129.99, recovery_estimate=71.49, channel="Internal recommerce (not published)", action="resell",
        status="listed", published=0, basis="INTERNAL listing record only — not published to any external marketplace (policy allow_external_listings=false).",
        reference=ret_code, created_at=_stamp(12)))

    # ---- events for the new flows ---------------------------------------------
    for etype, agg, agg_id, sev, msg, hours in [
        ("SalesOrderCreated", "sales_order", so1, "info",
         f"SO-{year}-0001 created on Food delivery app for Riverside Site Canteen — 3 item(s), £{sub1:,.2f}.", 2),
        ("SalesOrderFulfilled", "sales_order", so2, "success",
         f"SO-{year}-0002 fulfilled — cost £{total_cost2:,.2f}, margin £{round(sub2 - fee2 - total_cost2, 2):,.2f}.", 20),
        ("WorkerBooked", "worker", 6, "info", "Danny Lowe booked for 2 day(s) — Site clean, Riverside Block A.", 5),
        ("RentalBooked", "rental", ra_id, "info",
         f"{ra_code} active — Mini Excavator 1.5t on hire at £185.00/day, due back {_day(2)} (refundable deposit £300).", 6),
        ("SubscriptionCreated", "subscription", sub_id, "info",
         f"{sub_code} active — Coffee Subscription for H. Bennett, monthly, next delivery {_day(12)}.", 24 * 20),
        ("ContractSigned", "contract", 1, "success",
         f"CT-{year}-0001 signed with SteelCore Fabrication — 120 t of I-beam locked at £842.80/t until {_day(90)} (110 t called off).", 24 * 14),
        ("ContractSigned", "contract", 2, "success",
         f"CT-{year}-0002 signed with FreshFarm Foods — 240 bags of coffee locked at £13.80 until {_day(60)}.", 24 * 20),
        ("ContractSigned", "contract", 3, "success",
         f"CT-{year}-0003 signed with PlantHire Direct — 60 hire days at £142.00/day until {_day(120)}.", 24 * 10),
        ("ReturnProcessed", "return", ret_id, "success",
         f"{ret_code} processed — 5 × Hi-Vis Vest Class 2 (new), refund £62.50, restocked.", 25),
        ("SurplusListed", "recommerce", rc_id, "info",
         f"{rc_code} created as an INTERNAL recommerce listing — returned Cordless Drill 18V at £129.99 (not published externally).", 12),
    ]:
        insert(conn, "events", dict(type=etype, aggregate_type=agg, aggregate_id=agg_id, severity=sev,
                                    message=msg, payload="{}", created_at=_stamp(hours)))
