# Does messy code make an AI coding agent work harder?

I wanted to know if messy code makes an AI coding agent work harder. So I gave Claude Code the same change requests on two variants of one app, one clean and one messy, and measured the cost and the work of each run.

All 100 runs passed on both variants. On messy code, a run cost 14% more and took 51% more turns. The extra cost came from business rules copied into several places.

## Experiment

The messy variant is the same invoicing app as the clean variant, written badly on purpose. It copies the same rule into several places and keeps code that nothing uses.

An AI coding agent, Claude Code 2.1.341 with the Sonnet 5.5 model, got the same 5 change requests on each variant. Each variant has about 13,500 lines. That is too much for the agent to read in full, so it must search. Each request ran 10 times on each variant, 100 runs in total. Every run started from a fresh copy of the app. The agent could read, search and edit files and run Python and pytest, nothing else. A run stopped after 40 model responses or 15 minutes. The agent did not see the local settings, memory or plugins of the machine. A run passed when the agent's change passed hidden tests that the agent never saw, and the existing tests still passed.

## Degradations

The messy variant differs from the clean one in 5 ways. `docs/degradations.md` lists each change, place by place. The file sits outside the app, so the agent never sees it.

- Flat structure. Clean has 13 folders of small files, one idea per file. Messy puts the same code in 7 large files.
- Long functions. In the messy variant, one function often does the work of several. For example, `_credit_inv` has 117 lines.
- Bad names. Names are short and unclear, such as `rnd`, `_c` and `d1`. Some names are wrong. `calc_reminder` returns the reminder level, not the fee.
- Copied rules. Messy writes each of 3 business rules out 4 times: how tax is rounded, how used days of a subscription are counted, and when an invoice is still unpaid. Clean holds each rule in one function.
- Unused code. Some functions look real, but nothing calls them. `renewal_price` is one. The real code is a private method with a short name.

Some things stay the same in both variants: the public functions and their parameters, the existing tests, the error messages and the rounding. No comment in the messy variant is wrong. Only the code is bad.

## Guarantees

Both variants export the same functions, pass the same tests and gave the same answers on 1,500 random cases. Messy has 12 copies, 4 for each of 3 rules. Breaking any one copy changes an answer, so every copy is in use. `docs/method.md` describes the checks.

## Results

All 100 runs passed, so messy code did not make the agent fail. It made the agent work harder. On the messy variant a run cost $0.310 on average, against $0.272 on the clean one, 14% more. Costs are estimates based on API prices. It took 29.4 turns against 19.5, 51% more. A turn is one tool call, plus 1 for the final answer.

The extra cost came from the copied rules.

![Average cost and turns per run, requests that change a copied rule against the other requests](reports/large/copied-rules-vs-other-tasks.png)

On the 3 requests that change a rule with 4 copies in the messy variant:

| Average per run | Clean | Messy | Difference |
|---|---|---|---|
| Cost | $0.336 | $0.409 | +22% |
| Turns | 21.5 | 40.4 | +88% |
| Time | 59.8 s | 80.5 s | +35% |

The agent found all 4 copies every time.

The same request costs a different amount each time, so a small gap can be luck. The next chart shows each request. The dot is the average of 10 runs. The band is one standard deviation on each side, which shows how far the runs typically fall from their average.

![Cost and turns per run for each request, clean against messy](reports/large/cost-and-turns-by-task.png)

I treat a gap as more than luck only when it is larger than the standard deviation of both variants. This is a rule of thumb, not a significance test. On the 3 copied-rule requests, the gap in turns passes this check every time. The gap in cost passes on 2 of 3. On tax rounding, messy cost 6% more, which can be luck.

The other 2 requests do not touch a copied rule. Together they cost 8% less on the messy variant, but they disagree. One cost 14% more, a gap that can be luck. The other cost 16% less. I do not know why. So this experiment shows that copied rules cost more. It does not show that every kind of mess does.

The unused code fooled the agent only partly. In 6 of 10 runs of one request it edited an unused function as well as the real one, but it never edited only the unused one.

I also ran 100 runs with 5 other requests on a small copy of the app, about 900 lines. All passed. Messy cost 19% more there too, but it took 22% fewer turns.

The results rest on one agent, one model and 10 runs per request and variant. `docs/findings.md` has the full tables and limits.

## Conclusion

If an agent works on your code, start with the copied rules. Put each business rule in one function. In this experiment, a change to a rule with 4 copies took 88% more turns and cost 22% more than the same change to a rule in one function.

Passing tests did not show this difference, because every run passed. To see it in your own project, record the cost and the turns of each run.

The code of both variants, the tasks, the raw data and the diff of every run are in [the repo](https://github.com/zguesmi/messy-code-llm-evaluation).
