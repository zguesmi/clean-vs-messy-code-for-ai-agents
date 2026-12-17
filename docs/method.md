# Method

`GLOSSARY.md` defines the project terms. `docs/findings.md` has the results, and `docs/degradations.md` lists every degradation.

## Two copies of the same app

The subject app is an invoicing app. The project holds two copies of it, called variants. They do the same thing and differ only in code quality:

- The clean variant is well-structured code.
- The messy variant is the same app with bad code added on purpose: flat structure, long functions, bad names, copied rules and dead code.

The agent gets the same tasks on both variants, so a difference in cost or tool calls comes from the code quality or from random variation.

The app exists in two sizes, so there are two pairs:

| App | Clean variant | Messy variant |
|---|---|---|
| Large | `variants/large-clean-codebase/`, 13,512 lines in 71 files | `variants/large-messy-codebase/`, 13,544 lines in 8 files |
| Small | `variants/small-clean-codebase/`, 924 lines in 13 files | `variants/small-messy-codebase/`, 857 lines in 4 files |

The counts cover the Python files of the `invoicing` package, with `__init__.py` files and without tests. `wc -l` counts the lines.

## Experiments

Each experiment runs 5 tasks on both variants with Sonnet 5.5.

| Experiment | Tasks | Reps | Runs | Claude Code | Raw data |
|---|---|---|---|---|---|
| Large app | `tasks/large/06` to `10` | 10 | 100 | 2.1.341 | `results/large/results.csv` |
| Small app | `tasks/small/01` to `05` | 10 | 100 | 2.1.333 | `results/small/results.csv` |
| Small app, first try | `tasks/small/01` to `05` | 3 | 30 | 2.1.332 | `results/small/3-reps/results.csv` |

On the large app, tasks 06, 07 and 08 each change a rule that the messy variant holds in 4 copies. Task 09 has a dead function, `renewal_price`, as the obvious place to edit. Task 10 has a misleading name, `calc_reminder`.

The `diffs/` folder next to each 10-rep CSV has the diff of each run. The large app also has the agent streams. The charts and per-task tables are in `reports/large/` and `reports/small/`.

## Cost

Costs are API price estimates. Claude Code reports `total_cost_usd` for each run, which it computes from the tokens used and the API prices. The runs used a Claude subscription, so nobody paid these amounts.

## A run

The runner copies one variant to a temporary folder with a neutral name, gives the agent one task and records one row in `results.csv`. Runs never share a folder.

The agent is Claude Code with Sonnet 5.5. `AGENT_COMMAND` in `runner/run.py` holds the full command.

- The agent has the tools Read, Edit, Write, Glob, Grep and Bash. Bash accepts only Python and pytest commands. Python can still do anything the user can do, so this is not a security boundary.
- The agent does not load local settings, `CLAUDE.md`, memory, skills, plugins, hooks or MCP servers.

## Pass criterion

After the agent stops, the runner restores the original visible tests and adds the hidden tests. A run passes when both test suites pass and the agent did not hit a cap.

## Caps and tool calls

A run stops after 40 model responses (`--max-turns 40`) or 15 minutes.

The `turns` column of `results.csv` is the number of tool calls plus 1 for the final answer. The reports subtract that 1 and show tool calls. One model response can hold several tool calls, so a run can report more than 40 tool calls without hitting the cap. In the large-app run, 14 of 100 runs did. The highest count is 56.

## Equivalence checks on the large app

Both variants pass the same visible tests. The scripts in `.scratch/scale-up-experiment/checks/` check more:

- `api.py` lists everything the package exports. The lists of the two variants match, except for internal module paths, memory addresses, set order and one type hint. In 3 functions clean annotates the `ledger` parameter as `'Ledger'` and messy as `object`.
- `fuzz.py` sends 1,500 random cases through a variant. The outputs of the two variants match.
- `probe.py` calls the 12 entry points, one for each copy of the 3 duplicated rules. Each call uses a borderline value, so a small change to that copy changes the result.
- `mutate.py` changes one copy at a time and runs `probe.py` again. Only the result for that copy changes, so each copy is in use and independent.
- `deadscan.py` finds code that nothing references. It confirms that the dead functions added to the messy variant are dead.

## Gap or random variation

The agent does not work the same way twice, so the cost of the same task changes from rep to rep. A gap between clean and messy can come from this variation alone.

The check compares the gap with the standard deviation, which measures how far the reps are from their average. A gap counts as larger than the spread when it is larger than the standard deviation of both variants. For example, on task 07 the cost gap is $0.071 and the larger standard deviation is $0.040, so the gap counts. On task 06 the gap is $0.017 and the larger standard deviation is $0.059, so it does not. This is a rule of thumb, not a significance test.
