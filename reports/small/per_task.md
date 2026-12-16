## Success rate

| Task | Clean | Messy |
| --- | --- | --- |
| 01-bulk-discount | 100% (10/10) | 100% (10/10) |
| 02-platinum-tier | 100% (10/10) | 100% (10/10) |
| 03-product-code-matching | 100% (10/10) | 100% (10/10) |
| 04-zero-rated-discount-tax | 100% (10/10) | 100% (10/10) |
| 05-late-fee-after-due-date | 100% (10/10) | 100% (10/10) |
| All tasks | 100% (50/50) | 100% (50/50) |

## Cost per run in USD

| Task | Clean | Messy |
| --- | --- | --- |
| 01-bulk-discount | 0.204 (0.145 to 0.285, sd 0.039, n=10) | 0.202 (0.132 to 0.278, sd 0.044, n=10) |
| 02-platinum-tier | 0.190 (0.166 to 0.279, sd 0.033, n=10) | 0.218 (0.140 to 0.255, sd 0.033, n=10) |
| 03-product-code-matching | 0.132 (0.105 to 0.198, sd 0.026, n=10) | 0.184 (0.107 to 0.219, sd 0.034, n=10) |
| 04-zero-rated-discount-tax | 0.177 (0.143 to 0.212, sd 0.021, n=10) | 0.217 (0.202 to 0.239, sd 0.013, n=10) |
| 05-late-fee-after-due-date | 0.075 (0.064 to 0.092, sd 0.011, n=10) | 0.109 (0.075 to 0.162, sd 0.023, n=10) |
| All tasks | 0.156 (0.064 to 0.285, sd 0.054, n=50) | 0.186 (0.075 to 0.278, sd 0.051, n=50) |

## Turns per run

| Task | Clean | Messy |
| --- | --- | --- |
| 01-bulk-discount | 30.2 (20.0 to 39.0, sd 5.2, n=10) | 18.3 (11.0 to 24.0, sd 4.3, n=10) |
| 02-platinum-tier | 26.5 (22.0 to 29.0, sd 2.2, n=10) | 24.0 (7.0 to 29.0, sd 6.2, n=10) |
| 03-product-code-matching | 22.0 (13.0 to 29.0, sd 5.1, n=10) | 21.4 (5.0 to 28.0, sd 6.5, n=10) |
| 04-zero-rated-discount-tax | 19.6 (13.0 to 24.0, sd 3.0, n=10) | 10.8 (9.0 to 12.0, sd 0.8, n=10) |
| 05-late-fee-after-due-date | 6.8 (5.0 to 14.0, sd 3.4, n=10) | 7.8 (5.0 to 11.0, sd 2.0, n=10) |
| All tasks | 21.0 (5.0 to 39.0, sd 8.9, n=50) | 16.5 (5.0 to 29.0, sd 7.6, n=50) |

## Files read per run

| Task | Clean | Messy |
| --- | --- | --- |
| 01-bulk-discount | 12.8 (9.0 to 19.0, sd 3.5, n=10) | 4.9 (2.0 to 7.0, sd 1.7, n=10) |
| 02-platinum-tier | 10.8 (9.0 to 12.0, sd 1.1, n=10) | 5.4 (0.0 to 6.0, sd 1.9, n=10) |
| 03-product-code-matching | 7.0 (5.0 to 9.0, sd 1.4, n=10) | 4.0 (0.0 to 5.0, sd 1.6, n=10) |
| 04-zero-rated-discount-tax | 10.0 (2.0 to 15.0, sd 3.3, n=10) | 1.9 (1.0 to 2.0, sd 0.3, n=10) |
| 05-late-fee-after-due-date | 1.1 (0.0 to 7.0, sd 2.4, n=10) | 0.5 (0.0 to 2.0, sd 0.7, n=10) |
| All tasks | 8.3 (0.0 to 19.0, sd 4.8, n=50) | 3.3 (0.0 to 7.0, sd 2.3, n=50) |

## Searches per run

| Task | Clean | Messy |
| --- | --- | --- |
| 01-bulk-discount | n/a | n/a |
| 02-platinum-tier | n/a | n/a |
| 03-product-code-matching | n/a | n/a |
| 04-zero-rated-discount-tax | n/a | n/a |
| 05-late-fee-after-due-date | n/a | n/a |
| All tasks | n/a | n/a |

Cost, turn, files read and search cells show the mean, then min to max, the sample standard deviation and n, the number of runs that recorded the value.

Warning: All 100 runs with files_read use the old count. Runs before commit 8c8ce30 counted only Read calls, so their files_read is lower than in later results.
