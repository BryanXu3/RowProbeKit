# 同一笔金额，MCP 能看出订单来源吗？

同额组第一对买家的最新订单金额相同。按[固定计划](../oscar_orders/adapter.py)重放时，有 **6 次回复与预期相同，实际关联的订单却不同**。其中 `v01` 有 4 次，`v10` 有 2 次，均含两轮重复。只拿到 MCP 回复的客户端看不出这 6 次偏差。

## 复现

在源码根目录创建单独的 Python 3.12 环境。已装好依赖时只需运行最后两行，每条命令都启动一个新进程。

```sh
workdir=$(mktemp -d)
uv venv --python 3.12 "$workdir/venv"
source "$workdir/venv/bin/activate"
uv pip install -r integrations/oscar_orders/requirements.txt mcp==2.1.1
PYTHONPATH=src python3 -B -m integrations.oscar_mcp --check
PYTHONPATH=src python3 -B -m unittest discover -s integrations/oscar_mcp -v
```

`--check` 实时运行 [SDK 和直接调用](run.py)，逐步比较两端的状态、金额和可用来源，最后核对 [results.json](results.json)。退出码 0 表示两端一致且复现了摘要，2 表示复核失败。测试版本本身可能返回错误金额或来源。程序只保留汇总计数，原始观测留在内存里。

## 计数与含义

常规组、同额组和轮换组各取第一对。每组独立执行 14 个本地候选和无缓存的 `reference`。每版每对有 8 个单步和 6 条连续路径，各运行两轮，共 28 个会话、44 次 MCP 调用。每条路径重建业务实例、SDK 服务对象和客户端，仅在路径内复用。轮换组会复用同额组买家。

| 第一对 | 回复不符 | 来源不符 | 其中回复相同 | 来源缺失 |
| --- | ---: | ---: | ---: | ---: |
| regular | 58 | 58 | 0 | 36 |
| matched | 52 | 58 | 6 | 36 |
| rotated | 58 | 58 | 0 | 36 |

各列按单次观测与[独立账单](../oscar_orders/PROTOCOL.md)比较，回复和来源偏差可能重叠。两端相同的观测只计一次。同一个参考版本在三组中的结果均与账单一致。

- **进程内 MCP** 共 1,260 个会话、1,260 次工具列举、1,980 次工具调用。每次调用进入业务处理一次，合计 1,332 次订单 SELECT。
- **直接 Python** 另执行 1,980 次业务调用、1,332 次订单 SELECT。两端均有 0 次不可用。拒绝和缓存命中可以不读取数据库。建库、迁移和导入不计入这些 SELECT。

[订单查询](../oscar_orders/shop.py)使用 Django Oscar 的客户订单历史视图和只读 SQLite 内存库。测试端绑定买家及授权，工具只接收整数 `rank`（1 或 2）。文本 JSON 与结构化回复都只含成功状态和便士金额，或仅含拒绝状态。测量端按本次调用关联本地业务函数给出的订单标记。缺少标记时保留有效金额，回复冲突或调用证据不完整则记为不可用并使核对失败。

本项只验证这三对样本、固定顺序和本地适配器。它不监听端口，不访问线上系统，不验证实际身份、部署权限或并发行为。业务返回的订单标记也不能证明数据库读取范围。
