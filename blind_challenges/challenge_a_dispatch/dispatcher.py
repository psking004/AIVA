from typing import List
from models import DispatchOrder, ShipmentSummary
from inventory import InventoryManager


class OrderDispatcher:
    """Dispatches batches of orders and calculates logistics metrics."""

    def __init__(self, inventory: InventoryManager, tare_weight_kg: float = 0.5):
        self.inventory = inventory
        self.tare_weight_kg = tare_weight_kg

    def calculate_shipping_weight(self, order: DispatchOrder) -> float:
        """Calculates total shipment weight including package tare weight."""
        if not order.items:
            return 0.0

        net_weight = sum(item.unit_weight_kg * item.quantity for item in order.items)
        gross_weight = net_weight + self.tare_weight_kg
        return round(gross_weight, 2)

    def process_order(self, order: DispatchOrder) -> ShipmentSummary:
        """Attempts to fulfill and dispatch an order."""
        for item in order.items:
            if not self.inventory.can_fulfill(item.item_id, item.quantity):
                return ShipmentSummary(
                    order_id=order.order_id,
                    confirmed=False,
                    total_weight_kg=0.0,
                    items_shipped=0
                )

        # Reserve all items
        for item in order.items:
            reserved = self.inventory.reserve_stock(order.order_id, item.item_id, item.quantity)
            if not reserved:
                self.inventory.release_reservation(order.order_id)
                return ShipmentSummary(
                    order_id=order.order_id,
                    confirmed=False,
                    total_weight_kg=0.0,
                    items_shipped=0
                )

        weight = self.calculate_shipping_weight(order)
        return ShipmentSummary(
            order_id=order.order_id,
            confirmed=True,
            total_weight_kg=weight,
            items_shipped=sum(item.quantity for item in order.items)
        )
