# Clean vs messy code for AI agents

An experiment that measures how code quality affects an AI coding agent. The agent gets the same tasks on a clean and a messy variant of one app, and the runner records tokens, tool calls, cost and test results.

Read the full [article](docs/article.md).

## Setup

- **App**: a basic invoicing app in Python, in two sizes: large (~13,500 lines) and small (~900 lines).
- **Variants**: clean and messy. Both pass the same tests.
- **Tasks**: 5 per app size, 10 runs per task and variant.

See [docs/method.md](docs/method.md) for the rules of a run and [docs/degradations.md](docs/degradations.md) for what makes the messy variant messy.

## Results

![Average tokens and tool calls per run for each task, clean against messy](reports/large/tokens-and-tool-calls-by-task.png)

Average per run on the large app, with Sonnet 5.5 in Claude Code:

| | Clean | Messy | Difference |
| --- | --- | --- | --- |
| Tokens | 310k | 407k | +31% |
| Tool calls | 18.5 | 28.4 | +54% |
| Cost (API price estimate) | $0.272 | $0.310 | +14% |
| Runs passed | 50/50 | 50/50 | |

See [docs/findings.md](docs/findings.md) for more details.

## Usage

Requires Python 3.14 or later and pytest.

Test the runner with a fake agent that applies the reference solutions. It makes no API call, and every run must pass:

```bash
python3 -m runner.run --fake-agent reference --reps 1 --out /tmp/fake/results.csv
```

Run the real experiment. It requires Claude Code, logged in, and costs about $29 in API price estimates. The agent can run any Python code, so use a sandbox:

```bash
python3 -m runner.run --reps 10 --out /tmp/real/results.csv
```

Add `--tasks-dir tasks/small` to use the small app.

## Repository layout

| Path | Content |
| --- | --- |
| `variants/` | The clean and messy variants of each app |
| `tasks/` | The tasks and their acceptance tests |
| `runner/` | The code that runs the agent and checks its changes |
| `results/` | The raw data and the diff of each run |
| `reports/` | The charts, the tables and the scripts that make them |
| `docs/` | The full article, the method, the findings and the list of degradations |
