"""计算引擎：需求汇总、安全库存补全、净需求计算。"""

import pandas as pd


def aggregate_demand(bom_df: pd.DataFrame) -> pd.DataFrame:
    """按 material_code 汇总需求。

    - 取第一条的 material_name 和 package
    - quantity 列转为 float 后求和（非数字按 0）
    - 保留原始库存相关列（如果有）

    Returns:
        聚合后的 DataFrame，包含列: material_code, material_name, package, total_demand
    """
    df = bom_df.copy()
    df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce").fillna(0)

    agg_spec = {
        "material_name": ("material_name", "first"),
        "package": ("package", "first"),
        "total_demand": ("quantity", "sum"),
    }
    # 保留库存相关列（如果存在），取每个物料的第一条非空值
    for inv_col in ["current_stock", "in_transit", "safety_stock"]:
        if inv_col in df.columns:
            agg_spec[inv_col] = (inv_col, "first")

    agg_result = df.groupby("material_code", as_index=False).agg(**agg_spec)

    return agg_result


def fill_safety_stock(df: pd.DataFrame, safety_stock_days: float = 15) -> pd.DataFrame:
    """安全库存补全。

    - 文件中有值 → 保留
    - 缺失 → safety_stock_days × (total_demand / 30)
    - total_demand 为 0 时估算值为 0

    Args:
        df: 含 safety_stock, total_demand 列的 DataFrame
        safety_stock_days: 安全库存天数（默认 15）

    Returns:
        补全后的 DataFrame
    """
    result = df.copy()

    if "safety_stock" not in result.columns:
        result["safety_stock"] = float("nan")

    # 转为数值，非数字变 NaN
    result["safety_stock"] = pd.to_numeric(result["safety_stock"], errors="coerce")
    result["total_demand"] = pd.to_numeric(result["total_demand"], errors="coerce").fillna(0)

    missing = result["safety_stock"].isna()
    result.loc[missing, "safety_stock"] = (
        result.loc[missing, "total_demand"] / 30.0 * safety_stock_days
    ).round(2)

    return result


def compute_net_demand(df: pd.DataFrame, attrition_rate: float = 5.0) -> pd.DataFrame:
    """计算净采购需求。

    公式：
        loss_adjusted_demand = total_demand × (1 + attrition_rate / 100)
        net_demand = Max(0, loss_adjusted_demand - current_stock - in_transit + safety_stock)

    所有库存列（current_stock, in_transit, safety_stock）NaN 按 0 处理。

    Args:
        df: 含 total_demand, current_stock, in_transit, safety_stock 的 DataFrame
        attrition_rate: 损耗率百分比（默认 5.0）

    Returns:
        增加 loss_adjusted_demand 和 net_demand 列的 DataFrame
    """
    result = df.copy()

    # 确保数值类型，NaN → 0
    for col in ["total_demand", "current_stock", "in_transit", "safety_stock"]:
        if col in result.columns:
            result[col] = pd.to_numeric(result[col], errors="coerce").fillna(0)
        else:
            result[col] = 0

    # 损耗后需求
    result["loss_adjusted_demand"] = (
        result["total_demand"] * (1 + attrition_rate / 100.0)
    ).round(2)

    # 净需求 = Max(0, 损耗后需求 - 当前库存 - 在途库存 + 安全库存)
    result["net_demand"] = (
        result["loss_adjusted_demand"]
        - result["current_stock"]
        - result["in_transit"]
        + result["safety_stock"]
    )
    result["net_demand"] = result["net_demand"].clip(lower=0).round(2)

    return result
