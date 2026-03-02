import os
from datetime import datetime
from core.config import LOG_TXT_FILE

def log_event(message, override_timestamp=None):
    try:
        if override_timestamp:
            ts_str = override_timestamp
        else:
            ts_str = datetime.now().strftime('%Y/%m/%d %H:%M:%S.%f')[:-3]

        if message.startswith("["):
            line = message
        else:
            line = f"[{ts_str}] {message}"

        print(line)
        with open(LOG_TXT_FILE, 'a', encoding='utf-8') as f:
            f.write(line + '\n')
    except Exception as e:
        print(f"Log writing failed: {e}")