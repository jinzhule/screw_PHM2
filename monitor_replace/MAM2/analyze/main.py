from core.config import load_config
from core.analyzer import LogAnalyzer
from core.exporter import export_to_csv


def main():
    # 1. 加载配置
    config = load_config()

    # 2. 实例化并执行分析
    analyzer = LogAnalyzer(config)
    analysis_results = analyzer.analyze()

    # 3. 导出结果
    csv_path = config.get("output_csv_path", "output/analysis_result.csv")
    export_to_csv(csv_path, analysis_results)


if __name__ == "__main__":
    main()
    input("\n解析完成，按 Enter 键退出...")