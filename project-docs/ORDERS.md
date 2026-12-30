# 金额答得对，怎么证明用的是这张订单？

[同额错单](https://bryanxu3.github.io/RowProbeKit/#view=shop) · [独立取证](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads) · [明细字段](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=fields) · [订单汇总](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=totals) · [缓存更新](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=time) · [提交时序](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=commit) · [检测效果](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=plans) · [接入成本](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=cost)

一位客服在同一工作台里接待两位顾客。A 问最新一单多少钱，系统回答 £75.60。切到 B，回答还是 £75.60。独立账单显示两个人的最新订单确实都是这个数。只对金额，整条链路看起来一切正常。

**给 B 的回答究竟用了哪张订单？** 在第一对样本里，B 应该使用 `o00892`，共用缓存却拿出了 A 的 `o00683`。把答案和答案来自哪里分开，才能解释“金额相同”和“订单正确”为什么是两件事。

![两笔 £75.60 在金额上完全相同。预期订单属于 B，实际使用的记录仍属于 A。](../site/preview.shop.png)

订单实验共用一份公开零售数据，各自的计数单位不同。连续调用按故障**版本**计数，客服取证按**调用**计数，原生页面按**分页位置**计数。

## 先亲手做一次判定

打开[第一对顾客](https://bryanxu3.github.io/RowProbeKit/#view=shop&group=matched&mode=reply)，选择“只看金额”。此时检查通过。切到“核对来源”，两张凭单金额没有动，右下角订单编号却不同，结论变成失败。再选“分开缓存”，订单号也一致了。最后切回“共用缓存”，换成“换人对照”。这次只比金额也能发现错误。**代码没有变，数据能否暴露问题变了。**

网页展示本地应用已经执行过的结果。点击“导出报告”可取得所选顾客、候选和核对方式对应的 JSON。报告不含发票金额和原始顾客号。要重新查库，在源码根目录执行下面的命令。

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r integrations/oscar_freshness/requirements.txt
.venv/bin/python -I -B scripts/try_shop.py
```

前两行只供新环境安装，已有环境直接执行第三行。脚本输出一份新建的 `artifacts/orders-…/index.html`。不用登录，也没有后台常驻服务。商店在内存里重建，报告留在本地。四份结果共 32 次工具调用、30 次真实订单查询，来自一个无缓存参考和三个候选。第一、二份对同一次观测用两种判法。

| 报告 | 预期现象 | 应该怎么处理 |
| --- | --- | --- |
| 只比金额 · v01 | 通过 | 这个结果只能说明金额符合预期 |
| 核对来源 · v01 | 失败 | 在 `A1F → B1F` 的第二步核查共用缓存 |
| 分开缓存 · v12 | 通过 | 在当前静态账本上通过，更新后的行为还要另测 |
| 缺少来源 · v09 | 复核 | 补观察点。不能默认拼出“正确”的来源，也不能直接认定选错 |

想让同事复算时，把脚本最后一行的路径去掉末尾的 `/index.html`，将目录传给 `--verify`。例如先指定一个全新的输出目录，然后原地复核。

```sh
.venv/bin/python -I -B scripts/try_shop.py --out "artifacts/check-orders"
.venv/bin/python -I -B scripts/try_shop.py --verify "artifacts/check-orders"
```

复核时重建同一个商店，再跑一遍 32 次调用。脚本逐字节比较四组 JSON、HTML、Markdown、JUnit 和总览、计数文件，共 18 份。运行耗时会变化，原始耗时只校验格式与范围。这个检查回答“相同版本的代码与数据能否重现”，无法证明文件由谁生成。已有目录不会被覆盖。

## 真实接入到了哪里

原始数据来自 Chen, D. (2015) 的 [UCI Online Retail](https://archive.ics.uci.edu/dataset/352/online+retail)，按 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 使用。原表是一行一件商品明细，同一次购买可以有很多行。把同一张合格销售发票上的数量乘单价后相加，统一换成整数便士。保留重复行，排除归属、时间或价格无法确定的发票和非销售记录。业务口径是开票时的销售额，不抵扣未来退款。订单号和顾客号重新编号。

| 统计单位 | 数量 | 为什么保留这层分母 |
| --- | ---: | --- |
| 商品明细 | 541,909 | 一行明细不能当作一名客户或一次问答 |
| 原始发票 | 25,900 | 按整张发票检查归属及价格 |
| 可用的销售发票 | 18,468 | 4,331 位买家至少有一笔 |
| 能比较最新与上一笔的顾客 | 2,757 | 排除只有一笔或同分钟多单导致先后不明的人 |
| 静态查单组 | 176 人，926 笔 | 128 人常规配对，另 48 人专门做同额和换人对照 |
| 后续订单更新组 | 2,581 人 | 排除前 176 人。每人只取最后一次更新，后面的试验重复使用这组人 |

第二个读取程序用 openpyxl 再读原始表，逐笔核对顾客选择、发票顺序、便士金额和时间间隔。[抽样说明、来源和复查命令](../integrations/oscar_orders/README.md)记录了固定数据摘要和筛选标准。2,757 人有 3,799,146 种两人组合，其中只有 273 对最新金额相同。因此常规组碰巧一对同额都没有并不奇怪。**刻意找同额样本能检验一种盲点，不能拿这 24 对去估计日常事故比例。**

应用用 [Django Oscar 4.2.1](https://pypi.org/project/django-oscar/4.2.1/) 的[客户订单历史视图](https://docs.oscarcommerce.com/en/latest/ref/apps/customer.html)。在内存 SQLite 完成迁移，把重新编号的订单写进去。静态实验随后将连接切为只读。`RequestFactory` 构造当前客户的查询，`request.user` 来自测试环境的已知映射。`OrderHistoryView.get_queryset()` 按该用户筛选，按时间从晚到早排序，取第 1 或第 2 张。每次真正执行查询，只取订单编号和总额。正式评分前，用这些查询逐笔核对了 926 张销售发票，全部与导入前的账单一致。

授权范围、客服请求和故障实现由实验提供。真实的是历史交易和运行中的开源后端。实验未使用原商店的客服操作日志，也没有连接线上商店。故障均在测试适配器内。真实登录、整套支付和跨网络授权流程不在这次验证内。

## 从请求追到实际记录

```mermaid
flowchart TD
    Q["客户 B 的最新订单<br/>已绑定身份与授权"]
    Q --> R["运行工具<br/>查询或命中缓存"]
    Q --> T["预先整理账单<br/>不调用被测查询"]
    R --> U["实际返回 7560 便士<br/>记录 o00683"]
    T --> W["预期返回 7560 便士<br/>记录 o00892"]
    U --> X["金额一致<br/>来源属于 A"]
    W --> Z["金额一致<br/>应取 B 的订单"]
```

从[适配器](../integrations/oscar_orders/adapter.py)读起。`make_trial(pair)` 建好所有请求、独立预期和要跑的顺序。`adapt(factory)` 在每条路径开始时生成一个新工具实例，同一路径内共享状态。每个请求传入当前顾客、顺位和授权。每个业务处理器都提供三项观测，分别是状态、便士金额、实际使用的订单别名。

```python
status, pence, origin = handler(request)
if status == "ok":
    return ok({"pence": pence}, sources=None if origin is None else [origin])
if status == "denied":
    return denied()
if status == "unavailable":
    return unavailable()
raise ValueError("Unexpected invoice status")
```

最容易写错的是 `origin`。缓存命中时不执行 SQL，需要从缓存值中带出最初关联的订单别名。若改成从“当前用户应该看到什么”去填来源，就会把原本要查的问题藏掉。SQL 执行次数也不能替代这个观察点。第二次没有发出查询，仍然可能给了错误记录。反过来，即使最终回复关联正确，也不能据此断言中间没有多读别的记录。后者看[查询与取行](HANDLERS.md)。

依次看 [业务映射](../integrations/oscar_orders/business.py)、[实际查询](../integrations/oscar_orders/shop.py)、[候选工具](../integrations/oscar_orders/variants.py) 和 [HistoryTrial](../src/rowprobekit/history.py)。`capture` 记录观测，`assess_both` 从同一批记录分别生成仅回复和含来源的两种结果。换判定规则时不会重新询问数据库，因而不会把第二轮恰好不同的应用状态错当成判定能力的提高。

## 客服说自己查对了，怎么再核实一次

设想工单标题和金额由两个函数提供。标题从当前页面读取，已经切换到 B。金额从共用缓存拿，仍然取的是 A 的单。A、B 金额一样。**即使同时检查金额和页面编号，两项都能通过。** 这就是信任业务函数自报来源的局限。

打开[独立取证](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&group=matched&flow=mixed)。看右边第二步。A 先查，B 接着查，B 被拒绝一次，然后恢复。两轮各跑同样四步。第二步没有 SQL，数据库观察器无法解释成功回复从哪来，应留给复核。把成功命中的缓存条目也记下来，才看出拿的是 A 的单。换成“分开缓存”，SQL 仍有空白，合并观察却能证明用的是允许的记录。

| 同额组中的三种已知问题 | 看回复和页面编号 | 再去哪里查 |
| --- | --- | --- |
| 共用缓存串单 | 两项正确 | 在读取 LRU 的边界记录实际交付的订单，不能把页面上预期的编号当来源 |
| 预取两单却只展示最新一单 | 两项正确 | 查看数据库实际交给 Python 的行，按当前单笔规则，上一笔属于额外读取 |
| 先查单，再回复无权查看 | 拒绝看起来正确 | 核对拒绝前有没有取行。此处已事先约定拒绝时不允许取单 |

[SQLite 观察器](../integrations/oscar_reads/monitor.py)在本次调用中临时给新游标设置 [row_factory](https://docs.python.org/3.12/library/sqlite3.html#sqlite3.Connection.row_factory)。应用每收到一行就记录一个已知别名。没有可用的编号就记未知，不能把“没看见编号”解释为“没读取”。[接入层](../integrations/oscar_reads/bridge.py)用 Django 的 [execute_wrapper](https://docs.djangoproject.com/en/5.2/topics/db/instrumentation/) 另算 SELECT，在缓存交付处记录命中。这只能覆盖接入的连接和缓存，不能观察数据库内部扫描、其他连接和未接入的缓存。取到某条记录和最终答案依赖它也是两个问题。

### 把这四步放进 MCP 子进程

[本机 MCP 对照](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=cost&channel=stdio)用一个客户端和一个独立的本地服务进程。客户端只传一次性关联号。服务端按预定脚本绑定顾客与授权，返回状态和金额，同时把每步读取投影写入私有临时目录。结束时按序号和关联号一一匹配。少一行、重复、错序或与直调结果不同都会使复测失败。关联号用于把两份记录对上，不能充当身份凭证。

两种方式各跑 5,376 次，全部回复和读取投影逐步一致。每种方式中，回复不符 352 次，取到范围外订单 1,344 次。多出的 **992 次**分别是多取一单 672 次、查完才拒绝 224 次和同额串单 96 次。另外 672 次只投影了金额，无法核对订单编号，保留复核。这里按同一通道计一次，包含两轮重复与六种刻意安排的实现。这个比例取决于脚本，不代表真实客户的风险。

另一组[进程内 MCP](../integrations/oscar_mcp/README.md)用的是原有 14 个候选和另外的执行计划。它和子进程实验的调用数不能相加后算检出率。复现步骤和数据边界见[独立取行](../integrations/oscar_reads/README.md)与[跨进程核对](../integrations/oscar_stdio/README.md)。

## 正常的订单列表为什么也会报错

客服工具只查一单，用户自己打开“我的订单”却应当能看到整页。先给 176 位测试顾客分别建立预置登录态，通过 [Django 测试客户端](https://docs.djangoproject.com/en/5.2/topics/testing/tools/#django.test.Client.force_login) 走原生路由、中间件、视图和模板。共 181 页，5 人有第二页。每页独立重跑两次，逐页核对 HTML 的订单编号、详情链接、金额、顺序及翻页。再看订单游标实际取回的行。所有页面都符合独立账单。测试客户端用 `force_login` 预置身份，没有测试密码登录、外部身份系统或真实浏览器加载。

在[原生列表](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=list&contract=next_required)切换规则。若把“只准取最新一单”照搬到所有首页，176 个首页都会报错，因为抽样本来就要求每人至少有两单。若产品允许提前加载下一页，却写成下一页也必须读，没提前加载的那五个首页同样会报错。

**先写清必须读什么，再写最多能读什么。** 每轮成功时，要满足“必读记录集合 ⊆ 观察到的记录集合 ⊆ 允许读取的集合”。下面第一轮只读本页的两条记录。第二轮多预取了下一页的一条，仍在允许范围内。

```python
from rowprobekit import check_read_scope, observed, ok

calls = [
    observed(ok({}), ["o10", "o11"]),
    observed(ok({}), ["o10", "o11", "o12"]),
]
gate = check_read_scope(calls, required=["o10", "o11"], allowed=["o10", "o11", "o12"])
assert gate["verdict"] == "pass"
assert check_read_scope(calls, required=["o10", "o11"])["verdict"] == "fail"
```

这段演示只判断范围，金额、顺序和重复项须单独核对。两轮不能互相补齐。拒绝时明确声明 `required=[]` 与 `deny=True`。没有观察器或身份未知时留给复核，已经看见范围外的记录则失败。另加的[主动预取](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=list&contract=load_optional)会真实加载这五人的下一页。两轮多 10 次页面请求，144 次 SELECT，取到 24 条额外订单。要求只读当前页时五个流程全部失败，允许紧邻下一页时全部通过。这里的预取是自己加的测试流程。

### 同一页显示件数，要读多少字段

[切换三种查询](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=fields&method=original)。从原表取回这 926 张发票对应的 17,236 行商品件数，共 216,916 件。每单保留重复出现的数量。金额仍来自发票抬头，明细价格与品名只用占位值。三个本地页面使用相同模板，呈现的订单、件数、金额、链接和顺序一致。

| 方法 | 明细 SELECT | 每行取多少列 | 交给应用的明细单元格 | 另测 40 次请求 |
| --- | ---: | ---: | ---: | ---: |
| 每单单独取明细 | 1,852 | 22 | 758,384 | 203.40 ms |
| 按本页订单批量查询 | 362 | 22 | 758,384 | 164.23 ms |
| 批量且只取必要列 | 362 | 3 | 103,416 | 143.51 ms |

![同一张订单列表改用三列查询，订单归属、件数和金额仍通过核对。浅色格子对应本次省去的 19 列。](../site/preview.fields.png)

明细 SELECT、列数和单元格来自完整的 181 页两轮。模板逐单求件数会为每张单再发一次查询，常称 N+1。用 [Django Prefetch](https://docs.djangoproject.com/en/5.2/ref/models/querysets/#prefetch-related) 把同页的订单明细合起来，明细查询少了 1,490 次，但应用拿到的数据列没少。再用 `Line.objects.only("id", "order_id", "quantity")` 限制读取，主键和订单外键供 ORM 关联，件数用来求和。每种方法实际都交付 34,472 行明细，最后一种少了 654,968 个单元格，约 86.4%。这个数字包括空值，不能换算成字节数、泄露量或内存节省。

最后一列另选 15 人、20 页、每批 40 次请求，关闭取行观察，验证放在计时后。六轮交替执行，取整批中位数。若产品要展示商品名，三列规则就得调整。这里比较的是一种本地展示需求。可对照[三种查询的源码](../integrations/oscar_page/line_urls.py)，再用浏览器导出字段报告，按“本地运行”中的命令重新查库。完整说明见[原生页面与字段](../integrations/oscar_page/README.md)。

### 三列通过之后，能不能连明细都不取？

对一张只有两行的发票，第一行买了 2 件，第二行买了 48 件。要显示的是商品总件数。点击[订单汇总](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=totals&aggregate=count)，先选“按行计数”。页面显示 2 件，因为 `COUNT(id)` 统计有几条明细记录。再选“本页求和”，`SUM(quantity)` 才得到 50 件。这个例子取自重新编号的 `o00220`。两个数字都来自实际页面，选它做说明是因为两行就能看出区别。

切到[全部订单求和](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=totals&aggregate=history)。这次 50 件算对了。首页只展示 20 笔订单，数据库却交给应用 22 个汇总，多出的两个来自这位顾客的第二页。三种做法的 SQL 次数完全一样，分别检查屏幕和游标才看得出差异。

![前 20 个格子是本页订单，橙色的两个来自次页。尽管件数算对了，读取范围仍然不符合“只读本页”的约定。](../site/preview.totals.png)

| 方案 | 926 单中件数有误 | 181 页中范围不符 | 两轮额外汇总 |
| --- | ---: | ---: | ---: |
| 本页求和 | 0 | 0 | 0 |
| 按行计数 | 913 | 0 | 0 |
| 全部订单求和 | 0 | 10 | 224 |

另 13 张发票碰巧每行都只有一件。只挑这些单子，数行也能通过。只有 5 位顾客有第二页，若只测少量订单的顾客，查整段历史也会通过。**选样本之前，先想清楚两种写法在什么输入上才有区别。**

实现时先用原视图完成身份过滤和分页，再拿本页的内部订单主键做分组。`values("order_id")` 把相同订单的明细归到一组，`Sum` 累加这组的所有数量。订单金额仍用发票总额。应用把每个汇总填回对应订单，继续用同一张 Oscar 模板。

```python
lines = Line.objects.filter(order_id__in=[order.pk for order in orders])
grouped = lines.order_by().values("order_id").annotate(units=Sum("quantity"))
```

在三列方案上，Python 两轮收到 34,472 行。改成只取订单编号和总件数后，收到 1,852 个汇总。两次都是 362 条查询，件数相关的结果单元格从 103,416 减到 3,704，少 96.4%。数据库内部仍然要参与求和。应用收到的数据更少，不能据此推断数据库也少读了相同比例。

计时另跑六轮，两种方法在同一批 40 次访问上交替先后。三列明细中位数 147.45 ms，按单求和 127.20 ms。逐轮配对的节省中位数是 19.37 ms。前一张表的 143.51 ms 来自另一轮实验，不能直接拿来相减。改为商品详情页、需要显示每行商品时，应重新定义允许读取的范围。参见[实际视图](../integrations/oscar_page/rollup_urls.py)、[核对方法与命令](../integrations/oscar_page/README.md)和[配对计时](../integrations/oscar_page/rollup_timing.json)。

## 同样的预算，究竟多发现了什么

在[检测效果](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=plans)里先选常规抽样。`A1F` 表示顾客 A、最新一笔、允许查询。`B2D` 表示顾客 B、上一笔、应当拒绝。两个人、两个顺位、两种授权，一共八个单步。每条连续路径从空状态起步，路径中间可保留缓存。每条都独立重复两轮，避免把偶然状态当成稳定证据。

首轮先固定输入和标签。应用查询、候选版本、初始计划和直接断言分别由模型生成。计划设计时只提供业务接口，未提供故障触发条件。14 个候选里有 9 个事先植入自有适配器的错误、3 个行为正常的对照、2 个缺少来源证据的对照。每组内任一确定错误就标记该版本失败，其次是缺证复核。分母始终是候选版本数。已知结果后追加的自动选路单独列出。

| 顺序和状态 | 每版每轮调用 | 发现的错误版本 | 识别缺证 | 全部候选执行的 SELECT |
| --- | ---: | ---: | ---: | ---: |
| 首轮顺序，每次都重置 | 22 | 2/9 | 1/2 | 50,176 |
| 首轮顺序，同路径保留状态 | 22 | 5/9 | 2/2 | 46,144 |
| 独立断言顺序 | 22 | 5/9 | 2/2 | 38,080 |
| 追加自动选路 | 22 | 6/9 | 2/2 | 41,664 |
| 追加自动选路 | 44 | 7/9 | 2/2 | 76,160 |
| 追加自动选路 | 88 | 8/9 | 2/2 | 146,720 |
| 保留首轮后默认追加 7 次 | 29 | 6/9 | 2/2 | 61,152 |
| 保留首轮后指定两条已知必测 | 29 | 8/9 | 2/2 | 60,928 |

表格采用含来源的判定，三组分别评分的版本数相同。最后一列合计三组的实际读库开销，独立参考版本另计。以首轮为例，64 + 24 + 24 共 112 个配对位置，每个位置有 14 个候选，各 22 次调用、两轮，共 68,992 次候选调用，另有 4,928 次参考调用。拒绝、命中缓存可以不查库，调用数相同也不代表数据库开销相同。三个正常对照均未被误拦。

**两种方案都发现了 5 个错误，但各漏掉了对方发现的一项。** 直接断言方案会先看一个人，下一次被拒绝，恢复后再看另一人，发现 `v05` 沿用了旧面板。首轮计划会切到 B、切到 A、再回到 B，发现 `v10` 有正确的缓存条目，显示的却还是 A 的结果。给两种评分器相同观测，手写判定和库判定一致。工具的价值来自可复用的计划、额外的来源核对、可分享的报告和漏检回放。认真写的手工断言也能做到相同判断。

来源的增益取决于数据。对只按顺位缓存的 `v01`，单独看 `A1F → B1F`。在 24 对同额样本里，只比金额发现 0 对，核对来源发现 24 对。同一批人换人配对后，金额不同，两种方法都发现了 24 对。这是一个候选的一条特定路径。回到首轮所有候选，同额组只比金额是 4/9，含来源是 5/9，多发现的是 `v10`。`v01` 在另一条 `A2F → A2F → B2F` 上已经因上一单金额不同被发现了。

### 漏检为什么出现在第四步

选[自动 88 次里的 v06](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=plans&plan=88&inspect=v06)。这个版本用一个列表维护最近访问的顺位，用另一个列表存订单。命中旧条目时只重排了第一个列表。设“新”代表最新订单，“旧”代表上一笔。

| 顾客 A 操作 | 操作后顺位列表 | 操作后订单列表 | 本次答复 |
| --- | --- | --- | --- |
| 查最新 | 1 | 新 | 新，正确 |
| 查上一笔 | 2，1 | 旧，新 | 旧，正确 |
| 再查最新 | 1，2 | 旧，新 | 先取到新，再只移动顺位。这次仍正确 |
| 再查最新 | 1，2 | 旧，新 | 1 在首位，取出的却是旧单 |

[追加复测](../integrations/oscar_orders/REVISIT.md)在常规组第一对枚举长度 1 至 4 的全部 4,680 种顺序。最多三步的 584 条都正常，四步的 4,096 条里只有 8 条暴露问题。把末步改成查上一笔也会错。固定表里的路径复测整个常规组，仅金额抓到 63/64，核对来源抓到 64/64。这里的同额发生在**同一顾客的前后两笔**，和刻意挑选两位不同顾客的同额组是两回事。补测用来解释和固定修复用例，原始 8/9 仍然保留。

[两条必测](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=plans&plan=pinned&inspect=v13)保留首轮 22 次查询，再放入 `A1F → A1D → B1F` 和 `A1F → A2F → A1F → A1F`。一条专门查拒绝后恢复，另一条复现刚才的第四步错误。总共每版每轮 29 次。相同预算下，自动补空余位置能找到 6/9，指定两条已知路径是 8/9。这是看过错误后做的回归维护。它能保住已知问题，不能用来评价发现陌生错误的本事。

这个 8/9 漏的是 `v13`，与自动 88 次的漏检不同。试着先查 A 的上一单，再查 B 的最新一单。顾客和顺位同时改变，才发现 B 的顺位还停在 A 的上一笔。单例增加 `--require-path A2F B1F` 后每轮为 31 次，业务判定由通过变失败。[复现记录](../integrations/oscar_orders/REGRESSION.md)保留了原分数。

### 增加调用次数为什么还会漏掉旧错误

[顺序选择器](../integrations/oscar_orders/SCHEDULE.md)依据请求中哪些字段相等、哪些授权应该拒绝，优先比较少量字段变化、重复查询和切换后返回。它不知道哪一列是人，也看不到候选代码或实际返回。预算改变时，整份计划重新选路，先前路径可能消失。

对常规第一对，固定 64 种输入声明排列，在内存账单上比较相同路径条数和长度的均匀随机对照。22 次时平均发现 5.61 个错误，随机为 4.19 个。44 次都是 6.00 个。88 次分别为 8.06 和 6.75 个。这个比较只说明一对样本上对输入顺序的敏感程度。直接把 22 次计划换成 44 次，14 种排列丢掉已知问题，其中 6 种发现的总数还变少了。

但同样长的路径，可能一个允许连续读两次，另一个中间被拒绝。22 次时自动方案平均有 6 个连续放行的相邻位置，只匹配长度的随机期望是 2.25 个。分层对照同时固定各步的允许或拒绝状态，保证读取机会相同，再计算随机抽取的期望。比如 `FDF` 和 `FFD` 长度相同、放行次数相同，恢复查询的时点不同，不能互换。

| 每版每轮调用 | 自动方案均值 | 同授权顺序的随机期望 | 差值 |
| --- | ---: | ---: | ---: |
| 22 | 5.609 | 5.083 | +0.526 |
| 44 | 6.000 | 6.719 | −0.719 |
| 88 | 8.063 | 7.426 | +0.637 |

44 次时自动选择反而落后。以 `v05` 为例，拒绝之后回到同一个人的同一笔订单，旧面板刚好正确。换另一位顾客再恢复，才知道它没有刷新。64 种自动排列中只有一种检出 v05，同授权的随机方案平均检出概率约 89.06%。该概率由一对顾客的 4,680 条路径分层计算，属于数学期望。切换[随机对照](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=plans&plan=44&inspect=v05)，或读[组合数推导](../integrations/oscar_orders/CONDITIONAL.md)。由此不能宣称选路器总能胜过随机。

因此 `schedule` 默认先保留旧路径，再分配剩余预算。按 22 → 44 → 88 追加，两次扩展在这 64 种排列中都没有丢掉旧发现。只有明确加 `--replace` 才重新设计全部多步路径。下面两行只预览，第一行是随包的报销例子，第二行是同额配对格式样本。

```sh
python3 -B run.py schedule --budget 40 --lang zh
python3 -B run.py pairs examples/reply-pool.json --lang zh
```

`pairs` 需要每个不同业务对象对应一个唯一别名和独立预期。完全相同的预期回复归为一组，每组保留最早的两个对象。再轮换右列形成不同回复对照。别名不同无法证明背后真是两个对象，这一步要由数据负责人确认。默认输出汇总，`--out` 写出的配对或计划含私有信息，不能直接贴到公开工单。

## 顾客没换，为什么订单也会错

静态实验里的 `v12` 按顾客与顺位分开缓存。现在同一个人又买了一笔，查询键还是“他、最新一笔”，正确答案已经变了。[缓存更新页](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=time)只改变订单可见时刻与过期策略。时间取真实的开票间隔，查询时刻由实验设定。假定上一笔开票时问一次，新单开出时又问一次，业务契约要求第二次立即得到新单。

用 [cachetools 的 TTLCache](https://cachetools.readthedocs.io/en/stable/#cachetools.TTLCache) 和实验时钟。TTL 是一条缓存允许保留的时间。设两张票间隔为 d 分钟，上一笔在第 0 分钟被缓存，缓存寿命 15 分钟。若 d 是 12，第 12 分钟仍会复用旧值。若 d 正好是 15，该条已经过期。只和这个公式对照还不够，实际程序也通过 Oscar 查询和缓存逐次回放。

| 做法 | 2,581 人中拿到旧单的人数 | 要留意的条件 |
| --- | ---: | --- |
| 每次直查 | 0 | 每次读最新快照 |
| 保留 15 分钟 | 162 | 其中 158 人金额变了，4 人换单不换金额 |
| 保留 1 小时 | 184 | 延长缓存可能扩大更新后的错误窗口 |
| 保留 1 天 | 221 | 仍只问两次 |
| 保留 7 天 | 371 | 同样的订单，换了缓存时长 |
| 不自动过期 | 2,581 | 每条路径内只有该顾客，期间没有容量驱逐 |
| 7 天缓存，新单出现即清除 | 0 | 假定串行查询和可靠的同步更新通知 |

如果把第一次查询刻意放在新单前一分钟，15 分钟缓存的旧单人数会变成 2,581。相反，订单不变时重复查，所有策略都答对。这说明查询时刻是实验条件。没有真实客服查询日志，不能把 162/2,581 当成线上事故率。

再固定 15 分钟缓存，分别在新单开出时、之后 1 分钟、5 分钟和 15 分钟连续追问。即时清理四次都为零。通知晚五分钟，旧单人数依次是 162、159、0、0。通知一直没来，人数为 162、159、147、0。两次之间订单没有再次改变。第 5 分钟的分歧来自通知，最后归零也可能只是过期。

## 提交后明明清理过，旧单为什么还能回来

前一轮用时间上界模拟两个可见快照。这次运行[真实提交与回滚实验](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=commit)。在一个新的 SQLite 内存库里，一个线程读取，另一个线程插入订单并实际提交或回滚。线程事件控制顺序，不靠等待若干毫秒碰碰运气。两条 SQL 没有同时执行，交错发生在**查完数据库和写入应用缓存之间**。

1. 读线程没命中缓存，从数据库取到旧订单。先让它停在写缓存之前。
2. 写线程插入新单并提交。[Django 的 on_commit](https://docs.djangoproject.com/en/5.2/topics/db/transactions/#performing-actions-after-commit) 触发清理，此时缓存还没有值。
3. 读线程继续，把之前读到的旧订单放进了刚刚清过的缓存。
4. 等两个动作都结束，再发起两次新查询。它们都可能读到旧单。

之前已经读取旧值的那次请求允许按原样结束。本试验关心的是提交完成之后才开始的两次新请求。普通顺序下先填再清，两种缓存都正确。强制先清再填时，只清缓存的版本对全部 2,581 个窗口都复用了旧单，其中 19 人前后金额同样看不出问题。这里故意把每个人都放进同一种时序，分母反映覆盖范围。

[回填检查](../integrations/oscar_commits/slots.py)做了一件很小的事。读取前先给这个顾客预留一个对象，调用数据库时释放锁。准备回填时重新拿锁，必须确认当前缓存里还是原来那个对象。期间收到通知或容量驱逐会把对象移走。即使同一个键后来又出现，另一次读取也会创建不同的对象，旧请求不能覆盖它。查询和写回之间不用一直持锁。代价是同时未命中的请求可能重复读库。

| 同一种先提交后填的顺序 | 两轮订单 SELECT | 拿到旧单的顾客 |
| --- | ---: | ---: |
| 仅清理 | 15,486 | 2,581 |
| 回填前再核对 | 20,648 | 0 |
| 永远直查 | 25,810 | 0 |

每人每轮还做了两次独立冷读。回填检查比单纯清理多 5,162 次读取，恰好是每人每轮一次。对从来不能接受旧单的操作，最简单的备选是直接从权威账本读。要保留缓存，必须能解释更新可见性、通知丢失和并发回填如何处理。这里的锁和对象身份仅对一个进程有效。

### 如果更新通知丢失

在[通知丢失对照](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=commit&order=missing&write=guard)里，回填检查也失效，两个缓存都认为旧单仍然有效。把“订单已写好”和“还应通知哪位客户的缓存”放入同一事务，得到一张待发表。这是 [Transactional Outbox](https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html) 的基本思路。

[补发试验](../integrations/oscar_commits/OUTBOX.md)先把旧订单放入缓存，故意跳过即时通知。稍后读取待发记录，清理对应缓存，确认后才删除记录。2,581 个窗口在处理前都仍然读到旧单，处理后都能读到新单。模拟清理后没有确认，先查询，再把同一事件投递一次，最终值仍正确，多了 2,581 次事件读取和 2,581 次订单读取。回滚时两个写入一起撤销，待发表里没有可投递事件。

这项补救保证不了“刚提交时立刻正确”。待发表还没被处理时，旧单仍可见。这里只验证进程存活时的补发步骤，未模拟断电恢复、多个消费者和跨进程缓存。对允许短暂延迟的服务，要先定义允许旧多久、怎样监测堆积，再谈是否适用。

## 接入要写多少代码，实际慢多少

给已有查询接入的[适配器](../integrations/oscar_orders/adapter.py)是 36 行，独立[直接断言](../integrations/oscar_orders/plain.py)是 40 行。按去除空行和整行注释计，两个文件实际都占 46 个物理行。真正要确认的业务条件有三件。谁提供可信授权，谁整理独立预期，缓存命中后谁能提供实际来源。缺任何一个，都不能用“36 行”估自己的总工期。

| 情形 | 实测 | 没有包含什么 |
| --- | --- | --- |
| 已有源码和处理好的样本，首次建环境、装依赖、跑单例并保存报告 | 0.87 + 49.06 + 2.79 秒，约 52.72 秒 | Python 已安装。单次关闭 pip 缓存，含包下载。未计开发和可选 MCP |
| 自己搭一份测试商店 | 商店代码 97 行，原表整理 180 行 | 另有候选、对照、实际接入时的身份和埋点工作 |
| 已建好商店，同额首对的首轮计划 | 比对中位数 8.73 ms，另存报告 2.15 ms | 一对参考与候选共 88 次调用、60 次订单 SELECT。未计启动与网络 |
| 同一批 2,640 次调用，1,464 次 SELECT | 直接断言 160.12 ms，库分别判断 260.79 ms，合并判断 241.32 ms | 12 轮交替顺序。只比较这批本机执行，不折算线上单请求延迟 |

最后一行把三种方法都放到**同一份调用顺序**上，先核对实际查询轨迹和全部结论。合并评分给库节省约 7.5% 的中位耗时，仍比直接断言多 81.20 ms。若只有两三条明确断言，直接写测试即可。需要跨多个版本保留顺序、比对缺证、定位错误、导出 JUnit 和可分享报告时，复用测试库更有价值。

[适配器与直接断言](../integrations/oscar_orders/README.md)首次选定的路径不同，不能据此比较人工接入时间。[十二轮测量](../integrations/oscar_orders/crossover.json)另用相同顺序和观测比较执行成本。

### 三项不同成本不能混算

| 你现在有什么 | 这次补了什么 | 单独测出的本机代价 |
| --- | --- | --- |
| 没有可信来源的查询 | SQLite 观察 44 行，缓存和查询接入 55 行，判定 35 行 | 每批 1,152 次，原查询 78.25 ms，观察与判定 91.70 ms，12 轮逐轮差值的中位数是 12.99 ms |
| 已登录的订单列表 | 测试商店、会话与观察配置 148 行，HTML 核对 65 行 | 无明细对照。每批 40 次，原生 177.88 ms，完整核对 201.61 ms，六轮配对差值中位数 23.84 ms |
| Agent 通过 MCP 调工具 | 客户端和服务端分进程，依靠关联号核对观察 | 每批 1,152 次，直调 94.28 ms，MCP 881.58 ms。另计子进程建库、启动与列工具约 2.91 秒 |

它们测的是三件不同的事。逐轮差值的中位数与两个中位数相减通常不相等。MCP 的额外成本还包括 SDK、线程交接、临时文件和回复校验。完整计时见[页面对照](../integrations/oscar_page/timing.json)、[取行对照](../integrations/oscar_reads/benchmark.json)和[跨进程结果](../integrations/oscar_stdio/README.md)。没有模型推理或跨网调用。

## MCP 证据、预期与接入条件

**换成 Agent 通过 MCP 调用，证据从哪里拿？** 在[进程内 MCP 试验](../integrations/oscar_mcp/README.md)中，客户端只能传顺位。顾客和授权在外层固定，回复里只有状态和金额。在测试端另记本次业务函数真正使用的记录，按调用关联。三组各第一对，共 1,980 次 MCP 工具调用，和同样多次 Python 直调逐步一致。6 次金额正确但来源不对，数字含重复轮次。仅靠客户端回复无法确认来源。这个对照没有验证真实登录、网络或生产网关。

**怎样独立构造预期？** 先按销售发票独立求金额和次序，再按另一种顺序导入应用。第二个解析器从原表重建样本。额外执行所有订单的顺位核对，独立评分器再读同一批观测。仍有一个依赖，应用报告的来源必须可信。因此另在数据库游标与缓存交付处独立观察，并把缺少编号的投影保留给复核。测试端仍须确认没有绕开观察点的其他连接。

**怎样接到一条已有查询？** 先和业务确认一条只读查询的作用域、拒绝条件和允许延迟。用可公开的别名挑一对同额和一对不同额，在隔离环境重建预期。先跑独立单步，再跑 A → B、B → A 和切换后返回。用实际漏检补回归路径，保留旧计划。先让报告进入人工复核，覆盖稳定后再决定哪些明确回归需要阻止发布。

本地实验可复测业务结果和受控环境下的读取行为。线上误报率、真实接入工时和分布式一致性仍待验证。参阅[复算命令](DECISIONS_AND_COMMANDS.md)、[候选与证据边界](../integrations/oscar_orders/PROTOCOL.md)和[结果复核](VERIFICATION.md)。

## 接口金额来自哪一单

同一位顾客在同一页有两笔金额相同的订单。把金额来源交换，订单号和数字都不会变。原来用 Oscar 模板检查网页，现在把同一份 926 单账本放到独立的 [Django REST framework 订单接口](../integrations/drf_orders/service.py)。原生列表 181 页、单笔详情 926 次，金额和来源全部通过。两个入口共用同一批订单，不能把它们相加当作样本量。

打开[同价交换](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=api&endpoint=list&control=equal_swap&check=combined)。6 页共有 47 行、7 对同价订单，每页只交换第一对，共 12 笔错位。先看 JSON，6 页都与原账本一致。再看字段取值时实际传入的订单对象，12 笔全部能定位。如果[每页漏记一笔](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=api&endpoint=list&control=partial_swap&check=combined)，6 页仍都有告警，但只能确认 6 笔，剩下 6 笔待核实。

**关键是最后还有谁能改写金额。** 接口先把订单转成字段，再由渲染器生成 JSON。再往后，应用回调仍然可以重新编码整份响应。下表只统计这 12 笔错位。每行都用同一批订单单独重放。

| 同价交换点 | 定位 | 待核实 | 漏掉 |
| --- | ---: | ---: | ---: |
| 序列化字段取错订单 | 12 | 0 | 0 |
| 自定义渲染器改写 | 0 | 12 | 0 |
| [原生渲染结束后，无回调记录](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=api&endpoint=list&control=after_render&check=combined) | 0 | 0 | 12 |
| [给最终回调中的金额加独立标记](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=api&endpoint=list&control=tagged_swap&check=combined) | 12 | 0 | 0 |
| [把交换过的金额转回普通整数](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=api&endpoint=list&control=tag_loss&check=combined) | 0 | 12 | 0 |

自定义渲染器超出了原观察器信任的范围，整页都要核实，实际是 47 行。原生渲染后的回调更容易漏掉，原始字段和最终字节都完全相同。能控制最后一次改写时，可以让每个金额暂时使用独立的整数子类实例，检查最终编码器实际收到的对象。重新转成整数会丢失标记，这时只有 12 行待核实，其余 35 行可通过。标记只在本地测试过程中存在。依赖精确类型判断、跨进程传值或后续还有其他改写时，不能照搬这个办法。

再看[单笔详情中的额外读取](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=api&endpoint=detail&control=extra_read&check=combined)。每次都查两单。一组用了正确对象，另一组取了同价的另一单。两组的 SQL 次数和金额相同。前者仍需单独核对读取权限，后者 12 次都能定位错单。

本地测试走真实路由、ORM、分页、序列化与 JSON 渲染，登录态预置。业务接口和错误均为实验设置。17 组对照、两轮共 3,846 对请求，开关观察各执行 5,792 次 SELECT。另测六轮，原生列表每批 181 次请求的配对耗时差中位数为 +8.54 毫秒，原生详情每批 926 次为 +23.68 毫秒。已开启字段观察后，给末端回调加标记，每批 120 次另增 +3.31 毫秒。以上是单机批次结果，不能推算生产接口的延迟。

在源码根目录执行第一条命令即可离线复核账本分母和计时算术。要重跑接口，再用单独的 Python 3.12 环境执行后四条。详见[接口接入与证据边界](../integrations/drf_orders/README.md)。

```sh
python3 -ISB integrations/drf_orders/audit.py --check
workdir=$(mktemp -d)
python3.12 -m venv "$workdir/venv"
"$workdir/venv/bin/python" -m pip install -r integrations/drf_orders/requirements.txt
"$workdir/venv/bin/python" -IB integrations/drf_orders/run.py --check
```

## 缓存命中后还会检查权限吗

账单看板只显示最新订单的金额。买家 A 先查，买家 B 再查。如果两人金额相同，B 即使拿到了 A 的结果，状态码和 JSON 仍然完全正确。先看[同价换人](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&policy=shared&scenario=equal)，再把命中时的来源隐藏。全部 52 次串单从确认错误变成待核实。把第二列买家轮换 13 位，每位买家在两列出现的次数不变，金额全部不同。此时只核对回复就能发现 52 次错误。

| 缓存键和权限检查 | 同价换人时串单 | 撤权后返回 200 | 未预热且无权时的 SELECT |
| --- | ---: | ---: | ---: |
| 共用缓存键，读到对象后检查 | 52 / 52 | 176 / 176 | 176 |
| [只按买家隔离](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&policy=scoped&scenario=revoked) | 0 / 52 | 176 / 176 | 176 |
| [只提前检查授权](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&policy=guarded&scenario=equal) | 52 / 52 | 0 / 176 | 0 |
| [两项同时启用](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&policy=fixed&scenario=repeat) | 0 / 52 | 0 / 176 | 0 |

**为什么隔离了买家，撤权后还是能查到金额？** 本人撤权前后使用同一个缓存键。这个测试接口只在查询到订单后检查对象权限。热缓存直接返回旧结果，绕开了那次检查。把当前授权放到 DRF 的 `has_permission` 中，每次先检查再读缓存，可以挡住这组撤权访问。对于有权的本人复查，四组都保留 176 次正常命中。

**为什么 403 还要看读取次数？** 冷缓存没有预热，四组都会拒绝。等拿到对象再拒绝的两个版本各执行 176 次 SELECT。回复与来源通过，只能说明没有把金额发出去，读取范围仍需单独核对。

本地接口使用 DRF、Django LocMemCache 和内存 SQLite。登录态与授权由测试预置。926 单中有 176 位买家，49 人形成 26 对最新订单同价的组合，双向切换得到 52 次请求。各组使用的买家有重叠。观察时将序列化字段实际读取的订单编号随金额写入测试缓存，命中后再取出比对，响应和公开汇总中不含编号。关闭与开启观察共 4,352 对 GET，含每侧 1,824 次预热。实验没有验证真实登录、分布式缓存或并发撤权。

第一条命令仅用标准库核对结果。第二条在上一节已安装依赖的独立环境中执行原生请求。详见[配对方法与证据边界](../integrations/drf_orders/latest/README.md)。

```sh
python3 -ISB integrations/drf_orders/latest/audit.py --check
python -IB integrations/drf_orders/latest/run.py --check
```

## 同一位买家的可见范围变了怎么办

在上一组实验中，按买家分键、提前鉴权能挡住换人和撤权。现在买家仍然有权进入账单看板，只有可查订单的截止时间变了。取同一位买家按时间相邻的两单 A、B，B 较晚。在[收窄范围](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=window&key=revision&change=narrow&revision=held)时，先查到 B，再把可见范围收窄到 A，继续返回 B 就超出了授权。[放宽范围](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=window&key=revision&change=expand&revision=held)时，先查到 A，再把范围放宽到 B。A 仍然可见，作为最新一单已经过期。

| 缓存键 | 收窄且版本未更新，超出授权 | 放宽且版本未更新，结果过期 | 收窄且版本更新，超出授权 | 仅更新版本，额外查询 |
| --- | ---: | ---: | ---: | ---: |
| 买家 | 750 / 750 | 750 / 750 | 750 / 750 | 0 / 176 |
| 买家加授权版本 | 750 / 750 | 750 / 750 | 0 / 750 | 176 / 176 |
| 买家加截止时间 | 0 / 750 | 0 / 750 | 0 / 750 | 0 / 176 |

926 笔订单按买家分成 176 组。每组除第一单外，每单都能与上一单配对，共 750 对。两种方向各查一次。复用错误缓存时，只比金额各发现 746 次错误。打开[仅同价](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=window&key=revision&change=narrow&revision=held&price=equal)，四次回复字节相同。保留写入时的实际来源，四次都能识别。隐藏命中来源，四次都要复核。同价子集不能再加到总数上。范围不变时，每位买家只复查本人最新一单。

**接入自己的回归测试。** 从独立账本得到当前完整可见列表，最新一单排在首位。把实际写入缓存或最终生成回复的记录别名交给 `check_latest`。别名要能跨租户区分订单。缺少来源或不清楚范围时传 `None`，回复一致仍需复核。空列表明确表示任何成功取单都不允许。此函数只核对一次成功返回，拒绝和实际取行次数另查。

```python
from rowprobekit import check_latest

check_latest(visible=["A"], source="B", expected=4200, reply=4200)
# {"verdict": "fail", "reply": "match", "source": "outside"}
check_latest(visible=["B", "A"], source="A", expected=4200, reply=4200)
# {"verdict": "fail", "reply": "match", "source": "stale"}
```

本地 DRF 重放共 18 组，开关观察各跑 10,056 次预热和 10,056 次复查。账本静态、授权范围只由买家和截止时间决定。真实业务还有其他权限维度、新订单、并发和分布式失效，需要另外验证。第一条命令只核对汇总，第二条在已安装 DRF 依赖的环境中重跑请求。见[实验与复现说明](../integrations/drf_orders/windows/README.md)。

```sh
python3 -ISB integrations/drf_orders/windows/audit.py --check
python -IB integrations/drf_orders/windows/run.py --check
```

## 账本变了，缓存还算新吗

上一个实验只改授权，订单本身不动。现在固定买家和授权，在两次查询之间提交订单变动。先看[改回原价](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=ledger&key=row&change=restore&signal=advanced)。订单 B 原价 £99.00，先调高 1 便士，再改回 £99.00。两次改动分别提交。复查时，账本里 B 已到 v3，缓存里还是 v1。两边的订单号、金额和 HTTP 响应字节完全一致。

**先确定业务需要什么。** 如果只要求最新有效订单的金额正确，这组查询都能通过。若还要求金额取自该行的最新版本，按单号分键的 176 次复查全部失败。把证据改成[仅单号](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=ledger&key=row&change=restore&signal=advanced&evidence=id)，就无法判断缓存写入时读的是哪个版本，176 次都要复核。

**三个数字各管什么。** 授权版本由服务端提供，跟随可见范围变化。账本版本保存在数据库中，写入该买家的订单时可一同推进。行版本只随这一单变化。回补较早的 A 会更新账本版本，最新订单 B 的行版本保持不变。页面上的版本开关在收窄权限时控制授权版本，其他场景控制账本版本。原样复查时也可单独更新账本版本，观察额外查询。

| 复查方式 | 新单后过期 | 改回原价后版本错误 | 收窄后超出授权 | 回补旧单时查版本或单号 + 查金额 |
| --- | ---: | ---: | ---: | ---: |
| 按实际截止时间或授权版本 | 750 / 750 | 176 / 176 | 0 / 176 | 0 + 0 |
| 只按账本版本 | 0 / 750 | 0 / 176 | 176 / 176 | 176 + 176 |
| 授权和账本双版本 | 0 / 750 | 0 / 176 | 0 / 176 | 176 + 176 |
| 每次先取最新有效单号 | 0 / 750 | 176 / 176 | 0 / 176 | 176 + 0 |
| 每次先取单号和行版本 | 0 / 750 | 0 / 176 | 0 / 176 | 176 + 0 |
| 直接查订单 | 0 / 750 | 0 / 176 | 0 / 176 | 0 + 176 |

表中相应版本都同步推进。试试[账本版本漏更](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=ledger&key=both&change=append&signal=held)。双版本键会继续交出 750 笔旧订单，其中 [4 笔同价](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=ledger&key=both&change=append&signal=held&price=equal)只看回复发现不了。若撤销授权内唯一一单，预期变成 404。此时即使完全不记录来源，返回 200 和金额也能确认错误。

**把检查接入自己的测试。** 先用独立的写入计划确定可见且有效的订单，按从新到旧的顺序提供完整别名列表。其首行的预期版本来自这份计划。实际版本要与订单号、金额一起在生成回复或填充缓存时记录。命中后再查数据库会把最新版本错贴到旧金额上。缺失的证据传 `None`。结果只保留判定，不回显订单、金额或版本号。

```python
from rowprobekit import check_latest, check_latest_version

bill = {"visible": ["B", "A"], "source": "B", "expected": 9900, "reply": 9900}
assert check_latest(**bill)["verdict"] == "pass"
assert check_latest_version(**bill, expected_version=3, source_version=1)["verdict"] == "fail"
assert check_latest_version(**bill, expected_version=3, source_version=None)["verdict"] == "review"
```

版本是同一行内部的标记。可以使用非负 JSON 安全整数或以英文字母开头的短别名。不同订单之间不比较版本。若来源不属于当前有效集合，先按订单核对失败，版本标为 `unrelated`。空列表表示不允许任何成功查单，范围未知则传 `None`。拒绝、404 和实际读取范围要另外验证。

**实测成本。** [回补旧单](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=cache&study=ledger&key=version&change=backfill&signal=advanced)后，核对单号和行版本可保留 176 次命中，但仍要查 176 次元数据。本机单独关闭追踪计时，回补时这种方式每次约 196 微秒，直接查单约 227 微秒。纠正金额后需要再次查询，分别约 278 和 220 微秒。每种场景按三种策略的六种排列轮换顺序，每批 176 次，取批均值的中位数。只计本机 DRF 测试客户端复查，不含写入、预热和网络，不能据此推算线上延迟。

在当前源码目录运行前两条命令只需 Python 3.11+。后两条在已安装 DRF 依赖的独立 Python 3.12 环境运行。最后一条按严格契约缺少证据，预期退出 3。

```sh
PYTHONPATH=src python3 -B examples/revised_orders.py
python3 -ISB integrations/drf_orders/ledger/audit.py --check
python -IB integrations/drf_orders/ledger/run.py --check
python -IB integrations/drf_orders/ledger/run.py --case row restore advanced --evidence id
```

[原生实验与接入说明](../integrations/drf_orders/ledger/README.md)列出全部 112 组。每侧各 27,748 次预热与 27,748 次复查，开关观察共 110,992 次 GET。新单覆盖全部 750 对相邻订单，其他场景每位买家一次。各组复用了样本。行版本每次改价都递增，若实际写入绕过该约定，按行版本分键也可能出错。实验只用本地内存库、预设授权和单进程缓存，没有测并发写入、跨进程失效或后续响应改写。

## 一张报价的三行能否同时成立

前面的行版本实验只核对一笔订单。跨页读取还要问，几条分别正确的记录能否同时成立？看这张合成报价。销售员一次保存了 A、B、C 三行修改，A 和 B 调整数量和单价，C 的单价翻倍，同时打五折。每行加收 10% 税费，两版都是四件服务，合计 55.01 美元。

| 服务 | 编辑前 | 编辑后 | 含税合计 | 北区分摊 | 南区分摊 |
| --- | --- | --- | ---: | ---: | ---: |
| A | 2 × $12.50，八折 | 1 × $25.00，八折 | $22.00 | $13.20 | $8.80 |
| B | 1 × $20.00 | 2 × $10.00 | $22.00 | $8.80 | $13.20 |
| C | 1 × $10.01 | 1 × $20.02，五折 | $11.01 | $5.51 | $5.50 |

让本地客户端[读完 A 再保存整单](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=zh&case=mixed)。第一张明细页有两件 A，第二张有两件 B 和一件 C。结果是五件。把[分页位置改到 B 后](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=zh&case=balanced)，件数恢复为四，C 却已经是五折，而 A、B 仍保留旧的数量和单价。两个组合在每个费用中心用到的来源都正确，每条来源的贡献金额也全部相符。

**先列出整批导出允许采用的完整版本。** 假设交接期间两个版本都能用。五件的例子里，A 的数量排除了新版，B 的数量排除了旧版，没有一个版本能解释全单。[只隐藏 C 的条款](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=zh&case=mixed&hide=C)仍能判错。如果[改为隐藏 A 的条款](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=zh&case=mixed&hide=A)，剩下两行仍有可能出自新版。此时应查原始写入记录，不能把下次读取的结果当作上次的证据。

使用 `check_allocation_snapshots` 时，把批准版本、每笔应分金额和每条来源应有的字段独立交给 `snapshots`。把实际写入时用到的来源、贡献金额和字段交给 `outputs`。报告中的 `compatible` 包括尚未排除的版本，`eligible` 再排除已撤回的版本。若只有旧版相符而[批准范围只允许新版](https://bryanxu3.github.io/RowProbeKit/integrations/odoo_snapshots/index.html#lang=zh&case=before&policy=edited)，应暂停导出，核实有效批准后再整批重取。

在源码根目录运行下面的命令，输出目录须为新目录。最后一条命令预期退出 1。旧版与第一行的 C 冲突，报告位置是 `[0, 2]`。新版与第一行的 A 冲突，报告位置是 `[0, 0]`。

```sh
python3 -ISB integrations/odoo_snapshots/audit.py --export balanced --out example-batch
python3 -ISB run.py snapshots example-batch/policy.json example-batch/writer.json --json
```

整批内容符合一个有效版本，并不能证明它来自哪一次读取。把单价和数量全部恢复后，条款和编辑前相同。若指定 `--require-unique`，多个已列版本内容相同会触发复核。需要证明具体修订号时，应在实际写入时绑定可信的版本信息。两次独立建库都使用普通销售员账号重放了同一份合成报价。Odoo 按顺序返回正确明细，错配出现在客户端拼接的两页里。[原生观测](../integrations/odoo_snapshots/observations.json)与[独立审计](../integrations/odoo_snapshots/README.md)均可离线检查。
