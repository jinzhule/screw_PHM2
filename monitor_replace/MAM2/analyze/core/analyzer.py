import os
import re
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional
from core.logger import logger


class LogAnalyzer:
    def __init__(self, config: Dict[str, Any]):
        self.log_path = config.get("log_file_path", "")
        self.anchor_pattern = re.compile(r"Name:\s*电批1")

    @staticmethod
    def extract_name_value(line: str) -> int:
        match = re.search(r"Name:\s*(\d+)\s*\|", line)
        if match:
            return int(match.group(1).strip())
        return 0

    @staticmethod
    def parse_log_time(time_str: str) -> datetime:
        try:
            return datetime.strptime(time_str.strip(), "%Y/%m/%d %H:%M:%S.%f")
        except ValueError:
            return datetime.strptime(time_str.strip(), "%Y/%m/%d %H:%M:%S")

    @staticmethod
    def calculate_event_time(prev_time: datetime, curr_time: datetime, current_val: int) -> datetime:
        time_diff = (curr_time - prev_time).total_seconds()
        if time_diff <= 0:
            return prev_time

        max_production_in_gap = (time_diff / 3600.0) * 600

        if current_val > max_production_in_gap and current_val > 0:
            hours_needed = current_val / 200.0
            inferred_time = curr_time - timedelta(hours=hours_needed)
            return inferred_time
        return prev_time

    def analyze(self) -> List[Dict[str, Any]]:
        if not os.path.exists(self.log_path):
            logger.error(f"文件未找到: {self.log_path}")
            return []

        logger.info(f"开始解析日志: {self.log_path} ...")

        with open(self.log_path, 'r', encoding='utf-8', errors='ignore') as f:
            lines = f.readlines()

        analysis_rows = []
        prev_record = None
        i = 0
        total_lines = len(lines)

        trigger_count = 0
        data_parsed_count = 0

        while i < total_lines:
            line = lines[i]

            if "[全抓触发] 进程匹配:" in line:
                trigger_count += 1
                current_trigger_line = line.strip()
                search_limit = min(i + 500, total_lines)

                for j in range(i + 1, search_limit):
                    target_line = lines[j]

                    if self.anchor_pattern.search(target_line):
                        if j - 5 < 0 or j + 20 >= total_lines:
                            continue
                        if "套筒使用次数" not in lines[j - 4]:
                            continue

                        try:
                            sleeve1 = self.extract_name_value(lines[j - 5])
                            sleeve2 = self.extract_name_value(lines[j - 3])
                            sleeve3 = self.extract_name_value(lines[j - 1])
                            sleeve4 = self.extract_name_value(lines[j - 2])

                            bit1 = self.extract_name_value(lines[j + 7])
                            bit2 = self.extract_name_value(lines[j + 8])
                            bit3 = self.extract_name_value(lines[j + 9])
                            bit4 = self.extract_name_value(lines[j + 20])

                            data_time_str = lines[j].split("]")[0].replace("[", "")
                            current_time = self.parse_log_time(data_time_str)

                            current_screws = [bit1, bit2, bit3, bit4]
                            current_sleeves = [sleeve1, sleeve2, sleeve3, sleeve4]

                            logger.info(f"解析到数据块 @ {current_time}: 批头={current_screws}, 套筒={current_sleeves}")

                            # 状态对比逻辑
                            if prev_record is not None:
                                is_replacement = 0
                                screw_replaced = [1 if c < p else 0 for c, p in
                                                  zip(current_screws, prev_record['screws'])]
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

                                event_time = self.calculate_event_time(prev_record['time'], current_time,
                                                                       target_val_for_calc)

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
                            i = j + 20
                            break

                        except Exception as e:
                            logger.warning(f"解析第 {j} 行数据块时发生错误: {e}")
                            break
            i += 1

        logger.info("--- 解析摘要 ---")
        logger.info(f"识别到触发次数: {trigger_count}, 成功解析数据块: {data_parsed_count}")

        return analysis_rows