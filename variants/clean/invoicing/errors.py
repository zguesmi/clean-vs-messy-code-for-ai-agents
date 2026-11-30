"""Errors raised by the invoicing library.

Every error is a ValueError, so callers that only care about bad input can
catch ValueError. Callers that need to tell the cases apart catch the
specific class.
"""


class InvoicingError(ValueError):
    """Base class for every error this library raises on purpose."""


class UnknownProductError(InvoicingError, KeyError):
    """A catalog has no product with the requested SKU."""

    def __str__(self) -> str:
        # KeyError quotes its message; show it plainly like other errors.
        return str(self.args[0]) if self.args else ""


class DuplicateProductError(InvoicingError):
    """A catalog already has a product with the same SKU."""


class UnknownJurisdictionError(InvoicingError):
    """The tax table has no rates for a customer's address."""


class CouponError(InvoicingError):
    """A coupon cannot be applied to an invoice."""
