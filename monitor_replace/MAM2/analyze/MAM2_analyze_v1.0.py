# ×îÖÕ°æ£¬ MAM2¿ÉÓÃ°æ±¾
import os
import re
import json
import csv
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional

# ==================== Configuration ====================
CONFIG_FILE = "config_trigger_check0.json"
DEFAULT_CONFIG = {
    # "log_file_path": r"D:\77\Äê2ÔÂÈÕ025121811\07_3_AE-42\catch.txt",
    "log_file_path": r"D:\77\Äê2ÔÂÈÕ025121811\07_3_AE-42\catch_20251127_111059.txt",
    # "log_file_path": r"D:\77\Äê2ÔÂÈÕ025121811\2FT-07_4_AE-42.txt",
    "output_csv_path": r"D:\77\Äê2ÔÂÈÕ025121811\07_3_AE-42\Downloadsanalysis_result.csv"
}


def load_config() -> Dict[str, Any]:
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except:
            return DEFAULT_CONFIG
    else:
        return DEFAULT_CONFIG


# ==================== Helper Functions ====================
def extract_name_value(line: str) -> str:


    match = re.search(r"Name:\s*(\d+)\s*\|", line)
    if match:
        return match.group(1).strip()
    return "0"


def parse_log_time(time_str: str) -> datetime:
    try:
        return datetime.strptime(time_str.strip(), "%Y/%m/%d %H:%M:%S.%f")
    except ValueError:
        return datetime.strptime(time_str.strip(), "%Y/%m/%d %H:%M:%S")


def calculate_event_time(prev_time: datetime, curr_time: datetime, current_val: int) -> datetime:
    time_diff = (curr_time - prev_time).total_seconds()
    if time_diff <= 0: return prev_time

    max_production_in_gap = (time_diff / 3600.0) * 600

    if current_val > max_production_in_gap and current_val > 0:
        hours_needed = current_val / 200.0
        inferred_time = curr_time - timedelta(hours=hours_needed)
        return inferred_time
    else:
        return prev_time


def find_and_analyze_replacements(config: Dict[str, Any]):
    log_path = config["log_file_path"]
    csv_path = config.get("output_csv_path", "analysis_result.csv")

    if not os.path.exists(log_path):
        print(f"Error: File not found {log_path}")
        return

    print(f"Analyzing log: {log_path} ...")

    with open(log_path, 'r', encoding='utf-8', errors='ignore') as f:
        lines = f.readlines()

    analysis_rows = []
    prev_record = None

    i = 0
    total_lines = len(lines)
    # ????? "Name: ??1"
    ANCHOR_PATTERN = re.compile(r"Name:\s*电批1")

    trigger_count = 0
    data_parsed_count = 0

    while i < total_lines:
        line = lines[i]

        if "[全抓触发] 进程匹配:" in line:
            trigger_count += 1
            trigger_time_str = line.split("]")[0].replace("[", "")
            current_trigger_line = line.strip()

            search_limit = min(i + 500, total_lines)
            data_found = False

            for j in range(i + 1, search_limit):
                target_line = lines[j]

                if ANCHOR_PATTERN.search(target_line):

                    if j - 5 < 0 or j + 20 >= total_lines: continue
                    if "套筒使用次数" not in lines[j - 4]: continue


                    try:


                        sleeve1 = int(extract_name_value(lines[j - 5]))  # Name: 167269
                        sleeve2 = int(extract_name_value(lines[j - 3]))  # Name: 614617
                        sleeve4 = int(extract_name_value(lines[j - 2]))  # Name: 614600
                        sleeve3 = int(extract_name_value(lines[j - 1]))  # Name: 614617

                        bit1 = int(extract_name_value(lines[j + 7]))  # Name: 62485
                        bit2 = int(extract_name_value(lines[j + 8]))  # Name: 168420
                        bit3 = int(extract_name_value(lines[j + 9]))  # Name: 167279
                        bit4 = int(extract_name_value(lines[j + 20]))  # Name: 167269

                        data_time_str = lines[j].split("]")[0].replace("[", "")
                        current_time = parse_log_time(data_time_str)

                        current_screws = [bit1, bit2, bit3, bit4]
                        current_sleeves = [sleeve1, sleeve2, sleeve3, sleeve4]


                        print(f"? Data Found at {current_time}: Screws={current_screws}, Sleeves={current_sleeves}")


                        if prev_record is not None:
                            is_replacement = 0
                            screw_replaced = [1 if c < p else 0 for c, p in zip(current_screws, prev_record['screws'])]
                            sleeve_replaced = [1 if c < p else 0 for c, p in
                                               zip(current_sleeves, prev_record['sleeves'])]

                            if sum(screw_replaced) > 0 or sum(sleeve_replaced) > 0:
                                is_replacement = 1

                            target_val_for_calc = 0
                            for idx, was_replaced in enumerate(screw_replaced):
                                if was_replaced:
                                    target_val_for_calc = current_screws[idx]
                                    break
                            if target_val_for_calc == 0:
                                for idx, was_replaced in enumerate(sleeve_replaced):
                                    if was_replaced:
                                        target_val_for_calc = current_sleeves[idx]
                                        break

                            event_time = calculate_event_time(prev_record['time'], current_time, target_val_for_calc)

                            row = {
                                "Event Time": event_time.strftime("%Y/%m/%d %H:%M:%S"),
                                "Is Replacement": is_replacement,
                                "Screw1 Replaced": screw_replaced[0],
                                "Screw2 Replaced": screw_replaced[1],
                                "Screw3 Replaced": screw_replaced[2],
                                "Screw4 Replaced": screw_replaced[3],
                                "Sleeve1 Replaced": sleeve_replaced[0],
                                "Sleeve2 Replaced": sleeve_replaced[1],
                                "Sleeve3 Replaced": sleeve_replaced[2],
                                "Sleeve4 Replaced": sleeve_replaced[3],
                                "Action Description": current_trigger_line,
                                "Time Before": prev_record['time'].strftime("%Y/%m/%d %H:%M:%S.%f")[:-3],
                                "Screw1 Before": prev_record['screws'][0],
                                "Screw2 Before": prev_record['screws'][1],
                                "Screw3 Before": prev_record['screws'][2],
                                "Screw4 Before": prev_record['screws'][3],
                                "Time After": current_time.strftime("%Y/%m/%d %H:%M:%S.%f")[:-3],
                                "Screw1 After": current_screws[0],
                                "Screw2 After": current_screws[1],
                                "Screw3 After": current_screws[2],
                                "Screw4 After": current_screws[3]
                            }
                            analysis_rows.append(row)

                        prev_record = {
                            'time': current_time,
                            'screws': current_screws,
                            'sleeves': current_sleeves,
                            'trigger_line': current_trigger_line
                        }

                        data_parsed_count += 1
                        data_found = True
                        i = j + 20
                        break

                    except Exception as e:
                        print(f"?? Error parsing block at line {j}: {e}")
                        break

            if not data_found:
                pass

        i += 1

    # ==================== Write to CSV ====================
    print(f"\n--- Summary ---")
    print(f"Triggers: {trigger_count}, Parsed Data Blocks: {data_parsed_count}")

    if analysis_rows:
        print(f"Writing {len(analysis_rows)} records to {csv_path}...")
        headers = [
            "Event Time", "Is Replacement",
            "Screw1 Replaced", "Screw2 Replaced", "Screw3 Replaced", "Screw4 Replaced",
            "Sleeve1 Replaced", "Sleeve2 Replaced", "Sleeve3 Replaced", "Sleeve4 Replaced",
            "Action Description",
            "Time Before", "Screw1 Before", "Screw2 Before", "Screw3 Before", "Screw4 Before",
            "Time After", "Screw1 After", "Screw2 After", "Screw3 After", "Screw4 After"
        ]
        try:
            with open(csv_path, 'w', newline='', encoding='utf-8-sig') as csvfile:
                writer = csv.DictWriter(csvfile, fieldnames=headers)
                writer.writeheader()
                writer.writerows(analysis_rows)
            print("CSV export successful.")
        except Exception as e:
            print(f"Failed to write CSV: {e}")
    else:
        print("\nNo comparision data found (need at least 2 parsed blocks).")


if __name__ == "__main__":
    config = load_config()
    find_and_analyze_replacements(config)
    input("\nPress Enter to exit...")


