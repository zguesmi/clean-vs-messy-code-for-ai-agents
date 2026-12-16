# 02: Full Clean Variant

**What to build:** Grow the Clean Variant into the full Subject App: a pure-Python invoicing library of roughly 1k LOC covering customers, line items, pricing, discounts, tax, and invoice totals, written to clean-code standards. It has no external runtime dependencies and a stable public API that both variants will share, with a full visible test suite that exercises only that API. The domain should have business rules worth duplicating and burying later (e.g. pricing rules used in several places).

**Blocked by:** 01

**Status:** resolved

- [x] Subject App covers customers, line items, pricing, discounts, tax, invoice totals
- [x] Roughly 1k LOC (800–1,500), no external runtime dependencies
- [x] Public API is explicit and documented, since the Messy Variant must preserve it exactly
- [x] Visible test suite covers the public API and passes
- [x] Task 1 still validates: its Hidden Tests fail on the untouched variant and pass with its reference solution (update the reference solution if needed)
- [x] Fake-agent harness smoke test still behaves as expected

## Comments

- The Subject App adds two areas beyond the spec's domain list: payment terms (due dates by tier, late fees) and plain-text rendering. They give ticket 03 more rules to duplicate and ticket 04 more places to plant bugs.
- The public API is listed in `variants/small-clean-codebase/invoicing/__init__.py`. `tests/test_public_api.py` pins exported names, parameter names, and the `InvoiceTotals` and `TaxLine` fields, so the Messy Variant cannot drift from it unnoticed.
- Task 1's reference solution is a full copy of `line_item.py` with the bulk discount added. Any later change to the variant's `line_item.py` must be repeated in the reference.
- Task 1 gained a Hidden Test where the order of bulk discount, coupon, and tax changes the total.
