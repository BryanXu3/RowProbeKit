# Why can a second SELECT return an old order after commit?

An order tool must return the amount and logical source of the **latest order committed before each call**. One buyer has order 1 for 4,200 pence. Between two lookups the fixture commits order 2 for the same amount. A correct-looking amount can conceal the wrong order.

In one run, Django issued two SELECTs and built two distinct model objects. Both objects represented order 1. The writer could read order 2, while the reader still saw order 1. The same reader saw order 2 immediately after its transaction ended.

## Reproduce locally

Use a fresh Python process with optional Django 5.2 available. The recorded run used Python 3.12.14, Django 5.2.20 and SQLite 3.53.1. Run from the source root.

```sh
python -IB research/trigger_sets/visibility/run.py --case equal clone session
python -IB research/trigger_sets/visibility/run.py --check
python -IB research/trigger_sets/visibility/test_visibility.py
python -IB research/trigger_sets/visibility/run.py --json
```

Select a cell in the [interactive comparison](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#visibility) for the corresponding `--case` command. This option runs the same complete schedule and prints just the selected observation.

The [runner](run.py) uses temporary local files, synthetic amounts and zero lock timeout. It starts no server and needs no Django project. `--check` compares the regenerated [measurements](results.json) byte for byte. A successful check means the experiment reproduced, including the expected failing gates.

## Two places to look for stale results

Each row shows the same committed update. The SELECT column counts statements inside the two tool calls. The reader column shows an independent SQL read on that connection after the second call. Every writer and every reader after transaction release returned order 2.

| QuerySet | Transaction | SELECTs | Orders returned | Same Python object | Reader |
| --- | --- | --- | --- | --- | --- |
| Reuse evaluated query | Whole session | 1, 0 | 1, 1 | Yes | 1 |
| Reuse evaluated query | Per call | 1, 0 | 1, 1 | Yes | 2 |
| Clone with `.all()` | Whole session | 1, 1 | 1, 1 | No | 1 |
| Clone with `.all()` | Per call | 1, 1 | 1, 2 | No | 2 |
| Build fresh query | Whole session | 1, 1 | 1, 1 | No | 1 |
| Build fresh query | Per call | 1, 1 | 1, 2 | No | 2 |

* **No second SELECT.** Iterating the same evaluated QuerySet reused its model instance. Even a new read transaction left this result cached.
* **Second SELECT, old order.** Both `.all()` and a fresh query reached SQLite. The first read had already established the session's snapshot. Ending that transaction before the next query allowed either strategy to see order 2. A separate control opens the transaction before the commit but delays its first read until afterwards. That read sees order 2.

Django describes [re-evaluating a QuerySet with `all()`](https://docs.djangoproject.com/en/5.2/ref/models/querysets/#all). The connection still observes [SQLite’s isolation rules](https://www.sqlite.org/isolation.html) in WAL mode.

The per-call contract matters. An application that promises a consistent snapshot for an entire workflow might intentionally keep order 1. Check the enclosing transaction boundary before changing it.

## Controls and counting

Every path starts with a new file in SQLite WAL mode, a fixture writer and a separate Django connection with `query_only` enabled. The harness inserts and commits before the `after` request, including the cold singleton. The tool takes no arguments. It orders by descending synthetic ID, limits to one row and iterates the QuerySet. Its source comes from the returned primary key. SQLite tracing records tool SELECTs. Three diagnostic reads per session run after the last lookup and are excluded from those counts.

[HistoryTrial](../../../src/rowprobekit/history.py) runs two cold controls and a two-call session twice. Both passes must agree. A direct SQL reference runs once per scenario with a transaction per call. The full and reply-only gates rescore the same captures. The 18 rows count configurations, with repeat passes folded together.

| Synthetic change | Full failures | Reply-only failures |
| --- | ---: | ---: |
| New order at 4,200 pence | 4 / 6 | 0 / 6 |
| New order at 5,700 pence | 4 / 6 | 4 / 6 |
| No new order | 0 / 6 | 0 / 6 |

All 36 cold gates passed. Across both passes the candidates made 144 lookups with 132 SELECTs, plus 24 reference lookups with 24 SELECTs. The [tests](test_visibility.py) also count statements through Django's execution wrapper. The 126 sessions include 56 committed updates and 378 diagnostic SELECTs. Initial table setup and insertion of order 1 are separate.

The [earlier clock study](../../../integrations/oscar_freshness/PROTOCOL.md) filters preloaded history at chosen times. This experiment commits an actual insert between reads. Its fixed interleaving measures these local configurations only. It gives no estimate of real traffic, replica lag or other database engines.

## Related checks

[Compare the same lookup at three PostgreSQL isolation levels](postgres/README.md). A new SELECT under Read Committed can see the newer order while the same transaction at Repeatable Read keeps the earlier snapshot. [Apply the observer to another Django test](../../../integrations/django_visibility/README.md) with one explicit probe and no SQL capture in the report.
