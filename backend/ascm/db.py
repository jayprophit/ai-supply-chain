"""SQLite persistence layer: schema, connection helpers, lightweight queries."""
from __future__ import annotations

import os
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS suppliers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    city TEXT,
    region TEXT,
    country TEXT DEFAULT 'UK',
    lat REAL,
    lon REAL,
    rating REAL DEFAULT 4.0,
    on_time_rate REAL DEFAULT 0.9,
    quality_score REAL DEFAULT 0.9,
    risk_score REAL DEFAULT 0.1,
    preferred INTEGER DEFAULT 0,
    banned INTEGER DEFAULT 0,
    lead_time_days INTEGER DEFAULT 3,
    delivery INTEGER DEFAULT 1,
    pickup INTEGER DEFAULT 1,
    certifications TEXT DEFAULT '[]',
    sustainability REAL DEFAULT 0.5,
    monthly_capacity_units INTEGER DEFAULT 1000,
    contact TEXT,
    since TEXT
);

CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY,
    sku TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    unit TEXT NOT NULL,
    brand TEXT,
    spec TEXT DEFAULT '{}',
    certifications TEXT DEFAULT '[]',
    description TEXT,
    substitutes_for TEXT DEFAULT '[]',
    commerce_type TEXT DEFAULT 'materials',
    shelf_life_days INTEGER,
    cold_chain INTEGER DEFAULT 0,
    instant INTEGER DEFAULT 0,
    service_skill TEXT,
    required_certs TEXT DEFAULT '[]',
    marketplace_ok INTEGER DEFAULT 0,
    sale_price REAL
);

CREATE TABLE IF NOT EXISTS offers (
    id INTEGER PRIMARY KEY,
    supplier_id INTEGER NOT NULL REFERENCES suppliers(id),
    product_id INTEGER NOT NULL REFERENCES products(id),
    unit_price REAL NOT NULL,
    currency TEXT DEFAULT 'GBP',
    stock_qty REAL NOT NULL,
    min_order_qty REAL DEFAULT 1,
    lead_time_days INTEGER DEFAULT 3,
    delivery_cost REAL DEFAULT 0,
    delivery_days INTEGER DEFAULT 1,
    tax_rate REAL DEFAULT 0.2,
    duty_rate REAL DEFAULT 0,
    insurance_rate REAL DEFAULT 0.004,
    handling_fee REAL DEFAULT 0,
    discount_pct REAL DEFAULT 0,
    discount_min_qty REAL DEFAULT 0,
    quality_score REAL DEFAULT 0.9,
    delivery_available INTEGER DEFAULT 1,
    cold_chain INTEGER DEFAULT 0,
    valid_until TEXT
);

CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    description TEXT,
    status TEXT DEFAULT 'active',
    site_address TEXT,
    lat REAL,
    lon REAL,
    deadline TEXT,
    budget REAL,
    priority TEXT DEFAULT 'medium',
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS requirements (
    id INTEGER PRIMARY KEY,
    project_id INTEGER REFERENCES projects(id),
    product_id INTEGER REFERENCES products(id),
    qty REAL NOT NULL,
    required_by TEXT,
    max_unit_price REAL,
    min_quality REAL DEFAULT 0.8,
    priority TEXT DEFAULT 'medium',
    status TEXT DEFAULT 'open',
    notes TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS rfqs (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE,
    requirement_id INTEGER REFERENCES requirements(id),
    project_id INTEGER REFERENCES projects(id),
    product_id INTEGER REFERENCES products(id),
    qty REAL NOT NULL,
    target_delivery TEXT,
    status TEXT DEFAULT 'open',
    awarded_bid_id INTEGER,
    awarded_supplier_id INTEGER,
    created_at TEXT,
    closed_at TEXT
);

CREATE TABLE IF NOT EXISTS bids (
    id INTEGER PRIMARY KEY,
    rfq_id INTEGER NOT NULL REFERENCES rfqs(id),
    supplier_id INTEGER NOT NULL REFERENCES suppliers(id),
    offer_id INTEGER REFERENCES offers(id),
    product_id INTEGER REFERENCES products(id),
    unit_price REAL NOT NULL,
    qty REAL NOT NULL,
    lead_time_days INTEGER,
    delivery_cost REAL,
    delivery_days INTEGER,
    quality_score REAL,
    match_level TEXT DEFAULT 'EXACT',
    landed_total REAL,
    landed_breakdown TEXT DEFAULT '{}',
    status TEXT DEFAULT 'received',
    notes TEXT,
    submitted_at TEXT
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY,
    po_number TEXT UNIQUE,
    rfq_id INTEGER,
    bid_id INTEGER,
    requirement_id INTEGER,
    project_id INTEGER,
    supplier_id INTEGER,
    product_id INTEGER,
    qty REAL,
    unit_price REAL,
    landed_cost REAL,
    landed_breakdown TEXT DEFAULT '{}',
    match_level TEXT DEFAULT 'EXACT',
    status TEXT DEFAULT 'approved',
    approval_required INTEGER DEFAULT 0,
    approved_by TEXT,
    created_at TEXT,
    eta TEXT,
    received_at TEXT,
    contract_id INTEGER,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS inventory (
    id INTEGER PRIMARY KEY,
    product_id INTEGER REFERENCES products(id),
    warehouse TEXT,
    lat REAL,
    lon REAL,
    on_hand REAL DEFAULT 0,
    reserved REAL DEFAULT 0,
    reorder_point REAL DEFAULT 0,
    safety_stock REAL DEFAULT 0,
    max_stock REAL DEFAULT 0,
    unit_cost REAL DEFAULT 0,
    avg_daily_usage REAL DEFAULT 0,
    lead_time_days INTEGER DEFAULT 3,
    expiration TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS stock_movements (
    id INTEGER PRIMARY KEY,
    inventory_id INTEGER REFERENCES inventory(id),
    type TEXT,
    qty REAL,
    reference TEXT,
    reason TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS shipments (
    id INTEGER PRIMARY KEY,
    tracking_no TEXT,
    order_id INTEGER REFERENCES orders(id),
    supplier_id INTEGER,
    project_id INTEGER,
    carrier TEXT,
    mode TEXT,
    origin TEXT,
    destination TEXT,
    status TEXT DEFAULT 'in_transit',
    distance_km REAL DEFAULT 0,
    weight_kg REAL DEFAULT 0,
    cost REAL DEFAULT 0,
    co2_kg REAL DEFAULT 0,
    progress REAL DEFAULT 0,
    eta TEXT,
    delay_reason TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS robots (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE,
    name TEXT,
    model TEXT,
    sector TEXT,
    status TEXT DEFAULT 'idle',
    battery REAL DEFAULT 100,
    health REAL DEFAULT 1.0,
    location TEXT,
    lat REAL,
    lon REAL,
    capabilities TEXT DEFAULT '[]',
    current_task TEXT,
    comms TEXT,
    last_seen TEXT
);

CREATE TABLE IF NOT EXISTS robot_tasks (
    id INTEGER PRIMARY KEY,
    robot_id INTEGER REFERENCES robots(id),
    task TEXT,
    project_id INTEGER,
    priority TEXT DEFAULT 'medium',
    status TEXT DEFAULT 'assigned',
    created_at TEXT,
    completed_at TEXT
);

CREATE TABLE IF NOT EXISTS devices (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE,
    name TEXT,
    kind TEXT,
    protocol TEXT,
    status TEXT DEFAULT 'online',
    location TEXT,
    last_reading TEXT,
    battery REAL
);

CREATE TABLE IF NOT EXISTS protocols (
    id INTEGER PRIMARY KEY,
    name TEXT,
    layer TEXT DEFAULT 'link',
    family TEXT,
    range_class TEXT,
    bandwidth_mbps REAL,
    latency_ms REAL,
    reliability REAL,
    energy REAL,
    cost REAL,
    environments TEXT DEFAULT '["any"]',
    maturity TEXT DEFAULT 'production',
    available INTEGER DEFAULT 1,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    type TEXT,
    aggregate_type TEXT,
    aggregate_id INTEGER,
    severity TEXT DEFAULT 'info',
    message TEXT,
    payload TEXT DEFAULT '{}',
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS policies (
    key TEXT PRIMARY KEY,
    value TEXT,
    label TEXT,
    description TEXT,
    kind TEXT DEFAULT 'number'
);

CREATE TABLE IF NOT EXISTS approvals (
    id INTEGER PRIMARY KEY,
    order_id INTEGER REFERENCES orders(id),
    reason TEXT,
    status TEXT DEFAULT 'pending',
    requested_by TEXT,
    decided_by TEXT,
    decided_at TEXT,
    notes TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY,
    actor TEXT,
    action TEXT,
    entity_type TEXT,
    entity_id INTEGER,
    detail TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS ip_registry (
    id INTEGER PRIMARY KEY,
    technology TEXT,
    category TEXT,
    maturity TEXT,
    ip_status TEXT,
    reference TEXT,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS channels (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE,
    name TEXT,
    kind TEXT,
    fee_pct REAL DEFAULT 0,
    description TEXT,
    enabled INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS marketplace_offers (
    id INTEGER PRIMARY KEY,
    marketplace TEXT,
    seller TEXT,
    product_id INTEGER REFERENCES products(id),
    title TEXT,
    price REAL,
    shipping_cost REAL DEFAULT 0,
    delivery_days INTEGER DEFAULT 1,
    stock_qty INTEGER DEFAULT 50,
    rating REAL DEFAULT 4.5,
    reviews INTEGER DEFAULT 0,
    fast INTEGER DEFAULT 0,
    cold_chain INTEGER DEFAULT 0,
    active INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS workers (
    id INTEGER PRIMARY KEY,
    name TEXT,
    trade TEXT,
    skills TEXT DEFAULT '[]',
    certifications TEXT DEFAULT '[]',
    day_rate REAL,
    rating REAL DEFAULT 4.5,
    on_time_rate REAL DEFAULT 0.93,
    city TEXT,
    lat REAL,
    lon REAL,
    available INTEGER DEFAULT 1,
    radius_km REAL DEFAULT 40,
    completed_jobs INTEGER DEFAULT 0,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS delivery_services (
    id INTEGER PRIMARY KEY,
    name TEXT,
    service_type TEXT,
    carrier TEXT,
    base_cost REAL,
    per_km REAL DEFAULT 0,
    speed_days INTEGER DEFAULT 1,
    co2_per_km REAL DEFAULT 0.3,
    capacity_kg REAL DEFAULT 100,
    cold_chain INTEGER DEFAULT 0,
    available INTEGER DEFAULT 1,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS labour_bookings (
    id INTEGER PRIMARY KEY,
    worker_id INTEGER REFERENCES workers(id),
    sales_order_id INTEGER,
    task TEXT,
    booking_date TEXT,
    days REAL DEFAULT 1,
    day_rate REAL,
    total REAL,
    status TEXT DEFAULT 'confirmed',
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS sales_orders (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE,
    channel_id INTEGER REFERENCES channels(id),
    customer_name TEXT,
    customer_type TEXT DEFAULT 'consumer',
    status TEXT DEFAULT 'sourcing',
    priority TEXT DEFAULT 'medium',
    subtotal REAL DEFAULT 0,
    channel_fee REAL DEFAULT 0,
    total_cost REAL DEFAULT 0,
    margin REAL DEFAULT 0,
    note TEXT,
    plan TEXT DEFAULT '{}',
    created_at TEXT,
    fulfilled_at TEXT
);

CREATE TABLE IF NOT EXISTS market_signals (
    product_id INTEGER PRIMARY KEY REFERENCES products(id),
    price_index REAL DEFAULT 100,
    change_30d REAL DEFAULT 0,
    change_90d REAL DEFAULT 0,
    forecast_30d REAL DEFAULT 0,
    volatility REAL DEFAULT 0.08,
    confidence REAL DEFAULT 0.7,
    liquidity TEXT DEFAULT 'medium',
    note TEXT
);

CREATE TABLE IF NOT EXISTS sales_order_items (
    id INTEGER PRIMARY KEY,
    sales_order_id INTEGER REFERENCES sales_orders(id),
    product_id INTEGER REFERENCES products(id),
    qty REAL,
    unit_price REAL,
    status TEXT DEFAULT 'sourcing',
    option_source TEXT,
    option_title TEXT,
    cost REAL,
    option TEXT DEFAULT '{}',
    ref TEXT,
    period_units REAL DEFAULT 1,
    return_date TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS rental_agreements (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE,
    sales_order_id INTEGER,
    product_id INTEGER REFERENCES products(id),
    supplier_id INTEGER,
    customer_name TEXT,
    qty REAL DEFAULT 1,
    rate_unit TEXT DEFAULT 'day',
    rate REAL,
    deposit REAL DEFAULT 0,
    start_date TEXT,
    return_date TEXT,
    status TEXT DEFAULT 'active',
    late_fee REAL DEFAULT 0,
    created_at TEXT,
    returned_at TEXT
);

CREATE TABLE IF NOT EXISTS returns (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE,
    sales_order_id INTEGER,
    sales_order_item_id INTEGER,
    product_id INTEGER REFERENCES products(id),
    customer_name TEXT,
    qty REAL,
    unit_price REAL,
    condition TEXT DEFAULT 'new',
    ground TEXT DEFAULT 'change_of_mind',
    reason TEXT,
    action TEXT,
    refund_amount REAL DEFAULT 0,
    refund_status TEXT DEFAULT 'recorded',
    status TEXT DEFAULT 'processed',
    approved_by TEXT,
    listing_id INTEGER,
    quarantine_id INTEGER,
    idempotency_key TEXT,
    refund_execution TEXT DEFAULT 'recorded_not_paid',
    created_at TEXT,
    processed_at TEXT
);

CREATE TABLE IF NOT EXISTS recommerce_listings (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE,
    source TEXT DEFAULT 'surplus',
    inventory_id INTEGER,
    product_id INTEGER REFERENCES products(id),
    qty REAL,
    unit_cost REAL,
    asking_price REAL,
    recovery_estimate REAL DEFAULT 0,
    channel TEXT,
    action TEXT DEFAULT 'resell',
    status TEXT DEFAULT 'listed',
    published INTEGER DEFAULT 0,
    basis TEXT,
    reference TEXT,
    reconciled_at TEXT,
    external_ref TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS contracts (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE,
    title TEXT,
    supplier_id INTEGER REFERENCES suppliers(id),
    product_id INTEGER REFERENCES products(id),
    unit_price REAL NOT NULL,
    committed_qty REAL NOT NULL,
    called_off_qty REAL DEFAULT 0,
    start_date TEXT,
    end_date TEXT,
    status TEXT DEFAULT 'active',
    delivery_included INTEGER DEFAULT 1,
    notes TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS subscriptions (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE,
    sales_order_id INTEGER,
    customer_name TEXT,
    product_id INTEGER REFERENCES products(id),
    supplier_id INTEGER,
    qty REAL DEFAULT 1,
    unit_price REAL,
    interval TEXT DEFAULT 'monthly',
    next_delivery TEXT,
    status TEXT DEFAULT 'active',
    deliveries INTEGER DEFAULT 1,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS stock_quarantine (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE,
    product_id INTEGER REFERENCES products(id),
    qty REAL,
    reason TEXT,
    source_code TEXT,
    status TEXT DEFAULT 'quarantined',
    resolution TEXT,
    created_at TEXT,
    resolved_at TEXT
);

CREATE TABLE IF NOT EXISTS supplier_applications (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE,
    company_name TEXT,
    category TEXT,
    city TEXT,
    region TEXT,
    country TEXT DEFAULT 'UK',
    contact TEXT,
    certifications TEXT DEFAULT '[]',
    capabilities TEXT DEFAULT '[]',
    capacity_units INTEGER,
    payment_terms TEXT,
    lead_time_days INTEGER,
    status TEXT DEFAULT 'submitted',
    decision_note TEXT,
    submitted_at TEXT,
    decided_at TEXT
);

CREATE TABLE IF NOT EXISTS supplier_scorecards (
    id INTEGER PRIMARY KEY,
    supplier_id INTEGER,
    score REAL,
    grade TEXT,
    components TEXT DEFAULT '{}',
    evidence TEXT DEFAULT '[]',
    methodology TEXT,
    computed_at TEXT
);

CREATE TABLE IF NOT EXISTS price_history (
    id INTEGER PRIMARY KEY,
    product_id INTEGER,
    supplier_id INTEGER,
    source TEXT DEFAULT 'offer',
    unit_price REAL,
    currency TEXT DEFAULT 'GBP',
    data_class TEXT DEFAULT 'synthetic_seed',
    note TEXT,
    recorded_at TEXT
);

CREATE TABLE IF NOT EXISTS price_alerts (
    id INTEGER PRIMARY KEY,
    product_id INTEGER,
    kind TEXT,
    severity TEXT DEFAULT 'info',
    title TEXT,
    message TEXT,
    change_pct REAL DEFAULT 0,
    old_price REAL,
    new_price REAL,
    source TEXT,
    status TEXT DEFAULT 'open',
    created_at TEXT,
    acknowledged_at TEXT,
    acknowledged_by TEXT
);

CREATE TABLE IF NOT EXISTS ecosystem_systems (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE,
    name TEXT,
    role TEXT,
    repo_url TEXT,
    repo_verified INTEGER DEFAULT 0,
    language TEXT,
    license TEXT,
    default_branch TEXT,
    last_pushed TEXT,
    integration_mode TEXT DEFAULT 'adapter_defined',
    connected INTEGER DEFAULT 0,
    capabilities TEXT DEFAULT '[]',
    contract_version TEXT DEFAULT '1.0',
    notes TEXT
);

CREATE TABLE IF NOT EXISTS integration_outbox (
    id INTEGER PRIMARY KEY,
    code TEXT UNIQUE,
    system_code TEXT,
    capability TEXT,
    request TEXT DEFAULT '{}',
    response TEXT DEFAULT '{}',
    status TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS product_lifecycle (
    product_id INTEGER PRIMARY KEY REFERENCES products(id),
    category_profile TEXT, shelf_life_days INTEGER, best_before_days INTEGER, warranty_months INTEGER,
    service_life_months INTEGER, storage_condition TEXT, temp_min_c REAL, temp_max_c REAL,
    hazmat_class TEXT, recyclable INTEGER DEFAULT 0, repairable INTEGER DEFAULT 0, end_of_life_plan TEXT
);
CREATE TABLE IF NOT EXISTS stock_batches (
    id INTEGER PRIMARY KEY, inventory_id INTEGER REFERENCES inventory(id), product_id INTEGER REFERENCES products(id),
    lot_code TEXT, serial_no TEXT, qty REAL DEFAULT 0, reserved REAL DEFAULT 0, mfg_date TEXT, expiry_date TEXT,
    best_before TEXT, received_at TEXT, condition TEXT DEFAULT 'new', status TEXT DEFAULT 'available', recall_id INTEGER
);
CREATE TABLE IF NOT EXISTS recalls (
    id INTEGER PRIMARY KEY, code TEXT UNIQUE, product_id INTEGER REFERENCES products(id), lot_code TEXT,
    reason TEXT, severity TEXT DEFAULT 'high', status TEXT DEFAULT 'open', issued_at TEXT, closed_at TEXT
);
CREATE TABLE IF NOT EXISTS reservations (
    id INTEGER PRIMARY KEY, code TEXT UNIQUE, batch_id INTEGER REFERENCES stock_batches(id), product_id INTEGER,
    qty REAL, reference TEXT, status TEXT DEFAULT 'reserved', created_at TEXT
);
CREATE TABLE IF NOT EXISTS jurisdictions (
    code TEXT PRIMARY KEY, name TEXT, consumer_rights_days INTEGER DEFAULT 30, withdrawal_days INTEGER DEFAULT 0,
    faulty_refund_days INTEGER DEFAULT 30, statutory_floor REAL DEFAULT 1.0, opened_return_allowed INTEGER DEFAULT 1,
    change_of_mind_statutory INTEGER DEFAULT 0, source TEXT, effective_date TEXT, version TEXT DEFAULT '1.0'
);
CREATE TABLE IF NOT EXISTS commitment_overlaps (
    id INTEGER PRIMARY KEY, code TEXT UNIQUE, inventory_id INTEGER REFERENCES inventory(id), batch_id INTEGER REFERENCES stock_batches(id),
    qty REAL, note TEXT, status TEXT DEFAULT 'active', idempotency_key TEXT, created_at TEXT, released_at TEXT
);
CREATE TABLE IF NOT EXISTS dispatch_proofs (
    id INTEGER PRIMARY KEY, code TEXT UNIQUE, reference TEXT, dispatched_by TEXT, evidence_ref TEXT,
    payload_hash TEXT, request_digest TEXT, lines TEXT DEFAULT '[]', total_qty REAL DEFAULT 0, status TEXT DEFAULT 'dispatched',
    idempotency_key TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS receipt_proofs (
    id INTEGER PRIMARY KEY, code TEXT UNIQUE, dispatch_id INTEGER REFERENCES dispatch_proofs(id),
    received_qty REAL DEFAULT 0, damaged_qty REAL DEFAULT 0, missing_qty REAL DEFAULT 0, condition TEXT,
    received_by TEXT, notes TEXT, evidence_ref TEXT, status TEXT DEFAULT 'received', idempotency_key TEXT,
    request_digest TEXT, restock_inventory_id INTEGER, restocked_qty REAL DEFAULT 0, created_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_receipt_idem ON receipt_proofs(idempotency_key) WHERE idempotency_key IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_batch_serial ON stock_batches(serial_no) WHERE serial_no IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_overlap_idem ON commitment_overlaps(idempotency_key) WHERE idempotency_key IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_dispatch_idem ON dispatch_proofs(idempotency_key) WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_offers_product ON offers(product_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_returns_idem ON returns(idempotency_key) WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_mp_product ON marketplace_offers(product_id);
CREATE INDEX IF NOT EXISTS idx_so_items ON sales_order_items(sales_order_id);
CREATE INDEX IF NOT EXISTS idx_bids_rfq ON bids(rfq_id);
CREATE INDEX IF NOT EXISTS idx_events_created ON events(created_at);
CREATE INDEX IF NOT EXISTS idx_stock_movements_inv ON stock_movements(inventory_id);
"""


def connect(path: str) -> sqlite3.Connection:
    """Open a connection. Use ':memory:' for an ephemeral database."""
    if path != ":memory:":
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def q(conn: sqlite3.Connection, sql: str, params=()) -> list[dict]:
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def q1(conn: sqlite3.Connection, sql: str, params=()):
    row = conn.execute(sql, params).fetchone()
    return dict(row) if row is not None else None


def execute(conn: sqlite3.Connection, sql: str, params=()) -> sqlite3.Cursor:
    cur = conn.execute(sql, params)
    conn.commit()
    return cur


def insert(conn: sqlite3.Connection, table: str, row: dict, *, commit: bool = True) -> int:
    """Use commit=False only inside a transaction owned by the caller."""
    if not commit and not conn.in_transaction:
        raise RuntimeError("An active transaction is required for deferred insert")
    cols = ", ".join(row.keys())
    marks = ", ".join(["?"] * len(row))
    cur = conn.execute(f"INSERT INTO {table} ({cols}) VALUES ({marks})", list(row.values()))
    if commit:
        conn.commit()
    return cur.lastrowid
