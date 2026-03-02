import queue
import time
import threading
import cv2
import numpy as np
import win32gui
import win32process
import psutil
from pynput import mouse
import mss
import uiautomation as auto
from datetime import datetime
import os

from core.config import (
    TARGET_PROCESS_KEYWORD, REFERENCE_WIDTH, REFERENCE_HEIGHT,
    ICON_THRESHOLD, REGIONS, ICON_SEARCH_RADIUS, ICON_SEARCH_RADIUS1,
    STABILITY_CHECK_INTERVAL, MAX_WAIT_TIME, IMG_DIR_TRIGGER
)
from core.logger import log_event
from core.utils import get_resource_path, imwrite_unicode
from core.ocr_engine import start_ocr_worker

RAW_EVENT_QUEUE = queue.Queue()
ANALYSIS_QUEUE = queue.Queue()


class UltraLightMonitor:
    def __init__(self):
        self.running = True
        self.icon_template_path = get_resource_path('target_sample2.png')
        self.template_image = None
        self.template_height = 0
        self.template_width = 0

        if os.path.exists(self.icon_template_path):
            try:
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

        self.analyzer_thread = threading.Thread(
            target=start_ocr_worker, args=(ANALYSIS_QUEUE, self), daemon=True
        )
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
        with auto.UIAutomationInitializerInThread():
            with mss.mss() as sct:
                while self.running:
                    try:
                        x, y, click_time = RAW_EVENT_QUEUE.get(timeout=0.5)
                    except queue.Empty:
                        continue

                    hwnd, app_name = self._get_target_window_info(x, y)
                    if not hwnd:
                        continue

                    real_control_name = ""
                    try:
                        element = auto.ControlFromCursor()
                        if element:
                            real_control_name = element.Name
                            if not real_control_name:
                                real_control_name = f"Class:{element.ClassName}"
                    except Exception:
                        real_control_name = "Unknown"

                    if not real_control_name:
                        real_control_name = "Unknown Control"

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

                    is_target_btn = self._check_trigger_icon(sct, x, y, hwnd)

                    if is_target_btn:
                        try:
                            left = max(0, int(x - 1.25 * ICON_SEARCH_RADIUS1))
                            top = max(0, int(y - 0.9 * ICON_SEARCH_RADIUS1))
                            width = int(ICON_SEARCH_RADIUS1 * 2)
                            height = int(ICON_SEARCH_RADIUS1 * 2)
                            monitor_debug = {"top": top, "left": left, "width": width, "height": height}

                            debug_img = np.array(sct.grab(monitor_debug))
                            debug_img_bgr = np.ascontiguousarray(debug_img[:, :, :3], dtype=np.uint8)

                            dot_x = int(x - left)
                            dot_y = int(y - top)
                            cv2.circle(debug_img_bgr, (dot_x, dot_y), 5, (0, 0, 255), -1)
                            cv2.circle(debug_img_bgr, (dot_x, dot_y), 6, (255, 255, 255), 1)

                            file_name = f"{safe_ts}_Trigger.png"
                            save_path = os.path.join(IMG_DIR_TRIGGER, file_name)

                            ok = imwrite_unicode(save_path, debug_img_bgr)
                            if not ok:
                                log_event(f"[Save Trigger Failed] {save_path} | shape={debug_img_bgr.shape}")
                        except Exception as e:
                            log_event(f"[Save Trigger Error] {e}")

                    if not is_target_btn:
                        continue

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
                            log_event(f"[Aborted] 检测到窗口焦点丢失，放弃本次 OCR")
                            continue

                        roi_data_list = self._grab_roi_images_full(sct, hwnd)
                        if roi_data_list:
                            task_payload = {
                                "timestamp": datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                                "regions": roi_data_list
                            }
                            ANALYSIS_QUEUE.put(task_payload)
                            log_event(f"[Capture] 推送分析队列...")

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