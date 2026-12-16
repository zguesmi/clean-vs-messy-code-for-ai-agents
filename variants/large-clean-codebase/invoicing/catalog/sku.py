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


def ean13_check_digit(first_twelve: str) -> int:
    """Return the check digit for the first twelve digits of an EAN-13 barcode.

    The digits are weighted 1 and 3 from the left. The check digit brings
    their sum up to a multiple of ten.

    Raises:
        ValueError: If the text is not twelve digits.
    """
    if len(first_twelve) != 12 or not first_twelve.isascii() or not first_twelve.isdigit():
        raise ValueError(f"expected twelve digits, got {first_twelve!r}")
    total = sum(int(digit) * (3 if index % 2 else 1) for index, digit in enumerate(first_twelve))
    return (10 - total % 10) % 10


def is_valid_ean13(code: str) -> bool:
    """Return True if the text is thirteen digits whose last digit is the right check digit. Spaces are ignored."""
    digits = "".join(code.split())
    return len(digits) == 13 and digits.isascii() and digits.isdigit() and ean13_check_digit(digits[:12]) == int(digits[12])


def suggest_sku(name: str, existing: Iterable[str], width: int = 2) -> str:
    """Suggest a SKU for a new product from its name, such as "NB-03" for "Notebook A5".

    The family is the first two letters of the first word of the name, in
    upper case, or the whole word when it is shorter. The number follows the
    highest number the family already has, as next_sku works it out.

    Raises:
        ValueError: If the name has no letters.
    """
    letters = [word for word in "".join(char if char.isalpha() else " " for char in name).split()]
    if not letters:
        raise ValueError(f"cannot make a SKU from the name {name!r}")
    return next_sku(letters[0][:2].upper(), existing, width)
