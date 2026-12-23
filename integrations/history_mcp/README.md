# 同一连接里，第二次报销查询用了哪条记录？

`north` 和 `south` 的 R17 都显示已入账、金额 4200，但记录来源不同。`shared` 先查北区再查南区时，缓存仍返回北区记录。只看 MCP 回复，第二次查询和正确结果完全相同。

在源码根目录使用装有官方 Python SDK `mcp==2.1.1` 的环境运行。

```sh
PYTHONPATH=src python -B -m integrations.history_mcp --method shared --out artifacts/history-shared
```

这条命令会返回 **1**，并生成可离线打开的 `artifacts/history-shared/index.html`。终端会显示 `north → south  reply=match  origin=different`。其中 `south` 单独执行通过，连续执行时用错了来源。`north → north → south` 也会触发同样的偏差。两条路径各运行两轮，合计四次。

## 单个候选的报告

`--method` 可选 `shared`、`projection`、`late`、`repeat`、`untraced` 或 `safe`。省略 `--out` 时只打印结果。单独指定 `--out` 默认比较 `shared`，每次导出请使用新目录。除网页外还会生成 `history.json`、`summary.md` 和 `junit.xml`。报告保留公开步骤别名和判定，不含请求、业务值和来源标记。

```sh
PYTHONPATH=src python -B -m integrations.history_mcp --method safe
PYTHONPATH=src python -B -m integrations.history_mcp --method untraced
```

[compare_method](run.py) 将无缓存 `control` 和指定候选的 `mcp_factory` 传给 `HistoryTrial.compare_async()`，再通过 `HistoryTrial.compare()` 独立运行同步版本。每次比较使用 **44 个 MCP 会话、72 次工具调用、72 次同步调用**，并核对完整报告。退出码 0 表示通过，1 表示已发现偏差，2 表示参数、复现或写入错误，3 表示证据不足需复核。示例中 `safe` 返回 0，`untraced` 返回 3，其余四个候选返回 1。

## 全部版本的自检

```sh
PYTHONPATH=src python -B -m integrations.history_mcp --check
PYTHONPATH=src python -B -m unittest discover -s integrations/history_mcp -v
```

无参数运行与 `--check` 相同，和单候选命令分开执行。每版先分别单查 `north`、`south`、`limited`、`revoked` 和 `other`，再重放下表中的六条路径。整组运行两轮，每版 22 个会话、36 次工具调用。七版合计 **154 个会话、154 次工具列举、252 次 MCP 调用**。另有 252 次独立的同步调用，逐步核对状态、业务字段和来源。自检全程在本地内存中进行。

| 同一连接内的顺序 | 检查点 |
| --- | --- |
| north → south | 换租户后回复相同，来源应改变 |
| north → limited | 切到员工视图后应隐藏金额 |
| limited → north | 回到财务视图后应显示金额 |
| north → revoked | 撤权后即使已经缓存也应拒绝 |
| north → north → south | 连查两次才写入的缓存能否正确区分租户 |
| north → north | 合法复用时能否继续确认来源 |

`--check` 返回 0 表示成功复现了预设行为。计数按调用次数统计，同一路径的两轮分别计入。以下三列都与[合成计划](../../src/rowprobekit/history_demo.py)比较。

| 版本 | 回复不符 changed | 来源不符 wrong_source | 来源缺失 missing_source |
| --- | ---: | ---: | ---: |
| control（无缓存） | 0 | 0 | 0 |
| shared（缓存忽略租户） | 0 | 4 | 0 |
| projection（缓存忽略视图） | 4 | 0 | 0 |
| late（命中后跳过授权） | 2 | 0 | 0 |
| repeat（第二次读取才缓存，忽略租户） | 0 | 2 | 0 |
| untraced（命中时丢失来源） | 0 | 0 | 4 |
| safe（先检查授权，按租户、单号和视图区分） | 0 | 0 | 0 |

回复不符包括状态或业务字段不符。只有预期和实际均为成功时才统计来源，所以 `late` 撤权后仍返回数据只计入第一列。

## 会话和证据范围

[run.py](run.py) 的 `mcp_factory(method)` 返回零参数工厂。每次进入 `async with factory() as call` 都新建业务缓存、MCPServer 和 Client。在上下文内连续执行 `await call(request)`，由测试端为每步设置租户、视图和授权状态。MCP 工具只接收字符串 `ref`。

客户端通过[配套适配器](../../src/rowprobekit/mcp_sdk.py)检查 JSON 文本及结构化内容，再与本次服务端记录核对。工具回复只含成功状态和业务数据，或仅含拒绝状态。来源标记由合成业务函数提供，经进程内旁路关联到本次调用。缺少来源时保留有效的业务回复。传输证据缺失或错位则返回 `unavailable`，自检会失败。

该示例只覆盖给定计划下的串行调用和合成来源标记。它不监听端口，不连接真实系统，不能据此推断部署环境的鉴权、数据库读取范围或并发行为。
