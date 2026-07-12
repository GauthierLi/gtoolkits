---
name: check_lichuang_bom
description: "检查 BOM 中的立创料号是否已出现在一个或多个立创商城订单详情中。用于 PCB 打样/焊接前核对可能漏买的物料，以及找出订单里有但 BOM 里没有的物料。"
homepage: ""
metadata: { "openclaw": { "emoji": "📦", "requires": { "bins": [] } } }
---

# Check Lichuang BOM

## 使用时机

✅ **使用场景：**
- 用户提供一个或多个 BOM 表和一个或多个立创商城订单详情文件，需要核对是否漏买物料
- 需要把 BOM 已匹配物料剔除，只输出疑似漏买项
- 需要查看订单中存在但 BOM 中不存在的立创料号

❌ **不使用场景：**
- 需要检查实际库存、价格或发货状态
- 需要按采购数量判断是否买够数量
- 订单不是立创商城详情 Excel，或没有“商品明细列表”表格

## 功能说明

模块读取一个或多个 BOM 的 `Supplier Part` 列作为立创料号，并从立创订单 Excel 的“商品明细列表”表格中读取这些列：

- `序号`
- `商品编号`
- `品牌`
- `厂家型号`
- `封装`
- `商品名称`
- `订购数量（修改后）`
- `是否不发此货`
- `毛重（kg）`
- `商品单价`
- `商品金额`

然后输出三个表：

1. 可能漏买的阻容感物料：位号或分类属于 R/C/L 的缺料，按立创型号/规格/封装去重并合并数量和位号
2. 可能漏买的其他物料：其余缺料，按立创型号/规格/封装去重并合并数量和位号
3. 订单里有但 BOM 里没有的物料：订单中的立创料号不在 BOM 中

同时会把报告保存到输出目录。

## 输入参数

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `--bom` | list | 是 | 一个或多个 BOM 文件路径，支持 UTF-16/UTF-8/GB18030 CSV/TSV |
| `--orders` | list | 是 | 一个或多个立创商城订单详情 Excel 文件路径，支持 `.xls/.xlsx` |
| `--output-dir` | string | 否 | 输出目录，默认 `output/check_lichuang_bom` |

## 输出

输出目录包含：

- `report.txt`：BeautifulTable 文本报告
- `possible_missing_bom_items.csv`：所有可能漏买的 BOM 物料，立创料号列名为 `立创型号`
- `possible_missing_passives.csv`：可能漏买的阻容感物料，立创料号列名为 `立创型号`
- `possible_missing_others.csv`：可能漏买的其他物料，立创料号列名为 `立创型号`
- `order_items_not_in_bom.csv`：订单里有但 BOM 里没有的物料，立创料号列名为 `立创型号`

## 命令/用法

```bash
gtools check_lichuang_bom \
  --bom /path/to/core_bom.csv /path/to/base_bom.csv \
  --orders /path/to/order1.xls /path/to/order2.xls \
  --output-dir output/check_lichuang_bom
```

## 配置文件方式

```bash
gtools run --module-config configs/check_lichuang_bom/default.json
```

配置示例：

```json
{
  "bom": ["/path/to/core_bom.csv", "/path/to/base_bom.csv"],
  "orders": ["/path/to/order1.xls", "/path/to/order2.xls"],
  "output_dir": "output/check_lichuang_bom"
}
```

## 注意事项

- 当前版本只判断“料号是否出现”，不判断采购数量是否足够。
- BOM 中没有 `Supplier Part` 的物料不会进入“漏买”表。
- 订单解析基于“商品明细列表”表格和固定表头，不从二进制文本中用正则猜测料号。
