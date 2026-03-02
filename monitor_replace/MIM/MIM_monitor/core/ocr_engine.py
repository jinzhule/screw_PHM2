import os
import queue
from rapidocr_onnxruntime import RapidOCR
from core.config import IMG_DIR_OCR
from core.logger import log_event
from core.utils import imwrite_unicode

def start_ocr_worker(analysis_queue, app_instance):
    log_event("[Analyzer] OCR 引擎加载中...")
    ocr_engine = RapidOCR(intra_op_num_threads=1, inter_op_num_threads=1)

    while app_instance.running:
        try:
            task = analysis_queue.get(timeout=1)
            regions = task['regions']
            ts = task['timestamp']

            safe_ts = ts.replace(":", "-").replace(" ", "_")
            log_msg = f"=== OCR分析结果 ({ts}) ===\n"

            for region_name, img_np in regions:
                try:
                    file_name = f"{safe_ts}_{region_name}.png"
                    save_path = os.path.join(IMG_DIR_OCR, file_name)

                    ok = imwrite_unicode(save_path, img_np)
                    if not ok:
                        log_event(f"[Save OCR Failed] {save_path}")
                    else:
                        log_event(f"[Save OCR OK] {save_path}")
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