# What breaks when one verdict goes missing?

All 15 requests ran. The report lost just one result, and we know which one. Can we still tell a correct display from each of nine seeded faults, and each fault from every other?

The [published 15-call suite](../minimum_replay/README.md) succeeds with a complete log. **Five of its 15 positions are critical.** Losing the verdict at call 14 hides a wrong order in one fixture and makes two other fixtures look alike. A new suite needs **20 calls** to survive every single erasure. Keeping the original path and extending it takes **21**.

[Design written before the runs](DESIGN.md) · [Try your own measurements](INPUT.md) · [Raw counts and replay plans](results.json) · [Independent certificate](certificate.json) · [Budget sensitivity](frontier.json)

## Inspect one missing result

These commands run locally from the repository root on Python 3.11+ with the standard library. They read the selected plan's signatures and recompute the consequences.

```sh
python3 -I -S -B research/missing_verdict/erase.py research/missing_verdict/results.json --plan nominal --position 14
python3 -I -S -B research/missing_verdict/erase.py research/missing_verdict/results.json --plan robust --require-safe
python3 -I -S -B research/missing_verdict/erase.py research/missing_verdict/results.json --plan neighbor --position 20
```

A call requests buyer A or B's latest (1) or previous (2) order, with permission (`F`) or blocked (`D`). The eight cold controls are `A1F A1D A2F A2D B1F B1D B2F B2D`, each in its **own** fresh session. The published plan then opens a ninth session.

```text
Call      9   10  11  12  13  14  15
Request   A1F A1D A2F A1F A2F B1F A2F
```

| Missing call | Fault indistinguishable from all-pass | Other indistinguishable pair | Detected | Fault pairs distinguished |
| --- | --- | --- | ---: | ---: |
| Any one of 1–10 | None | None | 9/9 | 36/36 |
| 11 · A2F | v05 | None | 8/9 | 36/36 |
| 12 · A1F | v14 | None | 8/9 | 36/36 |
| 13 · A2F | v06 | None | 8/9 | 36/36 |
| 14 · B1F | v01 | v10 and v13 | 8/9 | 35/36 |
| 15 · A2F | v10 | v01 and v13 | 8/9 | 35/36 |

At call 14 the ledger expects order `o00892`. The rank-only cache in `v01` returns `o00683`, also priced at £75.60. The reply-and-origin check would flag that event. Once its verdict disappears, `v01` has no remaining recorded failure. Meanwhile `v10` fails only at 15, and `v13` fails at 14 and 15. Without position 14 those two columns coincide. The missing value is unknown and cannot certify a pass.

## Two six-call sessions suffice

The following two additional sessions, with the same eight cold controls, give a 20-call optimum. Start a fresh handler for each line.

```text
 9–14   A1F A1D A2F A1D B1F A1F
15–20   A1F A2F A1F A1F B1F A2F
```

Each digit is a recorded per-call pass (`0`) or failure (`1`). The seven rows below start with eight zeroes. The two other faults, `v04` and `v11`, already differ from each other and every remaining hypothesis at two or more cold positions.

| Fixture | Calls 9–14 | Calls 15–20 |
| --- | :---: | :---: |
| v01 · Rank-only cache | `000010` | `000010` |
| v05 · Stale display after denial | `001010` | `000000` |
| v06 · Misaligned recent orders | `000000` | `000101` |
| v08 · Buyer-only cache | `001000` | `010001` |
| v10 · Stale display on return | `000001` | `000001` |
| v13 · Rank carried across buyers | `000010` | `000001` |
| v14 · Detail overwrites overview | `000001` | `001000` |

An all-pass implementation adds a row of zeroes. There are 45 comparisons in all, comprising nine fault-to-clean and 36 fault-to-fault comparisons. The smallest number of positions at which two rows disagree is two. Removing one position therefore leaves a known disagreement for every comparison. Fourteen comparisons differ in exactly two positions, so this suite has no guarantee under two erasures.

**A one-call counterexample.** Keep the cost, permissions and resets fixed. At position 17 replace `A1F` with `B2F`. The second session still separates exactly the same pairs among the seven residual faults and the all-pass response when every verdict is available. Yet `v06` now fails only at call 20. The two second-session signatures for `v10` and `v14` become `000101` and `000100`. Erasing call 20 hides `v06` and merges those two rows. The complete suite still scores 9/9 and 36/36 before the loss.

## Why 19 calls cannot suffice

A short lower bound only needs four of the nine faults. For each optional session, count failures for `v05`, `v06`, `v10` and `v14` separately. Cap each count at two and sum the four numbers. We found this subset after examining the measurements. The [independent checker](audit.py) exhausts the pinned request space directly to verify its maximum at each length.

| Session length L | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Maximum clipped sum | 0 | 1 | 2 | 3 | 4 | 5 | 6 |

All four pass every singleton. Each needs at least two recorded failures to remain distinguishable from all-pass after one erasure. Consequently their session scores must sum to at least eight. A single session contributes at most six, so at least two sessions are needed. Since every session contributes at most L − 2, the additional calls must total at least 8 + 2 × 2 = 12. Including the cold controls gives **20**. The argument allows repeated paths at full price. Both optimal witnesses use distinct native paths.

The original seven-step path contributes exactly one failure per chosen fault. A retained plan still needs four more points, costing at least six calls. Appending `A1F A1D A2F A1F B1F A1F` meets that bound. Repeating the original session with `A2D` in place of `A1D` costs 22 calls in total. The changed denied alias creates a distinct native path with identical state transitions.

The four-column score is a necessary condition. The one-call counterexample also scores eight and still fails. This is why the final witness must be checked against every pair.

## How many optimum suites exist?

Equality in the lower bound requires exactly two additional sessions with lengths totaling twelve. The census treats a suite as an unordered set of distinct raw paths. It preserves all four denial aliases when counting.

| Lengths | Possible raw suites | Still detect all after any one loss | Also distinguish all |
| --- | ---: | ---: | ---: |
| 4 + 8 | 68,719,476,736 | 88,448 | 20,416 |
| 5 + 7 | 68,719,476,736 | 128,384 | 33,152 |
| 6 + 6 | 34,359,607,296 | 69,720 | 10,048 |

There are **63,616** minimum suites. The predeclared lexical tie rule yields a 4 + 8 plan, stored as `lexicographic`. The `robust` example above is the earliest 6 + 6 optimum, selected afterwards to minimize the longest session and show the one-call counterexample. For the retained plan, **64 of 262,144** possible six-step extensions suffice.

## If the budget is below 20

An additional [sensitivity analysis](frontier.py) minimizes the **number of critical positions** while requiring full diagnosis before the loss. It then prefers lower cost, fewer sessions and lexical order. The cost is an upper bound. Padding with irrelevant calls cannot improve the objective.

| Call cap | Calls used | Fewest critical positions | Critical positions in the selected plan |
| ---: | ---: | ---: | --- |
| 15 | 15 | 4 | 11, 12, 13, 15 |
| 16–18 | 16 | 2 | 14, 16 |
| 19 | 19 | 1 | 19 |
| 20 | 20 | 0 | None |

Of the 248 seven-step additions that give full nominal diagnosis, 48 have four critical positions and 200 have five. The published plan belongs to the latter group. Fewer critical positions can increase the severity of a particular loss. The new 15-call example drops to **34/36** fault pairs at call 15, while the published plan never drops below **35/36**. These counts assign no probability to a real logging failure.

## Reproduce and inspect the evidence

```sh
python3 -I -S -B research/missing_verdict/run.py
python3 -I -S -B research/missing_verdict/audit.py
python3 -I -S -B research/missing_verdict/run.py --check
python3 -I -S -B research/missing_verdict/frontier.py
python3 -I -S -B research/missing_verdict/test_missing.py
```

- The quick replay executes all six main plans on three buyer pairs through `HistoryTrial`. The harness captures every request twice to check stability. The analysis masks a position in one pass and never uses the other pass to recover it.
- [audit.py](audit.py) imports the frozen handlers directly. It ranks invoices by timestamp, checks the four-fault bound, considers every session that can attain it, and literally deletes positions from the signatures. It verifies the raw census independently of the library and search code.
- The full [search](measure.py) regenerates 488,280 canonical paths on all 14 handlers. The four blocked aliases have the same early return and state update in [variants.py](../../integrations/oscar_orders/variants.py). A path with d denials represents 4^d raw paths, giving 19,173,960 represented paths. The new per-call trace digest matches the [earlier catalog](../minimum_replay/catalog.json). Only the winning suites and comparison examples are run through the full native harness in this follow-up.
- [frontier.json](frontier.json) records the separate budget sensitivity, including four distinct native witness replays on the matched pair. [Method details](METHOD.md) explain why the three searches use different path summaries.
- A prepared [optional environment](../../integrations/oscar_orders/README.md) can also run `python -I -B research/missing_verdict/run.py --oscar`. The six main plans cost 118 calls together per version and pass. Across the reference, 14 handlers, two passes and three buyer pairs, all **10,620** local events matched the memory-backed captures, with [6,216 order SELECTs](oscar.json).

These are deterministic, repository-injected single faults on a fixed ledger. The first matched buyer pair defines the search. The first regular and rotated pairs check consistency. Three correct controls pass, and two incomplete-origin controls remain separate from detection. A dropped request could change later state. A false verdict, an unknown deletion location, multiple simultaneous faults or an unseen implementation requires a different model. The experiment provides no estimate of new defect discovery or deployed reliability.

The [relabelled order sample](../../THIRD_PARTY_NOTICES.md) derives from D. Chen, [Online Retail](https://doi.org/10.24432/C5BW33), UCI, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
