"""Pricing and discount logic for AIVA_AGENT_STRESS_TEST_01."""

from typing import Dict
from models import Order, Item


COUPONS: Dict[str, float] = {
    "SAVE10": 0.10,
    "SAVE20": 0.20,
    "VIP50": 0.50,
}


def calculate_subtotal(order: Order) -> float:
    """Calculates sum of (unit_price * quantity) for all items in order."""
    total = 0.0
    for item in order.items:
        total += item.unit_price * item.quantity
    return round(total, 2)


def calculate_average_item_price(order: Order) -> float:
    """Calculates average unit price across items in the order."""
    if not order.items:
        return 0.0
    return sum(item.unit_price for item in order.items) / len(order.items)


def calculate_final_total(order: Order) -> float:
    """Applies valid coupon code discount to subtotal."""
    subtotal = calculate_subtotal(order)
    if not order.coupon_code:
        return subtotal

    code = order.coupon_code.upper()
    discount_pct = COUPONS.get(code, 0.0)
    final = subtotal * (1.0 - discount_pct)
    return round(final, 2)
