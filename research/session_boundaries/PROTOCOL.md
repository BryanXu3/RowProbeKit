# Can equal transition coverage hide different defects?

An exploratory test of the order-history harness. The fixture labels and earlier short-path results are already known. This is a design check on a finite model, with no claim of random sampling, preregistration or discovery in Django Oscar.

## Inputs and unit

Use the [frozen handlers](../../integrations/oscar_orders/variants.py) and the first matched, regular and rotated buyer pairs from the [relabelled order sample](../../integrations/oscar_orders/sample.json). Evaluate all 14 versions against a direct lookup. Nine faults, three correct controls and two missing-evidence cases stay separate. A suite **detects** a fault when at least one path fails the joint reply-and-origin check. A `review` never counts as detection.

The menu has eight calls. `B2D` means buyer B, second-latest order, blocked. `A1F` asks for buyer A's latest order with permission. A new handler starts each path. A step in the next path cannot finish a transition from the previous path. Each arm runs twice. Check every path against the independent position-based ledger, with identical repeats required.

## Designs

1. **Isolated.** Execute the 64 ordered pairs (including self-pairs) in 64 fresh sessions. Together with eight required cold controls this costs 136 calls per arm per pass.
2. **Packed.** For each seed 0 through 7, build one Euler circuit of the complete directed menu graph. Start at `A1F`. Hierholzer's algorithm consumes outgoing edges in ascending order of the SHA-256 bytes of `seed:from:to`, with decimal seeds. Consider each of the 64 rotations. Partition the circuit into edge counts `7,7,7,7,6,6,6,6,6,6`. Repeat the shared endpoint in a new session at each cut. Each design has ten paths plus the eight cold controls. Within the harness limit of eight calls per path, 64 transitions require at least ⌈64/7⌉ = 10 nontrivial paths and therefore at least 64 + 10 + 8 = **82 calls**. This lower bound concerns adjacent coverage only.
3. **Matched swaps.** For every packed design, compare every pair of equal-length paths meeting at the same step at the same interior position. Exchange the tails after the meeting point only when both prefixes differ, both tails differ and the two tails have identical permission masks. Count each distinct neighbour once per parent (ignore path order). This preserves each path's allow/deny sequence, the multiset of calls at each depth, cold starts, ends, all within-session transition counts and the budget. It can change which histories reach a call.

## Checks and reporting

- Report counts across **all 512** packed designs and all matched parent–neighbour comparisons. Stratify by seed, retain per-version detection counts, and state whether results agree across the three pairs. Neighbours, rotations and buyer pairs share data. They are not independent statistical samples.
- Reuse a measured path only because the handlers are deterministic and every path resets. Cross-check the capture with both the library and an independent ledger. Report unique paths and the number of complete suite verdicts that use them. Compare the isolated design descriptively, since it costs more.
- Show the first matched swap in seed, rotation, path-index and split order that changes any fault verdict on the first matched pair. If none exists, report that result. Prefer the lowest numbered changed version for the step trace. Replay both complete suites with fresh handlers and compare the captured events with the memoized verdicts. Provide an optional second replay against the local Oscar order-history view.
- This is **adjacent directed** coverage. It differs from covering ordered subsequences with intervening actions, as discussed in [Kuhn et al., Ordered t-way Combinations for Testing State-based Systems](https://www.nist.gov/publications/ordered-t-way-combinations-testing-state-based-systems). A passing suite makes no assertion about untested histories, uninstrumented reads or live systems.
