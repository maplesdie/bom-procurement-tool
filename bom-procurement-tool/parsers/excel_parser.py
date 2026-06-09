"""Excel / CSV 文件解析器。"""

import pandas as pd
from pathlib import Path
from utils.helpers import detect_encoding, get_file_type

# 标准输出列名
STD_COLS = ["material_code", "material_name", "package", "quantity"]


def _find_header_row_excel(file_path: str, sheet_name=0) -> tuple[pd.DataFrame, int]:
    """读取 Excel 原始数据，扫描前 5 行找到最可能是表头的行。

    策略：取非空单元格最多的行作为表头行。

    Returns:
        (raw_df, header_row_index)
    """
    raw = pd.read_excel(file_path, sheet_name=sheet_name, header=None, dtype=str)
    best_row = 0
    best_count = 0
    for i in range(min(5, len(raw))):
        non_null = raw.iloc[i].notna().sum()
        if non_null > best_count:
            best_count = non_null
            best_row = i
    return raw, best_row


def parse_excel(file_path: str, sheet_name=0) -> pd.DataFrame:
    """解析单个 Excel/CSV 文件，返回标准化 DataFrame。

    处理流程：
    1. CSV 文件 -> 检测编码 -> 直接读取
    2. Excel 文件 -> 扫描表头行 -> 以该行为列名重新读取
    3. 统一列名为字符串，去除合并单元格残留

    Returns:
        列为原始列名的 DataFrame；如果文件无法解析返回空 DataFrame
    """
    ftype = get_file_type(file_path)

    if ftype == "csv":
        enc = detect_encoding(file_path)
        df = pd.read_csv(file_path, encoding=enc, dtype=str)
    elif ftype == "excel":
        _, header_row = _find_header_row_excel(file_path, sheet_name)
        df = pd.read_excel(
            file_path, sheet_name=sheet_name,
            header=header_row, dtype=str
        )
    else:
        raise ValueError(f"Unsupported file type: {ftype}")

    # 清理列名：转字符串、去空格
    df.columns = [str(c).strip() for c in df.columns]
    # 删除全空行
    df = df.dropna(how="all").reset_index(drop=True)

    return df


def parse_multiple(files: list[str], sheet_mapping: dict[str, int] | None = None) -> dict[str, pd.DataFrame]:
    """批量解析文件，返回 {文件名: DataFrame} 字典。

    解析失败的文件会记录 warning 并从结果中排除。
    """
    import logging
    logger = logging.getLogger("bom_tool")
    sheet_map = sheet_mapping or {}
    results = {}
    skipped = []

    for f in files:
        try:
            sheet = sheet_map.get(f, 0)
            df = parse_excel(f, sheet_name=sheet)
            if df.empty:
                skipped.append(f)
                logger.warning("Empty file skipped: %s", f)
            else:
                results[Path(f).name] = df
        except Exception as e:
            skipped.append(f)
            logger.warning("Failed to parse %s: %s", f, e)

    if skipped:
        logger.info("Skipped %d file(s): %s", len(skipped), skipped)

    return results
