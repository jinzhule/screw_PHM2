# test9 1/12 增加
# 增加OCR软件识别
# 1/30 此代码为MIM可用版本，已调节截取参数防止不当触发
import os

# === 环境变量配置 ===
os.environ["OMP_NUM_THREADS"] = "1"
# ... (环境变量设置保持不变)

import threading
import queue
import time
import cv2
import numpy as np
import win32gui
import win32process
import psutil
from pynput import mouse
import mss
from datetime import datetime
from rapidocr_onnxruntime import RapidOCR
import json
import sys

if getattr(sys, 'frozen', False):
    # 打包后，sys.executable 指向你的 exe 文件路径
    BASE_DIR = os.path.dirname(sys.executable)
else:
    # 开发中
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# =============================================================================
# === 2. 内部资源获取 (用于获取被解压出来的图片/模型) ===
# =============================================================================
def get_resource_path(relative_path):
    """ 获取内部资源路径 (_MEIPASS 指向解压后的临时文件夹) """
    if hasattr(sys, '_MEIPASS'):
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(BASE_DIR, relative_path)

CONFIG_FILE = os.path.join(BASE_DIR, "config.json")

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

if os.path.exists(CONFIG_FILE):
    with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
        config = json.load(f)
else:
    config = DEFAULT_CONFIG
    with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
        json.dump(config, f, indent=4, ensure_ascii=False)

CUSTOM_BASE_PATH = config["CUSTOM_BASE_PATH"]
TARGET_PROCESS_KEYWORD = config["TARGET_PROCESS_KEYWORD"]
REFERENCE_WIDTH = config["REFERENCE_SIZE"]["width"]
REFERENCE_HEIGHT = config["REFERENCE_SIZE"]["height"]
REGIONS = config["REGIONS"]

TEMPLATE_NAME = 'target_sample2.png'

# === 引入 UI Automation 库 ===
import uiautomation as auto

# =============================================================================
# === 配置区 ===
# =============================================================================
RAW_EVENT_QUEUE = queue.Queue()
ANALYSIS_QUEUE = queue.Queue()

# 目标程序的进程名关键字 (请根据实际情况修改)
# TARGET_PROCESS_KEYWORD = "photolaunch"
# TARGET_PROCESS_KEYWORD = "mspaint"
# TARGET_PROCESS_KEYWORD = "photos"

# 基准分辨率
# REFERENCE_WIDTH = 1129
# REFERENCE_HEIGHT = 737

# REFERENCE_WIDTH = 1919
# REFERENCE_HEIGHT = 1032

# OCR 区域定义
# REGION_1 = {"name": "区域1", "x1": 768, "y1": 361, "x2": 1135, "y2": 548}
# REGION_2 = {"name": "区域2", "x1": 768, "y1": 549, "x2": 1135, "y2": 736}
# REGIONS = [REGION_1, REGION_2]

# 模板匹配配置
# ICON_THRESHOLD = 0.75
ICON_THRESHOLD = config["ICON_THRESHOLD"]
# ICON_SEARCH_RADIUS = 200
# ICON_SEARCH_RADIUS1 = 150
ICON_SEARCH_RADIUS = 80
ICON_SEARCH_RADIUS1 = 65
STABILITY_CHECK_INTERVAL = 0.2
MAX_WAIT_TIME = 8.0

# 定义特定按钮名称
TARGET_CONTROL_NAME = "批头更换(运行前先设备回零)"

# if getattr(sys, 'frozen', False):
#     base_dir = sys._MEIPASS
#     APP_DATA_DIR = os.path.join(os.environ['APPDATA'], 'IADMonitor')
# else:
#     base_dir = os.path.dirname(os.path.abspath(__file__))
#     APP_DATA_DIR = os.path.join(base_dir, 'MonitorData')

# CUSTOM_BASE_PATH = r"E:\IAD1System"
LOG_DIR = os.path.join(CUSTOM_BASE_PATH, "Logs")
IMG_DIR_TRIGGER = os.path.join(CUSTOM_BASE_PATH, "Images_Trigger") # 存放触发时的截图
IMG_DIR_OCR = os.path.join(CUSTOM_BASE_PATH, "Images_OCR")         # 存放送去OCR的截图
LOG_TXT_FILE = os.path.join(LOG_DIR, "catch.txt")

# 确保所有文件夹都存在
os.makedirs(LOG_DIR, exist_ok=True)
os.makedirs(IMG_DIR_TRIGGER, exist_ok=True)
os.makedirs(IMG_DIR_OCR, exist_ok=True)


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

def imwrite_unicode(path, img):
    ext = os.path.splitext(path)[1]
    success, encoded_img = cv2.imencode(ext, img)
    if success:
        encoded_img.tofile(path)
    return success

# =============================================================================
# === 核心类 ===
# =============================================================================
class UltraLightMonitor:
    def __init__(self):
        self.running = True
        # self.icon_template_path = os.path.join(base_dir, 'uph_template.png')
        # self.icon_template_path = os.path.normpath(os.path.join(CUSTOM_BASE_PATH, 'target_sample2.png'))
        self.icon_template_path = get_resource_path(TEMPLATE_NAME)

        self.template_image = None
        self.template_height = 0
        self.template_width = 0

        if os.path.exists(self.icon_template_path):
            try:
                # 这种方法支持中文路径：先用字节流读取，再用 numpy 转码
                with open(self.icon_template_path, 'rb') as f:
                    file_data = f.read()
                img_array = np.frombuffer(file_data, np.uint8)
                self.template_image = cv2.imdecode(img_array, cv2.IMREAD_GRAYSCALE)

                if self.template_image is not None:
                    self.template_height, self.template_width = self.template_image.shape
                    log_event(f"[System] 模板加载成功: {self.icon_template_path}")
                else:
                    log_event("[Error] 模板文件解码失败")
            except Exception as e:
                log_event(f"[Error] 读取模板异常: {e}")
        else:
            log_event(f"[Error] 模板文件不存在: {self.icon_template_path}")


        self.analyzer_thread = threading.Thread(target=self._analysis_worker, daemon=True)
        self.analyzer_thread.start()

        self.capture_thread = threading.Thread(target=self._capture_worker, daemon=True)
        self.capture_thread.start()

        self.listener = mouse.Listener(on_click=self._on_click_fast)
        self.listener.start()

        log_event("[System] 全局点击监控已启动...")

    def _on_click_fast(self, x, y, button, pressed):
        if not pressed: return
        RAW_EVENT_QUEUE.put_nowait((x, y, time.time()))
    def _capture_worker(self):
        # 初始化 UIA 线程环境
        with auto.UIAutomationInitializerInThread():
            with mss.mss() as sct:
                while self.running:
                    try:
                        x, y, click_time = RAW_EVENT_QUEUE.get(timeout=0.5)
                    except queue.Empty:
                        continue

                    # 1. 验证是否是目标软件
                    hwnd, app_name = self._get_target_window_info(x, y)
                    if not hwnd:
                        continue

                    # ========================================================
                    # 2. 【通用记录逻辑】获取鼠标下真实的控件名称
                    # ========================================================
                    real_control_name = ""
                    try:
                        # 无论点哪里，都去问系统这个控件叫什么
                        # timeout设短一点，防止卡顿
                        element = auto.ControlFromCursor()
                        if element:
                            real_control_name = element.Name
                            # 如果没有 Name，尝试用 ClassName 兜底
                            if not real_control_name:
                                real_control_name = f"Class:{element.ClassName}"
                    except Exception:
                        real_control_name = "Unknown"

                    if not real_control_name:
                        real_control_name = "Unknown Control"

                    # ========================================================
                    # 3. 记录日志 (完全基于真实点击位置)
                    # ========================================================
                    try:
                        window_title = win32gui.GetWindowText(hwnd)
                        rect = win32gui.GetWindowRect(hwnd)
                        win_x, win_y = rect[0], rect[1]
                        win_w, win_h = rect[2] - rect[0], rect[3] - rect[1]

                        abs_x, abs_y = int(x), int(y)
                        rel_x = abs_x - win_x
                        rel_y = abs_y - win_y

                        scale_x = win_w / REFERENCE_WIDTH
                        scale_y = win_h / REFERENCE_HEIGHT
                        orig_rel_x = int(rel_x / scale_x) if scale_x > 0 else rel_x
                        orig_rel_y = int(rel_y / scale_y) if scale_y > 0 else rel_y

                        ts_str = datetime.fromtimestamp(click_time).strftime('%Y/%m/%d %H:%M:%S.%f')[:-3]
                        safe_ts = datetime.fromtimestamp(click_time).strftime('%H-%M-%S-%f')

                        log_msg = (
                            f"[{ts_str}] click @ "
                            f"Absolutely({abs_x}, {abs_y}) / "
                            f"Relatively({rel_x}, {rel_y}) / "
                            f"OriginalRelative({orig_rel_x}, {orig_rel_y}) | "
                            f"Window: {window_title} | "
                            f"App: {app_name} | "
                            f"Control: {real_control_name}"
                        )
                        log_event(log_msg)

                    except Exception as e:
                        log_event(f"[Log Error] {e}")

                    # ========================================================
                    # 4. 【独立触发逻辑】判断是否需要执行 OCR
                    # ========================================================
                    # 这里才进行模板匹配，只用于决定是否继续往下跑，不回填日志
                    is_target_btn = self._check_trigger_icon(sct, x, y, hwnd)

                    # === [新增] 如果触发成功，保存触发瞬间的截图 ===
                    if is_target_btn:
                        try:
                            # 重新截取鼠标周围区域，用于验证“为什么触发”
                            left = max(0, int(x - 1.25 * ICON_SEARCH_RADIUS1))
                            top = max(0, int(y - 0.9 * ICON_SEARCH_RADIUS1))
                            width = int(ICON_SEARCH_RADIUS1 * 2)
                            height = int(ICON_SEARCH_RADIUS1 * 2)
                            monitor_debug = {"top": top, "left": left, "width": width, "height": height}

                            debug_img = np.array(sct.grab(monitor_debug))
                            # debug_img_bgr = debug_img[:, :, :3]  # 去掉透明通道
                            debug_img_bgr = np.ascontiguousarray(debug_img[:, :, :3], dtype=np.uint8)
                            # debug_img_bgr = debug_img[:, :, :3].copy()

                            # 绘图
                            dot_x = int(x - left)
                            dot_y = int(y - top)
                            cv2.circle(debug_img_bgr, (dot_x, dot_y), 5, (0, 0, 255), -1)
                            cv2.circle(debug_img_bgr, (dot_x, dot_y), 6, (255, 255, 255), 1)


                            # 文件名：时间_Trigger.png
                            file_name = f"{safe_ts}_Trigger.png"
                            save_path = os.path.join(IMG_DIR_TRIGGER, file_name)
                            # ok = cv2.imwrite(save_path, debug_img_bgr)

                            ok = imwrite_unicode(save_path, debug_img_bgr)
                            if not ok:
                                log_event(
                                    f"[Save Trigger Failed] {save_path} | "
                                    f"shape={debug_img_bgr.shape}"
                                )
                            # log_event(f"[Debug] 触发截图已保存: {file_name}")
                        except Exception as e:
                            log_event(f"[Save Trigger Error] {e}")

                    if not is_target_btn:
                        continue

                    # --- 以下是 OCR 流程 (保持不变) ---
                    try:
                        roi_w = int(win_w / 3)
                        roi_h = int(win_h / 3)
                        monitor_base = {
                            "top": int(rect[1] + (win_h - roi_h) // 2),
                            "left": int(rect[0] + (win_w - roi_w) // 2),
                            "width": roi_w, "height": roi_h
                        }
                        base_raw = np.array(sct.grab(monitor_base))
                        step = 5
                        baseline_img = base_raw[::step, ::step, :3]
                    except Exception as e:
                        continue

                    if not self._wait_for_page_change(sct, hwnd, baseline_img, timeout=2.0):
                        continue

                    if self._wait_for_page_stable_full(sct, hwnd):
                        current_foreground_hwnd = win32gui.GetForegroundWindow()
                        if current_foreground_hwnd != hwnd:
                            log_event(f"[Aborted] 检测到窗口焦点丢失 (用户切换了软件)，放弃本次 OCR")
                            continue

                        # if win32gui.IsIconic(hwnd):
                        #     log_event(f"[Aborted] 目标窗口已最小化，放弃本次 OCR")
                        #     continue

                        roi_data_list = self._grab_roi_images_full(sct, hwnd)
                        if roi_data_list:
                            task_payload = {
                                "timestamp": datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                                "regions": roi_data_list
                            }
                            ANALYSIS_QUEUE.put(task_payload)
                            log_event(f"[Capture] 推送分析队列...")
    def _analysis_worker(self):
        log_event("[Analyzer] OCR 引擎加载中...")
        ocr_engine = RapidOCR(intra_op_num_threads=1, inter_op_num_threads=1)

        while self.running:
            try:
                task = ANALYSIS_QUEUE.get(timeout=1)
                regions = task['regions']
                ts = task['timestamp']

                # 将时间戳转换为适合文件名的格式 (去掉空格和冒号)
                safe_ts = ts.replace(":", "-").replace(" ", "_")

                log_msg = f"=== OCR分析结果 ({ts}) ===\n"

                for region_name, img_np in regions:

                    # === [新增] 保存 OCR 识别所用的源图片 ===
                    try:
                        # 文件名：时间_区域名.png
                        file_name = f"{safe_ts}_{region_name}.png"
                        save_path = os.path.join(IMG_DIR_OCR, file_name)
                        # ok = cv2.imwrite(save_path, img_np)

                        ok = imwrite_unicode(save_path, img_np)
                        if not ok:
                            log_event(
                                f"[Save OCR Failed] {save_path} | "
                                f"shape={img_np.shape if img_np is not None else None} "
                                f"dtype={img_np.dtype if img_np is not None else None}"
                            )
                        else:
                            log_event(f"[Save OCR OK] {save_path}")
                        # log_buffer += f" [Saved] {file_name}\n"
                    except Exception as e:
                        log_event(f"[Save OCR Error] {e}")

                    try:
                        results, _ = ocr_engine(img_np)
                        if results:
                            for i, item in enumerate(results):
                                box, text, score = item
                                log_msg += f"[{region_name}] {text}\n"
                        else:
                            log_msg += f"[{region_name}] 无内容\n"
                    except:
                        pass

                log_event(log_msg.strip())

            except queue.Empty:
                continue
            except Exception as e:
                log_event(f"[Analyzer Error] {e}")

    # --- 辅助函数 ---
    def _wait_for_page_change(self, sct, hwnd, baseline_img, timeout=2.0):
        try:
            rect = win32gui.GetWindowRect(hwnd)
            win_w = rect[2] - rect[0]
            win_h = rect[3] - rect[1]
            roi_w = int(win_w / 3)
            roi_h = int(win_h / 3)
            monitor = {
                "top": int(rect[1] + (win_h - roi_h) // 2),
                "left": int(rect[0] + (win_w - roi_w) // 2),
                "width": roi_w, "height": roi_h
            }
            start_time = time.time()
            step = 5
            while time.time() - start_time < timeout:
                curr_raw = np.array(sct.grab(monitor))
                curr_small = curr_raw[::step, ::step, :3]
                if baseline_img.shape != curr_small.shape: return True
                try:
                    diff = np.mean(np.abs(baseline_img.astype(int) - curr_small.astype(int)))
                except:
                    return True
                if diff >= 6.0: return True
                time.sleep(0.1)
            return False
        except:
            return False

    def _get_target_window_info(self, x, y):
        try:
            hwnd = win32gui.WindowFromPoint((int(x), int(y)))
            while win32gui.GetParent(hwnd):
                hwnd = win32gui.GetParent(hwnd)
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            name = psutil.Process(pid).name().lower()
            if TARGET_PROCESS_KEYWORD in name:
                return hwnd, name
            return None, None
        except:
            return None, None

    def _check_trigger_icon(self, sct, x, y, hwnd):
        if self.template_image is None: return False
        left = max(0, int(x - 1.25 * ICON_SEARCH_RADIUS))
        top = max(0, int(y - 0.9 * ICON_SEARCH_RADIUS))
        width = int(ICON_SEARCH_RADIUS * 2.5)
        height = int(ICON_SEARCH_RADIUS * 1.8)
        monitor = {"top": top, "left": left, "width": width, "height": height}
        try:
            img = np.array(sct.grab(monitor))
            gray = cv2.cvtColor(img, cv2.COLOR_BGRA2GRAY)
            return self._match_template_logic(gray, x, y, left, top)
        except:
            return False

    def _match_template_logic(self, region_gray, mouse_x_global, mouse_y_global, roi_x_global, roi_y_global):
        region_h, region_w = region_gray.shape[:2]
        mouse_x_local = region_w // 2
        mouse_y_local = region_h // 2
        max_t_w = int(self.template_width * 2)
        max_t_h = int(self.template_height * 0.9)
        padding = 20
        roi_x1 = max(0, mouse_x_local - max_t_w // 2 - padding)
        roi_y1 = max(0, mouse_y_local - max_t_h // 2 - padding)
        roi_x2 = min(region_w, mouse_x_local + max_t_w // 2 + padding)
        roi_y2 = min(region_h, mouse_y_local + max_t_h // 2 + padding)
        roi_gray = region_gray[roi_y1:roi_y2, roi_x1:roi_x2]
        if roi_gray.shape[0] < self.template_height * 0.5: return False
        best_score = -1.0
        best_rect = None
        scales = [1.0, 1.14, 1.35, 0.97, 0.95, 0.94]
        for scale in scales:
            t_w = int(self.template_width * scale)
            t_h = int(self.template_height * scale)
            if t_w > roi_gray.shape[1] or t_h > roi_gray.shape[0]: continue
            try:
                resized = cv2.resize(self.template_image, (t_w, t_h))
                res = cv2.matchTemplate(roi_gray, resized, cv2.TM_CCOEFF_NORMED)
                _, max_val, _, max_loc = cv2.minMaxLoc(res)
                if max_val > best_score:
                    best_score = max_val
                    best_rect = (max_loc[0], max_loc[1], t_w, t_h)
                if best_score > 0.92: break
            except:
                continue
        print("best_score", best_score)
        if best_score >= ICON_THRESHOLD and best_rect is not None:
            rx, ry, rw, rh = best_rect
            final_x = rx + roi_x1
            final_y = ry + roi_y1
            pad = 20
            hit_x = (final_x - pad) <= mouse_x_local <= (final_x + rw + pad)
            hit_y = (final_y - pad) <= mouse_y_local <= (final_y + rh + pad)

            cv2.rectangle(
                region_gray,
                (final_x, final_y),
                (final_x + rw, final_y + rh),
                255, 2
            )
            cv2.imwrite("debug_match.png", region_gray)

            if hit_x and hit_y:
                log_event("图标目标匹配成功")
                return True
        return False

    def _wait_for_page_stable_full(self, sct, hwnd):
        try:
            rect = win32gui.GetWindowRect(hwnd)
            win_w = rect[2] - rect[0]
            win_h = rect[3] - rect[1]
            roi_w = int(win_w / 3)
            roi_h = int(win_h / 3)
            monitor = {
                "top": int(rect[1] + (win_h - roi_h) // 2),
                "left": int(rect[0] + (win_w - roi_w) // 2),
                "width": roi_w, "height": roi_h
            }
            start_time = time.time()
            step = 5
            consecutive_stable = 0
            try:
                prev_raw = np.array(sct.grab(monitor))
                prev_small = prev_raw[::step, ::step, :3]
            except:
                return False
            while time.time() - start_time < MAX_WAIT_TIME:
                time.sleep(STABILITY_CHECK_INTERVAL)
                try:
                    curr_raw = np.array(sct.grab(monitor))
                    curr_small = curr_raw[::step, ::step, :3]
                    diff = np.mean(np.abs(prev_small.astype(int) - curr_small.astype(int)))
                    if diff < 0.5:
                        consecutive_stable += 1
                        if consecutive_stable >= 2: return True
                    else:
                        consecutive_stable = 0
                    prev_small = curr_small
                except:
                    break
            return True
        except:
            return True

    def _grab_roi_images_full(self, sct, hwnd):
        try:
            rect = win32gui.GetWindowRect(hwnd)
            win_x, win_y = rect[0], rect[1]
            current_width = rect[2] - rect[0]
            current_height = rect[3] - rect[1]
            results = []
            for region in REGIONS:
                scale_x = current_width / REFERENCE_WIDTH
                scale_y = current_height / REFERENCE_HEIGHT
                x1 = int(region["x1"] * scale_x)
                y1 = int(region["y1"] * scale_y)
                x2 = int(region["x2"] * scale_x)
                y2 = int(region["y2"] * scale_y)
                roi_w = x2 - x1
                roi_h = y2 - y1
                if roi_w <= 0 or roi_h <= 0: continue
                monitor = {
                    "top": int(win_y + y1), "left": int(win_x + x1),
                    "width": int(roi_w), "height": int(roi_h)
                }
                try:
                    img_bgra = np.array(sct.grab(monitor))
                    img_bgr = img_bgra[:, :, :3]
                    height, width = img_bgr.shape[:2]
                    if width > 800:
                        scale = 800 / width
                        img_bgr = cv2.resize(img_bgr, (int(width * scale), int(height * scale)))
                    results.append((region["name"], img_bgr))
                except:
                    pass
            return results
        except:
            return []


if __name__ == "__main__":
    app = UltraLightMonitor()
    while True:
        time.sleep(1)
