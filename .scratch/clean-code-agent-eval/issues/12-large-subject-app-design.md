# 12: Large Subject App design

**What to build:** A spec addendum for growing the Subject App from about 900 lines to 10k to 30k lines per variant. At that size the agent must search and navigate, so bad names, god functions and flat structure cost turns and lead to wrong edits. The app stays an invoicing library: pure Python, no UI, database or web framework. It grows into nearby areas such as orders, credit notes, subscriptions, payments and reporting.

The addendum holds:

- The module map of the Clean Variant and the Messy Variant.
- The target line count for each variant.
- The Degradation map. It lists the logic that the Messy Variant copies 3 to 4 times, and the dead functions that look live. A dead function looks live when it has a believable name, the same signature as the live one, and no comment saying it is unused.
- The Task list: the duplication Tasks, the dead-code and misleading-name Tasks, and the five current Tasks moved to the large app.

One rule is required. Each duplicated copy must sit behind a different public entry point. For example, the same rounding rule lives separately in invoices, credit notes, subscription renewals and the revenue report. If two copies share one entry point, the Hidden Tests cannot show whether the agent changed both. In the Clean Variant all those entry points call one shared function.

**Blocked by:** None (can start immediately)

**Status:** ready-for-human

- [ ] Module map for both variants, with the target line count
- [ ] Every duplicated logic block lists its 3 to 4 copies and the public entry point that reaches each copy
- [ ] Every dead function lists the live function it imitates and why an agent would pick it
- [ ] Task list, with each Task linked to the Degradation it tests
- [ ] GLOSSARY.md is updated if new terms appear, for example a term for one duplicated copy
- [ ] Reviewed and approved by the owner
