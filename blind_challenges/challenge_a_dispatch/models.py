from dataclasses import dataclass, field
from typing import List


@dataclass
class OrderItem:
    item_id: str
    quantity: int
    unit_weight_kg: float


@dataclass
class DispatchOrder:
    order_id: str
    destination: str
    items: List[OrderItem] = field(default_factory=list)


@dataclass
class ShipmentSummary:
    order_id: str
    confirmed: bool
    total_weight_kg: float
    items_shipped: int
