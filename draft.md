## Experiment

The messy version is the same invoicing app as the clean version, written badly on purpose. It copies the same rule into several places and keeps code that nothing uses.

An AI coding agent, Claude Code 2.1.341 with the Sonnet 5.5 model, got the same 5 change requests on each version. Each version has about 13,500 lines. That is too much for the agent to read in full, so it must search. Each request ran 10 times on each version, 100 runs in total. Every run started from a fresh copy of the app. The agent could read, search and edit files and run Python and pytest, nothing else. A run stopped after 40 model responses or 15 minutes. The agent did not see the local settings, memory or plugins of the machine. A run passed when the agent's change passed hidden tests that the agent never saw, and the existing tests still passed.

## Degradations

The messy version differs from the clean one in 5 ways. `docs/degradations.md` lists each change, place by place. The file sits outside the app, so the agent never sees it.

- Flat structure. Clean has 13 folders of small files, one idea per file. Messy puts the same code in 7 large files.
- Long functions. In the messy version, one function often does the work of several. For example, `_credit_inv` has 117 lines.
- Bad names. Names are short and unclear, such as `rnd`, `_c` and `d1`. Some names are wrong. `calc_reminder` returns the reminder level, not the fee.
- Copied rules. Messy writes each of 3 business rules out 4 times: how tax is rounded, how used days of a subscription are counted, and when an invoice is still unpaid. Clean holds each rule in one function.
- Unused code. Some functions look real, but nothing calls them. `renewal_price` is one. The real code is a private method with a short name.

Some things stay the same in both versions: the public functions and their parameters, the existing tests, the error messages and the rounding. No comment in the messy version is wrong. Only the code is bad.

## Guarantees

Both versions export the same functions, pass the same tests and gave the same answers on 1,500 random cases. Messy has 12 copies, 4 for each of 3 rules. Breaking any one copy changes an answer, so every copy is in use. `docs/method.md` describes the checks.

## Results

![Cost and turns per run for each request, clean against messy](reports/large/conclusion.png)

All 100 runs passed, so messy code did not make the agent fail. It made the agent work harder. On the messy version a run cost $0.310 on average, against $0.272 on the clean one, 14% more. Costs are estimates based on API prices. It took 29.4 turns against 19.5, 51% more. A turn is one tool call, plus 1 for the final answer.

The extra cost came from the copied rules. On the 3 requests that change a rule with 4 copies in the messy version:

| Average per run | Clean | Messy | Difference |
|---|---|---|---|
| Cost | $0.336 | $0.409 | +22% |
| Turns | 21.5 | 40.4 | +88% |
| Time | 59.8 s | 80.5 s | +35% |

The agent found all 4 copies every time.

The other 2 requests do not touch a copied rule. Together they cost 8% less on the messy version, but they disagree. One cost 14% more, a gap within the normal spread between runs. The other cost 16% less. We do not know why. So this experiment shows that copied rules cost more. It does not show that every kind of mess does.

The unused code fooled the agent only partly. In 6 of 10 runs of one request it edited an unused function as well as the real one, but it never edited only the unused one.

We also ran 100 runs with 5 other requests on a small version of the app, about 900 lines. All passed. Messy cost 19% more there too, but it took 22% fewer turns.

The results rest on one agent, one model and 10 runs per request and version. `docs/findings.md` has the full tables and limits.
