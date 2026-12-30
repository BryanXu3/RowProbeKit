# Which order supplied the API total?

A local order API returns the right numbers even when two same-price invoices trade places as **sources**. Run the same six page requests at three points in the response pipeline. Every exchange moves 12 prices among 47 cells. Every response is byte-identical to its unmodified counterpart in the post-render controls.

| Where the swap happens | Flagged | Held for review | Missed |
| --- | ---: | ---: | ---: |
| [Serializer field](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=api&endpoint=list&control=equal_swap&check=combined&lang=en) | 12 | 0 | 0 |
| [Custom renderer](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=api&endpoint=list&control=renderer_equal&check=combined&lang=en) | 0 | 12 | 0 |
| [After the native renderer, no callback evidence](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=api&endpoint=list&control=after_render&check=combined&lang=en) | 0 | 0 | 12 |
| [Same callback, trace the final objects](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=api&endpoint=list&control=tagged_swap&check=combined&lang=en) | 12 | 0 | 0 |
| [Same callback, convert the two values back to ordinary integers](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=api&endpoint=list&control=tag_loss&check=combined&lang=en) | 0 | 12 | 0 |

This table counts only the displaced prices. With an unrecognized renderer the combined check holds **all 47 cells**, including the 35 unchanged ones. With two stripped tags per page it holds only the 12 displaced prices. Equal JSON alone cannot distinguish a correct response from the late rewrite.

The service, identities, access scope and injected controls belong to this test. This is a local integration with unmodified upstream packages. There is no customer deployment, live authentication test or finding against either framework. [中文解读](../../project-docs/ORDERS.md#接口金额来自哪一单)

See the [latest-order cache replay](latest/README.md) for the separate case where a hit skips serialization entirely. It tests buyer changes and revoked grants. Then vary the [visible cutoff](windows/README.md) or [commit order edits between GETs](ledger/README.md).

## Reproduce from the checkout

Python 3.11+ can verify the archived arithmetic, including the overlap with the [Oscar ledger](../oscar_page/amounts/LEDGER.md). The [independent verifier](audit.py) uses invoice frequencies and the control definitions. It imports neither Django nor the live replay. It cannot attest that requests ran or establish the accuracy of a clock.

```sh
python3 -ISB integrations/drf_orders/audit.py --check
python3 -ISB integrations/drf_orders/test_audit.py
```

For native requests use a dedicated Python 3.12 process. The [optional pins](requirements.txt) come from PyPI, including [Django 5.2.20](https://pypi.org/project/Django/5.2.20/), [Django REST framework 3.18.3](https://pypi.org/project/djangorestframework/3.18.3/), [asgiref](https://pypi.org/project/asgiref/3.14.0/) and [sqlparse](https://pypi.org/project/sqlparse/0.6.1/). The checkout supplies RowProbeKit. Installation is the only step that needs network access.

```sh
workdir=$(mktemp -d)
python3.12 -m venv "$workdir/venv"
source "$workdir/venv/bin/activate"
python -m pip install -r integrations/drf_orders/requirements.txt
python -IB integrations/drf_orders/run.py --check
python -IB integrations/drf_orders/test_native.py
python -IB integrations/drf_orders/benchmark.py
```

Use `--check` for CI. Both passes must agree on every request and reproduce [results.json](results.json) byte for byte, including the known misses. Use `--json` to print a new aggregate. To inspect individual gates, run these commands separately.

```sh
python -IB integrations/drf_orders/run.py --case list equal_swap
python -IB integrations/drf_orders/run.py --case list after_render
python -IB integrations/drf_orders/run.py --case list tagged_swap
python -IB integrations/drf_orders/run.py --case list tag_loss
python -IB integrations/drf_orders/run.py --case detail extra_read
```

Expected exits are 1, 0, 1, 3 and 0. The combined price check controls the exit. A known contradiction fails (1), incomplete evidence needs review (3), and setup or verification errors exit 2. **A zero for after_render is a measured miss.** A zero for extra_read means the correct amount was used. That check does not enforce a read budget.

The [workbench](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=api&endpoint=list&control=tagged_swap&check=combined&lang=en) exports one case, including the results of all three checks. Put the downloaded JSON in the checkout root and compare it with a fresh run. An exact structural match preserves the combined exit code.

```sh
python -IB integrations/drf_orders/run.py --case list tagged_swap --verify drf-list-tagged_swap.json
```

## What actually ran

The [order service](service.py) uses DRF’s [read-only viewset](https://www.django-rest-framework.org/api-guide/viewsets/#readonlymodelviewset), [page-number pagination](https://www.django-rest-framework.org/api-guide/pagination/#pagenumberpagination), [ModelSerializer](https://www.django-rest-framework.org/api-guide/serializers/#modelserializer) and [JSONRenderer](https://www.django-rest-framework.org/api-guide/renderers/#jsonrenderer). The in-process [APIClient](https://www.django-rest-framework.org/api-guide/testing/#apiclient) supplies an authenticated test user. The actual route filters orders by buyer. The [tests](test_native.py) also check anonymous access, another buyer’s detail, unsupported writes and all five second-page links.

Before Django starts, the [scheduler](protocol.py) verifies the frozen ledger digest, groups each buyer’s invoices by descending rank and partitions them into 20-row pages. For each price relationship it selects the first pair in position order on each eligible page. Seven equal-price pairs occur on six pages. Only six pairs enter the equal-swap experiment. For detail controls each member is the target once, with the other as its peer. These 12 detail requests cover the same 12 orders as the paired list intervention. The two denominators overlap.

The service seeds an in-memory SQLite store in a different order and enables query-only mode. Each request runs with and without observation, using separate clients. The second pass reverses the order. The [replay](replay.py) checks status, content type, pagination, labels, row order, integer types and response bytes. Both sides count SQL through Django and an independent SQLite trace. The 17 controls account for **3,846 pairs of GETs** across two passes. Each side executed 5,792 SELECTs. No pair had a query delta. Setup is excluded. Each price and request counts once in the decision tables.

| Comparable list control | Pages | Prices | Oscar HTML | DRF JSON |
| --- | ---: | ---: | ---: | ---: |
| Native prices passing | 181 | 926 | 926 | 926 |
| Equal swaps located | 6 | 47 | 12 / 12 | 12 / 12 |
| Unequal swaps located | 180 | 925 | 360 / 360 | 360 / 360 |

Both paths have the same business test and different observation points. The [Oscar observer](../oscar_page/amounts/observer.py) binds the currency template node. The [DRF observer](observer.py) binds the object passed to the price field. They share a Django and SQLite foundation. The API uses a separate local model, does not import Oscar, and has no template or line-item queries. The common outcomes describe this sample. They cannot establish a framework-wide detection rate.

All 926 unmodified detail requests passed. An [extra peer read](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=api&endpoint=detail&control=extra_read&check=combined&lang=en) and an [equal-price substitution](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=api&endpoint=detail&control=equal_swap&check=combined&lang=en) both materialize two orders per GET and return the same amounts. Only the latter uses the wrong object. Its 12 substitutions all failed. The 360 unequal detail substitutions also failed. An identical detached copy or one missing field event sent all 12 cases in each arm to review. These controls concern model materialization. They say nothing about storage scans or other connections.

## Connect a test

Start with the exact model and serializer in [service.py](service.py). Keep `order`, `buyer` and integer `pence` eagerly loaded and immutable. The caller owns the expected ledger, buyer, query scope and HTML or JSON contract. For a detail request, supply the authenticated client, route, buyer, expected key and expected price from the independent fixture.

```python
import json

from integrations.drf_orders.observer import classify, observe
from integrations.drf_orders.service import Order, Orders

with observe(Orders, Order) as trace:
    response = client.get(path, HTTP_ACCEPT="application/json")
assert response.status_code == 200
body = json.loads(response.content)
assert body["order"] == response.data["order"] == expected_key
reply, field, combined, _ = classify(
    trace,
    buyer,
    expected_key,
    expected_pence,
    response.data["pence"],
    body["pence"],
    response.accepted_renderer,
)
assert combined == "pass"
```

Adapt the three field names and envelope checks to your fixture. Keep the test single-threaded. The context manager temporarily wraps the application model’s `from_db` and the view’s serializer class. It delegates attribute reads and conversion to the existing integer field, then uses [selected_row](../../src/rowprobekit/django_visibility.py) to bind one event to a unique materialized object by identity. Never infer identity from an integer or copy it from the request. Missing events stay in the denominator. In the [partial-swap control](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=api&endpoint=list&control=partial_swap&check=combined&lang=en), one missing event per page leaves six of the 12 errors unresolved. The six surviving events still flag every page.

**Choose the last trusted writer.** If an application uses a [post-render callback](https://docs.djangoproject.com/en/5.2/ref/template-response/#django.template.response.SimpleTemplateResponse.add_post_render_callback), wrap the actual transform using [LastRewrite](terminal.py), as in the [post-render control](controls.py). It gives each amount a distinct temporary integer subclass instance, keeps references alive and observes which object arrives at the final encoder. It joins this observation to upstream field evidence, then checks the emitted JSON against the response. No tags enter the wire format. An unmodified tagged callback passed all 47 prices.

This adapter changes Python value types during the test. Code that branches on exact types, recalculates amounts, crosses a process boundary or serializes again can invalidate the method. A missing tag cannot be recovered from equal values. An unobserved later writer can still make a byte-identical change. Replacing an equal scalar inside an unobserved getter also falls outside this check. Keep the transformed and plain responses paired, verify the business logic accepts tagged values, and treat the observer and callback as trusted test code.

## Measured work

The field observer has 82 nonblank, non-comment lines. The optional final callback adapter adds 40. Both counts include imports and docstrings. They exclude the service, controls, fixture, test harness and integration work in the caller. These file sizes cannot predict integration time.

| Timed batch | GETs | Base median | Observed median | Median paired change |
| --- | ---: | ---: | ---: | ---: |
| Native list | 181 | 56.28 ms | 65.41 ms | +8.54 ms |
| Native detail | 926 | 188.41 ms | 212.89 ms | +23.68 ms |
| Add final tags to an already observed rewrite | 120 | 48.39 ms | 51.56 ms | +3.31 ms |

The [timing script](benchmark.py) warms each side once and alternates the first side across six rounds. The final column takes the median of the six within-round differences. Native timing includes client setup, GET and JSON checks on each side, adding observer setup and source validation to one. The rewrite batch repeats six pages 20 times with field observation, SQL counters and control validation on both sides. It isolates the additional tagged path under that harness. [All samples](cost.json) are local Python 3.12.14 measurements. No network, store creation or package installation is timed. CI checks arithmetic, never a latency threshold.

## Browser regression

With the optional [Playwright Python driver](https://pypi.org/project/playwright/1.64.1/) (tested with 1.64.1) and a local Chrome or WebKit browser, test the offline workbench in both languages. Each run checks every control, the three scoring modes, nine viewport widths, the compact mobile chooser, downloads, invalid links, history and the local guide.

```sh
python -IB scripts/drf_browser.py --browser chrome
python -IB scripts/drf_browser.py --browser webkit
```

## Data credit

Chen, D. (2015). [Online Retail](https://doi.org/10.24432/C5BW33). UCI Machine Learning Repository, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). This replay groups the existing [filtered, relabelled invoice extract](../oscar_orders/sample.json) by buyer and page and introduces temporary local substitutions. [Transformation details](../../THIRD_PARTY_NOTICES.md) apply. Only aggregate counts and batch durations are published here. No original IDs, dates, invoice amounts, customer records, response bodies or SQL statements appear in these reports.
