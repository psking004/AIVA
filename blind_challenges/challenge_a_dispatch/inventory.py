from typing import Dict


class InventoryManager:
    """Manages warehouse stock allocations and reservations."""

    def __init__(self):
        # item_id -> available_quantity
        self._stock: Dict[str, int] = {}
        # order_id -> {item_id: quantity}
        self._reservations: Dict[str, Dict[str, int]] = {}

    def set_stock(self, item_id: str, quantity: int) -> None:
        self._stock[item_id] = quantity

    def get_available_stock(self, item_id: str) -> int:
        return self._stock.get(item_id, 0)

    def can_fulfill(self, item_id: str, quantity: int) -> bool:
        return self.get_available_stock(item_id) >= quantity

    def reserve_stock(self, order_id: str, item_id: str, quantity: int) -> bool:
        """Reserves stock for an order if available."""
        if not self.can_fulfill(item_id, quantity):
            return False

        if order_id not in self._reservations:
            self._reservations[order_id] = {}
        
        self._reservations[order_id][item_id] = self._reservations[order_id].get(item_id, 0) + quantity
        self._stock[item_id] -= quantity
        return True

    def release_reservation(self, order_id: str) -> None:
        if order_id in self._reservations:
            for item_id, qty in self._reservations[order_id].items():
                self._stock[item_id] = self._stock.get(item_id, 0) + qty
            del self._reservations[order_id]
