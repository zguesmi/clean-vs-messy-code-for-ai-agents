"""Errors raised by the invoicing library.

Every error is a ValueError, so callers that only care about bad input can
catch ValueError. Callers that need to tell the cases apart catch the
specific class.

The hierarchy is flat on purpose. Each class names the area that raised it:

    InvoicingError
        UnknownProductError    catalog lookups
        DuplicateProductError  catalog additions
        UnknownJurisdictionError  tax lookups
        CouponError            coupons
        OrderError             orders, shipments and fulfillment
        CreditLimitError       orders above the customer's credit limit
        CreditNoteError        credit notes and crediting
        SubscriptionError      subscriptions and plan changes
        PaymentError           ledger postings and allocations
        InvoiceError           invoices that are final or void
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
    """A coupon cannot be applied to a document."""


class OrderError(InvoicingError):
    """An order cannot change as requested.

    Raised for edits to a confirmed order, status changes that are not
    allowed, orders that fail validation, and shipments of goods that were
    not ordered or are already shipped.
    """


class CreditLimitError(InvoicingError):
    """An order is above the credit limit of its customer."""


class CreditNoteError(InvoicingError):
    """A credit note cannot be built or credits more than the invoice allows."""


class SubscriptionError(InvoicingError):
    """A subscription cannot change as requested, or cannot be billed on a day."""


class PaymentError(InvoicingError):
    """The ledger cannot record a document or a payment."""


class InvoiceError(InvoicingError):
    """An invoice cannot change as requested.

    Raised for edits to an invoice that is final or void, and for status
    changes that are not allowed.
    """
