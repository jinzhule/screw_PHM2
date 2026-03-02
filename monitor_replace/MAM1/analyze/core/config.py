import os
import sys
import json

def get_app_path():
    # 兼容 PyInstaller 打包后的路径
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    else:
        # 因为 config.py 在 core 目录下，所以要向上退一级到根目录
        return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

BASE_DIR = get_app_path()
CONFIG_FILE = os.path.join(BASE_DIR, "config5.json")

# 默认配置
DEFAULT_CONFIG = {
    "log_file_path": r"D:\07-2-1645\catch07_2_1645.txt",
    "output_csv_path": r"D:\07-2-1645\catch07_2_1645_log.csv",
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

def load_config() -> dict:
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            print(f"配置文件读取失败，使用默认配置: {e}")
            return DEFAULT_CONFIG
    else:
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(DEFAULT_CONFIG, f, indent=4, ensure_ascii=False)
        return DEFAULT_CONFIG