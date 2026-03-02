# test12 改进版本 - 逻辑精简提速版
# 模块1: 点击 -> 等变化 -> OCR (去除了等待稳定)
# 模块2: 点击 -> OCR (去除了3秒延迟)
# 模块3: 点击 -> 记录
# 2026/2/4 可用，三模板模式
import os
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
import sys
from rapidocr_onnxruntime import RapidOCR
import uiautomation as auto

os.environ["OMP_NUM_THREADS"] = "1"

# =============================================================================
# === 配置区 ===
# =============================================================================
RAW_EVENT_QUEUE = queue.Queue()
ANALYSIS_QUEUE = queue.Queue()

TARGET_PROCESS_KEYWORD = "photos"

REFERENCE_WIDTH = 1919
REFERENCE_HEIGHT = 1032

# OCR 区域定义 (保留原有定义)
REGION_1 = {"name": "区域1", "x1": 319, "y1": 373, "x2": 576, "y2": 705}
REGION_2 = {"name": "区域2", "x1": 576, "y1": 373, "x2": 848, "y2": 705}
REGIONS = [REGION_1, REGION_2]

# 模板匹配配置
ICON_THRESHOLD = 0.75
ICON_SEARCH_RADIUS = 200
ICON_SEARCH_RADIUS1 = 300
STABILITY_CHECK_INTERVAL = 0.2

# 自定义路径
CUSTOM_BASE_PATH = r"E:\project\jiankong\BGSF_jiankong_and_fenxi"
LOG_DIR = os.path.join(CUSTOM_BASE_PATH, "Logs")
IMG_DIR_TRIGGER = os.path.join(CUSTOM_BASE_PATH, "Images_Trigger")
IMG_DIR_OCR = os.path.join(CUSTOM_BASE_PATH, "Images_OCR")
LOG_TXT_FILE = os.path.join(LOG_DIR, "monitor_log.txt")
# 【修改】删除了独立的 REPORT_TXT_FILE 路径定义

# 确保所有文件夹都存在
os.makedirs(LOG_DIR, exist_ok=True)
os.makedirs(IMG_DIR_TRIGGER, exist_ok=True)
os.makedirs(IMG_DIR_OCR, exist_ok=True)

# 模板文件路径配置
TEMPLATE_PATHS = {
    # --- 原有模板 ---
    "参数设置": os.path.normpath(os.path.join(CUSTOM_BASE_PATH, '参数设置.png')),
    "电批1使用次数": os.path.normpath(os.path.join(CUSTOM_BASE_PATH, '电批1使用次数1.png')),
    "电批2使用次数": os.path.normpath(os.path.join(CUSTOM_BASE_PATH, '电批2使用次数1.png')),
    "更换电批1批头": os.path.normpath(os.path.join(CUSTOM_BASE_PATH, '更换电批1批头1.png')),
    "更换电批2批头": os.path.normpath(os.path.join(CUSTOM_BASE_PATH, '更换电批2批头1.png')),

    # --- 【新增】防呆按钮模板 ---
    "必点按钮1": os.path.normpath(os.path.join(CUSTOM_BASE_PATH, '电批露出长度图像处理.png')),
    "必点按钮2": os.path.normpath(os.path.join(CUSTOM_BASE_PATH, 'Y9调_电批露出长度图像处理.png')),
}


# =============================================================================
# === 辅助日志函数 ===
# =============================================================================
def log_event(message, override_timestamp=None):
    """写入日志文件和控制台（统一加时间戳）"""
    try:
        if override_timestamp:
            ts_str = override_timestamp
        else:
            ts_str = datetime.now().strftime('%Y/%m/%d %H:%M:%S.%f')[:-3]

        # 【修改】去除了 if message.startswith("["): 的判断，强制在行首添加统一时间戳
        line = f"[{ts_str}] {message}"

        print(line)
        with open(LOG_TXT_FILE, 'a', encoding='utf-8') as f:
            f.write(line + '\n')
    except:
        pass


def report_event(message, override_timestamp=None):
    """写入报告（已合并到主日志，去重）"""
    # 【修改】不再写入独立的 report.txt，不再添加 [Report] 前缀，直接调用基础日志函数
    log_event(message, override_timestamp)



def imwrite_unicode(path, img):
    """支持中文路径的图像保存"""
    ext = os.path.splitext(path)[1]
    success, encoded_img = cv2.imencode(ext, img)
    if success:
        encoded_img.tofile(path)
    return success


# =============================================================================
# === 模板管理类 ===
# =============================================================================
class TemplateManager:
    """管理所有模板的加载和匹配"""

    def __init__(self):
        self.templates = {}
        self._load_all_templates()

    def _load_all_templates(self):
        """加载所有模板图像"""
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
                        log_event(f"[Template] 加载成功: {template_name}")
                    else:
                        log_event(f"[Template Error] 解码失败: {template_name}")
                except Exception as e:
                    log_event(f"[Template Error] {template_name} - {e}")
            else:
                log_event(f"[Template Warning] 文件不存在: {template_name}")

    def find_icon_v2(self, region_gray, template_name, search_radius=200):
        """
        [修复版] 在灰度图像中搜索模板图标
        """
        # 1. 检查模板是否存在
        try:
            if template_name not in self.templates:
                return False, None, None, 0.0
        except Exception as e:
            print("错误1", e)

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

                if t_w > region_w or t_h > region_h:
                    continue

                try:
                    resized = cv2.resize(template_img, (t_w, t_h))
                    res = cv2.matchTemplate(region_gray, resized, cv2.TM_CCOEFF_NORMED)
                    _, max_val, _, max_loc = cv2.minMaxLoc(res)

                    if max_val > best_score:
                        best_score = max_val
                        best_loc = max_loc

                    if best_score > 0.92:
                        break
                except:
                    continue

            # 2. 匹配成功
            if best_score >= ICON_THRESHOLD and best_loc is not None:
                return True, best_loc[0], best_loc[1], best_score

            # 3. 匹配失败
            return False, None, None, best_score

        except Exception as e:
            # 4. 发生未知异常
            print(f"find_icon 异常: {e}")
            return False, None, None, 0.0


# =============================================================================
# === 核心监控类 ===
# =============================================================================
class UltraLightMonitor:
    def __init__(self):
        self.running = True
        self.template_manager = TemplateManager()

        self.analyzer_thread = threading.Thread(target=self._analysis_worker, daemon=True)
        self.analyzer_thread.start()

        self.capture_thread = threading.Thread(target=self._capture_worker, daemon=True)
        self.capture_thread.start()

        self.listener = mouse.Listener(on_click=self._on_click_fast)
        self.listener.start()

        log_event("[System] 全局点击监控已启动...")

    def _on_click_fast(self, x, y, button, pressed):
        if not pressed:
            return
        RAW_EVENT_QUEUE.put_nowait((x, y, time.time()))

    def _capture_worker(self):
        """主捕获线程"""
        with auto.UIAutomationInitializerInThread():
            with mss.mss() as sct:
                while self.running:
                    try:
                        x, y, click_time = RAW_EVENT_QUEUE.get(timeout=0.5)
                    except queue.Empty:
                        continue

                    # 1. 验证目标窗口
                    hwnd, app_name = self._get_target_window_info(x, y)
                    if not hwnd:
                        continue

                    # 2. 获取点击位置的控件信息
                    real_control_name = ""
                    try:
                        element = auto.ControlFromCursor()
                        if element:
                            real_control_name = element.Name
                            if not real_control_name:
                                real_control_name = f"Class:{element.ClassName}"
                    except:
                        real_control_name = "Unknown Control"

                    if not real_control_name:
                        real_control_name = "Unknown"

                    # 3. 记录点击日志
                    self._log_click_event(hwnd, x, y, click_time, app_name, real_control_name)

                    # 4. === 触发模块检查 ===

                    # 4a. 模块1: 参数设置 (OCR)
                    module1_triggered = self._check_module1_trigger(sct, x, y, hwnd)

                    # 4b. 模块2: 更换电批 (无延迟 + OCR)
                    module2_type = self._check_module2_trigger(sct, x, y, hwnd)

                    # 4c. 模块3: 防呆按钮 (仅记录)
                    self._check_pokeyoke_trigger(sct, x, y)

                    # 5. 执行逻辑
                    if module1_triggered:
                        # 模块1逻辑：点击 -> 等变化 -> 搜 -> OCR
                        self._execute_module1(sct, hwnd)

                    if module2_type:
                        # [修改] 模块2逻辑：点击 -> 搜 -> OCR (立即执行)
                        self._execute_module2(sct, hwnd, module2_type)

    def _log_click_event(self, hwnd, x, y, click_time, app_name, control_name):
        """记录点击事件日志"""
        try:
            window_title = win32gui.GetWindowText(hwnd)
            rect = win32gui.GetWindowRect(hwnd)
            # win_x, win_y = rect[0], rect[1] # Unused
            # win_w, win_h = rect[2] - rect[0], rect[3] - rect[1] # Unused

            abs_x, abs_y = int(x), int(y)

            log_msg = (
                f"click @ Absolutely({abs_x}, {abs_y}) | "
                f"Window: {window_title} | App: {app_name} | Control: {control_name}"
            )
            log_event(log_msg, datetime.fromtimestamp(click_time).strftime('%Y/%m/%d %H:%M:%S.%f')[:-3])
        except Exception as e:
            log_event(f"[Log Error] {e}")

    # =========================================================================
    # === 模块检测函数 ===
    # =========================================================================

    def _check_module1_trigger(self, sct, x, y, hwnd):
        """【模块1】检查是否点击了'参数设置'"""
        return self._generic_icon_check(sct, x, y, ["参数设置"], "[Module1] 参数设置触发成功")

    def _check_module2_trigger(self, sct, x, y, hwnd):
        """【模块2】检查是否点击了'更换电批'"""
        result_name = self._generic_icon_check(sct, x, y, ["更换电批1批头", "更换电批2批头"], None)
        if result_name:
            log_event(f"[Module2] {result_name} 触发成功")
        return result_name

    def _check_pokeyoke_trigger(self, sct, x, y):
        """
        【模块3】防呆按钮检测
        """
        target_buttons = ["必点按钮1", "必点按钮2"]
        result_name = self._generic_icon_check_3(sct, x, y, target_buttons, None)

        if result_name:
            # 记录到报告文件 (Report.txt)
            log_msg = f"操作记录: 点击了 {result_name}"
            report_event(log_msg)
            return True
        return False

    def _generic_icon_check(self, sct, x, y, template_names, success_msg):
        """通用的图标点击检测逻辑"""
        left = max(0, int(x - ICON_SEARCH_RADIUS))
        top = max(0, int(y - ICON_SEARCH_RADIUS))
        width = int(ICON_SEARCH_RADIUS * 2.5)
        height = int(ICON_SEARCH_RADIUS * 1.8)
        monitor = {"top": top, "left": left, "width": width, "height": height}

        try:
            img = np.array(sct.grab(monitor))
            gray = cv2.cvtColor(img, cv2.COLOR_BGRA2GRAY)

            for name in template_names:
                if self.template_manager.templates.get(name) is None:
                    continue


                found, tx, ty, score = self.template_manager.find_icon_v2(gray, name)

                if found:
                    template = self.template_manager.templates[name]
                    t_w = template['width']
                    t_h = template['height']
                    mouse_local_x = int(x - left)
                    mouse_local_y = int(y - top)
                    pad = 20

                    if (tx - pad) <= mouse_local_x <= (tx + t_w + pad) and \
                            (ty - pad) <= mouse_local_y <= (ty + t_h + pad):
                        if success_msg: log_event(success_msg)
                        return name
        except Exception as e:
            log_event(f"[Trigger Check Error] {e}")
        return None

    def _generic_icon_check_3(self, sct, x, y, template_names, success_msg):
        """
        【模块3专用 - 精细调参版】
        """
        LOOK_LEFT_OFFSET = 500
        LOOK_TOP_OFFSET = 100

        ROI_WIDTH = 800
        ROI_HEIGHT = 200

        left = max(0, int(x - LOOK_LEFT_OFFSET))
        top = max(0, int(y - LOOK_TOP_OFFSET))

        monitor = {"top": top, "left": left, "width": ROI_WIDTH, "height": ROI_HEIGHT}

        try:
            img = np.array(sct.grab(monitor))
            gray = cv2.cvtColor(img, cv2.COLOR_BGRA2GRAY)

            for name in template_names:
                if self.template_manager.templates.get(name) is None:
                    continue

                found, tx, ty, score = self.template_manager.find_icon_v2(gray, name)

                if found:
                    template = self.template_manager.templates[name]
                    t_w = template['width']
                    t_h = template['height']

                    icon_global_x = left + tx
                    icon_global_y = top + ty

                    EXTEND_CLICK_AREA_RIGHT = 10

                    VERTICAL_PAD = 5
                    HORIZONTAL_PAD = 5
                    valid_x_min = icon_global_x - HORIZONTAL_PAD
                    valid_x_max = icon_global_x + t_w + EXTEND_CLICK_AREA_RIGHT

                    valid_y_min = icon_global_y - VERTICAL_PAD
                    valid_y_max = icon_global_y + t_h + VERTICAL_PAD

                    if valid_x_min <= x <= valid_x_max and valid_y_min <= y <= valid_y_max:
                        if success_msg: log_event(success_msg)
                        return name

        except Exception as e:
            log_event(f"[Module3 Check Error] {e}")
        return None
    def _execute_module1(self, sct, hwnd):
        """
        【模块1】参数设置
        链路: 点击 -> 等待变化 -> 搜 -> OCR
        """
        log_event("[Module1] 开始执行识别流程...")
        time.sleep(1.0)

        # 3. 检查焦点
        current_foreground_hwnd = win32gui.GetForegroundWindow()
        if current_foreground_hwnd != hwnd:
            log_event("[Module1] 窗口焦点丢失，放弃识别")
            return

        # 4. 搜索位置并OCR
        log_event("[Module1] 开始搜索电批位置...")
        battery_locations = self._find_battery_locations(sct, hwnd)
        self._ocr_and_record_batteries(sct, hwnd, battery_locations, "模块1")

    def _execute_module2(self, sct, hwnd, module2_type):
        """
        【模块2】更换电批
        链路: 点击 -> 立即搜 -> OCR
        """
        log_event(f"[Module2] 立即执行识别流程: {module2_type}...")

        # 1. 检查焦点
        current_foreground_hwnd = win32gui.GetForegroundWindow()
        if current_foreground_hwnd != hwnd:
            log_event("[Module2] 窗口焦点丢失，放弃识别")
            return

        # 2. 搜索位置并OCR
        log_event("[Module2] 开始搜索电批位置...")
        battery_locations = self._find_battery_locations(sct, hwnd)
        self._ocr_and_record_batteries(sct, hwnd, battery_locations, f"模块2-{module2_type}")

    # =========================================================================
    # === 基础工具函数 ===
    # =========================================================================

    def _capture_baseline(self, sct, hwnd):
        """捕获基准图像"""
        try:
            rect = win32gui.GetWindowRect(hwnd)
            win_w = rect[2] - rect[0]
            win_h = rect[3] - rect[1]
            roi_w = int(win_w / 3)
            roi_h = int(win_h / 3)
            monitor_base = {
                "top": int(rect[1] + (win_h - roi_h) // 2),
                "left": int(rect[0] + (win_w - roi_w) // 2),
                "width": roi_w, "height": roi_h
            }
            base_raw = np.array(sct.grab(monitor_base))
            step = 5
            return base_raw[::step, ::step, :3]
        except:
            return None

    def _find_battery_locations(self, sct, hwnd):
        """搜索电批位置 (包含空间校验)"""
        try:
            rect = win32gui.GetWindowRect(hwnd)
            win_x, win_y = rect[0], rect[1]
            win_w = rect[2] - rect[0]
            win_h = rect[3] - rect[1]

            # 截取全屏窗口
            monitor = {"top": int(win_y), "left": int(win_x), "width": int(win_w), "height": int(win_h)}
            img = np.array(sct.grab(monitor))
            gray = cv2.cvtColor(img, cv2.COLOR_BGRA2GRAY)

            results = {}
            for battery_name in ["电批1使用次数", "电批2使用次数"]:
                if self.template_manager.templates.get(battery_name) is None:
                    results[battery_name] = None
                    continue

                res = self.template_manager.find_icon_v2(gray, battery_name)

                if not isinstance(res, (tuple, list)) or len(res) != 4:
                    log_event(f"[Critical Error] {battery_name} 返回值非法: {res}")
                    results[battery_name] = None
                    continue

                found, tx, ty, score = res
                # -------------------------------

                if found and score > 0.85:
                    global_x = win_x + tx
                    global_y = win_y + ty
                    results[battery_name] = (global_x, global_y, score)
                else:
                    results[battery_name] = None

            loc1 = results.get("电批1使用次数")
            loc2 = results.get("电批2使用次数")
            if loc1 and loc2:
                y1 = loc1[1]
                y2 = loc2[1]
                # if abs(y1 - y2) < 20:
                #     results["电批2使用次数"] = None
                # elif y2 < y1 + 30:
                #     results["电批2使用次数"] = None

            return results
        except Exception as e:
            import traceback
            log_event(f"[Search Error Detail]: {traceback.format_exc()}")
            return {"电批1使用次数": None, "电批2使用次数": None}

    def _ocr_and_record_batteries(self, sct, hwnd, battery_locations, source):
        """截取并推送OCR任务"""
        rect = win32gui.GetWindowRect(hwnd)
        window_right, window_bottom = rect[2], rect[3]

        for battery_name, location in battery_locations.items():
            if location is None: continue

            global_x, global_y, score = location
            offset_y = 0

            offset_x = 135
            roi_width = 120
            roi_height = 35

            roi_left = int(global_x + offset_x)
            roi_top = int(global_y + offset_y)

            # 边界检查
            if (roi_left + roi_width) > (window_right - 10) or (roi_top + roi_height) > (window_bottom - 5):
                report_event(f"{battery_name}: [显示不全]")
                continue

            monitor = {"top": roi_top, "left": roi_left, "width": roi_width, "height": roi_height}
            try:
                img_bgra = np.array(sct.grab(monitor))
                task_payload = {
                    "battery_name": battery_name,
                    "source": source,
                    "image": img_bgra[:, :, :3],
                    "timestamp": datetime.now().strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]
                }
                ANALYSIS_QUEUE.put(task_payload)
            except Exception as e:
                log_event(f"[OCR Push Error] {e}")

    def _analysis_worker(self):
        """OCR分析线程"""
        log_event("[Analyzer] OCR 引擎加载中...")
        ocr_engine = RapidOCR(intra_op_num_threads=1, inter_op_num_threads=1)

        while self.running:
            try:
                task = ANALYSIS_QUEUE.get(timeout=1)
                battery_name = task['battery_name']
                img_np = task['image']
                ts = task['timestamp']

                safe_ts = ts.replace(":", "-").replace(" ", "_")
                save_path = os.path.join(IMG_DIR_OCR, f"{safe_ts}_{battery_name}.png")
                imwrite_unicode(save_path, img_np)

                try:
                    results, _ = ocr_engine(img_np)
                    if results:
                        ocr_result = " ".join([item[1] for item in results])
                    else:
                        ocr_result = "无内容"
                except Exception as e:
                    ocr_result = f"OCR异常: {e}"

                report_event(f"{battery_name}: {ocr_result}")

            except queue.Empty:
                continue
            except Exception as e:
                log_event(f"[Analyzer Error] {e}")

    def _wait_for_page_change(self, sct, hwnd, baseline_img, timeout=2.0):
        """等待页面变化"""
        try:
            rect = win32gui.GetWindowRect(hwnd)
            monitor = self._get_center_monitor(rect)
            start_time = time.time()
            while time.time() - start_time < timeout:
                curr_raw = np.array(sct.grab(monitor))
                if np.mean(np.abs(baseline_img - curr_raw[::5, ::5, :3])) >= 0: return True
                time.sleep(0.3)
            return False
        except:
            return False

    def _get_center_monitor(self, rect):
        w = rect[2] - rect[0]
        h = rect[3] - rect[1]
        roi_w, roi_h = int(w / 3), int(h / 3)
        return {"top": int(rect[1] + (h - roi_h) // 2), "left": int(rect[0] + (w - roi_w) // 2), "width": roi_w,
                "height": roi_h}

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
    while True:
        time.sleep(1)