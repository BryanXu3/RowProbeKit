# What does checking the final order cost?

A card shows £42. Both of a buyer’s orders cost £42. The controller names the new order in both runs. Can a test tell which object supplied the price without replaying the whole request?

[Compare the card and the measurements](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#display-equal-wrong_display) · [Raw observations](timings.json) · [Test fixture](../card.py)

The test uses the installed Oscar `OrderHistoryView` to fetch a two-order page. A small local Django template renders one card. The `normal` control selects the new order. The injected `wrong_display` control selects its predecessor. Both use fresh synthetic records in a disposable file-backed SQLite database.

## One decision

| Method | What the test checks | SELECTs after commit | Including setup reads | Normal, μs | Older order, μs |
| --- | --- | ---: | ---: | ---: | ---: |
| Bare | Business lookup alone, no verdict | 2 | 5 | 340.0 | 321.4 |
| Declared | Controller’s claim, cursor and independent probe | 3 | 6 | 357.5 | 344.5 |
| Single | Claim and final object in the same check | 3 | 6 | 382.0 | 364.3 |
| Paired | Two independent passes, one per source | 6 | 12 | 682.2 | 739.3 |

The declared check accepts the older card. Both joint checks reject it. In this fixture, checking both sources in the same call needs **no extra SELECT over the declared check**. The availability of a trustworthy formatter trace is a separate requirement. A missing observation must never silently turn into a pass. See the [18 controls](../single/README.md).

The times above are medians of five process medians. To estimate an incremental cost, subtract observations **inside the same block first**, take the median difference within each process and then the median across the five processes. These estimates do not equal the differences between columns of medians.

| Paired difference, μs | Normal | Older order |
| --- | ---: | ---: |
| Single minus bare | +49.4 | +39.5 |
| Single minus declared | +7.9 | +3.9 |
| Paired minus single | +332.5 | +374.2 |

The five single-minus-declared estimates span −4.8 to +17.1 μs on the normal path and −44.8 to +18.4 μs on the older card. Both signs occur. Treat the small time differences as uncertain. These are observations from one machine under concurrent use with no network hop. They do not establish production latency, throughput or a guaranteed speedup.

## Reproduce

Run from the repository root. The first command checks the saved block sizes, query budgets and summary arithmetic using only the Python standard library. For the rest, use a fresh interpreter in an environment with the [Oscar dependencies](../../../oscar_orders/requirements.txt).

```sh
python3 -ISB integrations/oscar_visibility/selection/cost/repeat.py --check
python -IB integrations/oscar_visibility/selection/cost/test_cost.py
python -IB integrations/oscar_visibility/selection/cost/run.py --check
python -IB integrations/oscar_visibility/selection/cost/run.py --rounds 1 --seed 17 --json
python -IB integrations/oscar_visibility/selection/cost/repeat.py --measure
```

The last two commands print JSON. The single process report includes the timing breakdown. The five-process report retains raw decision times in nanoseconds, in the method order in `methods`. Neither command replaces the recorded run. The checks enforce verdicts, bookkeeping and SQL budgets without imposing time thresholds.

## Measurement boundaries

- This run used Python 3.12.14, SQLite 3.53.1, Django 5.2.20 and django-oscar 4.2.1. Each of five fresh processes warmed the four paths, then ran all 24 method orders for each control. Each method occupies each position six times per control. The recorded seeds fix the shuffle, not timing noise.
- A block pairs four methods under the same control. Each method gets new records. Plain and instrumented trials run separately, alternating which goes first. The table uses only the plain `gate` timer based on `perf_counter_ns`. Instrumented phase durations belong to separate trials.
- The timer covers the second lookup through its check, including the final probe when present. The paired cost sums two gates. It excludes database setup, first reads, fixture writes, marker replays and the final merge across sessions. The setup column adds two initial SELECTs and one writer check per session. It excludes seeding and migrations.
- The bare run has no query logger in the timed region. Equivalent untimed runs check its counts before and after the measurements. The checked cases retain their test observers. Differences include observer overhead. This experiment does not isolate the cost of one Python instruction.
- Fresh processes and balanced order help distinguish launch variation from within-process variation. The design draws on [Kalibera and Jones, *Rigorous Benchmarking in Reasonable Time*](https://doi.org/10.1145/2464157.2464160) and the [pyperf guidance on repeated runs](https://pyperf.readthedocs.io/en/stable/run_benchmark.html). This is a custom paired experiment with descriptive statistics and no significance claim.
