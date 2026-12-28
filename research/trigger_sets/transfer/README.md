# What does the shortest regression miss?

[Switch test plans](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#transfer) · [Saved counts and transitions](results.json) · [Independent scorer](oracle.py)

After a fix, a different fault might affect the same session. Should the reproducer replace the original test? On these frozen order handlers, **keeping only the shortest reproducer turned 13,782 of 23,056 held-out failures into passes**. Keeping every minimal reproducer lost exactly the same failures. Adding them to the original preserved every verdict at extra cost.

This is a transfer experiment across [local handlers](../../../integrations/oscar_orders/variants.py). The handlers include injected faults, clean controls and cases with missing evidence. They do not represent observed fixes or predict a production miss rate.

## Replay a lost failure

Run from the source checkout with Python 3.11 and the standard library.

```sh
python3.11 -ISB research/trigger_sets/transfer/run.py --case v05 v01 --path A1D A2F A1D B1D A1D B1F A1F
python3.11 -ISB research/trigger_sets/transfer/test_transfer.py
python3.11 -ISB research/trigger_sets/transfer/run.py --check
```

The first command replays all six plans. This example was picked after scoring to illustrate the loss. Buyer A and buyer B have equal newest-order prices. Rank 1 is newest, rank 2 is previous, F allows access and D denies it.

* **Select on v05.** A denial pauses the panel. At step 6, B1F returns A's previous order. Both `A2F A1D B1F` and `A2F B1D B1F` reproduce it.
* **Test on v01.** This handler caches by rank across buyers. B1F correctly loads B's newest order. At step 7, A1F gets B's order for the same price. The reply matches but the origin differs. Both minima end before A1F and pass. The full session and the combined plan fail.

## What changed the verdict?

The first four policies keep all eight independent single-request controls. The last two retain only controls for the aliases in the selected reproductions. A singleton already covered by a control runs once per pass.

| Test policy | FAIL | REVIEW | PASS | Calls if run separately |
| --- | ---: | ---: | ---: | ---: |
| Full original session | 23,056 | 8,842 | 32,972 | 4,028,648 |
| First shortest | 9,274 | 5,423 | 50,173 | 2,460,796 |
| All minima | 9,274 | 5,423 | 50,173 | 2,517,736 |
| Original plus minima | 23,056 | 8,842 | 32,972 | 4,470,544 |
| `focused_trial` on first shortest | 8,215 | 5,423 | 51,232 | 842,556 |
| `minimal_trial` | 8,215 | 5,423 | 51,232 | 918,476 |

* Of the 13,782 lost failures, the first held-out error occurred **2,855 before, 2,341 at and 8,586 after** the training failure position. In addition, 3,419 reviews became passes. Projecting the controls away lost another 1,059 failures.
* Controls alone failed 8,087 comparisons. Restricting analysis to multi-step shortest reproductions with eight passing held-out controls leaves 30,970 comparisons. Full sessions failed 8,954 times and all minima failed 1,187 times.
* All 277 training cases with multiple minima involved interchangeable denials on v05. Their equal detection here need not generalize. All minima cost more than the original in 80 training cases.

## How to audit the comparison

The [selection study](../README.md) crosses 1,024 distinct seven- or eight-call sessions with 14 handlers using [matched pair 1 and its data credits](../../../integrations/oscar_orders/README.md). For each of 4,990 failing combinations, only that handler's observations determine the first failure and the ordered subsequences reproducing it with a clean lead-in. Exhaustive enumeration uses at most 128 sequences, breaking shortest ties by earliest positions. We hash the choices before scoring each on all 13 other handlers. Twenty representative selections also run through the library APIs, including `regression_trial`.

The **64,870 directed comparisons are dependent**. Nine training handlers contribute unequal counts and share sessions. Their failing prefixes give 1,847 distinct handler-prefix pairs. Pooling distinct paths once per training handler and held-out handler gives 117 suites. Original and combined each fail 72 suites, versus 24 for either reduced policy with full controls. [Results](results.json) include per-training-handler counts and all verdict transitions.

Each path starts fresh. Two passes on each build score every step, including the suffix after the training failure. A wrong reply or origin fails. Missing origin evidence requires review unless another step fails. With no control failure, 10,351 original failures would be missed by checking only the last step.

Calls exclude discovery. Separate replay costs count both builds and passes, repeating controls per batch of up to 512 warm paths to stay within 6,144 calls per pass. The actual held-out comparison reuses 15,336 distinct handler-path results across policies, spending 439,680 history calls. A [second scorer](oracle.py) invokes the native handlers directly and checks each cell, verdict counts, transitions and costs. `--check` also compares the regenerated snapshot byte for byte.
