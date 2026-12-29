# Does a buyer-specific cache key handle revocation?

A billing dashboard requests the latest order total. A warm cache can return the previous buyer’s amount, or keep returning the current buyer’s own amount after access is revoked. These are separate tests. The [interactive comparison](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&policy=shared&scenario=equal&lang=en) changes the cache key and timing of the grant check independently.

| Application control | Wrong source on equal-price switch | HTTP 200 after revocation | SELECTs on cold denial | Valid repeat hits |
| --- | ---: | ---: | ---: | ---: |
| Shared key, object check on miss | 52 / 52 | 176 / 176 | 176 | 176 / 176 |
| Buyer key, object check on miss | 0 / 52 | 176 / 176 | 176 | 176 / 176 |
| Shared key, early grant check | 52 / 52 | 0 / 176 | 0 | 176 / 176 |
| Buyer key, early grant check | 0 / 52 | 0 / 176 | 0 | 176 / 176 |

The shared-key responses for all 52 equal-price switches matched the expected status and JSON bytes. Withholding the origin of each hit moves all 52 from failure to review. In the unequal-price control the response alone detects every mix-up. On cold denial all four versions return 403. Checking the grant only after loading an object still reads one order per request.

If the same buyer keeps access but the allowed dates change, see the [grant-window replay](../windows/README.md). It separates out-of-scope orders from older orders that remain visible.

## Reproduce locally

Use a fresh checkout of `main`. The standard-library audit checks the exact [archive](results.json) against the frozen invoice digest, latest-price frequencies, buyer rotation and expected counts. It cannot prove that Django ran.

```sh
python3 -ISB integrations/drf_orders/latest/audit.py --check
python3 -ISB integrations/drf_orders/latest/test_audit.py
```

For native requests install the same [pinned dependencies](../requirements.txt) as the [list and detail replay](../README.md). After installation the test is offline. It uses a single interpreter, a private Django LocMemCache and read-only in-memory SQLite.

```sh
workdir=$(mktemp -d)
python3.12 -m venv "$workdir/venv"
source "$workdir/venv/bin/activate"
python -m pip install -r integrations/drf_orders/requirements.txt
python -IB integrations/drf_orders/latest/test_native.py
python -IB integrations/drf_orders/latest/run.py --check
```

Run a single control with `--case POLICY SCENARIO`. The policies are `shared`, `scoped`, `guarded` and `fixed`. The scenarios are `equal`, `different`, `revoked`, `repeat` and `cold`. For an export from the workbench, save it in the checkout root and add `--verify FILENAME`.

```sh
python -IB integrations/drf_orders/latest/run.py --case shared equal
python -IB integrations/drf_orders/latest/run.py --case scoped revoked
python -IB integrations/drf_orders/latest/run.py --case fixed revoked
python -IB integrations/drf_orders/latest/run.py --case fixed repeat --verify latest-fixed-repeat.json
```

The first two return 1 for a confirmed mismatch. The third and a matching fourth return 0. A setup or export mismatch returns 2. An unresolved combined check without a confirmed mismatch returns 3. The verdict covers status, amount and source, with full evidence. A cold denial with an unnecessary read passes that check. Inspect `selects` for the separate read constraint. The `hidden_*` fields rescore the same responses with cache-hit origins withheld.

## What crosses the boundary

1. **Expected order.** Take each buyer’s highest-minute order from the [frozen Oscar ledger](../../oscar_orders/sample.json). The 926 UCI Online Retail orders include 176 buyers. The 49 buyers with a matching latest amount form 26 unordered pairs. Test both directions. To preserve buyer frequency on each side, rotate the second column by the first offset yielding 52 unique unequal-price pairs, 13 positions. The repeat, revoked and cold scenarios each reuse all 176 buyers. These groups overlap.
2. **Native request.** The local [DRF view](service.py) returns only integer pence. APIClient supplies a test principal. DRF runs IsAuthenticated on every request. The optional early grant check runs in `has_permission`. A miss queries the buyer’s latest order, calls `check_object_permissions`, serializes it and writes the value. A hit returns the cached payload without running that object check. Revocation changes the next request’s grant flag, preserving the account and cache. The cold control starts without a fill.
3. **Source evidence.** The [test adapter](native.py) uses the existing [serializer observer](../observer.py) to bind a field event to a materialized ORM object on the miss. The observed run stores the resulting order key with the actual serialized payload in Django’s cache. A hit unpacks that key. The key never enters the response or public archive. No buyer ID is inferred from a price or copied from the requested target to label a hit. Missing evidence stays unresolved unless status or bytes already contradict the contract.
4. **Paired measurements.** Clear the private cache between sessions and between plain and traced runs. Alternate which side goes first. Compare HTTP status, bytes, cache behavior and SELECTs for every call. Check SQL independently using Django's execute wrapper and SQLite's trace callback. The 20 cells contain 2,528 probes plus 1,824 warm-ups per side, or 4,352 paired GETs. The table counts probes once. The setup and warm-up reads are excluded.

The application controls and grants are local fixtures. This is a test of our adapter, with no finding against Django, DRF or Oscar. The model and endpoint use DRF, sharing ledger data with Oscar without booting an Oscar storefront. A preset principal does not exercise login, grant propagation, distributed cache eviction, concurrent access or later response rewrites. The traced run changes the internal cache entry shape. It requires a trusted final writer and a private backend. Only aggregate counts are exported.

The source [Online Retail dataset](https://doi.org/10.24432/C5BW33) is by D. Chen under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The repository uses filtered and relabelled invoices.
