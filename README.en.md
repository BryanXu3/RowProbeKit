# RowProbeKit

RowProbeKit tests deterministic, read-only Python functions and agent tools. It changes records one at a time, replays call sequences and compares two builds against independent expectations. The core uses only the Python 3.11+ standard library.

[Trace the fifth unit](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=en&case=mixed) · [Test the API response](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=api&endpoint=list&control=after_render&check=combined&lang=en) · [Trace two £42 orders](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=amounts&sheet=2&binding=exchange&lang=en) · [Replay a cache hit](https://bryanxu3.github.io/RowProbeKit/#view=history&lang=en) · [Project overview](README.md) · [中文指南](README.zh-CN.md)

## How did a four-unit quote turn into five?

Both editions of one Odoo Sales quotation contain **four units for $55.01**. Our client [reads A before an edit and B and C afterwards](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=en&case=mixed). The export now lists two units of A, two of B and one of C. **All six cost-center shares still match.** Move the [page break to after B](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=en&case=balanced) and even the count returns to four. C’s new discount still belongs to a different edition.

[![Both approved editions have four units. The export combines the original A with the edited B and C for five, so RowProbeKit holds it.](site/preview.snapshots.en.png)](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=en&case=mixed)

On `main`, [`check_allocation_snapshots`](src/rowprobekit/snapshots.py) requires one active approval to explain the entire export. [Hide A](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=en&case=mixed&hide=A) and the five-unit mix needs review. [Hide C](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=en&case=mixed&hide=C) and the remaining lines still rule out both editions. [Read all three together](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=en&case=retry) to see a passing control. Odoo returned the correct rows in both fresh databases. The local client combined the pages.

**Use the current checkout.** The [v0.5.0 release](https://github.com/BryanXu3/RowProbeKit/releases/tag/v0.5.0) predates this API and the `snapshots` command. [Inspect the seven selections, policies and evidence](integrations/odoo_snapshots/README.md) or run the independent audit with Python 3.11+.

```sh
python3 -ISB integrations/odoo_snapshots/audit.py --check
```

To reproduce the four-unit conflict, use a new directory. The second command exits 1 and locates the first contradiction in each candidate using zero-based `[output row, contribution]` positions. Try `--export retry` for exit 0 or `--export mixed --hide A` for exit 3 with a fresh directory each time. Malformed files exit 2.

```sh
python3 -ISB integrations/odoo_snapshots/audit.py --export balanced --out example-batch
python3 -ISB run.py snapshots example-batch/policy.json example-batch/writer.json
```

Supply approvals independently of the export. Capture source fields at the final writer. Matching one permitted set of terms answers a content question. If the same terms were restored later, `--require-unique` asks whether the observed fields distinguish one listed edition. Bind a trusted revision field if you need the exact transaction.

## Can the split be wrong when totals and source IDs match?

Odoo Sales returned a **$55.01** quotation after discount and tax. Our local export [swapped two allocation rates](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#lang=en&case=swap). North still received $27.51 and South $27.50. Each center used the right three lines. **Four of six shares were wrong.**

`check_allocations` accepts [six reordered pieces](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#lang=en&case=split) or [two merged rows](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#lang=en&case=merge) when each source contributes the approved amount to each center. [Lose the source bindings](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#lang=en&case=missing) and this swap needs review. Raising one unit price by a cent still hides the swap in both totals. [Two cents expose it](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#lang=en&case=missing&price=1252).

Try the [Python example](examples/allocations.py) or [replay the synthetic quote and inspect the limits](integrations/odoo_allocations/README.md) from this checkout. The published v0.5.0 archive predates this API.

```sh
PYTHONPATH=src python3 -SB examples/allocations.py
python3 -ISB integrations/odoo_allocations/audit.py --check
```

Supply an independent table of approved amounts in one unit, such as positive integer cents. Record the actual parts at the final writer. In this smaller example, North gets all 100 cents from the expected sources, but the split is reversed.

```python
from rowprobekit import check_allocations

approved = [
    {"source": "A", "target": "North", "amount": 60},
    {"source": "B", "target": "North", "amount": 40},
]
row = {
    "target": "North",
    "amount": 100,
    "parts": [{"source": "A", "amount": 40}, {"source": "B", "amount": 60}],
}
assert check_allocations(expected=approved, outputs=[row])["verdict"] == "fail"
assert check_allocations(expected=approved, outputs=[{**row, "parts": None}])["verdict"] == "review"
```

Use `source=None` for one unidentified part or `parts=None` for an entire unobserved row. A supplied list must account for its displayed amount. The redacted `pairs` list follows approval order. A proven discrepancy takes precedence over missing evidence. An [early check](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#lang=en&case=late&stage=before) missed all three later rewrites of this same synthetic quotation. The API trusts the observed boundary.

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

Supply the most recent visible row and version from an independent fixture. Capture the actual token with the cached value. Reading the database again on a hit would label an old amount with the new revision.

```python
from rowprobekit import check_latest_version

bill = {"visible": ["B", "A"], "source": "B", "expected": 9900, "reply": 9900}
assert check_latest_version(**bill, expected_version=3, source_version=1)["verdict"] == "fail"
assert check_latest_version(**bill, expected_version=3, source_version=None)["verdict"] == "review"
```

When an older order arrived late, checking the latest ID and revision retained 176 hits and still used 176 metadata SELECTs. Checking grant and ledger clocks together used 176 metadata SELECTs and 176 amount SELECTs. A direct read took one SELECT per buyer. [Compare the queries and separate timing runs](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=ledger&key=version&change=backfill&signal=advanced&lang=en). The backend is private, in-memory SQLite. The experiment assumes sequential commits and a writer that maintains row revisions.

## What if access changes without a revocation?

A buyer still passes the access check, but the latest order they may see has changed. If a versioned key keeps its old revision, [narrowing access](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=window&key=revision&change=narrow&revision=held&lang=en) serves **750 out-of-scope orders**. [Expanding access](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=window&key=revision&change=expand&revision=held&lang=en) serves **750 stale orders** that are still permitted. Checking the reply catches 746 in either direction. The [four equal totals](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=window&key=revision&change=narrow&revision=held&price=equal&lang=en) need the actual source.

Keying by buyer and the inclusive cutoff handles every tested change in this fixed ledger. When only the revision changes, this key preserves all 176 repeat hits. A versioned key makes 176 extra queries. The [18 local DRF controls](integrations/drf_orders/windows/README.md) use staged grants. Verify the archive with Python 3.11+. The [two-order example](examples/visible_orders.py) shows all four source outcomes without Django.

```sh
python3 -ISB integrations/drf_orders/windows/audit.py --check
PYTHONPATH=src python3 -B examples/visible_orders.py
```

For your own successful lookup, supply all visible record aliases newest first from an independent fixture. Read `source` from the actual writer or cache entry. A missing source or unknown scope uses `None` and needs review when the reply matches. Use the current checkout for this API.

```python
from rowprobekit import check_latest

assert check_latest(visible=["A"], source="B", expected=4200, reply=4200)["source"] == "outside"
assert check_latest(visible=["B", "A"], source="A", expected=4200, reply=4200)["source"] == "stale"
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

## Can two identical prices trade places undetected?

Follow orders `R021` and `R022` in the saved Django Oscar replay. The prices stay at £42 in all three controls.

| Rendering control | Visible table | Source check |
| --- | --- | --- |
| [Native page](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=amounts&sheet=2&binding=native&lang=en) | Matches | Each total comes from its own order. |
| [Equal swap](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=amounts&sheet=2&binding=exchange&lang=en) | Matches | Both totals come from the other order. |
| [Lost event](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=amounts&sheet=2&binding=missing_event&lang=en) | Matches | The first source is unknown. The second still matches. |

Inspect the second row. When [only prices move](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=amounts&sheet=2&binding=exchange&row=2&lang=en), the label is `R022` and the price comes from `R021`. When [whole rows move](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=amounts&sheet=2&binding=reorder&row=2&lang=en), both belong to `R021`. That row is internally consistent but out of order.

A [separate ledger replay](integrations/oscar_page/amounts/LEDGER.md) covered 926 orders. All 181 unmodified pages matched. The test swapped the first equal-price pair on each of six eligible pages. Every table still matched, but the [template observer](integrations/oscar_page/amounts/README.md) located all 12 misplaced totals.

Run this from `main` (`0.6.0.dev1`) to check both saved summaries. Rendering the pages again requires the [Oscar environment](integrations/oscar_orders/README.md).

```sh
python3 -ISB integrations/oscar_page/amounts/verify.py --check
```

The [v0.5.0 portable ZIP](https://github.com/BryanXu3/RowProbeKit/releases/tag/v0.5.0) predates the template experiment. Open `index.html` for the offline workbench and `project-docs/index.html` for its guide.

[Data lab](https://bryanxu3.github.io/RowProbeKit/#view=lab&lang=en) · [Build a test](https://bryanxu3.github.io/RowProbeKit/#view=builder&lang=en) · [Sample report](https://bryanxu3.github.io/RowProbeKit/demo/#lang=en) · [MCP example](integrations/mcp_sdk/README.md)

[Retail replay](https://bryanxu3.github.io/RowProbeKit/#view=shop&lang=en) · [SQLite workbench](https://bryanxu3.github.io/RowProbeKit/#view=builder&mode=sqlite&lang=en) · [Matching MCP review](https://bryanxu3.github.io/RowProbeKit/#view=release&pickup=filter&lang=en) · [Python example](examples/sqlite_service.py)

## How much does tracing one row per pair catch?

[Monitor seven rows](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=amounts&study=coverage&lang=en) across the seven equal-price pairs. All eight page-local swaps trigger an alert. The traces directly identify only **9 of 18** misplaced totals.

Allow one source to serve both rows and the same plan detects 22 of 30 variants. [Remove one event](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=amounts&study=coverage&model=reuse&loss=one&scope=all&lang=en). Even watching all 14 rows guarantees an alert in only 16 of 30. The [Django Oscar replay](integrations/oscar_page/amounts/COVERAGE.md) uses controlled changes to 181 original pages. Check the saved results on `main` with Python 3.11+.

```sh
python -ISB integrations/oscar_page/amounts/coverage_audit.py --check
```

## A support agent looks up two £75.60 orders

A new customer asks for their latest invoice. The reply matches, but a rank-only cache serves the previous customer’s order. Switch between [amount and origin checks](https://bryanxu3.github.io/RowProbeKit/#view=shop&lang=en), then try [order updates](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=time&lang=en), [overlapping reads and commits](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=commit&lang=en), [detection](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=plans&lang=en) and [cost](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=cost&lang=en).

![A matching amount can mask a record from the previous customer.](site/preview.shop.en.png)

The local integration runs [Django Oscar’s customer order history](https://docs.oscarcommerce.com/en/latest/ref/apps/customer.html) on relabelled sales invoices derived from Chen, D. (2015). [Online Retail](https://doi.org/10.24432/C5BW33). UCI. [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The test harness supplies the calls, policy decisions and nine seeded faults. No production deployment or finding about Oscar is implied.

At 22 calls per pass, resetting the handler caught 2/9 faults, the two separately designed stateful plans each caught 5/9, and the follow-up planner caught 6/9. Increasing its budget to 44 and 88 found 7/9 and 8/9. A [post-hoc enumeration](integrations/oscar_orders/REVISIT.md) explains the remaining miss. All three correct controls passed. Two evidence-gap variants are scored separately. The [conditional comparison](integrations/oscar_orders/CONDITIONAL.md) keeps each allow/deny position fixed. On one customer pair the planner underperformed that random expectation at 44 calls. Two [required paths](integrations/oscar_orders/REGRESSION.md) demonstrate how to keep known regressions reproducible.

A 36-line adapter wrapped an existing lookup. Direct assertions used 40 lines, excluding blanks and comment-only lines. Both implementations were model-generated from the same specification, with candidate code withheld. Both agreed on the same evidence. On 2,640 calls per method, the local 12-round medians were 160.12 ms for direct assertions and 241.32 ms for combined library scoring. Store setup and data preparation are separate. See the [measurements](integrations/oscar_orders/crossover.json) and [sampling protocol](integrations/oscar_orders/PROTOCOL.md).

The [storefront comparison](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=fields&lang=en) uses Django test sessions and the original template. It covers 181 pages with 926 orders and 17,236 line quantities. The original, batched and narrow versions displayed the same orders, counts and amounts. Batching reduced detail SELECTs from 1,852 to 362 in two passes. Selecting only the fields needed for counts reduced the columns per detail row from 22 to 3. The separate [Python scope check](src/rowprobekit/read_scope.py) accepts required and optional rows, so allowing a preload never forces it.

The [grouped version](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=totals&aggregate=history&lang=en) sums quantities per visible order. With the same 362 item queries, Python received 1,852 aggregate records in place of 34,472 detail rows. One local control displayed the right item counts but read 224 additional totals for other pages of the respective buyers. Another counted lines and showed an incorrect quantity on 913 of 926 invoices.

A [local MCP stdio process](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=cost&channel=stdio&lang=en) and a direct harness agreed step by step on 5,376 calls each. In each run 992 calls fetched an out-of-scope order despite matching replies, including deliberate extra reads and refusals after reading. These are scripted calls with repeated variants. See [observed rows](integrations/oscar_reads/README.md) and [transport costs](integrations/oscar_stdio/README.md).

The browser replay works offline. To run the optional application, use Python 3.12 in an isolated environment from the source root. Installation needs a package index. The example needs no network once installed. The two sample commands exit 1 and 0 respectively.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r integrations/oscar_freshness/requirements.txt
export PYTHONPATH=src
python -B -m integrations.oscar_orders --strategy focused --code v01 --lang en
python -B -m integrations.oscar_orders --strategy focused --code v12 --lang en
```

Use `python -B -m integrations.oscar_commits --demo` for a local two-thread commit and rollback example. Use `python -I -B scripts/verify.py --oscar --exhaustive` for the full order, freshness and transaction studies. Add `--mcp` after installing `mcp==2.1.1` to include the in-process SDK and a POSIX stdio worker. To gate a single local list view against the three-column policy, run `python -B -m integrations.oscar_page.fields --case batched` (exit 1), then `python -B -m integrations.oscar_page.fields --case lean` (exit 0). For portable input preparation, `python3 -B run.py schedule --budget 40` preserves existing regression paths and `python3 -B run.py pairs examples/reply-pool.json` counts equal replies and rotated controls. Neither command runs business queries.

## A cached reply can survive a change of tenant

Two expense records have the same reference and total. A cache keyed by reference and view serves the first company's record to the second. The amount still looks right. In the [sequence lab](https://bryanxu3.github.io/RowProbeKit/#view=history&lang=en), compare reply-only checks with observed record IDs. Switch the account, role, access decision or warm-up length.

![The second lookup displays the expected amount but reports the wrong record origin.](site/preview.history.en.png)

If row identifiers are unavailable, [change one fixture value](https://bryanxu3.github.io/RowProbeKit/#view=history&scenario=values&lang=en) and repeat the same sequence. The [lru_cache example](examples/cached_orders.py) uses an exact SQL predicate. All nine cold controls pass, yet eight of 27 sequences fail. Making the tenant an explicit cache argument fixes all 27. Run each line separately from the source root. Expect **1, 0, 1, 0**.

```sh
PYTHONPATH=src python3 -B examples/cached_orders.py --lang en
PYTHONPATH=src python3 -B examples/cached_orders.py --fixed --lang en
python3 -B run.py history --method shared --path north south --out history-shared
python3 -B run.py coverage history-shared/history.json
```

Open `history-shared/index.html` offline. Coverage lists planned and observed prefixes. It never changes a release verdict. Use `python3 -B run.py init --history --out my-history` to generate an editable unittest. Replace the plan and both factories, allocating fresh state per path. Use `HistoryTrial.capture_async` for async adapters. Keep generated tests, input files, and locks private. Report aliases must be safe to disclose.

With 1,062 candidate calls per condition, the [synthetic reservation study](experiments/histories/README.md) found 3 of 8 faulty versions with a reset between calls and 7 of 8 when state survived within a sequence. Four correct controls passed. The [office-change follow-up](https://bryanxu3.github.io/RowProbeKit/#view=history&study=office&detail=1&lang=en) was designed after inspecting the miss. See also [a confirmed three-call reproduction](https://bryanxu3.github.io/RowProbeKit/#view=history&scenario=repeat&lang=en) and the [in-process MCP example](integrations/history_mcp/README.md). The counts apply only to these fixtures.

### Explain a failed session without weakening the next test

Run in the current checkout, using a new private filename. The stable v0.5.0 download predates this command.

```sh
python3 -B run.py history --triggers --method repeat --path north revoked north south --test test_repeat.py
```

The cache only writes after a repeated read. Removing the denial still exposes the bad cache key. Removing either North lookup makes this example pass. The command checks seven distinct ordered subsequences in 196 calls, counting both builds, repeats and controls. The original verdict is `FAIL` (exit 1).

- [Toggle requests](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#repeat) or use `--json` for the search. `--out` and `--verify` use the original report. Keep private test files and input locks separate from shared reports.
- `--max-sequences 4` caps each search sweep. Unresolved or omitted paths leave the original test intact. With a complete search, `--triggers --test` adds missing minima to it. The older `--shrink --test` writes a focused diagnostic when it confirms a shorter replay.
- [Run the synchronous or async API](research/trigger_sets/README.md) on resettable, read-only handlers. Stored receipts cannot provide fresh observations. A [local MCP replay](research/trigger_sets/mcp/README.md) counts fresh sessions and calls.

[Compare six test policies](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#transfer). We selected paths on one failing handler and tested each on the 13 others. Full sessions caught 23,056 failures. Using all minimal paths in their place with the same controls caught 9,274. Keeping both preserved all verdicts and cost 441,896 extra calls if run separately. The [64,870 comparisons](research/trigger_sets/transfer/README.md) reuse sessions and injected faults. They measure these fixtures only.

### A second SELECT can return the old order

The [read visibility experiment](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#visibility) uses two real SQLite connections in WAL mode. An independent writer commits a second order between lookups. Both orders cost £42. The test requires the latest committed order on each call.

- Reuse an evaluated Django QuerySet in a new transaction. The second lookup runs zero SELECTs and returns the same object.
- Clone it with `.all()` inside one shared transaction. A second SELECT returns a different Python object representing the same old order.
- Change both conditions. The second query returns order 2. The amount remains £42 in all three cases.

Use [the local runner](research/trigger_sets/visibility/README.md) with Django 5.2 installed. It measures the queries inside each lookup separately from the later diagnostic reads. The following command replays the complete matrix and prints the shared-transaction case.

```sh
python -IB research/trigger_sets/visibility/run.py --case equal clone session
```

Take the [same query to PostgreSQL 17](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#visibility-equal-clone-session-rc). Under Read Committed the second SELECT inside the transaction sees order 2. Under Repeatable Read and Serializable it sees order 1. [The comparison](research/trigger_sets/visibility/postgres/README.md) isolates the order of the first read and the commit. Do not use these counts to choose an isolation level without checking the required business semantics.

The [Django test adapter](integrations/django_visibility/README.md) wraps a single lookup and one independent final probe. It emits a diagnosis and counts, without returning the private key, price or SQL. Without credible evidence of the commit it asks for review.

### Did the page fetch orders or only count them?

[Replay a Django Oscar order page](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#orders-equal-reuse_count-rows). The unmodified view returns the latest order in all three controls. Our wrapper calls COUNT and reuses the previous page. A statement counter sees a fresh SELECT. The cursor observes zero order rows. In [2 of 15 paired cases](integrations/oscar_visibility/README.md), the extra evidence narrows the finding to possible reuse without changing the verdict.

In a new virtual environment, install this checkout and run the [standalone example](examples/django_visibility.py). Run the commands separately. Each uses its own disposable SQLite database.

```sh
python -m pip install . "Django==5.2.20"
python -IB examples/django_visibility.py fresh
python -IB examples/django_visibility.py reuse-count
python -IB examples/django_visibility.py unknown
```

Expect pass (0), failure (1) and review (3). Import `check_visibility` from `rowprobekit.django_visibility` for an existing test. Supply `fetched_keys` only with a complete, independent log of the target rows. Fetching two orders cannot establish which one the application used. This helper requires the current source, beyond the v0.5.0 download.

### Which object reached the price filter?

[Compare the declared key and the displayed order](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#display-equal-wrong_display). Let the controller declare the latest order and display an earlier one at the same price. The key is present on the page. A trusted observer at the last filter can still see the wrong order.

[Replay all 18 local controls](integrations/oscar_visibility/selection/README.md). Each side runs in an independent session. Two of the eight stale cards passed the declaration check. The combined decision failed one and held the other for review. The test changes a local card while leaving Oscar’s view intact. A successful replay includes intentional failures.

[Check both in a single lookup](integrations/oscar_visibility/selection/single/README.md). Over two runs of the 18 controls, this reproduced every combined verdict with 200 SELECTs across 36 sessions. The paired reference used 392 across 72. These counts include setup reads within each trial and exclude migrations and seeding.

Use a fresh Python 3.12 environment with the **current checkout** for the [Django-only example](examples/django_selection.py).

```sh
python -m pip install . Django==5.2.20
python -IB examples/django_selection.py normal
python -IB examples/django_selection.py wrong-display
```

The last command intentionally exits 1 with `wrong_selection`. The two prices match. The observed model is the earlier order.

[Measure the second read](integrations/oscar_visibility/selection/cost/README.md). Across the two £42 controls the declared and joint checks used three SELECTs each, including one independent reader probe. A second session raised this to six. Five process launches show why the small timing differences deserve caution.

## See the row that never appeared in the reply

Account A asks for ticket Q3. A change moves the ticket filter from SQL to Python. All seven replies still match, including the refusal after access was revoked. On each of the six allowed conditions, Python receives Q9 as well as Q3. The test policy permits only Q3.

![SQLite delivered Q9 and Q3 while the application returned only the status of Q3.](site/preview.query.en.png)

Open `index.html` offline, or run each line from the source root with Python 3.11+. The first two commands deliberately exit **1**. The next two exit **0**.

```sh
python3 -B run.py query --out pickup-wide
python3 -B run.py explain pickup-wide/report.json
python3 -B run.py query --method exact --out pickup-exact
python3 -B run.py explain pickup-exact/report.json
```

Open `pickup-wide/index.html` for both attempts. `explain` reads either a report or a release review, prints a Markdown brief and preserves the verdict. The browser replays measured results for the public examples. Your own fixtures stay local. Download the generated test and run it in Python to measure them.

- [Two tenants share an order number](https://bryanxu3.github.io/RowProbeKit/#view=report&sample=tenant-first&case=order-02&probe=base&lang=en). Run `python3 -B run.py query examples/tenants.keys.json --edits examples/tenants.edits.json --method first --presence --no-match --rotate`. One of the three cyclic orders fails. Supply one legal output change for each row with `--edits` to keep domain values valid.
- [Try a missing key](https://bryanxu3.github.io/RowProbeKit/#view=builder&mode=sqlite&omit=account&method=first&missing=1&lang=en) with `python3 -B run.py query --omit account --method first --no-match`. Without the last flag this example passes.
- [Remove unrelated rows](https://bryanxu3.github.io/RowProbeKit/#view=builder&mode=sqlite&method=companion&presence=1&lang=en) with `python3 -B run.py query --method companion --presence`. Use this only when a valid lookup should be independent of its peers.
- Run `python3 -B run.py init --sqlite --out my-check` to generate a private, editable test. Use `PYTHONPATH=src python3 -B my-check/test_rowprobe_sqlite.py` on macOS or Linux. Use `PYTHONPATH=src python3 -B my-check/test_rowprobe_sqlite.py --check-only` in CI to run exactly this file without writing reports. The initial test reproduces the extra row. Replace the candidate with your own read-only function. The test file embeds synthetic values.
- For an existing handler, use `SQLiteTrial.compare` or `await trial.compare_async(...)`. The observer sees result rows delivered to Python by the injected connection. Internal scans and other connections remain out of scope. A missing observation cannot establish that zero rows were fetched.

To build a wheel from the checkout, run `python -m pip wheel --no-deps --wheel-dir dist .`. Building may require a package index. Install the resulting file offline in a fresh environment with `python -m pip install --no-index --no-deps dist/rowprobekit-0.6.0.dev1-py3-none-any.whl`. The installed command is `rowprobekit`.

## Review a tool change

[Review a release](https://bryanxu3.github.io/RowProbeKit/#view=release&lang=en) · [Compare grants](https://bryanxu3.github.io/RowProbeKit/#view=access&lang=en) · [Find untested filters](https://bryanxu3.github.io/RowProbeKit/#view=builder&mode=keys&lang=en)

Run each line from the repository root with fresh directory names. See the [release guide](project-docs/RELEASE.md) for the full workflow and the [adoption experiment](experiments/adoption/README.md) for case design and missed defects.

```sh
python3 -B run.py keys examples/pickup.keys.json --omit ticket
python3 -B run.py access examples/scope/approved.csv examples/scope/candidate.csv
python3 -B examples/recordings.py --out log-demo
python3 -B run.py replay log-demo/plan.json log-demo/accepted.json log-demo/candidate.json
python3 -B run.py init --release --out release-demo
PYTHONPATH=src python3 -B release-demo/generate.py
```

Expect **3** from `keys`. The fixture needs another record to expose a missing `ticket` filter. Expect **1** from both `access` and `replay`. They flag new grants and an extra row read, respectively. The last two commands generate a two-tool release example.

![A lookup returns Bo's order status for Ava. A three-row chart compares how often each check catches the error.](site/preview.en.png)

Open `index.html` locally. Select **EN** if needed. The lab replays precomputed SQLite observations without a server. Select **Status collision**, then **Query**. All projected statuses agree, yet the original query picks the wrong order. The Reports tab uses a separate synthetic fixture with seven cases and a patched control. Its example picker also includes an inventory aggregate, a grant coverage preview and two in-process MCP examples. Open a local `report.json` to inspect your own run. The viewer checks its structure and decision totals, keeps it in the current page, and drops it on refresh.

## Try it

From the repository root, choose new or empty output directories.

```sh
python3 -B run.py init --out rowprobe-starter
PYTHONPATH=src python3 -B rowprobe-starter/test_lookup.py
python3 -B run.py demo --out rowprobe-demo
python3 -B run.py check rowprobe-demo/contract.json rowprobe-demo/v1.json rowprobe-demo/v2.json
python3 -B run.py check rowprobe-demo/contract.json rowprobe-demo/v1.json rowprobe-demo/v2-fixed.json
```

The first comparison deliberately exits **1**, the patched comparison exits **0**. Invalid input or an execution error exits **2**. Incomplete evidence without a confirmed candidate failure exits **3**. Require 0 for a clean check. Add `--out a-new-folder` for an offline HTML report, JSON and JUnit XML. Use `--json` to print a structural comparison.

For an installed command, use `python -m pip install .` in an isolated environment. Replace `python3 -B run.py` with `rowprobekit`. The optional `python -m pip install '.[mcp]'` adds the SDK tested with this version.

## Bring a lookup

In **Builder**, select a typed example and a candidate lookup. The browser previews the expected outcomes for both insertion orders. Download `test_rowprobe.py` into the project root and run `PYTHONPATH=src python3 -B test_rowprobe.py` to verify them in Python. Direct runs create a fresh directory under `artifacts/`. Test discovery performs assertions without writing reports. The downloaded test contains the synthetic values you enter.

For an existing Python function, begin with this smaller example.

```python
from rowprobekit import check_pair


def intended(rows, key):
    return {"tier": rows[key]["tier"]}


def candidate(rows, key):
    return {"tier": rows["other"]["tier"]}


report = check_pair(
    intended,
    candidate,
    records={"buyer": {"tier": "A"}, "other": {"tier": "A"}},
    target="buyer",
    neighbor="other",
    field="tier",
    alternate="B",
    expected={"tier": "A"},
    changed={"tier": "B"},
)
print(report["cases"][0]["after"]["findings"])
```

A fresh dictionary is passed to each call. Replace your normal store with it. Changing the neighbor must leave the result alone. Changing the buyer must make the result follow the new independent expectation. Use [check_records](examples/order_sweep.py) for several distractors and cyclic rotations when order must be irrelevant. `order-02` shifts the initial order left once. `other-02` edits the second record in the original order. Set `rotate=False` to keep the initial order. For mixed field values, replace the shared `alternate` with an `alternates` dictionary that changes every row and covers every ID exactly.

Use the lower-level `capture` or `capture_async` with `compare` for custom fixtures, explicit business denials and observed row sets.

Only test systems you control. Keep raw captures local. Use a fresh output directory per run. In-place refresh requires an intact three-file report reproducible by the current templates. A collision with an unrelated file named `index.html`, `junit.xml` or `report.json`, or a partial report, causes exit 2. Other filenames are left alone. Share only the intended report files. Reports omit requests, response data and source tokens, but retain public identifiers and a contract fingerprint. A digest cannot verify the caller or how a test fixture was applied. The SDK adapter accepts a narrow two-channel JSON profile and treats an unverified response as unavailable.

## Check a grant preview

A role may confirm a phone suffix and read an email. Should it count as permission to read a phone suffix? Under a policy requiring a complete grant on one active row, it should not. [The grant example](examples/grants.py) tests this with `check_grants`, including partial rows, disabled grants, duplicates and revocation of the reviewer’s own access. It exercises a read-only preview and does not approve or revoke access.

Run `PYTHONPATH=src python3 -B examples/grants.py`. For [the separate synthetic exercise](experiments/entitlements/README.md), the model-generated test plan and candidates shared one policy and were frozen separately before scoring. The first plan caught 5 of 8 faulty functions with 0 of 2 controls flagged. Follow-up cases were written after reviewing the faults and are scored separately. A direct enumeration also shows how a restricted choice of input values can miss a defect even when every combination is tested.

## What the measurements mean

The study uses recoded, disjoint order pairs from a [pinned public τ-bench fixture](https://github.com/sierra-research/tau2-bench/commit/989d3285ae669e49503324bdb9981bf14fccedeb). On 12 injected wrong selections, a single snapshot found 4, paired output checks found 8, and adding the SQLite result row ID found 12. All four clean controls passed. Direct assertions on the same evidence agreed. Row selection labels and the final check use the same row-ID signal.

With the target inserted last, the same faulty functions happened to return the expected row in all 12 affected pairs. No observed wrong selections means no detection-rate denominator. These are local controlled experiments, not an official benchmark score or an estimate of real incident rates. The credited [upstream license](experiments/retail/LICENSE.sierra.txt) applies to the adapted material.

```sh
python3 -B scripts/verify.py
PYTHONPATH=src python3 -B experiments/retail/replay.py --pair pair-08
PYTHONPATH=src python3 -B experiments/sensitivity/study.py
```

The portable suite runs offline without other repositories. Add `--mcp` when the optional SDK is installed. The [MCP masking example](integrations/catalog_mcp/README.md) uses the bundled synthetic SQLite fixture.

### Follow-up studies on the main branch

The [replay minimization study](research/minimum_replay/README.md) compares the cost of detecting nine injected faults with the cost of telling them apart. [Remove one recorded verdict](research/missing_verdict/README.md#inspect-one-missing-result) to see which faults become indistinguishable. Both studies were added after v0.5.0.

## License and data

The code is available under the [MIT license](LICENSE). The UCI derivatives remain under CC BY 4.0. See [sources, adaptations and third-party terms](THIRD_PARTY_NOTICES.md).
