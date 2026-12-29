# How many price sources need checking?

On this ledger **seven checks detect all eight same-price permutations**. They directly locate nine of the 18 wrong cells. If one order can supply multiple totals, the same checks detect 22 of 30 variants. Even all 14 checks cannot guarantee detection of a single wrong row if its event is lost.

[Try the English view](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=amounts&study=coverage&lang=en) · [中文交互实验](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=amounts&study=coverage) · [Aggregate evidence](coverage.json) · [Original first-pair control](LEDGER.md)

## What was changed?

The fixed input contains 926 orders on 181 pages. Group equal integer amounts within a page in the same currency. There are 175 pages without a repeated amount, five with one pair each and one with two distinct pairs. No group exceeds two orders. Keep the labels, sequence, pagination and receipt fixed. Substitute only the order object used to format a total. All substitutions use another object from the same price group on that page.

| Source rule | Options per group of size k, including identity | Single-page variants rendered | Changed cells |
| --- | --- | ---: | ---: |
| Each source used once | k! | 5 × 1 + 3 = 8 | 18 |
| Reuse allowed | k^k | 5 × 3 + 15 = 30 | 52 |

Multiply the options for the groups on a page and subtract the unchanged map once. The two-pair page has three non-identity permutations. Either pair can swap alone or both can swap together. The earlier experiment injected only the first of these on that page. The 30 mappings include all eight permutations. Fourteen change one cell, eleven change two, four change three and one changes four. The two models overlap.

Here the unit is **one changed page**. Counting all possible simultaneous changes across the ledger would give 2^7 − 1 = 127 permutations or 4^7 − 1 = 16,383 mappings. These are products of independent page choices. No cross-page rendering campaign or cross-buyer substitution is included.

## Detection, localization and missing evidence

A plan chooses destinations once across the ledger, before inspecting any control. The first plan checks one end of the first equal pair on each eligible page. The second checks one end of every pair. The third checks every repeated-price destination. Detection requires at least one selected cell with a confirmed wrong source. Localization counts only those directly observed cells. An unchecked row supplies no evidence.

| Source rule | Rows selected | Variants detected | Cells located | Guaranteed after any one loss | Unknown decisions / deletion trials |
| --- | ---: | ---: | ---: | ---: | ---: |
| Permutation | 6 | 7 / 8 | 7 / 18 | 0 / 8 | 8 / 8 |
| Permutation | 7 | 8 / 8 | 9 / 18 | 1 / 8 | 7 / 11 |
| Permutation | 14 | 8 / 8 | 18 / 18 | 8 / 8 | 0 / 22 |
| Reuse | 6 | 18 / 30 | 18 / 52 | 0 / 30 | 30 / 30 |
| Reuse | 7 | 22 / 30 | 26 / 52 | 4 / 30 | 29 / 45 |
| Reuse | 14 | 30 / 30 | 52 / 52 | 16 / 30 | 14 / 90 |

For each changed page, remove each **selected** amount event in turn from a copy of the recorded template trace and run the original assessment again. Each deletion is one trial. The affected row remains unknown even if the opposite row still proves a mismatch. If no selected failure remains, the decision is unknown. A variant is robust only when **every** such deletion leaves a confirmed failure. For example, the seven-row permutation plan has 11 deletion trials across eight variants. Only the double swap survives every deletion. The four surviving trials all refer to evidence on the two-pair page.

A synthetic counterexample helps separate the two models. Suppose A and B have the same price. Checking A is enough to notice an exchange. If B alone takes A's amount, the check on A is indistinguishable from a correct page. If both rows are checked and B's event disappears, A is still correct and B is unknown. No inference from the matching prices repairs that evidence.

## Minimum sets and budgets

For a same-price group of size k ≥ 2, leaving two rows unchecked permits a swap between them. Checking k − 1 suffices because a permutation cannot move just one row. To tolerate losing one event, check all k. Otherwise a swap involving the unchecked row can lose its only observed mismatch. With reuse, a single unchecked row can borrow a source. All k are necessary with intact evidence, and no set of distinct rows can tolerate an arbitrary one-event loss. Unique-price rows cannot participate in these faults.

A plan that maximizes detection with intact evidence need not do so after a loss. With seven checks and one possible loss, checking one end per pair guarantees **1 of 8** permutations. Checking both pairs on the two-pair page and both ends of another pair guarantees **4 of 8**. The seventh check may go anywhere else. Under reuse this reallocation changes the guaranteed count from **4 of 30 to 12 of 30**. This objective weights every page-local variant equally. It does not estimate how often faults occur.

[The planner](coverage_plan.py) scores every local subset against the sets of confirmed wrong destinations. A plan needs at least one observed mismatch for intact detection or at least two for one-loss robustness. For each page and budget it retains a best local selection. It combines independent pages by trying each split of the budget and maximizing the sum of their scores. The published curves cover zero through 14 checks. Each budget is optimized separately.

From a source checkout, try a **synthetic** two-pair page. Functions return zero-based destinations, and `counterexample` returns a destination-to-source map plus the lost row, if any. Keep allocations in memory when using private inputs.

```python
from integrations.oscar_page.amounts import coverage_plan as plan

values = [1000, 1000, 2000, 2000]
watched = plan.minimum(values, "permutation")
assert watched == (0, 2)
assert plan.counterexample(values, watched, "permutation") is None
assert plan.counterexample(values, watched, "reuse") == ((0, 0, 2, 3), None)
assert plan.minimum(values, "reuse", one_loss=True) is None

faults = [[{0, 1}, {2, 3}, {0, 1, 2, 3}], [{0, 1}]]
score, picks = plan.allocate(faults, one_loss=True)[2]
assert score == 2 and len(picks[0]) == 2
```

Counting and finding a counterexample do not require enumerating all mappings. Exhaustive replay rejects more than 4,096 non-identity maps per page by default. Exact budget search rejects pages with more than 16 distinct changed destinations. Both stop before returning a partial result.

## Replay and independent check

Run from the source root. Python 3.11+ and the standard library suffice for the first three commands.

```sh
python -ISB integrations/oscar_page/amounts/coverage_audit.py --check
python -ISB integrations/oscar_page/amounts/test_coverage.py
python -ISB scripts/render.py --check
```

[The independent oracle](coverage_audit.py) verifies the frozen sample digest, reconstructs page boundaries and rejects any group larger than two. It represents changed destinations as bits. Each pair permits either neither or both bits under permutations, and all four states under reuse. It tries **all 16,384 monitoring sets** for each model and checks every score, denominator, type and output field. It does not import the planner or renderer and cannot establish that rendering occurred.

For live evidence use the [pinned Oscar environment](../../oscar_orders/README.md), Django 5.2.20 and django-oscar 4.2.1. Start each command in a fresh, single-threaded process.

```sh
python -IB integrations/oscar_page/amounts/coverage_study.py --check
python -IB integrations/oscar_page/amounts/test_coverage_native.py
python -IB integrations/oscar_page/amounts/coverage_study.py --json
```

[The live replay](coverage_study.py) runs 181 native pages and 30 unique controlled pages through the installed route, view, template and currency filter. Each observed GET has a plain counterpart on a separate logged-in client. Both retain cursor logging. Repeat with fresh clients in reverse treatment order. Require identical per-cell evidence and SQL counts between passes. An unexpected source, missing baseline evidence or changed display fails verification. The two CLI modes return 0 on success and 2 on error. Only the check mode compares the archived bytes.

All 211 parsed tables matched the ledger's labels, row order, totals and page links. All 1,127 rendered cells bound to their expected experimental sources. The 104 individual deletions comprise 14 repeated-price destinations on native pages and 90 on changed pages. Each produced exactly one unknown cell, with all other decisions unchanged. The counts above reuse these traces and exclude the native pages from fault denominators. Requests and SELECTs sum over two passes. Each side made 422 GETs and 7,318 SELECTs, with no difference within any pair.

With Playwright and Chrome already available, run `python -IB scripts/amount_browser.py --browser chrome` to check the bundled bilingual interface offline. Its synthetic four-row examples are separate from the frozen ledger. Rebuild with `python -ISB scripts/render.py` after changing the viewer or its data.

## Interpretation and credit

These are injected faults in a local query-only SQLite test storefront. The study assumes the pinned trusted runtime, a complete page receipt and immutable materialized fields. It tests a single missing amount event, not loss of the receipt, a forged event or an unobserved rewrite. Plans project full traces onto selected rows. They measure evidence coverage and establish no savings in collection time or SQL. The six eligible pages give no prevalence estimate or evidence of a defect in Oscar.

The original [Online Retail data by D. Chen (2015)](https://doi.org/10.24432/C5BW33) is available from UCI under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The existing extract filters sales, aggregates invoices, replaces identifiers and converts dates to relative order. This study groups that extract within pages and applies temporary context substitutions. The new report contains aggregate counts only.
