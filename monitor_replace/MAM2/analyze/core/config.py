import os
import json

CONFIG_FILE = "config.json"

DEFAULT_CONFIG = {
    "log_file_path": "./logs/catch.txt",
    "output_csv_path": "./output/analysis_result.csv"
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
        # 如果不存在则自动创建
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(DEFAULT_CONFIG, f, indent=4, ensure_ascii=False)
        return DEFAULT_CONFIG