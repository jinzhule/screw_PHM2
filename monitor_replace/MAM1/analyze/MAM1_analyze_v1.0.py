# -*- coding: utf-8 -*-
# MAM1版本分析，2/25

import os
import sys
import re
import csv
import json
import bisect
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Any


# ==================== Configuration & Constants ====================

def get_app_path():
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    else:
        return os.path.dirname(os.path.abspath(__file__))


BASE_DIR = get_app_path()
CONFIG_FILE = os.path.join(BASE_DIR, "config5.json")

# Default Configuration
DEFAULT_CONFIG = {
    "log_file_path": "D:\\07-2-1645\\catch07_2_1645.txt",
    "output_csv_path": "D:\\07-2-1645\\catch07_2_1645_log.csv",
    "rates": {
        "slow": 220,
        "fast": 278
    },
    "thresholds": {
        "preset_value_split": 10000,
        "drop_value_split": 2000,
        "preset_time_window_norm": 24,
        "preset_time_window_sunday": 100,
        "double_click_window": 10
    },

    "center_event": {
        "app": "mam1.exe",
        "control": "6.电批空批头标定"
    },
    "required_events": [
        {"app": "mam1.exe", "control": "使能原点"},
        {"app": "mam1.exe", "control": "10.取料测试"},
        {"app": "mam1.exe", "control": "ScrewPoints"}
    ],

    "double_click_targets": [
        "[无控件名称]",
        "电批4:"
    ],
    "password_search_minutes": 5,
    "time_window_minutes_for_preset": 45
}


# ==================== Data Parsing (LogParser) ====================

class LogParser:
    @staticmethod
    def parse_timestamp(ts_str: str) -> Optional[datetime]:
        formats = ("%Y/%m/%d %H:%M:%S.%f", "%Y/%m/%d %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f")
        for fmt in formats:
            try:
                return datetime.strptime(ts_str.strip(), fmt)
            except ValueError:
                continue
        return None

    @staticmethod
    def parse_line(line: str, idx: int) -> Optional[Dict[str, Any]]:
        pattern = re.compile(r"\[(?P<ts>.*?)\] .*?Window: (?P<win>.*?) \| App: (?P<app>.*?) \| Control: (?P<ctrl>.*)")
        m = pattern.search(line)
        if not m:
            return None
        dt = LogParser.parse_timestamp(m.group("ts"))
        if not dt:
            return None

        res = {
            "index": idx,
            "timestamp": dt,
            "window": m.group("win").strip(),
            "app": m.group("app").strip(),
            "control": m.group("ctrl").strip(),
            "is_click": False,
            "x": 0, "y": 0
        }
        # Parse click coordinates
        click_match = re.search(r"click @ Absolutely\((?P<x>\d+),\s*(?P<y>\d+)\)", line)
        if click_match:
            res["is_click"] = True
            res["x"] = int(click_match.group("x"))
            res["y"] = int(click_match.group("y"))
        return res

    @staticmethod
    def extract_value_snapshots(lines: List[str]) -> List[Dict]:
        snapshots = []
        val_pattern = re.compile(
            r"\[(?P<ts>.*?)\]\s*\[识别文字\].*?\[(?P<ctrl_type>\w+)\]\s*Name:\s*(?P<name>.*?)\s*\|\s*Value:\s*(?P<value>.*)"
        )
        i = 0
        while i < len(lines) - 7:
            if "[识别文字]" not in lines[i]:
                i += 1
                continue
            block = lines[i:i + 8]
            parsed_block = []
            valid_block = True
            for sub_line in block:
                m = val_pattern.search(sub_line)
                if not m:
                    valid_block = False;
                    break
                parsed_block.append({
                    "type": m.group("ctrl_type").strip(),
                    "name": m.group("name").strip(),
                    "val": m.group("value").strip(),
                    "ts_str": m.group("ts")
                })
            if not valid_block:
                i += 1;
                continue

            edits = parsed_block[:4]
            texts = parsed_block[4:]
            if all(x["type"] == "EditControl" for x in edits) and all(x["type"] == "TextControl" for x in texts):
                ts = LogParser.parse_timestamp(parsed_block[0]["ts_str"])
                text_names = "".join([t["name"] for t in texts])
                dev_type = "unknown"
                if "电批" in text_names:
                    dev_type = "screw"
                elif "Sleeve" in text_names or "Sleeve" in edits[0]["name"]:
                    dev_type = "sleeve"  # Assuming sleeve not needed per prompt but kept for safety

                if dev_type == "screw" and ts:  # Only care about screws based on prompt
                    vals = {}
                    raw_vals = [x["val"] for x in edits]
                    for k in range(4):
                        if len(raw_vals) > 3 - k:
                            try:
                                v = float(raw_vals[3 - k])
                            except:
                                v = 0.0
                            vals[f"{dev_type}{k + 1}"] = v
                    snapshots.append({"timestamp": ts, "type": dev_type, "values": vals})
                    i += 8
                else:
                    i += 1
            else:
                i += 1
        return snapshots


# ==================== Core Logic (Refactored) ====================

class Analyzer:
    def __init__(self, config):
        self.config = config
        self.raw_lines = []
        self.parsed_events = []
        self.value_snapshots = []

        # Lists for detected events
        self.preset_actions = []  # Action 1
        self.double_click_actions = []  # Action 2
        self.raw_drops = []  # Value changes

        self.final_report = []

    def load(self):
        path = self.config["log_file_path"]
        print(f"[-] Reading file: {path}")
        if not os.path.exists(path):
            print("[Error] File not found");
            return False

        with open(path, 'r', encoding='utf-8', errors='ignore') as f:
            self.raw_lines = f.readlines()

        print(f"[-] Parsing lines ({len(self.raw_lines)})...")
        for idx, line in enumerate(self.raw_lines):
            p = LogParser.parse_line(line, idx)
            if p: self.parsed_events.append(p)

        print("[-] Extracting value snapshots...")
        self.value_snapshots = LogParser.extract_value_snapshots(self.raw_lines)
        return True

    def detect_actions_and_drops(self):
        """Step 1: Find all Candidates (Presets, Double Clicks) and Raw Drops"""
        print("[-] Detecting actions and physical value drops...")

        # 1.1 Detect Preset Actions
        center = self.config["center_event"]
        reqs = self.config["required_events"]
        win_sec = self.config["time_window_minutes_for_preset"] * 60
        all_ts = [x["timestamp"] for x in self.parsed_events]

        for evt in self.parsed_events:
            if evt["app"] == center["app"] and evt["control"] == center["control"]:
                # Check required auxiliary events
                start_t = evt["timestamp"] - timedelta(seconds=win_sec)
                end_t = evt["timestamp"] + timedelta(seconds=win_sec)
                idx_start = bisect.bisect_left(all_ts, start_t)
                idx_end = bisect.bisect_right(all_ts, end_t)

                found_req = False
                for i in range(idx_start, idx_end):
                    check_e = self.parsed_events[i]
                    for r in reqs:
                        if check_e["app"] == r["app"] and check_e["control"] == r["control"]:
                            found_req = True;
                            break
                    if found_req: break

                if found_req:
                    self.preset_actions.append({
                        "time": evt["timestamp"],
                        "type": "Preset",
                        "desc": center["control"],
                        "replacements": {}  # To store confirmed screw replacements
                    })

        # 1.2 Detect Double Clicks
        targets = self.config["double_click_targets"]
        for i in range(len(self.parsed_events) - 1):
            curr = self.parsed_events[i]
            next_e = self.parsed_events[i + 1]
            if curr["is_click"] and next_e["is_click"] and curr["app"] == "mam1.exe":
                if curr["control"] in targets and curr["x"] == next_e["x"] and curr["y"] == next_e["y"]:
                    if (next_e["timestamp"] - curr["timestamp"]).total_seconds() < 2.0:
                        # Check password
                        has_pwd = False
                        search_limit = next_e["timestamp"] + timedelta(minutes=self.config["password_search_minutes"])
                        j = i + 2
                        while j < len(self.parsed_events):
                            future = self.parsed_events[j]
                            if future["timestamp"] > search_limit: break

                            if future["app"] == "mam1.exe":
                                has_pwd = True;
                                break
                            j += 1

                        if has_pwd:
                            self.double_click_actions.append({
                                "time": curr["timestamp"],
                                "type": "DoubleClick",
                                "desc": f"Click {curr['control']}",
                                "replacements": {}
                            })

        # 1.3 Detect All Value Drops (Screw Only)
        # We only look at 'screw' type snapshots based on new requirement
        screw_snaps = [s for s in self.value_snapshots if s["type"] == "screw"]
        keys = ["screw1", "screw2", "screw3", "screw4"]

        for i in range(len(screw_snaps) - 1):
            curr = screw_snaps[i]
            next_s = screw_snaps[i + 1]

            # Skip if time gap is huge (machine off) or zero
            gap_hours = (next_s["timestamp"] - curr["timestamp"]).total_seconds() / 3600.0
            if gap_hours <= 0: continue

            for k in keys:
                v1 = curr["values"].get(k, 0)
                v2 = next_s["values"].get(k, 0)

                # Basic Drop Detection: Value decreased
                if v1 > 0 and v2 < v1:
                    # Physical limit check (Max rate 600/hr) to avoid glitches
                    v_n =gap_hours * 600
                    if v2 <= v_n:
                        self.raw_drops.append({
                            "key": k,
                            "time_start": curr["timestamp"],
                            "time_end": next_s["timestamp"],  # Drop detected here
                            "v_before": v1,
                            "v_after": v2,
                            "claimed": False  # Important for logic flow
                        })

        print(
            f"[-] Found {len(self.preset_actions)} Preset Actions, {len(self.double_click_actions)} Double Clicks, {len(self.raw_drops)} Drops.")

    def match_logic(self):
        """
        New Match Logic:
        1. Check Presets -> Apply rules (Sunday, <10000, >10000).
        2. Check remaining Drops -> Apply rules (<2000, >2000) -> Match Double Clicks.
        """
        print("[-] Executing Logic Matching...")

        cfg = self.config["thresholds"]
        rate_slow = self.config["rates"]["slow"]  # 220
        rate_fast = self.config["rates"]["fast"]  # 278

        # === Phase 1: Preset Actions ===
        for action in self.preset_actions:
            act_time = action["time"]
            is_sunday = (act_time.weekday() == 6)  # 0=Mon, 6=Sun
            limit = cfg["preset_time_window_sunday"] if is_sunday else cfg["preset_time_window_norm"]

            # Scan all drops to see if they belong to this action
            for drop in self.raw_drops:
                if drop["claimed"]: continue

                # We need the drop to have happened "after" or "around" the action
                # The prompt implies: Action happens -> Machine replaced -> Value drops later in log
                # So drop["time_end"] should be > action["time"] typically, but we use the inferred time check.

                v_after = drop["v_after"]

                # Rule 1: Determine Rate based on v_after size
                if v_after < cfg["preset_value_split"]:  # < 10000
                    rate = rate_slow  # 220
                else:
                    rate = rate_fast  # 278

                # Calculate Inferred Time
                hours_ago = v_after / rate
                inferred_ts = drop["time_end"] - timedelta(hours=hours_ago)

                # Calculate Diff
                diff_hours = abs((inferred_ts - act_time).total_seconds()) / 3600.0

                # Rule 2: Time Window Check
                # limit = cfg["preset_time_window_sunday"] if is_sunday else cfg["preset_time_window_norm"]
                # if diff_hours < 24:
                #





                if diff_hours <= limit:
                    # Matched!
                    drop["claimed"] = True
                    action["replacements"][drop["key"]] = drop

        # === Phase 2: Remaining Drops (Match to Double Clicks) ===
        for drop in self.raw_drops:
            if drop["claimed"]: continue

            v_after = drop["v_after"]

            # Rule 3: Rate Selection for Drops
            if v_after < cfg["drop_value_split"]:  # < 2000
                rate = rate_slow  # 220
            else:
                rate = rate_fast  # 278

            # Calculate Inferred Time
            hours_ago = v_after / rate
            inferred_ts = drop["time_end"] - timedelta(hours=hours_ago)

            # Find closest Double Click
            best_click = None
            min_diff = float('inf')
            # print(f"[DEBUG-PHASE2] Îª Drop {drop['key']} ({drop['v_after']}) Ñ°ÕÒË«»÷. ÍÆ¶ÏÊ±¼ä: {inferred_ts}")
            for click in self.double_click_actions:
                diff_hours = abs((click["time"] - inferred_ts).total_seconds()) / 3600.0

                if diff_hours <= cfg["double_click_window"]:  # <= 1 hour
                    if diff_hours < min_diff:
                        min_diff = diff_hours
                        best_click = click
            # if best_click:

            # else:

            if best_click:
                drop["claimed"] = True
                best_click["replacements"][drop["key"]] = drop

    def prepare_final_report(self):
        # Collect all actions that have at least one replacement
        all_events = self.preset_actions + self.double_click_actions

        # Sort by time
        all_events.sort(key=lambda x: x["time"])

        self.final_report = []
        for evt in all_events:

            has_rep = len(evt["replacements"]) > 0

            # Filter: Only show events that actually have replacements
            if has_rep:
                self.final_report.append(evt)

    def export(self):
        out_path = self.config["output_csv_path"]
        print(f"[-] Exporting CSV: {out_path}")

        # English Headers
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

        with open(out_path, 'w', newline='', encoding='utf-8-sig') as f:
            writer = csv.DictWriter(f, fieldnames=headers)
            writer.writeheader()

            for evt in self.final_report:
                reps = evt["replacements"]
                first_rep = list(reps.values())[0] if reps else None

                row = {
                    "Event Time": evt["time"].strftime("%Y-%m-%d %H:%M:%S"),
                    "Is Replacement": "1",
                    "Action Description": evt["desc"],

                    "Time Before": first_rep["time_start"].strftime("%Y-%m-%d %H:%M:%S") if first_rep else "",
                    "Time After": first_rep["time_end"].strftime("%Y-%m-%d %H:%M:%S") if first_rep else ""
                }

                # Fill individual Screw Info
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

# ==================== Main Entry ====================

def main():
    print("=" * 60)
    print("  Log Analysis Tool v4.0 (Logic: Preset/Sunday + DoubleClick)")
    print("=" * 60)

    # Ensure config exists or update it
    if not os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(DEFAULT_CONFIG, f, indent=4, ensure_ascii=False)

    # Reload config
    with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
        config = json.load(f)

    analyzer = Analyzer(config)
    try:
        if analyzer.load():
            analyzer.detect_actions_and_drops()
            analyzer.match_logic()
            analyzer.prepare_final_report()
            analyzer.export()
            print(f"\n[Success] Analysis Complete! Rows: {len(analyzer.final_report)}")
    except Exception as e:
        print(f"\n[Fatal Error] {e}")
        import traceback;
        traceback.print_exc()

if __name__ == "__main__":
    main()