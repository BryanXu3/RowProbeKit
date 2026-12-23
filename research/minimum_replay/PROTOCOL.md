# Bounded replay protocol and optimality argument

This is an exploratory follow-up to the [session-boundary experiment](../session_boundaries/PROTOCOL.md). The fault definitions and earlier outcomes were available during design. We ask how cheaply a **fixed, nonadaptive** regression suite can reproduce known failures, and how the answer changes when the receiver of the report can see which calls failed.

## What is measured

The unit is one invocation of a handler, per implementation, per pass. Each path starts with a new handler. No prefix sharing across resets, early stopping, or adaptation to earlier verdicts is permitted. The [history harness](../../src/rowprobekit/history_spec.py) inserts one singleton for every request, then accepts distinct additional paths of length two through eight. The eight singletons cost eight even when a particular fault does not need them. Reset time, storage, ORM work, and the cost of constructing the matrix are excluded from the replay objective.

There are eight request aliases formed from buyer A or B, newest or previous invoice (1 or 2), and full or denied access (F or D). We use the first matched pair from [sample.json](../../integrations/oscar_orders/sample.json). The [manifest](../../integrations/oscar_orders/frozen.json) binds the data, labels, handlers, adapter and optional dependencies. [catalog.py](catalog.py) also pins the manifest, the earlier circuit constructor and its results. The prior scores are unchanged.

[truth.json](../../integrations/oscar_orders/truth.json) defines three disjoint roles.

- Nine seeded faults enter the optimization in order `v01 v04 v05 v06 v08 v10 v11 v13 v14`.
- Every event for `v03 v07 v12` must pass.
- The versions `v02 v09` may pass or lack evidence. A definite failure on either aborts the study.

For an allowed step the oracle checks status, integer pence and the order alias. For a blocked step it expects a denial without an amount or source. A missing source on an otherwise correct reply is a review. The path verdict is the worst event, with failure taking precedence over review and review over pass. The study rejects an ambiguous event on any of the nine seeded fault columns. The general [solver](INPUT.md) also handles inconclusive fault observations.

## Exhausting the bounded path space

There are 19,173,960 nonempty words of length at most eight over the raw menu. We **executed 488,280 representative words** for the full search. In the [pinned factory](../../integrations/oscar_orders/variants.py), the denied branch runs before buyer or rank is read. It sets the same paused flag in `v05` and otherwise changes no session state, then returns the same denial. Thus replacing any denied alias by `A1D` preserves the complete trace and subsequent state, by induction over the path. The four allowed aliases remain distinct. This argument is specific to this source revision.

For a word containing d denials there are 4^d raw preimages. The weighted count at length k must be 8^k. The canonical count must be 5^k. The search traverses lengths in ascending order and the canonical alphabet in lexical order. Each representative runs twice on all 14 versions, from fresh factories, to completion. The 3,784,180 canonical calls per version per pass correspond to 105,957,040 handler invocations for these two passes. Eight actual singletons are also measured separately. This offline search is far more expensive than running any winning suite once.

[catalog.json](catalog.json) records both counts at every length, failure-vector multiplicities over the nine version columns, review counts and the distribution of step separations among full detections. Its digest covers the ASCII per-call verdict strings in canonical traversal order and version order `v01` through `v14`. Cell widths follow path lengths. Only one copy is hashed after checking equality of repeats.

Two additional measurements check the modeling choices.

1. [native.py](native.py) runs all 4,680 **raw** words through length four via `HistoryTrial`, including all denial aliases. The ledger and the library must agree on every path, both captures must agree, and every step verdict must equal the canonical result. Three native batches repeat the eight singletons, giving 18,072 calls per pass and version, or 542,160 across two passes and 15 versions including the direct reference.
2. The three selected plans run in their entirety through `HistoryTrial` on the first matched, regular and rotated pairs. Every winner must have the same signatures across these pairs. Optional local Oscar replays of those plans compare all returned events against the memory-backed captures. This amounts to (14 + 22 + 15) × 15 × 2 × 3 = 4,590 calls on each backend. The alternate pairs are consistency checks on related records.

## Why the reduction is exact

A detection requirement for version i is covered by a failure of i. A separation requirement for i and j is covered by a known pass on one and failure on the other **at the same observation position**. Session-level observation gives one position per path. Step-level observation gives one per invocation. A path has a fixed set of requirements because the handler resets. A suite satisfies the union of those sets. For nine failures there are nine detection requirements and 36 optional pair requirements.

Keeping detection makes the all-pass response a separate possibility even if every pair of fault columns differs. One can view this as a weighted test-cover problem with a clean reference. The literature on [test-suite reduction by Harrold, Gupta and Soffa](https://doi.org/10.1145/152388.152391) relates tests to requirements. [De Bontridder et al.](https://doi.org/10.1007/3-540-45749-6_23) treat pair separation as test cover. We apply these established objectives to reset costs and two granularities of recorded evidence.

There are two independent reductions before subset search.

- **Session verdicts.** [matrix.json](matrix.json) contains the eight raw mandatory paths and the first, hence shortest and lexicographically earliest, optional witness for each of 55 distinct nine-bit failure vectors.
- **Step verdicts.** The cold paths already detect and distinguish `v04` and `v11` from one another and all other versions. Only the seven remaining faults and a hypothetical all-pass column need further separation. For each optional path, classify these eight columns by equality of their full step strings. The partition fixes every residual detection and separation requirement. [steps.json](steps.json) contains the eight required paths and the earliest witness for each of 506 partitions.

An equal-profile substitute preserves all relevant requirements and costs no more. If the substitute is already present, dropping the duplicate only decreases cost. This also preserves optima under any shorter horizon, since a retained replacement cannot be longer. The representative counts do not measure how often a raw path occurs. Only the weighted catalog supports that calculation.

[solver.py](solver.py) removes requirements already satisfied by mandatory rows and retains the cheapest option for each residual mask. Starting with the required rows, it processes each optional row once. For every previously reachable mask it considers skipping that row or taking its union and adding its cost. For equal masks only the cheapest prefix matters to future rows. Ties prefer fewer sessions and then the lexicographically earliest sorted list of (length, step tuple) keys. The snapshot at each row prevents repeated use. Induction on processed rows gives the exact optimum for every reachable mask. Under a budget, detection count comes first, then separation count for diagnosis, then cost and these tie rules.

## A second proof without that algorithm

[audit.py](audit.py) imports the original handlers directly, sorts invoices by timestamp and evaluates the recorded representatives without using the library, the study modules or the optimizer. It recursively enumerates **all affordable subsets** of the published matrices, even redundant options. It concatenates actual verdict strings and counts distinct column pairs. It verifies every reported budget point through each optimum, all winner paths, signatures and the uniform counts. The default pass assumes candidate completeness. With `--deep`, it additionally reconstructs the entire canonical population, cycling the denied aliases by step position, and checks the first representative for every profile, the verdict digest and the weighted counts.

| Target | Cheaper representative subsets checked | Successful below bound | Successful representative subsets at bound |
| --- | ---: | ---: | ---: |
| 14 calls, detection | 138 | 0 | 1 |
| 22 calls, session diagnosis | 62,921 | 0 | 28 |
| 15 calls, step diagnosis | 537 | 0 | 1 |

The [certificate](certificate.json) includes counts at each **exact cost over representative subsets** and SHA-256 digests for the four standard data files. The counts can omit longer realizations of the same profile. For example, the path matrix represents a full detection by a six-step path, even though seven-step full detections also exist. The reduction proves the minimum and the budget frontier. It does not count every optimal raw suite. Digests detect drift against this archive and provide no external attestation.

Two simpler lower bounds explain part of the result. Triggering `v06` needs at least four allowed visits to one buyer. Exposing `v01` also needs the other buyer, and `v05` needs a denial. Thus at least six extra calls are needed even across multiple optional paths. For session diagnosis, the seven residual faults and the all-pass column need eight distinct binary strings, hence at least three more sessions. Each published winner also achieves the fewest possible sessions for its goal. A uniform nonnegative surcharge per session therefore preserves all three winners.

## Sensitivity and comparisons

| Maximum session length | Cost to detect all | Cost to diagnose by session | Cost to diagnose by step |
| ---: | ---: | ---: | ---: |
| 1–3 | Infeasible | Infeasible | Infeasible |
| 4 | 18 | 22 | 18 |
| 5 | 16 | 22 | 17 |
| 6 | 14 | 22 | 17 |
| 7–8 | 14 | 22 | 15 |

[compare.py](compare.py) records the following comparisons under separate keys in [results.json](results.json).

- `static` uses the original 22-call plan, all 64 isolated ordered pairs plus the cold controls, and the 512 previously defined 82-call circuit designs. It checks the isolated misses and packed detection histogram against the prior archive before reporting separation. Every design uses the same fresh-path scoring.
- `greedy` maximizes newly met requirements per call. Detection alone uses nine requirements, diagnosis uses all 45 with equal weight. Ratios use exact fractions. Equal ratios prefer shorter paths, then lexical order. Under a cap, unaffordable options are ignored. Selection stops when no affordable option adds a requirement.
- `same_shape_uniform` fixes every winner's reset pattern and path lengths. Six- and seven-call cases are direct weighted counts. The 22-call case takes one length-four word and two different length-five words, ignoring their order. Two draws from a profile of size n contribute n(n−1)/2 choices. Different profiles of sizes m and n contribute mn. The checker independently counts ordered draws and divides by two. No execution of trillions of suites is implied.
- `omit_one_label` removes one of the nine fault columns at a time and chooses a fresh optimum for the eight retained columns using the same deterministic ties. It then scores the omitted fault. Removing a column can only merge the retained equivalence classes, so the earlier shortest representatives remain sufficient. The selected path sets depend on tie-breaking. This retrospective check cannot model unknown fault distributions.

## Recreate the archive

From the repository root, choose a fresh output directory for the following example.

```sh
python3 -I -S -B research/minimum_replay/run.py --export replay-check
python3 -I -S -B research/minimum_replay/audit.py --directory replay-check --deep --json > replay-check/certificate.json
python3 -I -S -B research/minimum_replay/audit.py --directory replay-check
```

The optional Oscar record is separate. With the [documented environment](../../integrations/oscar_orders/README.md) active, `python -I -B research/minimum_replay/run.py --oscar-json` emits the local replay record. The standard check and certificate do not depend on the presence of that environment.

All proofs depend on deterministic resets and the fixed oracle, menu, labels and depth. They do not extend to concurrent activity, multi-fault combinations, larger alphabets, stochastic handlers, arbitrary truncation after failures, or changes to the business rule. No external system is queried by the study.
