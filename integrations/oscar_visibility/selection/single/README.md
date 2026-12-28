# Check both sources in one order lookup

A controller can declare the latest order while its template displays an older order at the same price. A complete page receipt can contain both keys. This test checks the declared source and the object that supplied the amount during **the same lookup**.

## Use the installed API

The wheel built from this revision includes both helpers. They import without Django. In a synchronous test, supply a fresh observer for each invocation. The [live example](run.py) uses an unmodified Oscar view, a fixture-owned Django template and a disposable SQLite WAL store.

```python
from rowprobekit import check_visibility, selected_row


def selected():
    return selected_row(trace.rows, trace.events, rendered=trace.final_amount, direct=trace.direct)


result = check_visibility(
    reader,
    previous=old,
    expected=new,
    committed=writer_readback,
    lookup=render_card,
    probe=read_latest,
    fetched_keys=cursor_log.order_keys,
    selected=selected,
)
assert result["verdict"] == "pass", result
```

Here `trace` and `cursor_log` are test-owned observers. The lookup returns the declared key and the actual displayed amount. Each private pair uses plain integers or strings.

- Before rendering, snapshot `trace.rows` as a tuple of `(object, loaded_key)` pairs from the materialized page. Avoid evaluating a lazy page a second time.
- Record `(object, amount)` at the final formatter. Freeze these events as a tuple. Normalize both the fragment and final output to the same units. Set `direct=True` only when this formatter supplies the entire output. The [Django example](../card.py) verifies the terminal template node.
- `selected_row` checks one event, an unchanged value and a unique identity match using `is`. It returns a **private** source and reply pair or `None`. An existing trusted observer can supply that pair directly.
- `fetched_keys` must separately report the complete cursor log. Use `()` for observed zero rows and `None` for missing coverage. Both observers must be passive. The checker runs at most one independent final SELECT on the same reader.

Omitting `selected` preserves the [original API](../../../django_visibility/README.md). Explicit `selected=None` cannot clear the gate. The public result adds `declared` and `selected` diagnoses. Top-level `origin` and `reply` still describe the declaration. A proven failure survives a missing observation on the other side. Shared execution errors stop the check.

## Run a CI case

Use the [Oscar pins](../../../oscar_orders/requirements.txt) and run each command in a fresh process.

```sh
python -IB integrations/oscar_visibility/selection/single/run.py --case equal normal
python -IB integrations/oscar_visibility/selection/single/run.py --case equal wrong_display
python -IB integrations/oscar_visibility/selection/single/run.py --case equal wrong_claim
python -IB integrations/oscar_visibility/selection/single/run.py --case equal hidden
python -IB integrations/oscar_visibility/selection/single/run.py --case equal broken
```

The expected exits are **0, 1, 1, 3, 2**. The two failures identify `wrong_selection` and `wrong_claim`. A hidden formatter call requires review. A render exception is an error. `--case` never runs the baseline or a second marker render.

### Start without Oscar

Use [the standalone Django template](../../../../examples/django_selection.py) with the package built from this revision. It creates an isolated SQLite database. For an installed-wheel test, copy [test_example.py](test_example.py) beside the example in an empty directory and run `python -IB test_example.py`. It checks all six exit codes and the redacted diagnoses. The standalone mode names use hyphens.

## Verify the comparison

```sh
python -IB integrations/oscar_visibility/selection/single/run.py --check
python -IB integrations/oscar_visibility/selection/single/test_single.py
```

For each [condition](../README.md), the single check finishes before the two independent reference sessions start. The runner compares both diagnoses and the combined verdict twice. `--check` verifies the [snapshot](results.json), including intentional failures. `--json` prints a fresh comparison.

All 18 verdicts agreed. Two passed, nine failed, five required review and two raised controlled errors.

| Across two passes | Paired | Single |
| --- | ---: | ---: |
| Sessions | 72 | 36 |
| Initial SELECTs | 144 | 72 |
| Writer checks | 72 | 36 |
| Lookup SELECTs | 128 | 64 |
| Reader probes | 48 | 28 |
| Total SELECTs | 392 | 200 |

The reference also performs 64 marker renders with zero SQL. Counts exclude migrations and seeding. The measurements cover these injected controls only. The checker trusts the cursor, the terminal binding and the commit evidence. It cannot authenticate instrumentation or detect edits made after observation.

[How much work is inside one post-commit decision?](../cost/README.md) Compare lookup only, declared, single and paired runs with the same two prices. The data separate query budgets from timing variation across processes.
