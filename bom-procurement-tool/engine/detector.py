"""异常检测：按规则标记每行物料状态。"""

import pandas as pd

STATUS_NO_INVENTORY = "无库存信息"
STATUS_SHORTAGE = "库存不足"
STATUS_SURPLUS = "超量预警"
STATUS_NORMAL = "正常"


def detect_anomalies(df: pd.DataFrame) -> pd.DataFrame:
    """检测每行物料的异常状态。

    规则（优先级从高到低）：
    1. 库存信息缺失（current_stock 为 NaN）→ 无库存信息
    2. 净需求 > 0 且 当前库存 = 0   → 库存不足
    3. 净需求 < 0 且 |净需求| > 总需求 × 0.5 → 超量预警
    4. 其他                          → 正常

    Args:
        df: 含 material_code, total_demand, current_stock, net_demand 的 DataFrame

    Returns:
        增加 status 列的 DataFrame
    """
    result = df.copy()

    # 确保数值类型
    for col in ["current_stock", "total_demand", "net_demand"]:
        if col in result.columns:
            result[col] = pd.to_numeric(result[col], errors="coerce")
        else:
            result[col] = 0

    # 默认正常
    statuses = pd.Series(STATUS_NORMAL, index=result.index, dtype=str)

    # 规则 1: 库存信息缺失
    no_inv = result["current_stock"].isna()
    statuses[no_inv] = STATUS_NO_INVENTORY

    # 规则 2: 库存不足（净需求 > 0 且 当前库存 = 0）
    # 注意：规则 1 优先级更高，所以先过滤规则 1 之外的行
    mask2 = (~no_inv) & (result["net_demand"] > 0) & (result["current_stock"] == 0)
    statuses[mask2] = STATUS_SHORTAGE

    # 规则 3: 超量预警（净需求为负且绝对值 > 总需求 × 0.5）
    # 规则 1 优先级更高
    surplus_threshold = result["total_demand"] * 0.5
    mask3 = (
        (~no_inv)
        & (result["net_demand"] < 0)
        & (result["net_demand"].abs() > surplus_threshold)
    )
    statuses[mask3] = STATUS_SURPLUS

    result["status"] = statuses
    return result
