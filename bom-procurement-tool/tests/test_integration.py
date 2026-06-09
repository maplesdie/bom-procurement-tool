"""端到端集成测试：使用样本数据走完整管线。"""

import sys
from pathlib import Path
import pytest
import pandas as pd

# 确保项目根在 path
sys.path.insert(0, str(Path(__file__).parent.parent))

from parsers.excel_parser import parse_excel
from engine.matcher import standardize_bom_columns, match_inventory
from engine.calculator import aggregate_demand, fill_safety_stock, compute_net_demand
from engine.detector import detect_anomalies, STATUS_NORMAL, STATUS_SHORTAGE, STATUS_NO_INVENTORY
from report.writer import write_report


SAMPLE_DIR = Path(__file__).parent.parent / "sample_data"


def _standardize_inventory(inv_df: pd.DataFrame) -> pd.DataFrame:
    """将中文列名的库存 DataFrame 转换为 match_inventory 所需的标准列名。"""
    mapping = {
        "material_code": "物料编码",
        "material_name": "物料名称",
        "current_stock": "现有库存",
        "in_transit": "在途库存",
        "safety_stock": "安全库存",
    }
    result = pd.DataFrame()
    for std, src in mapping.items():
        if src and src in inv_df.columns:
            result[std] = inv_df[src]
        else:
            result[std] = ""
    return result


def test_full_pipeline_merged():
    """合并模式：两个 BOM + 一个库存文件 → 完整输出。"""
    # 1. 解析 BOM
    bom1 = parse_excel(str(SAMPLE_DIR / "bom_sample1.xlsx"))
    bom2 = parse_excel(str(SAMPLE_DIR / "bom_sample2.csv"))
    assert not bom1.empty
    assert not bom2.empty

    # 2. 标准化列
    mapping1 = {
        "material_code": "Part Number",
        "material_name": "Description",
        "package": "Package",
        "quantity": "Qty",
    }
    mapping2 = {
        "material_code": "料号",
        "material_name": "品名",
        "package": "封装",
        "quantity": "用量",
    }
    s1 = standardize_bom_columns(bom1, mapping1)
    s2 = standardize_bom_columns(bom2, mapping2)
    combined = pd.concat([s1, s2], ignore_index=True)

    # 3. 解析库存并标准化列名
    inv_raw = parse_excel(str(SAMPLE_DIR / "inventory_sample.xlsx"))
    assert not inv_raw.empty
    inv = _standardize_inventory(inv_raw)

    # 4. 匹配
    merged = match_inventory(combined, inv)
    assert len(merged) == len(s1) + len(s2)  # BOM 行全部保留

    # 5. 汇总
    agg = aggregate_demand(merged)
    assert len(agg) > 0

    # 6. 安全库存补全
    filled = fill_safety_stock(agg, safety_stock_days=15)

    # 7. 净需求计算
    computed = compute_net_demand(filled, attrition_rate=5.0)
    assert "net_demand" in computed.columns
    assert "loss_adjusted_demand" in computed.columns

    # 8. 异常检测
    result = detect_anomalies(computed)
    assert "status" in result.columns

    # 9. 验证特定物料
    # RES-0603-100R: total=1000, loss=1050, stock=800, transit=200, safety=500
    # net = max(0, 1050-800-200+500) = max(0, 550) = 550
    res_row = result[result["material_code"] == "RES-0603-100R"].iloc[0]
    assert res_row["loss_adjusted_demand"] == pytest.approx(1050.0, rel=0.01)
    assert res_row["net_demand"] == pytest.approx(550.0, rel=0.01)

    # IC-STM32F103: not in inventory -> compute_net_demand fills NaN→0
    # detect_anomalies then flags as shortage (stock=0, net_demand>0)
    ic_rows = result[result["material_code"] == "IC-STM32F103"]
    if len(ic_rows) > 0:
        ic = ic_rows.iloc[0]
        assert ic["status"] in (STATUS_NO_INVENTORY, STATUS_SHORTAGE)

    # 10. 生成报告
    out_path = str(Path("outputs") / "test_integration_report.xlsx")
    report = write_report(result, out_path)
    assert Path(report).exists()
    print(f"Report written to: {report}")

    # 11. 验证输出
    assert len(result) >= 5  # 至少汇总出 5 种物料


def test_full_pipeline_separate():
    """分别模式：每个 BOM 独立处理。"""
    bom1 = parse_excel(str(SAMPLE_DIR / "bom_sample1.xlsx"))
    inv_raw = parse_excel(str(SAMPLE_DIR / "inventory_sample.xlsx"))
    inv = _standardize_inventory(inv_raw)

    mapping = {
        "material_code": "Part Number",
        "material_name": "Description",
        "package": "Package",
        "quantity": "Qty",
    }
    std = standardize_bom_columns(bom1, mapping)

    merged = match_inventory(std, inv)
    agg = aggregate_demand(merged)
    filled = fill_safety_stock(agg, safety_stock_days=15)
    computed = compute_net_demand(filled, attrition_rate=5.0)
    result = detect_anomalies(computed)

    assert len(result) == 5  # 5 种物料
    out_path = str(Path("outputs") / "test_separate_report.xlsx")
    report = write_report(result, out_path)
    assert Path(report).exists()
