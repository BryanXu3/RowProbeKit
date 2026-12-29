# 复核实验结果

[阅读路线](README.md) · [命令与环境](DECISIONS_AND_COMMANDS.md) · [订单实验](ORDERS.md) · [数据来源与许可](../THIRD_PARTY_NOTICES.md)

同一笔查询可以同时满足两条描述。返回金额正确，但用于回答的订单属于别人。复核时应分别确认回复、取行和证据是否完整。下面的命令都从源码根目录执行。除非另有说明，命令只读内置样本，临时输出写入新的目录。

## 先重现三种判定

安装 Python 3.11 或更高版本后，逐条运行以下命令。核心不需要第三方包。

```sh
python3 -I -B -S run.py history --method shared --outputs-only --path north south
python3 -I -B -S run.py history --method shared --path north south
python3 -I -B -S run.py history --method safe --path north south
python3 -I -B -S run.py history --method untraced --path north north
```

| 场景 | 退出码 | 为什么 |
| --- | ---: | --- |
| 共享缓存，只查回复 | 0 | 两个租户的金额相同 |
| 同一实现，检查来源 | 1 | 南区收到的结果仍指向北区记录 |
| 缓存区分租户 | 0 | 两笔金额与记录来源均符合各自的预期 |
| 连续查两次北区，第二次缺少来源 | 3 | 回复相符，缓存命中后来源未知 |

输入或文件错误退出 2。单例的非零状态可能正是预设的反例。批量核验脚本只在每个反例、正常对照和证据不足的情形都符合预期时返回 0。

## 按依赖选择测试

```sh
python3 -I -B -S scripts/verify.py
python3 -I -B -S scripts/render.py --check
```

第一条命令实际执行标准库测试和固定回放，包括单次查询、连续调用、权限、合成脱敏视图和跨版本比较。它也会检查预先保留的报告结构。第二条命令重新生成展示内容并逐字节比对离线视图。两条都不需要启动服务。

下列命令使用 Python 3.12 和 POSIX shell。准备新环境时需要包索引或已备好的依赖。装完后，测试只运行本地 SQLite、Django 测试客户端、进程内 MCP 和本地标准输入输出子进程。

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r integrations/oscar_freshness/requirements.txt mcp==2.1.1
.venv/bin/python -I -B scripts/verify.py --oscar --mcp --exhaustive
```

完整模式包含基础测试，二者的测试数不能相加。单独运行某个实验可查阅[模块与对照表](../integrations/oscar_orders/README.md)。需要下载原始数据的取样复核、计时基准、浏览器测试和安装包测试分别运行。它们不属于以上命令。

[订单接口对照](../integrations/drf_orders/README.md)单独安装 Django REST framework。基础测试会离线复算汇总。要核对真实路由、序列化字段和渲染后回调，请另开一个 Python 3.12 环境执行以下命令。两轮请求应复现全部预置结果，包括无末端记录时的漏检。

```sh
workdir=$(mktemp -d)
python3.12 -m venv "$workdir/venv"
"$workdir/venv/bin/python" -m pip install -r integrations/drf_orders/requirements.txt
"$workdir/venv/bin/python" -IB integrations/drf_orders/test_native.py
"$workdir/venv/bin/python" -IB integrations/drf_orders/run.py --check
```

## 把浏览器中的判定和实际查询对上

```sh
workdir=$(mktemp -d)
.venv/bin/python -I -B scripts/try_shop.py --out "$workdir/orders"
.venv/bin/python -I -B scripts/try_shop.py --verify "$workdir/orders"
```

打开输出目录里的 `orders/index.html`。金额通过、来源失败、修复后通过、来源缺失待核实，四份报告共用 32 次工具调用和 30 次订单查询。前两份复用同一组观测。第二条命令重新执行并检查输出文件，不覆盖原件。只拿到一个报告时，`run.py explain` 可以复核结构和解释判定，无法凭空重建业务输入。

## 哪些结果不能合并

- [初始订单试验](../integrations/oscar_orders/results.json)和[追加选路](../integrations/oscar_orders/plans.json)区分正常、预置故障和缺证候选。每轮 88 次的追加方案仍漏掉 1 个故障。[事后穷举](../integrations/oscar_orders/REVISIT.md)只解释漏检，不更改最初分数。
- [实际取行](../integrations/oscar_reads/README.md)按调用计数。[原生列表](../integrations/oscar_page/README.md)按页核对。重复查询、复测与故障版本数的分母各不相同。
- [通知补发](../integrations/oscar_commits/OUTBOX.md)验证受控线程顺序下的内存状态，未覆盖断电、进程重启或分布式投递。
- [接入研究](../experiments/adoption/README.md)使用分开的模型上下文，共享文件系统。适配器行数、单机启动耗时和重复基准不能换算成真人工时或生产事故率。
