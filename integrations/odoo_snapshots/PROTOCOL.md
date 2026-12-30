# Can one approved quotation explain the entire export?

## Independent contract

Fix the two complete editions in [ledger.csv](ledger.csv) before the Sales run.
Reuse the three synthetic services, USD, per-line rounding and one exclusive
10% tax from the [allocation experiment](../odoo_allocations/PROTOCOL.md).
A salesperson edits all three services in **one** quotation write. A and B
exchange their quantities and adjust their prices. C doubles its price and
adds a 50% discount. Product, unit of measure, line ID, sequence, discount on
A and B, tax and the client's allocation percentages stay fixed.

Round the discounted base and the tax separately to cents, half up. North
receives the rounded percentage of each gross amount and South the residual.
Both editions should have four service units, net 5001, tax 500, gross 5501.
The six cells in source order should remain 1320/880, 880/1320 and 551/550.
The export must also carry the correct quantity, unit price and discount
for every contributing line. The handover policy permits **either entire
edition**. The second policy withdraws the first edition and accepts only
the edited content. These are local example policies evaluated at export.
Neither represents Odoo access rights.

## Application calls

Run two isolated processes, each with a fresh Unix-socket PostgreSQL 17.12
cluster and a new Odoo Community 18.0-20261229 Sales database without demo
data. Use the previous fixture owner for setup, reversing product and line
creation order in the second process. Authenticate an ordinary salesperson
through in-process XML-RPC. Check the owner, currency, draft state, products,
line IDs, parent, unit of measure, tax and sequence. Read line pages in
stable sequence order with an ID tiebreaker. Discard IDs after validation.

1. Read the header and all lines. Separately read the first one and first
   two lines using offset and limit.
2. Update all lines in one sale.order.write call. After acknowledgement,
   complete both outstanding page pairs at offsets one and two.
3. Read the header and all lines again. This whole-detail read is also the
   retry control. Start both page pairs again.
4. Restore all three lines in one sale.order.write call. Complete both
   outstanding pairs. Read the header and all lines and require restoration.

Expect one login, three header reads, eleven line queries and two writes
per process. All reads and writes are sequential. Each full read uses one
line query and a separate header query. We do not claim isolation across
requests. Do not repair the joined pages with a later read. Keep the
normalized page responses and operation order for independent replay.

## Predictions and counterexamples

| Detail selection | A | B | C | Units | Either | Edited only |
| --- | --- | --- | --- | ---: | --- | --- |
| Before | old | old | old | 4 | pass | fail |
| Break after A | old | new | new | 5 | fail | fail |
| Break after B | old | old | new | 4 | fail | fail |
| Retry all lines | new | new | new | 4 | pass | pass |
| Restore after A | new | old | old | 3 | fail | fail |
| Restore after B | new | new | old | 4 | fail | fail |
| Restored | old | old | old | 4 | pass | fail |

Each line should match one edition in isolation. Every source, target and
cell amount should pass. A count of four should miss two of the four mixed
exports. A contradictory known field rules out a candidate for the entire
batch. When all eligible candidates are ruled out, fail even with gaps.
When an edition remains possible but facts are missing, require review.
Withhold the writer's projected facts for each subset of A, B and C while
retaining source aliases and contributions. For the five-unit mix, hiding
A leaves the edited edition possible. Hiding C still proves a conflict.
Test all seven selections, two policies and eight visibility masks. These
are 112 local evaluations of the same reads, not 112 independent orders.

The client binds the projected facts to the actual materialized line at
addition. Evidence removal and policy changes are local controls. A missing
field cannot be recovered from a later read. An independent standard-library
audit should derive all page reads, cent values and decisions directly from
the CSV and the schedule above. Keep only public fixture aliases and values.
A content match cannot distinguish the restored quotation from the original
one or certify an actual database revision, observer, or approval authority.
