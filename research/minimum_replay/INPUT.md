# Choose a suite from your own measurements

[solver.py](solver.py) is a single-file Python 3.11+ tool. It reads offline JSON and emits a JSON plan to standard output. It does not import a handler or execute a path. Give it measurements from deterministic fresh sessions with an independent expected result. Preserve the exact reset boundaries when replaying a selection.

## Try a small example

From the repository root, [example.py](example.py) runs a local synthetic catalog with two equally priced items, a pause, three seeded bugs, one clean control and a version missing its source. It captures all 39 sessions through length three with `HistoryTrial`, then converts and solves the reports in memory.

```sh
python3 -I -S -B research/minimum_replay/example.py
python3 -I -S -B research/minimum_replay/example.py --matrix > display-matrix.json
python3 -I -S -B research/minimum_replay/solver.py display-matrix.json --goal diagnose --require-all
```

The selected plan costs eight calls. It retains three singleton controls and adds `blue red` and `blue pause red` in separate sessions. An application using only the final verdict of each session can request `example.py --level path --matrix`.

## Write a matrix

This complete input gives the two faults opposite step-level outcomes. Their whole-session verdict would be the same. A mandatory cold control is retained even though it exposes neither fault.

```json
{
  "format": "minimum-replay/matrix-v1",
  "level": "step",
  "faults": ["stale", "swapped"],
  "clean": ["fixed"],
  "gaps": ["untraced"],
  "paths": [
    {
      "steps": ["cold"],
      "required": true,
      "verdicts": {"stale": "0", "swapped": "0", "fixed": "0", "untraced": "?"}
    },
    {
      "steps": ["open", "switch"],
      "required": false,
      "verdicts": {"stale": "10", "swapped": "01", "fixed": "00", "untraced": "0?"}
    }
  ]
}
```

A verdict string uses `0` for a confirmed pass, `1` for a confirmed failure and `?` for inconclusive evidence. At level `path` supply one character per column and row. At level `step` supply one character per invocation, in order. For a whole-path verdict, a failure overrides a review, and a review overrides a pass. The solver never infers a pass from a missing cell.

- **Faults** are the columns to detect and distinguish. A detection needs at least one `1`. A pair separates only where one column has `1` and the other has `0` at the same position. A `?` on either side supplies no distinction there.
- **Clean controls** must contain only `0`. **Gap controls** may contain `0` or `?`. Both lists may be empty. Both roles are validated and reported but do not add optimization requirements. To retain a specific evidence-gap example, mark its row required.
- **Paths** are ordered arrays of step identifiers. Repeated steps within a path are allowed. Duplicate paths are rejected. Each row must explicitly declare a Boolean `required` and exactly one verdict for every column. Required rows appear first in input order. Optional paths follow in ascending order of length and then lexical step tuple.

All six top-level fields are required. Unknown fields and duplicate JSON keys are rejected. Identifiers use 1–80 ASCII letters, digits, underscores, dots or hyphens. Column names must be unique across roles. The input is limited to 16 MiB, 1–64 faults, 128 total columns, 1–100,000 paths and 1–4,096 steps per path. These parser limits are independent of the smaller RowProbeKit harness limits.

## Convert existing RowProbeKit reports

[from_history.py](from_history.py) accepts a separate redacted history report for each version on the **same** fixed schedule. Use `--fault`, `--clean` and `--gap` repeatedly as needed. A fault name comes from the report's `after` build ID. For example, given four reports in the current directory, run the following commands.

```sh
python3 -I -S -B research/minimum_replay/from_history.py --level step \
  --fault stale.json --fault swapped.json --clean fixed.json --gap untraced.json > measured.json
python3 -I -S -B research/minimum_replay/solver.py measured.json --goal diagnose --require-all
```

The converter checks the library report schema and summaries, a common reference build, plan digest, suite, steps and path order. It rejects output-only reports, incomplete calls, an unverified reference, or unequal verdict cells across the two passes. Missing sources can remain explicit reviews. All cold controls become mandatory. Redacted reports can establish internal consistency only. Keep the raw captures privately if you need to check event equality or provenance.

## Objectives, budgets and output

- `--goal detect` maximizes the number of detected faults.
- `--goal diagnose` is the default. It maximizes detection count first, then the number of separated unordered fault pairs. This prevents the all-pass pattern from impersonating a successfully detected fixture.
- Equal objective scores prefer lower total cost, then fewer sessions, then the earliest sorted optional paths. The default cost equals the total number of invocations. `--reset-cost N` adds a nonnegative integer surcharge to **every** selected session, including the first and all required rows. `--budget N` is an inclusive upper bound on that combined cost.

The result includes `paths`, `calls`, `sessions`, `cost`, `signatures`, `missed`, `unresolved` pairs and columns requiring `reviews`. Read each signature in output path order. Split step-level strings at the listed path lengths. A plan is `complete` when every fault is detected and, for diagnosis, every pair is separated. A partial result is optimal for the supplied evidence and cap. An empty selection is possible if nothing is required and no usable observation fits.

For example, at a cap of 21 calls the published session matrix returns nine detections and 35 separated pairs. The solver chooses a 20-call plan because the extra unit cannot improve either score.

```sh
python3 -I -S -B research/minimum_replay/solver.py research/minimum_replay/matrix.json --budget 21
```

Exit status is 0 for an exact answer, 1 for a partial answer when `--require-all` is present, and 2 for invalid input, an unaffordable required set, or an exhausted search limit. The default limits are 100,000 retained masks and 5,000,000 visited dynamic-programming transitions. `--max-states` and `--max-work` adjust these limits. Stopping at either limit yields no approximate plan. State growth can be exponential. An exact result is only as useful as the measurements and candidate paths supplied to it.

From Python, place the solver's directory on the import path and reuse an uncapped search across budgets.

```python
from solver import Matrix, load, search

table = Matrix.parse(load("measured.json"))
frontier = search(table, goal="diagnose", reset_cost=0)
winner = frontier.best()
print(winner["paths"], winner["missed"])
print(frontier.best(budget=winner["cost"])["separated"])
```

[Protocol and optimality proof](PROTOCOL.md) · [Measured order-query example](README.md)
