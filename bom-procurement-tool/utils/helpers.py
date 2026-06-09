"""通用工具函数：编码检测、文件类型判断、日志配置。"""

import csv
import logging
from pathlib import Path

logger = logging.getLogger("bom_tool")


def detect_encoding(file_path: str) -> str:
    """依次尝试常见编码，返回文件可成功读取的编码名称。

    Args:
        file_path: CSV 文件路径

    Returns:
        编码名称（如 'utf-8', 'gbk', 'gb2312'）

    Raises:
        ValueError: 所有编码尝试均失败
    """
    encodings = ["utf-8", "gbk", "gb2312", "utf-8-sig", "latin-1"]
    for enc in encodings:
        try:
            with open(file_path, "r", encoding=enc) as f:
                f.read()
            return enc
        except (UnicodeDecodeError, UnicodeError):
            continue
    raise ValueError(f"Cannot detect encoding for {file_path}")


def get_file_type(file_path: str) -> str:
    """根据扩展名判断文件类型。

    Returns: 'excel' | 'csv' | 'pdf' | 'unknown'
    """
    ext = Path(file_path).suffix.lower()
    if ext in (".xlsx", ".xls"):
        return "excel"
    elif ext == ".csv":
        return "csv"
    elif ext == ".pdf":
        return "pdf"
    else:
        return "unknown"


def sanitize_code(code) -> str:
    """标准化物料编码：去首尾空格，转大写字符串。"""
    if code is None:
        return ""
    return str(code).strip().upper()
