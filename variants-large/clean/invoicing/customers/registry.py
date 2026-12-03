"""The registry of customers a business serves."""

from collections.abc import Iterable, Iterator

from invoicing.core.errors import InvoicingError
from invoicing.customers.customer import Customer


class CustomerRegistry:
    """Customers by customer ID, in the order they were added."""

    def __init__(self, customers: Iterable[Customer] = ()) -> None:
        self._customers: dict[str, Customer] = {}
        for customer in customers:
            self.add(customer)

    def add(self, customer: Customer) -> None:
        """Add a customer. Raise InvoicingError if the customer ID is taken."""
        if customer.customer_id in self._customers:
            raise InvoicingError(f"registry already has a customer with ID {customer.customer_id}")
        self._customers[customer.customer_id] = customer

    def get(self, customer_id: str) -> Customer:
        """Return the customer with this ID. Raise InvoicingError if there is none."""
        try:
            return self._customers[customer_id.strip()]
        except KeyError:
            raise InvoicingError(f"no customer with ID {customer_id.strip()}") from None

    def find(self, name: str) -> tuple[Customer, ...]:
        """Return the customers whose name contains the text, ignoring case.

        The customers come back in the order they were added. Empty text
        matches every customer.
        """
        needle = name.strip().casefold()
        return tuple(customer for customer in self._customers.values() if needle in customer.name.casefold())

    def __contains__(self, customer_id: object) -> bool:
        return isinstance(customer_id, str) and customer_id.strip() in self._customers

    def __len__(self) -> int:
        return len(self._customers)

    def __iter__(self) -> Iterator[Customer]:
        return iter(self._customers.values())
