# Does messy code make an AI coding agent work harder?

Claude Code with Sonnet 5.5 got the same 5 change requests on two variants of one invoicing app, one clean and one messy. Both variants behave the same and have about 13,500 lines. Each request ran 10 times on each variant.

All 100 runs passed. On messy code, a run cost 14% more and made 54% more tool calls on average.

![Average tokens and tool calls per run for each request, clean against messy](reports/large/tokens-and-tool-calls-by-task.png)

![Average results per run, clean against messy](reports/large/overall-averages.png)

On a small copy of the app, about 900 lines, messy code cost 19% more but made 23% fewer tool calls. The charts are in `reports/small/`.

This is not a rigorous benchmark. It covers one agent, one model and one app. Messy code was cheaper on one of the 5 requests. Costs are API price estimates.

- `docs/findings.md` has the full results and limits.
- `docs/method.md` explains the setup.
- `docs/degradations.md` lists what makes the messy variant messy.
- `results/` has the raw data and the diff of each run.

## Reproduce

You need Python 3 and pytest. This command uses a fake agent that applies the reference solutions. It makes no API call, and every run must pass:

```bash
python3 -m runner.run --fake-agent reference --reps 1 --out /tmp/fake/results.csv
```

The real experiment needs Claude Code, logged in. The 100 runs cost about $29 in API price estimates. The agent can run any Python code, so use a sandbox:

```bash
python3 -m runner.run --reps 10 --out /tmp/real/results.csv
```

Add `--tasks-dir tasks/small` to use the small app.
