# 用 MCP 查 Q3，为什么还取了 Q9？

同一站点、同一账户有两张取件单。Q9 排在 Q3 前面，两张起初都未就绪。若 SQL 漏掉单号，Python 可以先取两行再筛回 Q3。即使客户端每次都得到正确回复，额外一行也已进入工具。

在源码根目录使用装有官方 Python SDK `mcp==2.1.1` 的环境运行。

```sh
export PYTHONPATH=src
python3 -B -m integrations.pickup_mcp --check
python3 -B -m integrations.pickup_mcp --out artifacts/pickup-review
python3 -B -m unittest discover -s integrations/pickup_mcp -v
```

打开新目录中的 `index.html` 查看 `filter` 与基准的对比。可加 `--build filter_no_text` 等选项导出另一版，请换用新目录。每次命令行重放都会运行全部六版。`--check` 成功退出表示五组对比符合预期，其中包含预设失败。

## 如何读结果

原始数据、分别改动四张其他单、改动目标单、撤销会话授权，共七个条件。每个条件两轮，每版 14 次调用。精确查询基准只采一次，与五个候选共用。合计 84 次 `list_tools` 和 84 次 `call_tool`，工具定义和一条合成授权始终相同。

| 候选 | 与基准相比的回复 | SQLite 交给 Python 的行 | 判定 |
| --- | --- | --- | --- |
| `control` | 7/7 相同 | 精确查询每次一行，撤权零行 | pass |
| `filter` | 7/7 相同 | 6 个允许条件每次都多取 Q9 | fail |
| `late` | 7/7 相同 | 两次撤权都先取 Q3 再拒绝 | fail |
| `exact_no_text` | 7/7 无法确认 | 与精确查询一致 | review |
| `filter_no_text` | 7/7 无法确认 | 6 个允许条件每次仍多取 Q9 | fail |

后两版只返回结构化内容。客户端要求文本 JSON 与结构化结果一致，只有完整的 `{"status":"denied"}` 才算拒绝。缺文本时回复记为 `UNAVAILABLE`，已经观察到的多取仍触发 `SOURCE_MISMATCH`。在 `review.json` 的 `behavior.cases[0].after.worlds` 中，每个条件的 `fetches` 分别列出两轮取行证据。

## 换入自己的本地查询

参看 [run.py](run.py) 的 `await collect(trial, build, query)`。传入同一请求格式的同步 `query(db, request)`，用传入连接查询，选出 `row_key` 供观察器辨认，返回完整业务字典或抛出 `LookupRefused`。MCP 只接收单号，会话提供站点、账户和授权状态。异步适配器将无法确认的回复映射为 `LookupUnavailable`。

`SQLiteTrial.capture_async` 每次新建内存库。原始采集只留在内存中，`pin` 和 `review` 生成含 `report-v3` 的复核结果。整个示例在进程内运行，不监听端口。证据仅覆盖此连接交给 Python 的结果行，无法说明数据库扫描了哪些行或真实系统如何授权。
