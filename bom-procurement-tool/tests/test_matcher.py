"""matcher 模块单元测试。"""

import pandas as pd
import pytest
from engine.matcher import standardize_bom_columns, match_inventory


class TestStandardizeBomColumns:
    def test_renames_mapped_columns(self):
        """标准映射：将原始列名重命名为标准列名。"""
        df = pd.DataFrame({
            "Part No": ["A001", "A002"],
            "Description": ["电阻", "电容"],
            "PKG": ["0603", "0805"],
            "QTY": ["100", "200"],
            "Extra": ["x", "y"],
        })
        mapping = {
            "material_code": "Part No",
            "material_name": "Description",
            "package": "PKG",
            "quantity": "QTY",
        }
        result = standardize_bom_columns(df, mapping)
        expected_cols = ["material_code", "material_name", "package", "quantity"]
        for col in expected_cols:
            assert col in result.columns
        # Extra 列不应出现在结果中
        assert "Extra" not in result.columns

    def test_handles_missing_mapped_column(self):
        """映射的列不存在时，用空字符串填充。"""
        df = pd.DataFrame({"Part No": ["A001"]})
        mapping = {
            "material_code": "Part No",
            "material_name": "NonExistent",
            "package": "NonExistent",
            "quantity": "NonExistent",
        }
        result = standardize_bom_columns(df, mapping)
        assert result.loc[0, "material_code"] == "A001"
        assert result.loc[0, "material_name"] == ""


class TestMatchInventory:
    def test_left_join_preserves_all_bom_rows(self):
        """BOM 行全部保留，库存匹配不上的用 NaN 填充。"""
        bom_df = pd.DataFrame({
            "material_code": ["A001", "A002", "A003"],
            "material_name": ["R1", "C1", "IC1"],
            "package": ["0603", "0805", "SOP8"],
            "quantity": ["10", "20", "30"],
        })
        inv_df = pd.DataFrame({
            "material_code": ["A001", "A002"],
            "material_name": ["R1", "C1"],
            "current_stock": ["500", "200"],
            "in_transit": ["50", "0"],
            "safety_stock": ["100", "50"],
        })
        result = match_inventory(bom_df, inv_df)
        # 3 BOM rows preserved
        assert len(result) == 3
        # A003 没有匹配库存 -> stock columns 为 NaN
        row_a003 = result[result["material_code"] == "A003"].iloc[0]
        assert pd.isna(row_a003["current_stock"])

    def test_encoding_normalization(self):
        """物料编码去空格 + 大写后匹配。"""
        bom_df = pd.DataFrame({
            "material_code": [" a001 ", "A002"],
            "material_name": ["R1", "C1"],
            "package": ["0603", "0805"],
            "quantity": ["10", "20"],
        })
        inv_df = pd.DataFrame({
            "material_code": ["A001"],
            "material_name": ["R1"],
            "current_stock": ["500"],
            "in_transit": ["50"],
            "safety_stock": ["100"],
        })
        result = match_inventory(bom_df, inv_df)
        row = result[result["material_code"] == "A001"].iloc[0]
        assert row["current_stock"] == "500"
