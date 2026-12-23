# 把“只能取一单”改成“读完这一页”

[本页与下一页](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=list&contract=next_required) · [实际读取的字段](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=fields) · [原生页面方案](PROTOCOL.md) · [明细字段方案](FIELDS.md)

问客服“最近一单多少钱”，系统只需要取一单。打开自己的历史订单列表，一次显示 20 笔很正常。如果两处沿用同一份规则，检查工具就会不断误报。这个案例从应用原本正确的行为开始，先明确应该允许什么，再考察新版本能否少取数据。

## 怎么运行

先按[查单环境说明](../oscar_orders/README.md)安装固定的 Oscar 依赖，在已激活的 Python 3.12 环境、源码根目录中运行。前两行实验各只处理极少数测试顾客，后两行检查整份归档。各次运行都在新进程里建立内存数据库。没有常驻服务。

```sh
export PYTHONPATH=src
python -B -m integrations.oscar_page --demo
python -B -m integrations.oscar_page.fields --demo
python -B -m integrations.oscar_page --check
python -B -m integrations.oscar_page.fields --check
```

演示与检查预期退出 0。它们要求每个对照都得到规定的现象，包括刻意用错规则的情形。要在自己的业务里发布前阻止不合格改动，请使用下面的单独判定函数。

## 如何看清一页里有哪些订单

[本地商店](native.py)迁移 Django 数据表、建立测试顾客、订单抬头与空购物篮，随后把 SQLite 设为只读。用 [Client.force_login](https://docs.djangoproject.com/en/5.2/topics/testing/tools/#django.test.Client.force_login) 分别为每个测试账户预置登录态，启用会话、身份、消息和购物篮中间件。使用签名 Cookie，在独立进程中关闭更新 `last_login` 的写入。每个客户端只访问该用户自己的订单。没有验证密码、SSO 或外部网关。

请求经 Oscar 自带的路由、视图、表单、分页器和原生模板，生成 HTML。先按导入前的独立账单计算预期。随后从两处观察同一请求。

- [HTML 读取器](contents.py)核对响应 200、可见订单号、顺序、英镑金额、详情链接和上下页链接。它不从视图上下文取“正确答案”。仅解析本地固定版本的模板，不执行 JS、请求外部资源或记录 Cookie。
- [数据库观察器](native.py)在 Django 的 SQL 执行边界识别本例的订单查询，给对应 SQLite 游标挂只读的 `row_factory`。实际交付一行才记一次订单别名。分页用的 COUNT 单计。固定模型和 SQL 生成方式是这个观察器的前提，替换 ORM、数据库或投影后需要重新核对覆盖面。

[两轮核对](study.py)按独立预期验证每页的顺序和行数，再按下面几种规则复用观测。每个条件按分页位置计一次，复测不会扩大分母。

| 动作 | 读取规则 | 符合 | 不符 |
| --- | --- | ---: | ---: |
| 正常看每一页 | 只要求和允许本页 | 181 | 0 |
| 只看这批人的首页 | 错套客服的单笔规则 | 0 | 176 |
| 正常看每一页 | 把下一页也列为必读 | 176 | 5 |
| 正常看每一页 | 下一页仅可选 | 181 | 0 |
| 另加一步，真的预取下一页 | 仅允许首页 | 0 | 5 |
| 同一预取动作 | 允许紧邻的下一页 | 5 | 0 |

5 位顾客有第二页。额外的预取是测试方写的，两轮共多 10 次页面请求、144 次 SELECT、24 条订单抬头记录。总共 176 位顾客、926 张订单。原生完整两轮共 362 次请求、6,196 次 SELECT。这里的单笔规则故意选错了任务，不能把这 176 个不符算作漏洞。分项见[原生结果](results.json)。

### 接到已有 Python 检查

下面取两轮独立的观察。例子允许下一页的一笔订单，第一轮没预取，第二轮预取。都符合规则。实际接入时，列表来自独立账单和业务范围，行别名来自可信观察点。

```python
from rowprobekit import check_read_scope, observed, ok

visits = [
    observed(ok({}), ["o10", "o11"]),
    observed(ok({}), ["o10", "o11", "o12"]),
]
result = check_read_scope(visits, required=["o10", "o11"], allowed=["o10", "o11", "o12"])
assert result["verdict"] == "pass"
assert check_read_scope(visits, required=["o10", "o11"])["verdict"] == "fail"
```

[check_read_scope](../../src/rowprobekit/read_scope.py) 只核对业务状态和两轮读取集合。成功时每次至少读齐 `required`，不能超过 `allowed`。省略 `allowed` 就是精确集合。必读可以为空。应拒绝的场景使用 `required=[]`、`deny=True`，同时要求两次都明确拒绝且没取行。超时、未尝试、不完整或来源缺失需要复核。已知取到了范围外记录时，即使另一轮缺证也失败。两轮之间不互相补齐。输出只有状态、计数和原因码，不含原始别名及回复内容。顺序、重复、金额和 HTML 等业务值须独立检查。如需确定退出状态，可取 `rowprobekit.EXIT[result["verdict"]]`。

## 明细一次批量读取，字段就会变少吗

原生页第一次只载入抬头。为了显示件数，Oscar 模板逐单计算关联行数量。第二项[应用对照](fields.py)重新建库，为这批订单补入原表对应的 17,236 行件数，共 216,916 件。原表的顾客、销售发票、同一买家内部顺位与金额经过校验。按订单别名保存排序后的数量，保留重复。其余明细字段使用空值或测试占位，行价为零，不参与发票总额计算。三个页面都按发票原始抬头显示金额。

[三个路由](line_urls.py)共用原生模板，区别在于如何为本页的同一批订单加载商品行。[实际观察](line_store.py)检查每次读取的列名、明细所属订单以及数量。批量读取会改变行顺序，按发票及件数构成的多重集检查，重复数量不能用集合去重。另核对模板中呈现的订单顺序、件数、总额和链接。用第二次集合核对把列名当作标识，独立检查这次显示任务需要哪几列。

| 实现 | 全部 SELECT | 其中明细查询 | 明细行 | 每行列数 | 明细单元格 | 40 次页面访问中位数 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 原生逐单 | 6,196 | 1,852 | 34,472 | 22 | 758,384 | 203.40 ms |
| 批量加载本页 | 4,706 | 362 | 34,472 | 22 | 758,384 | 164.23 ms |
| 批量且只取必要列 | 4,706 | 362 | 34,472 | 3 | 103,416 | 143.51 ms |

前五列是全部 181 个分页位置两轮的[确定性总数](fields.json)。最后一列是另取 15 人、每批 40 次请求的[六轮计时](field_timing.json)。三种方案均显示了正确的内容。批量加载把明细查询合并了，应用端仍收到相同数量的列。再用 [Django Prefetch 和 only](https://docs.djangoproject.com/en/5.2/ref/models/querysets/#prefetch-related) 限制列，只取 `id`、`order_id`、`quantity`，少取 654,968 个明细单元格，约 86.4%。这只代表这次投影的单元格计数，包含空值。没有测字节数、峰值内存或真实敏感值数量。若业务还展示商品名，需要重写这份列规则。

```python
lines = Prefetch("lines", queryset=Line.objects.only("id", "order_id", "quantity"))
return super().get_queryset().prefetch_related(lines)
```

这里限制的是同一页的明细列。前面“提前请求下一页”会增加订单范围。两者都可能被称为预取，改变的东西不同。

## 成本怎么算

```sh
PYTHONPATH=src python -B -m integrations.oscar_page --benchmark
PYTHONPATH=src python -B -m integrations.oscar_page.fields --benchmark
```

第一组[计时](timing.json)不加载明细。预热后轮换六种执行顺序，每种每批 40 次请求。原生页面 177.88 ms，加观察 178.62 ms，再核对 HTML、独立账单和范围 201.61 ms。逐轮做差再取中位数，观察比原生多 0.62 ms，范围 −13.13 到 13.33 ms，无法稳定测出这部分小差异。完整核对多 23.84 ms，范围 12.43 到 24.36 ms。模拟商店、观察器和 URL 配置共 148 个非空且非整行注释的代码行，原生 HTML 核对另有 65 行。不能据此推算团队工时。

第二组装入明细并关闭计数，在计时后校验页面。逐轮做差，批量精简比原始每批节省 59.47 ms，六轮范围 43.49 到 60.49 ms。两组的工作内容不同，不能直接相减。都未计建库、会话准备、网络或浏览器。

## 数据出处和复核

Chen, D. (2015)，[Online Retail](https://archive.ics.uci.edu/dataset/352/online+retail)，UCI Machine Learning Repository，[DOI](https://doi.org/10.24432/C5BW33)，[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。改编方法见[样本说明](../oscar_orders/README.md)和[件数提取器](units.py)。原始工作簿没有随包分发。使用已经下载的 UCI ZIP 与 openpyxl 3.1.5 时，可额外运行 `PYTHONPATH=src python -B -m integrations.oscar_page.units "$workdir/online+retail.zip" --check`，其中 `workdir` 是原表所在目录。此步骤让 XML 和 openpyxl 分别重建选中订单的逐行件数并验证。日常重跑不依赖该文件。

### 把改动放进发布检查

以下命令每次只复查一种方案，读取 181 页两轮。与整批 `--check` 含义不同，单方案要求列表显示正确、订单范围正确，并且明细列仅为这项业务约定的三列。首次命令按新文件保存报告。第二次从零建库，核对已保存的字段与当前结果。第三次换成精简字段的实现。

```sh
export PYTHONPATH=src
reports=$(mktemp -d)
python -B -m integrations.oscar_page.fields --case batched --out "$reports/shop-columns-batched.json"
python -B -m integrations.oscar_page.fields --case batched --verify "$reports/shop-columns-batched.json"
python -B -m integrations.oscar_page.fields --case lean --json
```

上述三次业务判定依次退出 1、1、0，第一条和第二条失败的原因都是取了 22 列。`--verify` 与[工作台](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=fields&method=batched)导出的文件通用。文件缺失、被改动、方法不一致或本地查询不符合已知实验结构时返回 2。重跑比对可以检查重现性，不能证明外部文件的作者。报告不含明细、金额、用户标识或 Cookie。这是固定示例的检查入口，实际项目要接入自己的测试页与政策。

## 订单只显示总件数时，改在数据库按单求和

[交互示例](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads&surface=totals&aggregate=history) · [后续实验约定](ROLLUP.md) · [分组视图](rollup_urls.py) · [观察器](rollup_store.py) · [独立评分](rollup.py) · [计数](rollup.json) · [六轮计时](rollup_timing.json)

先由 Oscar 的历史订单视图筛选当前账户，应用分页后再把本页订单的主键交给明细查询。清除明细默认排序，按订单分组，累加每行数量。结果只带订单主键和总件数。把汇总值按主键放回轻量展示对象，再用原模板渲染。每笔实验发票都有明细。如果真实业务包含空订单，要先约定显示 0 还是隐藏，单独覆盖缺组。两条查询之间没有并发写入，此处也没有验证并发快照。

```python
from django.db.models import Sum

lines = Line.objects.filter(order_id__in=[order.pk for order in orders])
grouped = lines.order_by().values("order_id").annotate(units=Sum("quantity"))
```

两轮均有 362 次明细相关查询、4,706 次总查询。普通三列预取将 34,472 行明细交给应用。本页汇总交付 1,852 行，每行两列。应用收到的件数相关单元格减少 96.4%。这里没有测数据库扫描或传输字节。两轮观察中每个分组都记录实际游标返回的订单和数量。`check_read_scope` 核对集合，另查分组唯一性、数值、模板和分页。只看行数或只看 HTML 不能完成这些核查。

| 视图 | 页面件数有误的订单 | 超出本页的分页位置 | 两轮取回的汇总 | 业务退出码 |
| --- | ---: | ---: | ---: | ---: |
| `sum` 按本页订单求和 | 0 | 0 | 1,852 | 0 |
| `count` 按本页订单数明细行 | 913 | 0 | 1,852 | 1 |
| `history` 给当前顾客所有订单求和 | 0 | 10 | 2,076 | 1 |

反例仅出现在实验自建的视图中。`count` 对 13 张每行都只有一件的发票碰巧正确。`history` 只访问当前测试账户，故意违反本页规则。五位有两页的顾客共 112 笔订单。每人访问两页时，第一页多收了第二页的汇总，第二页也多收了第一页的汇总，合计额外 112 条。复测后额外 224 条。图中事后选择的例单 `o00220` 有两行，件数为 2 和 48。三种实现的真实展示与分组结果另存在 `rollup.json` 的 `example`，单例下载不包含这个例子或原始订单。

```sh
export PYTHONPATH=src
python -B -m integrations.oscar_page.rollup --demo
python -B -m integrations.oscar_page.rollup --check
python -B -m integrations.oscar_page.rollup --case history --json
python -B -m integrations.oscar_page.rollup --case count
python -B -m integrations.oscar_page.rollup --case sum
python -B -m integrations.oscar_page.rollup --benchmark
```

六条命令独立运行，依次退出 0、0、1、1、0、0。`--demo` 只演示订单最多的一位顾客。`--check` 核对所有视图和已存记录，包括两个已知反例。要在本地复核浏览器导出的 JSON，把文件放在当前工作目录后用 `python -B -m integrations.oscar_page.rollup --case history --verify shop-totals-history.json`。内容相同保留原业务退出码 1。数据不符或无法复算时退出 2。

另用相同的 15 人、20 页实测三列与求和，每轮各 40 次请求，预热后交替顺序，共六轮。关闭游标观察，计时结束后核对 HTML。三列 147.45 ms，求和 127.20 ms，差值按同轮求和减去三列计算，中位数 −19.37 ms，范围 −34.43 到 −15.51 ms。两种做法的观测条件相同。不能将这个结果与上一次独立计时直接相减。
