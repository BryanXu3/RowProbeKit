# 让这次漏掉的问题留在下次回归里

这是已知结果后的工程补测。它比较的是如何保留两条已经定位的失败路径，不能用于衡量对新错误的泛化能力。[原始分数](results.json)和[自动选路](plans.json)保持不变，尤其 88 次计划仍只发现 8/9。

## 跑分前固定的条件

- 沿用有 8 个单步、6 条多步的首轮方案，每个版本每轮 22 次查询。原路径逐条保留。
- 增加 7 个调用位置，预算合计 29。第一种用默认 `extend_schedule` 自动填充余量。第二种要求加上两条完整的回归记录。比较实际调用与 SELECT 次数。剩余不足时宁可少用一次预算，也不允许截短要求保留的路径。
- 必须保留的第一条是 `A1F → A1D → B1F`，A 查自己的单，下一步被拒绝，随后恢复并切到 B。检查上一位顾客的信息有没有被旧面板带回来。第二条是 `A1F → A2F → A1F → A1F`，重复切换同一个人的最近两笔，检查缓存的键值关联。两条分别针对已知的 v05 和 v06。
- 在原 112 个配对位置，逐版运行 14 个候选和独立参考，两轮，真实查本地 Oscar。每一版仍由账单和库分别判定。检查必测方案能否覆盖 v05、v06，原失败项有无丢失，正常版本是否被误拦，缺证是否可以区分。不得丢弃无改善或表现变差的结果。
- 数据来自 Chen, D. (2015)，[Online Retail](https://doi.org/10.24432/C5BW33)，UCI，[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)，选样和重编号过程见[数据说明](README.md)。没有使用新的客户行为样本。

## 实测结果和复现

| 保留首轮后新增的 7 个位置 | 找到的已知错误 | 后来新增的发现 | 仍漏掉 | 候选 SELECT |
| --- | ---: | --- | --- | ---: |
| [默认追加](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=plans&plan=extended&inspect=v05) | 6/9 | v14 | v05、v06、v13 | 61,152 |
| [两条必测](https://bryanxu3.github.io/RowProbeKit/#view=shop&page=plans&plan=pinned&inspect=v13) | 8/9 | v05、v06、v14 | v13 | 60,928 |

每种方法 29 × 14 × 112 × 2 = 90,944 次候选调用，另有 6,496 次参考调用。三组分别计分均得到相同的版本数。正常版本 3 个全通过，缺证 2 个均复核。首轮的 5 个错误没有丢。两条必测是看过漏检才指定的。第四步的重复查询重现 v06，前面的“总览 → 详情 → 总览”也触发 v14。分组、调用和最早异常见[整份归档](regression.json)。

v13 只会在顾客与顺位同时变化时取错当前顾客的单。前两条必测一次只改变其中一项。在[已装好依赖的环境](README.md)里依次运行，前两条的退出码应为 0、1。第二条新增精确指定的两步，把该版本每轮的调用数从 29 改成了 31。这里单独复现 v13，没有重新计算全体 14 版的分数。末条重新检查 29 次两组计划的完整结果，预期退出 0。

```sh
export PYTHONPATH=src
python -B -m integrations.oscar_orders --group matched --pair 1 --strategy pinned --code v13
python -B -m integrations.oscar_orders --group matched --pair 1 --strategy pinned --code v13 --require-path A2F B1F
python -B -m integrations.oscar_orders.regression --check
```

### 怎样留给下一版

通用命令 `schedule` 接受可重复的 `--require-path`，Python 入口为 `extend_schedule(plan, budget=29, required_paths=[["A1F", "A1D", "B1F"], ["A1F", "A2F", "A1F", "A1F"]])`。示例假定输入为对应 22 次首轮计划。它按顺序保留旧路径、必测路径，再自动分配余量。相同完整路径只计一次，旧长路径的前缀若要作为独立的新会话，仍须单列。预算容不下时报告输入错误，不截短、不静默删旧测试。对已有项目，先把能稳定重现的输入和独立预期写进测试，再决定剩余预算。
