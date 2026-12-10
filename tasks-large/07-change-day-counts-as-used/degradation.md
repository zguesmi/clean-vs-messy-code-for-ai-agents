# Degradation tested

Duplication. The Task changes Duplicated Rule R2, the used days of a partial billing period. The Messy Variant holds R2 in 4 Copies. The Clean Variant holds it once, in `days_used` in `subscriptions/proration.py`.

| Copy | Entry Point | Hidden Test |
|---|---|---|
| R2.1 | `Subscription.cancel` | `test_cancel_counts_the_change_day_as_used` |
| R2.2 | `Subscription.pause` | `test_pause_counts_the_change_day_as_used` |
| R2.3 | `Subscription.change_plan` | `test_plan_change_counts_the_change_day_as_used` |
| R2.4 | `deferred_revenue` | `test_deferred_revenue_counts_the_day_as_used` |

Every test changes a subscription on 11 April, in a 30-day period that costs 30.00. The new rule leaves 19 unused days, 19.00. The old rule leaves 20, 20.00. The cancel and pause tests check the credit note subtotal.

The Messy Variant has 5 more inline day counts that no Hidden Test reaches. They are not Copies, because no Entry Point of the table reaches them. They are `make_plan_change`, `_qc`, `credit_curve` and `explain_plan_change` in `subscriptions.py`, and `_earned_amount` in `reports.py`. Visible tests compare them with the Copies. A quote must match the change it quotes. Earned plus deferred revenue must add up to the price. So a Run on the Messy Variant passes only if it changes the 4 Copies and the 5 other day counts. The Messy reference changes all 9. The Clean reference changes only `days_used`.

`reference_misses_one_copy/messy` changes R2.1, R2.2 and R2.3 but not R2.4. It must fail only `test_deferred_revenue_counts_the_day_as_used`.
