import unittest
from decimal import Decimal
from ascm import quantities as Q
from ascm.quantities import QuantityError


class QuantityArithmeticTests(unittest.TestCase):
    def test_exact_decimal_addition_has_no_float_drift(self):
        # classic float failure: 0.1 + 0.2 != 0.3 ; Decimal is exact
        self.assertEqual(Q.total(["0.1", "0.2"]), Decimal("0.3"))
        acc = Q.ZERO
        for _ in range(100):
            acc += Q.parse_qty("0.07")
        self.assertEqual(acc, Decimal("7.00"))

    def test_float_input_uses_shortest_repr_not_binary_expansion(self):
        self.assertEqual(Q.parse_qty(0.1), Decimal("0.1"))
        self.assertEqual(Q.parse_qty(12.5), Decimal("12.5"))
        with self.assertRaises(QuantityError):
            Q.parse_qty(float("nan"))
        with self.assertRaises(QuantityError):
            Q.parse_qty(float("inf"))

    def test_negative_and_bool_rejected(self):
        with self.assertRaises(QuantityError):
            Q.parse_qty("-1")
        with self.assertRaises(QuantityError):
            Q.parse_qty(True)
        with self.assertRaises(QuantityError):
            Q.parse_qty(None)
        self.assertEqual(Q.parse_qty("-1", allow_negative=True), Decimal("-1"))

    def test_require_exact_surfaces_rounding_boundary(self):
        self.assertEqual(Q.require_exact("1.123456"), Decimal("1.123456"))
        with self.assertRaises(QuantityError):
            Q.require_exact("1.1234567")
        self.assertEqual(Q.quantize("1.1234565", 6), Decimal("1.123457"))

    def test_exact_exhaustion_after_repeated_partial_dispatches(self):
        stock = Q.parse_qty("140")
        taken = [Q.parse_qty("70.2"), Q.parse_qty("69.8")]
        c = Q.conserves([stock], taken)
        self.assertTrue(c["conserved"])
        self.assertEqual(c["residual"], Decimal("0.0"))
        c2 = Q.conserves([stock], taken + [Q.parse_qty("0.000001")])
        self.assertFalse(c2["conserved"])
        self.assertEqual(c2["residual"], Decimal("-0.000001"))  # drift is surfaced, not rounded away

    def test_conservation_across_dispatch_receipt_damaged_missing(self):
        dispatched = Q.parse_qty("10")
        c = Q.conserves([dispatched], ["6", "2", "2"])  # received + damaged + missing
        self.assertTrue(c["conserved"])
        c2 = Q.conserves([dispatched], ["6", "2"])       # lost quantity detected
        self.assertFalse(c2["conserved"])
        self.assertEqual(c2["residual"], Decimal("2"))

    def test_same_dimension_conversions_are_exact(self):
        self.assertEqual(Q.convert("1", "kg", "g"), Decimal("1000.00000000"))
        self.assertEqual(Q.convert("2.5", "tonne", "kg"), Decimal("2500.0"))
        self.assertEqual(Q.convert("1", "L", "mL"), Decimal("1000.0"))
        self.assertEqual(Q.convert("1", "km", "m"), Decimal("1000"))
        self.assertEqual(Q.convert("12", "in", "ft"), Decimal("1"))
        self.assertEqual(Q.convert("1", "yd", "in"), Decimal("36"))

    def test_incompatible_dimensions_rejected(self):
        for a, b in (("kg", "L"), ("m", "m2"), ("unit", "kg"), ("s", "m")):
            with self.assertRaises(QuantityError):
                Q.convert("1", a, b)
        with self.assertRaises(QuantityError):
            Q.convert("1", "widget", "kg")

    def test_mass_volume_requires_explicit_density(self):
        with self.assertRaises(QuantityError):
            Q.convert("1", "kg", "L")
        self.assertEqual(Q.convert("2", "kg", "L", density_kg_per_l="0.8"), Decimal("2.5000000000"))
        self.assertEqual(Q.convert("3", "L", "kg", density_kg_per_l="1.2"), Decimal("3.6000000000"))
        with self.assertRaises(QuantityError):
            Q.convert("1", "kg", "L", density_kg_per_l="0")

    def test_packaging_conversion_requires_declared_factor(self):
        with self.assertRaises(QuantityError):
            Q.convert("1", "box", "unit")
        self.assertEqual(Q.convert("3", "box", "unit", packaging_factors={"box": "12"}), Decimal("36"))
        self.assertEqual(Q.convert("24", "unit", "dozen"), Decimal("2"))

    def test_serial_split_requires_whole_count_units(self):
        self.assertEqual(Q.split_for_serial("3"), 3)
        with self.assertRaises(QuantityError):
            Q.split_for_serial("2.5")
        with self.assertRaises(QuantityError):
            Q.split_for_serial("1", unit="kg")

    def test_dimension_registry_covers_expected_dimensions(self):
        for d in ("count", "mass", "volume", "length", "area", "time"):
            self.assertIn(d, Q.DIMENSIONS)
        self.assertEqual(Q.dimension_of("gal_us"), "volume")
        self.assertEqual(Q.dimension_of("oz"), "mass")

    def test_precision_and_rounding_are_explicit(self):
        q = Decimal("0.12345678")
        self.assertEqual(Q.quantize(q, 8), q)
        self.assertEqual(Q.quantize(q), Decimal("0.123457"))
        self.assertEqual(Q.quantize("2.5", 0), Decimal("3"))  # half-up documented policy

    def test_quantity_total_is_order_independent(self):
        vals = ["0.001", "3.333333", "10", "0.666667", "0.999999"]
        self.assertEqual(Q.total(vals), Q.total(list(reversed(vals))))


if __name__ == "__main__":
    unittest.main()
