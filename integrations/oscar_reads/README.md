# 把业务声称的来源与实际取回的记录分开

[在浏览器里逐步看](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=reads) · [执行前规定的条件](PROTOCOL.md) · [结果计数](results.json) · [计时原值](benchmark.json) · [进程间复测](../oscar_stdio/README.md)

一位客服先打开 A 的工单，再打开 B 的工单。工单抬头已经正确切到 B，金额来自另一个维护缓存的函数。这里问的是，**即使屏幕上的金额和编号都正确，客服函数实际拿过谁的订单？**

## 在本地运行

按[查单说明](../oscar_orders/README.md)配置 Python 3.12 与 `integrations/oscar_freshness/requirements.txt`。在项目根目录打开已激活的环境。第一行运行同额组第一对，第二行复核全部。两行均应退出 0。

```sh
PYTHONPATH=src python -B -m integrations.oscar_reads --demo
PYTHONPATH=src python -B -m integrations.oscar_reads --check
```

下面三条命令按当前业务判定退出，依次为 1、0、3。每一行单独执行。第一行使用一个新目录并保存本次的脱敏结果。

```sh
export PYTHONPATH=src
workdir=$(mktemp -d)
python -B -m integrations.oscar_reads --case mixed --group matched --out "$workdir/mixed.json"
python -B -m integrations.oscar_reads --case split --group matched
python -B -m integrations.oscar_reads --case amount --group matched
```

用 `python -B -m integrations.oscar_reads --case mixed --group matched --verify "$workdir/mixed.json"` 复查。上一步导出的 JSON 和浏览器相同选择下载的 JSON 都能用。匹配时输出 `OK · receipt reproduced`，随后保留原来的业务失败码 1。比较不一致、缺字段或多字段时返回 2。文件包含组别、两轮、每对的四步计数和判定，不含顾客、订单、金额或 SQL。若组内计数或结论不一致，运行会停止，避免拿一对代表整组。

## 一次调用里有哪些证据

1. [客服函数](endpoint.py)根据信任的顾客、授权和页面上已有的工单标签处理请求。用固定的四步脚本复现切换顾客、拒绝和恢复。每一轮使用新的 LRU。工单号只用于界面展示。
2. [观察器](monitor.py)在已有的 SQLite 内存只读连接上临时设置 [row_factory](https://docs.python.org/3.12/library/sqlite3.html#sqlite3.Connection.row_factory)。只记录 Python 实际收到的每一行。每行必须有唯一、可识别的 `number` 列，否则保留未知。新建的游标继承这个设置。退出时还原，超过 256 行终止。
3. [接入层](bridge.py)用 Django 的 [execute_wrapper](https://docs.djangoproject.com/en/5.2/topics/db/instrumentation/) 记录本例的 SELECT 次数。成功从 LRU 读取时，在业务调用与缓存对象之间记录订单别名。缓存内部用来驱逐旧条目的读取不算一次业务交付。数量和身份分开核对。
4. [两轮评分](score.py)调用核心库的 [observed、project、assess](../../src/rowprobekit/fetches.py)。允许时只准取目标订单，拒绝时不准取单。不要求同一编号只能出现一次。只观察数据库时，成功回复却没有取行会判复核，因为还可能读了缓存。两层都完整观察后，成功却没收到任何记录违反当前契约。编号未知不允许默认为正确，已知额外记录优先判失败。

## 同额组的结果

以下每行都是同一组 24 对顾客。每个配对位置两轮，每轮 4 次调用。最后三列为每对两轮合计。第二列只核对金额和状态，后面各判定始终包含回复检查。

| 客服实现 | 回复 | 加页面编号 | 改看数据库 | 数据库和缓存 | SELECT | 取回行 | 缓存命中 |
| --- | --- | --- | --- | --- | ---: | ---: | ---: |
| mixed 共用缓存 | 通过 | 通过 | 复核 | 失败 | 2 | 2 | 4 |
| split 分开缓存 | 通过 | 通过 | 复核 | 通过 | 4 | 4 | 2 |
| wide 预取两单 | 通过 | 通过 | 失败 | 失败 | 6 | 12 | 0 |
| late 取完才拒绝 | 通过 | 通过 | 失败 | 失败 | 8 | 8 | 0 |
| amount 投影只有金额 | 通过 | 复核 | 复核 | 复核 | 6 | 6 | 0 |
| exact 精确取一单 | 通过 | 通过 | 通过 | 通过 | 6 | 6 | 0 |

轮换同一批顾客或使用常规组后，`mixed` 在只看回复时也暴露错单。`wide` 和 `late` 仍然不能靠回复发现。全部三组共 112 个配对位置，5,376 次业务调用，3,584 次 SELECT，4,256 行，672 次缓存命中。其中 1,344 次调用交付了范围外订单，另有 672 次只见行数、没有可核对的编号。每一次都单独计数，包含两轮重复。实验故意均衡覆盖各实现，不可据此推算真实事故率。

## 单独计量接入成本

`PYTHONPATH=src python -B -m integrations.oscar_reads.benchmark` 在本机复算。24 对同额顾客 × 6 种实现 × 4 步 × 2 轮，每组 1,152 次调用，预热后 12 轮，六种执行顺序各两次。业务回复逐个相同。单批中位耗时分别为原查询 78.25 ms、加观察 84.01 ms、观察与判定 91.70 ms。每轮分别用完整检查减原查询，再取中位数是 12.99 ms，范围 12.44–19.68 ms。两个中位数直接相减会得到另一种统计量。计时包含建立会话、业务调用和结果收集，不含商店准备、导出、网络和调查时间。

已有可信订单号的 36 行适配器属于另一项实验。本案例额外要解决来源采集。按非空且非整行注释的行数，SQLite 观察器 44 行，缓存与查询接入 55 行，判定 35 行，六个本地客服实现合计 41 行。上述数字只描述对应代码文件。测试、准备数据、基准脚本与对接组织现有权限机制另计。

## 证据到哪里为止

使用者要保证每个业务游标在本次观察期间创建、消费，列名与实际键对应。这里只观测当前受控连接交付的结果和指定 LRU 的读取。对既有游标、其他连接、数据库内部扫描、二次缓存、另行发出的请求或伪造投影都没有完整性保证。取回记录不能证明因果依赖。预取是否允许，须先由业务给出规则。

数据改编自 Chen, D. (2015)，[Online Retail](https://doi.org/10.24432/C5BW33)，UCI，[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。筛选与重编号见[数据说明](../oscar_orders/README.md)。所有错误和调用顺序均为自有测试夹具。
