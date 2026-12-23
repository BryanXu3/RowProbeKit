# 零售订单回放

查询自己的订单 A 时，另一位用户的订单 B 也可能显示“已送达”。如果适配器取错了行，单看状态能发现吗？

在项目根目录运行。需要 Python 3.11 及以上和标准库 SQLite。随附的小样本可直接离线使用。

```sh
PYTHONPATH=src python3 -B experiments/retail/replay.py
PYTHONPATH=src python3 -B -m unittest discover -s experiments/retail -p 'test_*.py' -v
```

## 结果

先写下[取样和判分规则](PLAN.md)，再从 500 位用户、1,000 张订单双向核对归属，1,000 张均符合条件。四种原始状态各取四对，总共 16 对，涉及 32 位不同用户。下表中正常列是误报，其余三列是检出数。本次主实验六种方法均可评估全部 16 对，均无待复核项。

| 方法 | 正常 | 同值错选 | 异值错选 | 状态索引冲突 | 检出合计 |
|---|---:|---:|---:|---:|---:|
| 单次原始快照 | 0/4 | 0/4 | 4/4 | 0/4 | 4/12 |
| 手写单次状态断言 | 0/4 | 0/4 | 4/4 | 0/4 | 4/12 |
| 手写三组输出断言 | 0/4 | 4/4 | 4/4 | 0/4 | 8/12 |
| RowProbeKit 仅比较输出 | 0/4 | 4/4 | 4/4 | 0/4 | 8/12 |
| 手写输出和选中行断言 | 0/4 | 4/4 | 4/4 | 4/4 | 12/12 |
| RowProbeKit 比较输出和选中行 | 0/4 | 4/4 | 4/4 | 4/4 | 12/12 |

每对订单独立建两行内存表，查询前开启只读。固定 A 的用户和订单号，分别查原始数据、只改 B、只改 A。每组重复两次，每个版本每种模式采集 96 次，单次方法只取原始数据的第一次。每对订单计一个样本。

- **始终取最后一行**会误选 B。如果原始状态相同，只改 B 后结果不该变化，只改 A 后结果应该变化。两次检查都能暴露错误。
- **按状态找最后一行**会在状态相同时误选 B。单独修改任意一行后冲突消失，查询又选回 A。三组输出都正确，只有在原始数据上记录实际选中行才发现错误。
- **关闭候选端的行记录**且契约仍要求来源时，另一次测试得到 8 个明确失败、8 个待复核、0 个通过。待复核包括 4 个正常样本和 4 个索引冲突样本。

读取层用 SQLite 返回的 `rowid` 映射到插入时登记的订单编号，随后只向工具调用方返回状态。记录仅说明查询最终选中了哪一行，不能说明数据库扫描过哪些行、模型使用了什么，或用户看到了什么。给定同等证据，手写断言与框架结果一致。这里检验的是已有工具能否在另一份数据上复现两类受控错误，未衡量接入成本或性能。

## 来源和复验

样本取自 Sierra Research 的 [τ-bench v2.0.0](https://github.com/sierra-research/tau2-bench/commit/989d3285ae669e49503324bdb9981bf14fccedeb)，依据[零售政策](https://github.com/sierra-research/tau2-bench/blob/989d3285ae669e49503324bdb9981bf14fccedeb/data/tau2/domains/retail/policy.md)里单次对话只服务一位已认证用户的要求。这里只模拟已认证后的状态查询。[原许可](LICENSE.sierra.txt)为 MIT，版权归 Sierra Research。[种子](seed.json)记录提交和三个文件的 SHA-256。保留原状态，订单和用户均重新编号，剔除个人资料和原始编号。分组、扰动、SQL 适配器与错选行为都由本实验构造。结果不代表 τ-bench 官方评分，也无法估计实际系统的出错率。

只在需要从头重建样本时运行下列命令。它们把三个静态文件保存到新建的临时目录，校验散列后在标准输出重建种子，并与仓库文件逐字节比较。

```sh
(
  set -eu
  tmpdir=$(mktemp -d)
  printf 'Temporary input directory %s\n' "$tmpdir"
  commit=989d3285ae669e49503324bdb9981bf14fccedeb
  base="https://raw.githubusercontent.com/sierra-research/tau2-bench/$commit"
  for resource in LICENSE data/tau2/domains/retail/policy.md data/tau2/domains/retail/db.json; do
    curl -q --fail --silent --show-error --proto '=https' "$base/$resource" -o "$tmpdir/${resource##*/}"
  done
  python3 -B experiments/retail/prepare.py "$tmpdir" > "$tmpdir/seed.json"
  cmp "$tmpdir/seed.json" experiments/retail/seed.json
  cmp "$tmpdir/LICENSE" experiments/retail/LICENSE.sierra.txt
)
```
