# A second check on the frozen order ledger

## Scope and selection rule

Use the checkout's existing `integrations.oscar_orders.business.Sample` with its frozen input checks, and the existing `integrations.oscar_page.study.visits` page plan. The plan covers every buyer's nonempty pages, 20 orders per page, newest first. There is no request for a later empty page. Use the native, query-only, header-only SQLite storefront.

Before rendering any pages, enumerate all pairs of distinct positions `i < j` within each planned page. Compare integer pence in the single ledger currency. Count every equal pair, including all three combinations in a group of three. Never pair across pages or buyers. Use these three arms.

1. Leave every page unmodified.
2. On each page with an equal pair, take only the lexicographically first equal pair.
3. On each page with an unequal pair, take only the lexicographically first unequal pair.

The latter two arms are separate local controls. Temporarily exchange the two amount contexts, leaving row labels and order untouched. Validate the actual rendered labels, totals and links independently of the context observer. A missing event, a detached instance, conflicting evidence or an incomplete page receipt cannot supply a trusted source.

Run each arm twice with new logged-in clients. Pair each observed GET with an otherwise identical GET without ORM or template observation, using separate clients and reversing order on the second pass. Both retain the same SQL logger. Compare page results and cursor delivery within pairs. Require identical per-cell decisions and SELECT counts on both passes. Count each page position and row once. Count all SELECTs during each GET, including rendering. Exclude setup, login and database seeding.

## Data credit

Chen, D. (2015). [Online Retail](https://doi.org/10.24432/C5BW33). UCI Machine Learning Repository. [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The local extract groups filtered sales into invoices, replaces IDs and dates with aliases and relative order, and uses integer pence. This analysis groups the existing extract by page, counts within-page pairs and applies temporary test substitutions. No additional records are fetched. The controls do not imply a defect in Oscar or endorsement by the data provider.

## Offline replay

Use a fresh, single-threaded interpreter with the checkout's pinned Django 5.2.20 and Oscar 4.2.1 dependencies. Run from the checkout root. See the [setup and standard-library checks](README.md#run-locally) and [original page protocol](../PROTOCOL.md). No source archive, credentials, network or additional installation is needed for replay.

```sh
python -IB integrations/oscar_page/amounts/ledger_study.py --check
python -IB integrations/oscar_page/amounts/test_ledger.py
python -IB integrations/oscar_page/amounts/ledger_study.py --arm native
python -IB integrations/oscar_page/amounts/ledger_study.py --arm equal_swap
python -IB integrations/oscar_page/amounts/ledger_study.py --arm different_swap
```

`--check` reproduces every arm and compares the output byte for byte with [aggregate.json](aggregate.json). Expected failures in the two controls are part of this snapshot. `--json` emits fresh aggregate counts. Use `--arm` for a gate. The native arm exits 0 and each intentional swap exits 1. A setup or verification error exits 2. An arm with no eligible pages or unresolved evidence exits 3 unless a known failure takes precedence.

## Recorded observations

The 176 buyers have 926 orders on 181 planned pages, including five second pages and one single-row page. No planned page was empty and every table was available. Of 3,390 within-page pairs, seven have the same total. They occur on six pages, so the controls exercise six of those seven pairs. The 3,383 unequal pairs occur on 180 pages. The arms overlap. These counts describe one selected sample and cannot estimate prevalence in other stores.

| Arm | Pages matching ledger | Bound sources | Wrong sources located | Unknown rows | SELECTs per side | Peak per GET |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Unmodified | 181 / 181 | 926 / 926 | 0 | 0 | 6,196 | 32 |
| Equal swap | 6 / 6 | 47 / 47 | 12 / 12 | 0 | 238 | 23 |
| Unequal swap | 0 / 180 | 925 / 925 | 360 / 360 | 0 | 6,170 | 32 |

All 926 unmodified cells passed. All 35 unaffected cells in the equal-price controls and 565 in the unequal-price controls also passed. Every control displayed exactly the planned result. On the equal-price pages the parsed labels, links and totals still matched the original ledger. The final amount contexts and filter inputs identified both swapped cells on each page. Only the controls substitute an order.

Each side of the paired comparison made 362, 12 and 360 GETs respectively over two passes. Across all 734 pairs the total and largest per-request increase were both zero SELECTs. This comparison keeps the SQLite cursor logger on both sides. It measures the extra SQL due to ORM and template observation. It gives no timing or memory estimate.

The pre-import bills determine page boundaries and targets. The [observer](observer.py) independently checks the actual template calls against materialized objects, order delivery and the parsed table. Binding can succeed even when the bound source is wrong. Missing evidence stays in the denominator. The [synthetic study](README.md) exercises unknown and recovery cases that did not occur in the frozen pages.

The two passes share the same read-only in-memory store and compiled templates but use fresh client objects. Start a new process for a completely fresh store. For the fixed, trusted template and runtime only, keep all hooks in a dedicated process. Only aggregate counts leave the experiment. No buyer, order, amount, page position, HTML or SQL text is written into this snapshot.
