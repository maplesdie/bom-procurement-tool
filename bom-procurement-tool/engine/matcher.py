"""匹配引擎：列标准化 + 物料编码匹配库存。"""

import pandas as pd
from utils.helpers import sanitize_code


def standardize_bom_columns(df: pd.DataFrame, mapping: dict[str, str]) -> pd.DataFrame:
    """将 BOM DataFrame 的列按映射字典重命名并只保留标准列。

    Args:
        df: 原始 BOM DataFrame
        mapping: {"material_code": "原始列A", "material_name": "原始列B",
                  "package": "原始列C", "quantity": "原始列D"}

    Returns:
        只包含标准列 ['material_code','material_name','package','quantity'] 的 DataFrame
    """
    std_cols = ["material_code", "material_name", "package", "quantity"]
    result = pd.DataFrame()

    for std, src in mapping.items():
        if src and src in df.columns:
            result[std] = df[src]
        else:
            result[std] = ""

    return result[std_cols]


def match_inventory(bom_df: pd.DataFrame, inventory_df: pd.DataFrame) -> pd.DataFrame:
    """按物料编码左连接库存数据。

    - 编码统一 sanitize（去空格、转大写）后再匹配
    - 保留 BOM 全部行，匹配不到的库存列为 NaN
    - 库存文件编码重复时取第一条

    Args:
        bom_df: 标准化后的 BOM DataFrame（必须有 material_code 列）
        inventory_df: 库存 DataFrame（必须有 material_code, current_stock,
                       in_transit, safety_stock 列）

    Returns:
        合并后的 DataFrame
    """
    # 拷贝并统一编码格式
    bom = bom_df.copy()
    inv = inventory_df.copy()

    bom["_code_key"] = bom["material_code"].apply(sanitize_code)
    inv["_code_key"] = inv["material_code"].apply(sanitize_code)

    # 库存去重：取第一条
    inv = inv.drop_duplicates(subset="_code_key", keep="first")

    # 左连接
    merged = bom.merge(
        inv[["_code_key", "material_name", "current_stock",
             "in_transit", "safety_stock"]],
        on="_code_key",
        how="left",
        suffixes=("", "_inv"),
    )

    # 名称补全：如果 BOM 没有名称，用库存文件的
    if "material_name_inv" in merged.columns:
        merged["material_name"] = merged["material_name"].fillna(
            merged.pop("material_name_inv")
        )

    # 清理临时列
    merged = merged.drop(columns=["_code_key"])

    # 统一输出中的物料编码格式
    merged["material_code"] = merged["material_code"].apply(sanitize_code)

    return merged
