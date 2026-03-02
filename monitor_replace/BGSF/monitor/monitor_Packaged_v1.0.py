# test13 - 配置分离版 (支持 EXE 打包 + 外部配置)
import os
import sys
import threading
import queue
import time
import json
import cv2
import numpy as np
import win32gui
import win32process
import psutil
from pynput import mouse
import mss
from datetime import datetime
from rapidocr_onnxruntime import RapidOCR
import uiautomation as auto

os.environ["OMP_NUM_THREADS"] = "1"


# =============================================================================
# === 路径与配置管理 ===
# =============================================================================

def get_base_path():
    """获取程序运行根目录 (兼容 IDE 和 EXE)"""
    if getattr(sys, 'frozen', False):
        # 如果是打包后的 exe，返回 exe 所在目录
        return os.path.dirname(sys.executable)
    else:
        # 如果是脚本运行，返回脚本所在目录
        return os.path.dirname(os.path.abspath(__file__))


BASE_PATH = get_base_path()

# 定义文件夹路径
LOG_DIR = os.path.join(BASE_PATH, "Logs")
IMG_DIR_TRIGGER = os.path.join(BASE_PATH, "Images_Trigger")
IMG_DIR_OCR = os.path.join(BASE_PATH, "Images_OCR")
TEMPLATE_DIR = os.path.join(BASE_PATH, "Templates")  # 专门存放模板图片
CONFIG_FILE = os.path.join(BASE_PATH, "config.json")

# 定义日志文件路径
LOG_TXT_FILE = os.path.join(LOG_DIR, "monitor_log.txt")
REPORT_TXT_FILE = os.path.join(LOG_DIR, "report.txt")

# 确保文件夹存在
for folder in [LOG_DIR, IMG_DIR_TRIGGER, IMG_DIR_OCR, TEMPLATE_DIR]:
    os.makedirs(folder, exist_ok=True)

# --- 默认配置 (如果 config.json 不存在则使用此配置创建) ---
DEFAULT_CONFIG = {
    "target_process_keyword": "photos",
    "reference_width": 1919,
    "reference_height": 1032,
    "ocr_regions": [
        {"name": "区域1", "x1": 319, "y1": 373, "x2": 576, "y2": 705},
        {"name": "区域2", "x1": 576, "y1": 373, "x2": 848, "y2": 705}
    ],
    "template_files": {
        "参数设置": "参数设置.png",
        "电批1使用次数": "电批1使用次数1.png",
        "电批2使用次数": "电批2使用次数1.png",
        "更换电批1批头": "更换电批1批头1.png",
        "更换电批2批头": "更换电批2批头1.png",
        "必点按钮1": "电批露出长度图像处理.png",
        "必点按钮2": "Y9调_电批露出长度图像处理.png"
    },
    "match_threshold": 0.75,
    "search_radius": 200,
    "module3_params": {
        "look_left_offset": 500,
        "roi_width": 800,
        "roi_height": 200,
        "extend_click_area_right": 10,
        "vertical_pad": 5,
        "horizontal_pad": 5
    }
}


def load_config():
    """加载或创建配置文件"""
    if not os.path.exists(CONFIG_FILE):
        print(f"配置文件不存在，正在创建默认配置: {CONFIG_FILE}")
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(DEFAULT_CONFIG, f, indent=4, ensure_ascii=False)
        return DEFAULT_CONFIG

    try:
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        print(f"读取配置文件失败: {e}，使用默认配置")
        return DEFAULT_CONFIG


# 加载配置
CONFIG = load_config()

# 映射配置到全局变量
TARGET_PROCESS_KEYWORD = CONFIG.get("target_process_keyword", "photos")
REFERENCE_WIDTH = CONFIG.get("reference_width", 1919)
REFERENCE_HEIGHT = CONFIG.get("reference_height", 1032)
ICON_THRESHOLD = CONFIG.get("match_threshold", 0.75)
ICON_SEARCH_RADIUS = CONFIG.get("search_radius", 200)

# 构建模板路径字典
TEMPLATE_PATHS = {}
for key, filename in CONFIG.get("template_files", {}).items():
    TEMPLATE_PATHS[key] = os.path.join(TEMPLATE_DIR, filename)

RAW_EVENT_QUEUE = queue.Queue()
ANALYSIS_QUEUE = queue.Queue()


# =============================================================================
# === 辅助日志函数 ===
# =============================================================================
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
    except:
        pass


def report_event(message, override_timestamp=None):
    try:
        if override_timestamp:
            ts_str = override_timestamp
        else:
            ts_str = datetime.now().strftime('%Y/%m/%d %H:%M:%S.%f')[:-3]

        line = f"[{ts_str}] {message}"

        with open(REPORT_TXT_FILE, 'a', encoding='utf-8') as f:
            f.write(line + '\n')
        log_event(f"[Report] {message}")
    except:
        pass


def imwrite_unicode(path, img):
    ext = os.path.splitext(path)[1]
    success, encoded_img = cv2.imencode(ext, img)
    if success:
        encoded_img.tofile(path)
    return success


# =============================================================================
# === 模板管理类 ===
# =============================================================================
class TemplateManager:
    def __init__(self):
        self.templates = {}
        self._load_all_templates()

    def _load_all_templates(self):
        """加载所有模板图像"""
        # 每次启动时重新读取配置，确保路径正确
        for template_name, template_path in TEMPLATE_PATHS.items():
            if os.path.exists(template_path):
                try:
                    with open(template_path, 'rb') as f:
                        file_data = f.read()
                    img_array = np.frombuffer(file_data, np.uint8)
                    template_img = cv2.imdecode(img_array, cv2.IMREAD_GRAYSCALE)

                    if template_img is not None:
                        self.templates[template_name] = {
                            'image': template_img,
                            'height': template_img.shape[0],
                            'width': template_img.shape[1]
                        }
                        log_event(f"[Template] 加载成功: {template_name} -> {os.path.basename(template_path)}")
                    else:
                        log_event(f"[Template Error] 解码失败: {template_name}")
                except Exception as e:
                    log_event(f"[Template Error] {template_name} - {e}")
            else:
                log_event(f"[Template Warning] 文件不存在: {template_path}")

    def find_icon_v2(self, region_gray, template_name):
        try:
            if template_name not in self.templates:
                return False, None, None, 0.0
        except:
            return False, None, None, 0.0

        try:
            template = self.templates[template_name]
            template_img = template['image']
            template_h = template['height']
            template_w = template['width']

            region_h, region_w = region_gray.shape[:2]
            best_score = -1.0
            best_loc = None
            scales = [0.8, 0.9, 0.95, 1.0, 1.05, 1.1, 1.2, 1.35, 1.5]

            for scale in scales:
                t_w = int(template_w * scale)
                t_h = int(template_h * scale)
                if t_w > region_w or t_h > region_h: continue
                try:
                    resized = cv2.resize(template_img, (t_w, t_h))
                    res = cv2.matchTemplate(region_gray, resized, cv2.TM_CCOEFF_NORMED)
                    _, max_val, _, max_loc = cv2.minMaxLoc(res)
                    if max_val > best_score:
                        best_score = max_val
                        best_loc = max_loc
                    if best_score > 0.92: break
                except:
                    continue

            if best_score >= ICON_THRESHOLD and best_loc is not None:
                return True, best_loc[0], best_loc[1], best_score
            return False, None, None, best_score
        except Exception as e:
            return False, None, None, 0.0


# =============================================================================
# === 核心监控类 ===
# =============================================================================
class UltraLightMonitor:
    def __init__(self):
        self.running = True
        self.template_manager = TemplateManager()

        # 从配置读取模块3的参数
        self.mod3_params = CONFIG.get("module3_params", {})

        self.analyzer_thread = threading.Thread(target=self._analysis_worker, daemon=True)
        self.analyzer_thread.start()

        self.capture_thread = threading.Thread(target=self._capture_worker, daemon=True)
        self.capture_thread.start()

        self.listener = mouse.Listener(on_click=self._on_click_fast)
        self.listener.start()

        log_event(f"[System] 监控已启动 | 进程关键词: {TARGET_PROCESS_KEYWORD}")
        log_event(f"[System] 配置文件路径: {CONFIG_FILE}")

    def _on_click_fast(self, x, y, button, pressed):
        if not pressed: return
        RAW_EVENT_QUEUE.put_nowait((x, y, time.time()))

    def _capture_worker(self):
        with auto.UIAutomationInitializerInThread():
            with mss.mss() as sct:
                while self.running:
                    try:
                        x, y, click_time = RAW_EVENT_QUEUE.get(timeout=0.5)
                    except queue.Empty:
                        continue

                    hwnd, app_name = self._get_target_window_info(x, y)
                    if not hwnd: continue

                    real_control_name = "Unknown"
                    try:
                        element = auto.ControlFromCursor()
                        if element:
                            real_control_name = element.Name or f"Class:{element.ClassName}"
                    except:
                        pass

                    self._log_click_event(hwnd, x, y, click_time, app_name, real_control_name)

                    module1_triggered = self._check_module1_trigger(sct, x, y, hwnd)
                    module2_type = self._check_module2_trigger(sct, x, y, hwnd)
                    self._check_pokeyoke_trigger(sct, x, y)

                    if module1_triggered:
                        self._execute_module1(sct, hwnd)
                    if module2_type:
                        self._execute_module2(sct, hwnd, module2_type)

    def _log_click_event(self, hwnd, x, y, click_time, app_name, control_name):
        try:
            window_title = win32gui.GetWindowText(hwnd)
            log_msg = f"click @ Abs({int(x)}, {int(y)}) | Win: {window_title} | App: {app_name} | Ctrl: {control_name}"
            log_event(log_msg, datetime.fromtimestamp(click_time).strftime('%Y/%m/%d %H:%M:%S.%f')[:-3])
        except Exception as e:
            log_event(f"[Log Error] {e}")

    # --- 检测逻辑 ---
    def _check_module1_trigger(self, sct, x, y, hwnd):
        return self._generic_icon_check(sct, x, y, ["参数设置"], "[Module1] 参数设置触发成功")

    def _check_module2_trigger(self, sct, x, y, hwnd):
        result_name = self._generic_icon_check(sct, x, y, ["更换电批1批头", "更换电批2批头"], None)
        if result_name: log_event(f"[Module2] {result_name} 触发成功")
        return result_name

    def _check_pokeyoke_trigger(self, sct, x, y):
        target_buttons = ["必点按钮1", "必点按钮2"]
        result_name = self._generic_icon_check_3(sct, x, y, target_buttons, None)
        if result_name:
            report_event(f"操作记录: 点击了 {result_name}")
            return True
        return False

    def _generic_icon_check(self, sct, x, y, template_names, success_msg):
        left = max(0, int(x - ICON_SEARCH_RADIUS))
        top = max(0, int(y - ICON_SEARCH_RADIUS))
        width = int(ICON_SEARCH_RADIUS * 2.5)
        height = int(ICON_SEARCH_RADIUS * 1.8)
        monitor = {"top": top, "left": left, "width": width, "height": height}

        try:
            img = np.array(sct.grab(monitor))
            gray = cv2.cvtColor(img, cv2.COLOR_BGRA2GRAY)
            for name in template_names:
                if self.template_manager.templates.get(name) is None: continue
                found, tx, ty, score = self.template_manager.find_icon_v2(gray, name)
                if found:
                    template = self.template_manager.templates[name]
                    t_w, t_h = template['width'], template['height']
                    mouse_local_x, mouse_local_y = int(x - left), int(y - top)
                    pad = 20
                    if (tx - pad) <= mouse_local_x <= (tx + t_w + pad) and (ty - pad) <= mouse_local_y <= (
                            ty + t_h + pad):
                        if success_msg: log_event(success_msg)
                        return name
        except:
            pass
        return None

    def _generic_icon_check_3(self, sct, x, y, template_names, success_msg):
        """模块3专用 - 使用配置参数"""
        # 读取配置中的参数，如果没读到则使用默认值
        LOOK_LEFT_OFFSET = self.mod3_params.get("look_left_offset", 500)
        LOOK_TOP_OFFSET = 100
        ROI_WIDTH = self.mod3_params.get("roi_width", 800)
        ROI_HEIGHT = self.mod3_params.get("roi_height", 200)
        EXTEND_RIGHT = self.mod3_params.get("extend_click_area_right", 10)
        V_PAD = self.mod3_params.get("vertical_pad", 5)
        H_PAD = self.mod3_params.get("horizontal_pad", 5)

        left = max(0, int(x - LOOK_LEFT_OFFSET))
        top = max(0, int(y - LOOK_TOP_OFFSET))
        monitor = {"top": top, "left": left, "width": ROI_WIDTH, "height": ROI_HEIGHT}

        try:
            img = np.array(sct.grab(monitor))
            gray = cv2.cvtColor(img, cv2.COLOR_BGRA2GRAY)
            for name in template_names:
                if self.template_manager.templates.get(name) is None: continue
                found, tx, ty, score = self.template_manager.find_icon_v2(gray, name)
                if found:
                    template = self.template_manager.templates[name]
                    t_w, t_h = template['width'], template['height']

                    icon_gx = left + tx
                    icon_gy = top + ty

                    valid_x_min = icon_gx - H_PAD
                    valid_x_max = icon_gx + t_w + EXTEND_RIGHT
                    valid_y_min = icon_gy - V_PAD
                    valid_y_max = icon_gy + t_h + V_PAD

                    if valid_x_min <= x <= valid_x_max and valid_y_min <= y <= valid_y_max:
                        if success_msg: log_event(success_msg)
                        return name
        except Exception as e:
            log_event(f"[Module3 Error] {e}")
        return None

    # --- 执行逻辑 ---
    def _execute_module1(self, sct, hwnd):
        log_event("[Module1] 开始执行...")
        time.sleep(1.0)
        if win32gui.GetForegroundWindow() != hwnd:
            log_event("[Module1] 焦点丢失")
            return
        locs = self._find_battery_locations(sct, hwnd)
        self._ocr_and_record_batteries(sct, hwnd, locs, "模块1")

    def _execute_module2(self, sct, hwnd, m2_type):
        log_event(f"[Module2] 执行: {m2_type}...")
        if win32gui.GetForegroundWindow() != hwnd:
            log_event("[Module2] 焦点丢失")
            return
        locs = self._find_battery_locations(sct, hwnd)
        self._ocr_and_record_batteries(sct, hwnd, locs, f"模块2-{m2_type}")

    # --- 基础工具 ---
    def _find_battery_locations(self, sct, hwnd):
        try:
            rect = win32gui.GetWindowRect(hwnd)
            win_x, win_y, win_w, win_h = rect[0], rect[1], rect[2] - rect[0], rect[3] - rect[1]
            monitor = {"top": win_y, "left": win_x, "width": win_w, "height": win_h}
            img = np.array(sct.grab(monitor))
            gray = cv2.cvtColor(img, cv2.COLOR_BGRA2GRAY)
            results = {}
            for name in ["电批1使用次数", "电批2使用次数"]:
                if self.template_manager.templates.get(name) is None:
                    results[name] = None
                    continue
                res = self.template_manager.find_icon_v2(gray, name)
                if not isinstance(res, (tuple, list)) or len(res) != 4:
                    results[name] = None
                    continue
                found, tx, ty, score = res
                if found and score > 0.85:
                    results[name] = (win_x + tx, win_y + ty, score)
                else:
                    results[name] = None
            return results
        except Exception as e:
            log_event(f"[Search Error] {e}")
            return {"电批1使用次数": None, "电批2使用次数": None}

    def _ocr_and_record_batteries(self, sct, hwnd, locations, source):
        rect = win32gui.GetWindowRect(hwnd)
        for name, loc in locations.items():
            if loc is None: continue
            gx, gy, _ = loc

            # 这里硬编码的偏移量也可以放入 config，暂时保持不变
            off_x, off_y = 135, 0
            w, h = 120, 35

            roi_left, roi_top = int(gx + off_x), int(gy + off_y)
            if (roi_left + w) > (rect[2] - 10) or (roi_top + h) > (rect[3] - 5):
                report_event(f"{name}: [显示不全]")
                continue

            monitor = {"top": roi_top, "left": roi_left, "width": w, "height": h}
            try:
                img = np.array(sct.grab(monitor))[:, :, :3]
                ANALYSIS_QUEUE.put({
                    "battery_name": name,
                    "image": img,
                    "timestamp": datetime.now().strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]
                })
            except:
                pass

    def _analysis_worker(self):
        log_event("[Analyzer] OCR 引擎加载中...")
        ocr = RapidOCR(intra_op_num_threads=1, inter_op_num_threads=1)
        while self.running:
            try:
                task = ANALYSIS_QUEUE.get(timeout=1)
                name, img, ts = task['battery_name'], task['image'], task['timestamp']
                safe_ts = ts.replace(":", "-").replace(" ", "_")
                imwrite_unicode(os.path.join(IMG_DIR_OCR, f"{safe_ts}_{name}.png"), img)
                try:
                    res, _ = ocr(img)
                    txt = " ".join([i[1] for i in res]) if res else "无内容"
                except Exception as e:
                    txt = f"OCR异常: {e}"
                report_event(f"{name}: {txt}")
            except queue.Empty:
                continue
            except:
                pass

    def _get_target_window_info(self, x, y):
        try:
            hwnd = win32gui.WindowFromPoint((int(x), int(y)))
            while win32gui.GetParent(hwnd): hwnd = win32gui.GetParent(hwnd)
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            name = psutil.Process(pid).name().lower()
            if TARGET_PROCESS_KEYWORD in name: return hwnd, name
            return None, None
        except:
            return None, None


if __name__ == "__main__":
    app = UltraLightMonitor()
    while True: time.sleep(1)