# RowProbeKit

Regression tests for the records behind a tool response. Change one record, replay a sequence of requests, or compare the rows a query actually read.

[Interactive replay](https://bryanxu3.github.io/RowProbeKit/#view=shop&lang=en) · [Python guide](README.en.md) · [中文](README.zh-CN.md) · [Study](https://github.com/BryanXu3/RowProbeKit/tree/main/research/session_boundaries)

## Two orders, one amount

A support agent looks up the latest invoice for customer A, then B. Both orders cost **£75.60**. The shared cache uses the invoice rank as its only key. B gets A's order, even though the amount is right.

[![The same amount appears on two invoices. The returned order belongs to the previous customer.](site/preview.shop.en.png)](https://bryanxu3.github.io/RowProbeKit/#view=shop&lang=en)

The fixture selects 24 pairs with equal totals. For this particular cache and request order, comparing amounts flags **0 of 24** pairs. Checking the returned order ID flags **24 of 24**. [Rotate the buyers](https://bryanxu3.github.io/RowProbeKit/#view=shop&group=rotated&lang=en) to break the equal-total condition, or inspect the [sampling protocol](integrations/oscar_orders/PROTOCOL.md).

## Once a failure is visible, which fault caused it?

Nine deliberately faulty handlers share the same invoice interface. A test can catch every fault and still leave seven of them looking identical. Choose how much of a session the report retains.

| Smallest plan under each objective | Calls | Faults caught | Pairs distinguished |
| --- | ---: | ---: | ---: |
| Detect all, one verdict per session | 14 | 9/9 | 15/36 |
| Distinguish all, one verdict per session | 22 | 9/9 | 36/36 |
| Distinguish all, keep every step | **15** | 9/9 | **36/36** |

The search includes eight required cold controls and sessions of up to eight calls, with zero reset cost. An independent enumerator checks the lower bounds. Local Django Oscar replays verified each step in 4,590 calls. Designing for eight faults at a time caught the omitted fault only **5/9** times. These results apply to the injected handlers.

[Compare two faults](https://bryanxu3.github.io/BryanXu3/?lang=en#minimum) · [Read the proof](research/minimum_replay/) · [Import a history report](research/minimum_replay/INPUT.md)

```sh
# From the main branch with Python 3.11+
python3 -I -S -B research/minimum_replay/run.py
python3 -I -S -B research/minimum_replay/audit.py --deep
```

## Lose just one verdict

The 15-call plan misses one fault and confuses two others if verdict 14 is erased. Requiring every single loss to be safe raises the exact minimum to **20 calls**, or **21** if the existing path must stay. These bounds apply to the nine injected faults under the published reset and logging rules.

[Erase a verdict](https://bryanxu3.github.io/BryanXu3/tools.html?lang=en#faults) · [Check the lower bound](research/missing_verdict/) · [Use your own test matrix](research/missing_verdict/INPUT.md)

## Reproduce a cache regression

Python 3.11 or later. The [SQLite example](examples/cached_orders.py) uses the standard library. Run each command from a checkout.

```sh
PYTHONPATH=src python3 -B examples/cached_orders.py
```

The first run exits with status 1. All nine single requests pass, but eight paths fail when requests share a cache. Put the tenant in the key and repeat.

```sh
PYTHONPATH=src python3 -B examples/cached_orders.py --fixed
```

All 27 paths now pass. For your own tool, start with the [history adapter](project-docs/HISTORY.md) or the [MCP example](integrations/mcp_sdk/README.md).

## What the tests can observe

| Question | Evidence |
| --- | --- |
| Does an unrelated edit change the answer? | [Matched record edits](project-docs/HANDLERS.md) against two builds |
| Did the result come from the expected order? | [Order IDs](integrations/oscar_orders/README.md) recorded at the lookup boundary |
| Were additional rows fetched and discarded? | [Observed read sets](integrations/oscar_reads/README.md) compared with a required and optional scope |
| Does the transport affect the result? | [In-process and MCP stdio traces](integrations/oscar_stdio/README.md) matched call by call |

A correct reply cannot establish which rows were read. Origin checks need a trustworthy observation point. Missing required evidence yields a review. Use controlled data and deterministic, read-only handlers.

## Does transition coverage suffice?

Two suites exercise every ordered pair of eight requests exactly once. Each costs 82 calls per build per pass. Exchanging the last call of two sessions exposes a stale invoice that the first suite missed.

[Compare the two traces](https://bryanxu3.github.io/RowProbeKit/research/session_boundaries/) · [Method and results](https://github.com/BryanXu3/RowProbeKit/tree/main/research/session_boundaries) · [Independent check](https://github.com/BryanXu3/RowProbeKit/blob/main/research/session_boundaries/audit.py)

```sh
python3 -I -S -B scripts/verify.py
# From the main branch, run the study and a separate implementation.
python3 -I -S -B research/session_boundaries/run.py --check
python3 -I -S -B research/session_boundaries/audit.py
```

## Data and license

The Oscar case uses a relabelled extract of D. Chen's [Online Retail](https://doi.org/10.24432/C5BW33), UCI, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Requests and cache faults are test fixtures. The results describe these fixtures and make no finding about Django Oscar or a deployed service.

[MIT license](LICENSE) · [Data transformations and third-party notices](THIRD_PARTY_NOTICES.md)
