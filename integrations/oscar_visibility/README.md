# Did the second order-history request fetch a new order?

**Oscar's unmodified customer view passed all three controls.** A normal second GET returned the new order after commit, including a new order at the same price. The failures below come from transaction and reuse policies deliberately introduced by this local fixture. They establish no defect in Oscar.

The useful distinction is between counting orders and fetching them. A local wrapper can run a fresh COUNT, reuse a previously evaluated page and still show an old order. A SELECT counter alone misses that explanation.

## Reproduce

Run each command from the source root in a fresh interpreter with the [existing Oscar pins](../oscar_orders/requirements.txt). The recorded runs use Django 5.2.20 and django-oscar 4.2.1. They migrate a disposable SQLite database, use synthetic customers and require no server or network.

```sh
python -IB integrations/oscar_visibility/run.py --case equal held
python -IB integrations/oscar_visibility/run.py --case equal reuse_count
python -IB integrations/oscar_visibility/run.py --case equal reuse_count --with-rows
python -IB integrations/oscar_visibility/run.py --with-rows --check
python -IB integrations/oscar_visibility/run.py --check
python -IB integrations/oscar_visibility/test_visibility.py
```

For `--case`, choose `equal`, `different` or `unchanged`, then a mode below. Both passes run even for a single condition. `--json` prints the full regenerated study. `--check` exits successfully if the [snapshot](results.json) matches byte for byte, including intentional failures.

## Same-price update

| Mode | Second SELECTs | Order rows fetched | Returned object | Diagnostic |
| --- | ---: | ---: | --- | --- |
| `native` | 2 | 2 | New order | Pass |
| `held` | 2 | 1 | Old order, new instance | Fail, reader behind |
| `reuse` | 0 | 0 | Same instance | Fail, reuse possible |
| `reuse_count` | 1 | 0 | Same instance | Fail, wrong origin |
| `missing_origin` | 2 | 2 | New order | Review, source withheld |

The normal view runs the paginator COUNT and fetches the page. In `held`, an outer read transaction spans the first GET, the writer's commit and the second GET. The reader's separate probe still sees the old order. Once that transaction ends, the same connection sees the new order.

Both reuse controls keep the first evaluated page locally. Adding a customer-scoped COUNT changes the finding from `reuse_possible` to `wrong_origin` while returning the very same old object. The gate catches the mismatch in both cases. For `missing_origin` the adapter omits the second source. The checker stops before the probe, even though the fixture separately observed a correct delivery.

## What changes with direct row evidence?

The table above uses the original SELECT-only diagnosis. Add `--with-rows` to supply the [checker](../django_visibility/README.md) with `fetched_keys=lambda: second.order_keys(user.pk)`. This reads a completed cursor log for the pinned view. It rejects an unrecognized SELECT or another buyer's order. The application still supplies the actual source separately.

The [paired result](row_evidence.json) changes 2 of 15 findings. On both updates, `reuse_count` moves from `wrong_origin` to `reuse_possible`. The independent probe sees the new order, but no order reached the second lookup. A missing source still requires review even when two orders arrived. The gate and database costs stayed the same in every pair.

`--with-rows --check` runs both settings twice on fresh customers and checks both snapshots byte for byte. Each setting accounts for 30 sessions and 186 SELECTs. Use `--with-rows --json` for the paired rows or combine the flag with `--case` for one detailed diagnosis. The observer covers this fixture's two known query shapes only.

## After the fetch

The cursor can record both orders. [Compare the key declared by a controller with the object actually rendered](selection/README.md) in a local card. The main observer here stops at the unrendered Oscar page.

## Integration and cost

[first_page](store.py) gives a Django test request a fixture user and dispatches `OrderHistoryView.as_view()` without search filters or overrides. It uses the unrendered response context. This covers the application view and default pagination. Login, URL routing, middleware and HTML rendering are outside this test.

To connect the existing [checker](../django_visibility/README.md), adapt the selected model to `(order.number, integer_pence)`. The [runner](run.py) supplies the initial pair, the independent fixture expectation, a post-commit writer read-back and a separate SQL probe on the reader. No changes to Oscar or the checker are required. The reader is query-only. The writer uses a second Django connection to the same WAL file.

Each pass uses fresh buyers. A different buyer has a newer order at the target price. A cursor observer checks the order numbers and owners actually fetched. SQLite tracing counts SELECTs independently of Django. In the snapshot, `order_counts` counts paginator or local COUNT statements and `page_rows` counts delivered order rows, each in first/second order. `selects` is the second lookup alone.

The 15 conditions cover five modes with a same-price insert, a different-price insert and no change. The three stale controls failed both updates. Only the different-price update exposed the error in the visible amount. No unchanged lookup failed. The three withheld-source controls required review. Across two passes, 30 sessions made 20 update commits and 186 SELECTs. These comprised 60 initial reads, 42 second-lookup statements, 24 reader probes, 30 writer checks and 30 final reads. Schema migration and fixture seeding are excluded.

This adds a changing native page to the [fixed-clock study](../oscar_freshness/PROTOCOL.md), [cache-fill interleaving](../oscar_commits/PROTOCOL.md) and [static page checks](../oscar_page/PROTOCOL.md). The fixed schedules give no estimate of live failure frequency.
