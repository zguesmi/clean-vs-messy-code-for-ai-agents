# Does messy code make an AI coding agent work harder?

I watched [Matt Pocock and Uncle Bob](https://youtu.be/zcLPGC-tvgk?t=632) discuss how bad code affects AI coding agents. Do the "clean code" rules we apply for humans still matter when an agent writes the code? I wanted numbers, so I ran an experiment.

I gave Claude the same change requests on two variants of one app, one clean and one messy. On messy code, a run costs 14% more and makes 54% more tool calls.

## The experiment

The codebase is a basic invoicing app of about 13,500 lines of Python. Both variants export the same functions, pass the same tests and gave the same answers on 1,500 random cases. I made the messy one worse on purpose, in 5 ways:

- **Flat structure**, with unstructured modules and large files.
- **Long functions** that each do the work of several smaller ones.
- **Ambiguous or inaccurate names** for variables and functions, such as `rnd`, `_c` and `d1`.
- **Repeated code** that defines the same business rule in multiple places.
- **Unused functions** that look real but are never called.

The agent was Sonnet 5.5 in Claude Code. I ran it under these rules:

- Claude Opus wrote the acceptance tests for each request. Some of them were hidden from the agent.
- A run passes when the agent's change passes all the tests, including the hidden ones.
- A run fails if the agent reaches 15 minutes or 40 model responses.
- Every run starts from a fresh copy of the app and an empty context: no skills, CLAUDE.md, memory, hooks, ...
- The agent can read, search and edit files, and run Python and pytest.
- Each request runs 10 times on each variant.

Here is one of the requests:

> Our tax adviser says tax must be rounded to the nearest cent with ties going to the even cent, so 0.285 becomes 0.28 and 0.275 becomes 0.28. Today we round ties up. Change this everywhere we calculate tax.

In the clean variant, one shared function calculates the tax:

```python
for category, taxable_amount in split_net(category_subtotals, net).items():
    rate = rates.rate_for(category)
    if rate > 0:
        lines.append(TaxLine(category, rate, taxable_amount, round_to_cents(taxable_amount * rate)))
```

In the messy variant, the same rule is in 4 long functions. This is one of them:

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

## The results

| Average per run | Clean | Messy | Difference |
|---|---|---|---|
| Passed | 100% | 100% | none |
| Cost | $0.272 | $0.310 | +14% |
| Tool calls | 18.5 | 28.4 | +54% |
| Tokens | 310k | 407k | +31% |

Costs are estimates based on API prices.

![Average tokens and tool calls per run for each request, clean against messy](reports/large/tokens-and-tool-calls-by-task.png)

- Messy used 31% more input tokens (399k against 304k) and 29% more output tokens (8,241 against 6,370). It took only 6% more time, 61.4 s against 58.1 s.

- The agent searched 35% more on messy code, 8.1 times against 6.0. It read 44% fewer files, 4.5 against 8.1, but the messy files are much larger. Its diffs were 24% larger, 70.6 lines against 56.8, and touched slightly more files, 3.3 against 2.9.

- Unused functions fooled the agent. In 6 of 10 messy runs of the renewal discount request, it edited an unused function as well as the real one. All 10 messy runs of the tax request also edited the unused `calc_tax`.

- Messy code won on one request. The renewal discount cost 16% less and took 43% fewer tool calls there.

## The limits

I tested one agent, one model and one app, with 10 runs per request and variant. The messy variant has all 5 problems at once, so I can't tell how much each one contributes.

## Takeaways

Messy code did not stop the agent: every run passed. It did make the agent work considerably harder. Coding agents might be good enough to find their way around a messy codebase, but you pay more for each change, and for me that makes clean code still worth the effort.

The code and results are in [zguesmi/messy-code-llm-evaluation](https://github.com/zguesmi/messy-code-llm-evaluation).
