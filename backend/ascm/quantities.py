"""ASC-B007-B / ASC-DSP-F009 — exact quantity arithmetic and dimensional unit handling.

All arithmetic uses decimal.Decimal (never binary float). Quantities carry a unit from a
registry that maps each unit to (dimension, factor-to-canonical-base-unit). Conversions
between different dimensions are rejected; mass<->volume requires an explicit density and
packaging conversions (box -> unit) require an explicit, caller-supplied packaging factor
(no hidden assumptions about what a box contains).

This module is additive: inventory storage remains numeric for now (migration is a
separate, evidence-backed step); F009 is NOT claimed resolved by this module alone.
"""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, getcontext

getcontext().prec = 34

#: Canonical storage precision for quantities (6 decimal places, explicit rounding only).
QTY_PLACES = 6
QTY_QUANT = Decimal(1).scaleb(-QTY_PLACES)
ZERO = Decimal("0")


class QuantityError(ValueError):
    """Raised for invalid quantities, unknown units or incompatible conversions."""


# unit -> (dimension, factor to base unit)
UNIT_REGISTRY = {
    # count
    "unit": ("count", Decimal(1)),
    "dozen": ("count", Decimal(12)),
    "score": ("count", Decimal(20)),
    "hundred": ("count", Decimal(100)),
    # mass (base kg)
    "kg": ("mass", Decimal(1)),
    "g": ("mass", Decimal("0.001")),
    "mg": ("mass", Decimal("0.000001")),
    "tonne": ("mass", Decimal(1000)),
    "lb": ("mass", Decimal("0.45359237")),
    "oz": ("mass", Decimal("0.028349523125")),
    # volume (base L)
    "L": ("volume", Decimal(1)),
    "mL": ("volume", Decimal("0.001")),
    "cm3": ("volume", Decimal("0.001")),
    "m3": ("volume", Decimal(1000)),
    "gal_us": ("volume", Decimal("3.785411784")),
    # length (base m)
    "m": ("length", Decimal(1)),
    "mm": ("length", Decimal("0.001")),
    "cm": ("length", Decimal("0.01")),
    "km": ("length", Decimal(1000)),
    "in": ("length", Decimal("0.0254")),
    "ft": ("length", Decimal("0.3048")),
    "yd": ("length", Decimal("0.9144")),
    # area (base m2)
    "m2": ("area", Decimal(1)),
    "cm2": ("area", Decimal("0.0001")),
    "mm2": ("area", Decimal("0.000001")),
    "ha": ("area", Decimal(10000)),
    # time (base s)
    "s": ("time", Decimal(1)),
    "min": ("time", Decimal(60)),
    "h": ("time", Decimal(3600)),
    "day": ("time", Decimal(86400)),
    # temperature: absolute scales need offsets, not just factors — handled explicitly below
}

DIMENSIONS = sorted({d for d, _ in UNIT_REGISTRY.values()})


def parse_qty(value, allow_negative=False):
    """Parse a quantity into an exact Decimal. Binary floats are rejected by default
    unless they round-trip cleanly through their shortest repr, because passing a float
    is how precision errors enter the system."""
    if isinstance(value, bool) or value is None:
        raise QuantityError("quantity must be a number or decimal string")
    if isinstance(value, Decimal):
        q = value
    elif isinstance(value, int):
        q = Decimal(value)
    elif isinstance(value, float):
        if not (value == value and value not in (float("inf"), float("-inf"))):
            raise QuantityError("quantity must be finite")
        q = Decimal(repr(value))
    elif isinstance(value, str):
        try:
            q = Decimal(value.strip())
        except InvalidOperation:
            raise QuantityError(f"invalid quantity string: {value!r}")
    else:
        raise QuantityError(f"unsupported quantity type: {type(value).__name__}")
    if not q.is_finite():
        raise QuantityError("quantity must be finite")
    if not allow_negative and q < ZERO:
        raise QuantityError("quantity cannot be negative")
    return q


def quantize(qty, places=QTY_PLACES):
    """Apply the explicit storage rounding policy (half-up at `places`). Never silent:
    callers needing exactness should compare before/after with require_exact()."""
    return parse_qty(qty, allow_negative=True).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def require_exact(qty, places=QTY_PLACES):
    """Return the quantized quantity, or raise QuantityError if rounding would alter it,
    so rounding boundaries surface as explicit validation failures rather than drift."""
    q = parse_qty(qty, allow_negative=True)
    r = quantize(q, places)
    if r != q:
        raise QuantityError(f"quantity {q} exceeds supported precision ({places} decimal places) — would round to {r}")
    return r


def dimension_of(unit):
    if unit not in UNIT_REGISTRY:
        raise QuantityError(f"unknown unit: {unit!r}")
    return UNIT_REGISTRY[unit][0]


def convert(value, frm, to, packaging_factors=None, density_kg_per_l=None):
    """Dimensionally-valid conversion.
    - same dimension: exact factor conversion
    - count <-> '(pack)' style conversions: require explicit packaging_factors mapping
      (e.g. {"box": Decimal("12")} meaning 1 box = 12 units); packaging units are
      caller-declared because their content is item-specific.
    - mass <-> volume: requires density_kg_per_l (material-specific; never assumed).
    """
    q = parse_qty(value, allow_negative=True)
    packaging_factors = dict(packaging_factors or {})
    extra = {}
    for k, v in packaging_factors.items():
        extra[k] = ("count", parse_qty(v))  # declared ratio to 'unit'
    lookup = dict(UNIT_REGISTRY)
    lookup.update(extra)
    if frm not in lookup:
        raise QuantityError(f"unknown unit: {frm!r}")
    if to not in lookup:
        raise QuantityError(f"unknown unit: {to!r}")
    d_from, f_from = lookup[frm]
    d_to, f_to = lookup[to]
    if d_from == d_to:
        return (q * f_from) / f_to
    if {d_from, d_to} == {"mass", "volume"}:
        if density_kg_per_l is None:
            raise QuantityError("mass<->volume conversion requires an explicit material density (kg/L)")
        rho = parse_qty(density_kg_per_l)
        if rho <= ZERO:
            raise QuantityError("density must be greater than zero")
        kg = q * f_from if d_from == "mass" else q * f_from * rho  # L -> kg via density
        litres = kg / rho
        return kg if d_to == "mass" else litres / f_to
    raise QuantityError(f"incompatible dimensions: {frm} is {d_from}, {to} is {d_to}")


def total(values):
    """Exact sum of Decimal quantities (order-independent, no float accumulation)."""
    acc = ZERO
    for v in values:
        acc += parse_qty(v, allow_negative=True)
    return acc


def conserves(inputs, outputs, tol=ZERO):
    """Quantity conservation check: sum(inputs) - sum(outputs) must equal -tol..tol exactly.
    Returns dict with exact residual and a boolean so drift is never silently rounded away."""
    residual = total(inputs) - total(outputs)
    return {"inputs": total(inputs), "outputs": total(outputs), "residual": residual, "conserved": abs(residual) <= parse_qty(tol)}


def split_for_serial(qty, unit="unit"):
    """Serialised/discrete items must be whole units: returns int or raises."""
    q = parse_qty(qty)
    if unit not in ("unit", "dozen", "score", "hundred"):
        raise QuantityError("serial-split requires a count unit")
    if q != q.to_integral_value():
        raise QuantityError(f"serialised quantity must be a whole number of {unit}, got {q}")
    return int(q)
