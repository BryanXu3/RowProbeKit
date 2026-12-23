"""Run a real Oscar query, then write an offline review with four reference decisions."""

import argparse
import json
import sys
from html import escape
from importlib.metadata import version
from pathlib import Path
from tempfile import mkdtemp
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

import rowprobekit as kit  # noqa: E402
from integrations.oscar_orders.business import Sample, asset, capture, ensure, teaching_trial  # noqa: E402
from rowprobekit.history_output import history_documents  # noqa: E402

CASES = (
    ("amount", "v01", "reply", "pass", "只比金额", "两笔同额。仅看回复，这个检查会放过错单。"),
    ("source", "v01", "full", "fail", "再看订单来源", "同一次调用的另一种判定。B 的回复用了 A 的记录。"),
    ("repair", "v12", "full", "pass", "改为分别缓存", "缓存按顾客和顺位区分，这次两笔都与账单一致。"),
    (
        "unknown",
        "v09",
        "full",
        "review",
        "缺少来源时",
        "金额符合预期，但观察器没有给出订单编号，需要复核。",
    ),
)


def run():
    start = perf_counter()
    sample = Sample()
    trial = teaching_trial(sample.pair("matched", 1))
    focus = asset("traces.json")
    row = focus["groups"]["matched"][0]
    ensure(row["digest"] == trial.digest, "Different order plan")
    shop = sample.open()
    ready = perf_counter()
    reference, base = capture(trial, "reference", shop, False)
    reports = {}
    costs = {"reference": base}
    for code in ("v01", "v12", "v09"):
        candidate, costs[code] = capture(trial, code, shop, False)
        reports[code] = trial.assess_both(reference, candidate)
        if code in row:
            for mode, current in reports[code].items():
                expected = {**focus["reports"][row[code][mode]], "plan_sha256": row["digest"]}
                ensure(kit.canonical(current) == kit.canonical(expected), "Replay and receipt disagree")
    end = perf_counter()
    for _, code, mode, check, _, _ in CASES:
        report = reports[code][mode]
        kit.validate_history(report)
        ensure(report["verdict"] == check, "Unexpected replay result")
    stats = {
        "version": kit.__version__,
        "django": version("Django"),
        "oscar": version("django-oscar"),
        "invoices": len(sample.rows),
        "customers": len(sample.bills),
        "setup_ms": round((ready - start) * 1000, 2),
        "trial_ms": round((end - ready) * 1000, 2),
        "calls": sum(c["calls"] for c in costs.values()),
        "selects": sum(c["selects"] for c in costs.values()),
        "summary": costs,
        "plan_sha256": trial.digest,
    }
    ensure(stats["selects"] == shop.selects, "Unexpected query count")
    return reports, stats


def render(reports, stats):
    header = (ROOT / "src/rowprobekit/templates/index.html").read_text(encoding="utf8").split("<title>")[0]
    style = (ROOT / "site/shop-run.css").read_text(encoding="utf8")
    cards = []
    for n, (folder, code, mode, _, title, note) in enumerate(CASES, 1):
        gate = reports[code][mode]["verdict"]
        label = {"pass": "通过", "fail": "失败", "review": "复核"}[gate]
        cards.append(f"""<section class="{gate}">
<h2><small>0{n} · {code}</small><a href="{folder}/index.html">{title}</a><b>{label}</b></h2>
<p>{note}</p><nav aria-label="{title}"><a href="{folder}/index.html">展开报告 ↗</a>
<a href="{folder}/history.json">JSON</a><a href="{folder}/junit.xml">JUnit</a>
<a href="{folder}/summary.md">Markdown</a></nav></section>""")
    metrics = [
        ("实际调用", str(stats["calls"])),
        ("订单 SELECT", str(stats["selects"])),
        ("准备商店", f"{stats['setup_ms'] / 1000:.2f} s"),
        ("查询与核对", f"{stats['trial_ms']:.2f} ms"),
    ]
    numbers = "".join(f"<div><dt>{key}</dt><dd>{value}</dd></div>" for key, value in metrics)
    return f"""{header}<title>本次查单 · RowProbeKit</title><style>{style}</style></head><body>
<header><div><strong>RowProbeKit</strong><span>查单实测 · v{escape(stats["version"])}</span></div></header>
<main><div class="meta">Django Oscar {escape(stats["oscar"])}　/　Django {escape(stats["django"])}　/　SQLite</div>
<h1>两次查单，四份判定</h1>
<p>先查 A 的最新发票，再查 B 的。两笔金额相同。前两份报告共用观测，第三份验证分开缓存，第四份检查缺少记录来源的情形。</p>
<dl>{numbers}</dl>
<div class="cards">{"".join(cards)}</div>
<footer><p>本次从零载入 {stats["customers"]} 位顾客的 {stats["invoices"]} 笔订单，只测试同额组第一对。
参考与三个候选各跑两轮，每轮含两个单步和一条两步路径。计时不含文件保存。<a href="run.json">查看计数</a></p>
<p>数据改编自 Chen, D. (2015) · <a href="https://doi.org/10.24432/C5BW33">Online Retail</a> · UCI ·
<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>。本地适配器包含预置错误，未连接线上商店。</p>
</footer></main></body></html>"""


def prepare(folder=None):
    if folder is None:
        base = ROOT / "artifacts"
        if base.is_symlink():
            raise FileExistsError
        base.mkdir(mode=0o700, exist_ok=True)
        folder = Path(mkdtemp(prefix="orders-", dir=base))
    else:
        folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    return folder


def metadata(stats):
    return json.dumps(stats, indent=2, sort_keys=True) + "\n"


def write(folder, reports, stats):
    for relative, code, mode, _, _, _ in CASES:
        kit.save_history(reports[code][mode], folder / relative)
    with (folder / "run.json").open("xb") as dst:
        dst.write(metadata(stats).encode("utf-8"))
    entry = folder / "index.html"
    with entry.open("xb") as dst:
        dst.write(render(reports, stats).encode("utf-8"))
    return entry


def check_names(folder, names):
    ensure(not folder.is_symlink() and folder.is_dir(), "Expected a local report directory")
    missing = set(names)
    for path in folder.iterdir():
        ensure(not path.is_symlink(), "Unexpected symbolic link")
        if path.name == ".DS_Store" and path.is_file():
            continue
        ensure(path.name in missing, "Unexpected report entry")
        missing.remove(path.name)
    ensure(not missing, "Incomplete report")


def read_local(path, limit):
    ensure(not path.is_symlink() and path.is_file(), "Missing report file")
    with path.open("rb") as src:
        data = src.read(limit + 1)
    ensure(len(data) <= limit, "Report file too large")
    return data


def compare(path, document):
    expected = document.encode("utf-8")
    ensure(read_local(path, len(expected)) == expected, "Report content changed")


def verify(folder, reports, stats):
    """Recreate the exact documents. Timings are bounded observations, not reproducible facts."""
    check_names(folder, ["index.html", "run.json", *(case[0] for case in CASES)])
    raw = read_local(folder / "run.json", 8192)
    recorded = json.loads(raw)
    ensure(isinstance(recorded, dict), "Invalid metadata")
    expected = stats.copy()
    for key in ("setup_ms", "trial_ms"):
        value = recorded.get(key)
        ensure(
            type(value) is float and 0 < value < 86_400_000 and round(value, 2) == value, "Invalid timing"
        )
        expected[key] = value
    ensure(raw == metadata(expected).encode("utf-8"), "Different sample, dependencies or query counts")
    compare(folder / "index.html", render(reports, expected))
    for relative, code, mode, *_ in CASES:
        documents = history_documents(reports[code][mode])
        check_names(folder / relative, documents)
        for name, doc in documents.items():
            compare(folder / relative / name, doc)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--out", type=Path, help="New directory. Default is a fresh folder in artifacts.")
    action.add_argument(
        "--verify", type=Path, help="Repeat the live checks and compare an existing folder, read-only."
    )
    args = parser.parse_args()
    try:
        if args.out is not None and (args.out.is_symlink() or args.out.exists()):
            raise FileExistsError
        reports, stats = run()
        if args.verify is not None:
            verify(args.verify, reports, stats)
            print("复查通过。重新查库后，四份报告、总览与调用计数一致。耗时仅核对格式。")
            return
        entry = write(prepare(args.out), reports, stats)
    except ImportError:
        raise SystemExit(
            "请先安装查单依赖。python -m pip install -r integrations/oscar_orders/requirements.txt"
        ) from None
    except FileExistsError:
        raise SystemExit("请选择一个全新的目录，已有结果不会被覆盖。") from None
    except (OSError, ValueError, RuntimeError):
        if args.verify is not None:
            raise SystemExit("复查未通过。请核对报告内容、目录结构和实验版本。原文件未改动。") from None
        raise SystemExit("未能完成查单。请核对源码、依赖版本与输出位置。") from None
    print("只比金额通过 · 核对来源失败 · 分开缓存通过 · 缺证复核")
    print(f"本次真实调用 {stats['calls']} 次，实际执行 {stats['selects']} 次订单 SELECT。")
    print(entry.resolve())


if __name__ == "__main__":
    main()
