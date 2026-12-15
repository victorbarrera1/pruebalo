"""A tiny shop project with a known regression, used by ``pruebalo demo`` and the tests."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

BASE = {
    "shop/__init__.py": "",
    "shop/pricing.py": '''\
def apply_discount(price, percent):
    """Price after a percentage discount, rounded to cents."""
    if not 0 <= percent <= 100:
        raise ValueError("percent must be between 0 and 100")
    return round(price * (1 - percent / 100), 2)


def bulk_price(unit_price, quantity):
    """Orders of 10 units or more get 10% off."""
    total = unit_price * quantity
    if quantity >= 10:
        return apply_discount(total, 10)
    return total


def parse_quantity(text):
    """Quantity typed by a customer, such as "3" or "1,000"."""
    return int(text)
''',
}

HEAD = {
    "shop/pricing.py": '''\
def apply_discount(price, percent):
    """Price after a percentage discount, rounded to cents."""
    if not 0 <= percent <= 100:
        raise ValueError("percent must be between 0 and 100")
    return round(price * (1 - percent / 100), 2)


BULK_THRESHOLD = 10


def bulk_price(unit_price, quantity):
    """Orders of 10 units or more get 10% off."""
    total = unit_price * quantity
    if quantity > BULK_THRESHOLD:
        return apply_discount(total, 10)
    return total


def shipping_cost(order_total):
    """Shipping is free from 50 upwards, otherwise 5."""
    return 0 if order_total > 50 else 5


def parse_quantity(text):
    """Quantity typed by a customer, such as "3" or "1,000"."""
    return int(text)
''',
}

FINDINGS = [
    {
        "title": "Bulk discount no longer applies at exactly 10 units",
        "file": "shop/pricing.py",
        "line": 14,
        "severity": "high",
        "explanation": "The comparison changed from >= to >, so an order of 10 pays full price.",
        "test": (
            "from shop.pricing import bulk_price\n\n\n"
            "def test_ten_units_get_bulk_discount():\n"
            "    assert bulk_price(2.0, 10) == 18.0\n"
        ),
    },
    {
        "title": "apply_discount accepts negative percentages",
        "file": "shop/pricing.py",
        "line": 3,
        "severity": "medium",
        "explanation": "A negative percent would raise the price.",
        "test": (
            "import pytest\n\nfrom shop.pricing import apply_discount\n\n\n"
            "def test_negative_percent_is_rejected():\n"
            "    with pytest.raises(ValueError):\n"
            "        apply_discount(10, -5)\n"
        ),
    },
    {
        "title": "Tax is computed on the discounted price",
        "file": "shop/pricing.py",
        "severity": "medium",
        "explanation": "compute_tax should use the price before discounts.",
        "test": (
            "from shop.pricing import compute_tax\n\n\n"
            "def test_tax_uses_list_price():\n"
            "    assert compute_tax(100, discount=10) == 19\n"
        ),
    },
    {
        "title": "Orders of exactly 50 are charged shipping",
        "file": "shop/pricing.py",
        "line": 21,
        "severity": "medium",
        "explanation": "The docstring promises free shipping from 50 upwards.",
        "test": (
            "from shop.pricing import shipping_cost\n\n\n"
            "def test_fifty_ships_free():\n"
            "    assert shipping_cost(50) == 0\n"
        ),
    },
    {
        "title": "Quantities with thousands separators crash",
        "file": "shop/pricing.py",
        "severity": "low",
        "explanation": "int('1,000') raises ValueError.",
        "test": (
            "from shop.pricing import parse_quantity\n\n\n"
            "def test_thousands_separator():\n"
            "    assert parse_quantity('1,000') == 1000\n"
        ),
    },
    {
        "title": "Code style could be improved",
        "severity": "low",
        "explanation": "Consider adding type hints.",
        "test": "def test_style():\n    assert False, 'add type hints'\n",
    },
]


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def build(target: Path) -> Path:
    """Create the demo repo: ``main`` holds BASE, branch ``bulk-pricing`` adds HEAD.

    Also writes ``findings.json`` next to the code, as if another reviewer left them.
    """
    target.mkdir(parents=True, exist_ok=True)
    _git(target, "init", "-q", "-b", "main")
    _git(target, "config", "user.name", "pruebalo demo")
    _git(target, "config", "user.email", "demo@example.invalid")
    _git(target, "config", "commit.gpgsign", "false")
    for branch, files, message in (
        (None, BASE, "Add shop pricing"),
        ("bulk-pricing", HEAD, "Make the bulk threshold a constant and add shipping"),
    ):
        if branch:
            _git(target, "checkout", "-q", "-b", branch)
        for name, content in files.items():
            path = target / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        _git(target, "add", "-A")
        _git(target, "commit", "-q", "-m", message)
    (target / "findings.json").write_text(
        json.dumps({"findings": FINDINGS}, indent=2) + "\n", encoding="utf-8"
    )
    return target
