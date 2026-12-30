# Check one Django read after a committed change

Use [check_visibility](../../src/rowprobekit/django_visibility.py) in a synchronous local regression test when an existing lookup should return the latest committed record. A stale value can come from a previously evaluated QuerySet, a reader that still sees an earlier snapshot, or selection of the wrong record. This helper reports observable differences and withholds a diagnosis when evidence conflicts.

## Try the installed package

Install the wheel built from this revision. Importing the checker needs only Python 3.11 or newer. To run the [standalone example](../../examples/django_visibility.py), also install Django 5.2. You can copy that file alone. Run each command in a fresh interpreter.

```sh
python -IB django_visibility.py fresh
python -IB django_visibility.py reuse-count
python -IB django_visibility.py unknown
```

Each run creates a temporary SQLite store and inserts a second order for the same price from a separate writer. All three lookups execute one SELECT. The fresh QuerySet delivers one order and passes (exit 0). The reuse control counts orders but delivers no order rows and returns the old object (exit 1). The last run withholds the requested delivery evidence and stops for review before the probe (exit 3). Setup, usage and callback errors exit 2.

## Connect an existing lookup

Import the helper into your Django test. Start with an open reader and synthetic data. In this example `lookup()` wraps the real application method, `publish()` commits on a separate writer and returns the intended pair, and `read_back()` independently reads the committed record. Use `None` when the commit is unconfirmed.

```python
from django.db import connection
from rowprobekit.django_visibility import check_visibility


def probe():
    rows = Order.objects.using(connection.alias).filter(buyer=buyer)
    return rows.order_by("-id").values_list("pk", "pence").first()


old = lookup()
new = publish()
result = check_visibility(
    connection, previous=old, expected=new, committed=read_back(), lookup=lookup, probe=probe
)
self.assertEqual(result["verdict"], "pass", result)
```

Each observation is a private `(source_key, reply)` tuple of plain integers or strings. For example, return `order.pk, order.pence` from the object actually used to build the reply. Use a stable key unique across tenants. Normalize decimals to exact minor units. The two fields are checked separately, including when an update changes a price on the same row.

Use one fixed request and access scope throughout. Supply the expected pair from the fixture's contract. A writer can read its own pending change, so confirm transaction completion **before** accepting its read-back. The helper cannot authenticate a commit, verify your filter or detect an invented source. Keep other writers idle.

## Read the result

Only `pass` clears the test. The public dictionary contains fixed labels, counts and nulls. It keeps no SQL, parameters, identifiers, prices or exception text.

| Verdict and finding | Evidence |
| --- | --- |
| `pass / current` | Both the lookup and the reader probe agree with the confirmed pair. Zero observed SELECTs can pass. |
| `fail / reuse_possible` | The previous pair came back, the reader sees the new pair and the observer recorded zero SELECTs or zero delivered rows. Investigate reuse and unobserved data paths. |
| `fail / reader_behind` | The probe and the lookup both return the previous pair. Check transaction scope. A zero count leaves both explanations possible. |
| `fail / wrong_origin` or `wrong_reply` | The probe sees the expected pair. The lookup disagrees. Inspect `origin` and `reply` independently. |
| `review` | Missing or conflicting commit, source, query count, requested delivery log or probe evidence. The reader may also have changed. |
| `error` | The connection, observer or a callback failed. A raised `TimeoutError` is labelled by stage. The checker imposes no deadline. |

The checker never writes, retries, opens a connection or changes transaction settings. It calls the lookup at most once and then runs at most one independent probe. The probe must perform one fresh SELECT through the same Django connection. **That extra read can establish a snapshot or affect a cache.** Run this as the last check on a disposable fixture. Keep both callbacks read-only and fully evaluate results before returning.

`connection.execute_wrapper` observes successful plain SELECTs on this connection and thread. Unsupported statements such as CTEs yield unknown counts. Direct driver calls, other aliases and work on other threads can escape observation. If available, pass `corroborate=counter.read` to supply an independent lookup SELECT count before the probe. A missing or inconsistent count triggers review. Keep the counter side-effect free. The helper neither prevents writes by other code nor redacts logs emitted by your application or driver.

## Supply direct row evidence

Omit `fetched_keys` for the original SELECT-only contract. To require a complete delivery log, pass `fetched_keys=observer.order_keys`. This synchronous callback runs after the second lookup and before the probe. Return a tuple of private keys for **all** target rows actually delivered, including duplicates. Use an independent cursor observer with a known projection and verified customer scope. The [Oscar replay](../oscar_visibility/README.md) shows how to keep a paginator COUNT separate from the page.

- Return `()` only after observing the entire lookup and seeing zero target rows. Return `None` for missing, partial or untrusted coverage. Unknown keys or a malformed log also require review.
- A nonempty log requires a SELECT and must contain the application's source key. Other rows on the page cannot identify which one the application chose. A changed result with an empty log requires review because the observer cannot account for the change.
- Enabling the callback adds only `fetched_rows`, a count or null. It never substitutes for source evidence. Keep both observers passive. An extra Django SELECT during an observer callback triggers review.

The checker trusts your coverage and key mapping. It cannot authenticate an observer, check authorization across the page or infer reuse from a COUNT. An unchanged pair can pass with zero rows delivered.

## Check what reached the template

The [standalone example](../../examples/django_selection.py) renders two orders at the same price. Pass `selected` to compare the application's declaration and the final object on the same lookup.

```python
from rowprobekit import check_visibility, selected_row

result = check_visibility(
    connection,
    previous=previous,
    expected=expected,
    committed=committed,
    lookup=lookup,
    probe=probe,
    fetched_keys=trace.sealed_keys,
    selected=lambda: selected_row(trace.page, trace.events, rendered=trace.output, direct=trace.terminal),
)
```

Save `trace.page` as a tuple of (loaded object, original key) pairs. Capture `trace.events` as a tuple of (formatted object, normalized reply) pairs. Materialize the page once. Seal the cursor log by the end of `lookup`. Only set `terminal` to true when the formatter supplies the entire result. The helper requires a unique identity match and a single event whose value equals the output. Re-evaluating a lazy page could issue SQL and create new objects.

The [quotation replay](../odoo_snapshots/README.md) also uses `selected_row` outside Django. It binds each contribution to a materialized line before checking whether the entire export fits one approved quotation.

Inspect `declared` and `selected` separately. A correct claim paired with a wrong object yields `wrong_selection`. The inverse yields `wrong_claim`. Hidden output or an unbound copy cannot pass. Omitting `selected` preserves the original contract. Explicit `selected=None` requests a check with missing evidence. A requested check requires a complete fetched-key log.

## Preserve the reader

Keep lookup and probe in the intended reader context. Observers must never issue queries, consume lazy iterators or change a transaction. The checker reads [SQLite transaction state](https://docs.python.org/3/library/sqlite3.html#sqlite3.Connection.in_transaction) or [psycopg transaction status](https://www.psycopg.org/psycopg3/docs/api/objects.html#psycopg.ConnectionInfo.transaction_status) where available. An observable interruption triggers `review / reader_changed`. Starting a transaction implicitly on the first query is allowed. A transition hidden between observations can escape detection. [Repeat the PostgreSQL checks](../../research/trigger_sets/visibility/postgres/README.md).

## Replay the controls

Use a fresh interpreter with Django 5.2 installed. No network or external database is needed.

```sh
python -IB integrations/django_visibility/sample.py
python -IB integrations/django_visibility/test_visibility.py
```

The [sample](sample.py) runs the [SQLite WAL fixture](../../research/trigger_sets/visibility/README.md) with all three query strategies, both transaction scopes and three changes. It prints 18 diagnostic records, including intentional failures. The [tests](test_visibility.py) independently replay the full HistoryTrial and exercise a second business function for negotiated company rates. Across the 18 sample cases the second lookups made 12 SELECTs, plus 18 probe SELECTs. The sample excludes setup, priming and commit confirmation from those counts.
