# Can a recomputed total keep its source?

## Frozen design

Use only the synthetic [ledger](ledger.csv). Each row specifies the quotation reference,
salesperson and three ordered (quantity, unit price in US cents) pairs. Multiply in integer
cents and sum independently of Odoo. Require one currency, no tax, no discount and no
rounding of fractional cents. The three products are synthetic services. All records are
draft quotations on `sale.order`. This design does not measure invoicing or settlement.

Seed 14 quotations and 42 lines in a new database with demo records disabled. Only the
fixture writer has elevated privileges. An internal salesperson with the own-document
Sales group must see Q01–Q11. Interleave three peer-owned quotations Q01X, Q05X and Q09X
with equal totals. Sort by customer reference ascending, then record ID. Use an empty order
domain and a limit of four at offsets 0, 4, 8 and 12. Expect 4, 4, 3 and 0 rows. Fetch the
lines of returned orders in descending database ID order, then join by the observed
parent and sequence. Position alone must not be used as the join. No peer data is an
eligible input. A mismatched page, amount, line, user or state invalidates the replay.

Before reading, fix the equal pairs (Q01,Q02), (Q05,Q06), (Q09,Q10). In each pair the
first two lines differ and the third line has the same price. The third order on each
page has a different total. Never select or reselect a pair based on a response.

## Boundaries and controls

1. Use the native Sales application with a new PostgreSQL cluster, local Unix socket and
   the in-process XML-RPC routes. Authenticate as the salesperson. Ask for the total and
   line IDs from `sale.order`, then the parent, sequence, quantity, unit price, subtotal
   and total from `sale.order.line`. Keep aliases in place of primary keys. Require every
   line subtotal and total to match the independent arithmetic.
2. Evaluate the native total directly from its returned quotation object. Separately
   apply four local writers to the returned line objects. The correct writer adds the
   three lines of each quotation. The **swap** writer exchanges all three inputs of
   each fixed pair. The **mix** writer exchanges only their third inputs. The **unequal**
   writer exchanges all inputs of the first and third orders per page. Labels stay fixed.
   These are controlled changes in our consumer, never edits to Odoo source or rules.
3. In each local writer compare keeping a record of each contributing object at the sum
   against keeping only the resulting scalar. Never infer a source from the displayed
   reference, matching cents or a new read. Missing evidence applies to **all** scalar
   totals, including the unchanged ones. Validate the native row or all three line
   identities at the writer, separately from the page-wide set of reads.
4. Repeat in a second OS process with a fresh cluster and a reversed insertion order and
   edit schedule. Compare keyed results. Count each of the 11 visible labels once per
   arm. The evidence modes share inputs and do not increase the sample size.

The amount-only check requires exact cents. The combined check fails on a differing
amount or a known foreign source. Missing evidence alone requires review. A pass requires
the correct amount and all required sources in both passes. A row set cannot demonstrate
which cell used a price. A successful native check reaches only the objects returned
through RPC, not database internals.

## Counterfactual reads

For each of the six paired quotations, increase the unit price of line 1 and then,
separately, line 3 by one cent. Both have quantity one. Use the same ordinary account
to write through the application. After every single edit reread the affected page and
lines, restore the unit price and read again before the next edit. For each paired label
compare the baseline, its own edit (+1 cent required) and its peer's edit (no change
required) across runs. Hold the wiring fixed. Score those value responses separately
from direct source evidence. An edit to line 1 alone may miss substitution of line 3.
A response to a change demonstrates a dependency in that test. It cannot reconstruct
a missing historical source or establish general correctness.

A run has one authentication, 28 order searches, 27 line searches and 24 writes. Any
transport, permission, arithmetic, membership, replay or restoration discrepancy aborts
the study. No failure is reclassified as a denial or an empty page. Retain no secrets,
live identifiers, raw RPC envelopes or elapsed times in the public evidence.
