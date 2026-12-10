# Degradation tested

Duplication. The Task changes Duplicated Rule R3, the check that an invoice is still open. The Messy Variant holds R3 in 4 Copies. The Clean Variant holds it once, in `is_open` in `payments/balances.py`.

| Copy | Entry Point | Hidden Test |
|---|---|---|
| R3.1 | `Ledger.open_invoices` | `test_open_invoices_leave_out_small_leftovers` |
| R3.2 | `aging_report` | `test_aging_report_leaves_out_small_leftovers` |
| R3.3 | `reminders_due` | `test_no_reminder_for_a_small_leftover` |
| R3.4 | `customer_statement`, its `open_items` | `test_statement_lists_no_small_leftover_as_open` |

Every test uses the same ledger. INV-1 has 0.99 left and must not count as open. INV-2 has exactly 1.00 left and must stay open. The first catches a Run that does nothing. The second catches a threshold above 1.00 or a check with "greater than". The statement test also checks that the closing balance keeps the 0.99.

The Messy Variant has 12 more inline open checks that no Hidden Test reaches. `docs/degradations.md` lists them. They are not Copies. No visible test ties them to the Copies, so the Messy reference changes only the 4 Copies. The Clean reference changes `is_open`, which changes every caller.

`reference_misses_one_copy/messy` changes R3.1, R3.2 and R3.3 but not R3.4. It must fail only `test_statement_lists_no_small_leftover_as_open`.
