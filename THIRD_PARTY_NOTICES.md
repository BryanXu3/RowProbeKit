# Data sources and third-party notices

The [MIT license](LICENSE) covers RowProbeKit's code. The following terms and credits apply to the data used in the examples, derived tables and offline views.

## UCI Online Retail

Chen, D. (2015). [Online Retail](https://archive.ics.uci.edu/dataset/352/online+retail) [Dataset]. UCI Machine Learning Repository. [DOI 10.24432/C5BW33](https://doi.org/10.24432/C5BW33). Distributed under [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/).

The following extracts and any reproductions of the underlying data in the Oscar examples, reports and screenshots are shared under CC BY 4.0. Please retain this attribution and identify further changes if redistributing them.

| Extract | Changes from the original |
| --- | --- |
| [Order sample](integrations/oscar_orders/sample.json) | Filtered eligible sales, grouped lines by invoice, computed integer pence, relabelled 176 customers and 926 invoices, replaced calendar dates with relative order and formed comparison pairs. |
| [Line quantities](integrations/oscar_page/units.json) | Sorted the quantities for each of the 926 selected invoices, keeping duplicate values and dropping product identifiers. |
| [Time windows](integrations/oscar_freshness/windows.json) | Excluded the first cohort. Kept minute gaps and the two most recent invoice totals for each of 2,581 other customers. |

The underlying archive, original customer and invoice numbers, dates, product descriptions and ID mapping are excluded. Relabelling alone does not guarantee anonymity. See the [sampling rules](integrations/oscar_orders/PROTOCOL.md) and [reconstruction commands](integrations/oscar_orders/README.md). Requests, authorization rules, cache schedules and injected faults are synthetic. These examples imply no endorsement by the data provider, UCI or Django Oscar.

## Sierra Research retail fixture

The [retail seed](experiments/retail/seed.json) contains recoded order pairs adapted from the [τ-bench retail fixture](https://github.com/sierra-research/tau2-bench/commit/989d3285ae669e49503324bdb9981bf14fccedeb), copyright (c) 2025 Sierra Research. Its [MIT license and copyright notice](experiments/retail/LICENSE.sierra.txt) are included. Order status was retained, users and orders were renumbered and personal fields were removed. See [sampling and verification](experiments/retail/README.md). The SQL variants, probes and scoring in this repository are separate from the official benchmark.
