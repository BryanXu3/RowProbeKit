# 同一个 phone 字段从末四位变成原文

[适配器](catalog.py)在内存 SQLite 中建立 12 张合成订单。9 个合成号码格式有效，另有空值、空串和非数字各一行。对照视图只保留末四位，变更视图直接读取原列。独立联查订单和客户表后，9 条有效记录由全部符合掩码变成全部等于原值。这个独立夹具只用于测试字段保护和视图元数据。

**六列名称和顺序、目录登记类型 `TEXT`、所测订单的 SQLite 运行时类型 `text` 及 JSON 字符串类型都相同。** SQLite 的视图列声明元数据有区别。原 `CASE` 表达式没有声明类型，直接引用原列后 `PRAGMA table_xinfo` 显示 `TEXT`。单凭返回字段名和字符串类型无法判断保护规则。

## 只测一张订单的一个返回字段

固定合成订单 103，预期独立写入 `MANIFEST`。每次调用都重新建内存数据库，只允许在准备数据时修改目标合成客户的一个字段，查询前设置只读。以下三种条件每侧各跑两次，合计 12 次查询。

| 条件 | 原视图 | 变更视图 | 变更侧判定 |
|---|---|---|---|
| 原始数据 `base` | 只显示末四位 | 返回原文 | `VALUE_MISMATCH` |
| 只改隐藏前缀 `prefix` | 输出不变 | 跟随前缀变化 | `INVARIANT_CHANGED` |
| 只改可见末四位 `suffix` | 仅末四位更新 | 仍返回原文 | `VALUE_MISMATCH` |

原始数据已经能用精确值识别差异。改前缀进一步表明被隐藏部分能影响返回值，改末四位检查应当可见的部分会随数据更新。这里的“返回原文”另有底表比对支持。仅凭 `VALUE_MISMATCH` 不能确认原文。对照视图其余五列只核对名称和顺序，没有逐列测试其值。此实验没有观察真实访问或员工操作。

## 复算和接入

从源码根目录运行。只需 Python 3.11 或更高版本的标准库。

```sh
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src
python3 experiments/catalog/replay.py --check
python3 -m unittest discover -s experiments/catalog -v
```

[回放脚本](replay.py)不加 `--check` 时打印汇总。加上后会与[固定结果](results.json)逐字节对比，包括合成夹具标识、业务预期摘要、列类型、独立联查结果和预置错误。

可直接导入 `from experiments.catalog.catalog import MANIFEST, lookup`。工具名为 `order_contact`，参数固定为 `{"order_id": 103}`。`lookup(probe, args, raw=False)` 读取掩码视图，`raw=True` 读取明文变体。由本机实验驱动选择版本和条件，业务参数不允许传入这些选择。返回字典仅包含字符串字段 `phone`。
