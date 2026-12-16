# Does messy code make an AI coding agent work harder?

I wanted to know if messy code makes an AI coding agent work harder. So I gave Claude Code the same change requests on two variants of one app, one clean and one messy, and measured the cost and the work of each run.

All 100 runs passed on both variants. On messy code, a run cost 14% more and took 51% more turns.

## Experiment

The messy variant is the same invoicing app as the clean variant, written badly on purpose. It has long functions, unclear names, repeated code and code that nothing uses.

An AI coding agent, Claude Code 2.1.341 with the Sonnet 5.5 model, got the same 5 change requests on each variant. Each variant has about 13,500 lines. That is too much for the agent to read in full, so it must search. Each request ran 10 times on each variant, 100 runs in total. Every run started from a fresh copy of the app. The agent could read, search and edit files and run Python and pytest, nothing else. A run stopped after 40 model responses or 15 minutes. The agent did not see the local settings, memory or plugins of the machine. A run passed when the agent's change passed hidden tests that the agent never saw, and the existing tests still passed.

## Degradations

The messy variant differs from the clean one in 5 ways. `docs/degradations.md` lists each change, place by place. The file sits outside the app, so the agent never sees it.

- Flat structure. Clean has 13 folders of small files, one idea per file. Messy puts the same code in 7 large files.
- Long functions. In the messy variant, one function often does the work of several. For example, `_credit_inv` has 117 lines.
- Bad names. Names are short and unclear, such as `rnd`, `_c` and `d1`. Some names are wrong. `calc_reminder` returns the reminder level, not the fee.
- Repeated code. Messy writes some business rules out in several places. Clean holds each rule in one function.
- Unused code. Some functions look real, but nothing calls them. `renewal_price` is one. The real code is a private method with a short name.

Some things stay the same in both variants: the public functions and their parameters, the existing tests, the error messages and the rounding. No comment in the messy variant is wrong. Only the code is bad.

### The same code, clean and messy

This is one of the 5 requests, word for word:

> Our tax adviser says tax must be rounded to the nearest cent with ties going to the even cent, so 0.285 becomes 0.28 and 0.275 becomes 0.28. Today we round ties up. Change this everywhere we calculate tax.

This is the code for tax in the clean variant:

```python
for category, taxable_amount in split_net(category_subtotals, net).items():
    rate = rates.rate_for(category)
    if rate > 0:
        lines.append(TaxLine(category, rate, taxable_amount, round_to_cents(taxable_amount * rate)))
```

This is the same step in the messy variant, for orders. It sits deep inside a long method:

```python
if c2 is TaxCategory.STANDARD:
    p = rts.standard
elif c2 is TaxCategory.REDUCED:
    p = rts.reduced
else:
    p = ZERO
if p > 0:
    res.append(TaxLine(c2, p, basis, (basis * p).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)))
```

## Guarantees

Both variants export the same functions, pass the same tests and gave the same answers on 1,500 random cases. `docs/method.md` describes the checks.

## Results

All 100 runs passed, so messy code did not make the agent fail. It made the agent work harder. On the messy variant a run cost $0.310 on average, against $0.272 on the clean one, 14% more. Costs are estimates based on API prices. It took 29.4 turns against 19.5, 51% more. A turn is one tool call, plus 1 for the final answer.

![Average results per run, clean against messy](reports/large/overall-averages.png)

The next chart shows the average tokens and turns for each request.

![Average tokens and turns per run for each request on the large app, clean against messy](reports/large/tokens-and-turns-by-task.png)

Messy code took more turns on 4 of 5 requests and cost more on the same 4. On one request, the renewal discount, messy code cost 16% less and took 41% fewer turns. I do not know why.

The same request costs a different amount each time, so a small gap can be luck. I treat a gap as more than luck only when it is larger than the standard deviation of both variants. This is a rule of thumb, not a significance test. The gap in turns passes this check on all 5 requests. The gap in cost passes on 3: messy cost more on 2 of them and less on the renewal discount.

The unused code fooled the agent only partly. In 6 of 10 runs of one request it edited an unused function as well as the real one, but it never edited only the unused one.

I also ran 100 runs with 5 other requests on a small copy of the app, about 900 lines. All passed. Messy cost 19% more there too, but it took 22% fewer turns.

![Average tokens and turns per run for each request on the small app, clean against messy](reports/small/tokens-and-turns-by-task.png)

The messy variant has all 5 problems at once, so I cannot say how much each one adds. Part of the extra work is built in, because some requests must change more places in the messy code.

The results rest on one agent, one model and 10 runs per request and variant. `docs/findings.md` has the full tables and limits.

## Conclusion

Messy code did not stop the agent. It made the average change cost more, by 14% on the large app and 19% on the small one. The effect is not the same for every change, and one request was cheaper on messy code.

Passing tests did not show this difference, because every run passed. To see it in your own project, record the cost and the turns of each run.

The code of both variants, the tasks, the raw data and the diff of every run are in [the repo](https://github.com/zguesmi/messy-code-llm-evaluation).
