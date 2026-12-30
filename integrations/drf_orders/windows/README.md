# Does the latest cached order still belong in the current grant?

The [buyer and revocation test](../latest/README.md) checks whether the caller can use a billing endpoint. Here the same authenticated buyer passes that check on every request. The caller may read orders through a server-supplied cutoff, inclusive. The endpoint must return the latest **visible** order. We move the cutoff independently of its revision number.

In the [interactive replay](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=window&key=revision&change=narrow&revision=held&price=equal&lang=en), A is an earlier order and B is its immediate successor. Narrowing from B to A makes a cached B out of scope. Expanding from A to B leaves A visible but stale. A membership check cannot distinguish an old, still permitted answer from the latest one.

| Cache key | Narrow, revision held · outside | Expand, revision held · stale | Narrow, revision advanced · outside | Same cutoff, revision advanced · SELECTs |
| --- | ---: | ---: | ---: | ---: |
| Buyer | 750 / 750 | 750 / 750 | 750 / 750 | 0 / 176 |
| Buyer + revision | 750 / 750 | 750 / 750 | 0 / 750 | 176 / 176 |
| Buyer + cutoff | 0 / 750 | 0 / 750 | 0 / 750 | 0 / 176 |

When the wrong entry survives, the response alone detects 746 of 750 mistakes in each direction. The other four pairs have equal totals and identical HTTP bytes. Tracking the order used for the fill detects all four. Withhold the source on hits and all four need review. The equal-price counts are a subset of the same requests. A repeated request with an unchanged cutoff and revision hits all 176 times for every key.

The [changing-ledger study](../ledger/README.md) keeps access fixed while new invoices, corrections and cancellations commit between GETs.

## Test another lookup

The [check_latest](../../../src/rowprobekit/latest.py) function ships in wheels built from this checkout and needs only the standard library. See the [two-order cache example](../../../examples/visible_orders.py) for a complete writer and reader. Supply a complete list of visible aliases ordered newest first from a trusted fixture. Obtain the source directly from the final writer or cache entry. The reply contract uses type-strict JSON. The result contains no aliases or values.

```python
from rowprobekit import check_latest


def test_latest():
    same_price = {"pence": 4200}
    narrow = check_latest(visible=["A"], source="B", expected=same_price, reply=same_price)
    assert narrow == {"verdict": "fail", "reply": "match", "source": "outside"}
    expand = check_latest(visible=["B", "A"], source="A", expected=same_price, reply=same_price)
    assert expand["source"] == "stale"
```

Use `None` for a missing source or unknown scope. When the reply matches, this yields `review` unless the scope is explicitly empty. An empty list forbids any successful result. A confirmed reply mismatch always fails. This helper scores one successful lookup. Check refusals, response bytes, duplicate timestamps and unobserved reads separately. Use globally unique aliases, even when local row IDs repeat.

## Reproduce from this checkout

```sh
python3 -ISB integrations/drf_orders/windows/audit.py --check
python3 -ISB integrations/drf_orders/windows/test_audit.py
workdir=$(mktemp -d)
python3.12 -m venv "$workdir/venv"
source "$workdir/venv/bin/activate"
python -m pip install -r integrations/drf_orders/requirements.txt .
python -IB integrations/drf_orders/windows/test_native.py
python -IB integrations/drf_orders/windows/run.py --check
```

The first two commands independently check [saved counts](results.json) using only Python 3.11+ and the ledger. They do not execute Django. The native runner uses the checkout for its library and integration code. To compare a browser export, save it in the checkout root and run the matching case.

```sh
python -IB integrations/drf_orders/windows/run.py --case revision narrow held --verify window-revision-narrow-held.json
python -IB integrations/drf_orders/windows/run.py --case cutoff expand held
python -IB integrations/drf_orders/windows/run.py --case revision repeat bumped
```

The arguments are key (`buyer`, `revision`, `cutoff`), change (`narrow`, `expand`, `repeat`) and revision (`held`, `bumped`). The export always includes the entire selected cell, both scores and the equal-price subset where applicable. A matching first file still exits 1 for the confirmed failure. The other two commands exit 0. Setup and export errors exit 2. Review without a confirmed failure uses exit 3. SELECTs are reported separately. Extra queries alone do not fail the result.

The [offline UI checks](../../../scripts/windows_browser.py) verify both languages, both evidence settings, exports, original cache links and ten viewport widths. With Python Playwright, Google Chrome and Playwright WebKit installed, run them from the checkout root.

```sh
python -IB scripts/windows_browser.py --browser chrome
python -IB scripts/windows_browser.py --browser webkit
```

## How to interpret the replay

- Sort the [frozen ledger](../../oscar_orders/sample.json) within each buyer. Its 926 orders form 176 histories and 750 adjacent pairs. Each pair is tested in both directions. Four pairs have equal totals, across three buyers. The repeat control uses only the latest order per buyer. Adjacent pairs share records and frequent buyers contribute more pairs. These counts do not estimate a production failure rate.
- The [DRF view](service.py) takes an authenticated test principal. It checks the grant before the cache and applies the inclusive cutoff to both the ORM query and the object permission on misses. The experiment supplies nonempty windows. The original view, serializer and private LocMemCache are shared with the revocation test.
- The [native runner](native.py) clears the cache between sessions. It alternates which arm runs first. Both arms must agree on HTTP status, exact bytes, cache events and SELECTs. The traced arm attaches the observed serializer source to the cached payload. Independent Django and SQLite counters must agree. The scorer receives the ordered visible set, expected reply, actual reply and observed source. Policy and revision labels stay outside the scorer.
- Three keys, three changes and two revision choices give 18 controls. Each arm makes 10,056 probes and 10,056 warm-ups, for 20,112 paired GETs. The [offline audit](audit.py) rebuilds pair counts, equalities and expected cache behavior from the frozen input without importing the endpoint, scorer or Django.

The grants and version changes are controlled fixtures. This isolated, single-process experiment assumes a fixed ledger and a complete cutoff. Other permissions, new invoices, distributed invalidation, login, concurrency and later response rewrites are outside its scope. The traced cache changes its internal entry shape. The results describe the local adapter and imply no defect in Django, DRF or Oscar.

Source data from D. Chen’s [Online Retail](https://doi.org/10.24432/C5BW33), filtered and relabelled under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
