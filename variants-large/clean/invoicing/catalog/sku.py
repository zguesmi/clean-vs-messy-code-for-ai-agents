"""SKUs: the codes that identify products."""

from collections.abc import Iterable


def normalize_sku(sku: str) -> str:
    """Return the SKU as stored: trimmed and in upper case.

    Every lookup and every comparison of SKUs goes through this function, so
    one rule decides when two codes mean the same product.
    """
    return sku.strip().upper()


def sku_prefix(sku: str) -> str:
    """Return the part of a SKU before its first hyphen, as the product family.

    "NB-01" belongs to the family "NB". A SKU without a hyphen is its own family.
    """
    return normalize_sku(sku).split("-", 1)[0]


def sku_suffix(sku: str) -> str:
    """Return the part of a SKU after its first hyphen, or an empty text when it has no hyphen."""
    normalized = normalize_sku(sku)
    return normalized.split("-", 1)[1] if "-" in normalized else ""


def next_sku(prefix: str, existing: Iterable[str], width: int = 2) -> str:
    """Return the next free SKU of a family: one more than the highest number the family has.

    SKUs of the family are those of the form PREFIX-NUMBER. Others, such as
    "NB-A5", do not count. The first SKU of a family ends in 01.

    Raises:
        ValueError: If the prefix is empty or has a hyphen.
    """
    family = normalize_sku(prefix).rstrip("-")
    if not family or "-" in family:
        raise ValueError(f"a family prefix must be one word, got {prefix!r}")
    highest = 0
    for sku in existing:
        suffix = sku_suffix(sku)
        if sku_prefix(sku) == family and suffix.isdigit():
            highest = max(highest, int(suffix))
    return f"{family}-{highest + 1:0{width}d}"


def group_by_family(skus: Iterable[str]) -> dict[str, list[str]]:
    """Group SKUs by family. Families and the SKUs inside them are in the order of first appearance, normalized."""
    families: dict[str, list[str]] = {}
    for sku in skus:
        normalized = normalize_sku(sku)
        families.setdefault(sku_prefix(normalized), []).append(normalized)
    return families
