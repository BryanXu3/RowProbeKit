# Which Oscar order supplied each displayed total?

A currency string alone cannot identify an order. In this isolated test, two orders with the same price exchange their amount sources. Their labels, links and displayed totals remain unchanged. The observer locates both crossed cells.

This example uses synthetic orders. A [separate replay on the frozen ledger](LEDGER.md) checks all 181 planned pages and reports only aggregate results.

[How many rows need checking?](COVERAGE.md) A further study replays every within-page mapping of equal-price sources. Seven selected rows detect all eight permutations, but only 22 of 30 mappings when reuse is allowed. It also checks what remains provable after one amount event goes missing.

## Run locally

From the repository root, check both archived summaries with Python 3.11 or later and the standard library alone.

```sh
python3.11 -ISB integrations/oscar_page/amounts/verify.py --check
python3.11 -ISB integrations/oscar_page/amounts/test_verify.py
```

[The verifier](verify.py) reconstructs the 15 control outcomes, groups the frozen invoices independently and checks the expected counts and schema. It cannot verify that rendering occurred. For a live replay use the [Oscar environment](../../oscar_orders/README.md) with Django 5.2.20 and django-oscar 4.2.1. Each command starts a fresh, single-threaded process.

```sh
python -IB integrations/oscar_page/amounts/run.py --case 2 native
python -IB integrations/oscar_page/amounts/run.py --case 2 exchange
python -IB integrations/oscar_page/amounts/run.py --case 2 input_only
python -IB integrations/oscar_page/amounts/run.py --check
python -IB integrations/oscar_page/amounts/test_native.py
```

The three page checks exit 0, 1 and 3 for pass, failure and unknown. `--check` compares two live passes with [results.json](results.json), including deliberately failing controls. `--json` prints the fresh study.

## Evidence

The existing test storefront migrates an in-memory SQLite database, seeds 22 synthetic orders plus a newer order for another buyer and enables query-only mode. A signed-in Django test client exercises the installed order-list route, native view and installed `oscar/customer/order/order_list.html`. No package source or template file is changed. The upstream references are the Oscar 4.2.1 [customer view](https://github.com/django-oscar/django-oscar/blob/4.2.1/src/oscar/apps/customer/views.py), [history template](https://github.com/django-oscar/django-oscar/blob/4.2.1/src/oscar/templates/oscar/customer/order/order_list.html) and [currency filter](https://github.com/django-oscar/django-oscar/blob/4.2.1/src/oscar/templatetags/currency_filters.py).

[The observer](observer.py) temporarily wraps `Order.from_db`, two Django template methods and the existing currency filter on the compiled amount node. It saves original model and amount references before the mutable query cache can change. It records the model instances actually resolved for the order label, amount and currency, the filter input and the output fragment. It checks object identity against the already evaluated page, the SQLite delivery log, the independent buyer ledger and the parsed table. Every binding is request-local. Missing a callback affects that row. Losing the page receipt or breaking the binding to the original materialized objects makes the whole page unknown. A separate regression test substitutes a same-key copy inside the evaluated query cache. Checking the cache alone missed this change.

`source_slots` gives the one-based position of the amount source in the original page. Null means the evidence did not establish a unique source. Page two contains positions 21 and 22 in the buyer ledger and uses local slots 1 and 2.

## Results and limits

Both native pages passed all 22 rows. Each page used two order SELECTs for pagination and delivery, one line SELECT per order and ten other SELECTs. With and without the template observer, totals were 32 on page one and 14 on page two. Both runs used the cursor logger. Independent SQLite tracing confirmed these counts. No latency claim follows from equal query counts.

[Local controls](controls.py) exchange same-price sources, reorder entire rows or use a different-priced order. These five page checks fail. Detached copies, conflicting filter inputs, a missing event and a withheld receipt produce eight unknowns. The controls establish no defect in Oscar.

The method assumes immutable loaded fields, a trusted Django instance and the pinned template structure. Runtime hooks affect shared classes and cached nodes, so keep the experiment in a dedicated process. The check covers server-rendered labels, links and amounts. It cannot prove provenance before materialization or after an unobserved rewrite with identical text.
