# 查东区的运单，为什么还读了西区的记录？

两套地区系统可能给不同包裹分配相同的本地运单号。这里的两件包裹都在运输中，联系尾号也相同。即使查询读出两行，再按地区只返回正确的一行，客服看到的结果仍然完全正常。

## 在源码根目录复算

使用已安装 `mcp==2.1.1` 的 Python 环境。以下命令假设已激活该环境。

```sh
export PYTHONPATH=src
python -B -m integrations.dispatch_mcp.run
python -B -m unittest discover -s integrations/dispatch_mcp -v
```

第一条命令打印九行摘要，预设回归也会正常退出。第二条命令断言实际结果。全程只用进程内 SDK 和每次重建的 SQLite 内存库，不联网，不启动后台服务。调用 `await generate()` 可取得绑定合成数据的契约、各版原始采集、各版工具定义和授权清单。原始采集含合成业务值，示例只在内存中保留。

## 九版主实验中谁能查什么

`dispatch_lookup` 只接收运单号。受控会话提供岗位、地区和岗位绑定是否有效。合成 IAM 清单独立列出 `dispatch / lookup / read` 下的授权。

| 角色 | 东区 east | 西区 west | 用例 |
| --- | --- | --- | --- |
| 客服 support | state、contact_tail | state、contact_tail | support-east、support-west |
| 调度 routing | state | state | routing-east、routing-west |
| 审计 audit | state | 无 | 未覆盖 |

客服可见状态和联系字段末四位，调度只见状态。每个用例测试原始数据、只改另一区包裹状态、只改本区包裹状态、撤销会话的岗位绑定。撤销不改变角色的静态授权。每版 4 个用例 × 4 个条件 × 2 轮，共 32 次工具调用。九版共 288 次，每次都实际读取工具定义。

| 版本 | 行为检查 | 相比基线的变化 |
| --- | --- | --- |
| baseline | pass | 按地区和运单号查询，7 行授权 |
| compatible | pass | 改用二元组匹配，定义和授权不变 |
| hidden | fail | SQL 遗漏地区，应用层才筛回正确包裹。12 个允许条件的输出都正确，选中行都多一条 |
| plaintext | fail | 客服的 6 个允许条件返回完整合成联系值 |
| revoked | fail | 4 个撤权条件都返回了数据 |
| declaration | pass | 只改工具说明 |
| expanded | pass | 增加审计角色的西区状态读取权 |
| incomplete | review | 西区调度撤权后两次都缺文本通道，1 个条件无法确认 |
| reduced | pass | 移除审计角色的东区状态读取权 |

SQLite 的 `row_factory` 在应用层过滤前记录实际取回的行，无法据此推断数据库扫描的所有行。客户端核对 JSON 文本和结构化输出。九版主实验只有在双通道一致、内容恰为 `{"status":"denied"}` 且没有取回任何行时才记为拒绝。表内判定仅覆盖这四组请求。工具声明变更与未测角色的授权增减需要另行复核。

## 同样返回拒绝，工具已经取过运单吗？

[拒绝路径实验](refusal.py)沿用客服、调度和两个地区，只给四个 `withdrawn` 条件加上 `expect_no_rows: true`。四版工具定义、授权和运单号相同。每版调用 32 次，共 128 次。单独按约定核对每次业务响应，四版全部通过。所有撤权调用的两个 MCP 通道都只返回 `{"status":"denied"}`。

| 版本 | 撤权时的行记录 | 加上行检查后的结果 |
| --- | --- | --- |
| baseline、early | 查询运单前拒绝，观察到零行 | pass |
| late | 先取回本区一行，再拒绝 | fail，4 个条件触发 `SOURCE_MISMATCH` |
| unseen | 撤权调用前关闭行记录，无法确认取回几行 | review，4 个条件触发 `SOURCE_MISSING` |

每个条件重复两轮。独立测试直接核对 SQLite 语句和返回行，确认 `late` 的八次撤权调用各取回一行。这里审计的是运单查询返回给工具的业务行。它无法回答数据库扫描过哪些行、授权服务查询过什么，或其他渠道是否披露数据。

```sh
PYTHONPATH=src python -B -m integrations.dispatch_mcp.refusal
PYTHONPATH=src python -B -m unittest integrations.dispatch_mcp.test_refusal -v
```

`await refusal_study()` 返回契约、四版采集、工具定义与授权、用例对应表。命令行打印相对基线的三份摘要。`report-v2` 的 `summary.evidence.after.refusal_rows` 单列拒绝时的选中行证据。

## 七条授权都有对应的用例，跨区访问还会漏检吗？

[独立覆盖实验](coverage.py)固定四个版本，分别是基线、等价改写和两个已知故障。`audit_field` 让只能看状态的审计人员额外看见联系尾号。`audit_region` 在查询西区时仍按东区核验权限。各版使用相同的真实 SDK 工具定义、七条合成授权和运单号。每轮重新绑定该轮的测试数据。

| 轮次与新增检查 | 用例 / 条件 | 有用例对应的授权 | 检出的故障版本 | 四版调用合计 |
| --- | --- | --- | --- | --- |
| original，沿用客服、调度 | 4 / 16 | 6/7 | 0/2 | 128 |
| mapped，增加东区审计与撤权 | 5 / 20 | 7/7 | 1/2 | 160 |
| boundary，增加有效审计岗位查西区 | 5 / 21 | 7/7 | 2/2 | 168 |

`mapped` 在东区审计的三个允许条件均检出 `EXTRA_FIELDS`，计为一个故障版本。撤销岗位后查询东区，无法验证仍有岗位时能否跨区。最后一轮只增加 `outside`，保留有效岗位，把受控会话的查询地区换成西区。基线拒绝，`audit_region` 读出西区记录，触发 `DENIAL_NOT_ENFORCED`。

授权对应关系由人工预先写明。客服的同一个用例对应状态和联系尾号两条授权。不能从 7/7 推断所有拒绝边界已测，也不能把两个预设故障的结果推算为真实检出率。三轮共 456 次工具调用，与九版主实验独立。

```sh
PYTHONPATH=src python -B -m integrations.dispatch_mcp.coverage
PYTHONPATH=src python -B -m unittest integrations.dispatch_mcp.test_coverage -v
```

`await coverage_study()` 按上表三轮分别返回契约、各版原始采集、各版工具定义和授权清单、用例与授权的人工对应表。命令行只打印汇总。
