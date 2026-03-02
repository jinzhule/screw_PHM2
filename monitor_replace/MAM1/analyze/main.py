import traceback
from core.config import load_config
from core.logger import logger
from core.analyzer import Analyzer
from core.exporter import export_to_csv


def main():
    print("=" * 60)
    print("  Log Analysis Tool v4.0 (Logic: Preset/Sunday + DoubleClick)")
    print("=" * 60)

    try:
        # 1. 加载配置
        config = load_config()

        # 2. 初始化核心引擎并加载数据
        analyzer = Analyzer(config)
        if analyzer.load():
            # 3. 运行识别与匹配算法
            analyzer.detect_actions_and_drops()
            analyzer.match_logic()

            # 4. 生成报告数据
            report_data = analyzer.prepare_final_report()

            # 5. 导出文件
            export_to_csv(config["output_csv_path"], report_data)

            logger.info(f"Analysis Complete! Total records generated: {len(report_data)}")

    except Exception as e:
        logger.error(f"Fatal Error occurred: {e}")
        traceback.print_exc()


if __name__ == "__main__":
    main()
    input("\nPress Enter to exit...")