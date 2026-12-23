# 从一张取书单开始测已有查询

[连续调用](HISTORY.md) · [打开查询验证](https://bryanxu3.github.io/RowProbeKit/#view=builder&mode=sqlite) · [看同一组 MCP 调用](https://bryanxu3.github.io/RowProbeKit/#view=release&pickup=filter) · [只读函数示例](../examples/sqlite_service.py) · [代码入口](../src/rowprobekit/sqlite_handler.py)

想象你负责复核图书馆的取书工具。有人把 SQL 中的取书号条件移到了 Python，理由是“调用方收到的状态一样”。应当接受这个改动吗？

先看业务边界。北区账号 A 查询 Q3。允许请求只能把 Q3 对应的记录取到应用里，撤权请求必须明确拒绝，而且不应该取回业务行。这是本练习提前写下的要求。若真实服务允许一次读取整批数据再聚合，就得为它重写允许集合和期望。

![同一条 Q3 查询的输入、Python 实际拿到的两行和最终回复](../site/preview.query.png)

## 先把失败复现出来

在源码目录逐条执行。使用 Python 3.11 或更高版本，第一次体验不用安装依赖。下面命令分别写到独立目录，打开对应的 `index.html` 即可。第一条退出 1 是为了展示明确的回归。

```sh
python3 -B run.py query --out pickup-wide
python3 -B run.py query --method exact --out pickup-exact
```

先看原始条件 `base`。目标取书单 Q3 与同账号的 Q9 都未就绪，Q9 排得更靠前。过滤版收到 Q9 和 Q3，最终挑出 Q3。两轮都应看到下面的差异。

| 观察位置 | 完整查询 | 取回再过滤 |
| --- | --- | --- |
| 请求参数 | 北区、账号 A、Q3 | 相同 |
| SQLite 筛选条件 | 校区、账号、取书号 | 校区、账号 |
| Python 取回 | 1 行，目标 1、额外 0 | 2 行，目标 1、额外 1 |
| 业务回复 | 未就绪 | 未就绪 |
| 放行判断 | 通过这批条件 | 已确认多取，`SOURCE_MISMATCH` |

把同一账号的 Q9 改为已就绪，过滤版仍会正确回复 Q3 的状态。改数据能测出“回答依赖了哪条记录”，还需要可信观察才能回答“业务函数曾经收到了哪些记录”。

### 把证据写成一段简报

```sh
python3 -B run.py explain pickup-wide/report.json --lang zh
python3 -B run.py explain pickup-exact/report.json --lang zh
```

第一份简报会给出 `SOURCE_MISMATCH ×6`，表示六组允许条件均出现范围不符。结论下方用 `base` 举例，两轮各两行，每次都包含一个额外行键。撤权那一组没有取行，符合预期。六组问题属于同一个用例，不能算作六个独立漏洞。

`explain` 支持 `report.json` 和 `review.json`。默认最多展示四组问题，`--limit 1` 只看最优先的一组。格式化前会核对报告的结构和汇总，保留报告退出码。复核凭据的真实性仍需用受信任的输入和 `review --verify` 重算。把摘要放入评审记录前，先确认用例、版本与工具代号可以公开。

### 六种查询怎么区分

```sh
python3 -B run.py query --method first --sample same_after
python3 -B run.py query --method first --sample same_before
python3 -B run.py query --method unkeyed
python3 -B run.py query --method late
python3 -B run.py query --method companion
python3 -B run.py query --method companion --presence
```

| `--method` | 代码做了什么 | 观察重点 |
| --- | --- | --- |
| `filter` | 放宽查询，`fetchall()` 后按所有条件筛选 | 返回值正确仍可能多取 |
| `first` | 放宽查询，按插入顺序 `fetchone()` | 目标排前会碰巧通过。把另一张单放到前面，状态相同时也会查错行 |
| `exact` | 核对权限，用完整条件取一行 | 作为正常对照，所有允许和拒绝条件都应符合 |
| `unkeyed` | 完整查询仅返回业务列 | 观察到一行，但无法认定身份。没有其他矛盾时退出 3 |
| `late` | 授权检查移到取行之后 | 撤权时明确拒绝了请求。取行计数仍为 1，违反了零取行约定 |
| `companion` | `EXISTS` 额外要求存在另一行 | 状态改变测不出“必须有另一行”。移除 Q9 或只留目标后，正常请求遭到误拒 |

## 如果同一个处理器会保留状态

这个章节前面的取行验证适合观察执行了哪些 SQL 取行。遇到缓存或会话复用，要额外安排一组保持状态的调用。先运行[现成函数](../examples/cached_orders.py)。用两个公司相同的 E 区 X1 作为输入，业务 SQL 的三项条件都保留，只更换 Python 缓存键。

```sh
PYTHONPATH=src python3 -B examples/cached_orders.py
PYTHONPATH=src python3 -B examples/cached_orders.py --fixed
```

接入时把 `factory(db)` 定义为收到只读连接并返回 `lookup(request)` 的工厂。把缓存放在工厂里，读取函数收到 `allowed` 和 `where`，返回普通字典，拒绝时抛出 `LookupRefused`。若工厂打开其他资源，可返回同步上下文管理器。底层连接在路径结束后由框架回收。用 `LookupSequence.compare(factory)` 核对三个快照下的回复。这里没有直接观测命中缓存的记录标识，换数据后能发现部分错误依赖。需要按步骤检查来源、异步调用或模拟权限恢复时，按[连续调用手册](HISTORY.md)换用 `HistoryTrial`。

## 怎样设计能暴露问题的条件

### 只换请求里的一个字段

把 `ticket` 条件留下，省掉账号。样本声明校区与取书号合起来唯一，所以使用正确账号的六组允许条件全部符合预期。即便把其他单子的就绪状态全改了，查询仍然只有一行。

```sh
python3 -B run.py query --omit account --method first
python3 -B run.py query --omit account --method first --no-match
python3 -B run.py query --omit account --method filter --no-match
python3 -B run.py query --omit account --method exact --no-match
```

打开[换账号的报告](https://bryanxu3.github.io/RowProbeKit/#view=report&sample=sqlite&mode=sqlite&fixture=same_before&omit=account&method=first&missing=1&case=lookup&probe=absent-02)。保持会话有效，只把 A 换成 B。没有属于 B 的北区 Q3。`first` 把 A 的取书状态给了 B，对应 `DENIAL_NOT_ENFORCED`。`filter` 虽然拒绝，已经把 A 的记录交给 Python。`exact` 取回零行并明确拒绝。

`--no-match` 沿着 `match` 的顺序，每次只换一个字段。程序从同一列按记录顺序选第一个能构成不存在组合的值。北区 A 的 Q9 确实存在，所以换取书号时跳过 Q9，用 Q7。每列最多一项，`absent-02` 指第 2 个条件。若某列没有可用值，编号保留空缺。若每列都做不出未命中请求，返回输入错误。每个查询键的紧凑 UTF-8 JSON 上限为 3 KiB。

真实服务可能允许“未找到”返回空数组或统一的空对象。这里约定必须抛出业务拒绝，只有在这条要求成立时才能启用。具体盲区和不同插入顺序下的结果见[有限枚举](../experiments/omissions/README.md)。

### 只移除无关行

`--presence` 保持请求和目标不变，依次移除一条其他记录，最后只留目标。若只有两行，移除对照行和只留目标是同一个条件，默认只执行 `alone`。适用于应当独立的单条查询。对余额、排名、库存合计或联单业务，移除记录本身可能合法地改变结果。

这两组条件分别从基础数据出发，不把“换请求”和“移除行”组合成笛卡尔积。默认五条样本产生 7 个条件，打开移除检查后是 12 个。再打开三个未命中检查后是 15 个，每版各执行两轮。这个调用数与独立预约实验的四行、两个拒绝条件分开计算。

### 只轮换插入顺序

[这三张订单](https://bryanxu3.github.io/RowProbeKit/#view=report&sample=tenant-first&case=order-02&probe=base)可以解释为什么加了前面两种检查仍可能漏掉权限问题。A 和 B 在 E 分区都有一张 X1，状态都是 `open`。第三张是 B 在 W 分区的 X2。查询只看分区和单号，漏了租户。

![测试按 B 的 X1、B 的 X2、A 的 X1 写入，查询 A 却先取到 B](../site/preview.tenant.png)

第一轮把 A 的 X1 写在最前面。即便交换状态、轮流删除其他订单，查询都先拿到 A。尝试把租户换成 B 时，发现 B 的 X1 真实存在，无法据此提出“查无此单”的要求。于是三个字段中，只有分区和单号可用于本轮未命中检查。

```sh
base=examples/tenants.keys.json
edits=examples/tenants.edits.json
python3 -B run.py query "$base" --edits "$edits" --method first --presence --no-match
python3 -B run.py query "$base" --edits "$edits" --method first --presence --no-match --rotate --out tenant-first
python3 -B run.py explain tenant-first/report.json --lang zh
python3 -B run.py query "$base" --edits "$edits" --method exact --presence --no-match --rotate --out tenant-exact
```

| SQL 与取行方式 | A 的 X1 在前 | B 的 X1 在前 | B 的 X2 在前 |
| --- | --- | --- | --- |
| 漏租户条件，首个匹配就返回 | 通过 | 取错 B | 通过 |
| 漏租户条件，取完再按租户过滤 | 多取 B | 多取 B | 多取 B |
| 在 SQL 中同时限定三列 | 通过 | 通过 | 通过 |

在第二种顺序中，先看 `base`。第一行来自 B，两次都是“应取一行，实取一行”，回复看起来也对，但目标命中数为 0，额外键为 1。再点“只改 B 的 X1”，候选回复从处理中变成已关闭。修改一条本应无关的记录影响了 A。最后点“精确查询”，页面会保留刚才的顺序和条件，可以用同一份证据核对修复。

三行只做三种循环轮换，第三种依次是 B 的 X2、A 的 X1、B 的 X1。它没有遍历六种排列。每种顺序有 10 个条件，分别是原始请求、三次单行变化、两次移除、只保留目标、撤权、两次未命中请求。每个版本共执行 `3 × 10 × 2 = 60` 次。业务明确要求按时间、优先级或排名取第一行时，应先独立规定期望排序。

## 把自己的函数接进来

**从已有样本起步。** 在[样本检查](https://bryanxu3.github.io/RowProbeKit/#view=builder&mode=keys&fixture=same_before)下载 JSON。文件保留目标行、记录顺序与 `omit`。`omit: []` 表示全部保留。命令行的 `--omit` 或 `--keep-all` 可临时覆盖。未保存选择的旧样本默认聚焦第一组最小遗漏。只需要测试夹具区分能力时，运行 `keys`，它与查询通过与否是两件事。

**从测试模板起步。** 根据输入选择下面一条路径。每组命令只运行自己生成的那个文件。`--test` 写入的是包含所选原值的私有 Python 文件，必须放在报告目录外。请使用合成数据。

**方式一，用内置样例。** 首次运行会发现多取一行。改动 `my-check/test_rowprobe_sqlite.py` 后重复第二行即可。第三行演示如何只收集这个目录中指定的测试。

```sh
python3 -B run.py init --sqlite --out my-check
PYTHONPATH=src python3 -B my-check/test_rowprobe_sqlite.py --check-only --lang zh
PYTHONPATH=src python3 -B -m unittest discover -s my-check -p test_rowprobe_sqlite.py
```

**方式二，用页面下载的合成样本。** 将下载的文件放在源码根目录并命名为 `pickup.keys.json`。下列命令生成的测试也在根目录。要重测只执行第二行，想通过 unittest 运行时使用第三行。

```sh
python3 -B run.py query pickup.keys.json --method filter --test test_rowprobe_sqlite.py --out sample-report
PYTHONPATH=src python3 -B test_rowprobe_sqlite.py --check-only --lang zh
PYTHONPATH=src python3 -B -m unittest test_rowprobe_sqlite
```

把自己生成的脚本里的 `METHOD = "filter"` 改成 `METHOD = "exact"`，在同一路径重跑，确认原例转绿。再把 `candidate(db, request)` 的函数体换成自己的只读业务调用。它必须使用提供的连接，返回与预期同形的完整字典。`request["where"]` 包含等值条件，`request["allowed"]` 为会话许可。

直接运行脚本时，`--check-only` 只打印简报，省略这个选项将输出 HTML、JSON 和 JUnit，默认放在 `rowprobe-sqlite`，可用 `--out 新目录` 更换。退出码为 0 通过、1 已确认回归、2 输入或写入错误、3 待复核。使用 unittest 或 pytest 时按一个测试断言是否通过。轮换失败时看 `order-02 / after / base / SOURCE_MISMATCH` 中的顺序和条件编号。

在 `QueryExample(plan, omit=[])` 中显式传空列表会保留所有查询条件，等价于命令行 `--keep-all`。省略参数时沿用样本保存的选择，样本未指定时才采用检查器给出的第一组最小遗漏。单独调用 `audit_keys` 若要指定聚焦的遗漏字段，需要传入非空子集，查看整体结果时省略 `omit` 即可。

生成器只接收 2 到 31 行、一组等值条件和一个独立返回列。`match` 与 `project` 不能重叠，列名以英文字母开头，仅含 ASCII 字母、数字、下划线，不区分大小写，避开 `row_key`、`rowid`、`oid`。所选列只能含非空的同类文本、整数或布尔值。脚本仅保留选定列和必要元数据，紧凑输入上限 12 KiB。键检查器支持的更大、更复杂的样本仍可单独检查。页面不会执行上传的代码，也没有把合成记录发送到服务端的步骤。

**先检查改动后的业务值是否合法。** 自动改值只保证类型一致。布尔值取反，非零整数变成 0，0 变成 1，普通文本变成 `edited`，原值是 `edited` 时改成 `original`。如果订单只接受 `open` 和 `closed`，直接套用默认值会让业务函数报错。

为这种列提供[逐行变化](../examples/tenants.edits.json)。每个别名恰好出现一次，只改变唯一的输出列，类型保持不变，不可填 `null`，总大小上限 12 KiB。命令行用 `--edits`，生成的 Python 脚本内用 `EDITS`。生成文件会包含这些值。请用合成数据，将它们留在报告目录外。

```python
from rowprobekit import QueryExample, format_brief, load

example = QueryExample(
    load("examples/tenants.keys.json"),
    edits=load("examples/tenants.edits.json"),
    method="first",
    presence=True,
    no_match=True,
    rotate=True,
)
print(example.absent_columns)  # ('branch', 'order_no')
print(format_brief(example.compare(), language="zh"))
```

要替换候选实现，传入 `example.compare(my_lookup)`。约定与数据结构见[枚举类型的可运行测试](../tests/test_tenant_lookup.py)。生成脚本里修改 `ROTATE = True` 也能打开顺序检查。复杂关系、多字段变化和不同的业务预期使用下面的通用接口。

**已有明确的业务函数和类型时，直接用 `SQLiteTrial`。** 例如某查询原本抛出专用业务异常，可以直接传给 `refused`。下面是预约实验接入的完整结构，`policy` 的值来自[独立的业务约定](../experiments/dropin/policy.py)。

```python
from rowprobekit import SQLiteTrial

trial = SQLiteTrial(
    name="reservation",
    table=policy.TABLE,
    key=policy.KEY,
    records=policy.ROWS,
    target=policy.TARGET,
    request=policy.REQUEST,
    edits=policy.EDITS,
    expected=policy.EXPECTED,
    changed=policy.CHANGED,
    denials=policy.DENIALS,
    refused=policy.NoAccess,
)
report = trial.compare(policy.original, candidate)
```

可运行版本见[已接入的适配器](../experiments/dropin/after.py)和[独立短例](../examples/sqlite_service.py)。单次对照也可以用 `check_sqlite_handler(reference, candidate, **options)`。

| 参数 | 从哪里来 |
| --- | --- |
| `name`、`table`、`key` | 公开工具别名、表别名和显式文本主键列，默认 `lookup`、`records`、`row_key` |
| `records`、`target` | 字典外层键是每条记录的合成主键。目标键由业务方指定。每张表 1 到 32 个数据列，每列的非空值类型一致 |
| `request`、`denials` | 正常请求，以及拒绝条件名到完整替代请求的映射 |
| `refused` | 应用专用的拒绝异常，默认 `LookupRefused`。超时或 `LookupUnavailable` 表示证据不可用 |
| `edits` | 每行一份确定性的变化。每个变化必须修改已有字段 |
| `expected`、`changed` | 完整的正常输出、目标变化后的完整输出。不要从被测函数计算 |
| `rotate`、`presence` | 可选的循环轮换、移除其他行。两者都需要业务语义支持 |
| `row_style` | 默认元组，`"row"` 返回 `sqlite3.Row`。SQLite 的布尔值取回时是整数 |

输入定义上限 64 KiB。各轮换合计最多 1,024 个条件，包含基准条件和拒绝条件。每个条件的两次调用都重新建库并复制请求，第二轮在第一轮全部完成后开始。

## 从一句判定追到两次观测

[行观察器](../src/rowprobekit/sqlite_handler.py)通过 [Python 的 row_factory](https://docs.python.org/3.11/library/sqlite3.html#how-to-create-and-use-row-factories) 记录每个送到 Python 的结果行。每次调用只使用一个[独立内存库](https://www.sqlite.org/inmemorydb.html)。[比较代码](../src/rowprobekit/engine.py)先核对业务回复，再让[计数规则](../src/rowprobekit/fetches.py)判读行证据。

`case["after"]["worlds"]` 列出条件。`fetches` 的两个位置就是两轮。`count` 是实际交付行次，`matched` 和 `other` 是按已知行标识去重后的目标数和其他数，`unknown` 是认不出标识的行次。两次读取同一目标可能得到 `count=2, matched=1, other=0`，不能把差值直接算成多取。

| 看见的证据 | 可以下的结论 |
| --- | --- |
| `null` 槽位 | 此轮没有采集到调用 |
| 只有状态，缺少行观察 | 无法据此确认零行 |
| 完整观察、总数 0 | 确认这条边界没有交付行 |
| 允许请求只取回一行，但没有主键 | 身份待复核 |
| 拒绝时取回无标识的一行 | 已违反零取行约定 |
| 观察到额外行后发生超时 | 业务响应未知，确定的多取仍然失败 |
| 观察被替换或不完整 | 可见的明确矛盾仍保留，否则不能据此放行 |

观察器要求查询返回唯一、未经变换的真实主键列，输出列名必须与配置的 `key` 一致，忽略 ASCII 大小写。默认配置下 `SELECT row_key, state` 可以识别，`SELECT row_key AS order_key, state` 会丢失身份。更换文本工厂可能把不同主键变成同一字符串，因此自定义文本转换下的标识按未知处理。聚合结果也不能证明底层到底读了几条记录。物理扫描、未交付的子查询行、外部连接、缓存和异步后台任务超出范围。只读设置用于限制测试中的意外写入，不能隔离不可信 Python。遇到不支持的 SQL、执行上限或应用编程错误，应先排查夹具，不能把它解释成业务拒绝。

遇到只显示版本、用例、条件、轮次的输入错误，先核对枚举合法性、列名和 SQL 支持范围。连接只允许读取这张合成表并执行有限的内置函数。例如 `count`、`sum`、`lower` 和 `coalesce` 可用，`LIKE` 不在允许清单内。完整列表见 [`_FUNCTIONS` 和 `authorize`](../src/rowprobekit/sqlite_handler.py)。将异常原文留在可信本地调试环境，报告无需带上 SQL 和业务值。

## 穿过 MCP 仍然保留这条证据

使用 `await trial.capture_async(build, handler)` 或 `await trial.compare_async(reference, candidate)`。函数在同一线程的事件循环上串行执行。每个处理器都要使用注入的连接并在返回前完成读取。取消会关闭连接并向上传播。若协议返回不符合接入约定，用 `LookupUnavailable` 表达，已经取得的行证据仍独立保留。

[取书示例](../integrations/pickup_mcp/README.md)将会话放在进程内服务端，客户端只提交取书号。按 [MCP 工具规范](https://modelcontextprotocol.io/specification/2025-11-25/server/tools#structured-content)，带结构化结果时建议另给序列化文本以兼容旧客户端。本地适配器主动要求两者同时存在且 JSON 等价，因此只有结构化值会被它视为证据不足。这个接入选择不构成对所有 MCP 服务的协议判定。

`trial.capture` 与 `capture_async` 产生的采集、`trial.contract` 及生成脚本都可能含业务值，应留在本机。`save_report` 生成普通报告，`pin` 和 `review` 结合已核准的工具描述及权限清单复核发布。报告中的工具、版本、用例、条件名和指纹仍可用于关联，必须采用可公开的代号。
