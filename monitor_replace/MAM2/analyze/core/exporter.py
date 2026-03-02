import csv
import os
from core.logger import logger

def export_to_csv(csv_path: str, analysis_rows: list):
    if not analysis_rows:
        logger.warning("没有发现可用于对比的数据 (至少需要2个解析块)。")
        return

    # 确保输出目录存在
    os.makedirs(os.path.dirname(csv_path) or '.', exist_ok=True)

    headers = [
        "Event Time", "Is Replacement",
        "Screw1 Replaced", "Screw2 Replaced", "Screw3 Replaced", "Screw4 Replaced",
        "Sleeve1 Replaced", "Sleeve2 Replaced", "Sleeve3 Replaced", "Sleeve4 Replaced",
        "Action Description",
        "Time Before", "Screw1 Before", "Screw2 Before", "Screw3 Before", "Screw4 Before",
        "Time After", "Screw1 After", "Screw2 After", "Screw3 After", "Screw4 After"
    ]

    try:
        logger.info(f"正在将 {len(analysis_rows)} 条记录写入 {csv_path} ...")
        with open(csv_path, 'w', newline='', encoding='utf-8-sig') as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=headers)
            writer.writeheader()
            writer.writerows(analysis_rows)
        logger.info("CSV 导出成功。")
    except Exception as e:
        logger.error(f"写入 CSV 失败: {e}")