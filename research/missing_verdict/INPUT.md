# Audit a measured suite

[erase.py](erase.py) is a standalone Python 3.11+ program for deterministic black-box measurements. It reads a local JSON file and writes JSON to stdout. It does not execute handlers or choose paths. Use an independent expected result to label each call before running it.

A position is critical when obscuring its verdict leaves at least one known fault indistinguishable from a correct implementation, or one pair of known faults indistinguishable from each other. Every call must have executed. If an interruption can change later state, capture the changed sequence separately.

## A five-call example

Run these commands from the repository root.

```sh
python3 -I -S -B research/missing_verdict/erase.py research/missing_verdict/example.json
python3 -I -S -B research/missing_verdict/erase.py research/missing_verdict/example.json --position 4
```

The [example](example.json) contains two reset-delimited sessions and three synthetic fault signatures.

```json
{
  "format": "missing-verdict/suite-v1",
  "faults": ["stale", "swapped", "carry"],
  "clean": ["fixed"],
  "gaps": ["untraced"],
  "paths": [["open", "pause", "resume"], ["open", "switch"]],
  "signatures": {
    "stale": "00101",
    "swapped": "11000",
    "carry": "00?11",
    "fixed": "00000",
    "untraced": "??0?0"
  }
}
```

Only position 4 is critical. The `stale` and `carry` columns disagree there. At position 3, `carry` is already unknown. Counting that cell as a pass would invent a second disagreement and create a false guarantee. After erasing position 4 all three faults remain detected, but only two of the three fault pairs can be told apart.

## Input rules

- Each nested path is a separate fresh session. Flatten the paths in their supplied order to read positions, starting at one. The same request can repeat. If the same full session was measured more than once, supply each occurrence and its corresponding verdicts. Every occurrence costs its full length.
- Each column has one character per invocation. `0` means a confirmed pass, `1` a confirmed failure and `?` missing evidence. The latter can never distinguish a pair, even when the other column contains a failure.
- `faults` names the columns that must be identified. `clean` controls may contain only `0`. `gaps` controls may contain only `0` or `?`. Both control lists may be empty. The implicit correct implementation, named `<all-pass>` in the output, is always included. Controls validate the measurement contract and do not become extra fault hypotheses.
- Supply exactly the six fields above and exactly one signature for each named column. Duplicate JSON keys and repeated column names are rejected. Names and step identifiers use 1–80 ASCII letters, digits, dots, underscores or hyphens.
- Files are limited to 16 MiB, 1–64 fault columns, 128 total columns and 1–6,144 calls. These are evaluator limits. Your replay harness may require shorter paths or forbid repeated sessions.

## Understanding the result

The default output includes baseline detection and fault-pair separation, a histogram of known disagreement counts, the pairs with zero or one witness, and a summary across possible losses. `minimum_distance` counts only known opposite outcomes. If the minimum is d > 0, every loss set of at most d − 1 additional positions is tolerable. If d = 0, `guaranteed_erasures` is null because the complete supplied matrix is already ambiguous.

Use `--all` for a row per position or `--position N` for one row. Each shows the session, local step, request, missed versions and unresolved fault pairs. The two worst-case counts in the summary are minimized separately and may occur at different positions. No distribution of lost calls is assumed.

`--require-safe` checks **every** position, including when only one is printed. Exit status is 0 on success, 1 if this option is present and at least one position is unsafe, or 2 for an invalid input or command. A reported guarantee is conditional on the supplied measurements. The evaluator cannot authenticate the measurements, verify a reset or diagnose a new cause.

## Reuse earlier RowProbeKit measurements

The evaluator accepts the [minimum-replay step matrix](../minimum_replay/INPUT.md). Without a selection it evaluates all rows in file order. To audit the actual solution, pass a step-level solver result with `--selection`. Required paths must be present and signatures must match their measured rows. A single whole-session verdict has insufficient information for this analysis.

```sh
python3 -I -S -B research/minimum_replay/solver.py research/minimum_replay/steps.json > selected-steps.json
python3 -I -S -B research/missing_verdict/erase.py research/minimum_replay/steps.json --selection selected-steps.json
```

For the published follow-up, select `nominal`, `robust`, `lexicographic`, `extension`, `repeat` or `neighbor` with `--plan`. The evaluator recomputes the outcomes from each plan's signatures and paths. It ignores the recorded per-position answers.

```sh
python3 -I -S -B research/missing_verdict/erase.py research/missing_verdict/results.json --plan nominal --all
python3 -I -S -B research/missing_verdict/erase.py research/missing_verdict/results.json --plan robust --require-safe
```

[Results](README.md) · [Design](DESIGN.md) · [Search and proof](METHOD.md)
