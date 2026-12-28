# 如何复核一次只读工具升级

[连续调用](HISTORY.md) · [发布复核](https://bryanxu3.github.io/RowProbeKit/#view=release) · [权限清单](https://bryanxu3.github.io/RowProbeKit/#view=access) · [样本检查](https://bryanxu3.github.io/RowProbeKit/#view=builder&mode=keys&fixture=same_before) · [实验记录](../experiments/adoption/README.md)

RowProbeKit 在本地运行。直接打开根目录 `index.html` 即可切换示例，不需要账号。下面的命令使用 Python 3.11 或以上版本，在解压后的源码根目录逐行运行，输出放在新目录。

## 发布前先确认有没有跨请求状态

缓存、长连接和角色切换会使前一次调用改变后一次结果。建议把[连续调用回归](HISTORY.md)作为并列检查，用相同版本和可信测试身份单独运行。`history.json` 保留有序路径、逐轮判定与计划摘要，`review.json` 处理现有的发布复核，两份文件格式与判断范围各自独立。没有自动将顺序报告合入发布审批。出现待核实结论时，应追查哪个版本、哪一轮的证据中断。

分享顺序报告前检查别名与场景标签。若要复核采集输入本身，另行保留 `--write-lock` 生成的私有清单。把它和原始日志交给有权复算的人，通过 `--expect-lock` 核对三个输入文件的字节摘要。清单与待验文件都能被同时修改时，无法凭它证明来源。实际项目应使用已有的可信制品仓库和访问控制。

### 短路径用于排查，完整路径保留在回归测试中

主分支的[会话实验](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#transfer-zh)演示了两条短测试都通过，原流程却能发现另一次串单的情况。运行 `python3 -B run.py history --triggers --method repeat --path north revoked north south --lang zh` 可以在本地复现重复读取后写入缓存的问题，预期退出码为 1。加上 `--test test_repeat.py` 会在新文件里保留原计划，搜索完整时还会补上缺失的极小路径。请将测试文件放在报告目录之外。v0.5.0 尚无此选项。

## 从一个看起来正确的查询开始

两个仓库都有同编号的设备。员工只查东仓，查询先取回了两个仓库的数据，再在应用里过滤。员工看到的是东仓的正确状态。把对照点设在数据层交给工具的那一刻，就能记录两行的标记。运行[采集样例](../examples/recordings.py)可以亲自复现。

```sh
python3 -B examples/recordings.py --out log-demo
d=log-demo
python3 -B run.py replay "$d/plan.json" "$d/accepted.json" "$d/candidate.json" --out log-review
python3 -B run.py replay "$d/plan.json" "$d/accepted.json" "$d/fixed.json" --out log-fixed
```

候选版退出 1。打开 `log-review/index.html`，三种允许查询的结果正确，实际选中的行均不符。禁止查询时确实拒绝且没有选中行。修复版退出 0。`replay` 适合已有记录的单工具场景，等价的 Python 入口是 `review_recordings(plan, approved, candidate)`。每种条件跨两轮各采一次。`picked` 必须来自独立观察，`[]` 表示看到零行，`null` 表示证据缺失。错误、超时不能充当业务拒绝。

![运单实验中核对返回值和实际命中行](../site/preview.release.png)

## 具备服务端观测时，直接复核 MCP 工具

[交互案例](https://bryanxu3.github.io/RowProbeKit/#view=release&pickup=filter)保留了同一个取书工具的五个对照。表格每一行是一份完整的发布复核。先选“取回再过滤”，对照右侧的候选与基准，检查目标键、额外键和两轮回复。

![七组回复完全相同，其中六组取行超出事先约定](../site/preview.pickup.png)

装有 `mcp==2.1.1` 的环境可从源码根目录复算。第一条命令验证预设五组对照能否重现，因此实验重现时退出 0。第二条检查已保存的 `filter` 复核结论，按预期退出 1。最后两条换成精确查询，退出 0。

```sh
PYTHONPATH=src python3 -B -m integrations.pickup_mcp --check --build filter --out pickup-filter
python3 -B run.py explain pickup-filter/review.json --lang zh
PYTHONPATH=src python3 -B -m integrations.pickup_mcp --check --build control --out pickup-control
python3 -B run.py explain pickup-control/review.json --lang zh
```

每次命令会运行基准和五个候选。每版七组条件各执行两轮，共 84 次工具调用。这里的行证据来自服务端注入的只读连接。协议双通道要求、各版本复核结果和函数入口见[取书实验](../integrations/pickup_mcp/README.md)。

## 放到发布流程里

规则、经审核的旧版采集和授权清单共同确定批准基准。后续候选只提交当前工具定义、授权清单和行为记录。应从受保护的位置读取批准指纹，避免候选和基准被同时替换。

```sh
python3 -B run.py init --release --out starter
PYTHONPATH=src python3 -B starter/generate.py
d=starter/inputs
python3 -B run.py pin "$d/contract.json" "$d/accepted.json" "$d/accepted.surface.json" \
  --coverage "$d/coverage.json" --out starter/approval.json
python3 -B run.py review "$d/contract.json" "$d/accepted.json" "$d/proposed.json" \
  --lock starter/approval.json --surface "$d/proposed.surface.json" --out starter/review
python3 -B run.py explain starter/review/review.json --lang zh
```

人工先核对 `accepted` 和契约。`pin` 打印的 SHA-256 按规范化 JSON 计算，文件空白不影响该值。接入 CI 时将首轮保留的指纹放到受保护的 `APPROVED_SHA256` 环境变量。加入 `--expect-lock "$APPROVED_SHA256"` 核对它，加入 `--verify starter/review/review.json` 用原始输入重算并比对历史结果。复算成功仍会保留业务退出码。指纹无法认证提交者，采集程序、运行环境和权限导出的真实性由接入方负责。

| 同时替换候选采集和 surface 的文件名前缀 | 预期结果 | 解释 |
| --- | --- | --- |
| proposed | 1 | 多取了一行 |
| expanded | 1 | 查询行为仍正常，但清单增加授权 |
| renamed | 3 | 定义发生变化，需要检查描述 |
| gap | 3 | 一组响应缺失 |
| fixed | 0 | 通过这组检查 |

输入错误、指纹不符或写入冲突均退出 2。仅 0 表示通过。`review` 生成 `review.json`、`summary.md`、`junit.xml` 和离线网页。单看行为通过会漏掉新增授权。每个工具必须独立核对。`explain` 按相同原因汇总并保留代表条件，支持 `--limit 1` 到 `--limit 20`。它检查文档内部的一致性。要证明这份结论确实由指定原始输入产生，需要上面的 `review --verify`。

## 怎样看出缺了什么测试

在[样本检查](https://bryanxu3.github.io/RowProbeKit/#view=builder&mode=keys&fixture=same_before)里只去掉取书号，比较“同值在前”和“同值在后”。北区 A 有两张单，遗漏取书号时，两张都匹配。先排哪张决定了取首行会不会出错。[完整对照](../experiments/adoption/README.md)记录了两种判断方法共同漏检的起点。

![同账号第二张单排在前面，实际选中了另一行](../site/preview.keys.png)

```sh
python3 -B run.py keys examples/pickup.keys.json --omit ticket
python3 -B run.py access examples/scope/approved.zh.csv examples/scope/candidate.zh.csv --aliases --out scope-review
```

`keys` 检查合成样本。设另一行与目标不同的条件集合为 M，省略的条件集合为 D，仅当 M 是 D 的子集时，这一行才会一同匹配。枚举最多 10 列的非空省略组合，按有其他行匹配、缺少对照行、保留唯一键分开统计。右侧最小组合给出补样本方向。单独漏掉账号时，校区和取书号依然唯一，需另用无权账号验证拒绝。该模型只考虑严格 JSON 等值和声明的唯一约束，不能推断数据库排序规则、联表、空值语义或真实授权。

`access` 按角色、系统、功能、字段、操作、区域六列整行求差。示例两表行数和每列频次都相同，仍有两条新增、两条移除。角色岗位是否合理还需审批人结合用途判断。`--aliases` 只在本次两表合并范围内编代号，不可跨批次比对，也不能保证匿名。工具不会修改权限。

## 为什么完整覆盖仍会漏检

**授权都关联过测试，为什么还会漏？** 在[运单边界对照](https://bryanxu3.github.io/RowProbeKit/#view=release&fault=audit_region&phase=mapped)看同一个区域错误。7 条授权均有正向用例，仍缺少有效审计员访问西区的拒绝条件。补上这一次边界检查才发现错误。`coverage` 的关联是用例作者的声明，`require` 模式将未关联授权列为待复核，`report` 只给出计数。

**请求被拒绝，如何判断工具有没有先取数据？** 在[拒绝时机](https://bryanxu3.github.io/RowProbeKit/#view=release&release=late)切换三个版本。只有明确声明 `expect_no_rows: true` 的拒绝探针才要求空行证据。`denied(sources=[])` 满足这项要求，非空则失败，没有观测则复核。观察范围限于交给工具的业务行，不能据此推断物理扫描、缓存或所有副作用。

[本地 MCP 实验](../integrations/dispatch_mcp/README.md)使用进程内 SDK。三组实验分别发起 288、456、128 次工具调用，包含基线、重复调用和重合条件。不得用调用总数代替独立缺陷数或企业检出率。接入时注意 [MCP 工具规范](https://modelcontextprotocol.io/specification/2026-07-28/server/tools) 中工具列表与授权上下文的关系，两个版本须在可比条件下采集。

原始记录、测试数据和授权文件应留在本机。报告会保留工具和用例别名、版本、摘要及授权代号，分享前仍需检查。只使用受控合成环境。浏览器在导入时检查内部一致性，原始输入和独立批准记录必须另外保存。
