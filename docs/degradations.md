# Degradations in the Messy Variant

The Messy Variant in `variants/messy/` is the Clean Variant with five Degradations applied to its internals. The public API is the same: the package root exports the same names, with the same signatures and dataclass fields. The visible test suite is a byte-identical copy and passes on both variants.

This file lives outside `variants/` because the harness copies the whole variant directory into the Run's working copy. The agent must not see it.

## Flat structure

The Clean Variant has 12 modules, one per concept. The Messy Variant has 3 modules plus `__init__.py`:

- `utils.py` holds the money helpers from `money.py`.
- `models.py` holds the contents of `errors.py`, `customer.py`, `tax.py`, `catalog.py`, `pricing.py`, `line_item.py`, `discounts.py` and the result types from `totals.py`.
- `invoice.py` holds `Invoice`, the totals calculation from `totals.py`, the rules from `payment_terms.py` and `render_invoice` from `render.py`.

`__init__.py` re-exports every public name from these modules and keeps the Clean Variant's docstring.

## God functions

- `Invoice._calc` in `invoice.py` does the whole totals calculation in one 70-line method: subtotal, tier discount, coupon discount, the split of the net amount over tax categories, and tax per category. In the Clean Variant this is `calculate_totals` plus four helpers in `totals.py` and calls to `tier_discount` and `Coupon.discount_for`.
- `render_invoice` in `invoice.py` builds the header, the item rows and the summary in one function. In the Clean Variant the same work is split over eight helper functions in `render.py`.

## Bad names

- Money helpers: `rnd`, `dec`, `fmt` and `pct` replace `round_to_cents`, `to_decimal`, `format_amount` and `_percent`.
- `Invoice` attributes: `_c`, `_dt`, `_num`, `_tt`, `_items` and `_cp` replace `_customer`, `_issue_date`, `_number`, `_tax_table`, `_line_items` and `_coupon`.
- Locals in `Invoice._calc`: `sub`, `r`, `d1`, `d2`, `tl`, `data`, `tmp` and `left`.
- Locals in validation code: `c`, `n`, `s`, `p`, `x`, `m`, `k2` and `cid`.
- `get_discount` returns a rate, not a discount amount.
- Storage attributes `_data` in `TaxTable` and `_items` in `Catalog`.

## Duplication

- The line total `rnd(li.unit_price * li.quantity)` appears in `LineItem.total` and three more times inline: twice in `Invoice._calc` and once in `render_invoice`.
- Tier discount rates are in `get_discount` and again in an if/else chain in `Invoice._calc`.
- Payment terms days are in `Invoice.payment_terms_days` and again in a dict in `Invoice.due_date`.
- The coupon discount rule is in `Coupon.discount_for` and again in `Invoice._calc`.
- The coupon expiry check is in `Coupon.is_expired_on` and again in `Invoice.apply_coupon`.
- The late fee formula is in `Invoice.late_fee_on` and again in `Invoice.amount_due_on`.
- The rate per tax category is in `TaxRates.rate_for` and again in `Invoice._calc`.
- SKU normalization, `.strip().upper()`, is written out in `Product`, `Catalog.get`, `Catalog.__contains__` and `PriceList`. The Clean Variant has one `normalize_sku` function.
- The jurisdiction key "country-region" is built in `TaxTable.rates_for`, `TaxTable.covers` and `render_invoice`.
- The "is this customer taxed" check is in `Invoice.__init__` and again in `Invoice._calc`.

## Dead code

Nothing calls these:

- In `utils.py`: `to_cents`, `from_cents`, `parse_amount` and `check_positive`.
- In `models.py`: `calc_tax`, which taxes one amount with the rates of an address, the constant `EU_COUNTRIES` and the method `TaxTable._add`.
- In `invoice.py`: the constant `MAX_LINES`, the method `Invoice._get_subtotal` and the function `render_html`.

Dead code follows the current rules. It holds no stale rates or stale behavior.

## What did not change

- No comment is misleading. The docstrings of public classes and methods are the same as in the Clean Variant. Module docstrings went away with the modules they belonged to.
- Error types, error messages and rounding are the same. Before the commit, a one-off script, not kept in the repo, ran 3,000 random invoices through both variants. It compared every result, error and rendered text. The outputs matched after module paths and object addresses were removed from object reprs.
