# 电商查单的复现与数据说明

[中文实操手册](../../project-docs/ORDERS.md) · [查看实测](https://bryanxu3.github.io/RowProbeKit/#view=shop) · [预先写下的样本与判定规则](PROTOCOL.md) · [MCP 复核](../oscar_mcp/README.md) · [提交时序](../oscar_commits/PROTOCOL.md)

## 可重新跑的最小例子

从解压后的源码根目录执行。已在本项目建好虚拟环境时，直接使用相应解释器即可。首次安装需要访问包索引，实际查单不访问网络。演示不需要下载交易原表。

```sh
workdir=$(mktemp -d)
python3.12 -m venv "$workdir/venv"
source "$workdir/venv/bin/activate"
python -m pip install -r integrations/oscar_freshness/requirements.txt
python -I -B scripts/try_shop.py --out "$workdir/reports"
python -I -B scripts/try_shop.py --verify "$workdir/reports"
```

打开 `$workdir/reports/index.html`，其中 `$workdir` 是第一行创建的临时目录。脚本调用一次参考版本和三种候选，各跑两轮，写四份结构化报告。第一份和第二份来自同一批观测。页面上的 32 次调用没有把重复评分计为再次查单。两条命令分别运行同一批查询。前者输出报告，后者重新查库、只读比对 18 个文件。返回 0 表示四份结论都符合固定预期。要让业务回归直接决定 CI 退出码，用下面的单例命令。

```sh
export PYTHONPATH=src
python -B -m integrations.oscar_orders --group matched --pair 1 --strategy focused --code v01
python -B -m integrations.oscar_orders --group matched --pair 1 --strategy focused --code v12
python -B -m integrations.oscar_commits --demo
```

上述三个进程预期依次退出 1、0、0。首条命令发现预设的来源错误。交互网页使用采集结果。重放同额错单页面的全部示例可用 `python -B -m integrations.oscar_orders.traces --check`。这个开关属于 `traces` 等复算子模块，不能直接加到上面的单例命令。各进程仅用独立的内存数据库。源码包包含这些集成，核心 wheel 不包含应用与实验数据。

## 数据来源与改编

This credit covers the adapted invoices and sorted line quantities, measurements, examples and figures in this integration, the storefront, read, freshness, transaction and MCP studies, the workbench and the guide.

Chen, D. (2015). [Online Retail](https://archive.ics.uci.edu/dataset/352/online+retail) [Dataset]. UCI Machine Learning Repository. [DOI 10.24432/C5BW33](https://doi.org/10.24432/C5BW33). [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/). The data was filtered, grouped into invoices, relabelled, paired and converted into relative positions, minute gaps and integer pence. All experimental requests, permissions, faults and cache schedules are our own. No endorsement or deployment by the data provider or Oscar is implied.

- [sample.json](sample.json) 中的 176 位买家、926 张销售发票、64 对常规样本、24 对同额样本和 24 对换人对照均由 [extract.py](extract.py) 生成。顾客和订单均重新编号，日期换成顾客内部的第几笔。轮换不改变顾客集合。
- [units.json](../oscar_page/units.json) 仅保留入选发票的排序后逐行件数，原订单别名与 [sample.json](sample.json) 对齐。数字保留了重复出现的件数，详情见[原生页面与列范围](../oscar_page/README.md)。
- [windows.json](../oscar_freshness/windows.json) 由[时间窗提取器](../oscar_freshness/extract.py)生成。排除静态组的 176 人。每个窗口仅含相隔的分钟数、上一张和最后一张销售发票的便士金额。提交、重试、通知和到期实验复用这些顾客。
- 原始 ZIP、顾客对照表、原始发票号、日期和商品行没有随包分发。金额和间隔仍来自公开账单，重编号本身不保证匿名。自己的数据应先完成用途与授权检查。不要把真实记录加入可分享目录。
- 商店代码使用 [Django Oscar 4.2.1](https://pypi.org/project/django-oscar/4.2.1/) 原生[客户历史订单视图](https://docs.oscarcommerce.com/en/latest/ref/apps/customer.html)，首轮商店只有订单抬头，金额来自原始发票明细。另在字段实验中补入每行件数。没有模拟税额拆分、退款、库存、支付、部署身份或成交后的整套业务。

## 从原表独立核对

只在需要检查抽样时，从 [UCI 官方 ZIP](https://archive.ics.uci.edu/static/public/352/online+retail.zip) 取得原文件。两个提取命令使用标准库读取，最后的审计另用 openpyxl 解析工作簿，重建分组并逐项对照。明细件数另用两个解析器按同一顾客的发票时序逐单核对。固定摘要见 [PROTOCOL.md](PROTOCOL.md)。若上游更换文件，脚本拒绝继续，需另立版本核查差异。

```sh
export PYTHONPATH=src
python -m pip install openpyxl==3.1.5
python -B -m integrations.oscar_orders.extract "$workdir/online+retail.zip" --check
python -B -m integrations.oscar_freshness.extract "$workdir/online+retail.zip" --check
python -B -m integrations.oscar_orders.audit "$workdir/online+retail.zip" --json
python -B -m integrations.oscar_page.units "$workdir/online+retail.zip" --check
```

`workdir` 指向上文创建的临时目录，文件名需与保存时一致。倒数第二步的 `oscar_orders.audit` 还会核对 `match_replies` 的配对。最后一步的 `oscar_page.units` 逐单核对明细件数。输出仅含聚合计数。这里有 2,757 位可排序顾客，共 3,799,146 个不同人的无序组合，只有 273 对最新金额相同。常规 64 对的同额数为零。去掉其中 128 人，剩 259 个同额组合、123 种重复金额。选择其中 24 种各一对，专门检查金额判定的盲点。

## 接入与测量边界

[适配器](adapter.py)和[直接断言](plain.py)按相同业务说明用模型分别生成。两组先用小型合成输入检查接口，未读取候选代码或原始账单。首次使用的计划不同，不能据此估算人力或节约比例。执行耗时的对照改用同一份固定计划和相同观测。

两个文件各有 46 个物理行。去掉空行和整行注释后，适配器 36 行，直接断言 40 行。另有 [shop.py](shop.py) 准备测试商店、[extract.py](extract.py) 整理数据。计数不含测试、候选实现、数据准备、身份系统和埋点改造。

[首次安装记录](first_use.json) 另测 0.5.0 已有源码和数据的使用者。macOS arm64，Python 3.12.14 已安装。用 Python venv 新建环境，pip 25.0.1 关闭缓存并从 PyPI 安装带 cachetools 的固定依赖。建环境 0.87447 秒、装依赖 49.06009 秒、执行 `focused / matched / 1 / v01` 并保存报告 2.79032 秒，总计 52.72488 秒。首次程序退出 1 是发现了预置错单。此后另测双样本提交实验 2.76901 秒，安装可选 MCP SDK 与 openpyxl 32.92341 秒。单机单次，网络、硬件、包索引及并行任务都会改变耗时。

## 结果与入口

| 复查内容 | 运行模块 | 固定结果 |
| --- | --- | --- |
| 三个等调用量方案和教学对照 | `integrations.oscar_orders.study` | [首轮](results.json) |
| 原顺序下自动选路 | `integrations.oscar_orders.plans` | [追加计划](plans.json) |
| 改变声明顺序、等长随机对照 | `integrations.oscar_orders.permutations` | [账单查表](permutations.json) |
| 按放行和拒绝位置匹配随机期望 | `integrations.oscar_orders.conditional` | [公平对照](CONDITIONAL.md) |
| 追加或指定两条必测 | `integrations.oscar_orders.regression` | [已知回归](REGRESSION.md) |
| 预算增长时保留旧路径 | `integrations.oscar_orders.retention` | [保留统计](retention.json) |
| 看过结果后的第四步排查 | `integrations.oscar_orders.revisit` | [独立复测](revisit.json) |
| 两步示例的 448 份判定 | `integrations.oscar_orders.traces` | [聚合与收据模板](traces.json) |
| 过期、通知延迟 | `integrations.oscar_freshness.study`、`integrations.oscar_freshness.delay` | [开票间隔](../oscar_freshness/results.json)、[延迟](../oscar_freshness/delay.json) |
| 新增、提交和回滚 | `integrations.oscar_commits` | [两线程试验](../oscar_commits/results.json) |
| 待发事件与重复通知 | `integrations.oscar_commits.outbox` | [投递结果](../oscar_commits/outbox.json) |
| 查询与缓存交付记录 | `integrations.oscar_reads` | [读范围](../oscar_reads/README.md) |
| 本机子进程 MCP | `integrations.oscar_stdio` | [逐次复验和计时](../oscar_stdio/README.md) |
| 预置会话、原生列表和预取 | `integrations.oscar_page` | [分页对照](../oscar_page/README.md) |
| 真实商品件数和明细列 | `integrations.oscar_page.fields` | [列与件数](../oscar_page/fields.json) |
| 进程内 MCP | `integrations.oscar_mcp` | [三对首样本](../oscar_mcp/results.json) |

在已设置 `PYTHONPATH=src` 的终端里，用 `python -B -m 模块名 --check` 检查某一项。MCP 需安装 `mcp==2.1.1`。定时测量独立于确定性检查。参见 [0.4.0 十轮对照](benchmark.json) 和 [0.5.0 十二轮对照](crossover.json)。后者每种执行顺序运行两次，三种实现都采用同一份直接断言计划，另将参考实现与同额首对 v10 的单次比较单列。

```sh
PYTHONPATH=src python -B -m integrations.oscar_orders.benchmark --compare-methods --rounds 12
```

归档中 `outcome_counts` 只存各种判定的聚合数量，`event_count` 对应待发方案的 `events`，只存不同事件数。两者与私有的逐次调用日志分开。未编辑预先固定的输入、试验条件或数值。
