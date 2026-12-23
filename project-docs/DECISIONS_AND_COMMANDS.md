# 接入自己的查询与复算结果

[连续调用](HISTORY.md) · [查询验证与接入](HANDLERS.md) · [发布复核与权限清单](RELEASE.md) · [接入对照与漏检](../experiments/dropin/README.md)

[返回文档入口](README.md) · [打开实验台](https://bryanxu3.github.io/RowProbeKit/) · [读一次完整的调用](PROJECT_GUIDE.md) · [结果复核](VERIFICATION.md)

以下命令在源码根目录运行，采用 macOS 或 Linux 的终端写法。核心、两种零售实验和静态页面使用 Python 3.11+ 与标准库。页面本身只需浏览器。安装依赖、重新取上游数据与打开站外文献是单独的联网动作。

## 先选一个起点

| 手上已有的东西 | 从这里开始 | 得到什么 |
| --- | --- | --- |
| 查询会使用缓存或长连接 | [连续调用](HISTORY.md) 或 `run.py init --history` | 从空状态开始的单步、保留状态的顺序、两轮记录 |
| 已有函数，想观察应用取到了哪些行 | [SQLite 处理器](HANDLERS.md) 或 `run.py init --sqlite` | 可修改的业务函数、两轮取行记录 |
| 已有同号订单和合法状态变化 | [租户练习](https://bryanxu3.github.io/RowProbeKit/#view=report&sample=tenant-first&case=order-02&probe=base) | 换序对照、未命中和行移除结果 |
| 要把检查结果写进评审记录 | `run.py explain 文件 --lang zh` | 经过结构校验的 Markdown 和原结论对应的退出码 |
| 只有一个问题，想看为什么会漏掉 | [实验台](https://bryanxu3.github.io/RowProbeKit/#view=lab&pair=pair-08&test=base) | 具体 SQL、三组结果、可复制的重放命令 |
| 一个按 ID 取值的函数 | [生成测试](https://bryanxu3.github.io/RowProbeKit/#view=builder) 或 `run.py init` | 可更换候选实现的 Python 文件 |
| 几条可能冲突的合成记录 | [顺序轮换](../examples/order_sweep.py) | 两个实现对多种顺序和独立编辑的响应 |
| 审核已有授权是否完整覆盖一项请求 | [权限预览](../examples/grants.py) | 同行完整匹配与跨行拼接的差异 |
| 需要验证允许、拒绝和选中行 | [库存](../examples/stock.py) | 业务结果、明确拒绝、行记录分别计数 |
| 已有契约和两份采集 | `run.py check` | 退出码、HTML、JSON、JUnit XML |
| 只有一份报告 | [回归报告](https://bryanxu3.github.io/RowProbeKit/#view=report) → 打开报告 | 本机查看和核对汇总。报告不含重跑需要的业务值 |

### 路径 A　从浏览器到自己的单元测试

1. 选“会员等级”，保持两条记录的初始值为 `silver`，变更值为 `gold`。选“取末行”。图中“甲 → 乙”表示先插入甲，再插入乙。每次都按甲的编号查询。只改乙后，错误实现会把甲的等级报成 `gold`。
2. 点“看代码”。`candidate` 只读传入的字典。字段名和合成值会保留在文件中。页面的表格是三种内置规则的**试算**。页面不会运行 Python，也没有读取你的应用。
3. 把下载的 `test_rowprobe.py` 放在源码根目录执行。若浏览器为重名文件添加了序号，按实际文件名调整命令。已有安装时，在文件所在目录运行 `python3 -B test_rowprobe.py` 即可。

```sh
PYTHONPATH=src python3 -B test_rowprobe.py
```

默认故障返回 1。第二行打印 HTML 路径。打开报告，检查 `order-01` 的 `other-02` 和 `target`，再切到 `order-02`。两种顺序各 3 个条件，两版各复测 2 轮，共 24 次调用。脚本每次直接运行在 `artifacts/` 下新建子目录。把 `candidate` 改为 `return {FIELD: rows[key][FIELD]}`，在不改预期的前提下再跑一次，应退出 0。

把这份文件接入常规单测时执行下面的命令。此模式只断言，不写报告。

```sh
PYTHONPATH=src python3 -B -m unittest discover -s . -p test_rowprobe.py
```

现在可以把函数体接到自己的查询。应从当次的隔离记录中取值。真实业务可能需要多个字段共同推导答案，此时要把 `expected` 和 `changed` 也改成业务方约定的完整对象。把程序第一次吐出的值填作预期，会让原先就存在的错误变成标准答案。

### 路径 B　从 CLI 生成另一份练习

```sh
python3 -B run.py --version
python3 -B run.py init --out rowprobe-starter
PYTHONPATH=src python3 -B -m unittest discover -s rowprobe-starter
```

这个模板有两件放在同一提货点的包裹。先跑正确实现，再把 `CANDIDATE` 从 `by_tracking_id` 换成 `by_depot`。在出错测试中确认 `INVARIANT_CHANGED` 和 `RESPONSIVE_STUCK`，最后恢复正确的查找键。模板的默认行为不落盘。按注释启用 `save_report` 后，可保留对照结果。

### 路径 C　只用归档的合成数据复核一次版本升级

```sh
work="$(mktemp -d)"
echo "$work"
python3 -B run.py demo --out "$work/orders"
python3 -B run.py check "$work/orders/contract.json" "$work/orders/v1.json" "$work/orders/v2.json" --out "$work/candidate"
echo "$?"
python3 -B run.py check "$work/orders/contract.json" "$work/orders/v1.json" "$work/orders/v2-fixed.json" --out "$work/repaired"
echo "$?"
```

上面的两个退出码预期依次为 1、0。交互终端可逐条执行。启用遇错即停的脚本需要显式检查第一个预期失败。`demo` 成功仅表示样例生成成功。`check --json` 在标准输出给出结构化报告，退出码语义不变。`demo` 目录下还有原始合成采集，分享时只挑需要的结构化报告。

### 路径 D　把一个多租户用例接进测试套件

从[三条输入](../examples/tenants.keys.json)和[逐行状态变化](../examples/tenants.edits.json)开始。在新的目录中保存报告，私有测试和报告应放在不同位置。

```sh
python3 -B run.py query examples/tenants.keys.json --edits examples/tenants.edits.json \
  --method first --no-match --presence --rotate --out tenant-first --test test_rowprobe_sqlite.py
python3 -B run.py explain tenant-first/report.json --lang zh --limit 2
PYTHONPATH=src python3 -B -m unittest test_rowprobe_sqlite
```

第一次执行这三条命令，预期都会退出 1。打开生成的 `test_rowprobe_sqlite.py`，将 `METHOD = "first"` 改为 `METHOD = "exact"`。再执行第三条，确认通过。用代码里的 `candidate(db, request)` 替换示例实现即可测试自己的函数。可用 `PYTHONPATH=src python3 -B test_rowprobe_sqlite.py --check-only --lang zh` 直接检查这个文件。直接运行脚本并省略 `--check-only` 会生成报告，单元测试模式只断言。标准 unittest 只表达测试成败，要保留待复核的退出码应直接运行脚本或 CLI。

| 选项 | 使用前要确认 |
| --- | --- |
| `--omit a b` 或 `--keep-all` | 对内置的首行、取回再过滤方法调整查询条件。依赖同伴的方法只调整对子查询的限制 |
| `--no-match` | 合法会话下，完整键不存在时应明确拒绝且取回零行。终端显示实际覆盖的字段位置 |
| `--presence` | 无关记录消失时目标的结果应保持不变 |
| `--rotate` | 对每个循环写入顺序重复全部检查。总条件数不超过 1,024，轮换不会自动枚举所有排列 |
| `--edits FILE` | 每条记录提供一次符合业务约束的单列变化，整个文件为合成测试输入 |
| `--test FILE` | 使用全新 `.py` 文件名。脚本会包含所选合成输入与变化值，和结构报告分开保存 |

`report-v3` 在开启 `track_fetches` 的用例中记录 `expected_rows`。每个条件包含两个按轮次排列的 `fetches` 位置。`null` 表示缺调用，只有 `status` 表示没有行观测，`count=0` 且 `complete=true` 表示完整观测到零行。`matched` 和 `other` 是去重的已知键数，`unknown` 是身份不明的交付行次。更多例子见[从判定追到两次观测](HANDLERS.md)。

### 路径 E　复核一条需要两次预热的查询

先逐行运行前三条。原计划和只改预约编号的补测都放过了 `c09`，只改办公室触发故障。最后两行根据同一组私有输入生成报告，再同时核对原始输入与脱敏报告。返回码依次为 0、0、1、1、1。

```sh
PYTHONPATH=src python3 -B -m experiments.histories.case short --lang zh
PYTHONPATH=src python3 -B -m experiments.histories.case ref --lang zh
PYTHONPATH=src python3 -B -m experiments.histories.case office --private private-history --lang zh
python3 -B run.py history private-history/plan.json private-history/before.json private-history/after.json --write-lock private-history/inputs.lock.json --out history-office --lang zh
python3 -B run.py history private-history/plan.json private-history/before.json private-history/after.json --expect-lock private-history/inputs.lock.json --verify history-office/history.json --lang zh
```

`coverage history-office/history.json` 列出已安排与已观测的六类前缀。按原始计划的某个字段补测时，运行 `python3 -B run.py coverage experiments/histories/plan.json --vary office --extend repeat --budget 24 --lang zh`。未加 `--out` 只预览，不会产生新计划。与授权复核里衡量测试关联情况的指标分开看。详情见[覆盖与补测](HISTORY.md)。

## 哪些条件该写进契约

**先把业务请求固定下来。** 最小的查询应有一组初始预期，一组不该改变响应的编辑，以及一组应该改变响应且给出新预期的编辑。撤权测试按实际业务添加。把可能改变答案的因素放进测试夹具，不能把“这次应该失败”等提示塞进工具参数。

- `check_pair` 固定两个同值对象之间的一次编辑。即使提供更多记录，它只修改所指的两条，且不改变插入顺序。
- `check_records` 接受 2 到 31 条记录。初始状态可以不同。用 `alternate` 提供一个对每条记录都有效的新值，或用 `alternates` 为每个原始 ID 提供新值，两者只选一种。某个值与本行初始值没有区别时，测试准备会被拒绝。
- `other-02` 始终指最初排第二的记录。目标位置没有对应的 `other` 编辑。`order-03` 把初始序列向左循环移动两位。默认做 n 种顺序，每种有原始条件、n−1 个独立编辑和 1 个目标编辑，两版共 4n(n+1) 次调用。这个预算没有遍历 n! 种排列。如果先后顺序本身有业务意义，请使用 `rotate=False` 或自定义契约。
- [同步与异步采集器](../src/rowprobekit/record.py)运行整套条件一轮，再按同样顺序复测。它们会复制参数并冻结每次响应。回调负责重建数据库、缓存、时钟和授权上下文。异步接口也按序等待。回调需要自己设置超时、清理资源，不能把有副作用的生产函数接进复测。
- [契约与采集校验](../src/rowprobekit/spec.py)使用大小写敏感的 ID。首字符是英文字母，其后仅限英文字母、数字、连字符与下划线，最长 48 个字符。每版最多 1,024 个条件，包括自动添加的 `base`，每个条件计划两次调用。单份输入最多 8 MiB，JSON 嵌套最多 24 层。整数绝对值不得超过 2⁵³−1。金额小数请用固定格式字符串或最小货币单位整数，日期用字符串。数组保留顺序，布尔值与整数严格区分。

### 使用权限预览检查

[完整示例](../examples/grants.py)和[业务前提](../experiments/entitlements/BRIEF.md)都在仓库内。把自己的只读查询封装成 `preview(rows, request, reviewer_active)`。只有诊断环境明确给出无数据的业务拒绝才返回 `None`，获准查询则交付原始字典 `{"covered": True}` 或 `{"covered": False}`。必须保留意外多出的键。超时不能写成 `None`，不确定的结果请用较底层的 `capture` 和 `unavailable` 表示。

`check_grants` 的 `request` 和 `alternates` 都必须包含 `subject`、`app`、`feature`、`field`、`action`、`region`。每个值是非空、最长 256 字符的合成文本。每一对原值与备选值必须不同。默认使用给出的代号和合成角色，假设这些组合都是合法测试输入。如果应用对组合或取值有额外校验，需要先按该应用重建夹具。只有业务要求严格字面相等、大小写变化与移位后的字段代号仍然是合法输入时，才启用 `literal_edits=True`。

```sh
PYTHONPATH=src python3 -B examples/grants.py
PYTHONPATH=src python3 -B -m experiments.entitlements.replay --check
PYTHONPATH=src python3 -B -m experiments.entitlements.followup --check
PYTHONPATH=src python3 -B -m experiments.entitlements.universe --check
```

第一条比较两个版本，后三条分别复算最初结果、已知错误的回归、有限输入域的枚举。查看[结果、调用预算和假设](../experiments/entitlements/README.md)。

### 一个带选中行证据的可运行例子

这里用内存中的记录模拟查询层。选择器先给出键和记录，投影函数只看记录内容。行证据取自真正被选中的键。两个版本都能返回原始的“已送达”，仅候选版会越过目标记录。

```python
from rowprobekit import bind_fixture, capture, compare, ok

seed = {"a": "delivered", "b": "delivered"}
edits = {"other": "b", "own": "a"}
spec = bind_fixture(
    {
        "format": "rowprobekit/v1",
        "name": "parcel",
        "cases": [
            {
                "id": "delivery",
                "tool": "status",
                "args": {"key": "a"},
                "expect": {"state": "delivered"},
                "sources": ["a"],
                "probes": [
                    {"id": "other", "kind": "invariant"},
                    {"id": "own", "kind": "responsive", "expect": {"state": "pending"}},
                ],
            }
        ],
    },
    {"rows": seed, "edits": edits, "new_value": "pending"},
)


def build(version, select):
    def observe(case, probe, tool, args):
        rows = seed.copy()
        if probe in edits:
            rows[edits[probe]] = "pending"
        selected = select(rows, args["key"])
        return ok({"state": rows[selected]}, sources=[selected])

    return capture(spec, version, observe)


baseline = build("v1", lambda rows, key: key)
candidate = build("v2", lambda rows, key: next(reversed(rows)))
report = compare(spec, baseline, candidate)
print(report["verdict"])
print(report["cases"][0]["after"]["findings"])
```

`base` 已出现 `SOURCE_MISMATCH`。若把行证据错误地写成请求里的 `args["key"]`，即使工具取错行，报告也会给出虚假的匹配。实际项目应在可信的数据访问层记录选中行，保留正确结果集的完整范围。声明 `sources` 时使用精确集合比较，缺一行和多一行都算不符。这里不能量出引擎扫描的页、查询计划检查过的每一行或未采集的旁路读取。

`bind_fixture` 将夹具定义按原始插入顺序编码，计算摘要并返回新契约。再对整个契约计算规范化 SHA-256。两边应在采集时各自绑定实际准备的数据、编辑与顺序。`check_pair` 和 `check_records` 自动做这一步。底层接口允许不绑定，此时指纹只能核对契约。即使绑定成功，也不能独立证明回调实际使用了相同的数据和代码。

## 如何据此决定能否发布

[判定逻辑](../src/rowprobekit/engine.py)先对每个版本分别核对明确预期，再比较两版。下面按日常排查的顺序阅读。

| 现象 | 典型标记 | 下一步 |
| --- | --- | --- |
| 只动无关项后，答案跟着变且不符合预期 | `INVARIANT_CHANGED` | 查关联键、缓存键与重复行 |
| 目标已变，候选仍沿用原值且答错 | `RESPONSIVE_STUCK` | 更新依赖与失效逻辑 |
| 对象多给、少给或内容不符合预期 | `EXTRA_FIELDS`、`MISSING_FIELDS`、`VALUE_MISMATCH` | 核对响应投影及契约的完整对象 |
| 选中记录集有明确差异或缺少记录 | `SOURCE_MISMATCH`、`SOURCE_MISSING` | 核对查询范围，检查采集器 |
| 应允许却明确拒绝，或应拒绝却交付结果 | `UNEXPECTED_DENIAL`、`DENIAL_NOT_ENFORCED` | 分别检查授权和交付边界 |
| 缺复测、上游不可用或两次交付不同 | `MISSING_CALL`、`UNAVAILABLE`、`UNSTABLE` | 重建固定条件，保留已观察到的矛盾 |

**状态分三层。** `verdict` 在每侧概括该版行为。`transition` 描述两侧的关系。`gate` 是这个用例对放行的建议。两版均通过为 `stable`，基准通过而候选失败为 `regression`，反之为 `fixed`，两版均有明确失败为 `persistent`，这里不能断言根因相同。任一侧证据不全，变化标记为 `unresolved`。

**发布只认本次进程的结果。** 候选有确定矛盾时，即使另一次缺失也退出 1。缺证且没有确定的候选问题时退出 3。输入、采集或写文件错误退出 2。只有退出 0 才表明这批用例通过。JUnit 里每个用例对应一个 `testcase`，明确失败是 `failure`，需要复核是 `error`。单看 `summary.candidate` 会漏掉基准不完整导致的复核。

`summary.evidence` 分开计数允许时的输出、应拒绝时的结果、允许时要求的行证据和拒绝时要求的零行证据。每个条件在相关分组中只计一次。行检查与输出检查可以同时出现，不要加成总样本数。

**文件边界。** `check --out` 与 `save_report` 写三个普通文件。只有现有文件能从同目录 `report.json` 用当前版本逐字还原时才会更新。遇到缺文件、手改内容、演示页或目标符号链接将停止。每个任务使用新目录。替换按文件进行，写入错误时尝试恢复，进程崩溃和并发写入无法保证三文件整体原子性。退出 2 后请忽略原有报告。普通报告排除业务值和行标识，但保留公开 ID 与指纹。查看器可以发现部分自相矛盾的数据，不能鉴别来源。原始采集、脚本、输入文件和业务截图均应另行复核。

## 在干净环境中复算

安装包包含测试库、CLI 和报告模板。研究数据、交互实验台和复算脚本保留在源码中。下面先从源码构建 wheel，再从本地目录离线安装。构建依赖需要预先安装或允许访问包索引。

```sh
venv_root="$(mktemp -d)"
python3 -m venv "$venv_root/env"
"$venv_root/env/bin/python" -m pip wheel --no-deps --wheel-dir "$venv_root" .
"$venv_root/env/bin/python" -m pip --disable-pip-version-check install --no-index --no-deps "$venv_root"/rowprobekit-*.whl
"$venv_root/env/bin/rowprobekit" --version
```

源码直接运行不需要安装。若选择在新环境里构建，可安装 `python -m pip install .` 或 `python -m pip install '.[mcp]'`，构建依赖可能需要联网。MCP 示例验证的版本是 [Python SDK 2.1.1](https://pypi.org/project/mcp/2.1.1/)。[适配器](../src/rowprobekit/mcp_sdk.py)只收单段文本 JSON、结构化 JSON 与预期元数据相符的完整成功结果。未验证的结果转为 `unavailable()`。明确业务拒绝需要应用专用适配规则。

### 可移植核验

```sh
python3 -B scripts/verify.py
PYTHONPATH=src python3 -B experiments/retail/replay.py --pair pair-08
PYTHONPATH=src python3 -B experiments/sensitivity/study.py
python3 -B scripts/render.py --check
```

`verify.py` 会跑核心测试、零售回放、顺序实验、权限预览、入门示例和两个预期不同的发布判断。加 `--exhaustive` 还会把三列条件遗漏实验逐项送入 SQLite 和完整比较流程，复跑预约查询的完整两步与三步枚举。默认只根据存档核对 MCP 展示数据。上游大文件没有打包。若要重新选样，按[零售实验说明](../experiments/retail/README.md)准备固定版本的三份上游文件，再用 `python3 -B experiments/retail/prepare.py 数据目录 | cmp - experiments/retail/seed.json` 逐字对比。

### MCP 扩展核验

在已装有 `mcp==2.1.1` 的 Python 环境里运行，查询使用仓库内的合成样本。

```sh
python -I -B scripts/verify.py --mcp
python -I -B scripts/mcp_reports.py --check
python -I -B scripts/pickup_reviews.py --check
```

完整的 SDK 检查包括[订单视图](../experiments/catalog/README.md)、[MCP 联系方式](../integrations/catalog_mcp/README.md)和[图书续借](../integrations/mcp_sdk/README.md)。后两条命令也可单独复算相应报告。

### 更新页面与检查安装包

模板放在 `src/rowprobekit/templates/`。主站额外使用 `site/`。修改后运行 `python3 -B scripts/render.py`，这会重建根目录的 `index.html` 、`project-docs/index.html` 和 `demo/` 内五个展示文件。直接修改生成结果会在重建时丢失。若确需更新 MCP 存档，先核对实验差异，再在具备上述 SDK的环境运行 `scripts/mcp_reports.py` 并重新生成页面。常规检查只传 `--check`。

```sh
python3 -B scripts/render.py --check
python3 -B scripts/check_ui.py --browser chrome
python3 -B scripts/check_ui.py --browser webkit
python3 -B scripts/check_ui.py --browser firefox
node scripts/check_report_reader.mjs
node scripts/check_fetch_reader.mjs
node scripts/check_key_audit.mjs
python3 -I -B scripts/check_history_reader.py
python3 -I -B scripts/check_guide_markdown.py
```

浏览器命令需要预装 Python Playwright 和对应的浏览器。测试使用离线临时会话，在多个视口宽度浏览中英文视图，还会执行从当前源码生成的测试脚本。只对可信源码运行。加 `--screenshots 新目录` 保存截图。

```sh
package_dir="$(mktemp -d)"
uv build --offline --out-dir "$package_dir"
python3 -B scripts/check_release.py "$package_dir"/rowprobekit-*.whl
python3 -B scripts/bundle.py "$package_dir"/*.tar.gz "$package_dir"/*.whl --out "$package_dir/portable.zip"
python3 -B scripts/bundle.py --check "$package_dir/portable.zip"
```

`uv build --offline` 要求本机已有构建工具和缓存。`check_release.py` 依赖 Python 自带的 `venv` 和 `ensurepip`，只验收自己从当前源码构建的可信 wheel。脚本会从临时环境导入包，执行脚手架、核心测试和候选与修复版的 CLI，再将结果与当前源码及演示逐字核对。它不会把包安装到当前环境，也不发布任何内容。

## 订单试验如何选择执行范围

[客服查单](ORDERS.md)会解释同额错单、跨顾客缓存和更新通知。所有命令从源码根目录执行。核心 CLI 使用 Python 3.11 或更新版本。下列输入选择不连接数据库。`pairs` 的默认输出只有统计，`schedule` 展示路径别名和预算。写出的两个文件含私有样本结构，只放在可信目录。

```sh
workdir=$(mktemp -d)
python3 -B run.py pairs examples/reply-pool.json --out "$workdir/pairs.json" --lang zh
python3 -B run.py schedule --budget 40 --out "$workdir/first.json" --lang zh
python3 -B run.py schedule "$workdir/first.json" --budget 44 --out "$workdir/more.json" --lang zh
```

选择器默认保留已有多步路径。只在有意替换原计划时使用 `--replace`。预算包含该版本每一轮的全部单步和多步调用，实际数量可以少于上限。运行参考和候选、每版两轮时，预计总数还要乘四。用 `--require-path north revoked south` 可以在这个演示里要求完整的三步会话。参数可重复。与 `--replace` 同用时仅丢弃以前的多步路径。新必测放不下，命令退出 2，绝不截短。旧的 `coverage --extend` 则根据给定别名追加一种指定变化。

### 在独立环境运行原生订单查询

已安装好项目环境时跳过前三行，直接从 `export` 开始。在下列命令中，`scripts/try_shop.py` 返回 0 表示演示产生四个预期结论。单例 `integrations.oscar_orders` 采用实际业务判定，三条 v01、v12、v09 分别退出 1、0、3。若用 shell 逐条演示，不要让预期的非零状态中断后面的命令。

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r integrations/oscar_freshness/requirements.txt
.venv/bin/python -m pip install mcp==2.1.1 openpyxl==3.1.5
export PYTHONPATH=src
.venv/bin/python -I -B scripts/try_shop.py
.venv/bin/python -B -m integrations.oscar_orders --strategy focused --code v01
.venv/bin/python -B -m integrations.oscar_orders --strategy focused --code v12
.venv/bin/python -B -m integrations.oscar_orders --strategy focused --code v09
.venv/bin/python -B -m integrations.oscar_orders.revisit --demo
.venv/bin/python -B -m integrations.oscar_commits --demo
```

需要交接结果时，第一次指定 `scripts/try_shop.py --out "artifacts/order review"`，之后用 `scripts/try_shop.py --verify "artifacts/order review"`。两者均由同一环境中的 `.venv/bin/python -I -B` 执行。后者只读旧目录，重新查库再比较报告，成功退出 0，不一致退出 1。首次输出目录必须不存在，复核目录要保持原始结构。单次计时只能检查记录格式和范围，不能重现用时。

单例还可以指定 `--group regular --pair 1 --strategy 88 --code v06`。该版本有已知的顺序错误，当前 88 次计划没有触发它，演示会通过。独立的 `revisit --demo` 才展示两个已知复现。添加 `--outputs-only` 时最终退出码按回复决定，终端仍会并列打印两种判断。

### 对照已经保存的研究结果

```sh
.venv/bin/python -I -B scripts/verify.py --oscar --mcp --exhaustive
PYTHONPATH=src .venv/bin/python -B -m integrations.oscar_orders.benchmark --compare-methods --rounds 12
```

`--oscar` 加入真实商店测试和临时结果目录，`--mcp` 加入已安装的官方 SDK，`--exhaustive` 复算全部顺序、订单更新、两线程提交、补发与重投。组合运行可能需要几分钟。耗时会随机器改变，所以另跑基准。若只想检查一张表，见[单项命令表](../integrations/oscar_orders/README.md)。核对原始数据需要额外取得 UCI ZIP 并安装 openpyxl。以上命令不需要启动后台服务器。

### 看一次失败，再修掉它

从项目根目录执行。以下单例采用业务退出码。`0` 表示满足当前约定，`1` 表示有确证的不符，`3` 表示待复核。参数、环境或比对的文件不对时返回 `2`。前两条只变更调用顺序，第一次漏掉的 v13 在新增两步后才能复现。后面三条检查实际取行。

```sh
export PYTHONPATH=src
.venv/bin/python -B -m integrations.oscar_orders --strategy pinned --code v13
.venv/bin/python -B -m integrations.oscar_orders --strategy pinned --code v13 --require-path A2F B1F
.venv/bin/python -B -m integrations.oscar_reads --case mixed --group matched
.venv/bin/python -B -m integrations.oscar_reads --case split --group matched
.venv/bin/python -B -m integrations.oscar_reads --case amount --group matched
```

这五条依次退出 0、1、1、0、3。执行第一、二条时，可以加 `--out` 指向新目录，查看脱敏的独立报告。[必测维护](../integrations/oscar_orders/REGRESSION.md)解释两个同为 8/9 的计划为什么遗漏不同错误。[随机对照](../integrations/oscar_orders/CONDITIONAL.md)说明为什么按授权顺序控制。

### 复查原生列表和精简字段的改动

以下三条命令实际访问原生模板及其本地变体。第一条跑小样本，后两条分别检查全量的批量版本与批量精简版本。前一版只有订单范围正确，字段仍多取了 19 个。后一版两项均通过。依次退出 0、1、0。

```sh
export PYTHONPATH=src
.venv/bin/python -B -m integrations.oscar_page --demo
.venv/bin/python -B -m integrations.oscar_page.fields --case batched
.venv/bin/python -B -m integrations.oscar_page.fields --case lean
```

在[明细字段](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=fields&method=lean)导出 `shop-columns-lean.json`。把它放在当前工作目录，再执行 `PYTHONPATH=src .venv/bin/python -B -m integrations.oscar_page.fields --case lean --verify shop-columns-lean.json`。也可以把文件名换成其实际路径。`--verify` 会重新运行对应方案。选择批量版时同时把方法名和文件名换成 `batched`，复算一致后仍按业务判定退出 1。

完整检查和重新计时分开。`--check` 验证复现，包括预期失败。下列核对和演示均应退出 0。最后两条需安装 `mcp==2.1.1` 并使用 POSIX 环境。

```sh
export PYTHONPATH=src
.venv/bin/python -B -m integrations.oscar_page --check
.venv/bin/python -B -m integrations.oscar_page.fields --check
.venv/bin/python -B -m integrations.oscar_reads --check
.venv/bin/python -B -m integrations.oscar_stdio --demo
.venv/bin/python -B -m integrations.oscar_stdio --check
```

要在当前机器重新计时，分别运行上述 `oscar_page`、`oscar_page.fields` 和 `oscar_stdio` 的 `--benchmark` 模式。详见[原生页面](../integrations/oscar_page/README.md)、[取行](../integrations/oscar_reads/README.md)、[子进程 MCP](../integrations/oscar_stdio/README.md)。
