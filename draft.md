# Does messy code make an AI coding agent work harder?

I watched [Matt Pocock and Uncle Bob discuss](https://youtu.be/zcLPGC-tvgk?t=632) how bad code affects AI coding agents. I wanted numbers, so I ran an experiment. So does the same rules of "clean code" applied to humans still apply to AI agents?

I gave Claude Code the same change requests on two variants of one app, one clean and one messy. On messy code, a run cost 14% more and took 51% more turns.

## The experiment

The app is a minimal invoicing app of about 13,500 lines of Python. Both variants have the same external API (export the same functions), pass the same tests and gave the same answers on 1,500 random cases. I made the messy one worse on purpose, in 5 ways:

- **Flat structure** with unstructured modules and large files.
- **Long functions** that hold the logic of multiple smaller functions.
- **Bad names** for variables and functions that are unclear or inacurate, such as `rnd`, `_c` and `d1`.
- **Repeated code** that defines business rules in multiple places.
- **Unused code** where functions look real, but are not called anywhere.

The experiment ran using Claude Sonnet 5.5 with the following rules:
- Every run started from a fresh copy of the app.
- Each feature request ran 10 times on each variant.
- The agent could read, search and edit files and run Python and pytest.
- A cap of 40 model responses or 15 minutes was defined for each run.
- Claude Opus defined acceptance tests for each feature, some of them were unknown by the implementing agent.
- An implementation is considered successful when the agent's change passed all tests (including hidden ones).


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
| Turns | 19.5 | 29.4 | +51% |
| Input tokens | 304k | 399k | +31% |

Costs are estimates based on API prices. A turn is one tool call, plus 1 for the final answer.

![Average tokens and turns per run for each request, clean against messy](reports/large/tokens-and-turns-by-task.png)

**The extra cost came from the requests that touch repeated code.** Three requests change a rule that the messy variant holds in 4 places. On those, messy code cost 22% more and took 88% more turns. The agent found every place in every run, but it had to do more work. On the other two requests together, messy code cost 8% less.

**Messy code was cheaper on one request.** The renewal discount cost 16% less and took 41% fewer turns on messy code. I do not know why.

**The agent was fooled by unused functions.** In 6 of 10 messy runs of the renewal discount, the agent edited an unused function as well as the real one.

**In a smaller code base, the messy variant consumes more tokens but needs less turns**
I ran 5 other requests on a small version of the app, about 900 lines. Messy code cost 19% more, but took 22% fewer turns.

## The limits

This is a one agent, one model and one app experiment, with 10 runs per request and variant. The messy variant has all 5 problems at once, so we cannot easily point to the impact of each one individually.
The codebase size might be the biggest vector that makes things even worse.

## Takeaways

Even though messy code did not completely block the agent, it considerably impacted its performance. Coding agents might be good enough to find their ways around messy codebases, but cost is a big factor that ....

The experiment repository is available at [zguesmi/messy-code-llm-evaluation](https://github.com/zguesmi/messy-code-llm-evaluation).
