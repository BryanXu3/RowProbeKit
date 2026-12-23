# Design before the erasure runs

This is a follow-up on known fixtures. The 15-call plan and fault labels are public inputs. The question is whether a single missing **verdict** makes an otherwise distinguishable regression ambiguous, and what the least expensive fixed replay is that tolerates every such loss.

## Observation and threat to validity

All requests execute in order with their original reset boundaries. Afterwards exactly one known call position in the report becomes unknown. An implementation is identified only by its per-call pass, failure or missing-evidence verdicts. A missing value cannot witness either a pass or a failure. Do not skip a request, roll back state, consult another pass, or run extra probes after learning the erased position. The second capture checks determinism and is unavailable to the decision rule.

Compare the nine seeded single faults against one another and against an all-pass implementation. The three correct controls should agree with this reference. The two incomplete-origin controls stay separate as reviews. No inference about simultaneous faults, adversarial changes to values, unknown positions, or production failure rates is intended.

## Measurements in order

1. Replay the published minimum step-level plan on the first matched pair. Grade against independent order expectations. For every call position, erase that position and report missed faults and newly ambiguous fault pairs. Keep all positions, including harmless ones.
2. Price every request, including denials and all eight mandatory singletons. Each optional path is a fresh session of two to eight calls. Seek the cheapest suite distinguishing every pair of the ten hypotheses after any one erasure. Break ties by fewer sessions and then sorted (length, lexical steps). Also price an extension that retains the published seven-step session. A simple upper bound uses a second copy with a different denied alias. This is a distinct native path with identical fixture behavior.
3. Regenerate all 488,280 canonical words through length eight on the frozen handlers. The four denied aliases are interchangeable by the early return in the pinned source. Preserve raw multiplicities and check the earlier full verdict digest. The prior shortest representatives for fault partitions are insufficient because they discard repeated disagreements. Count each pair's known disagreements within a session, clipped at two. Whole-session resets make those counts additive. Two known disagreements are necessary and sufficient because an erasure can remove at most one of them.
4. Search for exact optima. A lower bound may allow repeated identical optional paths, paying full cost each time, even though the native harness requires distinct paths. Any witness attaining this lower bound must be a valid native plan to establish the exact native result. Report an explicit gap if they differ. Count all candidate groups and independently exclude cheaper combinations. Run the selected plans through the native capture and mask each position directly, with no use of the optimization masks in the verdict check.
5. Check the winners on the first regular and rotated pairs as consistency checks. Compare actual events with a separately recorded optional Django Oscar replay if available. Keep the standard-library checks independent of the optional environment. Provide a separate evaluator for premeasured matrices, retaining any already unknown entries.

The unit is calls per implementation per pass. Search work, validation repetitions, database queries and resets themselves are reported separately where relevant. The costs assume that a full per-step record is normally available and that its one known omission is the only new loss.
