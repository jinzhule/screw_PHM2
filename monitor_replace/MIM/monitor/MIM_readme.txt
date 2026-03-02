界面操作监控与 OCR 提取模块 (MIM 版本)

1. 程序简介
本程序用于在后台监听系统鼠标点击事件。当检测到用户在指定进程窗口内点击了特定图标时，程序会自动记录操作坐标，等待页面稳定后，截取预设的屏幕区域并进行 OCR 文本识别。所有操作日志、识别结果及截图均保存在本地。

2. 核心工作流程
2.1 动作监听：通过 pynput 监听全局鼠标点击动作。
2.2 窗口过滤：获取当前鼠标所在位置的窗口句柄，判断所属进程名是否包含目标关键字（默认为 photos）。
2.3 控件获取：使用 UIAutomation 获取鼠标当前位置的控件名称（Control Name）并记录。
2.4 模板匹配验证：在鼠标点击位置周围截取局部图像，与目标模板（target_sample2.png）进行 OpenCV 模板匹配。如果匹配成功，则判定触发有效，并保存触发瞬间的截图。
2.5 页面稳定检测：比对屏幕区域的像素变化，等待页面加载并稳定。
2.6 ROI 截取与 OCR：页面稳定后，根据配置的区域（REGIONS）及当前窗口的缩放比例截取图像，送入后台队列。
2.7 异步识别：独立的分析线程调用 RapidOCR 引擎提取文本，并将结果写入日志。

3. 目录与文件结构
程序运行后，会在配置的基础路径（CUSTOM_BASE_PATH）下自动创建以下文件和文件夹：
- Logs/catch.txt：主日志文件，记录点击坐标、窗口信息、匹配结果及 OCR 识别文本。
- Images_Trigger/：保存触发模板匹配成功瞬间的局部截图（带红圈标记点击位置）。
- Images_OCR/：保存送入 OCR 引擎进行识别的原始区域截图。
- config.json：程序的配置文件（若同级目录下不存在，程序首次运行会自动生成）。

4. 配置文件说明 (config.json)
- CUSTOM_BASE_PATH：本地文件保存的根目录（默认 E:\IAD1System）。
- TARGET_PROCESS_KEYWORD：被监控目标软件的进程名关键字。
- REFERENCE_SIZE：设定基准分辨率（width 和 height）。程序会根据当前目标窗口的实际大小与该基准的比例，动态计算 OCR 截取区域的坐标。
- ICON_THRESHOLD：模板匹配的判断阈值（如 0.75）。
- REGIONS：需要进行 OCR 识别的区域列表，需提供区域名称及基于基准分辨率的坐标 (x1, y1, x2, y2)。

5. 资源文件要求
程序同级目录（或打包后的内部资源目录）中必须包含用作比对的模板图片文件：target_sample2.png。

6. 依赖环境
Python 版本：3.8 及以上
主要依赖库：opencv-python, numpy, pywin32, psutil, pynput, mss, rapidocr-onnxruntime, uiautomation

7. 运行与打包说明
- 直接运行：执行 python main.py。
- 打包运行：代码中已包含 sys._MEIPASS 逻辑，支持通过 PyInstaller 打包为单文件 exe。打包时需将 target_sample2.png 作为数据文件（--add-data）添加至程序中。