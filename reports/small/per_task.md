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
| 01-bulk-discount | 0.204 ± 0.039 (0.145 to 0.285, n=10) | 0.202 ± 0.044 (0.132 to 0.278, n=10) |
| 02-platinum-tier | 0.190 ± 0.033 (0.166 to 0.279, n=10) | 0.218 ± 0.033 (0.140 to 0.255, n=10) |
| 03-product-code-matching | 0.132 ± 0.026 (0.105 to 0.198, n=10) | 0.184 ± 0.034 (0.107 to 0.219, n=10) |
| 04-zero-rated-discount-tax | 0.177 ± 0.021 (0.143 to 0.212, n=10) | 0.217 ± 0.013 (0.202 to 0.239, n=10) |
| 05-late-fee-after-due-date | 0.075 ± 0.011 (0.064 to 0.092, n=10) | 0.109 ± 0.023 (0.075 to 0.162, n=10) |
| All tasks | 0.156 ± 0.054 (0.064 to 0.285, n=50) | 0.186 ± 0.051 (0.075 to 0.278, n=50) |

## Tool calls per run

| Task | Clean | Messy |
| --- | --- | --- |
| 01-bulk-discount | 29.2 ± 5.2 (19.0 to 38.0, n=10) | 17.3 ± 4.3 (10.0 to 23.0, n=10) |
| 02-platinum-tier | 25.5 ± 2.2 (21.0 to 28.0, n=10) | 23.0 ± 6.2 (6.0 to 28.0, n=10) |
| 03-product-code-matching | 21.0 ± 5.1 (12.0 to 28.0, n=10) | 20.4 ± 6.5 (4.0 to 27.0, n=10) |
| 04-zero-rated-discount-tax | 18.6 ± 3.0 (12.0 to 23.0, n=10) | 9.8 ± 0.8 (8.0 to 11.0, n=10) |
| 05-late-fee-after-due-date | 5.8 ± 3.4 (4.0 to 13.0, n=10) | 6.8 ± 2.0 (4.0 to 10.0, n=10) |
| All tasks | 20.0 ± 8.9 (4.0 to 38.0, n=50) | 15.5 ± 7.6 (4.0 to 28.0, n=50) |

## Files read per run

| Task | Clean | Messy |
| --- | --- | --- |
| 01-bulk-discount | 12.8 ± 3.5 (9.0 to 19.0, n=10) | 4.9 ± 1.7 (2.0 to 7.0, n=10) |
| 02-platinum-tier | 10.8 ± 1.1 (9.0 to 12.0, n=10) | 5.4 ± 1.9 (0.0 to 6.0, n=10) |
| 03-product-code-matching | 7.0 ± 1.4 (5.0 to 9.0, n=10) | 4.0 ± 1.6 (0.0 to 5.0, n=10) |
| 04-zero-rated-discount-tax | 10.0 ± 3.3 (2.0 to 15.0, n=10) | 1.9 ± 0.3 (1.0 to 2.0, n=10) |
| 05-late-fee-after-due-date | 1.1 ± 2.4 (0.0 to 7.0, n=10) | 0.5 ± 0.7 (0.0 to 2.0, n=10) |
| All tasks | 8.3 ± 4.8 (0.0 to 19.0, n=50) | 3.3 ± 2.3 (0.0 to 7.0, n=50) |

## Searches per run

| Task | Clean | Messy |
| --- | --- | --- |
| 01-bulk-discount | n/a | n/a |
| 02-platinum-tier | n/a | n/a |
| 03-product-code-matching | n/a | n/a |
| 04-zero-rated-discount-tax | n/a | n/a |
| 05-late-fee-after-due-date | n/a | n/a |
| All tasks | n/a | n/a |

Cost, tool call, files read and search cells show the mean ± the sample standard deviation, then min to max and n, the number of runs that recorded the value.

Warning: All 100 runs with files_read use the old count. Runs before commit 8c8ce30 counted only Read calls, so their files_read is lower than in later results.
