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
