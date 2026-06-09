"""Excel 报告生成器：格式化输出采购建议报告。"""

from pathlib import Path
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import PatternFill, Font, Alignment, Border, Side
from openpyxl.utils import get_column_letter

from engine.detector import STATUS_NO_INVENTORY, STATUS_SHORTAGE, STATUS_SURPLUS

# 颜色定义
FILL_RED = PatternFill(start_color="FFCCCC", end_color="FFCCCC", fill_type="solid")
FILL_ORANGE = PatternFill(start_color="FFE0B2", end_color="FFE0B2", fill_type="solid")
FILL_YELLOW = PatternFill(start_color="FFF9C4", end_color="FFF9C4", fill_type="solid")
FILL_HEADER = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
FONT_HEADER = Font(bold=True, color="FFFFFF", size=11)
THIN_BORDER = Border(
    left=Side(style="thin"),
    right=Side(style="thin"),
    top=Side(style="thin"),
    bottom=Side(style="thin"),
)

STATUS_FILL_MAP = {
    STATUS_NO_INVENTORY: FILL_RED,
    STATUS_SHORTAGE: FILL_ORANGE,
    STATUS_SURPLUS: FILL_YELLOW,
}

REPORT_COLUMNS = [
    "物料编码", "物料名称", "封装",
    "总需求", "当前库存", "在途库存", "安全库存",
    "损耗后需求", "净采购数量", "状态",
]

REPORT_COL_KEYS = [
    "material_code", "material_name", "package",
    "total_demand", "current_stock", "in_transit", "safety_stock",
    "loss_adjusted_demand", "net_demand", "status",
]


def write_report(df: pd.DataFrame, output_path: str) -> str:
    """将计算结果写入带样式的 Excel 文件。

    Args:
        df: 带计算结果和 status 列的 DataFrame
        output_path: 输出 .xlsx 文件路径

    Returns:
        输出文件的绝对路径
    """
    wb = Workbook()
    ws = wb.active
    ws.title = "采购建议"

    # 写表头
    for col_idx, col_name in enumerate(REPORT_COLUMNS, 1):
        cell = ws.cell(row=1, column=col_idx, value=col_name)
        cell.fill = FILL_HEADER
        cell.font = FONT_HEADER
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = THIN_BORDER

    # 写数据行
    for row_idx, (_, row) in enumerate(df.iterrows()):
        excel_row = row_idx + 2
        status = row.get("status", "")

        # 确定该行背景色
        row_fill = STATUS_FILL_MAP.get(status)

        for col_idx, key in enumerate(REPORT_COL_KEYS):
            value = row.get(key, "")
            # 数值格式处理
            if pd.isna(value):
                value = ""
            elif isinstance(value, float):
                value = round(value, 2)

            cell = ws.cell(row=excel_row, column=col_idx + 1, value=value)
            cell.border = THIN_BORDER
            cell.alignment = Alignment(horizontal="center", vertical="center")

            if row_fill:
                cell.fill = row_fill

    # 冻结首行
    ws.freeze_panes = "A2"

    # 自动列宽
    for col_idx in range(1, len(REPORT_COLUMNS) + 1):
        max_length = 0
        col_letter = get_column_letter(col_idx)
        for cell in ws[col_letter]:
            if cell.value:
                # 中文字符宽度约为英文的 2 倍
                char_len = sum(2 if ord(c) > 127 else 1 for c in str(cell.value))
                max_length = max(max_length, char_len)
        ws.column_dimensions[col_letter].width = min(max_length + 4, 30)

    # 添加汇总 sheet
    ws2 = wb.create_sheet("汇总统计")
    summary_data = [
        ["指标", "数量"],
        ["需采购物料数", int((df["net_demand"] > 0).sum())],
        ["无库存信息", int((df["status"] == STATUS_NO_INVENTORY).sum())],
        ["库存不足", int((df["status"] == STATUS_SHORTAGE).sum())],
        ["超量预警", int((df["status"] == STATUS_SURPLUS).sum())],
        ["总物料数", len(df)],
    ]
    for r, (label, val) in enumerate(summary_data, 1):
        ws2.cell(row=r, column=1, value=label).font = Font(bold=(r == 1))
        ws2.cell(row=r, column=2, value=val)
        if r == 1:
            ws2.cell(row=r, column=1).fill = FILL_HEADER
            ws2.cell(row=r, column=1).font = FONT_HEADER
            ws2.cell(row=r, column=2).fill = FILL_HEADER
            ws2.cell(row=r, column=2).font = FONT_HEADER

    ws2.column_dimensions["A"].width = 18
    ws2.column_dimensions["B"].width = 12

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    wb.save(output_path)

    return str(Path(output_path).absolute())
