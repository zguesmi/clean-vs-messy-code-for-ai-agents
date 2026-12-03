"""SKUs: the codes that identify products."""


def normalize_sku(sku: str) -> str:
    """Return the SKU as stored: trimmed and in upper case.

    Every lookup and every comparison of SKUs goes through this function, so
    one rule decides when two codes mean the same product.
    """
    return sku.strip().upper()
