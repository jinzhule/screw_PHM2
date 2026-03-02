import os
import bisect
from datetime import timedelta
from core.logger import logger
from core.parser import LogParser


class Analyzer:
    def __init__(self, config):
        self.config = config
        self.raw_lines = []
        self.parsed_events = []
        self.value_snapshots = []

        self.preset_actions = []
        self.double_click_actions = []
        self.raw_drops = []
        self.final_report = []

    def load(self) -> bool:
        path = self.config["log_file_path"]
        logger.info(f"Reading file: {path}")
        if not os.path.exists(path):
            logger.error("File not found.")
            return False

        with open(path, 'r', encoding='utf-8', errors='ignore') as f:
            self.raw_lines = f.readlines()

        logger.info(f"Parsing lines ({len(self.raw_lines)})...")
        for idx, line in enumerate(self.raw_lines):
            p = LogParser.parse_line(line, idx)
            if p: self.parsed_events.append(p)

        logger.info("Extracting value snapshots...")
        self.value_snapshots = LogParser.extract_value_snapshots(self.raw_lines)
        return True

    def detect_actions_and_drops(self):
        logger.info("Detecting actions and physical value drops...")
        center = self.config["center_event"]
        reqs = self.config["required_events"]
        win_sec = self.config["time_window_minutes_for_preset"] * 60
        all_ts = [x["timestamp"] for x in self.parsed_events]

        # 1.1 Detect Preset Actions
        for evt in self.parsed_events:
            if evt["app"] == center["app"] and evt["control"] == center["control"]:
                start_t = evt["timestamp"] - timedelta(seconds=win_sec)
                end_t = evt["timestamp"] + timedelta(seconds=win_sec)
                idx_start = bisect.bisect_left(all_ts, start_t)
                idx_end = bisect.bisect_right(all_ts, end_t)

                found_req = False
                for i in range(idx_start, idx_end):
                    check_e = self.parsed_events[i]
                    for r in reqs:
                        if check_e["app"] == r["app"] and check_e["control"] == r["control"]:
                            found_req = True
                            break
                    if found_req: break

                if found_req:
                    self.preset_actions.append({
                        "time": evt["timestamp"],
                        "type": "Preset",
                        "desc": center["control"],
                        "replacements": {}
                    })

        # 1.2 Detect Double Clicks
        targets = self.config["double_click_targets"]
        for i in range(len(self.parsed_events) - 1):
            curr = self.parsed_events[i]
            next_e = self.parsed_events[i + 1]
            if curr["is_click"] and next_e["is_click"] and curr["app"] == "mam1.exe":
                if curr["control"] in targets and curr["x"] == next_e["x"] and curr["y"] == next_e["y"]:
                    if (next_e["timestamp"] - curr["timestamp"]).total_seconds() < 2.0:
                        has_pwd = False
                        search_limit = next_e["timestamp"] + timedelta(minutes=self.config["password_search_minutes"])
                        j = i + 2
                        while j < len(self.parsed_events):
                            future = self.parsed_events[j]
                            if future["timestamp"] > search_limit: break
                            if future["app"] == "mam1.exe":
                                has_pwd = True
                                break
                            j += 1

                        if has_pwd:
                            self.double_click_actions.append({
                                "time": curr["timestamp"],
                                "type": "DoubleClick",
                                "desc": f"Click {curr['control']}",
                                "replacements": {}
                            })

        # 1.3 Detect All Value Drops
        screw_snaps = [s for s in self.value_snapshots if s["type"] == "screw"]
        keys = ["screw1", "screw2", "screw3", "screw4"]

        for i in range(len(screw_snaps) - 1):
            curr = screw_snaps[i]
            next_s = screw_snaps[i + 1]

            gap_hours = (next_s["timestamp"] - curr["timestamp"]).total_seconds() / 3600.0
            if gap_hours <= 0: continue

            for k in keys:
                v1 = curr["values"].get(k, 0)
                v2 = next_s["values"].get(k, 0)

                if v1 > 0 and v2 < v1:
                    v_n = gap_hours * 600
                    if v2 <= v_n:
                        self.raw_drops.append({
                            "key": k,
                            "time_start": curr["timestamp"],
                            "time_end": next_s["timestamp"],
                            "v_before": v1,
                            "v_after": v2,
                            "claimed": False
                        })

        logger.info(
            f"Found {len(self.preset_actions)} Preset Actions, {len(self.double_click_actions)} Double Clicks, {len(self.raw_drops)} Drops.")

    def match_logic(self):
        logger.info("Executing Logic Matching...")
        cfg = self.config["thresholds"]
        rate_slow = self.config["rates"]["slow"]
        rate_fast = self.config["rates"]["fast"]

        # Phase 1: Preset Actions
        for action in self.preset_actions:
            act_time = action["time"]
            is_sunday = (act_time.weekday() == 6)
            limit = cfg["preset_time_window_sunday"] if is_sunday else cfg["preset_time_window_norm"]

            for drop in self.raw_drops:
                if drop["claimed"]: continue

                v_after = drop["v_after"]
                rate = rate_slow if v_after < cfg["preset_value_split"] else rate_fast
                hours_ago = v_after / rate
                inferred_ts = drop["time_end"] - timedelta(hours=hours_ago)
                diff_hours = abs((inferred_ts - act_time).total_seconds()) / 3600.0

                if diff_hours <= limit:
                    drop["claimed"] = True
                    action["replacements"][drop["key"]] = drop

        # Phase 2: Remaining Drops (Match to Double Clicks)
        for drop in self.raw_drops:
            if drop["claimed"]: continue

            v_after = drop["v_after"]
            rate = rate_slow if v_after < cfg["drop_value_split"] else rate_fast
            hours_ago = v_after / rate
            inferred_ts = drop["time_end"] - timedelta(hours=hours_ago)

            best_click = None
            min_diff = float('inf')

            for click in self.double_click_actions:
                diff_hours = abs((click["time"] - inferred_ts).total_seconds()) / 3600.0
                if diff_hours <= cfg["double_click_window"]:
                    if diff_hours < min_diff:
                        min_diff = diff_hours
                        best_click = click

            if best_click:
                drop["claimed"] = True
                best_click["replacements"][drop["key"]] = drop

    def prepare_final_report(self) -> list:
        all_events = self.preset_actions + self.double_click_actions
        all_events.sort(key=lambda x: x["time"])

        for evt in all_events:
            has_rep = len(evt["replacements"]) > 0
            if has_rep:
                self.final_report.append(evt)

        return self.final_report