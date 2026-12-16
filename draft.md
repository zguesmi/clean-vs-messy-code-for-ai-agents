## Experiment

Messy is the same invoicing app as Clean, written badly on purpose. It copies the same rule into several places and keeps code that nothing uses.

An AI coding agent, Claude Code 2.1.341 with the Sonnet 5.5 model, got the same 5 change requests on each version. Each version has about 13,500 lines. That is too much for the agent to read in full, so it must search. Each request ran 10 times on each version, 100 Runs in total. Every Run started from a fresh copy of the app. The agent could read, search and edit files and run Python and pytest, nothing else. It had at most 40 turns and 15 minutes. It did not see the local settings, memory or plugins of the machine. A Run passed when the agent's change passed hidden tests that the agent never saw, and the existing tests still passed.

## Degradations

Messy differs from Clean in 5 ways. `docs/degradations.md` lists each change, place by place. The file sits outside the app, so the agent never sees it.

- Flat structure. Clean has 13 folders of small files, one idea per file. Messy puts the same code in 7 large files.
- Long functions. In Messy, one function often does the work of several. For example, `_credit_inv` has 117 lines.
- Bad names. Names are short and unclear, such as `rnd`, `_c` and `d1`. Some names are wrong. `calc_reminder` returns the reminder level, not the fee.
- Copied rules. Messy writes each of 3 business rules out 4 times: how tax is rounded, how used days of a subscription are counted, and when an invoice is still unpaid. Clean holds each rule in one function.
- Unused code. Some functions look real, but nothing calls them. `renewal_price` is one. The real code is a private method with a short name.

Some things stay the same in both versions: the public functions and their parameters, the existing tests, the error messages and the rounding. No comment in Messy is wrong. Only the code is bad.

## Guarantees

The scripts in `.scratch/scale-up-experiment/checks/` check that Messy is messy only on the inside and works like Clean on the outside.

- `api.py` lists everything the app offers to outside code. Run on both versions, the two lists match.
- `fuzz.py` sends 1,500 random orders, invoices and subscriptions through both versions. All answers matched.
- `probe.py` asks 12 test questions, one for each place where Messy copies a rule. Each question uses a borderline number, so a small change to that copy changes the answer.
- `mutate.py` breaks one copy at a time and runs `probe.py` again. Only the answer for the broken copy changed. So each copy is in use and works on its own.
- `deadscan.py` finds code that nothing uses. It confirms that the unused code added on purpose is unused.

## Results

All 100 Runs passed, so messy code did not make the agent fail. It made the agent work harder. On Messy a Run cost $0.310 on average, against $0.272 on Clean, 14% more. It took 29.4 turns against 19.5, 51% more. The gap was largest on the 3 requests that change a rule Messy copies into 4 places. There Messy took 66% to 114% more turns, and the agent found all 4 copies every time. The unused code fooled the agent only partly. In 6 of 10 Runs it edited an unused function as well as the real one, but it never edited only the unused one. On one request, Messy cost 16% less than Clean. We do not know why. The results rest on one agent, one model and 10 Runs per request and version.
