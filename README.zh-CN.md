# RowProbeKit

RowProbeKit 是一个面向 Python 只读查询和 Agent 工具的本地回归测试库。它改变数据和调用顺序，核对回复、拒绝和记录来源。SQLite 适配器还可检查应用实际收到了哪些行。核心只需 Python 3.11+ 标准库，MCP 支持可选。

[从 4 件到 5 件](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=zh&case=mixed) · [回放接口响应](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=api&endpoint=list&control=after_render&check=combined&lang=zh) · [追踪两笔 £42 订单](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=amounts&sheet=2&binding=exchange&lang=zh) · [回放跨租户缓存串单](https://bryanxu3.github.io/RowProbeKit/#view=history&lang=zh) · [项目首页](README.md) · [English guide](README.en.md)

## 两版报价各有 4 件，为什么导出了 5 件？

Odoo Sales 的一张合成报价，编辑前后都是 **4 件、含税 55.01 美元**。销售员一次改完三行。本地客户端[先读 A，等保存后再读 B、C](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=zh&case=mixed)，取到了原来的 2 件 A、修改后的 2 件 B，再加 1 件 C。**六笔费用分摊全部正确，数量却多了 1 件。** 把[分页位置移到 B 后面](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=zh&case=balanced)，件数也对了，但 C 的新折扣仍然和 A、B 的旧条款拼不到同一版里。

[![编辑前后都是 4 件。导出沿用旧版 A，再拼入新版 B 和 C，合计 5 件，找不到相符的完整报价。](site/preview.snapshots.zh.png)](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=zh&case=mixed)

`main` 新增的 [`check_allocation_snapshots`](src/rowprobekit/snapshots.py) 要求整批导出符合一个仍然有效的完整版本。切到[隐藏 A 的条款](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=zh&case=mixed&hide=A)，编辑后版本仍有可能，需复核。[只隐藏 C](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=zh&case=mixed&hide=C)，A 和 B 仍足以排除两个版本。[整批重取](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=zh&case=retry)则通过。两个独立数据库中，Odoo 都返回了正确的明细，混用版本发生在本地客户端。

**请用当前源码复现。** [v0.5.0 下载包](https://github.com/BryanXu3/RowProbeKit/releases/tag/v0.5.0)尚无该接口及 `snapshots` 命令。以下示例仅需 Python 3.11+，输出目录须为新目录。最后一条命令预期退出 1，分别指出旧版与第 0 行第 2 项冲突，新版与第 0 行第 0 项冲突。行号和项号从 0 开始。

```sh
python3 -ISB integrations/odoo_snapshots/audit.py --check
python3 -ISB integrations/odoo_snapshots/audit.py --export balanced --out example-batch
python3 -ISB run.py snapshots example-batch/policy.json example-batch/writer.json
```

批准清单应由业务方独立提供，导出字段应在实际写入时记录。恢复原报价后，内容可能与编辑前完全相同。若还要确定具体用了哪一版，加入可信版本字段，并用 `--require-unique` 检查证据是否能在候选版本间唯一定位。详见[中文手册](project-docs/ORDERS.md#一张报价的三行能否同时成立)和[原生复跑说明](integrations/odoo_snapshots/README.md)。

## 总额和来源名单都对，费用分对了吗？

Odoo Sales 算出折扣和税费后，整张报价是 **55.01 美元**。按约定，北区应拿 A 的 60%、B 的 40%、C 的 50%，余数归南区。本地客户端[调换了 A 和 B 的比例](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#lang=zh&case=swap)。北区仍是 27.51 美元，南区仍是 27.50 美元。两区用到的来源也都是 A、B、C，可六笔分摊中有 **四笔金额错了**。

| 操作 | 结果 | 原因 |
| --- | --- | --- |
| [倒序拆成六行](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#lang=zh&case=split)或[按区合成两行](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#lang=zh&case=merge) | 通过 | 每条来源分给每个区的金额仍符合约定。 |
| [互换比例后丢失来源](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#lang=zh&case=missing&price=1251) | 复核 | A 的单价加一美分，含税总额多两美分。两种比例舍入后都让两区各多一分，仅看合计无法区分。 |
| [单价改为比原价高两美分](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#lang=zh&case=missing&price=1252) | 失败 | 含税总额多三分，互换后北区少拿一分、南区多拿一分。来源不全也足以判错。 |
| [两边分别舍入](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#lang=zh&case=round) | 失败 | C 共 11.01 美元，两边各拿 5.51 美元会多出一分。 |

使用当前源码中的 [`check_allocations`](src/rowprobekit/allocations.py) 时，先由独立业务规则给出每条来源分给每个目标的金额，统一用正整数表示最小单位。下面的小例子里，北区拿到 100 分，来源名单也对，但 A 和 B 的贡献金额调反了。

```python
from rowprobekit import check_allocations

approved = [
    {"source": "A", "target": "North", "amount": 60},
    {"source": "B", "target": "North", "amount": 40},
]
row = {
    "target": "North",
    "amount": 100,
    "parts": [{"source": "A", "amount": 40}, {"source": "B", "amount": 60}],
}
assert check_allocations(expected=approved, outputs=[row])["verdict"] == "fail"
assert check_allocations(expected=approved, outputs=[{**row, "parts": None}])["verdict"] == "review"
```

从最终写入步骤记录实际贡献。单笔来源未知用 `source=None`，整行缺少证据用 `parts=None`。明确给出贡献列表时，合计必须等于该行金额。返回的 `pairs` 按约定顺序标记各笔是否相符。请同时看整体 `verdict`。如果只在[第一次合并后检查](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_allocations/index.html#lang=zh&case=late&stage=before)，三种价格下都漏掉了后续改写。

两次新建数据库都用普通销售账号改价、重读并恢复同一份合成报价。分摊错误来自本地导出程序。查看[实验方法、适用边界和原生复跑步骤](integrations/odoo_allocations/README.md)，或在仓库根目录直接运行[小例子](examples/allocations.py)和独立审计。v0.5.0 下载包尚无该接口。

```sh
PYTHONPATH=src python3 -SB examples/allocations.py
python3 -ISB integrations/odoo_allocations/audit.py --check
```

## 两张报价都对，哪一行算错了？

Odoo Community 18 在两次独立建库后都返回了正确的 11 张报价、33 条明细。本地客户端将每对同额报价的[第 3 行互换](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_sales/index.html#lang=zh&case=mix&mode=kept&page=1&row=Q01&slot=3)，11 个总额仍然全对。保留来源能定位 6 张错配，只留总额则 11 张都需复核。

给[第 1 行加一美分](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_sales/index.html#lang=zh&case=mix&mode=kept&page=1&row=Q01&slot=1)，6 处错配全部漏过。改测第 3 行，6 处全部暴露。每次改价、重读和恢复都由普通销售账号在本机完成。错配是客户端设置的对照。[查看合成账本、实验协议和复算命令](integrations/odoo_sales/README.md)。

```sh
python3 -ISB integrations/odoo_sales/audit.py --check
```

## 单号和金额都对，还可能读到旧版本吗？

试试[改回原价](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=ledger&key=row&change=restore&signal=advanced)。第一笔订单从 £99.00 调到 £99.01，提交后再改回 £99.00。按最新单号分键，176 次复查的单号和金额都正确。若业务要求取自当前行版本，缓存里的 v1 已经落后于账本的 v3，**176 次全部失败**。[只保留单号](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=ledger&key=row&change=restore&signal=advanced&evidence=id)后，这 176 次都需要复核。

只看授权版本会漏掉 750 次新单，其中 [4 对同价](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=ledger&key=grant&change=append&signal=advanced&price=equal)连回复字节也相同。只看账本版本会漏掉 176 次权限收窄。[回补旧单](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=ledger&key=version&change=backfill&signal=advanced)后，先查最新单号和行版本可保留 176 次命中，但仍要查 176 次元数据。直接查单也是 176 次查询。[112 组本地 DRF 对照](project-docs/ORDERS.md#账本变了缓存还算新吗)还覆盖撤单、版本漏更和单机计时。

在当前源码目录用 Python 3.11+ 运行 [SQLite 示例](examples/revised_orders.py)并独立复算。实际版本应在填充缓存时与金额一起保存。命中后重新查版本，会把最新版本错贴到旧金额上。

```sh
PYTHONPATH=src python3 -B examples/revised_orders.py
python3 -ISB integrations/drf_orders/ledger/audit.py --check
```

```python
from rowprobekit import check_latest_version

bill = {"visible": ["B", "A"], "source": "B", "expected": 9900, "reply": 9900}
assert check_latest_version(**bill, expected_version=3, source_version=1)["verdict"] == "fail"
assert check_latest_version(**bill, expected_version=3, source_version=None)["verdict"] == "review"
```

## 买家仍然有权限，能看的订单变了怎么办？

同一位买家两次都通过鉴权。若按买家和授权版本分键，范围已经改变，版本号却没跟上，[收窄范围](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=window&key=revision&change=narrow&revision=held)会返回 **750 笔已无权查看的订单**。[放宽范围](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=window&key=revision&change=expand&revision=held)会返回 **750 笔仍可见、但已过期的订单**。只看回复，两种方向各能发现 746 次错误。另 [4 对同价订单](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=window&key=revision&change=narrow&revision=held&price=equal)要靠实际来源分辨。

在这份固定账本上，按买家和可见截止时间分键能处理全部测试变化。只有版本号改变时，按截止时间分键仍保留 176 次复查命中，按版本分键则多查 176 次。用 Python 3.11+ 可独立核对[本地 DRF 实验的 18 组结果](project-docs/ORDERS.md#同一位买家的可见范围变了怎么办)。也可以直接运行[同价缓存示例](examples/visible_orders.py)，依次看到超出授权、仍可见但过期、缺少来源和修复后的结果。

```sh
python3 -ISB integrations/drf_orders/windows/audit.py --check
PYTHONPATH=src python3 -B examples/visible_orders.py
```

测试自己的查询时，用独立账本提供按时间从新到旧的全部可见订单，用实际写入缓存的记录提供 `source`。来源或范围不明时传 `None`，金额相符也需复核。示例使用当前源码包。

```python
from rowprobekit import check_latest

assert check_latest(visible=["A"], source="B", expected=4200, reply=4200)["source"] == "outside"
assert check_latest(visible=["B", "A"], source="A", expected=4200, reply=4200)["source"] == "stale"
```

## 缓存按买家隔离，撤权后还能查到金额吗？

在本地 DRF 账单接口[切换同价买家](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&policy=shared&scenario=equal)。共用缓存键时，**52 次都取错了订单**，状态码和响应字节却完全吻合。改成异价对照，只看回复就能发现全部 52 次错误。

| 应用策略 | 同价切换时串单 | 撤权后返回 200 |
| --- | ---: | ---: |
| 共用缓存键，加载订单后鉴权 | 52 / 52 | 176 / 176 |
| [只按买家隔离](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&policy=scoped&scenario=revoked) | 0 / 52 | 176 / 176 |
| [只提前检查授权](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&policy=guarded&scenario=equal) | 52 / 52 | 0 / 176 |
| [两项同时启用](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&policy=fixed&scenario=repeat) | 0 / 52 | 0 / 176 |

两项同时启用仍能保留本人有权复查时的 176 次缓存命中。冷缓存下四组都会返回 403，后置鉴权仍会先查一单。[本地配对回放](project-docs/ORDERS.md#缓存命中后还会检查权限吗)采用公开账本和预置授权。用 Python 3.11+ 在 `main` 分支核对已保存的结果。

```sh
python3 -ISB integrations/drf_orders/latest/audit.py --check
```

## 序列化结束以后，谁还在改金额？

在本地 Django REST Framework 订单接口中，用同样六页、47 个金额做对照。12 个金额换成了另一张同价订单的值，返回的 JSON 连一个字节都没变。把改写位置往后移，判定就会变。

| 观察位置 | 12 个被换来源的金额 |
| --- | --- |
| [序列化字段](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=api&endpoint=list&control=equal_swap&check=combined&lang=zh) | 检出 12 个 |
| [观察结束后再改写](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=api&endpoint=list&control=after_render&check=combined&lang=zh) | 漏掉 12 个 |
| [把对象身份跟到最后的回调](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=api&endpoint=list&control=tagged_swap&check=combined&lang=zh) | 检出 12 个 |
| [回调丢失标记](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=api&endpoint=list&control=tag_loss&check=combined&lang=zh) | 12 个转人工复核 |

[接入方法和实测开销](integrations/drf_orders/README.md)采用与 Oscar 相同的 926 笔订单。3,846 对 GET 两侧各执行 5,792 次 SELECT。标记会改变测试中的 Python 值类型，要求能控制最后的写入点，观察结束后的同价替换仍可能漏掉。本实验使用当前仓库代码。

```sh
python3 -ISB integrations/drf_orders/audit.py --check
```

## 两笔订单都是 £42，金额拿反了能看出来吗？

在 Django Oscar 的合成订单回放中，对照 `R021` 和 `R022`。每次都能看到两个 £42，跟着连线可以查清模板实际用了哪笔订单。

| 模板对照 | 页面与账本 | 逐行核对金额来源 |
| --- | --- | --- |
| [原生页面](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=amounts&sheet=2&binding=native&lang=zh) | 一致 | 两行金额都来自各自的订单。 |
| [同价交换](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=amounts&sheet=2&binding=exchange&lang=zh) | 一致 | 两行金额都取自对方的订单。 |
| [漏记一次](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=amounts&sheet=2&binding=missing_event&lang=zh) | 一致 | 第一行来源待核实，第二行仍可确认。 |

单看第二行的金额来源，还不能区分两种问题。[只换金额](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=amounts&sheet=2&binding=exchange&row=2&lang=zh)时，标签是 `R022`，取值来自 `R021`。改成[整行调序](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=amounts&sheet=2&binding=reorder&row=2&lang=zh)，标签和取值都属于 `R021`，错的是它在列表中的位置。

另一次[固定账本回放](integrations/oscar_page/amounts/LEDGER.md)覆盖 926 笔订单，原生列表的 181 页都与账本一致。6 页含有同价订单。测试在每页人为交换第一对同价订单的金额来源，表格显示不变。[追踪模板取值](integrations/oscar_page/amounts/README.md)定位了全部 12 个错位单元格。

在 `main` 分支（`0.6.0.dev1`）的仓库根目录运行以下命令，离线核对两份结果。重新渲染页面需要另行准备 [Oscar 环境](integrations/oscar_orders/README.md)。

```sh
python3 -ISB integrations/oscar_page/amounts/verify.py --check
```

[便携版 v0.5.0](https://github.com/BryanXu3/RowProbeKit/releases/tag/v0.5.0) 尚未包含这项模板实验。解压后可打开 `index.html` 使用离线工作台，配套手册在 `project-docs/index.html`。

[会话对照实验](https://bryanxu3.github.io/RowProbeKit/research/session_boundaries/#equal-count-zh) · [图文手册](https://bryanxu3.github.io/RowProbeKit/project-docs/#history) · [生成自己的测试](https://bryanxu3.github.io/RowProbeKit/#view=builder) · [示例报告](https://bryanxu3.github.io/RowProbeKit/demo/) · [开发与研究指南](project-docs/README.md)

[订单实测](https://bryanxu3.github.io/RowProbeKit/#view=shop) · [接入手册](https://bryanxu3.github.io/RowProbeKit/project-docs/#orders) · [查询验证](https://bryanxu3.github.io/RowProbeKit/#view=builder&mode=sqlite) · [同一查询的 MCP 复核](https://bryanxu3.github.io/RowProbeKit/#view=release&pickup=filter) · [把已有函数接进来](project-docs/HANDLERS.md)

## 每对同价订单只查一行，能发现多少错误？

[从七对同价订单里各查一行](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=amounts&study=coverage&lang=zh)，八种页内互换都能报警。直接定位的只有 **18 个错格中的 9 个**。

如果两行能复用同一个来源，同样的七行只能发现 30 种变体中的 22 种。[再拿掉一条观测](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=amounts&study=coverage&model=reuse&loss=one&scope=all&lang=zh)，即使 14 行全查，也只有 16 种保证报警。[Django Oscar 回放](integrations/oscar_page/amounts/COVERAGE.md)基于 181 个原始页面构造受控变体。在 `main` 分支用 Python 3.11+ 核对保存的结果。

```sh
python -ISB integrations/oscar_page/amounts/coverage_audit.py --check
```

## 两位顾客各花 £75.60，缓存能分得清吗？

[同额错单](https://bryanxu3.github.io/RowProbeKit/#view=shop) · [真实列表与列范围](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=fields) · [缓存更新](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=time) · [提交与回滚](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=commit) · [漏检分析](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=plans&plan=88&inspect=v06) · [成本对照](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=cost)

客服先查 A，再查 B。两个订单都是 £75.60。只比较金额会通过，实际用的记录却仍然属于 A。切换“分开缓存”再核对来源，查看同一批查询下结论如何变化。

![两张同额发票在共用缓存下关联到不同顾客](site/preview.shop.png)

本机运行 [Django Oscar](https://docs.oscarcommerce.com/en/latest/ref/apps/customer.html) 的原生顾客历史订单查询。数据改编自 Chen, D. (2015) 的 [Online Retail](https://doi.org/10.24432/C5BW33)，UCI，[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。从历史明细筛选销售发票、重新编号，构造本地客服请求和适配器错误。没有线上部署或第三方漏洞结论。

- **检测效果。** 9 个预置错误中，每步重置发现 2 个，保留状态的首轮和独立断言计划各 5 个。追加的自动方案在同样每轮 22 次调用时发现 6 个，44、88 次分别发现 7、8 个。看过结果后才穷举的[四步漏检](integrations/oscar_orders/REVISIT.md)单列。三个正常对照均通过。按各步的授权条件匹配后，44 次预算的自动方案落后于随机期望，见[分层对照](integrations/oscar_orders/CONDITIONAL.md)。
- **实际代价。** 接已有查询的适配器 36 行，直接断言 40 行，均扣除空行与整行注释。两种实现由模型依据同一份约定分别生成，未提供候选代码。商店和数据整理另计。每组各 2,640 次调用，12 轮中位耗时分别为直接断言 160.12 ms，库合并两种判定 241.32 ms。给两者同样观测时判定一致。
- **原生列表。** 用 Django 测试客户端预置登录态，176 人、181 页，核对实际 HTML、订单归属和 17,236 行明细。批量加载同页订单后再限制字段，两轮的明细查询从 1,852 次降到 362 次，每行从 22 列变成 3 列。订单、金额和件数一致。[可重跑的变更对照](integrations/oscar_page/README.md)单独测了接入开销和响应时间。
- **[按单汇总](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=totals&aggregate=history)。** 同样查询 362 次，把求和交给数据库后，应用收到 1,852 条汇总，省去原先传入 Python 的 34,472 条明细。另一个本地对照显示件数完全正确，两轮仍多收到了 224 条同一顾客其他页的汇总。
- **独立取证。** 不信任页面上自报的来源时，观察 SQLite 实际取行与缓存命中。[本机 MCP 子进程](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=cost&channel=stdio)和直调各 5,376 次，逐条一致。每种通道都有 992 次回复正确却取了范围外的订单，含预置错误与重复测试。
- **订单更新。** 在另外 2,581 位顾客的开票间隔上做条件回放，15 分钟缓存导致 162 人命中旧单。另用双线程执行真实事务，发现仅清缓存仍可能被旧请求写回。可对比失效检查、丢失通知与待发事件重试。这些条件由实验指定。

只看结果可直接打开根目录 `index.html`。实际运行请用独立 Python 3.12 环境，在源码根目录执行。前两行仅供首次安装，最后一行会生成四份报告，输出位置见终端。核心库无需安装这些可选依赖。

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r integrations/oscar_freshness/requirements.txt
.venv/bin/python -I -B scripts/try_shop.py
```

只想看一次改动如何决定能否发布，依次运行下面两条。两版都显示正确的订单。前者按本例的三列要求退出 1，后者退出 0。每次都重新访问原生列表的本地变体，按页核对，保存结果可加 `--out` 并指定一个新 JSON 文件。

```sh
PYTHONPATH=src .venv/bin/python -B -m integrations.oscar_page.fields --case batched
PYTHONPATH=src .venv/bin/python -B -m integrations.oscar_page.fields --case lean
```

详细步骤见[接入手册](project-docs/ORDERS.md)、[数据来源与抽样复核](integrations/oscar_orders/README.md)、[实际取行](integrations/oscar_reads/README.md)、[进程内 MCP](integrations/oscar_mcp/README.md)和[子进程核对](integrations/oscar_stdio/README.md)。`python3 -B run.py schedule --budget 40 --lang zh` 可以在保留旧路径的条件下预览补测。加 `--require-path north revoked south` 固定一条[必测顺序](integrations/oscar_orders/REGRESSION.md)。`python3 -B run.py pairs examples/reply-pool.json --lang zh` 生成同额配对统计。这两条命令不执行实际业务请求。

## 单独查询都对，连着查却串了单

北区和南区的 R17 金额都是 4,200。先查北区，再查南区。候选把单号和视图用作缓存键，忘了租户。金额碰巧相同，第二次实际用的仍是第一条记录。打开[连续调用实验](https://bryanxu3.github.io/RowProbeKit/#view=history)，切换“回复与来源”，查看只比金额会漏掉什么。也能切换查看岗位变化、撤权、重复读取与证据缺失。

![单独查询和连续查询的回复相同，第二张凭单却沿用了北区记录](site/preview.history.png)

没有观察器时，试着[只改一张订单](https://bryanxu3.github.io/RowProbeKit/#view=history&scenario=values)。[标准库缓存示例](examples/cached_orders.py)的 SQL 已按租户过滤。把当前公司留在请求上下文里，9 条单步全部通过，但 27 条路径中有 8 条失败。将租户明确传给缓存函数后，27 条都通过。下面四行可以从源码根目录逐行运行，依次返回 **1、0、1、0**。

```sh
PYTHONPATH=src python3 -B examples/cached_orders.py
PYTHONPATH=src python3 -B examples/cached_orders.py --fixed
python3 -B run.py history --method shared --path north south --lang zh --out history-shared
python3 -B run.py coverage history-shared/history.json --lang zh
```

`history-shared/index.html` 是可单独打开的报告。展开“哪些顺序还没测”检查缺口。`coverage` 只列出测试范围。要接自己的工具，读[连续调用手册](project-docs/HISTORY.md)，或用 `python3 -B run.py init --history --out my-history` 生成包含两个工厂和独立预期的单元测试。

**可以复核的证据**　[合成预约对照](experiments/histories/README.md)在相同 1,062 次候选调用下，每步清空状态发现 3/8 个错误版本，保留前序状态发现 7/8。另有 4 个正确版本全部通过。已知漏检后才设计的[办公室切换补测](https://bryanxu3.github.io/RowProbeKit/#view=history&study=office&detail=1)单独保留。还可以[把八步缩成三步](https://bryanxu3.github.io/RowProbeKit/#view=history&scenario=repeat)，或通过[进程内 MCP](integrations/history_mcp/README.md)重跑。所有结论限于给定样本和顺序。

### 定位旧问题之后，还要保留完整流程吗？

在[交互页面](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#repeat-zh)中，先查北区，再经历一次拒绝，接着查北区和南区。这个例子要重复读取才写缓存。删掉拒绝那步仍会串单，删掉任意一次北区查询却会通过。要排查的线索是两次读取之间保留了什么状态。

以下命令需要 `main` 源码，已发布的 v0.5.0 不含 `--triggers`。请选择新的本地测试文件名。

```sh
python3 -B run.py history --triggers --method repeat --path north revoked north south --test test_repeat.py --lang zh
```

预期得到 `FAIL`，退出码 1。固定出错的最后一步，剩下的步骤保持原顺序，去重后共有 7 条路径。加上初始检查、两版各自的独立对照和重跑，共调用 196 次。最短复现是 `north → north → south`。

- `--json` 显示搜索结果，`--out` 和 `--verify` 仍以原计划的完整报告为准。包含输入的测试脚本和输入锁应单独保管，避免随报告公开。
- `--max-sequences 4` 限制每轮搜索量。路径没查完或证据有缺口时，生成的测试保留原计划。查完后，`--triggers --test` 还会补上缺失的极小路径。原有 `--shrink --test` 适合单独导出一条已确认的短复现。
- 自己的工具需要能重置状态、只读运行。可对照[同步和异步接口](research/trigger_sets/README.md)及[本地 MCP 验证](research/trigger_sets/mcp/README.md)。只有历史报告时，无法知道被删减的路径会发生什么。

打开[回归对照实验](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#transfer-zh)，把“所有极小路径”切到“完整流程与极小路径”。旧实现的第 6 步串单，换到另一个实现后，真正取错订单的是第 7 步。两条短路径都在这之前结束，因而全部通过。

在[这批本地用例](research/trigger_sets/transfer/README.md)中，保持单步对照不变，完整流程检出 23,056 组错误，只运行全部极小路径检出 9,274 组。保留原流程并补上极小路径，判定全部保留，分别执行时多调用 441,896 次。64,870 组对照共用了会话，且包含人为设置的错误，不能据此推算线上漏检率。

### 明明重新查过，为什么拿到的还是旧订单？

[切换查询与事务](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#visibility-zh)。同一个买家查两次订单。两次调用之间，另一个 SQLite 连接提交了第 2 单，两笔都付了 42 英镑。约定是每次调用都返回当时已经提交的最新订单。

| 第二次怎么读 | 工具内的 SELECT 次数 | 拿到的订单 | 同一连接随后直接查库 |
| --- | ---: | ---: | ---: |
| 复用查过的 QuerySet，每次独立事务 | 0 | 1 | 2 |
| 用 `.all()` 重新查询，两次共用事务 | 1 | 1 | 1 |
| 用 `.all()` 重新查询，每次独立事务 | 1 | 2 | 2 |

第一行沿用了缓存对象。第二行虽然拿到一个新对象，它仍然来自事务里较早的快照。第三行金额没有变化，记录来源已经不同。如果业务要求整段流程保持同一快照，需要按该约定重新定义预期。

安装 Django 5.2 后，从主分支源码根目录运行。程序复算[全部 18 种配置](research/trigger_sets/visibility/README.md)，只打印表中第二行对应的记录。`writer`、`reader`、`released` 分别是两次工具调用结束后，写连接、读连接和事务结束后的读连接直接查询到的订单编号。

```sh
python -IB research/trigger_sets/visibility/run.py --case equal clone session
```

保持 `.all()` 和同一个读事务，改用 [PostgreSQL 17](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#visibility-zh-equal-clone-session-rc)。读已提交级别第二次返回订单 2，可重复读和可串行化仍返回订单 1。对于复用旧对象的查询，三种级别都没有再执行 SELECT。此时即便返回结果相同，独立读探针仍可能看到不同的订单。

[跨数据库对照](research/trigger_sets/visibility/postgres/README.md)包括 54 种 PostgreSQL 设置。若希望在自己的 Django 测试中定位原因，可接入[单次读取检查器](integrations/django_visibility/README.md)。探针会额外查询一次，放在最后一个被测操作之后。缺少可信的提交记录时，检查器会提示复核。

### 查了订单，还是只数了条数？

[打开 Django Oscar 订单页的回放](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#orders-zh-equal-reuse_count-rows)。原版视图的三组对照都能正确返回最新订单。在本地故意复用旧页面、只重新执行 COUNT 时，监测能看到一次 SELECT，却没有拿到任何订单行。[15 组成对实验](integrations/oscar_visibility/README.md)中，有 2 组凭这条证据把原因缩小到“可能复用旧结果”，通过与否没有变化。

新建虚拟环境后，在当前源码的根目录逐条运行。每次都会创建独立的临时数据库。

```sh
python -m pip install . "Django==5.2.20"
python -IB examples/django_visibility.py fresh
python -IB examples/django_visibility.py reuse-count
python -IB examples/django_visibility.py unknown
```

三次分别通过、失败、需复核，退出码为 0、1、3。接入已有测试时，从 `rowprobekit.django_visibility` 导入 `check_visibility`。只有在独立观察到全部目标行时才传入 `fetched_keys`。取回两条记录，仍不能证明应用最终选了哪条。该接口在当前源码中提供，旧版 v0.5.0 下载包没有这个接口。

### 订单页取回了两行，卡片到底显示了哪行？

[比较两笔同价订单](https://bryanxu3.github.io/RowProbeKit/research/trigger_sets/#display-zh-equal-wrong_display)。第一笔和第二笔都是 42 英镑。控制器声明用第二笔，页面也确实查到了它。模板最终却用第一笔来显示金额。这时金额、声明和完整取行记录都可能通过。

[复现 18 组本地对照](integrations/oscar_visibility/selection/README.md)。8 组实际显示了旧单，其中 2 组只查声明会通过。再查金额过滤器最终收到的对象，1 组明确失败，1 组因无法确认哪次输出真正显示而转复核。两种检查在不同会话中完成。原版 Oscar 提供订单，错误由本地卡片引入。实验命令成功表示完成了回放，具体结论要看 `paired`。

[一次业务读取，同时核对两处来源](integrations/oscar_visibility/selection/single/README.md)。18 组结论与分开重放一致。每组跑两轮，共 36 个会话、200 次 SELECT。分开重放用了 72 个会话、392 次 SELECT。统计涵盖每次试验的首次读取，不含建表、造数。查询次数无法直接换算为响应速度。

在独立 Python 3.12 环境里，从**当前主分支**安装并运行[最小 Django 示例](examples/django_selection.py)。

```sh
python -m pip install . Django==5.2.20
python -IB examples/django_selection.py normal
python -IB examples/django_selection.py wrong-display
```

正常情况退出码为 0。最后一条命令故意显示同价旧单，退出码为 1，原因是 `wrong_selection`。换成 `wrong-claim`，页面正确，控制器却记录了旧单。换成 `hidden`，无法确定格式化函数是否提供了最终内容，退出码为 3，留待复核。

[多核对一个对象，实际要花多少代价？](integrations/oscar_visibility/selection/cost/README.md) 在两笔同为 £42 的本地订单上，只查声明、同次核对声明与展示对象，都执行了 3 次 SELECT，包括一次独立复查。分两轮核对用了 6 次。5 个进程内分别配对计时，正常展示和显示旧单时，同次核对相对只查声明的耗时差中位数分别为 +7.9 和 +3.9 微秒。两组都有快有慢，不能据此承诺线上延迟。

## 看见一条没有出现在回复里的记录

北区账号 A 查取书单 Q3。候选实现从 SQL 中去掉了取书号，改在 Python 里过滤。七组条件下回复都没变，包括一次撤权后的拒绝。但六组允许条件中，应用每次都先拿到了同账号的 Q9。这违反了事先写下的单行读取范围。打开[查询验证](https://bryanxu3.github.io/RowProbeKit/#view=builder&mode=sqlite)，在“取回再过滤”和“精确查询”之间切换，直接看区别。

![查询 Q3，实际收到 Q9 与 Q3，最终只回复 Q3 的状态](site/preview.query.png)

解压离线包后双击 `index.html` 就能操作。要复算，用 Python 3.11+ 在源码根目录逐行执行，不用先安装。前两条按设计退出 1，后两条退出 0。

```sh
python3 -B run.py query --out pickup-wide
python3 -B run.py explain pickup-wide/report.json --lang zh
python3 -B run.py query --method exact --out pickup-exact
python3 -B run.py explain pickup-exact/report.json --lang zh
```

打开 `pickup-wide/index.html` 核对两轮取行证据。`explain` 把同类问题归组，输出 Markdown，保留原判断。`query` 使用真实的内存 SQLite。浏览器内置例子回放相应的实测结果，个人样本只在浏览器中预览，下载测试后在本地执行。

| 你准备验证什么 | 建议从这里开始 |
| --- | --- |
| 两个租户有相同分区和单号，第一行恰好是目标 | [切换三种顺序，核对漏查与多取](https://bryanxu3.github.io/RowProbeKit/#view=report&sample=tenant-first&case=order-02&probe=base) · [业务状态变化](examples/tenants.edits.json) |
| 省掉账号条件，正常查询仍全部通过 | [只换账号，构造不存在的请求](https://bryanxu3.github.io/RowProbeKit/#view=builder&mode=sqlite&omit=account&method=first&missing=1) · [完整枚举](experiments/omissions/README.md) |
| 数据库里少了无关记录，原本可用的功能失效 | [移除其他行再测](https://bryanxu3.github.io/RowProbeKit/#view=builder&mode=sqlite&method=companion&presence=1) · [预约对照](experiments/dropin/README.md) |
| 已有同步或异步 SQLite 业务函数 | [接入说明和边界](project-docs/HANDLERS.md) · [可运行示例](examples/sqlite_service.py) |
| 工具升级或授权调整 | [发布复核](https://bryanxu3.github.io/RowProbeKit/#view=release) · [权限清单](https://bryanxu3.github.io/RowProbeKit/#view=access) · [样本检查](https://bryanxu3.github.io/RowProbeKit/#view=builder&mode=keys) |

观察范围是测试连接实际交给 Python 的结果行。内部扫描、其他连接和任意外部服务不在观察范围内。零行、缺少观测和没有发生调用分别记录。若没有足够证据支持通过，且未确认违规，工具会标为待复核。

### 接到自己的 Python 项目

```sh
python3 -B run.py init --sqlite --out my-check
PYTHONPATH=src python3 -B my-check/test_rowprobe_sqlite.py --check-only --lang zh
```

初次运行会复现多取一行。在 `my-check/test_rowprobe_sqlite.py` 中将 `METHOD = "filter"` 改为 `METHOD = "exact"`，只重跑第二条命令。看到通过后，用自己的只读函数替换 `candidate`。文件包含合成原值，和可分享的报告分开保存。`--check-only` 只打印当前文件的简报，省去该开关就会生成报告。这里使用 macOS 或 Linux 的终端语法。

## 复核一组工具升级

在源码根目录逐行运行，使用尚不存在的输出目录。完整流程见[发布指南](project-docs/RELEASE.md)，用例设计与漏检分析见[接入实验](experiments/adoption/README.md)。

```sh
python3 -B run.py keys examples/pickup.keys.json --omit ticket
python3 -B run.py access examples/scope/approved.csv examples/scope/candidate.csv
python3 -B examples/recordings.py --out log-demo
python3 -B run.py replay log-demo/plan.json log-demo/accepted.json log-demo/candidate.json
python3 -B run.py init --release --out release-demo
PYTHONPATH=src python3 -B release-demo/generate.py
```

`keys` 预期退出 **3**，现有数据无法暴露漏掉 `ticket` 条件的错误，需要补样例。`access` 和 `replay` 预期退出 **1**，分别发现新增授权和多取一行。最后两条命令生成包含两个工具的发布样例。

![离线实验台并排展示两条同值订单、错选路径和三种检查的结果](site/preview.zh.png)

## 先看一个会骗过测试的例子

用浏览器打开根目录的 `index.html`，无需登录或起服务。首页从 `pair-06` 开始，两笔订单状态相同。点 **只改乙**，甲的查询结果也变了。再选图表下的 **索引冲突**，点 **看查询**。这一次所有返回值都正确，只有查询选中行的记录能揭示错配。

从实验台点 **查看回归报告** 会保留所选订单对和条件。要看另一组独立的合成订单实验，切换案例选 **订单查询**，或直接打开[默认报告](https://bryanxu3.github.io/RowProbeKit/#view=report)。依次看“多取一行”“权限撤回”“缺少行记录”。点标题旁的发布状态，分开查看允许查询、应当拒绝和选中行证据。切换修复版即可比较。两个实验的数据和计数各自独立。

**切换案例** 还可查看[跨租户订单](https://bryanxu3.github.io/RowProbeKit/#view=report&sample=tenant-first&case=order-02&probe=base)、库存汇总、[权限预览](https://bryanxu3.github.io/RowProbeKit/#view=report&sample=roles-merged)、MCP 续借和 MCP 脱敏。也可以点 **打开报告**，把本工具生成的 `report.json` 拖进页面。文件在本地做结构、判定和汇总核对，页面刷新后恢复演示。导入框不接受契约和原始采集。

## 五分钟跑起来

在源码根目录执行。默认命令不联网。示例目录需为新目录或空目录。

```sh
python3 -B run.py demo --out rowprobe-demo
python3 -B run.py check rowprobe-demo/contract.json rowprobe-demo/v1.json rowprobe-demo/v2.json
python3 -B run.py check rowprobe-demo/contract.json rowprobe-demo/v1.json rowprobe-demo/v2-fixed.json
```

第二条命令预期退出 1，故意引入的候选问题会被拦下。第三条预期退出 0。`check` 加 `--out 目录` 可生成 `index.html`、`report.json`、`junit.xml`。建议每次运行使用新目录。只有完整、未编辑、能用当前模板还原的三份普通报告可以原地更新。遇到同名网页或不完整的文件组会退出 2。`--json` 在标准输出给出同一份结构化报告。

| 退出码 | 意义 | 发布动作 |
| --- | --- | --- |
| 0 | 候选行为符合约定，对照证据完整 | 通过这组检查 |
| 1 | 候选至少有一处已观察到的矛盾 | 暂缓并检查对应条件 |
| 2 | 输入、采集或输出过程有问题 | 先修复测试，不采用旧报告 |
| 3 | 没有确定的候选失败，但证据不足 | 补齐证据再决定 |

`demo` 和 `init` 成功时均退出 0。它们只生成样例或测试文件。

## 接入自己的查询

**先用浏览器做一份。** 打开[生成测试](https://bryanxu3.github.io/RowProbeKit/#view=builder)，选一个字段类型，再选“取末行”或“按编号”。页面并排试算两个插入顺序。下载 `test_rowprobe.py` 到项目根目录，运行 `PYTHONPATH=src python3 -B test_rowprobe.py`。终端会打印新生成的报告地址。直接执行会把报告放入 `artifacts/` 的新子目录。普通 `unittest` 发现只做断言。下载的文件包含所填的值，请使用合成数据。

**也可以从命令行开始。** 下面生成另一个可直接改的运单样例。

```sh
python3 -B run.py init --out rowprobe-starter
PYTHONPATH=src python3 -B rowprobe-starter/test_lookup.py
```

模板里有两件同一提货点的包裹。将 `CANDIDATE = by_tracking_id` 改成 `CANDIDATE = by_depot`，再次执行测试，应该看到 `INVARIANT_CHANGED` 和 `RESPONSIVE_STUCK`。把候选实现换成自己的函数。需要把数据访问替换为当次传入的隔离快照，不要指向生产服务。

如果查询约定与插入顺序无关，`check_records` 还能轮换顺序。下面模拟按最后一行取值的错误，目标恰好排最后时原始测试会通过。

```python
from rowprobekit import check_records, save_report


def exact(rows, key):
    return {"ready": rows[key]["ready"]}


def newest(rows, key):
    return {"ready": rows[next(reversed(rows))]["ready"]}


result = check_records(
    exact,
    newest,
    records={"other": {"ready": True}, "buyer": {"ready": True}},
    target="buyer",
    field="ready",
    alternate=False,
    expected={"ready": True},
    changed={"ready": False},
)
print(result["verdict"])  # fail
save_report(result, "lookup-report")
```

`check_records` 默认循环左移，`order-02` 表示向左移一位。`other-01` 始终指原始第 1 条的编辑。原始第 1 条是目标时，编号 01 留空。需要固定顺序时传 `rotate=False`。如果原值有真有假，可将 `alternate=False` 换成 `alternates={"other": True, "buyer": False}`，并把 `other` 的原值改成 `False`。两种写法只选一种，映射必须覆盖全部记录，每行都要有真实变化。

上述代码可在安装包后运行，也可在项目根目录将 `src` 加入 `PYTHONPATH`。只需固定两条同值记录时用 [check_pair](examples/pair.py)。处理业务拒绝、独立选中行记录或异步调用时用 [capture / capture_async](project-docs/PROJECT_GUIDE.md)。[MCP 示例](integrations/mcp_sdk/README.md) 使用官方 SDK 的进程内客户端和服务端。

## 一个跟企业权限有关的例子

某个角色可以核验手机尾号，也能查看邮箱。有人申请查看手机尾号，这两条权限能合在一起算已覆盖吗？如果业务要求同一条有效授权完整匹配，就不能把不同记录的字段和操作拼起来。

[权限检查示例](examples/grants.py)用 `check_grants` 逐项验证员工、系统、功能、字段、操作和数据范围。运行 `PYTHONPATH=src python3 -B examples/grants.py`，先看跨记录拼接怎样失败，再看逐行核对怎样通过。它检查只读查询是否准确，实际审批仍要结合岗位和申请理由。

[独立设计的合成测试](experiments/entitlements/README.md)首轮发现 8 个错误实现中的 5 个，另有 2 个正确对照均通过。看过漏检后加入针对性回归检查，结果另列。同一项研究还展示了为什么穷举 131,586 种受限输入也可能看不见两类问题。

## 实验回答了什么

从 [τ-bench 固定版本](https://github.com/sierra-research/tau2-bench/commit/989d3285ae669e49503324bdb9981bf14fccedeb) 的公开零售样例中选取 16 对订单，重新编号。4 对正常，12 对运行自写的错误查询。四种原始状态各有一个正常对照和三个错误情形。

| 证据 | 检出构造的错选 | 正常误报 |
| --- | ---: | ---: |
| 原始快照 | 4/12 | 0/4 |
| 逐次改变乙、甲，核对三组输出 | 8/12 | 0/4 |
| 再核对 SQLite 返回的行标识 | 12/12 | 0/4 |

**换个插入顺序，12 个错误查询也可能全部碰巧选对。** 这时实际错选数为零，检出比例没有分母。直接断言在相同证据下和本工具表现一致。选错标签与选中行检查共享 `rowid` 信号。这些数字只解释本地构造的场景，不能推算真实检出率或官方基准成绩。

- [零售取样、基线与独立复算](experiments/retail/README.md) 和 [13 种排列与改动条件](experiments/sensitivity/README.md)
- [本地 MCP 借阅示例](integrations/mcp_sdk/README.md) 核对一次续借是否错误影响同书其他副本
- [字段保护变化与 MCP 回放](integrations/catalog_mcp/README.md) 核对工具定义不变时的脱敏变化
- [归属和撤权对照](experiments/boundaries/README.md) 列出两项外部合成实验的证据范围，不计入复算套件
- [相关论文与开源工具](project-docs/RESEARCH.md) 说明已有方法、差异、反例和仍需验证的问题

## 主分支上的后续研究

以下实验在 v0.5.0 发布后加入，请在 `main` 分支的源码根目录运行。

### 检出了九个故障，能区分是哪一个吗？

给同一发票接口注入九种已知故障。只保留每个会话是否失败时，最少 14 次调用就能全部检出，但其中七个故障给出的判定序列完全相同。要区分全部 36 对故障，需要 22 次调用。如果失败后继续执行并保留每一步的判定，只需 15 次。

这里固定八条必测冷启动，每个会话最多八步，重置成本为零。独立程序验证了成本下界。另一次[本地 Django Oscar 回放](research/minimum_replay/oscar.json)逐步核对了 4,590 次调用的结果。每次拿掉一个故障重新设计检测方案，九次只命中五个被拿掉的故障。故障来自实验处理器，不能据此推断 Oscar 或未知故障的情况。

[对照七种故障的判定序列](research/minimum_replay/README.md#the-seven-way-collision) · [最优性验证](research/minimum_replay/PROTOCOL.md) · [用自己的回放结果求解](research/minimum_replay/INPUT.md)

```sh
python3 -I -S -B research/minimum_replay/run.py
python3 -I -S -B research/minimum_replay/audit.py --deep
```

### 少了一条判定，还能分清故障吗？

原来的 15 次方案丢失第 14 条判定时，会漏掉一个故障，另有两个故障无法区分。如果要容忍任意一条判定缺失，在相同的九个注入故障、会话长度和重置约束下，最少需要 **20 次调用**。保留已有路径再补测，最少需要 **21 次**。

[在本地移除第 14 条判定](research/missing_verdict/README.md#inspect-one-missing-result) · [独立下界验证](research/missing_verdict/METHOD.md) · [用自己的测试矩阵](research/missing_verdict/INPUT.md)

## 安装与验证

使用独立虚拟环境在源码根目录执行 `python -m pip install .`。可选的 `python -m pip install '.[mcp]'` 安装经过验证的 SDK 版本。安装构建依赖可能需要联网。执行 `python -m pip wheel --no-deps --wheel-dir dist .` 构建 wheel 后，可在虚拟环境中执行 `python -m pip install --no-index --no-deps dist/rowprobekit-0.6.0.dev1-py3-none-any.whl`。安装后可将 `python3 -B run.py` 换成 `rowprobekit`。

```sh
python3 -B scripts/verify.py
PYTHONPATH=src python3 -B experiments/retail/replay.py --pair pair-08
PYTHONPATH=src python3 -B examples/order_sweep.py
```

[验证手册](project-docs/DECISIONS_AND_COMMANDS.md) 说明其他测试、适配器依赖和报告字段。核心不接受服务器地址，不自动运行外部工具。**只使用你控制的只读合成环境。** 原始采集保留查询返回值，保留在本机。普通报告排除请求、业务值和来源令牌，但会展示用例名、工具名、版本名及契约指纹。请使用公开代号，分享前复核内容。

[上游 MIT 许可](experiments/retail/LICENSE.sierra.txt) 随改编样例保留，适用于相应的上游材料。代码采用 [MIT 许可](LICENSE)，UCI 衍生数据沿用 CC BY 4.0。详见[数据归属与改编说明](THIRD_PARTY_NOTICES.md)。
