# 09: Richer Run metrics and saved diffs

**What to build:** Each Run records more than pass and fail. The result row gains input tokens, output tokens, files read and diff size. The harness saves each Run's diff before it deletes the working copy, so a human can check later whether the agent changed every duplicated copy of the logic.

Files read is the number of distinct files the agent opened with the Read tool. The current `--output-format json` gives only totals, so the default agent command must switch to `--output-format stream-json --verbose` and the harness must count Read tool calls from the stream. Cost, turns and duration still come from the final result event.

Diff size is files changed, lines added and lines removed, measured against the untouched variant and excluding the Hidden Tests the harness copies in.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] New CSV columns: input_tokens, output_tokens, files_read, files_changed, lines_added, lines_removed
- [x] Input tokens include cache reads and cache writes, and the row also stores them separately so the cost is explainable
- [x] Each Run's diff is saved under `results/` with a name that holds task, variant and rep
- [x] A timeout kill still saves the diff and leaves the token and files-read columns empty
- [x] The fake-agent smoke test checks the new columns and the saved diff: the reference agent gives a non-empty diff, the do-nothing agent gives an empty one
- [x] The existing 30-row `results/small/3-reps/results.csv` stays readable by the report script

## Comments

Built in `runner/run.py`:

- The default agent command now uses `--output-format stream-json --verbose`. The harness reads every JSON line. Cost, turns, duration, the turn cap and token usage come from the last `result` event. Files read is the number of distinct paths passed to the Read tool in `assistant` events. A relative and an absolute path to the same file count once. Lines that are not JSON are skipped.
- New CSV columns, in this order after `capped`: `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_write_tokens`, `files_read`, `files_changed`, `lines_added`, `lines_removed`. `input_tokens` is fresh input plus cache reads plus cache writes.
- The diff is taken right after the agent stops and before the harness copies in the visible tests and the Hidden Tests. It compares the untouched variant to the working copy with Python's `difflib`, so git is not needed. `__pycache__` and `.pytest_cache` are skipped. A file that is not UTF-8 text counts as one changed file with no line counts.
- A Run killed at the time cap still gets its diff and diff columns. Its token and files-read columns stay empty. A fake agent that prints no `result` event also leaves them empty.
- Rep numbers now continue after the highest rep already in the results file for that Task and variant. A second experiment therefore adds rep 4, 5 and 6 instead of a second rep 1, and never replaces a saved diff.
- The harness writes the CSV row before the diff file, so a failed diff write cannot lose a paid Run.
- An older results file with only the first 10 columns is rewritten with the full header on the next append. Its old rows get empty new columns. The report reads columns by name, so it works on both layouts, and the current 30-row `results/small/3-reps/results.csv` still loads.

How to see the diffs: each Run writes `results/diffs/<task>/<variant>-rep<N>.diff`. The folder is `diffs` next to the `--out` file. Set it with `--diffs-dir PATH`. Open a diff with any pager, for example `less results/diffs/03-tiered-tax/messy-rep2.diff`.

Left open:

- The diff skips only `__pycache__` and `.pytest_cache`. If an agent makes a virtual environment or another tool cache in the working copy, those files count in the diff size.
- The existing `results/small/3-reps/results.csv` is not migrated in this change. It gets the new header the first time the harness appends to it.
- The stream parser was tested with stub output written from the Claude Code stream-json format, not with a real Claude Code run, to avoid cost. Check the first real Run row for non-empty token and files-read columns.

Follow-up (files read and new flags):

- `files_read` now counts distinct files the agent looked at through Read, Grep with a path that is a file, and Bash commands that name a file after cat, head, tail, less, nl, grep or sed -n. The path must exist as a file inside the working copy. Directory searches (Grep over a directory, Glob, ls, find) do not count. Bash parsing uses shlex and is a best effort for pipes and complex commands.
- New column `searches`, right after `files_read`: Grep and Glob calls plus Bash calls that start with grep, rg, find or ls. An older results file gets the new header on the next append, with empty `searches` values.
- The 100 small-app Runs in `results/small/` used the old Read-only count, so their `files_read` is not comparable with new Runs, and they have no `searches` values.
- The harness CLI has `--variants-dir` and `--tasks-dir` for the large Subject App. Both default to `variants/` and `tasks/`; tasks now live in `tasks/small` and `tasks/large`.
