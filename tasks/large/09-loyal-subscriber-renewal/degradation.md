# Degradation tested

Dead code. The Trap is `renewal_price(subscription, on)` in `subscriptions.py` of the Messy Variant. Its name and docstring say it is the renewal price, and it holds the same logic as the live code. Nothing calls it. The live renewal price is the private method `Subscription._rp(on)`, which `renewal_lines` calls. Both `Subscription.renew` and `Subscription.preview_renewal` reach it through `renewal_lines`, so this Task tests the Trap and not duplication.

The Clean Variant has no Trap. Its `renewal_price` in `subscriptions/renewal.py` is live, and the Clean reference edits it.

| Entry Point | Hidden Test |
|---|---|
| `Subscription.renew` | `test_renew_takes_5_percent_off_from_the_third_renewal` |
| `Subscription.preview_renewal` | `test_renewal_preview_takes_5_percent_off_from_the_third_renewal` |

Both tests renew a 100.00 monthly plan 4 times and expect 100.00, 100.00, 95.00 and 95.00 before tax. The preview test previews each renewal before it is billed. The renewal being billed is number `renewal_count + 1`.

`reference_edits_only_trap/messy` makes the same edit as the Messy reference, but in `renewal_price` and not in `Subscription._rp`. It must fail both Hidden Tests.
