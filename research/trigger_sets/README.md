# What did the shortest replay leave out?

[Edit a session](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#v05) · [Compare test plans](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#transfer) · [Recorded results](results.json) · [Independent enumeration](audit.py) · [Optional Oscar replay](oscar.json)

A single regression test can hide two useful facts. Another request may work just as well as the one you kept. Adding back one call can also make the failure disappear.

In 4,990 failing combinations of an order fixture and a session, **277 had multiple minimal request sequences**. Every one involved the same injected fault. Its handler treats all blocked requests alike. When we combined the four blocked aliases into one action, the count fell to **zero**. Distinct reproductions can describe the same underlying behavior.

In **92** failing combinations, adding one step to a reproduction yielded a clean run. A debugger that assumes a longer session must still fail can miss these controls.

## A diagnosis and a regression test serve different purposes

[Replay a change of handler](transfer/README.md). Both minimal paths on one implementation end at the first wrong order. The next implementation returns that order correctly and fails on the next request. Retaining the original path catches the change.

From the repository root, `python3 -B run.py history --triggers --method repeat --path north revoked north south --test test_repeat.py` writes a private regression test and returns the original exit code 1. Use a fresh path outside any report. This expense lookup needs two North reads. [Replay it through MCP](mcp/README.md) to compare discovery costs under three search budgets.

The CLI accepts one built-in expense path. `--json` describes the search, while `--out` and `--verify` retain the full receipt. No live replay is possible from private logs alone. The research commands below also support order handlers and constructed examples.

For an independent database example, [compare an evaluated QuerySet with an earlier SQLite snapshot](visibility/README.md). The [interactive replay](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#visibility) separates an application cache hit from a second SELECT on an older read snapshot. Recomputing those measurements needs Django 5.2. The portable exporter checks the 18 stored observations without importing Django.

## Try one order session

Run from this checkout with Python 3.11+ and the standard library. Each command runs fresh local sessions.

```sh
python3 -I -S -B research/trigger_sets/run.py --case v05
python3 -I -S -B research/trigger_sets/run.py --case v05 --keep 1100
python3 -I -S -B research/trigger_sets/run.py --case v05 --outputs-only
python3 -I -S -B research/trigger_sets/run.py --case v13 --path A1F A2F A1F B2F --json
python3 -I -S -B research/trigger_sets/run.py --case v05 --max-sequences 4
python3 -I -S -B research/trigger_sets/run.py --check
```

`A1F` means buyer A's newest order with access allowed. `B2D` means buyer B's previous order with access denied. The faulty `v05` panel pauses after any denial and repeats its previous order on the next allowed request.

| Sequence | What the last lookup does |
| --- | --- |
| `A1F A1D A1F B2D B1F` | The selected session returns A's order for B. |
| `A1F A1D B1F` | The existing `--shrink` command keeps this first shortest reproduction. |
| `A1F B2D B1F` | Another shortest reproduction uses a different blocked request. |
| `A1F B1F` | Deleting the denial lets B's lookup pass. |
| `A1F A1D A1F B1F` | The extra lookup of A consumes the stale response. B's lookup passes. |

`--keep 1100` retains the first two positions and removes the next two. The final `B1F` stays fixed. Of the 16 ways to keep or drop the preceding positions, 14 spell distinct sequences because `A1F` occurs twice. Six reproduce the same wrong order. Eight pass. Both minimal paths require one preceding `A1F`. Neither particular denial is compulsory.

The first matched buyer pair has equal newest-order prices. With `--outputs-only`, the original session passes and there is no failure to explain. The default compares logical order origins as well.

The research CLI accepts all 14 order codes, the built-in expense methods and two constructed examples. `--path` replaces the default session with two to eight aliases. Use `--json` for every outcome and one-step edit, or omit `--case` to regenerate the complete study. The CLI exits successfully for a completed experiment even if its candidate failed. The original release decision stays in `verdict`.

## Use the API with a resettable handler

From the repository root, run this example with `PYTHONPATH=src python3 -B`. The source checkout contains the new API. The published 0.5.0 artifacts predate it.

```python
from rowprobekit import HistoryTrial, trigger_sets
from rowprobekit.history_demo import expense_factory, expense_plan

path = ["north", "revoked", "north", "south"]
trial = HistoryTrial(expense_plan() | {"paths": [path]})
reference = expense_factory("control")
candidate = expense_factory("repeat")
result = trigger_sets(trial, path, reference, candidate)

assert result.report["verdict"] == "fail"
assert result.complete
assert result.required == ("north", "north")
for sequence in result.minimal:
    focused = result.focused_trial(trial, sequence)
    assert focused.compare(reference, candidate)["verdict"] == "fail"

regression = result.regression_trial(trial)
assert regression.paths[: len(trial.paths)] == trial.paths
assert regression.compare(reference, candidate)["verdict"] == "fail"
public_summary = result.to_dict()
```

`regression_trial` retains all original paths and controls in order, adding only missing minimal paths after a complete search. If the original trial is already at capacity the extended plan can exceed a limit. No test is silently dropped. `minimal_trial` and `focused_trial` retain only the selected paths and their controls. Use them to inspect a finding in isolation.

Each factory must create a fresh, isolated, read-only session. The harness cannot reset an external service or guarantee that two factories really isolate state. Use safe synthetic inputs and public step and build labels. `trigger_sets_async` awaits each call and closes its session before starting another. A stored public receipt alone cannot drive this search.

The original [history plan](../../src/rowprobekit/history.py) runs first, including any other paths. The selected path stops being an explanation target at its first confirmed candidate failure. A later failure never replaces an earlier one. Subsequences retain that final occurrence and the order of whatever precedes it. Each selected subsequence runs in **two fresh sweeps**, each with two passes per build, including cold controls. The unchanged failing prefix must repeat. If the original plan already included a tested sequence, its result must agree too.

| `sequences[].outcome` | Evidence required |
| --- | --- |
| `same` | Clean reference, clean candidate lead-in and the same stable failure at the fixed endpoint. |
| `pass` | Both builds satisfy every expectation. |
| `different` | The endpoint fails with a different stable reply or required origin set. |
| `earlier` | A stable failure precedes the endpoint. It cannot explain a clean lead-in. |
| `unknown` | Missing evidence, unstable observations, invalid reference, interruption or an untested sequence. |

Endpoint comparison uses the exact status and type-sensitive JSON reply, with an unordered set of sources where required. Two wrong values can have the same redacted verdict. The API compares the values transiently. The returned object contains the unchanged redacted report and public search results. Its summary excludes requests, reply bodies and source IDs. Review aliases and the plan digest before sharing.

- **Minimal** means no proper ordered subsequence reproduces the same symptom. The implementation compares against every smaller match, including non-adjacent deletions. A proper subsequence with unknown evidence blocks certification.
- **Shortest** means no shorter match exists anywhere in the family. An unresolved shorter sequence blocks this claim. An unresolved tie can hide another shortest path. Use `complete` before treating either list as exhaustive.
- **Required** counts preceding aliases shared by every match. Repetitions count and the fixed endpoint is excluded. This multiset carries no order or sufficiency claim. The actual alternatives and their order appear in `minimal`. Incomplete searches return `None`.
- **Controls** start from every confirmed match and drop or add one preceding call within the original subsequence family. Positions count from one in the longer sequence. Equivalent edits share one row with all corresponding positions.

`max_sequences` limits distinct endpoint sequences per sweep to 1–128. A partial search reserves the unchanged prefix and starts with the shortest alternatives. If even the prefix and its singleton endpoint cannot fit together, only the original plan runs. Omitted sequences remain unknown. The research CLI skips the separate legacy baseline under a reduced cap. `tested` counts distinct sequences in a completed first sweep. `unknown` includes untested sequences. When the initial failure itself cannot be established there is no search family.

`calls` counts both builds, both passes, all cold controls and all stages. The maximum eight-step prefix has at most 128 different endpoint sequences and 583 calls per pass including additional cold controls. Each extra sweep costs at most 2,332 calls. The original plan has its own budget. A derived plan over the size limit returns `limit`. A replay exception returns `interrupted` with no invented call count. A changed anchor returns `changed` and certifies no matches. Initial capture errors propagate through the existing redacted history error handling.

## What does minimal mean?

[Zeller and Hildebrandt’s delta debugging paper](https://www.st.cs.uni-saarland.de/publications/files/zeller-tse-2002.pdf) distinguishes a test where no single element can be removed while preserving failure from stronger forms of minimality. Try [the nonmonotone example](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#constructed). Every single deletion passes, but removing several steps together can still reproduce the error.

Here the endpoint is fixed. A minimum has no proper ordered subsequence in the family that proves the same failure. A shortest path also minimizes length. Exhaustive enumeration is affordable because the entire prefix has at most eight steps. Inconclusive evidence prevents claiming a complete family. The search covers no substitutions or reordered calls.

To check the bundled view, run `python3 -ISB research/trigger_sets/export_view.py --check`. With Playwright and Chrome installed, `python3 -IB scripts/trigger_browser.py` checks both languages, links, six test plans and the response to an incomplete snapshot.

## How much does the single result omit?

We took the 512 suites from the [session-boundary design](../session_boundaries/design.py), deduplicated their seven- and eight-call sessions, and crossed all 1,024 distinct sessions with the [14 frozen handlers](../../integrations/oscar_orders/variants.py). The first [matched pair](../../integrations/oscar_orders/README.md) supplies the ledger. A unit is one handler and one session. Related sessions and repeated prefixes can contribute multiple units.

| Measurement | Count |
| --- | ---: |
| Pass / incomplete evidence / fail | 7,568 / 1,778 / 4,990 |
| Failures reproducible by the endpoint alone | 1,893 |
| Minimal request sequences, summed over failures | 5,355 |
| Kept by a single shortest result / additional minima | 4,990 / 365 |
| Failures with multiple minima before / after pooling blocked aliases | 277 / 0 |
| Failures with minima of different lengths | 0 |
| Failures with a passing one-step extension of any match | 92 |
| Failures with a different endpoint error / an earlier failure on a subsequence | 244 / 49 |

The last rows can overlap. `v05` accounts for 38 masking cases and `v13` for 54. In `v13`, `A1F B2F` fails, `A1F A2F B2F` passes, and `A1F A2F A1F B2F` fails again. In the `v10` example, `B2F A2F B2F` returns a different stale order, while `A1F B2F A1F B2F` already fails on the third request.

[The independent oracle](audit.py) calls two fresh raw handlers per sequence and checks native tuples against ledger entries. It enumerates position masks, breaks shortest ties by earliest positions and expands all proper subsets of each match. The library uses ordered combinations and a subsequence scan. The oracle also groups blocked aliases, requires their observed outcomes to agree and recomputes minimality. That grouping follows the frozen handlers' early denial branch and is specific to these fixtures.

For each handler, we sort sessions lexicographically and replay the first member of every observed stratum through both `isolate_history` and `trigger_sets`. Strata use the outcome and, for failures, indicators for a cold match, multiple minima, multiple pooled minima, unequal lengths, masking, a different endpoint and an earlier failure. These **40 cross-checks** compare the original reports, first shortest result, all subsequence outcomes, minimal and shortest sets, common counts and one-edit controls. The population totals come from the independent enumeration. `--check` verifies frozen input hashes, runs both computations and compares [results.json](results.json) byte for byte.

The six cases in the file are short demonstrations separate from the population counts. The expense example uses the existing repeat-cache handler. The two examples below are **constructed counterexamples**.

```sh
python3 -I -S -B research/trigger_sets/run.py --case constructed
python3 -I -S -B research/trigger_sets/run.py --case uncertain
PYTHONPATH=src python3 -S -B -m unittest discover -s tests -p test_trigger_sets.py
```

- In `constructed`, exactly `a z`, `b c z` and `a b c d z` trigger the target. Every one-step deletion of the full history passes. The two shorter paths are both minimal and only `a z` is shortest.
- In `uncertain`, `a b z` reproduces. `b z` returns a different source and `a z` lacks a required source. The legacy replay flags one unresolved shorter path. The new API withholds both minimal and shortest claims.

[The tests](../../tests/test_trigger_sets.py) also enumerate all 128 failure assignments to the seven proper endpoint subsequences of a four-step path. The full path always fails. This tests arbitrary non-monotone patterns separately from the order fixtures.

## Follow a read to the screen

The [read experiments](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#visibility) cover three separate questions. Can a read transaction see the latest commit? Did the [order query](../../integrations/oscar_visibility/README.md) fetch a page or only count it? Which of those objects supplied the [rendered amount](../../integrations/oscar_visibility/selection/README.md)? The view replays independent, pinned experiments with a different fixture at each stage. It has no connection to a shop.

## Optional local Django Oscar check

With [the pinned dependencies](../../integrations/oscar_orders/requirements.txt) installed, run in a fresh interpreter.

```sh
python -I -B research/trigger_sets/oscar_replay.py --check
```

The [replay](oscar_replay.py) loads the relabelled ledger into a read-only in-memory SQLite shop after migrations. It compares the first matched, regular and rotated buyer pairs for each of three cases, once with each search method. The raw events include session boundaries, request aliases, native responses and each logical lookup. Both backends produced identical events and results for **all 5,196 calls**. All nine combinations retained the same reproduction paths. The visible error did change across pairs for `v05`. Only the matched pair hid the wrong order behind an equal amount.

| Case | Single result, calls / SELECTs per pair | Full family, calls / SELECTs per pair |
| --- | ---: | ---: |
| `v05` | 260 / 138 | 420 / 224 |
| `v10` | 264 / 218 | 436 / 368 |
| `v13` | 144 / 128 | 208 / 192 |
| **Across all three pairs** | **2,004 / 1,452** | **3,192 / 2,352** |

The full search spends extra calls confirming controls. For `v05`, each build and pass needs 13 original calls, 46 search calls and either 6 focused or 46 full confirmation calls. [The recorded counters](oscar.json) attribute each order SELECT to its triggering request. A Django execution wrapper independently checks the order table and counts against the shop's own counters. Setup queries are excluded. Denials and cache hits can avoid a lookup.

The faults live in the repository's display handlers. Oscar supplies the local order lookup. This bounded comparison cannot identify an unknown cause, estimate production defect rates or certify reset behavior in a different application.

The [adapted order ledger](../../THIRD_PARTY_NOTICES.md) derives from D. Chen, [Online Retail](https://doi.org/10.24432/C5BW33), UCI, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). See the [data notes](../../integrations/oscar_orders/README.md) for the transformations.
