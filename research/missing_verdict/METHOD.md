# From one disagreement to a missing-verdict guarantee

The [design](DESIGN.md) fixes the question, measurement order, objective and reset rules. The four-fault lower bound, the equal-length example, its one-call neighbor and the budget sensitivity were developed after inspecting the results. They are reported as derivations and follow-up checks on a finite population.

## What counts as evidence?

For complete binary columns, use the number of positions where the two verdicts differ. For a partially observed matrix, count only a known pass opposite a known failure. A missing position removes at most one such witness. Thus every possible erasure preserves a distinction exactly when there are at least two witnesses. The all-pass column makes detecting a particular fault a special case of this rule.

The [independent ledger](../../integrations/oscar_orders/study.py) checks status, price in pence and source order alias. A correct reply lacking its required origin is a review. The nine seeded fault columns are binary in this experiment. The three clean and two gap columns stay out of the optimization. Their expected behavior is checked throughout. All passes must agree before any simulated loss is applied.

## Why the earlier matrix cannot establish this optimum

Only seven faults remain indistinguishable from all-pass after the mandatory controls. The other two and the all-pass column already have at least two differences whenever a pair involves one of those other faults. This leaves 28 unresolved comparisons, including the seven detection requirements.

Each optional path contributes a count to each comparison independently of every other path. Counts above two add no further protection against one erasure. The [earlier reduction](../minimum_replay/PROTOCOL.md) only retained the distinction between zero and nonzero. The follow-up measures all paths again and records two masks per path. The first contains pairs that differ at least once. The second contains those that differ at least twice.

For paths A and B, the combined first mask is their union. The second mask is the union of both second masks and the intersection of both first masks. Each term describes a way a second disagreement can arise. Concatenating fresh sessions obeys the same rule by induction.

The pinned denied branch of [variants.py](../../integrations/oscar_orders/variants.py) returns before reading buyer or rank. Only `v05` changes state there, and it always sets the same pause flag. Replacing blocked aliases by `A1D` therefore preserves the observation sequence and future state. The [measurement code](measure.py) executes all 488,280 canonical words of lengths one through eight twice on 14 handlers, across 105,957,040 calls. It checks the trace digest against the prior archive and counts 19,173,960 represented raw words by alias multiplicity.

## Exact search and raw counts

There are 10,376 different clipped count profiles among optional words, compared with 506 earlier binary partitions. The search omits the all-zero profile because it cannot improve any distinction. It takes the shortest, lexically first path for each remaining profile and permits full-price repetitions when computing the lower bound. For every native plan there is a multiset of representatives with identical clipped counts and no greater cost. This argument goes in only one direction. The code separately verifies that the selected minimum can use distinct, native paths.

[results.json](results.json) records each exact cost in `search`. The search found no feasible multiset among 730,921 below 12 extra calls. At 12 calls, 759 of 1,943,208 representative multisets succeed. With the published path fixed, none of 331 cheaper multisets succeeds below six extra calls. Eight representative additions at cost six succeed. These denominators describe the relaxation. They cannot estimate the frequency of a raw suite.

The raw census uses every profile's full multiplicity **at each length**. For different lengths, multiply the number of words in the two groups. For equal lengths, count unordered pairs once and use n(n−1)/2 within a group of size n. The [certificate](certificate.json) proves that all minimum-cost solutions contain two sessions totaling twelve extra calls, or one six-step addition when retaining the earlier plan. This makes the length-specific census exhaustive over the optimum cost. It does not require executing every pair of words.

The [checker](audit.py) has no dependencies on the solver, RowProbeKit or the previous study's Python code. It independently orders invoices by timestamp and runs the pinned handlers with alternate denied aliases. It computes upper bounds on the sum of four clipped failure counts for every word. Since every minimum must attain the bound in each additional session, the checker then examines only these tight words. For each pair of tight words it concatenates the actual seven residual fault strings. It checks detection and deletes each position to test equality directly. It also replays all six recorded plans on the matched pair, including the original control paths and all fourteen versions.

## Why counting critical positions takes a third representation

The [budget sensitivity](frontier.py) fixes full nominal diagnosis and minimizes the number of distinct positions whose loss breaks it. The secondary rules minimize calls, sessions and then the sorted list of (length, lexical steps). The number of pairs at distance one can overstate the number of critical positions because a position can be the sole witness for several pairs.

For example, consider the four columns `0000`, `1000`, `0110`, `1110`. Change the last one to `0111`. Every pairwise distance clipped at two remains identical. Initially the first and second columns, and the third and fourth columns, both depend on position 1. After the change the latter pair depends on position 4. There are now two critical positions.

To retain this information, group all pairs with exactly one disagreement by its position. Store the unordered collection of nonempty groups together with the set of all distinguished pairs. When combining sessions, remove from each group every pair distinguished anywhere in the opposite session. Drop empty groups. Surviving groups count distinct critical positions because resets give the two sessions disjoint positions. This summary has **10,982** distinct values over the optional paths.

The search again uses shortest representatives with full-price repeats and verifies distinct native realizations. It checks every group combination within each cap, pruning an incomplete branch only when fewer than two calls remain to add a session. A longer path with identical summary cannot reduce the number of critical positions, which is why this reduction is valid for budget **caps**. It would be insufficient for a target involving a fraction of critical positions at an exact length. All four distinct frontier witnesses are replayed natively on the matched pair and checked by direct masking.

## Regeneration

The main, certificate, sensitivity and optional backend commands emit fresh JSON to stdout under `run.py --json`, `audit.py --json`, `frontier.py --json` and `run.py --oscar-json`, respectively. In the last case use an environment with the pinned optional dependencies. The default verification commands and their different scopes are listed in the [README](README.md). Digests bind local artifacts for drift detection. They are not external attestations.
