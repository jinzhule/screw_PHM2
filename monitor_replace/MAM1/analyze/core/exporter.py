import csv
import os
from core.logger import logger


def export_to_csv(out_path: str, final_report: list):
    logger.info(f"Exporting CSV: {out_path}")

    # 确保输出目录存在
    os.makedirs(os.path.dirname(out_path) or '.', exist_ok=True)

    headers = [
        "Event Time",
        "Is Replacement",
        "Screw1 Replaced", "Screw2 Replaced", "Screw3 Replaced", "Screw4 Replaced",
        "Action Description",
        "Time Before",
        "Screw1 Before", "Screw2 Before", "Screw3 Before", "Screw4 Before",
        "Time After",
        "Screw1 After", "Screw2 After", "Screw3 After", "Screw4 After",
    ]

    try:
        with open(out_path, 'w', newline='', encoding='utf-8-sig') as f:
            writer = csv.DictWriter(f, fieldnames=headers)
            writer.writeheader()

            for evt in final_report:
                reps = evt["replacements"]
                first_rep = list(reps.values())[0] if reps else None

                row = {
                    "Event Time": evt["time"].strftime("%Y-%m-%d %H:%M:%S"),
                    "Is Replacement": "1",
                    "Action Description": evt["desc"],
                    "Time Before": first_rep["time_start"].strftime("%Y-%m-%d %H:%M:%S") if first_rep else "",
                    "Time After": first_rep["time_end"].strftime("%Y-%m-%d %H:%M:%S") if first_rep else ""
                }

                for i in range(1, 5):
                    k = f"screw{i}"
                    col_rep = f"Screw{i} Replaced"
                    col_before = f"Screw{i} Before"
                    col_after = f"Screw{i} After"

                    if k in reps:
                        drop = reps[k]
                        row[col_rep] = "1"
                        row[col_before] = str(int(drop["v_before"]))
                        row[col_after] = str(int(drop["v_after"]))
                    else:
                        row[col_rep] = "0"
                        row[col_before] = "0"
                        row[col_after] = "0"

                writer.writerow(row)
        logger.info("CSV Export Complete.")
    except Exception as e:
        logger.error(f"Failed to export CSV: {e}")