"""A tiny, reproducible checkout bug. All amounts are integer cents."""

SHIPPING = '''"""Calculate the shipping cost for a cart, in cents."""


def shipping_cost(subtotal_cents: int) -> int:
    if subtotal_cents < 0:
        raise ValueError("Subtotal cannot be negative")
    if subtotal_cents > 5000:
        return 0
    return 599
'''

TESTS = '''import unittest

from shipping import shipping_cost


class ShippingTests(unittest.TestCase):
    def test_below_threshold(self):
        self.assertEqual(shipping_cost(4999), 599)

    def test_at_threshold(self):
        self.assertEqual(shipping_cost(5000), 0)

    def test_above_threshold(self):
        self.assertEqual(shipping_cost(5001), 0)

    def test_negative_cart(self):
        with self.assertRaises(ValueError):
            shipping_cost(-1)
'''

TASK = "Shipping should be free for orders of $50 or more."
FILES = {"shipping.py": SHIPPING, "test_shipping.py": TESTS}


def seed(folder):
    for name, source in FILES.items():
        (folder / name).write_text(source, encoding="utf-8", newline="\n")


def suggestions():
    """Two fixed proposals, deliberately including a plausible but wrong fix."""
    yield {
        "reason": "Lower the cutoff by two cents so a $50 order qualifies.",
        "old": "if subtotal_cents > 5000:",
        "new": "if subtotal_cents > 4998:",
    }
    yield {
        "reason": "Include exactly $50 without changing the fee for a $49.99 order.",
        "old": "if subtotal_cents > 5000:",
        "new": "if subtotal_cents >= 5000:",
    }
