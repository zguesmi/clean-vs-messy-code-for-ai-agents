# The cost of messy code for AI agents, in numbers

*Implementing the same feature can cost up to 73% more tokens on a messy codebase than on a clean one*

![Average tokens and tool calls per run for each task, clean against messy](reports/large/tokens-and-tool-calls-by-task.png)

I watched [Matt Pocock and Uncle Bob](https://youtu.be/zcLPGC-tvgk?t=632) discuss how bad code affects AI coding agents. I agree with them that the "clean code" rules we apply for humans still matter when an agent writes the code. But I didn't have any proof, so I ran an experiment.

I gave Claude the same 5 coding tasks on two variants of one app, one clean and one messy. On messy code, a run uses 31% more tokens on average and makes 54% more tool calls. A tool call is one action by the agent, such as a file read, a search or an edit.

Coding all 5 tasks once takes about 1.55M tokens on clean code and 2.04M on messy code, about 480k more.

## How I compared clean and messy code

The codebase is a basic invoicing app of about 13,500 lines of Python. Both variants export the same functions, pass the same tests and give the same answers on 1,500 random cases. I made the messy one worse on purpose, in 5 ways:

- **Flat structure**: unstructured modules and large files.
- **Long functions**: each one does the work of several smaller ones.
- **Ambiguous or inaccurate names**: variables and functions with names such as `rnd`, `_c` and `d1`.
- **Repeated code**: the same business rule defined in multiple places.
- **Unused functions**: code that looks real but is never called.

I also ran the experiment on a small version of the app, about 900 lines, with its own clean and messy variants and 5 other tasks. The results below are for the large app unless I say otherwise.

The agent was Sonnet 5.5 in Claude Code. I ran it under these rules:

- Claude Opus 5.5 wrote the acceptance tests for each task. The agent couldn't see some of them.
- A run passes when the agent's change passes all the tests, including the hidden ones.
- A run fails if the agent reaches 15 minutes or 40 model responses.
- Every run starts from a fresh copy of the app and an empty context: no skills, `CLAUDE.md`, memory or hooks.
- The agent can read, search and edit files, and run Python and `pytest`.
- Each task runs 10 times on each variant.

Here is one of the tasks:

> Our tax adviser says tax must be rounded to the nearest cent with ties going to the even cent, so 0.285 becomes 0.28 and 0.275 becomes 0.28. Today we round ties up. Change this everywhere we calculate tax.

In the clean variant, one shared function calculates the tax:

```python
for category, taxable_amount in split_net(category_subtotals, net).items():
    rate = rates.rate_for(category)
    if rate > 0:
        lines.append(TaxLine(category, rate, taxable_amount, round_to_cents(taxable_amount * rate)))
```

In the messy variant, the same rule is repeated in 4 long functions. This is an excerpt from one of them:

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

## Messy code used 31% more tokens per run

Every run passed on both variants, but messy code took more tool calls and more tokens. These are the averages per run:

- **Tool calls**: +54% (18.5 on clean code, 28.4 on messy code).
- **Tokens**: +31% (310k on clean code, 407k on messy code).
- **Cost**: +14% ($0.272 on clean code, $0.310 on messy code).

Costs are estimates based on API prices. Cost grew less than tokens because of cached tokens.

![Average results per run, clean against messy](reports/large/overall-averages.png)

Here is what changed on messy code:

- The messy variant used 31% more input tokens and 29% more output tokens. A run took 6% more time, 61.4s against 58.1s.
- The agent searched 35% more on messy code. It read 44% fewer files, but a messy file has about 1,690 lines on average and a clean one about 190.
- The diffs were 24% larger on messy code and touched 15% more files.
- The agent edited unused functions. In 6 of 10 messy runs of the renewal discount task, it edited an unused function as well as the real one. All 10 messy runs of the tax task also edited the unused `calc_tax`.
- One of the 5 tasks was cheaper on messy code. The renewal discount cost 16% less and took 43% fewer tool calls.

On the small app, all runs passed too. Messy code cost 19% more, but the agent made 23% fewer tool calls. So messy code cost more at both sizes, but it led to more tool calls only on the large app. The two sets of tasks are different, so I can't say that size is the cause.

## What this experiment can't show

I tested one agent, one model and one app in two sizes, with 10 runs per task and variant. The messy variant has all 5 problems at once, so I can't tell how much each one contributes.

## Clean code is still worth the effort

Messy code didn't stop the agent. It made the agent work harder, with 54% more tool calls per run on the large app. Coding agents may be good enough to find their way around a messy codebase, but on average you pay more for each change. For me, that still makes clean code worth the effort.

The code and results are available on [GitHub](https://github.com/zguesmi/clean-vs-messy-code-for-ai-agents).
