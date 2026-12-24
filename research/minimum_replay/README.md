# What does a single session verdict cost?

[RowProbeKit](../../README.md) · [Order demo](https://bryanxu3.github.io/RowProbeKit/#view=shop&lang=en) · [English guide](../../README.en.md) · [中文指南](../../README.zh-CN.md)

A regression test can turn red for every known fault and still give an engineer very little help deciding which fault returned. Here, **seven different order-display bugs produce the same failure signature** on a minimum detection suite.

We measured nine seeded faults, three correct implementations and two incomplete-evidence cases. All three solutions below start with the same eight mandatory cold controls. Each remaining line of requests starts a fresh session. A call costs one unit per implementation per pass, including denials.

| What the suite must do | Evidence retained | Minimum calls | Detected | Fault pairs distinguished |
| --- | --- | ---: | ---: | ---: |
| Reproduce every fault | One verdict per session | **14** | 9/9 | 15/36 |
| Reproduce and distinguish all nine | One verdict per session | **22** | 9/9 | 36/36 |
| Reproduce and distinguish all nine | One verdict per call | **15** | 9/9 | 36/36 |

These are bounded optima for the [frozen handlers](../../integrations/oscar_orders/variants.py), the first matched buyer pair, and paths of at most eight requests. Detection uses the reply **and** the order of origin. Diagnosis here means distinguishing the nine individual fixtures from each other and from an all-pass implementation. It cannot identify a cause outside that set.

[Use your own matrix](INPUT.md) · [Protocol and proof](PROTOCOL.md) · [Results](results.json) · [Certificate](certificate.json) · [Earlier session study](../session_boundaries/README.md)

## Replay it

From the repository root, Python 3.11+ and the standard library suffice. The first command runs all three winners on the first matched, regular and rotated pairs. The second checks the recorded candidate matrices by subset enumeration. The last two regenerate the measurements independently.

```sh
python3 -I -S -B research/minimum_replay/run.py
python3 -I -S -B research/minimum_replay/audit.py
python3 -I -S -B research/minimum_replay/run.py --check
python3 -I -S -B research/minimum_replay/audit.py --deep
```

For a separate synthetic example or the solver alone, run the following commands.

```sh
python3 -I -S -B research/minimum_replay/example.py
python3 -I -S -B research/minimum_replay/solver.py research/minimum_replay/matrix.json --goal detect
python3 -I -S -B research/minimum_replay/solver.py research/minimum_replay/matrix.json --budget 21
python3 -I -S -B research/minimum_replay/solver.py research/minimum_replay/steps.json --require-all
python3 -I -S -B research/minimum_replay/test_minimum_replay.py
```

## The seven-way collision

`A1F` asks for buyer A's latest order. Rank 2 means the prior order. `D` blocks a request and `F` permits it. The cold controls execute `A1F A1D A2F A2D B1F B1D B2F B2D` **as eight separate sessions**. Those controls already detect and distinguish `v04` and `v11`.

For the remaining seven, the 14-call suite adds just one six-call session. The 15-call suite inserts one more lookup of A's second order before switching buyers.

```text
14 calls    A1F A1D A2F A1F     B1F A2F
15 calls    A1F A1D A2F A1F A2F B1F A2F
```

Each digit below represents a pass (`0`) or a failure (`1`). The common eight zeroes from cold controls are omitted for these seven fixtures.

| Fault | 14 calls, session verdict | 14 calls, per step | 15 calls, per step | 22 calls, three session verdicts |
| --- | :---: | :---: | :---: | :---: |
| `v01` Rank-only cache | `1` | `000010` | `0000010` | `101` |
| `v05` Stale panel after denial | `1` | `001000` | `0010000` | `110` |
| `v06` Misaligned recent orders | `1` | `000001` | `0000100` | `010` |
| `v08` Buyer-only cache | `1` | `001001` | `0010101` | `111` |
| `v10` Stale panel on return | `1` | `000001` | `0000001` | `001` |
| `v13` Rank carried across buyers | `1` | `000001` | `0000011` | `100` |
| `v14` Detail overwrites overview | `1` | `000100` | `0001000` | `011` |

The original six-call session lumps `v06`, `v10` and `v13` together even if you keep every verdict. All first fail on the last `A2F`. With the extra lookup, `v06` fails at step five while A is still active, `v13` fails on both buyer changes, and `v10` fails only on the return to A. This requires recording **all** steps and continuing after the first failure. The best alternative 14-call suite still distinguishes only 34/36 pairs at step level.

For `v01`, step six of the longer path expects `o00892` and receives `o00683`. Both orders cost £75.60. Checking the price alone would miss this event. The [first discrepancy for every fixture](results.json) is stored under `native.examples`, with prices in pence and one-based session and step numbers.

If only one verdict survives per session, the 22-call solution uses three additional sessions. The three bits in the last column above occupy every nonzero binary pattern. The all-pass implementation retains `000`.

```text
A1F A1D A2F B1F
A1F A1D A2F A1F A1F
A1F A2F B2F A2F A1F
```

## Why the two objectives matter

The historical 22-call [adapter plan](../../integrations/oscar_orders/adapter.py) reproduces 5/9 faults and distinguishes 30/36 pairs. Testing every ordered two-call path in isolation costs 136 calls and gives the same counts, with a different set of misses. Both are static plans. The optimizer has access to prior fault measurements, so their scores measure different uses of a test budget.

In the [earlier experiment](../session_boundaries/PROTOCOL.md), all 512 packed suites cover 64/64 directed transitions in 82 calls. Of the **162** suites detecting all nine faults, **79** distinguish every pair by session and **149** distinguish every pair by step. In seed 2, rotation 1, the session verdicts for `v06` and `v14` coincide. These designs share paths and buyer records.

A cost-weighted greedy selector exposes the reverse problem. With 22 calls available it spends 20, distinguishes 36/36 fault pairs, yet misses `v06`. That fixture has an all-pass signature, indistinguishable from a clean implementation. Our diagnosis objective explicitly requires both detection and pairwise separation.

| Greedy objective | Budget cap | Used | Detected | Distinguished | Cost when allowed to finish |
| --- | ---: | ---: | ---: | ---: | ---: |
| Detection | 14 | 12 | 7/9 | 25/36 | 17 |
| Diagnosis by session | 22 | 20 | 8/9 | 36/36 | 24 |
| Diagnosis by step | 15 | 15 | 8/9 | 35/36 | 19 |

The greedy and exact selectors see the same measurements. For a second comparison, choose distinct raw paths uniformly without replacement at each length, keeping the cold controls and the winner's length profile. The following counts are exact over these finite choices.

| Extra lengths | Uniform suites | Detect all nine | Meet the corresponding objective |
| --- | ---: | ---: | ---: |
| 6 | 262,144 | 336 | 336 for detection |
| 4, 5, 5 | 2,198,956,146,688 | 3,457,398,144 | 132,096 for session diagnosis |
| 7 | 2,097,152 | 12,736 | 248 for step diagnosis |

## What this leaves unresolved

This is a post-hoc reduction of **known** regression cases. We reran selection nine times per objective with one fault column withheld each time. The detection selector caught the omitted fault in only **5/9** runs. With step diagnosis, the omitted fault appeared in 7/9 runs but was both detected and distinct in only **3/9**. These are sensitivity checks on a small, related fixture family. They provide no estimate of performance on future defects.

The two evidence-gap controls (`v02`, `v09`) require review in every winner. The three correct versions (`v03`, `v07`, `v12`) always pass. Separate local Django Oscar replays matched all 4,590 returned events across the three plans and three buyer pairs, including both passes and the reference. The [2,712 order SELECTs](oscar.json) check the local lookup adapter. The faulty display logic lives in this repository.

An already prepared optional environment can replay this last check with `python -I -B research/minimum_replay/run.py --oscar`. See the [pinned dependencies](../../integrations/oscar_orders/requirements.txt). All other commands above work without Django.

The [relabelled ledger](../../THIRD_PARTY_NOTICES.md) derives from D. Chen, [Online Retail](https://doi.org/10.24432/C5BW33), UCI, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

## Related questions

[Test Suite Reduction for Fault Detection and Localization](https://www.inf.u-szeged.hu/~beszedes/research/CR-csmr18wcre21_submission_54.pdf)
motivates measuring detection and diagnosis separately. Here the diagnosis
target is deliberately narrower. Two *known handlers* must give different
pass/fail signatures. A unique signature cannot identify a source line or
reveal an unknown root cause.

[Ordered combinations](https://www.nist.gov/publications/ordered-t-way-combinations-testing-state-based-systems)
provide a structural criterion for stateful testing. The [adjacent-pair
study](../session_boundaries/) holds that coverage fixed. The present
optimization instead counts which faults the observations can distinguish,
under an explicit reset and reporting rule.

[Compare the seven signatures](#the-seven-way-collision) · [Replay a missing verdict](../missing_verdict/README.md#inspect-one-missing-result)
