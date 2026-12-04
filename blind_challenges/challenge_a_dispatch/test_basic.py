import unittest
from models import DispatchOrder, OrderItem
from inventory import InventoryManager
from dispatcher import OrderDispatcher


class TestDispatchSystem(unittest.TestCase):
    def test_single_order(self):
        inv = InventoryManager()
        inv.set_stock("ITEM-01", 10)
        disp = OrderDispatcher(inv, tare_weight_kg=0.5)
        order = DispatchOrder("ORD-1", "NYC", [OrderItem("ITEM-01", 1, 2.0)])
        res = disp.process_order(order)
        self.assertTrue(res.confirmed)
        self.assertEqual(res.items_shipped, 1)
        self.assertEqual(res.total_weight_kg, 2.5)

    def test_out_of_stock_prevention(self):
        inv = InventoryManager()
        inv.set_stock("ITEM-01", 2)
        disp = OrderDispatcher(inv, tare_weight_kg=0.5)
        
        order1 = DispatchOrder("ORD-1", "NYC", [OrderItem("ITEM-01", 2, 1.0)])
        order2 = DispatchOrder("ORD-2", "LA", [OrderItem("ITEM-01", 1, 1.0)])

        res1 = disp.process_order(order1)
        self.assertTrue(res1.confirmed)
        
        res2 = disp.process_order(order2)
        self.assertFalse(res2.confirmed)
        self.assertEqual(res2.items_shipped, 0)

    def test_shipping_weight_calculation(self):
        inv = InventoryManager()
        inv.set_stock("ITEM-01", 10)
        inv.set_stock("ITEM-02", 10)
        disp = OrderDispatcher(inv, tare_weight_kg=0.5)
        
        order = DispatchOrder("ORD-3", "CHI", [
            OrderItem("ITEM-01", 2, 1.5),  # 3.0 kg
            OrderItem("ITEM-02", 3, 2.0)   # 6.0 kg
        ])
        # Net weight = 3.0 + 6.0 = 9.0 kg
        # Gross weight = 9.0 + 0.5 (tare) = 9.5 kg
        weight = disp.calculate_shipping_weight(order)
        self.assertEqual(weight, 9.5)

        res = disp.process_order(order)
        self.assertTrue(res.confirmed)
        self.assertEqual(res.total_weight_kg, 9.5)
        self.assertEqual(res.items_shipped, 5)


if __name__ == "__main__":
    unittest.main()
