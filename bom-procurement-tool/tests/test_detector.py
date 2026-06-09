"""detector 模块单元测试。"""

import pandas as pd
import pytest
from engine.detector import detect_anomalies, STATUS_NO_INVENTORY, STATUS_SHORTAGE, STATUS_SURPLUS, STATUS_NORMAL


class TestDetectAnomalies:
    def test_missing_inventory_info(self):
        """库存文件中找不到 -> 无库存信息。"""
        df = pd.DataFrame({
            "material_code": ["A001"],
            "total_demand": [100],
            "current_stock": [float("nan")],
            "in_transit": [0],
            "safety_stock": [20],
            "net_demand": [120],
        })
        result = detect_anomalies(df)
        assert result.iloc[0]["status"] == STATUS_NO_INVENTORY

    def test_shortage(self):
        """净需求 > 0 且当前库存 = 0 -> 库存不足。"""
        df = pd.DataFrame({
            "material_code": ["B001"],
            "total_demand": [100],
            "current_stock": [0],
            "in_transit": [0],
            "safety_stock": [0],
            "net_demand": [100],
        })
        result = detect_anomalies(df)
        assert result.iloc[0]["status"] == STATUS_SHORTAGE

    def test_surplus_warning(self):
        """净需求 < 0 且 |净需求| > 总需求 * 0.5 -> 超量预警。"""
        df = pd.DataFrame({
            "material_code": ["C001"],
            "total_demand": [100],
            "current_stock": [500],
            "in_transit": [0],
            "safety_stock": [10],
            "net_demand": [-200],  # | -200 | > 100 * 0.5 => surplus
        })
        result = detect_anomalies(df)
        assert result.iloc[0]["status"] == STATUS_SURPLUS

    def test_normal(self):
        """库存充足且无异常 -> 正常。"""
        df = pd.DataFrame({
            "material_code": ["D001"],
            "total_demand": [100],
            "current_stock": [500],
            "in_transit": [0],
            "safety_stock": [10],
            "net_demand": [0],
        })
        result = detect_anomalies(df)
        assert result.iloc[0]["status"] == STATUS_NORMAL

    def test_surplus_not_triggered_when_small(self):
        """|净需求| <= 总需求 * 0.5 不触发超量预警。"""
        df = pd.DataFrame({
            "material_code": ["E001"],
            "total_demand": [100],
            "current_stock": [120],
            "in_transit": [0],
            "safety_stock": [0],
            "net_demand": [-20],  # | -20 | = 20 <= 100 * 0.5 => normal
        })
        result = detect_anomalies(df)
        # net_demand < 0 => raw_net was negative before clip
        # But | -20 | <= 50 => not surplus; and current_stock=120>0 => not shortage
        # And there's inventory info => not no_inventory
        assert result.iloc[0]["status"] == STATUS_NORMAL
