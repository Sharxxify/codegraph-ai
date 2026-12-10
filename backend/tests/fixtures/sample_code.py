"""Fixture test files for parser unit tests."""
PYTHON_FIXTURE = '''"""Sample Python module for testing."""
import os
import sys
from pathlib import Path
from typing import Optional


def calculate_price(quantity: int, unit_price: float, discount: float = 0.0) -> float:
    """Calculate the total price with optional discount."""
    base = quantity * unit_price
    return base * (1 - discount)


def apply_tax(price: float, tax_rate: float = 0.1) -> float:
    return price * (1 + tax_rate)


class Order:
    """Represents a customer order."""

    def __init__(self, order_id: str, customer_id: str):
        self.order_id = order_id
        self.customer_id = customer_id
        self.items = []

    def add_item(self, product_id: str, quantity: int, unit_price: float) -> None:
        """Add an item to the order."""
        self.items.append({
            "product_id": product_id,
            "quantity": quantity,
            "unit_price": unit_price,
        })

    def total(self) -> float:
        """Calculate order total."""
        return sum(
            calculate_price(item["quantity"], item["unit_price"])
            for item in self.items
        )

    def total_with_tax(self) -> float:
        return apply_tax(self.total())


class DiscountedOrder(Order):
    """An order with a global discount applied."""

    def __init__(self, order_id: str, customer_id: str, discount: float = 0.1):
        super().__init__(order_id, customer_id)
        self.discount = discount

    def total(self) -> float:
        return calculate_price(
            quantity=1,
            unit_price=super().total(),
            discount=self.discount,
        )


def test_calculate_price_basic():
    """Test basic price calculation."""
    result = calculate_price(2, 10.0)
    assert result == 20.0


def test_calculate_price_with_discount():
    result = calculate_price(2, 10.0, discount=0.1)
    assert result == 18.0


def test_order_total():
    order = Order("O001", "C001")
    order.add_item("P001", 2, 10.0)
    assert order.total() == 20.0
'''

TYPESCRIPT_FIXTURE = '''/**
 * Sample TypeScript module for testing.
 */
import { EventEmitter } from "events";

export interface Product {
  id: string;
  name: string;
  price: number;
}

export function calculateTotal(items: Product[], quantity: number): number {
  return items.reduce((sum, item) => sum + item.price * quantity, 0);
}

export class ShoppingCart extends EventEmitter {
  private items: Product[] = [];

  addItem(product: Product): void {
    this.items.push(product);
    this.emit("item-added", product);
  }

  getTotal(): number {
    return calculateTotal(this.items, 1);
  }

  checkout(): void {
    const total = this.getTotal();
    this.emit("checkout", total);
  }
}

export class DiscountCart extends ShoppingCart {
  constructor(private discount: number = 0.1) {
    super();
  }

  getTotal(): number {
    return super.getTotal() * (1 - this.discount);
  }
}

function testShoppingCart() {
  const cart = new ShoppingCart();
  cart.addItem({ id: "p1", name: "Widget", price: 10 });
  return cart.getTotal() === 10;
}
'''
