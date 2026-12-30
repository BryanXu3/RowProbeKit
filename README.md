# RowProbeKit

Regression tests for read-only Python lookups and agent tools. Check which records supplied a reply, whether a cache mixes tenants and which rows reached the application.

[Trace the fifth unit](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=en&case=mixed) · [Test the API response](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=api&endpoint=list&control=after_render&check=combined&lang=en) · [Trace two £42 orders](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=amounts&sheet=2&binding=exchange&lang=en) · [Replay a cache hit](https://bryanxu3.github.io/RowProbeKit/#view=history&lang=en) · [中文指南](README.zh-CN.md) · [English guide](README.en.md) · [Offline demo · v0.5.0](https://github.com/BryanXu3/RowProbeKit/releases/tag/v0.5.0)

## How did a four-unit quote turn into five?

Both editions of one Odoo Sales quotation contain **four units for $55.01**. Our client [reads A before an edit and B and C afterwards](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=en&case=mixed). The export now lists two units of A, two of B and one of C. **All six cost-center shares still match.** Move the [page break to after B](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=en&case=balanced) and even the count returns to four. C’s new discount still belongs to a different edition.

[![Both approved editions have four units. The export combines the original A with the edited B and C for five, so RowProbeKit holds it.](site/preview.snapshots.en.png)](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=en&case=mixed)

On `main`, [`check_allocation_snapshots`](src/rowprobekit/snapshots.py) requires one active approval to explain the entire export. [Hide A](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=en&case=mixed&hide=A) and the five-unit mix needs review. [Hide C](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=en&case=mixed&hide=C) and the remaining lines still rule out both editions. [Read all three together](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=en&case=retry) to see a passing control. Odoo returned the correct rows in both fresh databases. The local client combined the pages.

**Use the current checkout.** The [v0.5.0 release](https://github.com/BryanXu3/RowProbeKit/releases/tag/v0.5.0) predates this API and the `snapshots` command. [Inspect the seven selections, policies and evidence](integrations/odoo_snapshots/README.md) or run the independent audit with Python 3.11+.

```sh
python3 -ISB integrations/odoo_snapshots/audit.py --check
```

## Can the split be wrong when totals and source IDs match?

Odoo Sales returned a **$55.01** quotation after discount and tax. Our local export [swapped two allocation rates](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#lang=en&case=swap). North still received $27.51 and South $27.50. Each center used the right three lines. **Four of six shares were wrong.**

`check_allocations` accepts [six reordered pieces](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#lang=en&case=split) or [two merged rows](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#lang=en&case=merge) when each source contributes the approved amount to each center. [Lose the source bindings](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#lang=en&case=missing) and this swap needs review. Raising one unit price by a cent still hides the swap in both totals. [Two cents expose it](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#lang=en&case=missing&price=1252).

Try the [Python example](examples/allocations.py) or [replay the synthetic quote and inspect the limits](integrations/odoo_allocations/README.md) from this checkout. The published v0.5.0 archive predates this API.

```sh
PYTHONPATH=src python3 -SB examples/allocations.py
python3 -ISB integrations/odoo_allocations/audit.py --check
```

## Which line supplied a $42 quotation?

Odoo Community 18 returned all 11 expected quotations and 33 lines in two fresh databases. Our local client [exchanged the third lines](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_sales/index.html#lang=en&case=mix&mode=kept&page=1&row=Q01&slot=3) of three equal-price pairs. Every total still matched. Keeping line IDs located six substitutions. Keeping only the totals left all 11 for review.

[Editing line 1 by a cent](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_sales/index.html#lang=en&case=mix&mode=kept&page=1&row=Q01&slot=1) missed all six substitutions. Editing line 3 exposed every one. A regular salesperson changed each price, reread the page and restored the price through local Odoo. [Inspect the synthetic ledger, protocol and replay commands](integrations/odoo_sales/README.md).

```sh
python3 -ISB integrations/odoo_sales/audit.py --check
```

## Same order, same price, different revision

[Restore a price](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=ledger&key=row&change=restore&signal=advanced&lang=en) after two committed writes. In the first example, £99.00 becomes £99.01 and then £99.00 again. Keying the cache by the latest order ID passes all 176 order-and-price checks. If the contract requires the **current row revision**, every reused entry fails. [Withhold the version](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=ledger&key=row&change=restore&signal=advanced&evidence=id&lang=en) and all 176 need review.

A grant-only key misses 750 new orders, including [four equal totals](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=ledger&key=grant&change=append&signal=advanced&price=equal&lang=en). A ledger-only key misses 176 narrower grants. The [112 local DRF controls](integrations/drf_orders/ledger/README.md) also cover cancellations, late inserts, missing version updates and the queries spent revalidating a hit. Use the current checkout for the [SQLite example](examples/revised_orders.py) and independent audit.

```sh
PYTHONPATH=src python3 -B examples/revised_orders.py
python3 -ISB integrations/drf_orders/ledger/audit.py --check
```

## What if access changes without a revocation?

A buyer still passes the access check, but the latest order they may see has changed. If a versioned key keeps its old revision, [narrowing access](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=window&key=revision&change=narrow&revision=held&lang=en) serves **750 out-of-scope orders**. [Expanding access](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=window&key=revision&change=expand&revision=held&lang=en) serves **750 stale orders** that are still permitted. Checking the reply catches 746 in either direction. The [four equal totals](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=window&key=revision&change=narrow&revision=held&price=equal&lang=en) need the actual source.

Keying by buyer and the inclusive cutoff handles every tested change in this fixed ledger. When only the revision changes, this key preserves all 176 repeat hits. A versioned key makes 176 extra queries. The [18 local DRF controls](integrations/drf_orders/windows/README.md) use staged grants. Verify the archive with Python 3.11+. The [two-order example](examples/visible_orders.py) shows all four source outcomes without Django.

```sh
python3 -ISB integrations/drf_orders/windows/audit.py --check
PYTHONPATH=src python3 -B examples/visible_orders.py
```

## Does a buyer-specific cache key handle revocation?

[Switch buyers](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&policy=shared&scenario=equal&lang=en) on a local DRF billing endpoint. All **52 equal-price switches** return the expected bytes while serving the other buyer’s order. With different prices, checking the response catches all 52.

| Control | Equal-price mix-ups | HTTP 200 after revocation |
| --- | ---: | ---: |
| Shared key, check on a miss | 52 / 52 | 176 / 176 |
| [Buyer key only](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&policy=scoped&scenario=revoked&lang=en) | 0 / 52 | 176 / 176 |
| [Early grant check only](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&policy=guarded&scenario=equal&lang=en) | 52 / 52 | 0 / 176 |
| [Both controls](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&policy=fixed&scenario=repeat&lang=en) | 0 / 52 | 0 / 176 |

Both controls preserve all 176 legitimate repeat hits. On a cold denial every version returns 403, but checking only on a miss still loads an order. The [paired Django cache replay](integrations/drf_orders/latest/README.md) uses preset grants and a public ledger. Verify the saved counts on `main` with Python 3.11+.

```sh
python3 -ISB integrations/drf_orders/latest/audit.py --check
```

## What can change after the serializer finishes?

Six pages, 47 prices, 12 equal-price substitutions. The final JSON is byte-for-byte identical in each pair. Move the rewrite across the response pipeline of a local Django REST Framework service.

| Observation point | Result for the 12 displaced prices |
| --- | --- |
| [Serializer field](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=api&endpoint=list&control=equal_swap&check=combined&lang=en) | 12 detected |
| [Later callback outside the observer](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=api&endpoint=list&control=after_render&check=combined&lang=en) | 12 missed |
| [Follow object identity into the callback](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=api&endpoint=list&control=tagged_swap&check=combined&lang=en) | 12 detected |
| [Drop the tags](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=api&endpoint=list&control=tag_loss&check=combined&lang=en) | 12 held for review |

The [native integration and measured overhead](integrations/drf_orders/README.md) reuse the Oscar ledger of 926 orders. Across 3,846 paired GETs, both sides made 5,792 SELECTs. The optional tags change the test value type and require control of the final writer. A later unseen writer can still swap equal values. Use the current checkout for this experiment.

```sh
python3 -ISB integrations/drf_orders/audit.py --check
```

## Which order supplied the price?

In this Django Oscar replay, orders `R021` and `R022` both cost **£42**. Compare the second row of the [original page](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=amounts&sheet=2&binding=native&row=2&lang=en) with two controlled changes.

| Second row | Order label | Amount came from | Finding |
| --- | --- | --- | --- |
| [Swap prices](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=amounts&sheet=2&binding=exchange&row=2&lang=en) | `R022` | `R021` | The price looks right but belongs to another order. |
| [Move whole rows](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=amounts&sheet=2&binding=reorder&row=2&lang=en) | `R021` | `R021` | The price belongs to the displayed order. The order is in the wrong position. |

With a [lost template event](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=amounts&sheet=2&binding=missing_event&lang=en), the first row stays unresolved. The second still has enough evidence to pass.

In a [separate replay of 926 orders](integrations/oscar_page/amounts/LEDGER.md), all 181 unmodified pages matched the ledger. The test swapped one equal-price pair on each of six pages. The tables still matched. [Tracing the template](integrations/oscar_page/amounts/README.md) located **all 12 misplaced totals**.

Use the `main` checkout for this experiment. The v0.5.0 download predates it. This Python 3.11+ command checks both saved summaries without running Django.

```sh
python3 -ISB integrations/oscar_page/amounts/verify.py --check
```

## How much does tracing one row per pair catch?

[Monitor seven rows](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=amounts&study=coverage&lang=en) across the seven equal-price pairs. All eight page-local swaps trigger an alert. The traces directly identify only **9 of 18** misplaced totals.

Allow one source to serve both rows and the same plan detects 22 of 30 variants. [Remove one event](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=amounts&study=coverage&model=reuse&loss=one&scope=all&lang=en). Even watching all 14 rows guarantees an alert in only 16 of 30. The [Django Oscar replay](integrations/oscar_page/amounts/COVERAGE.md) uses controlled changes to 181 original pages. Check the saved results on `main` with Python 3.11+.

```sh
python -ISB integrations/oscar_page/amounts/coverage_audit.py --check
```

## Same amount, wrong expense

North and South each have an expense `R17` marked `posted` for ¥4,200. Look up North first, then South. The [example cache](src/rowprobekit/history_demo.py) keys entries by expense number and view. South gets North’s record `n17` instead of `s17`. Every field in the reply still matches.

From the repository root, run each line separately with Python 3.11+. No installation is required. The second command writes a report and a test file, so use new output names.

```sh
python3 -B run.py history --method shared --path north south --outputs-only
python3 -B run.py history --method shared --path north south --out expense-report --test test_expense.py
python3 -B run.py history --method safe --path north south
```

| Run | What changes | Expected result |
| --- | --- | --- |
| 1 | Check replies and refusals only | `PASS` · exit 0 |
| 2 | Also check the record ID stored with the cached reply | `FAIL` · exit 1 |
| 3 | Include the tenant in the cache key and keep both checks | `PASS` · exit 0 |

All [five isolated requests](tests/test_history_cli.py) pass. The second run flags `north → south` with **“reply matched, wrong record origin.”** Open `expense-report/index.html` to inspect both attempts. The directory also contains JSON, Markdown and JUnit XML.

[![South’s expense viewed alone and after a North lookup. Both totals match, but the cache hit points to North.](site/preview.history.en.png)](https://bryanxu3.github.io/RowProbeKit/#view=history&lang=en)

## Test your own lookup

The second command also saves the sequence as `test_expense.py`. Run `PYTHONPATH=src python3 -B test_expense.py --check-only` on macOS or Linux. It reproduces the failure. Change `METHOD` to `"safe"` and rerun to check the fix.

1. Write `PLAN` independently of the code under test. Give each request an expected reply or refusal and any required record IDs.
2. Replace `reference()` and `candidate()` with factories for your two builds. [HistoryTrial](src/rowprobekit/history.py) runs each sequence twice, calling each factory once per run. Create a fresh cache in the factory and reuse it within the sequence.
3. Return [`ok(data, sources=[record_id])`](src/rowprobekit/record.py) with the ID from the actual lookup or cache entry. Copying it from the request can hide the bug. If required evidence is missing and no failure is confirmed, the [report](src/rowprobekit/history_report.py) returns `REVIEW` (exit 3).

Use controlled data and deterministic handlers. Keep generated tests and raw captures private.

| What you can observe | Where to start |
| --- | --- |
| Replies only | [Change one record at a time](examples/cached_orders.py) to test whether another tenant’s order affects the answer. |
| Rows fetched into Python | [SQLiteTrial](src/rowprobekit/sqlite_handler.py) tracks rows delivered through the supplied connection. [This example](examples/sqlite_service.py) catches an extra row discarded before the reply. Internal scans and other connections are outside its scope. |
| MCP tool calls | [Replay the same expense lookup](integrations/history_mcp/README.md) with the optional Python SDK and [compare it with direct calls](integrations/history_mcp/run.py). |

## How short should a regression test be?

[Remove calls from a session](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#v05) and two different three-call paths reproduce the same wrong order. [Switch the implementation](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#transfer) and both short tests pass. The original session catches the next wrong order on call seven.

On `main`, `--triggers` finds the minimal paths for one expense session. The example below fails as expected, with `north → north → south` as the shortest reproduction. A generated test retains the full session, its controls and every proven minimum after a complete search.

```sh
python3 -B run.py history --method repeat --path north revoked north south --triggers --test test_repeat.py
```

The [comparison across handlers](research/trigger_sets/transfer/README.md) measures the coverage lost by replacing a session and the extra cost of keeping both. These commands require the current checkout. The v0.5.0 download predates `--triggers`.

## Can a fresh query still return an old order?

[Inspect two consecutive reads](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#visibility). A second SQLite connection commits order 2 between calls. Both orders cost £42. A repeated SELECT in the same read transaction still returns order 1. Reusing the evaluated Django QuerySet also returns order 1, without issuing that second SELECT.

The [18 configurations](research/trigger_sets/visibility/README.md) test a latest-at-each-call contract. For same-price inserts, amount checks missed all four stale reads. [Switch the same query to PostgreSQL](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#visibility-equal-clone-session-rc). Read Committed sees the insert on the second SELECT. Repeatable Read keeps the earlier snapshot. Requiring one consistent snapshot for the entire session would change the contract.

[Add the Django observer](integrations/django_visibility/README.md) to an isolated test. It compares the tool result to an independent read on the same connection. The probe costs one extra SELECT and belongs after the last lookup under test.

[Inspect a Django Oscar order page](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#orders-equal-reuse_count-rows). A fresh COUNT runs one SELECT, fetches **zero order rows** and can accompany an old cached page. Recording fetched keys refines the diagnosis in [2 of 15 paired cases](integrations/oscar_visibility/README.md). The normal Oscar view passed all three controls. The stale behavior comes from a local wrapper.

[Which of two £42 orders reached the card?](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#display-equal-wrong_display) A page can fetch both orders and declare the correct one while the template shows the other. In [18 local card controls](integrations/oscar_visibility/selection/README.md), eight showed an older order. Declaration checks passed two of those eight. Checking the final object as well caught one and sent the other for review.

[Check both in a single lookup](integrations/oscar_visibility/selection/single/README.md). The 18 verdicts matched the paired reference. Two passes used 200 SELECTs across 36 sessions, down from 392 across 72. [Try the Django example](examples/django_selection.py) from the current checkout with `python -m pip install . Django==5.2.20`, then `python -IB examples/django_selection.py wrong-display`. The expected exit is 1 with `wrong_selection`.

[Measure the extra work](integrations/oscar_visibility/selection/cost/README.md). On the two-order card, checking the claim and the selected object together used the same three post-commit SELECTs as checking the claim alone. Replaying both checks separately used six. The five process estimates vary in both directions for the small extra time of checking the object.

## Evidence and scope

The [retail demo](https://bryanxu3.github.io/RowProbeKit/#view=shop&lang=en) replays local Django Oscar order lookups. For [24 buyer pairs selected for equal totals](integrations/oscar_orders/PROTOCOL.md), a deliberately faulty cache served the first buyer’s order to the second. [Amount checks flagged 0 pairs and order IDs flagged all 24](integrations/oscar_orders/results.json). The fault is in the [local test handler](integrations/oscar_orders/business.py). These counts describe that fixture only.

[Compare two test suites](https://bryanxu3.github.io/RowProbeKit/research/session_boundaries/#equal-count) that cover the same transitions yet miss different faults. Two related studies examine [how many calls distinguish nine injected faults](research/minimum_replay/README.md) and [what happens if one verdict is lost](research/missing_verdict/README.md).

Run `python3 -I -S -B scripts/verify.py` for the portable test suite. Each study lists its own reproduction commands.

[MIT license](LICENSE) · Oscar data adapted from D. Chen’s [Online Retail](https://doi.org/10.24432/C5BW33), UCI, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) · [Data transformations and notices](THIRD_PARTY_NOTICES.md)
