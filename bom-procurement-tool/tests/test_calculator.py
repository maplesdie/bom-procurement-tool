"""calculator 模块单元测试。"""

import pandas as pd
import pytest
from engine.calculator import aggregate_demand, fill_safety_stock, compute_net_demand


class TestAggregateDemand:
    def test_sums_quantity_by_code(self):
        """同一物料编码多条记录 -> 汇总数量。"""
        df = pd.DataFrame({
            "material_code": ["A001", "A001", "A002"],
            "material_name": ["R1", "R1", "C1"],
            "package": ["0603", "0603", "0805"],
            "quantity": ["10", "5", "20"],
        })
        result = aggregate_demand(df)
        assert len(result) == 2
        a001 = result[result["material_code"] == "A001"].iloc[0]
        assert a001["total_demand"] == 15.0

    def test_quantity_as_float(self):
        """quantity 列转换为 float，非数字按 0 处理。"""
        df = pd.DataFrame({
            "material_code": ["A001"],
            "material_name": ["R1"],
            "package": ["0603"],
            "quantity": ["abc"],
        })
        result = aggregate_demand(df)
        assert result.iloc[0]["total_demand"] == 0.0


class TestFillSafetyStock:
    def test_uses_file_value_when_present(self):
        """文件中有安全库存值时直接使用。"""
        df = pd.DataFrame({
            "material_code": ["A001"],
            "total_demand": [100.0],
            "safety_stock": [50.0],
        })
        result = fill_safety_stock(df, safety_stock_days=15)
        assert result.iloc[0]["safety_stock"] == 50.0

    def test_estimates_when_missing(self):
        """缺失时用 safety_stock_days * (total_demand / 30) 估算。"""
        df = pd.DataFrame({
            "material_code": ["A001"],
            "total_demand": [300.0],
            "safety_stock": [float("nan")],
        })
        result = fill_safety_stock(df, safety_stock_days=15)
        # 15 * (300/30) = 150
        assert result.iloc[0]["safety_stock"] == 150.0

    def test_handles_zero_demand(self):
        """总需求为 0 时安全库存也应为 0。"""
        df = pd.DataFrame({
            "material_code": ["A001"],
            "total_demand": [0.0],
            "safety_stock": [float("nan")],
        })
        result = fill_safety_stock(df, safety_stock_days=15)
        assert result.iloc[0]["safety_stock"] == 0.0


class TestComputeNetDemand:
    def test_basic_formula(self):
        """标准公式：Max(0, 总需求 × (1+损耗率) - 当前库存 - 在途库存 + 安全库存)"""
        df = pd.DataFrame({
            "material_code": ["A001"],
            "total_demand": [100.0],
            "current_stock": [50.0],
            "in_transit": [10.0],
            "safety_stock": [20.0],
        })
        result = compute_net_demand(df, attrition_rate=5.0)
        # wastage_adjusted = 100 * 1.05 = 105
        # net = max(0, 105 - 50 - 10 + 20) = 65
        assert result.iloc[0]["loss_adjusted_demand"] == 105.0
        assert result.iloc[0]["net_demand"] == 65.0

    def test_floor_at_zero(self):
        """净需求不应为负数。"""
        df = pd.DataFrame({
            "material_code": ["A001"],
            "total_demand": [10.0],
            "current_stock": [100.0],
            "in_transit": [50.0],
            "safety_stock": [10.0],
        })
        result = compute_net_demand(df, attrition_rate=0)
        # net = max(0, 10 - 100 - 50 + 10) = max(0, -130) = 0
        assert result.iloc[0]["net_demand"] == 0.0

    def test_handles_nan_inventory(self):
        """库存值为 NaN 时按 0 计算。"""
        df = pd.DataFrame({
            "material_code": ["A001"],
            "total_demand": [100.0],
            "current_stock": [float("nan")],
            "in_transit": [float("nan")],
            "safety_stock": [20.0],
        })
        result = compute_net_demand(df, attrition_rate=0)
        # max(0, 100 - 0 - 0 + 20) = 120
        assert result.iloc[0]["net_demand"] == 120.0
