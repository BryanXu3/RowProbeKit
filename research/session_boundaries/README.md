# What 64 transitions leave out

A session can visit the right pair of requests with the wrong history. We checked how often this matters in a small invoice lookup model.

[Compare two traces](https://bryanxu3.github.io/RowProbeKit/research/session_boundaries/#equal-count) · [中文](https://bryanxu3.github.io/RowProbeKit/research/session_boundaries/#equal-count-zh) · [Protocol](PROTOCOL.md) · [Results](results.json) · [Handlers](../../integrations/oscar_orders/variants.py)

## Same score, different misses

These two suites both exercise **64 of 64** ordered adjacent pairs, including self-pairs. Each uses **82 calls** per implementation per pass. They find **seven of nine** seeded faults, but they disagree on two of them.

[![A misses v06 and v10. B misses v06 and v14. Both detect the other six fixtures.](figure.svg)](https://bryanxu3.github.io/RowProbeKit/research/session_boundaries/#equal-count)

A check means the suite detected a fault. A dash means it did not. In suite B, a customer switch exposes a stale display (`v10`). The path that exposed a stale order detail in `v14` has disappeared. This is a secondary example selected after counting all matched swaps.

## Reproduce it

From the root of a Git checkout, Python 3.11+ suffices. The first command executes the two equal-score suites. The second replays the first changed verdict under the ordering in the protocol. The last two commands test the construction and regenerate all the counts in memory.

```sh
python3 -I -S -B research/session_boundaries/run.py --equal-count
python3 -I -S -B research/session_boundaries/run.py
python3 -I -S -B research/session_boundaries/test_study.py
python3 -I -S -B research/session_boundaries/run.py --check
```

### Independent check

The [second implementation](audit.py) needs only Python, the two JSON inputs and the frozen handlers in [oscar_orders](../../integrations/oscar_orders). It groups compatible swaps by their shared request and remaining permission sequence, ranks orders by timestamp and calls the handlers directly. It imports neither the library nor the study code.

```sh
python3 -I -S -B research/session_boundaries/audit.py
```

The checker opens `results.json` only after it has recomputed all three buyer pairs and replayed both examples. A mismatch identifies the first differing field. This checks the enumeration and scoring. It shares the original fixtures and cannot establish that the fixtures represent live traffic.

### The first changed verdict

For buyer A, order 1 is the latest, order 2 is the prior one. `F` permits a lookup and `D` blocks it. Both sessions below reach the blocked call `A2D` at step six. Swap only their final requests.

| Session | First six calls | Suite A ends with | Suite B ends with |
| --- | --- | --- | --- |
| 6 | `B1D B1F A2F A1F B2F A2D` | `A1F` | `A2F` |
| 7 | `A1F B2D A2F B2D B1D A2D` | `A2F` | `A1F` |

The seventh session in suite B accesses the latest order, opens the prior detail, then returns to the latest. The blocked calls leave that state intact. The [v14 handler](../../integrations/oscar_orders/variants.py) returns the detail row `o00684` where the ledger expects `o00683`. In suite A the last request actually asks for order 2, so returning it is correct. That change raises the score from seven to eight.

### What stays fixed?

Each suite has ten multi-call paths and eight single-call controls. Each path gets a fresh handler. The shared vertex before the exchanged tails preserves both outgoing edges as a multiset. Equal lengths and matching permission masks preserve depth-specific request counts and every path's allow/deny sequence. The start and end multisets and total cost stay fixed. Which earlier calls precede a particular suffix can change.

Under the eight-call limit a path can cover at most seven transitions. Covering 64 therefore needs at least ten multi-call paths. Every path repeats one endpoint when the session resets. The resulting minimum is 64 transitions + 10 starts + 8 controls = **82**. This lower bound only applies to adjacent coverage under that limit.

## Full comparison

The isolated design costs 136 calls and catches five faults. Two of those already fail a single-call control. The packed designs cost 82 calls. Across 512 designs, three catch six faults, 189 catch seven, 158 catch eight, and 162 catch all nine.

| Fixture | Isolated pairs | Detected in packed designs | Matched swaps changing verdict |
| --- | --- | ---: | ---: |
| `v06` · recently used ranks | Miss | 217 / 512 | 48 |
| `v10` · customer switch | Miss | 501 / 512 | 20 |
| `v14` · detail retained on return | Miss | 273 / 512 | 51 |
| `v05` · resume after denial | Miss | 512 / 512 | 0 |
| `v01`, `v04`, `v08`, `v11`, `v13` | Detected | 512 / 512 each | 0 |

**109 of 1,098** eligible parent–neighbour comparisons change at least one fault verdict. Of those, 61 catch more faults after the swap, 47 catch fewer and one exchanges two detections at the same score. Ten comparisons change two verdicts. Sixty-two parent designs have no eligible swap. Of the 450 with a neighbour, 91 have at least one neighbour that differs.

| Circuit seed | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Matched swaps | 123 | 94 | 114 | 119 | 197 | 202 | 145 | 104 |
| Changed any verdict | 10 | 21 | 8 | 4 | 20 | 19 | 6 | 21 |

[Construction](design.py) runs before any fixture is queried. [Scoring](study.py) executes each distinct path twice on the frozen handlers through `HistoryTrial`. An independent [ledger oracle](../../integrations/oscar_orders/study.py) checks the resulting events. Identical cold starts let 1,924 distinct paths supply 1,611 suite evaluations per buyer pair, including the isolated baseline. Three correct controls never fail and two incomplete-origin cases never count as detections.

### Cross-check with Django Oscar

The full comparison uses an in-memory ledger. The two examples above can also be replayed via Oscar's local order-history view with all 14 handlers and the reference. This checks **every returned event**, including denials and order IDs, against the in-memory capture.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r integrations/oscar_orders/requirements.txt
.venv/bin/python -I -B research/session_boundaries/run.py --oscar
.venv/bin/python -I -B research/session_boundaries/run.py --equal-count --oscar
```

## Limits

These are correlated constructions on known seeded faults. The counts describe this finite family. They cannot estimate a production failure probability. The three buyer pairs give identical full verdicts because the handlers do not branch on amount and order IDs are unique. Treat those pairs as consistency checks. The order-history view supplies records, and the injected cache logic lives in this repository.

For a regression suite, retain the concrete failing path and its reset point alongside the coverage report. A new suite can preserve every transition and still remove that path.

The ledger uses a [relabelled sample](../../THIRD_PARTY_NOTICES.md) derived from D. Chen, [Online Retail](https://doi.org/10.24432/C5BW33), UCI, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
