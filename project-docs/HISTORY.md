# 连续查询为什么会串单

[打开报销实验](https://bryanxu3.github.io/RowProbeKit/#view=history) · [试着改订单数据](https://bryanxu3.github.io/RowProbeKit/#view=history&scenario=values) · [三步复现](https://bryanxu3.github.io/RowProbeKit/#view=history&scenario=repeat) · [查看 c09 报告](https://bryanxu3.github.io/RowProbeKit/#view=history&detail=1&study=office) · [项目总览](README.md)

**先亲手做一遍。** 打开报销实验，观察第二次查询的两张凭单。把“回复与来源”切换成只看回复，观察判定变化。再切到“修复后”，重新打开来源核对。整个过程只需要浏览器。下文命令在解压后的项目根目录运行，使用 Python 3.11 或以上版本。每次导出用新目录。预设故障返回 1，表示检查发现了问题。

## 从两张一模一样的报销单开始

北区和南区各有一笔 R17，金额都是 4,200，状态都是已入账。两条记录在测试账本里的标识分别为 `n17` 和 `s17`。现在北区财务查完，南区财务又来查 R17。南区财务拿到的金额没有错。凭这一个数字，能判断他看的是谁的单吗？

![两次查询都显示 4,200，连续调用的来源仍指向北区 n17](../site/preview.history.png)

[演示实现](../src/rowprobekit/history_demo.py)在首次查询时从账本加载结果，再把它放入缓存。缓存可以理解为放在函数前面的一张小表，列出“以前问过的问题”和“上次的答案”。表里用来区分两个问题的部分叫**缓存键**。

| 执行方式 | 进入函数前的缓存 | 这次查什么 | 实际回复 | 实际来源 | 结论 |
| --- | --- | --- | --- | --- | --- |
| 单独查南区 | 空 | 南区财务 R17 | 已入账，4,200 | `s17` | 符合 |
| 连查第一步 | 空 | 北区财务 R17 | 已入账，4,200 | `n17` | 符合 |
| 连查第二步 | R17 财务视图已有结果 | 南区财务 R17 | 已入账，4,200 | `n17` | 来源不符 |
| 修复后连查第二步 | 只有北区 R17 财务结果 | 南区财务 R17 | 已入账，4,200 | `s17` | 符合 |

错误版的缓存键包含单号和视图，漏掉了租户。第二次调用命中缓存，账本查询函数不会执行。即使用了完整的 SQL 条件，也没有机会修正这一笔。修复版先依据当前授权决定能否查询，再用租户、单号、视图区分这组练习中的结果。

```sh
python3 -B run.py history --method shared --path north south --outputs-only --lang zh
python3 -B run.py history --method shared --path north south --lang zh --out history-shared
python3 -B run.py history --method safe --path north south --lang zh
```

三条依次返回 **0、1、0**。前两条执行相同的顺序。第一条只核对回复和拒绝，第二条还要求核对逻辑来源。第三条换成修复版。

> 单独查南区，南区请求指向南区记录。北区查完再查南区，第二支箭头却指回北区。这个实验说明同一请求的结果来源受前序调用影响。要把原因归到缓存键，还需要看实际实现和修复对照。

## 同样是命中缓存，错误可能出现在哪一层

[切换公司](https://bryanxu3.github.io/RowProbeKit/#view=history&scenario=shared)让两条记录的值碰巧一样。[切换岗位](https://bryanxu3.github.io/RowProbeKit/#view=history&scenario=projection)则让两次请求查同一条记录，但允许看到的字段不同。这两个例子放在一起，能分清“查的是谁”和“能给他看什么”。

| 调用顺序 | 可能漏掉的判断 | 如何识别 |
| --- | --- | --- |
| `north → south` | 缓存键漏租户 | 回复相同，逻辑来源不符 |
| `north → limited` | 缓存键漏视图 | 普通员工收到了财务金额，属于多返回字段 |
| `limited → north` | 低权限结果被高权限请求沿用 | 财务缺少金额，也算回归 |
| `north → revoked` | 命中缓存就直接返回 | 本应明确拒绝，实际仍拿到内容 |
| `north → north → south` | 第二次相同读取才缓存 | 两步测试可能全部通过，到第三步才用错记录 |
| `north → north` | 命中缓存后没有携带原来的来源 | 回复符合，缺少规定的来源证据，交给人复核 |

身份、视图和授权由可信测试夹具给定。将 `active=false` 带入下一步，只模拟新请求处于已撤权状态。这里没有执行企业里的真实撤权流程。实际接入还要考虑授权同步、缓存失效、身份来源、并发和多个进程。即使租户相同，同一单据也可能随时间更新。这组练习固定了每条路径内的数据。

## 接口不给来源，怎样查

打开[订单实验](https://bryanxu3.github.io/RowProbeKit/#view=history&scenario=values)。甲和乙公司在 E 区都有 X1，初始状态都是 `open`。只能看到状态，无法直接确认记录来源。先查乙公司，再查甲公司。维持查询顺序，分三次准备数据。

| 独立快照 | 乙的 X1 | 甲的 X1 | 甲应该收到 | 共享缓存版实际返回 |
| --- | --- | --- | --- | --- |
| 原始数据 | open | open | open | open |
| 只改乙单 | closed | open | open | closed |
| 只改甲单 | open | closed | closed | open |

![只把先查的乙公司订单改为已关闭，甲公司却跟着变了](../site/preview.orders.png)

第一组不能判别来源。第二组说明不该影响甲的乙单改变了答案。第三组说明甲自己的变化没有传到答案里。两组结合，足以证明受控样本的响应违反约定。仅凭这些返回值，无法确定究竟是哪次数据库读取、哪个缓存对象或哪条内部调用造成了错误。

[可运行的业务代码](../examples/cached_orders.py)使用 `ContextVar` 读取当前公司。原版的缓存函数只有区域、单号两个参数，切换公司时，即使外部上下文已经正确更新，旧条目仍可命中。修复版明确把租户传进缓存函数。两版都在查缓存前检查授权。参见 [Python 对 lru_cache 参数与缓存键的说明](https://docs.python.org/3/library/functools.html#functools.lru_cache)。

```python
# 原版。当前公司藏在函数外部。
@lru_cache(maxsize=32)
def status(branch, number):
    return read_state(db, active.get(), branch, number)


# 修复版。在新的工厂实例中定义。
@lru_cache(maxsize=32)
def status(tenant, branch, number):
    return read_state(db, tenant, branch, number)
```

```sh
PYTHONPATH=src python3 -B examples/cached_orders.py --out history-ambient
PYTHONPATH=src python3 -B examples/cached_orders.py --fixed --out history-explicit
```

原版的 9 条单步都过，27 条路径里有 8 条失败。修复版 27 条都过。**8 是失败路径数**，几条路径完全可能共用一个根因。

数字可以手算。[SQLite 适配器](../src/rowprobekit/lookup_sequence.py)为每份快照分别安排三条单步、三条两步、三条三步。第一笔记为 F，目标笔记为 T，拒绝目标查询记为 D。两步是 FT、TF、TD，三步是 FFT、TTF、TTD。每份有 9 条路径、18 次调用。三份快照共 27 条路径，每版两轮是 `18 × 3 × 2 = 108` 次。两份改值快照各有四条跨公司顺序使结果不符，合计八条。

也可以在[查询验证](https://bryanxu3.github.io/RowProbeKit/#view=builder&mode=sqlite)中导入自己的合成样本。选好先查的记录、缓存策略后下载测试。脚本包含样本值，留在本地。使用 [keys-v1 样本](../examples/tenants.keys.json)与[替换表](../examples/tenants.edits.json)复算同一组条件的命令如下。

```sh
python3 -B run.py history --keys examples/tenants.keys.json --edits examples/tenants.edits.json --prime other_tenant --method shared --lang zh
```

`--prime` 指定与目标不同的首笔记录。省略时优先挑选在遗漏列以外的查询键上相同，且业务值也相同的干扰项。`--edits` 必须为每行提供一个同类型、与原值不同的输出值。工具不知道业务允许哪些状态，实际接入时要自己选合法变化。每条路径独立初始化一份只读内存 SQLite 连接，同一条路径内共用。`LookupSequence` 检查返回值和拒绝。需要知道 Python 实际取到了多少行时，使用[另一组取行观测](HANDLERS.md)。

## 从一个函数接入，把三种证据分开

把一条路径想成单元测试里的一个小场景。每条路径开始前创建服务对象。在该路径中复用对象，下一条路径才清空。把缓存写在每次调用的局部变量里会丢掉历史，把缓存放在整个测试进程里又可能污染下一条路径。框架可以决定何时调工厂，隔离外部数据库、单例、进程缓存和连接仍由接入方负责。

```mermaid
flowchart LR
    P["独立计划<br/>请求、允许字段、来源或拒绝"] --> S["展开单步与有序路径"]
    S --> A["基准工厂<br/>每条路径新建实例"]
    S --> B["候选工厂<br/>每条路径新建实例"]
    A --> X["基准私有日志<br/>两轮"]
    B --> Y["候选私有日志<br/>两轮"]
    P --> J["逐步与预期比较"]
    X --> J
    Y --> J
    J --> R["脱敏报告<br/>别名、判定与数量"]
    J --> F["定位首次出错的前缀"]
    F --> C["独立重跑短序列"]
```

如果手边有一个 Python 函数，从下面这份最小脚本开始。新建 `quick_history.py` 或把代码粘到项目根目录启动的 Python 里。两地馆藏状态恰好相同，第二个来源依然必须正确。

```python
from rowprobekit import HistoryTrial, history_findings, ok

plan = {
    "format": "rowprobekit/history-plan-v1",
    "name": "catalog",
    "steps": [
        {
            "id": "east",
            "request": {"area": "E", "number": 7},
            "expect": {"open": True},
            "sources": ["east7"],
        },
        {
            "id": "west",
            "request": {"area": "W", "number": 7},
            "expect": {"open": True},
            "sources": ["west7"],
        },
    ],
    "paths": [["east", "west"]],
}
catalog = {("E", 7): ("east7", True), ("W", 7): ("west7", True)}


def service(correct):
    def start():
        cache = {}

        def read(request):
            identity = request["area"], request["number"]
            key = identity if correct else request["number"]
            if key not in cache:
                cache[key] = catalog[identity]
            origin, available = cache[key]
            return ok({"open": available}, sources=[origin])

        return read

    return start


trial = HistoryTrial(plan)
old = trial.capture("control", service(True))
new = trial.capture("candidate", service(False))
report = trial.assess(old, new)
assert report["verdict"] == "fail"
assert history_findings(report)[0]["prefix"] == ["east", "west"]
assert trial.assess(old, new, outputs_only=True)["verdict"] == "pass"
assert trial.compare(service(True), service(True))["verdict"] == "pass"
```

注意取来源的位置。代码把实际选中的记录标识连同结果一起缓存。假如根据当前请求的 `area` 拼出 `west7`，工具即使返错了内容，观测器也可能替它作出假证明。真实接入时可以从测试仓储层、缓存条目或另一个可信的测试观察器取证。若没有证据，就如实返回 `ok(data)`，再考虑换数据验证。

| 在代码里找什么 | 对应实现 | 要能解释的问题 |
| --- | --- | --- |
| 输入和展开 | [history_spec.py](../src/rowprobekit/history_spec.py) | 为什么每个步骤先单独执行，为什么枚举允许同一动作出现两次 |
| 调度和记录 | [history.py](../src/rowprobekit/history.py) | 工厂在何时创建，调用何时中断，缺失的一轮怎样处理 |
| 逐步判断 | [history_report.py](../src/rowprobekit/history_report.py) | 日志怎样变成二维表，为什么旧版失败不必然阻止修复 |
| 顺序缺口 | [history_coverage.py](../src/rowprobekit/history_coverage.py) | 为何从开头连续观察与路径中间出现不是同一个条件 |
| 缩短与重验 | [isolate.py](../src/rowprobekit/isolate.py) | 怎样排除不同错误、偶发失败和断开的日志 |
| 对外报告 | [history_output.py](../src/rowprobekit/history_output.py) | 为什么报告能跨机器打开，为什么不能从它恢复请求 |

### 把请求、观察和结论分清楚

`HistoryTrial` 接收 `history-plan-v1` 计划。每步只有一个独立的业务预期。正常读取给 `expect` 对象，需要核对逻辑来源时再给非空的 `sources`。明确拒绝只给 `deny: true`。同一个请求在所有位置使用同一个预期。要表示撤权，应把新的可信授权状态放进另一个请求。余额更新、写入成功后库存变化等依赖历史的业务预期超出这个模型。

`steps` 有 1 到 32 个不同的请求对象。别名以英文字母开头，后面可以用英文字母、数字、短横线和下划线，总长不超过 48 个字符。请求与预期使用 JSON 对象。布尔 `true` 和数字 `1` 不相等，列表顺序有意义，金额请使用分等整数单位，或用统一的小数字符串。普通读操作的来源按集合核对。

| 适配器交回的值 | 解释 | 后续步骤 |
| --- | --- | --- |
| `ok(data, sources=[...])` | 成功，从本次实际记录取证 | 继续 |
| `ok(data)` | 有回复，未给来源。若计划要求来源，且回复正确，判待核实 | 继续 |
| `ok(data, sources=[])` | 明确观测到空集合。若要求某个来源，则不符 | 继续 |
| `denied()` 或抛 `LookupRefused` | 明确业务拒绝。只在要求拒绝时通过 | 继续，能测试之后是否仍有权读取 |
| `unavailable()`、`TimeoutError`、`LookupUnavailable` | 没有可靠结果，归入待核实 | 结束这条路径，后面标为未执行 |
| 其他应用异常、回复类型错误 | 中止采集。诊断保留轮次、路径、位置和固定提示，隐藏业务异常原文 | 先修复适配器 |

基准与候选都独立和计划比较。**候选有确定错误，判失败。** 没有确定错误但关键证据缺失，判待核实。基准缺证也会拦住一条看似通过的路径。反过来，已知旧版确实失败，新版符合独立预期且证据充分，可以判通过。报告里的“候选通过数”只统计候选，顶部结论还要考虑基准证据。遇到第二轮基准缺失时，报告会定位到对应的轮次。

### 调整测试成本

`paths` 写 2 到 8 步的明确顺序，可以重复某个动作。也可以改用 `depth`，从 1 步枚举到指定长度，两种写法只能选一种。库自动放入所有单步。计划上限 256 KiB，每轮每版最多 2,048 条路径、6,144 次调用。每份日志上限 8 MiB。实际可能因中断少于计划，日志也可能先达到体积上限。

例如五个步骤枚举到三步，路径数是 `5 + 25 + 125 = 155`，每轮调用数是 `5 + 2 × 25 + 3 × 125 = 430`，两轮每版 860 次。手动指定一条两步顺序时，单步仍然有五条，两轮每版只需 `(5 + 2) × 2 = 14` 次。网页的“当前顺序”采用后者。不加 `--path` 的报销命令默认保留六条精选顺序，合计每版 36 次。

```sh
python3 -B run.py history --method repeat --depth 2 --lang zh
python3 -B run.py history --method repeat --depth 3 --lang zh
```

两步以内全部通过，三步出现失败。这个差距说明有必要识别触发条件，不能从一次全绿直接推断所有顺序都安全。

## 从八步里留下真正必要的三步

打开[重复后缓存](https://bryanxu3.github.io/RowProbeKit/#view=history&scenario=repeat)。假设报障录像中有八次调用。第七次查南区才首次出错。先删掉出错后的第八步，再考虑前面的操作。按原顺序保留一部分调用，一条条从空实例重跑。不要把“第一次出错前有六步”直接理解成“前面六步都必要”。

```sh
python3 -B run.py history --method repeat --path other north limited north other revoked south other --shrink --test test_history_short.py --out history-original --lang zh
PYTHONPATH=src python3 -B test_history_short.py --out history-focused --lang zh
```

两条都应返回 1。第一条保存完整八步报告，第二条运行新生成的短测试。缩短后的顺序是 `north → north → south`。第一次北区读取没有写入缓存，第二次才写入，第三次换公司后命中。保留一次北区查询无法触发。缩短后的计划只含两个不同的动作，加上各自的单步对照，一共三条路径。

| 阶段 | 在做什么 | 两版两轮实际调用 |
| --- | --- | ---: |
| 原计划 | 五个单步加一条八步路径 | 52 |
| 尝试删减 | 第七步固定在末尾，前六步按原顺序选取，去重后有 54 个候选子序列，其中包含目标单步。另有其余单步对照 | 908 |
| 重新确认 | 两个单步加一条三步路径，再用新实例做两轮 | 20 |
| 总计 | 只计本次搜索与确认，不含后来手动重跑生成的脚本 | 980 |

[缩短器](../src/rowprobekit/isolate.py)要求基准正确、候选前置步骤干净、重复结果稳定，并核对终点错误的实际回复，以及计划要求的来源。两个不同错误可能显示相同的“来源不符”，所以只对比红色标签会选错复现。它还要重跑原始失败前缀，确认故障依然成立，并在只保留短路径的计划里重新验证。

搜索只考虑这一次失败前缀的**保序子序列**。它不会发明新动作、任意换序或穷尽真实业务。八步上限下，固定终点后最多有 `2⁷ = 128` 种位置选择。出现未能判断的更短序列时看 `unresolved`。搜索阶段遇到体积预算、重新采集中断或故障消失，保留第一次报告，避免把一条没确认的路径写成短测试。首次采集本身出错仍需修复。更长场景可以阅读 [Zeller 和 Hildebrandt 的失败输入简化研究](https://www.st.cs.uni-saarland.de/papers/tse2002/)，这里利用短路径上限进行有限枚举。

## 预算有限时，怎样知道还漏了哪些顺序

[预约查询研究](../experiments/histories/README.md)把一个服务拆为两个办公室、各两个预约、三种权限，共十二种输入。八条短路径在看候选结果之前就写好了。十五个合成版本里有四个正确对照、八个已知错误、三个证据缺口。

| 条件 | 8 个错误版本中发现 | 3 个缺证版本中发现 | 全部候选的实际调用 |
| --- | ---: | ---: | ---: |
| 相同的测试位置，每次重置 | 3 | 2 | 1,062 |
| 同一批顺序，保留路径内状态 | 7 | 3 | 1,062 |
| 同一份连续调用记录，只看回复 | 6 | 1 | 复用上行日志 |
| 枚举一到三步 | 8 | 3 | 161,352 |

四个正确对照在各组都通过。两个关键比较都有明确控制变量。前两行只改变状态的保留方式，第二和第三行只改变判定时是否要求来源。计数单位是**候选版本**，多条路径命中同一个版本只算一次。四个对照太少，不能推断生产误报率。

### 一条事先漏掉、后来才补上的路径

`c09` 在连续两次读同一预约之后才缓存。原计划有三步调用，也有多次读取，唯独没有“连续两次读同一笔，紧接着只换办公室”。在[同一版本的三份报告](https://bryanxu3.github.io/RowProbeKit/#view=history&detail=1&study=office)之间切换，观察这一点。

![同一个 c09 预约版本，原清单和只换编号均通过，换办公室暴露错误来源](../site/preview.followup.png)

- **原清单**有 12 个单步、8 条三步路径。每版每轮 36 次调用。`c09` 通过。
- **只换预约号**新增 8 条同样的三步结构，第三步只换编号，`c09` 仍通过。
- **只换办公室**同样新增 8 条，第三步改办公室。`c09` 在全部 8 条上失败。`ep-desk → ep-desk → wp-desk` 的回复值碰巧相同，来源错误。再看 `eq-desk → eq-desk → wq-desk`，连状态也错了。

两组补测都对 15 个版本多调用了 704 次。每组新增调用上限是 `15 × 8 × 3 × 2 = 720`，`c08` 在部分路径提前中断，少执行 16 次。基准另计，每组多 48 次。**这是看到漏检之后设计的补测。** 它把一个反例变成持续可跑的回归测试。首次结果仍然是 7/8。测试计划和候选实现由同系列模型分别生成，未使用第三方或企业试用数据。

### 让工具找缺口

```sh
python3 -B run.py coverage experiments/histories/plan.json --vary office --lang zh
python3 -B run.py coverage experiments/histories/plan.json --vary office --extend repeat --budget 24 --out extended.plan.json --lang zh
python3 -B run.py coverage extended.plan.json --vary office --lang zh
PYTHONPATH=src python3 -B -m experiments.histories.followup --check
```

第一条只看办公室不同、其余请求字段完全相同的步骤对。第二条把每轮每版最多再调用 24 次作为预算，按步骤声明顺序加入未安排的三步前缀，合计新增 8 条。去掉 `--out` 只预览。第三条可看到 `AAB` 从 0/8 变成 8/8。第四条真正执行两组补测并对照冻结结果。`coverage` 本身不调用业务函数，返回 0 表示清单可读，不替代业务测试。保存的新计划包含完整请求和预期，应保留在私有目录。实际使用时用新计划重新采集两版。

| 前缀 | 参数名 | 想验证的事情 |
| --- | --- | --- |
| AA | `reuse` | 再查同一笔，是否可复用，来源是否还在 |
| AB | `switch` | 换请求后会不会沿用旧结果 |
| AAB | `repeat` | 达到两次激活条件后再切换 |
| ABA | `return` | 中途切换再回来，早先状态是否污染当前结果 |
| AD | `revoke` | 允许之后遇到要求拒绝的请求 |
| DA | `restore` | 拒绝后再遇到允许请求，是否还在沿用拒绝 |

A 和 B 是不同的允许读取，D 的预期为拒绝。AD 与 DA 只描述请求顺序，能否代表同一个人撤权与恢复，取决于测试上下文。`--vary` 需要所有请求都有指定的顶层字段，其他字段必须严格相同。AA 没有改变字段，因此使用 `--vary` 时不会被选中。

只统计从一条路径开头开始的前缀。ABA 能证明测过 AB 和 ABA，无法证明从空状态开始测过 BA。报告里的“证据完整”要求存在同一条路径，在基准、候选各两轮的这一段都具备约定证据。不能把两条残缺路径的不同轮次拼在一起。**失败也算观测到了**，因为有足够证据说它错了。打开报告里的“哪些顺序还没测”可查看首个未测例子和最先需要查证的路径。公开报告没有请求字段，只能按别名枚举。不同数据快照之间的切换可能根本不可行，先按业务排除。


## 把测试接进项目，保留可复核证据

从生成的测试接入时，替换 `PLAN` 和两个工厂。`reference` 和 `candidate` 每次都返回一个新的读取函数。同步使用 `capture` 或 `compare`，异步使用 `await trial.capture_async(...)` 或 `await trial.compare_async(...)`。需要资源回收时，可让工厂返回上下文管理器。异步仍逐个等待调用完成，保证顺序明确。适配器负责自己的超时机制，框架会处理已经触发的 `TimeoutError`。

```sh
python3 -B run.py init --history --out my-history
PYTHONPATH=src python3 -B my-history/test_rowprobe_history.py --check-only --lang zh
```

默认测试故意展示错误实现。先观察失败，再把脚本里的 `METHOD` 改成 `"safe"`，重跑应返回 0。也可让 unittest 或 pytest 收集生成的测试。未来修改缓存或权限判断时，用同一批合成样本做回归。

### 独立复算要带哪些文件

请求、预期和实际观察可以非常敏感。用内置的 `c09` 合成案例练习一次私有与公开分离。下列四行会依次产生原始记录、报告和核对文件，重新核对，再查看覆盖情况。前三条应返回 1，最后一条返回 0。建议逐行执行，避免使用遇到任何非零退出码就停止的命令串。

```sh
PYTHONPATH=src python3 -B -m experiments.histories.case office --private private-history --lang zh
python3 -B run.py history private-history/plan.json private-history/before.json private-history/after.json --write-lock private-history/inputs.lock.json --out history-office --lang zh
python3 -B run.py history private-history/plan.json private-history/before.json private-history/after.json --expect-lock private-history/inputs.lock.json --verify history-office/history.json --lang zh
python3 -B run.py coverage history-office/history.json --lang zh
```

| 文件 | 里面有什么 | 放在哪里 |
| --- | --- | --- |
| `plan.json` | `rowprobekit/history-plan-v1`，真实请求、允许字段、预期来源或拒绝、顺序 | 私有测试区 |
| `before.json`、`after.json` | `rowprobekit/history-log-v1`，版本、计划摘要和每条路径两轮实际结果 | 私有测试区 |
| `inputs.lock.json` | 三份输入的原始字节摘要，以及规范化报告摘要 | 私有且单独保护，避免随同待核对输入一起被替换 |
| `history.json` | `rowprobekit/history-report-v1`，别名、计划摘要、判定和数量 | 人工确认别名可公开后，按需分享 |
| `index.html`、`summary.md`、`junit.xml` | 双语可交互报告、简报、测试系统可读的结果 | 与报告一起使用 |
| 下载或生成的 `.py` | 可能嵌入测试数据和请求 | 留在私有区，分享前审阅 |

原始日志中的 `runs` 数组用 `path` 和 `attempt` 唯一定位一次执行，`results` 按顺序存每步状态与实际业务数据。缺一轮或缺尾部可以表达为证据不足。重复记录同一轮、超长结果、无法取得回复后又继续记结果、计划摘要不匹配，都属于无效输入。

`--verify` 会重新计分，核对脱敏报告。两次分别返回两个不同的错误来源，都可能归为同一个“来源不符”，得到相同的公开结果。`--expect-plan` 固定规范化计划摘要，`--expect-lock` 进一步要求私有文件的字节摘要和规范化报告摘要一致，连原始文件多一个空格也会被识别。核对文件需要预先可信，不能凭一个同时可修改的摘要证明是谁采集的，也不能证明观察器诚实。

| 返回码 | 在 `history` 测试中意味着什么 | 建议操作 |
| --- | --- | --- |
| 0 | 当前计划的条件通过 | 仍检查有没有重要顺序没测 |
| 1 | 有确定不符 | 先看最短失败前缀，再核对单步 |
| 2 | 输入、接入、核对或写出错误 | 检查文件、格式、路径和适配器 |
| 3 | 关键证据不全 | 补采或人工复核 |

`--verify` 核对成功后保留原有业务结论。若原测试失败，重评仍返回 1。放到持续集成时，JUnit 将确定故障记作 failure，待核实记作 error。不要将缺证当作通过处理。

### 通过 MCP 使用时，实际验证到了哪一层

[进程内接入](../integrations/history_mcp/README.md)使用可选的官方 Python SDK。在安装了对应依赖的隔离环境里运行下面两行，分别核对全部预设版本和一个具体候选。

```sh
PYTHONPATH=src python3 -B -m integrations.history_mcp --check
PYTHONPATH=src python3 -B -m integrations.history_mcp --method shared --out history-mcp
```

[接入代码](../integrations/history_mcp/run.py)把单号作为工具参数，把租户、视图、授权状态留在测试侧的可信上下文里。不能让模型自己声称有权查看财务金额。每条路径使用新会话，路径内部保持连续。七种实现各跑 11 条路径、每条两轮，共 154 个会话。每版实际调用 36 次，七版共 252 次 `call_tool`。对照的直接 Python 调用另计。单次比较基准与一个候选需要 44 个会话、72 次工具调用。

这里能说明同一组测试通过 SDK 的进程内调用路径后，业务判定与直接 Python 调用一致。它没有验证真实身份服务、网络协议部署、跨机器状态、模型规划或代理自主决策。可以参照 [MCP 的工具接口与安全注意事项](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)区分协议参数和应用自己的授权规则。

## 证据范围与复核

合成样本中，SQL 已经包含租户条件，9 条单步都通过，连续查询却有 8 条路径失败。把租户加进缓存键后，27 条路径全部通过。单步只能检查新建状态，连续查询才能观察既有状态的影响。

**与单元测试的关系。** 同样的数据和观察权限下，直接断言也能发现相同错误。这里复用的是单步补齐、路径隔离、两版两轮对照、缺证判定和短路径导出。

**工具调用的范围。** 获准发起调用与调用实际读取了谁的数据是两项检查。这里验证受控环境里的业务行为。模型是否应选择该工具、是否受到提示注入影响，需要单独评估。

**取行、来源和交付。** 查询取行说明应用收到了什么，来源说明回复关联哪条逻辑记录，响应字段说明用户能看到什么。三者可能同时出现，也可能只出现一项。判断影响还需考虑数据类别、接收者和业务授权。

可以交换 `north → limited` 的顺序，再比较来源和字段的变化。把馆藏示例的 `sources=[origin]` 改为缺证，观察待复核与明确失败的差异。

[回到工作台](https://bryanxu3.github.io/RowProbeKit/#view=history) · [继续学单次查询](PROJECT_GUIDE.md) · [看原始实验](../experiments/histories/README.md) · [结果复核](VERIFICATION.md)
