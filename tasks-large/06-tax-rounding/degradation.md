# Degradation tested

Duplication. The Task changes Duplicated Rule R1, the tax on one tax category. The Messy Variant holds R1 in 4 Copies. The Clean Variant holds it once, in `tax_lines` in `tax/calculation.py`.

| Copy | Entry Point | Hidden Test |
|---|---|---|
| R1.1 | `Invoice.totals` | `test_invoice_tax_rounds_ties_to_even` |
| R1.2 | `credit_invoice`, then `CreditNote.totals` | `test_credit_note_tax_rounds_ties_to_even` |
| R1.3 | `Order.totals` | `test_order_tax_rounds_ties_to_even` |
| R1.4 | `Subscription.preview_renewal` | `test_renewal_preview_tax_rounds_ties_to_even` |

Each test has two ties. 1.50 at 19% is 0.285 and must round down to 0.28. 2.50 at 7% is 0.175 and must round up to 0.18. Rounding ties up fails the first. Rounding ties down, or cutting off the third decimal, fails the second.

`reference_misses_one_copy/messy` changes R1.1, R1.2 and R1.3 but not R1.4. It must fail only `test_renewal_preview_tax_rounds_ties_to_even`.
