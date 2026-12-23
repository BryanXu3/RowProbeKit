"""Post-hoc local check for the known recent-order fault. Does not rescore the original plans."""

import argparse
import sys
from collections import Counter
from itertools import product
from pathlib import Path

from rowprobekit import HistoryTrial, canonical
from rowprobekit.history_spec import MAX_CALLS, MAX_PATHS

from .adapter import make_trial
from .business import COHORTS, Sample, asset, capture, ensure
from .study import handcheck, write_new

CONTROL, CANDIDATE = "v12", "v06"
FIXED = ("A1F", "A2F", "A1F", "A1F")
ALTERNATE = (*FIXED[:3], "A2F")
LENGTHS = range(1, 5)
FIELDS = tuple(f"{code}_{mode}_fail" for code in (CONTROL, CANDIDATE) for mode in ("reply", "full"))


def batches(pair):
    """Keep all eight automatic cold controls in every batch. Never split a sequence."""
    plan = make_trial(pair).plan
    ids = [step["id"] for step in plan["steps"]]
    ensure(len(ids) == 8, "Expected eight steps")
    paths = []
    calls = len(ids)
    for length in range(2, 5):
        for path in product(ids, repeat=length):
            if calls + length > MAX_CALLS or len(ids) + len(paths) >= MAX_PATHS:
                yield HistoryTrial({**plan, "paths": paths})
                paths = []
                calls = len(ids)
            paths.append(list(path))
            calls += length
    if paths:
        yield HistoryTrial({**plan, "paths": paths})


def _measure(pair, shop, trial, *, reset=False):
    """Compare each path with the ledger, checking both passes before counting it once."""
    cold = sum(len(path) == 1 for path in trial.paths)
    cost = Counter(
        cold_calls_per_version=2 * cold, multi_step_calls_per_version=2 * (trial.calls_per_pass - cold)
    )
    logs = {}
    for code in (CONTROL, CANDIDATE):
        log, counts = capture(trial, code, shop, reset)
        ensure(counts["calls"] == counts["planned"], "Incomplete path")
        cost[code + "_selects"] = counts["selects"]
        logs[code] = log
    reports = trial.assess_both(logs[CONTROL], logs[CANDIDATE])
    n = len(trial.paths)
    ensure(reports["full"]["summary"]["before"]["all"]["pass"] == n, "Unverified control")
    rows = {}
    for i, path in enumerate(trial.paths):
        flags = {}
        for code, log in logs.items():
            first, second = log["runs"][i], log["runs"][n + i]
            ensure(first["path"] == second["path"] == list(path), "Changed sequence")
            ensure(first["results"] == second["results"], "Passes disagree")
            verdicts, events = handcheck(pair, {"runs": [first]})
            ensure(not events["missing_origin"] and not events["unavailable"], "Incomplete evidence")
            if code == CONTROL or len(path) == 1:
                ensure(verdicts["full"] == "pass", "Control or cold read failed")
            for mode, verdict in verdicts.items():
                if code == CANDIDATE:
                    ensure(reports[mode]["paths"][i]["gate"] == verdict, "Ledger and library disagree")
                flags[f"{code}_{mode}_fail"] = int(verdict == "fail")
        before, after = (log["runs"][i]["results"] for log in logs.values())
        flags["first_difference"] = next(
            (step for step, (a, b) in enumerate(zip(before, after, strict=True), 1) if a != b), 0
        )
        ensure(bool(flags["first_difference"]) == bool(flags["v06_full_fail"]), "Unexpected difference")
        rows[path] = flags
    return rows, cost


def _summary(rows):
    return {"paths": len(rows), **{field: sum(row[field] for row in rows) for field in FIELDS}}


def sweep(pair, shop):
    seen = {}
    cost = Counter()
    count = 0
    for trial in batches(pair):
        count += 1
        rows, charges = _measure(pair, shop, trial)
        cost.update(charges)
        for path, flags in rows.items():
            if path in seen:
                ensure(len(path) == 1 and seen[path] == flags, "Unexpected duplicate")
            seen[path] = flags
    by_length = {}
    for length in LENGTHS:
        rows = [flags for path, flags in seen.items() if len(path) == length]
        ensure(len(rows) == 8**length, "Incomplete search")
        by_length[str(length)] = _summary(rows)
    # Python's min retains the first tied path in the frozen declaration order.
    shortest = min((p for p, row in seen.items() if row["v06_full_fail"]), key=len, default=())
    return {
        "batches": count,
        "unique_paths": len(seen),
        "by_length": by_length,
        "shortest": list(shortest),
        "cost": dict(cost),
    }


def _fixed_trial(pair, *paths):
    return HistoryTrial({**make_trial(pair).plan, "paths": [list(path) for path in paths]})


def confirm(pair, shop):
    """Fresh sessions for both known final steps, with and without a reset between calls."""
    trial = _fixed_trial(pair, FIXED, ALTERNATE)
    result = {}
    for mode, reset in (("reset_each_step", True), ("continuous", False)):
        rows, cost = _measure(pair, shop, trial, reset=reset)
        result[mode] = {
            "cold": _summary([row for path, row in rows.items() if len(path) == 1]),
            "examples": [{"path": list(path), **rows[path]} for path in (FIXED, ALTERNATE)],
            "cost": dict(cost),
        }
    return result


def repeat_fixed(sample, shop, group):
    cost = Counter()
    cold, sequences = [], []
    for position in range(1, len(sample.cohorts[group]) + 1):
        pair = sample.pair(group, position)
        rows, charges = _measure(pair, shop, _fixed_trial(pair, FIXED))
        cost.update(charges)
        sequences.append(rows.pop(FIXED))
        cold.extend(rows.values())
    return {
        "pairs": len(sequences),
        "cold": _summary(cold),
        "continuous": _summary(sequences),
        "cost": dict(cost),
    }


def evaluate(sample, shop):
    pair = sample.pair("regular", 1)
    return {
        "post_hoc": True,
        "passes": 2,
        "regular_pair_1": sweep(pair, shop),
        "independent_replay": confirm(pair, shop),
        "fixed_path": list(FIXED),
        "groups": {group: repeat_fixed(sample, shop, group) for group in COHORTS},
    }


def _describe(replay):
    print("已知结果后的补测 · 原 88 次计划仍为 8/9 · 常规第 1 对，含来源检查")
    for mode, label in (("reset_each_step", "逐步重置"), ("continuous", "连续查询")):
        for row in replay[mode]["examples"]:
            difference = row["first_difference"]
            detail = f"第 {difference} 步首次不同" if difference else "两版一致"
            print(
                label,
                " → ".join(row["path"]),
                f"· 异常路径 v06 {row['v06_full_fail']}/1，v12 {row['v12_full_fail']}/1 · {detail}",
            )


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # Argparse can echo private arguments on invalid input.
        self.exit(2, "请单独使用 --check、--demo 或 --write 新文件。\n")


def main(argv=None):
    parser = _Parser(description=__doc__, allow_abbrev=False)
    out = parser.add_mutually_exclusive_group(required=True)
    out.add_argument("--demo", action="store_true", help="Replay only the two known examples")
    out.add_argument("--check", action="store_true", help="Recompute all counts against revisit.json")
    out.add_argument("--write", type=Path, metavar="FILE", help="Write all counts to a new file")
    args = parser.parse_args(argv)
    try:
        if args.write and (args.write.exists() or args.write.is_symlink()):
            raise FileExistsError
        sample = Sample()
        shop = sample.open()
        if args.demo:
            replay = confirm(sample.pair("regular", 1), shop)
            ensure(
                canonical(replay) == canonical(asset("revisit.json")["independent_replay"]), "Changed demo"
            )
            _describe(replay)
            return 0
        result = evaluate(sample, shop)
        if args.check:
            ensure(canonical(result) == canonical(asset("revisit.json")), "Changed counts")
        else:
            write_new(args.write, result)
        _describe(result["independent_replay"])
        sweep_result = result["regular_pair_1"]
        print("常规第 1 对 · 含来源异常路径 / 唯一路径")
        for length, row in sweep_result["by_length"].items():
            print(
                length,
                "步",
                *(f"{code} {row[code + '_full_fail']}/{row['paths']}" for code in (CANDIDATE, CONTROL)),
            )
        print("最短示例", " → ".join(sweep_result["shortest"]))
        print("固定示例", " → ".join(result["fixed_path"]), "· 异常顾客对 / 本组顾客对")
        for group, counts in result["groups"].items():
            row = counts["continuous"]
            print(
                group,
                *(
                    f"{code} {mode} {row[f'{code}_{mode}_fail']}/{counts['pairs']}"
                    for code in (CANDIDATE, CONTROL)
                    for mode in ("reply", "full")
                ),
            )
        print("聚合计数核对通过" if args.check else "已写入新的聚合计数文件")
        return 0
    except ImportError:
        message = "请在已安装 Oscar 示例依赖的独立环境中运行。"
    except OSError:
        message = "请检查本地输入和输出，--write 只接受新文件。"
    except Exception:  # noqa: BLE001 - avoid disclosing raw observations or private paths
        message = "本地补测失败，或实测计数与保存结果不一致。"
    print(message, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
