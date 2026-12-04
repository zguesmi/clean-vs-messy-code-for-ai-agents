"""SKUs: the codes that identify products."""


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
