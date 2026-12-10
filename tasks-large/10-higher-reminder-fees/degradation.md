# Degradation tested

Misleading name. In the Messy Variant `calc_reminder(inv, on)` in `payments.py` returns the dunning level, not anything about the fee. The fee table that `reminders_due` uses is inline in `reminders_due`. Next to them sit `REMINDER_FEES` and `reminder_fee(level)`, which look like the fee rule but which `reminders_due` does not use. They serve the reminder history and `ReminderStep`.

The Clean Variant has no Trap. Its `reminders_due` in `payments/dunning.py` gets the level from `dunning_level` and the fee from `reminder_fee`, which reads `REMINDER_FEES`. The Clean reference edits `REMINDER_FEES`. The Messy reference edits the inline table and `REMINDER_FEES`, so the other callers of `reminder_fee` agree with the reminders.

| Entry Point | Hidden Test |
|---|---|
| `reminders_due`, the `fee` of the level 1 `Reminder` | `test_first_reminder_stays_free` |
| `reminders_due`, the `fee` of the level 2 `Reminder` | `test_second_reminder_costs_7_50` |
| `reminders_due`, the `fee` of the level 3 `Reminder` | `test_final_notice_costs_15_00` |

The ledger holds 3 invoices that are 5, 20 and 30 days overdue on the test day, one per level. The level 1 test passes on the untouched variants. It catches a Run that charges for the first reminder.

`reference_edits_only_trap/messy` edits only `REMINDER_FEES`. It must fail the level 2 and level 3 tests. `calc_reminder` returns the level, so a fee edit there alone would change the level and break the visible tests. The edit to `REMINDER_FEES` is the wrong edit that the fee-like names invite.
