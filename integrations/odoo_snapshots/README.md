# A four-unit quotation exported as five

[Try the page break](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=en&case=mixed) · [Try the four-unit counterexample](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=en&case=balanced) · [中文回放](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=zh&case=mixed) · [Protocol](PROTOCOL.md) · [Approved terms](ledger.csv)

A salesperson changes three service lines on a single Odoo Sales quotation
in one save. Both editions quote **four units for $55.01** after discount
and tax. A local export reads A before the save and B and C afterwards.
Each line is real. Every contribution to both cost centers is correct.
Yet the export lists **five units** because it keeps the larger quantity
from each edition.

| Service | Original | Edited | Gross in either edition | North | South |
| --- | --- | --- | ---: | ---: | ---: |
| A | 2 × $12.50, 20% off | 1 × $25, 20% off | $22.00 | $13.20 | $8.80 |
| B | 1 × $20 | 2 × $10 | $22.00 | $8.80 | $13.20 |
| C | 1 × $10.01 | 1 × $20.02, 50% off | $11.01 | $5.51 | $5.50 |
| Total | 4 units | 4 units | $55.01 | $27.51 | $27.50 |

The [quotation-line replay](../odoo_sales/README.md) caught another order’s
lines using source aliases. The [allocation replay](../odoo_allocations/README.md)
caught an exchange of two rates by checking each source’s contribution.
Here those checks all pass. Move the save to **after B** and the count
also passes. The old A and B are now paired with C’s new price and discount.
Neither approved edition contains that combination.

## What the client actually read

Each [recorded run](observations.json) contains the following reads in
stable sequence order, with a separate application call for each page.
A second write restores the original terms. The columns below reference
zero-based positions in `runs[i].steps`. A complete line read after the
first save serves as the retry control.

| Client selection | Detail positions | Units | Either edition active | Edited edition only |
| --- | --- | ---: | --- | --- |
| [Original](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#case=before&policy=edited) | 1 | 4 | Pass | Fail |
| [Save after A](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#case=mixed) | 2 + 5 | 5 | Fail | Fail |
| [Save after B](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#case=balanced) | 3 + 6 | 4 | Fail | Fail |
| [Read all three again](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#case=retry) | 8 | 4 | Pass | Pass |
| [Undo after A](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#case=reverse) | 9 + 12 | 3 | Fail | Fail |
| [Undo after B](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#case=return) | 10 + 13 | 4 | Fail | Fail |
| [Restored](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#case=restored) | 15 | 4 | Pass | Fail |

The two policies are independent *local* approvals at export. The first
allows either complete quotation during handover. The second withdraws the
original. A count check catches two of the four mixed exports. Requiring
one approved set of terms catches all four in this example.

Try hiding the writer’s recorded quantity, price and discount while keeping
its source aliases and amounts. On the five-unit export,
[hide A](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#case=mixed&hide=A)
and the edited edition is still possible. This leaves the case for review.
[Hide C instead](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#case=mixed&hide=C)
and B rules out the original while A rules out the edit. The conflict is
already proven. The [112 decisions](results.json) cover seven selections,
two policies and all eight subsets of withheld terms. Four pass, 46 fail
and 62 need review. They reuse the same reads and do not estimate failure rates.

## Check an export without installing anything

Use the current checkout and Python 3.11+. The v0.5.0 download predates
this interface. The following commands verify the archive and generate
two public synthetic files in a **new** directory.

```sh
python3 -ISB integrations/odoo_snapshots/audit.py --check
python3 -ISB integrations/odoo_snapshots/run.py --check
python3 -ISB integrations/odoo_snapshots/test_audit.py
python3 -ISB integrations/odoo_snapshots/audit.py --export balanced --out example-batch
```

The next commands each exit **1** for the four-unit mix. The library
points to `[0, 2]` for the original and `[0, 0]` for the edit. In the
first output row, C contradicts the original and A contradicts the edit.
Keep the files separate. Treat the policy as an independent input.

```sh
python3 -ISB run.py snapshots example-batch/policy.json example-batch/writer.json
python3 -ISB run.py snapshots example-batch/policy.json example-batch/writer.json --json
python3 -ISB integrations/odoo_snapshots/audit.py --verify example-batch/policy.json example-batch/writer.json
```

Use `--export retry` for a passing example or `--export mixed --hide A`
for review. Supply a fresh `--out` directory each time. Alternatively,
open [the viewer](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html) and download both files after choosing
a case. `audit.py --verify` checks **only these public examples** and
reports the number of indistinguishable selections. Identical content can
come from the original or the restored read. A changed pair that equals
another valid example has no independent record of its former selection.

## Apply the contract in Python

Here both approved editions spend 100 cents. Each source contributes
50 cents. The writer uses two units of A and two of B. Each quantity
appears in an approved edition, but the two quantities never occur together.

```python
from rowprobekit import check_allocation_snapshots

cells = [
    {"source": "A", "target": "Team", "amount": 50},
    {"source": "B", "target": "Team", "amount": 50},
]
snapshots = [
    {"active": True, "expected": cells, "facts": {"A": {"qty": 2}, "B": {"qty": 1}}},
    {"active": True, "expected": cells, "facts": {"A": {"qty": 1}, "B": {"qty": 2}}},
]
row = {
    "target": "Team",
    "amount": 100,
    "parts": [
        {"source": "A", "amount": 50, "facts": {"qty": 2}},
        {"source": "B", "amount": 50, "facts": {"qty": 2}},
    ],
}
report = check_allocation_snapshots(snapshots=snapshots, outputs=[row])
assert report["reason"] == "NO_COMMON_SNAPSHOT"
assert [c["conflict"] for c in report["candidates"]] == [[0, 1], [0, 0]]
row["parts"][0]["facts"] = None
assert check_allocation_snapshots(snapshots=snapshots, outputs=[row])["verdict"] == "review"
```

1. Supply **one to sixteen** complete candidate snapshots from a trusted
   policy at the export boundary. Each has a Boolean `active`, a nonempty
   `expected` list in the [allocation schema](../odoo_allocations/README.md#try-it-with-your-own-export)
   and `facts` for exactly those source aliases. Every snapshot has its
   own monetary check. Keep one unit of account throughout. Use positive
   JSON-safe integer amounts. Supply inactive editions for diagnosis.
2. For each source, define one to 32 business fields. Keep the same field
   names for that source wherever it appears. Field names follow the alias
   syntax. Values are strings, safe integers or Booleans compared strictly
   by type and value. Choose fields that matter to the caller. If the only
   contract is the allocation amount, use `check_allocations` directly.
3. At the final writer, give **every part** its actual `facts`. Omit unknown
   fields within a nonempty subset or use `facts: null` for no observed
   fields. An unidentified source requires both `source: null` and
   `facts: null`. Use `parts: null` when a whole row lacks tracing.
   The checker never infers missing evidence from another part.
4. For CLI use, `policy.json` contains `format` set to
   `rowprobekit/snapshot-policy-v1` and the `snapshots` list. `writer.json`
   contains `format` set to `rowprobekit/snapshot-output-v1` and the
   `outputs` list. Each document is limited to 8 MiB. The CLI and Python
   reports omit field names, values, aliases and amounts. Keep both raw
   input files private outside this synthetic example.

The report lists `compatible` candidate positions with no known
contradiction and `eligible` for the active subset. These lists can contain
unproven candidates. Use the verdict to decide. For each candidate,
`allocation` and `codes` describe the monetary check, `cell` is the first
different approved cell and `conflict` the first contradictory field’s
`[output row, part]`. Positions start at zero. A whole missing parts list
appears as `[row, null]` in `gaps`.

| Reason | Decision | Suggested response |
| --- | --- | --- |
| `SUPPORTED` | Pass, 0 | Accept the observed content under the supplied contract. |
| `NO_COMMON_SNAPSHOT` | Fail, 1 | Hold the export. Read all required lines from a consistent edition and rebuild the entire batch. |
| `ALLOCATION_CONFLICT` | Fail, 1 | Check the approved cells, writer totals and contributions. |
| `NO_ACTIVE_MATCH` | Fail, 1 | Confirm which editions remain approved before re-exporting. |
| `UNKNOWN_EVIDENCE` | Review, 3 | Inspect the original writer trace. A later read cannot fill a historical gap. |
| `AMBIGUOUS_EDITION` | Review, 3 | Capture a distinguishing revision for the specific version claim. |
| Invalid input | `InputError`, 2 | Repair the schema or supply complete, independent approvals. |

By default, agreement with any active edition is sufficient for a content
check. Set `require_unique=True` or pass `--require-unique` to require exactly
one compatible listed edition, including inactive alternatives. Two identical
editions then need review. Include trusted revisions in the facts if the
transaction of origin matters. An unlisted revision with identical content
is invisible to this test.

## Application boundary and independent replay

Follow the [pinned Sales setup](../odoo_sales/README.md#repeat-with-a-fresh-local-application)
through dependency installation. With PostgreSQL 17.12 tools on PATH, a
non-root account, Python 3.12 and the same `src` and `work` variables, run

```sh
"$work/env/bin/python" -IB integrations/odoo_snapshots/run.py --source "$src" --work "$work" --check
```

Use `--out "$work/new-snapshots"` instead of `--check` for a new verified
capture. Each [worker](native.py) creates a temporary Unix-socket cluster and a
new database, then stops the cluster after the run. An ordinary salesperson
authenticates once, makes three header and eleven detail requests, and
saves the entire quotation twice through in-process XML-RPC. The reversed insertions produced the same
normalized reads. The pinned Odoo build emitted two docutils formatting
diagnostics during module loading. Both runs completed all checks.

The [client](consumer.py) binds each contribution by object identity to
a normalized line in its own process. The [standalone audit](audit.py)
uses Decimal, a digest-pinned ledger and a fixed schedule to reconstruct
every application read, output, decision and browser copy. It checks
internal consistency and cannot authenticate a database or a writer.
The calls are sequential with a controlled save between pages. This
experiment does not measure concurrent behavior, Odoo access control,
posting, settlement or production data. **Odoo supplied the correct lines.
Our local client assembled the mixed output.**

With optional Playwright and its browser binaries, check 224 views across
two languages, 21 widths and 14 download pairs per engine.

```sh
python -IB scripts/odoo_snapshots_browser.py --browser chromium
python -IB scripts/odoo_snapshots_browser.py --browser webkit
```
