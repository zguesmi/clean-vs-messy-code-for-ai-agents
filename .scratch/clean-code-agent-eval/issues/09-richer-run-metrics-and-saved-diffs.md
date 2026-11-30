# 09: Richer Run metrics and saved diffs

**What to build:** Each Run records more than pass and fail. The result row gains input tokens, output tokens, files read and diff size. The harness saves each Run's diff before it deletes the working copy, so a human can check later whether the agent changed every duplicated copy of the logic.

Files read is the number of distinct files the agent opened with the Read tool. The current `--output-format json` gives only totals, so the default agent command must switch to `--output-format stream-json --verbose` and the harness must count Read tool calls from the stream. Cost, turns and duration still come from the final result event.

Diff size is files changed, lines added and lines removed, measured against the untouched variant and excluding the Hidden Tests the harness copies in.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] New CSV columns: input_tokens, output_tokens, files_read, files_changed, lines_added, lines_removed
- [ ] Input tokens include cache reads and cache writes, and the row also stores them separately so the cost is explainable
- [ ] Each Run's diff is saved under `results/` with a name that holds task, variant and rep
- [ ] A timeout kill still saves the diff and leaves the token and files-read columns empty
- [ ] The fake-agent smoke test checks the new columns and the saved diff: the reference agent gives a non-empty diff, the do-nothing agent gives an empty one
- [ ] The existing 30-row `results/results.csv` stays readable by the report script
