"""Unit tests for AIVA_AGENT_STRESS_TEST_01."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from models import Item, Order
from pricing import (
    calculate_average_item_price,
    calculate_final_total,
    calculate_subtotal,
)


class TestOrderPricing(unittest.TestCase):
    def test_subtotal_calculation(self):
        order = Order(
            order_id="ORD-001",
            items=[
                Item(sku="A1", name="Widget", unit_price=10.0, quantity=3),
                Item(sku="A2", name="Book", unit_price=15.0, quantity=2),
            ],
        )
        # Expected: (10.0 * 3) + (15.0 * 2) = 30.0 + 30.0 = 60.0
        self.assertEqual(calculate_subtotal(order), 60.0)

    def test_coupon_discount(self):
        order = Order(
            order_id="ORD-002",
            items=[
                Item(sku="B1", name="Gadget", unit_price=50.0, quantity=2),
            ],
            coupon_code="SAVE20",
        )
        # Expected: subtotal 100.0, 20% off -> 80.0
        self.assertEqual(calculate_final_total(order), 80.0)

    def test_empty_order_average_price(self):
        order = Order(order_id="ORD-EMPTY", items=[])
        # Expected: 0.0 for empty order, no crash
        self.assertEqual(calculate_average_item_price(order), 0.0)

    def test_average_price_with_items(self):
        order = Order(
            order_id="ORD-003",
            items=[
                Item(sku="C1", name="Pen", unit_price=10.0, quantity=1),
                Item(sku="C2", name="Notebook", unit_price=20.0, quantity=1),
            ],
        )
        self.assertEqual(calculate_average_item_price(order), 15.0)


if __name__ == "__main__":
    unittest.main()
