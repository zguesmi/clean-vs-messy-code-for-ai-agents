"""Tax categories."""

from enum import Enum


class TaxCategory(Enum):
    """How a product is taxed.

    STANDARD and REDUCED use the rates of the customer's jurisdiction.
    ZERO is never taxed, whatever the jurisdiction.
    """

    STANDARD = "standard"
    REDUCED = "reduced"
    ZERO = "zero"

    @property
    def label(self) -> str:
        """The category as a capitalized word for documents: "Standard"."""
        return self.value.capitalize()

    @property
    def is_taxable(self) -> bool:
        """True for the categories that use the rates of a jurisdiction."""
        return self is not TaxCategory.ZERO


# What each category is for, in words that product managers use.
CATEGORY_DESCRIPTIONS = {
    TaxCategory.STANDARD: "Most goods and services.",
    TaxCategory.REDUCED: "Food, books, public transport and other goods that the law favors.",
    TaxCategory.ZERO: "Exports, some medical goods and other goods the law does not tax.",
}


def parse_category(text: str) -> TaxCategory:
    """Read a tax category from text. Case and spaces do not matter.

    Raises:
        ValueError: If the text names no category.
    """
    cleaned = text.strip().lower()
    for category in TaxCategory:
        if category.value == cleaned:
            return category
    names = ", ".join(category.value for category in TaxCategory)
    raise ValueError(f"unknown tax category {text.strip()!r}, expected one of {names}")


def describe_category(category: TaxCategory) -> str:
    """Return a sentence on what a category is for."""
    return CATEGORY_DESCRIPTIONS[category]
