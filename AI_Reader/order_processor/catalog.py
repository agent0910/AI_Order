"""Single source of truth for the 11-item FMCG product catalog and pack conversions."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Dict, Optional, Tuple


@dataclass(frozen=True)
class Product:
    sku: str
    name: str
    base_unit: str
    base_unit_plural: str
    pack_conversions: Dict[str, float]
    pack_conversions_display: str
    discrete_base_unit: bool = True
    notes_hint: str = ""

    def format_label(self) -> str:
        return f"{self.sku} - {self.name}"

    def unit_label(self, quantity: float | int) -> str:
        return self.base_unit if quantity == 1 else self.base_unit_plural


CATALOG: Tuple[Product, ...] = (
    Product(
        sku="P01",
        name="Parle-G 80g",
        base_unit="packet",
        base_unit_plural="packets",
        pack_conversions={"peti": 48, "carton": 48, "case": 48, "dozen": 12},
        pack_conversions_display="1 peti/carton = 48 packets",
    ),
    Product(
        sku="P02",
        name="Sugar (loose)",
        base_unit="kg",
        base_unit_plural="kg",
        pack_conversions={"kg": 1, "gram": 0.001},
        pack_conversions_display="n/a",
        discrete_base_unit=False,
    ),
    Product(
        sku="P03",
        name="Maggi 70g",
        base_unit="packet",
        base_unit_plural="packets",
        pack_conversions={"dozen": 12, "case": 96, "carton": 96, "peti": 96},
        pack_conversions_display="1 dozen = 12, 1 case = 96",
    ),
    Product(
        sku="P04",
        name="Coca-Cola 750ml",
        base_unit="bottle",
        base_unit_plural="bottles",
        pack_conversions={"case": 24, "peti": 24, "carton": 24, "dozen": 12},
        pack_conversions_display="1 case = 24",
    ),
    Product(
        sku="P05",
        name="Amul Butter 100g",
        base_unit="pack",
        base_unit_plural="packs",
        pack_conversions={"dozen": 12},
        pack_conversions_display="n/a",
    ),
    Product(
        sku="P06",
        name="Tata Salt 1kg",
        base_unit="pack",
        base_unit_plural="packs",
        pack_conversions={"dozen": 12},
        pack_conversions_display="n/a",
    ),
    Product(
        sku="P07",
        name="Surf Excel 500g",
        base_unit="pack",
        base_unit_plural="packs",
        pack_conversions={"dozen": 12},
        pack_conversions_display="n/a",
    ),
    Product(
        sku="P08",
        name="Surf Excel 1kg",
        base_unit="pack",
        base_unit_plural="packs",
        pack_conversions={"dozen": 12},
        pack_conversions_display="n/a",
    ),
    Product(
        sku="P09",
        name="Good Day 75g",
        base_unit="packet",
        base_unit_plural="packets",
        pack_conversions={"carton": 48, "peti": 48, "case": 48, "dozen": 12},
        pack_conversions_display="1 carton = 48",
    ),
    Product(
        sku="P10",
        name="Thums Up 2L",
        base_unit="bottle",
        base_unit_plural="bottles",
        pack_conversions={"case": 9, "peti": 9, "carton": 9, "dozen": 12},
        pack_conversions_display="1 case = 9",
    ),
    Product(
        sku="P11",
        name="Aashirvaad Atta 5kg",
        base_unit="bag",
        base_unit_plural="bags",
        pack_conversions={"dozen": 12},
        pack_conversions_display="n/a",
    ),
)

CATALOG_BY_SKU: Dict[str, Product] = {p.sku: p for p in CATALOG}

UNIT_ALIASES: Dict[str, str] = {
    "base": "base",
    "base_unit": "base",
    "unit": "base",
    "units": "base",
    "pcs": "base",
    "pc": "base",
    "piece": "base",
    "pieces": "base",
    "nos": "base",
    "no": "base",
    "packet": "packet",
    "packets": "packet",
    "pkt": "packet",
    "pkts": "packet",
    "pckt": "packet",
    "pckts": "packet",
    "pack": "pack",
    "packs": "pack",
    "pck": "pack",
    "bottle": "bottle",
    "bottles": "bottle",
    "btl": "bottle",
    "btls": "bottle",
    "bag": "bag",
    "bags": "bag",
    "thaili": "bag",
    "peti": "peti",
    "petis": "peti",
    "petti": "peti",
    "pti": "peti",
    "carton": "carton",
    "cartons": "carton",
    "ctn": "carton",
    "ctns": "carton",
    "crtn": "carton",
    "case": "case",
    "cases": "case",
    "cs": "case",
    "dozen": "dozen",
    "dozens": "dozen",
    "doz": "dozen",
    "dz": "dozen",
    "dzn": "dozen",
    "darjan": "dozen",
    "darzan": "dozen",
    "kg": "kg",
    "kgs": "kg",
    "kilo": "kg",
    "kilos": "kg",
    "kilogram": "kg",
    "kilograms": "kg",
    "g": "gram",
    "gm": "gram",
    "gms": "gram",
    "gram": "gram",
    "grams": "gram",
    "bori": "bori",
    "bora": "bori",
    "sack": "bori",
    "box": "box",
    "boxes": "box",
    "dabba": "box",
    "bundle": "bundle",
    "crate": "crate",
}

BASE_UNIT_SYNONYMS: Dict[str, Tuple[str, ...]] = {
    "packet": ("base", "packet", "pack"),
    "pack": ("base", "pack", "packet"),
    "bottle": ("base", "bottle"),
    "bag": ("base", "bag", "pack", "packet"),
    "kg": ("base", "kg"),
}


def format_product_label(sku: str) -> str:
    product = CATALOG_BY_SKU.get(sku)
    return product.format_label() if product else sku


def normalize_unit(raw_unit: Optional[str]) -> str:
    if not raw_unit:
        return "base"
    cleaned = re.sub(r"[^a-z0-9_]+", "", raw_unit.strip().lower())
    return UNIT_ALIASES.get(cleaned, cleaned or "unknown")


def convert_to_base_units(
    product: Product,
    quantity_value: float,
    raw_unit: Optional[str],
) -> Tuple[Optional[int | float], Optional[str]]:
    """
    Deterministically convert a parsed quantity & unit into the product's base unit.
    Returns (converted_quantity, error_reason). If error_reason is not None, the item
    must be routed to Human Review rather than guessed.
    """
    if quantity_value is None or quantity_value <= 0:
        return None, f"Missing or non-positive quantity for {product.name}"

    unit = normalize_unit(raw_unit)

    # Direct base unit match
    valid_base_synonyms = BASE_UNIT_SYNONYMS.get(product.base_unit, ("base", product.base_unit))
    if unit in valid_base_synonyms:
        converted = float(quantity_value)
    elif unit in product.pack_conversions:
        # Check if bulk container exists ONLY via explicit catalog vs unmapped n/a
        factor = product.pack_conversions[unit]
        converted = float(quantity_value) * factor
    elif unit in ("peti", "carton", "case", "box", "bori", "crate", "bundle"):
        return (
            None,
            f'Unit "{raw_unit}" cannot be converted: catalog specifies "Pack conversions: {product.pack_conversions_display}" for {product.name}.',
        )
    elif unit in ("kg", "gram") and product.base_unit != "kg":
        return (
            None,
            f'Ordered by weight ("{raw_unit}") for {product.name}, which is tracked per {product.base_unit}. Please confirm exact {product.base_unit} count.',
        )
    elif unit in ("packet", "pack", "bottle", "bag", "dozen") and product.base_unit == "kg":
        return (
            None,
            f'Unit "{raw_unit}" is incompatible with {product.name} (sold loose by kg).',
        )
    else:
        return (
            None,
            f'Unrecognized or unsupported unit "{raw_unit}" for {product.name} (base unit: {product.base_unit}).',
        )

    # Validate discrete vs fractional quantities
    if product.discrete_base_unit:
        if abs(converted - round(converted)) > 1e-6:
            return (
                None,
                f'Fractional base quantity ({converted:g} {product.base_unit_plural}) is invalid for discrete product {product.name}.',
            )
        return int(round(converted)), None

    # Loose weight product (Sugar): allow clean decimals up to 3 decimal places
    rounded = round(converted, 3)
    if abs(rounded - round(rounded)) < 1e-6:
        return int(round(rounded)), None
    return rounded, None


def catalog_as_dicts() -> list[dict]:
    return [
        {
            "sku": p.sku,
            "name": p.name,
            "label": p.format_label(),
            "base_unit": p.base_unit,
            "base_unit_plural": p.base_unit_plural,
            "pack_conversions": p.pack_conversions_display,
        }
        for p in CATALOG
    ]
