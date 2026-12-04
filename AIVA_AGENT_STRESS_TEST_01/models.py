"""Data models for AIVA_AGENT_STRESS_TEST_01."""

from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class Item:
    sku: str
    name: str
    unit_price: float
    quantity: int = 1


@dataclass
class Order:
    order_id: str
    items: List[Item] = field(default_factory=list)
    coupon_code: Optional[str] = None
