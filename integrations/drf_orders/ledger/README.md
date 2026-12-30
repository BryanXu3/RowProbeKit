# Can an old cache entry still return the right order and price?

In the [fixed-ledger replay](../windows/README.md), a buyer and an inclusive cutoff determined the latest visible order. Keep both fixed. Write a new order, correct a price or cancel a purchase between two GETs. The same key can now serve an older order, an earlier revision, or an amount when there is no active order at all.

[Try the reversal](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=ledger&key=row&change=restore&signal=advanced&lang=en) · [Inspect equal-price appends](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=ledger&key=grant&change=append&signal=advanced&price=equal&lang=en) · [中文接入手册](../../../project-docs/ORDERS.md#账本变了缓存还算新吗)

The first reversal in the [recorded observations](results.json) is £99.00 → £99.01 → £99.00. The final response bytes match and the observed order ID is correct. When the cache reuses the first fill, it serves row revision 1 after revision 3 committed. **Whether that matters is a contract decision.** A price lookup that accepts any identical value from the current order can pass. A caller that requires the current edition of the record must reject it. Keeping only the ID leaves that stronger obligation unresolved.

## Add a check to a Python test

The [SQLite example](../../../examples/revised_orders.py) uses only Python 3.11+ and this checkout. It warms a real `lru_cache`, commits two updates, scores the cached value, then clears the entry and tries again.

```sh
PYTHONPATH=src python3 -B examples/revised_orders.py
python3 -ISB integrations/drf_orders/ledger/audit.py --check
```

The example reports `same row pass`, `lost version review`, `cached fail` and `refreshed pass`. The second command independently checks counts, witness examples and timing arithmetic without executing Django.

For a successful lookup, provide the complete ordered list of currently permitted, active row aliases from a separate fixture. A trusted test plan supplies the first row’s expected revision and value. Obtain the actual alias and revision together at the final writer or original cache fill. A fresh SELECT after a hit would assign the **current** version to an **old** payload.

```python
from rowprobekit import check_latest, check_latest_version


def test_latest_bill():
    observed = {"visible": ["B", "A"], "source": "B", "expected": 9900, "reply": 9900}
    assert check_latest(**observed)["verdict"] == "pass"
    assert check_latest_version(**observed, expected_version=3, source_version=1) == {
        "reply": "match",
        "source": "current",
        "version": "different",
        "verdict": "fail",
    }
    gap = check_latest_version(**observed, expected_version=3, source_version=None)
    assert gap["verdict"] == "review"
```

- [`check_latest_version`](../../../src/rowprobekit/latest.py) compares opaque revision tokens only for the same current row. Use nonnegative JSON-safe integers or short aliases starting with a letter, followed by letters, digits, hyphens or underscores, up to 48 ASCII characters. Tokens need to distinguish all relevant revisions of that row, including deletion and recreation. The function checks only token equality.
- `source` is `current`, `stale`, `outside` or `unknown`. Here `outside` means absent from the active visible set. It can mean a cancellation or a grant change. `version` is `match`, `different`, `unrelated` for a different record, or `unknown`. Return values contain no input tokens, IDs or prices.
- Supply `None` for an unknown scope, missing alias or missing revision. A known value mismatch or wrong record still fails. An empty visible list prohibits every successful lookup. Validate denials, expected 404s, response bytes and other reads separately. This helper does not trace a service or generate a trusted reference.

## What was measured

[Billing](service.py) is a synchronous DRF endpoint over private SQLite and Django LocMemCache. Every strategy checks the authenticated test buyer and grant before any read. On a data fetch the queryset filters by buyer, active status and inclusive cutoff. The latest active order produces HTTP 200 with `{"pence":…}`. No active order produces HTTP 404 with `{"detail":"No active order."}`. Negative responses are never cached.

The [fixture](fixture.py) orders 926 public invoices by their existing ordinal within 176 buyers. A is earlier than B. It stages both requests with the same grant except in `narrow`. Data edits are committed in the disposable database. Grant revisions are supplied by the test principal. Each buyer has a separate ledger clock in SQLite. An edited row also has its own revision, which is distinct from both clocks.

| Change | Between the warm-up and probe | Probes per control |
| --- | --- | ---: |
| `append` | Insert B after initially omitting it. The cutoff already includes B. | 750 adjacent pairs |
| `backfill` | Insert the previously omitted A behind an existing B. | 176 |
| `correct` | Raise the latest amount by one penny. B moves to v2. | 176 |
| `restore` | Commit the increase, then restore the amount in another commit. B reaches v3. | 176 |
| `cancel` | Mark B inactive. A becomes current. | 176 |
| `empty` | Limit the grant to the earliest order and cancel that sole visible order. | 176 |
| `narrow` | Move the inclusive cutoff from B to A. Keep the ledger fixed. | 176 |
| `repeat` | Keep all entries and the grant unchanged. | 176 |

For `narrow`, `advanced` advances the **grant** revision and `held` simulates a missed grant update. For all other controls the switch affects the **ledger** clock. An advance is committed with each edit. In `repeat`, it deliberately changes only the clock. Row revisions always advance on edits in this matrix. A [separate test](test_native.py) bypasses that convention and shows a stale hit even with an ID-and-revision key.

### What each strategy misses

The table gives strict failures with the relevant clock advanced. A hit skips the amount query and may still read metadata. The final column splits metadata and amount SELECTs for `backfill`.

| Key after buyer | Append / 750 | Restore / 176 | Narrow / 176 | Backfill SELECTs |
| --- | ---: | ---: | ---: | ---: |
| `cutoff`, actual visible cutoff | 750 | 176 | 0 | 0 + 0 |
| `grant`, grant revision | 750 | 176 | 0 | 0 + 0 |
| `ledger`, buyer ledger clock | 0 | 0 | 176 | 176 + 176 |
| `both`, both clocks | 0 | 0 | 0 | 176 + 176 |
| `row`, query the latest active ID | 0 | 176 | 0 | 176 + 0 |
| `version`, query that ID and revision | 0 | 0 | 0 | 176 + 0 |
| `direct`, query the full row without caching | 0 | 0 | 0 | 0 + 176 |

- Four of the 750 adjacent pairs have equal totals. A stale append hit fails all 750 record checks, while a reply-only check detects 746. With no hit origin, the other four need review. Two buyers also have equal totals on their final two orders, so a cancelled latest order can be invisible to a price check.
- Holding a clock affects lookups that depend on it. The [two-clock key](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=ledger&key=both&change=append&signal=held&lang=en) misses all 750 appends when the ledger clock stays put. It misses 176 narrowed grants when the grant revision stays put.
- The [observer](observe.py) binds the actual serializer field read to one loaded model, checks the revision at load and at write, and stores that evidence with the payload in the watched arm. Hits recover the original record and token. The key and intervention never supply the origin. A direct read binds the serializer to the rendered amount. There are no later response rewrites in this adapter.
- The [native replay](native.py) alternates which arm runs first and checks status, bytes, cache events, writes and two types of SELECT for equality. Django and SQLite count the statements independently. Metadata queries select a clock, ID or ID and version. An amount query selects the full row, even if it returns nothing. The table excludes warm-ups, writes and fixture setup.
- Seven strategies × eight changes × two signal settings give 112 controls. Each arm has 27,748 warm-ups and 27,748 probes. That is 110,992 GETs across both arms. The 14 equal-price groups are subsets. Each exported example shows the first measured probe in that group, with local A/B labels and public amounts. Buyers and rows recur across controls. No count estimates a production error rate.

### Timing on one machine

The [timing script](timing.py) separately times DRF test-client GETs with no observer or query counter. For each scenario, it warms five buyers per strategy, then runs all six orders of three strategies. Each batch contains one timed probe per buyer. Values are medians of six batch means, rounded to microseconds per GET. [Recorded samples](timing.json) include every batch sum. Setup, edits, cache fills on the first GET, authentication setup and network time are excluded.

| Strategy | Unchanged, clock held | Backfill, clock advanced | Correction, clock advanced |
| --- | ---: | ---: | ---: |
| Both clocks | 173 µs | 283 µs | 274 µs |
| Latest ID and revision | 188 µs | 196 µs | 278 µs |
| Direct | 216 µs | 227 µs | 220 µs |

Here a backfill did not displace the current row. Reading the ID and revision let the cache avoid serialization. A correction required another query and direct reads were faster. Hardware, contention, payload size and storage latency can change this ordering.

## Replay a native case or verify a download

Use one fresh Python 3.12 process per invocation. Install the pinned optional dependencies in a separate environment.

```sh
workdir=$(mktemp -d)
python3.12 -m venv "$workdir/venv"
source "$workdir/venv/bin/activate"
python -m pip install -r integrations/drf_orders/requirements.txt .
python -IB integrations/drf_orders/ledger/test_native.py
python -IB integrations/drf_orders/ledger/run.py --check
python -IB integrations/drf_orders/ledger/timing.py --json
```

The complete check exits 0 when the archived measurements, including intentional failures, replay exactly. To gate one selection, use `--case KEY CHANGE SIGNAL` from the tables. An export contains the entire control, its first example and all evidence scores, including the nested equal-price subset on appends. Copy it into the checkout root to compare against fresh requests.

```sh
python -IB integrations/drf_orders/ledger/run.py --case row restore advanced --verify ledger-row-restore-advanced.json
python -IB integrations/drf_orders/ledger/run.py --case row restore advanced --evidence id
python -IB integrations/drf_orders/ledger/run.py --case grant append advanced --equal --evidence hidden
python -IB integrations/drf_orders/ledger/run.py --case version correct held
```

The expected exits are 1, 3, 3 and 0. A confirmed failure takes precedence over a review. A setup, argument or verification error exits 2. `--evidence id` withholds only the row revision on hits. `hidden` withholds the entire hit origin. `--equal` selects just the four equal-price appends for the exit decision. The printed control retains all scores.

The [route check](../../../scripts/check_ledger_routes.mjs) exercises all 378 selections with Node.js. With Python Playwright, Chrome and WebKit installed, the [browser checks](../../../scripts/ledger_browser.py) cover both languages, every control, saved downloads and local navigation.

```sh
node scripts/check_ledger_routes.mjs
python -IB scripts/ledger_browser.py --browser chrome
python -IB scripts/ledger_browser.py --browser webkit
```

The adapter is single-process and synchronous. It uses preset authentication, a trusted fixture, stable unique aliases and a deterministic order. No concurrent update occurs between the metadata and amount SELECTs. The study does not establish cross-worker invalidation, isolation under races, or a defect in a framework. Never run these model and cache hooks against an application database.

Source invoices from D. Chen’s [Online Retail](https://doi.org/10.24432/C5BW33), filtered and relabelled under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Inserts, edits, cancellations, grants and timing are controlled locally.
