# BGSF分析模块

import re
import csv
from datetime import datetime, timedelta
import os


def analyze_monitor_log(log_path, output_csv):
    log_pattern = re.compile(r"^\[(.*?)\]\s+(.*)$")

    counts_1 = []
    counts_2 = []
    actions = []

    print("正在读取并解析日志文件...")
    if not os.path.exists(log_path):
        print(f"错误: 找不到日志文件 '{log_path}'")
        return

    # === 读取已有的 CSV 记录，避免重复提取 ===
    existing_start_times = set()
    if os.path.exists(output_csv):
        try:
            with open(output_csv, 'r', encoding='utf-8-sig') as f:
                reader = csv.DictReader(f)
                for row in reader:
                    if "整个点击过程起始时间" in row:
                        existing_start_times.add(row["整个点击过程起始时间"])
        except Exception as e:
            print(f"读取现有CSV时出错: {e}")

    # 1. 逐行扫描日志，提取【时间、次数记录、按键动作】
    with open(log_path, 'r', encoding='utf-8') as f:
        for line in f:
            match = log_pattern.match(line.strip())
            if not match:
                continue

            ts_str, content = match.groups()
            try:
                ts = datetime.strptime(ts_str, "%Y/%m/%d %H:%M:%S.%f")
            except ValueError:
                continue

            if "电批1使用次数:" in content:
                val_str = content.split(":", 1)[1].strip()
                counts_1.append((ts, val_str))
            elif "电批2使用次数:" in content:
                val_str = content.split(":", 1)[1].strip()
                counts_2.append((ts, val_str))

            # --- 提取 触发事件 ---
            elif "参数设置触发成功" in content or "参数设置 触发成功" in content:
                actions.append((ts, "参数设置"))
            elif "更换电批1批头 触发成功" in content:
                actions.append((ts, "更换电批1批头"))
            elif "更换电批2批头 触发成功" in content:
                actions.append((ts, "更换电批2批头"))
            elif "点击了 必点按钮1" in content or "点击了 必点按钮2" in content:
                actions.append((ts, "伸出长度检测"))

    # 2. 对动作进行“会话分组”
    sessions = []
    SESSION_GAP_MINUTES = 5

    if actions:
        current_session = [actions[0]]
        for i in range(1, len(actions)):
            act_ts, act_type = actions[i]
            prev_ts = current_session[-1][0]

            if (act_ts - prev_ts) <= timedelta(minutes=SESSION_GAP_MINUTES):
                current_session.append(actions[i])
            else:
                sessions.append(current_session)
                current_session = [actions[i]]
        if current_session:
            sessions.append(current_session)

    # 3. 统计并生成报告行
    new_results = []
    for sess in sessions:
        start_time = sess[0][0]
        end_time = sess[-1][0]
        start_time_str = start_time.strftime("%Y/%m/%d %H:%M:%S")

        if start_time_str in existing_start_times:
            continue

        types_in_sess = set(act_type for ts, act_type in sess)

        has_length_check = "伸出长度检测" in types_in_sess
        has_reset_1 = "更换电批1批头" in types_in_sess
        has_reset_2 = "更换电批2批头" in types_in_sess

        if not (has_length_check or has_reset_1 or has_reset_2 or "参数设置" in types_in_sess):
            continue

        c1_before, c2_before = "NA", "NA"

        # 倒序遍历电批1记录
        for i in range(len(counts_1) - 1, -1, -1):
            ts, val_str = counts_1[i]
            if ts < start_time:
                if val_str.isdigit():
                    c1_before = val_str
                else:
                    limit_before = ts - timedelta(minutes=30)
                    if i - 1 >= 0:
                        prev_ts, prev_val = counts_1[i - 1]
                        if limit_before <= prev_ts < ts:
                            c1_before = prev_val if prev_val.isdigit() else "NA"
                break

        # 倒序遍历电批2记录
        for i in range(len(counts_2) - 1, -1, -1):
            ts, val_str = counts_2[i]
            if ts < start_time:
                if val_str.isdigit():
                    c2_before = val_str
                else:
                    limit_before = ts - timedelta(minutes=30)
                    if i - 1 >= 0:
                        prev_ts, prev_val = counts_2[i - 1]
                        if limit_before <= prev_ts < ts:
                            c2_before = prev_val if prev_val.isdigit() else "NA"
                break
        c1_after, c2_after = "NA", "NA"
        limit_after = end_time + timedelta(minutes=30)

        valid_c1_after = [val_str for ts, val_str in counts_1 if start_time <= ts <= limit_after]
        if valid_c1_after:
            last_val = valid_c1_after[-1]
            c1_after = last_val if last_val.isdigit() else "NA"

        valid_c2_after = [val_str for ts, val_str in counts_2 if start_time <= ts <= limit_after]
        if valid_c2_after:
            last_val = valid_c2_after[-1]
            c2_after = last_val if last_val.isdigit() else "NA"

        # --- 行为诊断 ---
        diagnostic = "动作不明"
        if has_length_check:
            if has_reset_1 or has_reset_2:
                diagnostic = "已执行清零流程"
            else:
                diagnostic = "危险: 忘记点击清零"

        new_results.append({
            "整个点击过程起始时间": start_time_str,
            "整个点击过程结束时间": end_time.strftime("%Y/%m/%d %H:%M:%S"),
            "是否点击调整批头(伸出长度检测)": "1" if has_length_check else "0",
            "是否点击了更换电批1批头": "1" if has_reset_1 else "0",
            "是否点击了更换电批2批头": "1" if has_reset_2 else "0",
            "在起始时间前的电批1使用次数": c1_before,
            "在起始时间后的电批1使用次数": c1_after,
            "在起始时间前的电批2使用次数": c2_before,
            "在起始时间后的电批2使用次数": c2_after,
            "行为诊断(参考)": diagnostic
        })

    # 4. 追加写入 CSV
    headers = [
        "整个点击过程起始时间", "整个点击过程结束时间",
        "是否点击调整批头(伸出长度检测)", "是否点击了更换电批1批头", "是否点击了更换电批2批头",
        "在起始时间前的电批1使用次数", "在起始时间后的电批1使用次数",
        "在起始时间前的电批2使用次数", "在起始时间后的电批2使用次数",
        "行为诊断(参考)"
    ]

    if not new_results:
        print("分析完成！当前没有新的更换批头事件需要添加到 CSV。")
        return

    try:
        file_exists = os.path.exists(output_csv)
        mode = 'a' if file_exists else 'w'

        with open(output_csv, mode, encoding='utf-8-sig', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=headers)
            if not file_exists:
                writer.writeheader()

            for row in new_results:
                writer.writerow(row)

        print(f"分析完成！成功将 {len(new_results)} 条【新增记录】追加至: {output_csv}")
    except PermissionError:
        print(f"写入失败: 文件 '{output_csv}' 可能正在被 Excel 等软件占用，请关闭后重试。")


if __name__ == "__main__":
    log_path = r"E:\project\jiankong\BGSF_jiankong_and_fenxi\Logs\monitor_log.txt"
    output_csv = "replace_record.csv"
    analyze_monitor_log(log_path, output_csv)