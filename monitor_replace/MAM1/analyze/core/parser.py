import re
from datetime import datetime
from typing import List, Dict, Optional, Any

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
                    valid_block = False
                    break
                parsed_block.append({
                    "type": m.group("ctrl_type").strip(),
                    "name": m.group("name").strip(),
                    "val": m.group("value").strip(),
                    "ts_str": m.group("ts")
                })
            if not valid_block:
                i += 1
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
                    dev_type = "sleeve"

                if dev_type == "screw" and ts:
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