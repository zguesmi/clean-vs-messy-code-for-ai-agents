# Does messy code make an AI coding agent work harder?

I watched [Matt Pocock and Uncle Bob](https://youtu.be/zcLPGC-tvgk?t=632) discuss how bad code affects AI coding agents. I wanted numbers, so I ran an experiment. So does the same rules of "clean code" applied to humans still apply to AI agents?

I gave Claude Code the same change requests on two variants of one app, one clean and one messy. On messy code, a run cost 14% more tokens and took 51% more turns.

## The experiment

The codebase is a basic invoicing app of about 13,500 lines of Python. Both variants have the same external API (export the same functions), pass the same tests and gave the same answers on 1,500 random cases. I made the messy one worse on purpose, in 5 ways:

- **Flat structure** with unstructured modules and large files.
- **Long functions** that hold the logic of multiple smaller functions.
- **Bad names** for variables and functions making them ambiguous and inacurate, such as `rnd`, `_c` and `d1`.
- **Repeated code** that defines business rules in multiple places.
- **Unused code** where functions look real, but are not called anywhere.

The experiment ran using Claude Sonnet 5.5 with the following rules:
- Claude Opus defined acceptance tests for each feature, some of them were unknown by the implementing agent.
- An implementation is considered successful when the agent's change passed all tests (including hidden ones).
- Every run started from a fresh copy of the app.
- The agent ran with an empty context with no Skills, CLAUDE.md, memory, hooks, ...
- Each feature request was repeated 10 times on each variant.
- The agent had permissions to read, search and edit files and run Python and pytest.
- A run is considered failed if the agent reaches 15 minutes or 40 model responses.


**A feature request example**:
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

  2. Messy cost 14% more per run: $0.310 against $0.272.
  3. Messy took 51% more turns: 29.4 against 19.5.
  4. Messy used 31% more input tokens: 399k against 304k.
  5. Messy used 29% more output tokens: 8,241 against 6,370.
  6. Messy took 6% more time: 61.4 s against 58.1 s.
  7. Messy needed 35% more searches: 8.1 against 6.0.
  8. Messy read 44% fewer files, 4.5 against 8.1, but its files are much larger.
  9. Messy diffs were 24% larger: 70.6 lines against 56.8.
  10. Messy changed slightly more files: 3.3 against 2.9.
  19. The agent was fooled by unused functions. In 6 of 10 messy renewal runs, it edited an unused function as well as the real one.
  21. All 10 messy tax runs also edited the unused calc_tax, with no harm.
  22. The agent performed better on the messy code for one request.** The renewal discount cost 16% less and took 41% fewer turns on messy code and I don't know why.

## The limits

This is a one agent, one model and one app experiment, with 10 runs per request and variant. The messy variant has all 5 problems at once, so the impact of each individual problem is not easily identifiable.

## Takeaways

Even though messy code did not completely block the agent, it considerably impacted its performance. Coding agents might be good enough to find their ways around messy codebases, but cost is a big factor that ....

The experiment repository is available at [zguesmi/messy-code-llm-evaluation](https://github.com/zguesmi/messy-code-llm-evaluation).
