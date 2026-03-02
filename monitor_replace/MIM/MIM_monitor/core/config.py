import os
import sys
import json

# 处理 PyInstaller 打包后的路径问题
if getattr(sys, 'frozen', False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CONFIG_FILE = os.path.join(BASE_DIR, "config.json")

# 默认配置兜底
DEFAULT_CONFIG = {
    "CUSTOM_BASE_PATH": r"E:\IAD1System",
    "TARGET_PROCESS_KEYWORD": "photos",
    "REFERENCE_SIZE": {"width": 1919, "height": 1032},
    "ICON_THRESHOLD": 0.75,
    "REGIONS": [
        {"name": "区域1", "x1": 768, "y1": 361, "x2": 1135, "y2": 548},
        {"name": "区域2", "x1": 768, "y1": 549, "x2": 1135, "y2": 736}
    ]
}

def load_config():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    else:
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(DEFAULT_CONFIG, f, indent=4, ensure_ascii=False)
        return DEFAULT_CONFIG

# 全局配置实例
AppConfig = load_config()

CUSTOM_BASE_PATH = AppConfig["CUSTOM_BASE_PATH"]
TARGET_PROCESS_KEYWORD = AppConfig["TARGET_PROCESS_KEYWORD"]
REFERENCE_WIDTH = AppConfig["REFERENCE_SIZE"]["width"]
REFERENCE_HEIGHT = AppConfig["REFERENCE_SIZE"]["height"]
ICON_THRESHOLD = AppConfig["ICON_THRESHOLD"]
REGIONS = AppConfig["REGIONS"]

# 常量配置
ICON_SEARCH_RADIUS = 80
ICON_SEARCH_RADIUS1 = 65
STABILITY_CHECK_INTERVAL = 0.2
MAX_WAIT_TIME = 8.0

# 目录初始化
LOG_DIR = os.path.join(CUSTOM_BASE_PATH, "Logs")
IMG_DIR_TRIGGER = os.path.join(CUSTOM_BASE_PATH, "Images_Trigger")
IMG_DIR_OCR = os.path.join(CUSTOM_BASE_PATH, "Images_OCR")
LOG_TXT_FILE = os.path.join(LOG_DIR, "catch.txt")

os.makedirs(LOG_DIR, exist_ok=True)
os.makedirs(IMG_DIR_TRIGGER, exist_ok=True)
os.makedirs(IMG_DIR_OCR, exist_ok=True)