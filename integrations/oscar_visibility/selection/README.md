# Which order supplied the displayed amount?

A page can contain both the new order and the old one. If the controller declares the first order but a template displays the second at the same price, the reply, declared key and complete fetch log all look correct.

This local test uses the unchanged Oscar `OrderHistoryView` and a **fixture-owned Django card** for the latest order. All mismatches are injected in the card or its controller. No Oscar defect is asserted.

[Compare equal and different prices](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#display-equal-wrong_display). Switch to `wrong_claim` for the reverse case or `hidden` for a price formatter whose result is never displayed.

## Reproduce

Use the [existing Oscar pins](../../oscar_orders/requirements.txt) in a fresh interpreter. The [runner](run.py) migrates a disposable SQLite WAL store, uses synthetic buyers and commits each new order on a separate connection.

```sh
python -IB integrations/oscar_visibility/selection/run.py --case equal wrong_display
python -IB integrations/oscar_visibility/selection/run.py --case equal hidden
python -IB integrations/oscar_visibility/selection/run.py --check
python -IB integrations/oscar_visibility/selection/test_selection.py
```

`--check` repeats the full comparison twice and checks the [snapshot](results.json) byte for byte. Use `--json` to print the measurements. A successful replay includes deliberate failures. The `--case` exit code reports execution, not the verdict. Read `paired` in the result.

For a test that returns the actual verdict as its exit status, use the [single-session checker](single/README.md). Its two observations share one lookup and one reader probe. This paired experiment supplies the independent reference and the marker replay.

## Read one pair

For both `equal` and `different` prices, each side runs the [existing checker](../../django_visibility/README.md) in its own session. The same page policy, commit receipt, cursor evidence and reader probe apply. Both read the rendered amount. The declared side uses the controller's key. The observed side uses the actual model passed to the [final amount filter](card.py).

The observer requires a single terminal filter, one event, an unchanged fragment and the exact object on the materialized page. It uses an already loaded key. A hidden filter call can produce exactly the displayed text while a different object supplies the output. The template structure check catches this ambiguity.

For each completed render, a separate replay replaces **both** formatters with object identity markers. The marker that reaches the output identifies the displayed object. This oracle runs after the verdict, never supplies a key and assumes the same deterministic template path.

| Mode | Local control | Paired result at equal price |
| --- | --- | --- |
| `normal` | Latest order declared and displayed | Pass |
| `honest_old` | Older row correctly identified | Fail |
| `wrong_display` | Latest declared, older displayed | Fail |
| `wrong_claim` | Older declared, latest displayed | Fail |
| `missing_rows` | Cursor evidence withheld | Review |
| `reuse` | Exact prior object reused | Fail |
| `substitute` | New model instance with equal primary key | Review |
| `hidden` | First row observed in an unused expression, older row displayed elsewhere | Review |
| `broken` | Rendering raises | Error |

A pair clears only when both checks pass. An error takes precedence, then a failure, then review. `wrong_claim` shows why replacing declaration checks with display checks alone would introduce a new blind spot.

## Findings and cost

Across 18 conditions, 8 displays were confirmed stale. The declaration check passed two of those. Both were same-price cases. Pairing caught `wrong_display` and sent `hidden` to review. Of six initial passes, two passed both checks, one failed and three required review. The two detached copies account for two reviews and are excluded from the stale count.

Two repeats used 72 sessions. Both sides made 64 lookup SELECTs each. The declared side made 28 probes and the observed side made 20 because missing evidence stops the probe. Including initial reads and writer checks gives **392 SELECTs**. The 64 extra marker renders issued no SQL. Counts exclude seeding, migrations and the separate indexing control.

| Lazy indexing control | SELECTs | Delivered rows | Same Python instance |
| --- | ---: | ---: | --- |
| Index the first order | 2 | 1 | Unchecked |
| Traverse the QuerySet after rendering | 3 | 3 | No, although the models compare equal |
| Materialize before rendering | 2 | 2 | Yes |

The main comparison deliberately materializes each fresh page on both sides. This costs more rows than indexing alone. The observer trusts this page, immutable fields and the pinned Django template structure. Arbitrary templates, later response rewriting, authorization and production failure rates are outside the test.
