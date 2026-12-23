# 一份报告怎样变成可以核实的证据

[离线阅读](https://bryanxu3.github.io/RowProbeKit/project-docs/#overview) · [电商订单实测](ORDERS.md) · [连续调用](HISTORY.md) · [查询验证与接入](HANDLERS.md) · [发布复核与权限清单](RELEASE.md) · [接入对照与漏检](../experiments/dropin/README.md)

RowProbeKit 在固定请求下分别改动目标记录和无关记录，验证工具升级后哪些业务结果应该变化、哪些应保持不变。对有缓存的查询，还会先单独执行同一请求，再放入保留状态的调用序列，比较回复与来源。

在本地打开[实验台](https://bryanxu3.github.io/RowProbeKit/)，选择两笔状态相同的订单。依次修改目标订单和另一笔订单，观察回复会跟着哪一条变化。点击“看查询”可以查看 SQL 和复算命令。

| 想解决的问题 | 阅读入口 | 随手验证 |
| --- | --- | --- |
| 想用最短的时间看懂字段最小化 | [原生列表](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=fields&method=original) | 先合并同页查询，再精简返回的字段，比较件数、列数和耗时 |
| 想核实工具说的来源是否可靠 | [独立取证](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads) | 观察实际取行、缓存命中与拒绝前的读取，再用 MCP 逐次对齐 |
| 想看真实电商应用接入需要什么 | [订单实测](ORDERS.md) | 比较两张 £75.60 发票，再看提交新单后为何仍会查到旧单 |
| 一次全绿能否说明缓存没问题 | [连续调用实操](HISTORY.md) | 北区先查，南区再查。关闭来源核对，观察结论变化 |
| 缺少选中记录的编号怎么办 | [换数据验证](https://bryanxu3.github.io/RowProbeKit/#view=history&scenario=values) | 只改乙单，甲公司的 X1 本应保持不变 |
| 如何把一段长记录交给开发重现 | [重复后缓存](https://bryanxu3.github.io/RowProbeKit/#view=history&scenario=repeat) | 运行独立的三步脚本，检查两轮错误是否相同 |
| 调用预算相同时怎样补测 | [预约 c09](https://bryanxu3.github.io/RowProbeKit/#view=history&detail=1&study=office) | 对照只换预约号、只换办公室的结果 |
| 只剩时间看一个案例 | [跨租户同号订单](https://bryanxu3.github.io/RowProbeKit/#view=report&sample=tenant-first&case=order-02&probe=base) | 先点“只改 B 的 X1”，再点“精确查询” |
| 应用确实多取了一行，怎样用证据解释 | [查询验证与接入](HANDLERS.md) | 运行 `python3 -B run.py query`，检查回复和实际取行 |
| 同一个查询接进 MCP 后有什么变化 | [取书复核](https://bryanxu3.github.io/RowProbeKit/#view=release&pickup=filter) | 比较精确、过滤、缺文本三种情况 |
| 只用正确请求，哪些列可能没测到 | [条件遗漏实验](../experiments/omissions/README.md) | 比较目标在前、目标在后与未命中请求 |
| 一次成功返回为什么也可能取错人 | [项目指南](PROJECT_GUIDE.md) | 比较 `pair-06` 和 `pair-08` |
| 要接入自有查询，应写哪些代码 | [接入与命令](DECISIONS_AND_COMMANDS.md) | 生成运单测试，把查询键改成提货点 |
| 已有框架能做哪些事，为什么还值得做这个 | [研究与局限](RESEARCH.md) | 改动插入顺序，让有缺陷的查询碰巧通过 |
| 如何辨别授权记录被错误拼接 | [权限预览实验](../experiments/entitlements/README.md) | 先看 v10 漏检，再看补充用例 |
| 怎样复核报告和实验 | [结果复核](VERIFICATION.md) | 运行 `python3 -I -B -S scripts/verify.py` |
| 代码入口、安装和示例 | [中文说明](../README.zh-CN.md) · [English](../README.en.md) | 本地打开实验台或运行 `python3 -B run.py --help` |

## 哪些材料可以单独使用

**任何具备现代浏览器的人**都可以在本地打开根目录 `index.html`。八个主视图、多个示例和中英文切换都在同一文件中。实验台、报告和研究数据来自已保存的计算结果。[生成测试](https://bryanxu3.github.io/RowProbeKit/#view=builder)在浏览器里按选定规则试算，下载的脚本可以用 Python 实测。只有主动点击来源链接时才需要网络。普通报告与连续调用报告都可以从“回归报告 → 打开报告”中读取。文件在当前页面内解析，刷新后回到内置案例。

**有 Python 3.11 或更高版本的人**可以离线运行核心、订单与库存样例、公开零售实验和顺序实验。只想试一个小例子时看 [examples/pair.py](../examples/pair.py)。需要改变插入顺序时看 [examples/order_sweep.py](../examples/order_sweep.py)。需要验证实际选中行时看 [examples/stock.py](../examples/stock.py)。

**MCP 与 Oscar 扩展**需要额外安装依赖。图书续借和联系方式示例使用进程内 SDK，联系方式来自内存 SQLite 里的合成订单。零售案例使用独立的 Django Oscar 内存商店，包含原生列表、测试客户端和 MCP 子进程。每项实验分别核对工具调用和结果。

## 怎样比较不同证据

1. 在[库存汇总](https://bryanxu3.github.io/RowProbeKit/#view=report&sample=extra-row)中先核对回复，再加上选中行。总数正确时也可能多取南仓记录。一律拒绝会阻断正常查询。
2. 在[取书复核](https://bryanxu3.github.io/RowProbeKit/#view=release&pickup=filter)中，7 组回复都和基准相同，但 6 组允许请求各多取了 Q9。这里能观测交给 Python 的行，不能推断数据库内部扫描了哪些页。
3. 在[客服查单](https://bryanxu3.github.io/RowProbeKit/#view=shop)中切换同额与轮换对照，检查业务金额能否单独识别错单。[提交时序](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=commit)还展示了过期读回填和通知丢失。
4. 在[订单列表](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=list&contract=next_required)中，五位顾客有第二页。切换必读和允许预取的规则，再比较批量查询前后的列范围。查询次数和读取列数是两项独立指标。
