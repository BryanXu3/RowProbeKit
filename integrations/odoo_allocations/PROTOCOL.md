# Which part of each line reached each cost center?

## Inputs and predictions

Fix the three services in [ledger.csv](ledger.csv) before any measurement.
One synthetic draft quotation, reference R01, uses USD with two decimal places.
Calculate the discounted line base, round to cents, and add a 10% exclusive
sales tax rounded on each line. Round half up throughout. A local export
assigns the listed percentage of each tax-inclusive line to North, rounds to
cents, and sends **the remainder** to South. These are example cost centers.
The export and the following faults belong to this client. Odoo only supplies
the quotation. We do not post entries or evaluate accounting compliance.

The source of the expected allocation is the fixture, never the export.
The order of the six approved cells below is fixed. All amounts are cents.

| A unit price | A North | A South | B North | B South | C North | C South | North | South |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1250 | 1320 | 880 | 880 | 1320 | 551 | 550 | 2751 | 2750 |
| 1251 | 1321 | 881 | 880 | 1320 | 551 | 550 | 2752 | 2751 |
| 1252 | 1322 | 881 | 880 | 1320 | 551 | 550 | 2753 | 2751 |

Exchanging the rates on A and B should preserve both center totals at 1250
and 1251. At 1252 it should move one cent from North to South. In all three
states each center should still use A, B and C, every line should be fully
spent and four of six approved cells should be wrong. The central question
is whether a check can reject this error while accepting changes in shape.

## Native reads and price probes

Use the dated Odoo Community 18.0-20261229 Sales build and PostgreSQL 17.12.
Create a private Unix-socket cluster and a new database without demo records
in each of two processes. Seed the services, one exclusive percentage tax,
one draft and an internal salesperson with the own-document Sales group.
Require per-line tax rounding and USD. Only the fixture setup has elevated
application privileges. Authenticate the salesperson through the in-process
XML-RPC application. Use an empty order domain and read its details in
descending primary key order. Check product, owner, parent, quantity,
discount, sequence, tax and amounts. Replace database IDs with seed aliases.

Measure the baseline and change only the unit price of A by +1 and +2 cents
in separate trials. Write, reread, restore to 1250 and reread after each edit.
The second process reverses insertion and edit order. Compare observations by
alias across passes. Require one login, five order reads, five line reads and
four writes per process. Save all reads including restorations. Abort on any
unexpected access, inventory, amount, order, call count or restoration.
Repeats test stability. They do not constitute additional independent orders.

## Local writers and evidence

Apply these six fixed policies at each price. Bind the contributing object
to the materialized RPC line by identity at the moment of addition. A copy,
even with its ID field intact, is unbound. Use no second read to repair it.

1. **split** emits six separate pieces in reverse cell order.
2. **merge** adds pieces for each center into one output. Both legal shapes
   should pass even though their output lengths and order differ.
3. **swap** routes A at 40% and B at 60%. Expect failure for all prices.
4. **missing** uses that same bad routing after copying A and B. Expect review
   at 1250 and 1251. Expect failure at 1252 from the visible center totals.
5. **round** independently rounds both centers. C sends 551 cents to each,
   spending an extra cent. Expect failure at every price.
6. **late** takes the observed merge and then exports the swapped routing
   outside the observer. The first check should pass. A second observer at
   the final writer should fail. Count this missed downstream change explicitly.

For each writer compare center totals, source membership per center, amounts
by source, and each source-center amount. A proven discrepancy takes precedence
over missing evidence. Missing evidence alone requires review even if the
arithmetic suggests where a hidden amount belongs. Only complete agreement
passes. Keep the early and final decisions separate. The price probes explain
sensitivity and cannot restore a missing source on a past transaction.

Reconstruct the quotation and every writer from the CSV with a separate
standard-library audit. Verify the saved source data, public decisions and
browser copy. Store no credentials, primary keys, customer records, raw RPC
payloads, local paths or timing in the archive. Agreement checks consistency
of this controlled example. It cannot authenticate an observer or a live run.
