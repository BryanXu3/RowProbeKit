# Did each cost center get the right share?

[Compare the two exports](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#lang=en&case=swap) · [Remove source evidence](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#lang=en&case=missing) · [中文回放](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#lang=zh&case=swap) · [Protocol](PROTOCOL.md) · [Input ledger](ledger.csv)

An Odoo Sales quotation contains two $22 services and one $11.01 service.
The approved split gives North 60% of A, 40% of B and 50% of C, rounded to
cents. South receives the remainder. Our faulty client exchanges the rates
for A and B. **Each line still contributes its full value. Both centers
receive the right totals from the right set of three lines. Four of the
six individual shares are wrong.**

| Service | Quoted, tax included | North approved | North exported | South approved | South exported |
| --- | ---: | ---: | ---: | ---: | ---: |
| A | $22.00 | $13.20 | $8.80 | $8.80 | $13.20 |
| B | $22.00 | $8.80 | $13.20 | $13.20 | $8.80 |
| C | $11.01 | $5.51 | $5.51 | $5.50 | $5.50 |
| Total | $55.01 | $27.51 | $27.51 | $27.50 | $27.50 |

In the [quotation-line study](../odoo_sales/README.md), one line belonged
to another quotation. Checking source IDs caught that substitution.
Here even a separate `check_read_scope` on each center passes the swap.
Use [`check_allocations`](../../src/rowprobekit/allocations.py) when the
contract also specifies **how much** each source contributes to each target.

In the [next experiment](../odoo_snapshots/README.md), even all six shares
match. A client reads two pages across one save and exports five service
units from a quotation that only ever lists four in its approved editions.

## What a one-cent edit misses

A has two units at $12.50 with a 20% discount. Odoo rounds the discounted
line to $20.00 and adds $2.00 tax. Raising the **unit** price one cent gives
$20.02 before tax and $22.02 after tax. Splitting that two-cent increase at
60% or at 40% gives North one extra cent either way. At $12.52, A grows
by three cents, so the choice of rate decides who gets the third cent.

| A unit price | Quotation | North approved | North with swapped rates | Identities kept | A and B unbound |
| ---: | ---: | ---: | ---: | --- | --- |
| [$12.50](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#lang=en&case=swap&price=1250) | $55.01 | $27.51 | $27.51 | Fail | Review |
| [$12.51](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#lang=en&case=swap&price=1251) | $55.03 | $27.52 | $27.52 | Fail | Review |
| [$12.52](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#lang=en&case=missing&price=1252) | $55.04 | $27.53 | $27.52 | Fail | Fail |

These are three states of **one synthetic quotation**. Two fresh databases
returned the same keyed values with opposite insertion and edit orders.
A new observation can reveal a fault. It cannot identify which unbound
object contributed to an earlier output.

- [Six reordered pieces](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#case=split) and [two grouped rows](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#case=merge) both pass at every price.
- [Rounding each half independently](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#case=round) gives both centers $5.51 from C. That spends an extra cent and fails at all three prices.
- [An earlier observer](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#case=late&stage=before) passes a correct merge at every price. The next writer replaces it with the swapped export. All three earlier checks miss that change. [Checking at the final writer](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#case=late&stage=final) catches it each time.

## Try it with your own export

One call compares an independently approved allocation with a complete
output batch. Here a 100-cent row shows the correct total and both expected
source aliases. The split is reversed.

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
report = check_allocations(expected=approved, outputs=[row])
assert report["verdict"] == "fail"
assert report["pairs"] == ["different", "different"]
assert check_allocations(expected=approved, outputs=[{**row, "parts": None}])["verdict"] == "review"
```

The [two-center example](../../examples/allocations.py) also accepts split
and merged outputs. The package uses only the Python 3.11+ standard library.

1. Use one currency or unit per call. Supply positive, JSON-safe integer amounts.
   Decide discounts, tax, currency rounding and residuals in your own policy.
   Supply one approved amount per unique source-target pair. An omitted pair
   forbids a contribution. Aliases start with an ASCII letter and may contain
   letters, digits, underscores and hyphens, up to 48 characters.
2. Capture every output row and its actual inputs at the writer. Each row
   must carry its displayed amount. An observed list of parts claims to cover
   the entire row. Set a part's source to `None` if unknown. Use `parts=None`
   when only the amount is available. An empty list explicitly records no
   contributions, which contradicts a positive output. There can be up to
   65,536 approved cells, 65,536 rows and 65,536 contributions in total.
3. Compare output totals by target, check each row against its parts and
   sum known contributions by source and target. Unbound amounts form a
   divisible pool **within their target**. If a shortfall exceeds that pool,
   the cell is wrong. A known excess cannot be removed by missing evidence.
   A possible completion always requires review. Failure takes precedence.
   The checker never reconstructs a missing identity.
4. Inspect `pairs` in approval order. A match there describes the known
   contribution only. Check the overall `verdict` as well. The report omits
   aliases and amounts. `unexpected`, `unbalanced` and `untraced` contain
   zero-based output positions. Invalid input raises `InputError`.

| Report code | Meaning |
| --- | --- |
| `ALLOCATION_MISMATCH` | A known contribution exceeds an approved share, or a deficit cannot be covered. |
| `TARGET_TOTAL` | At least one target total is missing, extra or wrong. |
| `PART_TOTAL` | A supplied list of parts does not add up to its row. |
| `UNAPPROVED` | An output target or an observed source-target pair is outside the contract. |
| `UNKNOWN_SOURCE` | Some amount lacks a source. A proven discrepancy elsewhere still fails. |

Two identical positive pieces on the same route are equivalent to their sum.
If row order, piece count, zero-value lines, refunds, timing or individual
occurrences matter, check those separately. A hidden subtotal can cover
multiple sources. If each unidentified piece must come from exactly one
source, this more permissive model can leave an impossible split in review.
Mixed currencies and signed adjustments are outside this contract.
A caller that fabricates its own
evidence or derives its approvals from the output can produce a misleading pass.

## Reproduce from the checkout

[Open the interactive example](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#lang=en&case=swap)
or open `integrations/odoo_allocations/index.html` directly from the checkout.
Run the following offline from the repository root.

```sh
PYTHONPATH=src python3 -SB examples/allocations.py
python3 -ISB integrations/odoo_allocations/audit.py --check
python3 -ISB integrations/odoo_allocations/run.py --check
python3 -ISB integrations/odoo_allocations/test_audit.py
```

The standalone [audit](audit.py) uses Decimal and the digest-pinned CSV to
reconstruct all ten [quotation snapshots](observations.json), including
restorations. It checks the [predicted controls](PROTOCOL.md) against every
[decision](results.json) and the browser copy. The [runner](run.py) separately
feeds both passes through the [local writer](consumer.py) and library.
The writer uses integer arithmetic and `selected_row` to bind each contribution
by object identity to the normalized input list. This identity check begins
when the local process loads the JSON rows. It cannot establish object identity
inside Odoo or across process boundaries. In the missing-source control,
copies of A and B retain their text labels but lose that identity. The two
processes must agree. A successful archive check exits 0 even though the
deliberate faults remain present.

Each command below is independent. The first three exit 0, 1 and 3.
The last checks a browser download against the archive and returns the
**final** verdict, including on the late-rewrite view. Invalid evidence exits 2.
The JSON contains public fixture data, unlike the redacted library report.

```sh
python3 -ISB integrations/odoo_allocations/audit.py --case merge 1250
python3 -ISB integrations/odoo_allocations/audit.py --case swap 1251
python3 -ISB integrations/odoo_allocations/audit.py --case missing 1250
python3 -ISB integrations/odoo_allocations/audit.py --verify allocation-example.json
```

## Native application boundary

Use the [pinned Sales setup](../odoo_sales/README.md#repeat-with-a-fresh-local-application)
through the environment installation step. This uses the same dated Odoo
Community 18.0-20261229 source, a non-root account, Python 3.12 and PostgreSQL
17.12 tools on PATH. The [worker](native.py) additionally pins the tax model.
With the same `work` and `src` variables, run the following.

```sh
"$work/env/bin/python" -IB integrations/odoo_allocations/run.py --source "$src" --work "$work" --check
```

Use `--out "$work/new-allocation"` in place of `--check` for a new, verified
capture. Each worker creates a temporary Unix-socket cluster and fresh
Sales database, then stops the cluster in a finally block. The fixture owner
creates three synthetic services, a customer, a 10% exclusive sales tax and one
draft quotation. An ordinary salesperson authenticates through the in-process
XML-RPC application. Each process records one login, five quotation reads,
five detail reads and four writes, including restorations. The pinned build
emitted two docutils formatting diagnostics while loading modules. Both
workers completed all reads and checks.

All allocations, deliberate changes to the export and binding losses occur
in the local client. Odoo computed the quotation correctly. The archive
checks consistency and cannot attest the original database or observer.
This experiment makes no claim about vulnerabilities, invoicing, other tax
regimes, settlement, production data or detection rates.

With the optional Playwright Python package and installed browser binaries,
check the two language routes, 42 rendered states, 18 widths, keyboard focus,
history, links and 12 downloaded receipts per browser.

```sh
python -IB scripts/odoo_allocations_browser.py --browser chrome
python -IB scripts/odoo_allocations_browser.py --browser webkit
```
