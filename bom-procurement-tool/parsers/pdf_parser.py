"""PDF 文件解析器：文字型 PDF 用 pdfplumber，扫描型用 PaddleOCR 回退。"""

import logging
from pathlib import Path
import pandas as pd

logger = logging.getLogger("bom_tool")


def _extract_with_pdfplumber(file_path: str) -> pd.DataFrame | None:
    """使用 pdfplumber 提取 PDF 中最大的表格。

    Returns:
        DataFrame（取页数最多的表格），如果提取失败返回 None
    """
    import pdfplumber

    all_tables = []
    with pdfplumber.open(file_path) as pdf:
        for i, page in enumerate(pdf.pages):
            tables = page.extract_tables()
            for t in tables:
                if t and len(t) > 1:
                    all_tables.append((i, t))

    if not all_tables:
        return None

    # 取行数最多的表格
    best = max(all_tables, key=lambda x: len(x[1]))
    rows = best[1]
    # 第一行作为列名
    df = pd.DataFrame(rows[1:], columns=rows[0], dtype=str)
    df.columns = [str(c).strip() if c else f"col_{j}" for j, c in enumerate(df.columns)]
    return df


def _extract_with_ocr(file_path: str) -> pd.DataFrame | None:
    """使用 PaddleOCR 对扫描型 PDF 进行 OCR 识别。

    注意：PaddleOCR 首次运行会下载模型（约 200MB）。

    Returns:
        DataFrame，将 OCR 识别的文本按行整理。提取失败返回 None。
    """
    try:
        from paddleocr import PaddleOCR
        import fitz  # PyMuPDF，用于将 PDF 页面转为图片

        ocr = PaddleOCR(lang="ch", show_log=False)
        doc = fitz.open(file_path)
        all_lines = []

        for page in doc:
            pix = page.get_pixmap(dpi=200)
            img_array = pix.samples

            # PaddleOCR 需要 numpy array (H, W, C) 格式
            import numpy as np
            img = np.frombuffer(img_array, dtype=np.uint8).reshape(
                pix.height, pix.width, pix.n
            )

            result = ocr.ocr(img)
            if not result or not result[0]:
                continue
            for line_info in result[0]:
                text = line_info[1][0]
                all_lines.append(text)

        doc.close()

        if not all_lines:
            return None

        # 简单策略：每行一个单元格，构造单列 DataFrame
        lines = [l.split("\t") if "\t" in l else [l] for l in all_lines]
        max_cols = max(len(row) for row in lines)
        # 填充到相同列数
        padded = [row + [""] * (max_cols - len(row)) for row in lines]
        df = pd.DataFrame(padded[1:], columns=padded[0] if padded else None, dtype=str)
        return df

    except ImportError:
        logger.warning("PaddleOCR or PyMuPDF not installed; OCR fallback disabled")
        return None


def parse_pdf(file_path: str) -> pd.DataFrame:
    """解析单个 PDF 文件。

    策略：
    1. 先用 pdfplumber 提取文字表格
    2. 如果提取的表格为空或只有空数据，回退到 OCR
    3. 都失败则返回空 DataFrame 并记录 warning

    Returns:
        解析后的 DataFrame
    """
    df = _extract_with_pdfplumber(file_path)

    if df is None or df.empty:
        logger.info("pdfplumber returned empty, falling back to OCR for: %s", file_path)
        df = _extract_with_ocr(file_path)

    if df is None or df.empty:
        logger.warning("Failed to extract any data from PDF: %s", file_path)
        return pd.DataFrame()

    return df.dropna(how="all").reset_index(drop=True)
