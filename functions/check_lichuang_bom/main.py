"""Check Lichuang BOM against one or more LCSC order detail files."""

import argparse
import csv
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import xlrd
from beautifultable import BeautifulTable
from gtools.registry import ARGS, FUNCTION


ORDER_HEADERS = [
    "序号",
    "商品编号",
    "品牌",
    "厂家型号",
    "封装",
    "商品名称",
    "订购数量（修改后）",
    "是否不发此货",
    "毛重（kg）",
    "商品单价",
    "商品金额",
]


@dataclass
class BomItem:
    source: str
    no: str
    quantity: str
    code: str
    comment: str
    designator: str
    footprint: str
    category: str
    name: str
    manufacturer_part: str
    manufacturer: str


@dataclass
class OrderItem:
    code: str
    source: str
    brand: str
    manufacturer_part: str
    footprint: str
    name: str
    quantity: str
    not_shipped: str


def _read_text(path: Path) -> str:
    for encoding in ("utf-16", "utf-8-sig", "gb18030", "utf-8"):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeError:
            continue
    return path.read_text(errors="replace")


def _read_bom(path: Path) -> list[BomItem]:
    text = _read_text(path)
    sample = text[:2048]
    delimiter = "\t" if sample.count("\t") >= sample.count(",") else ","
    rows = csv.DictReader(text.splitlines(), delimiter=delimiter)

    required = {"Quantity", "Comment", "Designator", "Supplier Part"}
    missing = required - set(rows.fieldnames or [])
    if missing:
        raise ValueError(f"BOM 缺少必要列: {', '.join(sorted(missing))}")

    items = []
    for index, row in enumerate(rows, start=1):
        code = (row.get("Supplier Part") or "").strip()
        items.append(
            BomItem(
                source=path.name,
                no=(row.get("No.") or str(index)).strip(),
                quantity=(row.get("Quantity") or "").strip(),
                code=code,
                comment=(row.get("Comment") or "").strip(),
                designator=(row.get("Designator") or "").strip(),
                footprint=(row.get("Footprint") or "").strip(),
                category=(row.get("Category") or "").strip(),
                name=(row.get("Name") or "").strip(),
                manufacturer_part=(row.get("Manufacturer Part") or "").strip(),
                manufacturer=(row.get("Manufacturer") or "").strip(),
            )
        )
    return items


def _cell_text(sheet, row: int, col: int) -> str:
    if col >= sheet.ncols:
        return ""
    value = sheet.cell_value(row, col)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _read_order_items(path: Path) -> list[OrderItem]:
    if path.suffix.lower() not in {".xls", ".xlsx"}:
        raise ValueError(f"订单文件必须是 Excel 文件: {path}")

    book = xlrd.open_workbook(str(path))
    items = []
    for sheet in book.sheets():
        header_row = _find_order_header_row(sheet)
        if header_row is None:
            continue

        header_map = {
            _cell_text(sheet, header_row, col): col for col in range(sheet.ncols)
        }
        for row in range(header_row + 1, sheet.nrows):
            serial = _cell_text(sheet, row, header_map["序号"])
            code = _cell_text(sheet, row, header_map["商品编号"])
            if not serial or not code:
                break
            items.append(
                OrderItem(
                    code=code,
                    source=path.name,
                    brand=_cell_text(sheet, row, header_map["品牌"]),
                    manufacturer_part=_cell_text(sheet, row, header_map["厂家型号"]),
                    footprint=_cell_text(sheet, row, header_map["封装"]),
                    name=_cell_text(sheet, row, header_map["商品名称"]),
                    quantity=_cell_text(sheet, row, header_map["订购数量（修改后）"]),
                    not_shipped=_cell_text(sheet, row, header_map["是否不发此货"]),
                )
            )
        if items:
            break

    if not items:
        raise ValueError(f"未在订单文件中找到商品明细列表: {path}")
    return _dedupe_order_items(items)


def _find_order_header_row(sheet) -> int | None:
    for row in range(sheet.nrows):
        values = [_cell_text(sheet, row, col) for col in range(sheet.ncols)]
        if "商品明细列表" not in values:
            continue
        for candidate in range(row + 1, min(row + 6, sheet.nrows)):
            candidate_values = {_cell_text(sheet, candidate, col) for col in range(sheet.ncols)}
            if set(ORDER_HEADERS).issubset(candidate_values):
                return candidate
    return None


def _dedupe_order_items(items: Iterable[OrderItem]) -> list[OrderItem]:
    seen = set()
    deduped = []
    for item in items:
        key = (item.code, item.source)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped


def _is_passive_bom_item(item: BomItem) -> bool:
    category = item.category
    if category.startswith(("电阻", "电容", "电感")):
        return True
    designators = [
        designator.strip().upper()
        for designator in item.designator.split(",")
        if designator.strip()
    ]
    return bool(designators) and all(
        len(designator) > 1
        and designator[0] in {"R", "C", "L"}
        and designator[1].isdigit()
        for designator in designators
    )


def _quantity_as_int(value: str) -> int | None:
    try:
        return int(float(value))
    except ValueError:
        return None


def _join_unique(values: Iterable[str]) -> str:
    seen = []
    for value in values:
        for part in str(value).split(","):
            stripped = part.strip()
            if stripped and stripped not in seen:
                seen.append(stripped)
    return ",".join(seen)


def _merge_bom_items(items: Iterable[BomItem]) -> list[BomItem]:
    grouped = {}
    order = []
    for item in items:
        key = (
            item.code,
            item.comment,
            item.footprint,
            item.category,
            item.name,
        )
        if key not in grouped:
            grouped[key] = []
            order.append(key)
        grouped[key].append(item)

    merged = []
    for key in order:
        group = grouped[key]
        first = group[0]
        quantities = [_quantity_as_int(item.quantity) for item in group]
        quantity = (
            str(sum(quantity for quantity in quantities if quantity is not None))
            if all(quantity is not None for quantity in quantities)
            else _join_unique(item.quantity for item in group)
        )
        merged.append(
            BomItem(
                source=_join_unique(item.source for item in group),
                no=_join_unique(item.no for item in group),
                quantity=quantity,
                code=first.code,
                comment=first.comment,
                designator=_join_unique(item.designator for item in group),
                footprint=first.footprint,
                category=first.category,
                name=first.name,
                manufacturer_part=first.manufacturer_part,
                manufacturer=first.manufacturer,
            )
        )
    return merged


def _make_table(headers: list[str], rows: list[list[str]]) -> BeautifulTable:
    table = BeautifulTable(maxwidth=180)
    table.detect_numerics = False
    table.columns.header = headers
    for row in rows:
        table.rows.append(row)
    return table


def _write_csv(path: Path, headers: list[str], rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as fp:
        writer = csv.writer(fp)
        writer.writerow(headers)
        writer.writerows(rows)


def _print_and_save_report(
    output_dir: Path,
    missing_rows: list[list[str]],
    passive_missing_rows: list[list[str]],
    other_missing_rows: list[list[str]],
    extra_rows: list[list[str]],
    summary: list[str],
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)

    missing_headers = [
        "No.",
        "Qty",
        "立创型号",
        "Comment",
        "Designator",
        "Footprint",
        "Category",
        "Name",
    ]
    extra_headers = ["立创型号", "Order Files", "Qty", "Brand", "MPN", "Footprint", "Name"]
    passive_missing_table = _make_table(missing_headers, passive_missing_rows)
    other_missing_table = _make_table(missing_headers, other_missing_rows)
    extra_table = _make_table(extra_headers, extra_rows)

    report = "\n".join(
        [
            *summary,
            "",
            "可能漏买的阻容感物料",
            str(passive_missing_table),
            "",
            "可能漏买的其他物料",
            str(other_missing_table),
            "",
            "订单里有但 BOM 里没有的物料",
            str(extra_table),
            "",
        ]
    )

    print(report)
    (output_dir / "report.txt").write_text(report, encoding="utf-8")
    _write_csv(output_dir / "possible_missing_bom_items.csv", missing_headers, missing_rows)
    _write_csv(
        output_dir / "possible_missing_passives.csv",
        missing_headers,
        passive_missing_rows,
    )
    _write_csv(
        output_dir / "possible_missing_others.csv",
        missing_headers,
        other_missing_rows,
    )
    _write_csv(output_dir / "order_items_not_in_bom.csv", extra_headers, extra_rows)


@FUNCTION.regist(module_name="check_lichuang_bom")
def main(args: argparse.Namespace):
    """Compare BOM LCSC part numbers with order detail part numbers."""
    bom_paths = [Path(path).expanduser() for path in args.bom]
    order_paths = [Path(path).expanduser() for path in args.orders]
    output_dir = Path(args.output_dir).expanduser()

    missing_boms = [str(path) for path in bom_paths if not path.exists()]
    if missing_boms:
        raise FileNotFoundError(f"BOM 文件不存在: {', '.join(missing_boms)}")
    missing_orders = [str(path) for path in order_paths if not path.exists()]
    if missing_orders:
        raise FileNotFoundError(f"订单文件不存在: {', '.join(missing_orders)}")

    bom_items = []
    for path in bom_paths:
        bom_items.extend(_read_bom(path))
    order_items = []
    for path in order_paths:
        order_items.extend(_read_order_items(path))

    bom_codes = {item.code for item in bom_items if item.code}
    order_by_code = defaultdict(list)
    for item in order_items:
        order_by_code[item.code].append(item)
    order_codes = set(order_by_code)

    missing_bom_items = [
        item
        for item in bom_items
        if item.code and item.code not in order_codes
    ]
    merged_missing_bom_items = _merge_bom_items(missing_bom_items)
    passive_missing_items = [
        item for item in merged_missing_bom_items if _is_passive_bom_item(item)
    ]
    other_missing_items = [
        item for item in merged_missing_bom_items if not _is_passive_bom_item(item)
    ]
    extra_order_codes = sorted(order_codes - bom_codes)

    def missing_item_rows(items: list[BomItem]) -> list[list[str]]:
        return [
            [
                item.no,
                item.quantity,
                item.code,
                item.comment,
                item.designator,
                item.footprint,
                item.category,
                item.name,
            ]
            for item in items
        ]

    missing_rows = missing_item_rows(merged_missing_bom_items)
    passive_missing_rows = missing_item_rows(passive_missing_items)
    other_missing_rows = missing_item_rows(other_missing_items)

    extra_rows = []
    for code in extra_order_codes:
        items = order_by_code[code]
        sources = ", ".join(sorted({item.source for item in items}))
        quantities = ", ".join(dict.fromkeys(item.quantity for item in items if item.quantity))
        brands = ", ".join(dict.fromkeys(item.brand for item in items if item.brand))
        mpns = ", ".join(
            dict.fromkeys(item.manufacturer_part for item in items if item.manufacturer_part)
        )
        footprints = ", ".join(
            dict.fromkeys(item.footprint for item in items if item.footprint)
        )
        names = " / ".join(dict.fromkeys(item.name for item in items if item.name))
        extra_rows.append([code, sources, quantities, brands, mpns, footprints, names])

    no_code_count = sum(1 for item in bom_items if not item.code)
    matched_count = sum(1 for item in bom_items if item.code and item.code in order_codes)
    summary = [
        "Check Lichuang BOM",
        f"BOMs: {len(bom_paths)} 个",
        f"Orders: {len(order_paths)} 个",
        f"Output: {output_dir}",
        f"BOM 行数: {len(bom_items)}，有立创料号: {len(bom_codes)}，无立创料号: {no_code_count}",
        f"订单唯一立创料号: {len(order_codes)}，已匹配 BOM 行: {matched_count}",
        f"可能漏买: {len(missing_rows)}，其中阻容感: {len(passive_missing_rows)}，其他: {len(other_missing_rows)}",
        f"去重前缺料行数: {len(missing_bom_items)}",
        f"订单多余: {len(extra_rows)}",
    ]

    _print_and_save_report(
        output_dir,
        missing_rows,
        passive_missing_rows,
        other_missing_rows,
        extra_rows,
        summary,
    )
    print(f"✅ 报告已保存到: {output_dir}")


@ARGS.regist(module_name="check_lichuang_bom")
def parse_args():
    """Define command line arguments for check_lichuang_bom."""
    parser = argparse.ArgumentParser(
        description="检查 BOM 里的立创料号是否出现在一个或多个立创订单详情中",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用示例:
  gtools check_lichuang_bom --bom board1.csv board2.csv --orders order1.xls order2.xls
  gtools check_lichuang_bom --bom board.csv --orders order.xls --output-dir output/my_check
        """.strip(),
    )

    parser.add_argument(
        "--bom",
        nargs="+",
        required=True,
        help="一个或多个 BOM 文件路径，支持 UTF-16/UTF-8/GB18030 的 CSV/TSV",
    )

    parser.add_argument(
        "--orders",
        nargs="+",
        required=True,
        help="一个或多个立创商城订单详情 Excel 文件路径，支持 .xls/.xlsx",
    )

    parser.add_argument(
        "--output-dir",
        default=str(Path.cwd() / "output" / "check_lichuang_bom"),
        help="报告输出目录 (默认: 当前目录/output/check_lichuang_bom)",
    )

    return parser
