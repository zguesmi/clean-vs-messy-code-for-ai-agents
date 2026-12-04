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

Every class has a short machine-readable code, in its code attribute. Programs
that show errors to people or log them group by the code. error_code returns
the code of any exception, and describe_error returns it with the message.
"""


class InvoicingError(ValueError):
    """Base class for every error this library raises on purpose."""

    code = "invoicing"


class UnknownProductError(InvoicingError, KeyError):
    """A catalog has no product with the requested SKU."""

    code = "unknown_product"

    def __str__(self) -> str:
        # KeyError quotes its message; show it plainly like other errors.
        return str(self.args[0]) if self.args else ""


class DuplicateProductError(InvoicingError):
    """A catalog already has a product with the same SKU."""

    code = "duplicate_product"


class UnknownJurisdictionError(InvoicingError):
    """The tax table has no rates for a customer's address."""

    code = "unknown_jurisdiction"


class CouponError(InvoicingError):
    """A coupon cannot be applied to a document."""

    code = "coupon"


class OrderError(InvoicingError):
    """An order cannot change as requested.

    Raised for edits to a confirmed order, status changes that are not
    allowed, orders that fail validation, and shipments of goods that were
    not ordered or are already shipped.
    """

    code = "order"


class CreditLimitError(InvoicingError):
    """An order is above the credit limit of its customer."""

    code = "credit_limit"


class CreditNoteError(InvoicingError):
    """A credit note cannot be built or credits more than the invoice allows."""

    code = "credit_note"


class SubscriptionError(InvoicingError):
    """A subscription cannot change as requested, or cannot be billed on a day."""

    code = "subscription"


class PaymentError(InvoicingError):
    """The ledger cannot record a document or a payment."""

    code = "payment"


class InvoiceError(InvoicingError):
    """An invoice cannot change as requested.

    Raised for edits to an invoice that is final or void, and for status
    changes that are not allowed.
    """

    code = "invoice"


# Every error class of the library, in the order of the hierarchy above.
ALL_ERRORS = (
    InvoicingError,
    UnknownProductError,
    DuplicateProductError,
    UnknownJurisdictionError,
    CouponError,
    OrderError,
    CreditLimitError,
    CreditNoteError,
    SubscriptionError,
    PaymentError,
    InvoiceError,
)


def error_codes() -> dict[str, type[InvoicingError]]:
    """Return every error code with its class, in the order of the hierarchy."""
    return {error.code: error for error in ALL_ERRORS}


def error_code(error: BaseException) -> str:
    """Return the code of an exception.

    Errors of the library give their own code. Any other ValueError gives
    "invalid_value", any TypeError "invalid_type", and everything else "unexpected".
    """
    if isinstance(error, InvoicingError):
        return error.code
    if isinstance(error, ValueError):
        return "invalid_value"
    if isinstance(error, TypeError):
        return "invalid_type"
    return "unexpected"


def describe_error(error: BaseException) -> str:
    """Return an exception as "code: message", for logs and for messages to people."""
    return f"{error_code(error)}: {error}"
