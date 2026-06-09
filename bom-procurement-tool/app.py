"""BOM 采购需求自动化工具 —— Gradio 主应用入口。

布局：单页纵向流
  1. 文件上传区（BOM 文件 + 库存文件）
  2. 列映射区（每个 BOM 文件一行下拉选择器）
  3. 参数配置 + 计算按钮
  4. 结果展示（统计卡片 + DataFrame + 下载）
  5. 文件夹监控区
"""

from __future__ import annotations

import logging
import os
import tempfile
from datetime import datetime
from pathlib import Path

import gradio as gr
import pandas as pd

from parsers.excel_parser import parse_excel, parse_multiple
from parsers.pdf_parser import parse_pdf
from utils.helpers import get_file_type
from engine.matcher import standardize_bom_columns, match_inventory
from engine.calculator import aggregate_demand, fill_safety_stock, compute_net_demand
from engine.detector import detect_anomalies
from report.writer import write_report
from monitor.watcher import FolderWatcher

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("bom_tool")

# 全局变量
_watcher: FolderWatcher | None = None
_current_bom_data: dict[str, pd.DataFrame] = {}
_current_inventory_df: pd.DataFrame | None = None
_current_result_df: pd.DataFrame | None = None


# ============== 辅助函数 ==============

def _parse_bom_file(file_obj) -> pd.DataFrame | None:
    """根据文件类型分发到对应的解析器。

    Gradio 上传文件可能是临时文件路径或 file-like 对象。
    """
    if file_obj is None:
        return None

    # Gradio FileData 对象
    if hasattr(file_obj, "name"):
        file_path = file_obj.name
    else:
        file_path = str(file_obj)

    ftype = get_file_type(file_path)

    try:
        if ftype in ("excel", "csv"):
            return parse_excel(file_path)
        elif ftype == "pdf":
            return parse_pdf(file_path)
        else:
            logger.warning("Unsupported file: %s", file_path)
            return None
    except Exception as e:
        logger.error("Parse error for %s: %s", file_path, e)
        return None


# ============== 事件处理 ==============

def on_bom_upload(files: list) -> tuple:
    """BOM 文件上传事件：解析所有文件并更新映射 UI。

    Returns:
        (状态信息, 映射组件更新)
    """
    if not files:
        return "未选择文件", *([gr.update(choices=[], visible=True)] * 4)

    global _current_bom_data
    _current_bom_data = {}
    parsed_count = 0
    failed = []

    for f in files:
        df = _parse_bom_file(f)
        if df is not None and not df.empty:
            name = Path(f.name if hasattr(f, "name") else str(f)).name
            _current_bom_data[name] = df
            parsed_count += 1
        else:
            failed.append(Path(f.name if hasattr(f, "name") else str(f)).name)

    status = f"✅ 已解析 {parsed_count} 个文件"
    if failed:
        status += f" | ⚠️ 跳过 {len(failed)} 个: {', '.join(failed)}"

    # 收集所有列名作为下拉选项
    all_columns = []
    for df in _current_bom_data.values():
        all_columns.extend(df.columns.tolist())
    all_columns = sorted(set(all_columns))

    return (
        status,
        gr.update(choices=all_columns, visible=True),
        gr.update(choices=all_columns, visible=True),
        gr.update(choices=all_columns, visible=True),
        gr.update(choices=all_columns, visible=True),
    )


def on_inventory_upload(file_obj) -> str:
    """库存文件上传事件。"""
    global _current_inventory_df

    if file_obj is None:
        return "未选择库存文件"

    try:
        file_path = file_obj.name if hasattr(file_obj, "name") else str(file_obj)
        _current_inventory_df = parse_excel(file_path)
        if _current_inventory_df.empty:
            return "⚠️ 库存文件为空"
        return f"✅ 库存文件已加载：{len(_current_inventory_df)} 条记录"
    except Exception as e:
        return f"❌ 加载失败: {e}"


def on_calculate(
    bom_files, inventory_file,
    code_col, name_col, pkg_col, qty_col,
    attrition_rate, safety_stock_days, process_mode
) -> tuple:
    """执行完整计算流程。

    Returns:
        (统计卡片HTML, 结果DataFrame, 下载文件路径)
    """
    global _current_bom_data, _current_inventory_df, _current_result_df

    # 1. 验证输入
    if not _current_bom_data:
        return _error_result("请先上传 BOM 文件")
    if _current_inventory_df is None or _current_inventory_df.empty:
        return _error_result("请先上传库存文件")
    if not code_col or not qty_col:
        return _error_result("请选择物料编码列和数量列")
    try:
        attrition_rate = float(attrition_rate)
        safety_stock_days = float(safety_stock_days)
    except (ValueError, TypeError):
        return _error_result("损耗率和安全库存天数必须为数字")
    if attrition_rate < 0 or safety_stock_days < 0:
        return _error_result("参数不能为负数")

    mapping = {
        "material_code": code_col,
        "material_name": name_col or "",
        "package": pkg_col or "",
        "quantity": qty_col,
    }

    try:
        # 2. 解析并标准化所有 BOM 文件
        all_bom_dfs = []
        for fname, raw_df in _current_bom_data.items():
            std_df = standardize_bom_columns(raw_df, mapping)
            std_df["_source_file"] = fname
            all_bom_dfs.append(std_df)

        if not all_bom_dfs:
            return _error_result("没有可处理的 BOM 数据")

        # 3. 根据处理模式决定流程
        process_mode_str = "merge" if "合并" in str(process_mode) else "separate"

        if process_mode_str == "merge":
            combined_bom = pd.concat(all_bom_dfs, ignore_index=True)
            result = _run_pipeline(
                combined_bom, _current_inventory_df,
                attrition_rate, safety_stock_days
            )
            # 生成单个报告
            report_path = _generate_report(result)
            stats = _build_stats_html(result)
            return stats, result[REPORT_DISPLAY_COLS], report_path
        else:
            # 分别处理：每个文件单独生成报告
            all_results = []
            report_paths = []
            for bom_df in all_bom_dfs:
                source = bom_df["_source_file"].iloc[0]
                result = _run_pipeline(
                    bom_df, _current_inventory_df,
                    attrition_rate, safety_stock_days
                )
                result["_source_file"] = source
                all_results.append(result)
                rp = _generate_report(result, suffix=f"_{Path(source).stem}")
                report_paths.append(rp)

            combined_result = pd.concat(all_results, ignore_index=True)
            _current_result_df = combined_result
            stats = _build_stats_html(combined_result)
            return stats, combined_result[REPORT_DISPLAY_COLS], report_paths[0]

    except Exception as e:
        logger.exception("Calculation failed")
        return _error_result(f"处理失败: {e}")


def _run_pipeline(
    bom_df: pd.DataFrame, inv_df: pd.DataFrame,
    attrition_rate: float, safety_stock_days: float
) -> pd.DataFrame:
    """内部管线：匹配 → 汇总 → 安全库存 → 计算 → 检测。"""
    merged = match_inventory(bom_df, inv_df)
    agg = aggregate_demand(merged)
    filled = fill_safety_stock(agg, safety_stock_days)
    computed = compute_net_demand(filled, attrition_rate)
    result = detect_anomalies(computed)
    global _current_result_df
    _current_result_df = result
    return result


def _generate_report(df: pd.DataFrame, suffix: str = "") -> str:
    """生成 Excel 报告并返回文件路径。"""
    out_dir = Path("outputs")
    out_dir.mkdir(exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"采购建议{suffix}_{ts}.xlsx"
    path = str(out_dir / filename)
    write_report(df, path)
    return path


REPORT_DISPLAY_COLS = [
    "material_code", "material_name", "package",
    "total_demand", "current_stock", "in_transit", "safety_stock",
    "loss_adjusted_demand", "net_demand", "status",
]


def _build_stats_html(df: pd.DataFrame) -> str:
    """生成统计卡片 HTML。"""
    total = len(df)
    need_procure = int((df["net_demand"] > 0).sum())
    no_inv = int((df["status"] == "无库存信息").sum())
    shortage = int((df["status"] == "库存不足").sum())
    surplus = int((df["status"] == "超量预警").sum())

    return f"""
    <div style="display: flex; gap: 16px; justify-content: center; flex-wrap: wrap;">
      <div style="background: #1a3a2a; border-radius: 8px; padding: 16px 24px; text-align: center;">
        <div style="font-size: 28px; font-weight: bold; color: #4caf50;">{need_procure}</div>
        <div style="font-size: 13px; color: #aaa;">需采购物料</div>
      </div>
      <div style="background: #3a2a1a; border-radius: 8px; padding: 16px 24px; text-align: center;">
        <div style="font-size: 28px; font-weight: bold; color: #ff9800;">{shortage}</div>
        <div style="font-size: 13px; color: #aaa;">⚠️ 库存不足</div>
      </div>
      <div style="background: #3a1a1a; border-radius: 8px; padding: 16px 24px; text-align: center;">
        <div style="font-size: 28px; font-weight: bold; color: #f44336;">{no_inv}</div>
        <div style="font-size: 13px; color: #aaa;">🔴 无库存信息</div>
      </div>
      <div style="background: #3a3a1a; border-radius: 8px; padding: 16px 24px; text-align: center;">
        <div style="font-size: 28px; font-weight: bold; color: #ffeb3b;">{surplus}</div>
        <div style="font-size: 13px; color: #aaa;">🟡 超量预警</div>
      </div>
      <div style="background: #1a1a3a; border-radius: 8px; padding: 16px 24px; text-align: center;">
        <div style="font-size: 28px; font-weight: bold; color: #64b5f6;">{total}</div>
        <div style="font-size: 13px; color: #aaa;">总物料数</div>
      </div>
    </div>
    """


def _error_result(message: str) -> tuple:
    """返回错误状态的统一格式。"""
    return (
        f"<div style='color:#f44336;text-align:center;padding:20px;'>{message}</div>",
        pd.DataFrame(),
        None,
    )


# ============== 文件夹监控事件 ==============

def on_start_monitor(watch_dir: str) -> str:
    """启动文件夹监控。"""
    global _watcher

    if _watcher and _watcher.is_running:
        return _watcher.status_text

    def auto_process(file_path: str):
        """监控回调：自动处理新 BOM 文件。"""
        logger.info("Auto-processing: %s", file_path)

    _watcher = FolderWatcher(watch_dir, auto_process)
    _watcher.start()
    return _watcher.status_text


def on_stop_monitor() -> str:
    """停止文件夹监控。"""
    global _watcher
    if _watcher:
        _watcher.stop()
    return "🔴 监控已停止"


def on_refresh_monitor_status() -> str:
    """刷新监控状态。"""
    global _watcher
    if _watcher:
        return _watcher.status_text
    return "🔴 监控未启动"


# ============== Gradio UI 构建 ==============

def create_ui() -> gr.Blocks:
    """构建 Gradio 界面。"""
    with gr.Blocks(title="BOM 采购需求自动计算工具", theme=gr.themes.Soft()) as app:
        gr.Markdown(
            "# 📦 BOM 采购需求自动计算工具\n"
            "上传 BOM 文件和库存文件，自动计算净采购需求并生成采购建议报告。"
        )

        # === 第一步：文件上传 ===
        gr.Markdown("## 📂 第一步：上传文件")
        with gr.Row():
            with gr.Column(scale=2):
                bom_input = gr.File(
                    label="BOM 文件（可多选）",
                    file_count="multiple",
                    file_types=[".xlsx", ".xls", ".csv", ".pdf"],
                )
                bom_status = gr.Markdown("请上传 BOM 文件")
            with gr.Column(scale=1):
                inv_input = gr.File(
                    label="库存文件",
                    file_count="single",
                    file_types=[".xlsx", ".xls", ".csv"],
                )
                inv_status = gr.Markdown("请上传库存文件")

        # === 第二步：列映射 ===
        gr.Markdown("## 🔗 第二步：列映射")
        gr.Markdown("*为所有 BOM 文件指定统一的列对应关系（如不同文件格式不同，请分批处理）*")

        with gr.Row():
            code_dd = gr.Dropdown(label="📌 物料编码列", choices=[], interactive=True, visible=True)
            name_dd = gr.Dropdown(label="📝 物料名称列（可选）", choices=[], interactive=True, visible=True)
        with gr.Row():
            pkg_dd = gr.Dropdown(label="📐 封装列（可选）", choices=[], interactive=True, visible=True)
            qty_dd = gr.Dropdown(label="🔢 数量列", choices=[], interactive=True, visible=True)

        # === 第三步：参数与计算 ===
        gr.Markdown("## ⚙️ 第三步：设置参数")
        with gr.Row():
            attrition = gr.Number(label="损耗率 (%)", value=5.0, precision=1)
            ss_days = gr.Number(label="安全库存天数", value=15, precision=0)
            mode = gr.Radio(
                label="处理模式",
                choices=["合并汇总（所有 BOM 汇总为一份报告）", "分别处理（每个 BOM 独立生成报告）"],
                value="合并汇总（所有 BOM 汇总为一份报告）",
            )
        with gr.Row():
            calc_btn = gr.Button("🚀 开始计算", variant="primary", size="lg")

        # === 第四步：结果展示 ===
        gr.Markdown("## 📊 第四步：查看结果")
        stats_html = gr.HTML(label="统计摘要")
        result_table = gr.Dataframe(
            label="采购建议明细",
            headers=["物料编码", "物料名称", "封装", "总需求", "当前库存",
                     "在途库存", "安全库存", "损耗后需求", "净采购数量", "状态"],
            interactive=False,
            wrap=True,
        )
        download_btn = gr.File(label="📥 下载 Excel 报告", visible=True)

        # === 文件夹监控 ===
        gr.Markdown("---")
        gr.Markdown("## 📁 文件夹监控（可选）")
        with gr.Row():
            watch_dir_input = gr.Textbox(
                label="监控目录路径",
                placeholder="输入要监控的文件夹路径...",
                value=str(Path("watch_bom").absolute()),
            )
        with gr.Row():
            start_monitor_btn = gr.Button("▶️ 启动监控", variant="secondary")
            stop_monitor_btn = gr.Button("⏹️ 停止监控", variant="stop")
        monitor_status = gr.Markdown("🔴 监控未启动")

        # ========== 事件绑定 ==========

        # BOM 上传 -> 解析 + 更新列下拉
        bom_input.change(
            fn=on_bom_upload,
            inputs=[bom_input],
            outputs=[bom_status, code_dd, name_dd, pkg_dd, qty_dd],
        )

        # 库存上传
        inv_input.change(
            fn=on_inventory_upload,
            inputs=[inv_input],
            outputs=[inv_status],
        )

        # 计算
        calc_btn.click(
            fn=on_calculate,
            inputs=[
                bom_input, inv_input,
                code_dd, name_dd, pkg_dd, qty_dd,
                attrition, ss_days, mode,
            ],
            outputs=[stats_html, result_table, download_btn],
        )

        # 监控控制
        start_monitor_btn.click(
            fn=on_start_monitor,
            inputs=[watch_dir_input],
            outputs=[monitor_status],
        )
        stop_monitor_btn.click(
            fn=on_stop_monitor,
            inputs=[],
            outputs=[monitor_status],
        )

    return app


if __name__ == "__main__":
    app = create_ui()
    app.launch(
        server_name="127.0.0.1",
        server_port=7860,
        share=False,
        show_error=True,
    )
