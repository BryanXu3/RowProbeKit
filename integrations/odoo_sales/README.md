# Which line supplied a $42 quotation?

[Inspect the third line](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_sales/index.html#lang=en&case=mix&mode=kept&page=1&row=Q01&slot=3) · [Hide its source](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_sales/index.html#lang=en&case=mix&mode=scalar&page=1&row=Q01&slot=3) · [中文交互](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_sales/index.html#lang=zh&case=mix&mode=kept&page=1&row=Q01&slot=3) · [Frozen protocol](PROTOCOL.md) · [Source ledger](ledger.csv)

Q01 adds $12 + $20 + $10. Q02 adds $17 + $15 + $10. The Odoo Sales application
returned the correct totals and lines. Our client then exchanged only the final $10
lines. Checking every visible price found nothing. Following the actual inputs to the
sum located all six substitutions across the three pages.

**The choice of test input mattered even more once the client kept only the total.**
Raising the unit price of line 1 by a cent missed all six swapped lines. Repeating the
same experiment on line 3 exposed every substitution. For Q01, a change to Q01-3
left the reply at $42.00. A change to Q02-3 moved it to $42.01.

| Source of the displayed total | Incorrect amounts / 11 | Fail with IDs / 11 | Review with only a scalar / 11 | Fail editing line 1 / 6 | Fail editing line 3 / 6 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Native Odoo quotation | 0 | 0 | — | 0 | 0 |
| Client sums own lines | 0 | 0 | 11 | 0 | 0 |
| Swap all lines between equal totals | 0 | 6 | 11 | 6 | 6 |
| Swap just the matching third lines | 0 | 6 | 11 | 0 | 6 |
| Swap all lines between unequal totals | 6 | 6 | 5 | 3 | 3 |

Only the first row is a direct observation of Odoo's total. The remaining rows are
local calculations over the same returned lines. No source changes, rule overrides
or substitutions run inside Odoo. These results describe synthetic draft quotations
and a controlled consumer. They provide no evidence of a product vulnerability.

[Compare the discounted, taxed quotation](../odoo_allocations/README.md) to see
how an export can use every right source and still assign the wrong amounts.
Then [move a page break across a save](../odoo_snapshots/README.md) to see
correct lines and shares form a quotation that was never approved.

## What the denominators mean

- Each of two fresh databases contained **14 quotations with 42 lines**. The ordinary
  salesperson saw 11 quotations with 33 lines. Three peer-owned quotations with matching
  totals did not appear. We used empty order domains and obtained **4, 4, 3, 0**
  rows at offsets 0, 4, 8 and 12. The last page triggered no detail request.
- One record counts once per writer. Two fresh OS processes used opposite insertion
  and edit orders. They constitute repeat observations of the same fixture. The line
  query used descending database ID, so the order of its replies differed across passes.
- Source evidence is recorded at the local sum. Dropping it affects all 11 labels.
  A matching price then needs review. An incorrect price still fails. In the unequal
  control, six labels fail on price and the other five need review.
- **Six** quotations make up the three preselected equal pairs. They alone underwent
  line edits. In the unequal control only three of those six were displaced. The three
  other displaced quotations sit outside this edit sample. A changed response can
  expose a dependency. It cannot restore a missing source ID from an earlier reply.

## Verify the public data offline

From this checkout with Python 3.11+ and no installed packages, run the following.

```sh
python3 -ISB integrations/odoo_sales/audit.py --check
python3 -ISB integrations/odoo_sales/run.py --check
python3 -ISB integrations/odoo_sales/test_audit.py
```

The [independent audit](audit.py) imports only the standard library. It verifies the
protocol and CSV digests, then builds the expected [observation archive](observations.json)
from the integer quantities and unit prices. It checks both complete edit schedules,
including restored pages, line order, aliases, client sums, source loss, the
[decision table](results.json) and the browser copy. Its independent arithmetic can
validate consistency. It cannot authenticate who ran the study or attest a database
from the archive. The [second command](run.py) scores the captured records again with
the checkout's RowProbeKit code. Both commands exit 0 when the saved experiment is
reproduced, including the deliberately failing controls.

Open `integrations/odoo_sales/index.html` directly in a browser. It reads only adjacent files and
offers a JSON export for the selected quotation. Run these commands separately. The
first three exit 0, 1 and 3. The last returns the exported cell's combined verdict.
An invalid or altered receipt exits 2. The line-edit verdict is a separate field.

```sh
python3 -ISB integrations/odoo_sales/audit.py --case sum kept Q01 3
python3 -ISB integrations/odoo_sales/audit.py --case mix kept Q01 3
python3 -ISB integrations/odoo_sales/audit.py --case mix scalar Q01 3
python3 -ISB integrations/odoo_sales/audit.py --verify sales-cell.json
```

## What ran in the ERP

The [runner](native.py) installs Sales in a new, demo-free database on a private
PostgreSQL Unix socket. A fixture owner creates a fictional customer, two salespeople,
three service products and the quotations. Only the subject gets a generated test
password. A non-admin internal user with the own-document Sales group authenticates
through Odoo's in-process XML-RPC application. The account makes every measured read
and price edit. Each run makes **one login, 28 order searches, 27 line searches and
24 writes**. Each changed unit price is restored and reread through the application.
No URL, existing database, connection credentials or production data are accepted.

The RPC recorder verifies assignment, currency, tax, discount, quantities and product
positions. A seeded map replaces primary keys with aliases. Each normalized line
records its observed parent, position, quantity, unit price, subtotal and total in
integer cents. There are no customer names, passwords, raw IDs, RPC envelopes or host
paths in the archive. Normalization retains one application object per returned row.

The [client](writer.py) groups by observed parent, sorts by line sequence and records
the specific objects contributing to the sum. RowProbeKit's `selected_row` matches
object identity to the normalized input list. Equal integers and detached copies are
insufficient. A second path computes an ordinary scalar with no source observation.
The two amounts must agree. The [scorer](score.py) applies `check_read_scope` to the
returned page and separately to each cell's actual inputs across the two runs. It
uses `capture` and `compare` on the recorded native and consumer prices for the own
and peer edits. No additional ERP requests are generated by scoring.

The observer trusts this synchronous consumer and the alias map. It does not trace
Odoo's internal arithmetic, storage reads, later rewrites or unrelated processes.
All prices are tax-free USD with whole-cent unit prices and integer quantities.
Do not generalize from this fixture to tax rounding, currency conversion, invoicing,
concurrency, network performance or an organization's access policy.

## Repeat with a fresh local application

Use a non-root POSIX account. We used Python 3.12.14, PostgreSQL 17.12 client and server
tools on PATH, and the [dated Odoo Community source package](https://nightly.odoo.com/18.0/nightly/src/odoo_18.0.20261229.tar.gz).
Use a trusted copy of this exact release if the nightly rotates. Check its archive
digest before extraction. The [design](design.py) also pins the release, Sales model
and rule files. The source is external to this repository. Its Python requirements
can be installed separately in an isolated environment. The example omits LDAP and
uses the binary psycopg2 distribution. Only provisioning needs network access.

```sh
base=/tmp
work=$(mktemp -d "$base/row-sales.XXXXXXXX")
archive=/path/to/odoo_18.0.20261229.tar.gz
echo "aef48e6a33aba55e9bc58b3787e98b7e1cdeede340ccd214f616aa7097d2ba55  $archive" | shasum -a 256 -c - || exit 1
tar -xzf "$archive" -C "$work"
src="$work/odoo-18.0.post20261229"
python3.12 -m venv "$work/env"
sed -e '/^python-ldap/d' -e 's/^psycopg2==/psycopg2-binary==/' "$src/requirements.txt" > "$work/requirements.txt"
"$work/env/bin/python" -m pip install -r "$work/requirements.txt"
"$work/env/bin/python" -IB integrations/odoo_sales/run.py --source "$src" --work "$work" --check
```

The last command starts two isolated workers in sequence and stops each cluster in a
`finally` block. A repeat on the original macOS arm64 host took 16.52 and 16.88 seconds
including setup and teardown. These are illustrative wall times from one replay.
The pinned build emitted two docutils formatting diagnostics during module
installation. Both installations and subsequent checks completed. Use
`--out "$work/new-capture"` in place of `--check` to save independently checked files
in a new directory. The temporary-cluster setup adapts the
[AccessRisk Sales harness](https://github.com/BryanXu3/AccessRisk/blob/main/research/odoo_sales/native.py)
under the [same MIT copyright and license](../../LICENSE). No other checkout is required.

With the optional Playwright Python package and local browser binaries, exercise the
offline replay in both languages, including 306 rendered row and edit combinations,
15 viewport widths, keyboard navigation, history and six JSON downloads per engine.

```sh
python -IB scripts/odoo_sales_browser.py --browser chrome
python -IB scripts/odoo_sales_browser.py --browser webkit
```
