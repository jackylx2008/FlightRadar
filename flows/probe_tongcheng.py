"""同程已知往返日历 HTTP 验证入口。

用途：单次 GET 核实归档源码中的 RT 接口，不产生有效报价，不写数据库或通知。
配置：读取 config.yaml 与 common.env，沿用统一日志与项目根目录。
参数：--origin、--destination 为必填渠道城市码；--departure、--returning
为必填 ISO 日期；--config-file 可选，默认 config.yaml。
示例：python -m flows.probe_tongcheng --origin BJS --destination TYO
      --departure 2027-02-01 --returning 2027-02-08
输出：诊断写入 output/interface-probes/，轮转日志写入 logs/probe_tongcheng.log。
退出：收到未核验 JSON 时为 0，受限或请求失败时为 1；参数错误时为 2。
"""
import argparse
from datetime import date

from flows.modules.config_loader import load_context
from flows.workflows.interface_probe import run_probe
from logging_config import setup_logger


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config-file", default="config.yaml")
    parser.add_argument("--origin", required=True)
    parser.add_argument("--destination", required=True)
    parser.add_argument("--departure", type=date.fromisoformat, required=True)
    parser.add_argument("--returning", type=date.fromisoformat, required=True)
    args = parser.parse_args()
    context = load_context(args.config_file)
    setup_logger("probe_tongcheng", context.root, context.settings.log_level)
    try:
        report, path = run_probe(context, args.origin, args.destination, args.departure, args.returning)
    except ValueError as exc:
        parser.error(str(exc))
    print(f"{report['state']} · verified=false · {path}")
    return 0 if report["state"] == "response_unverified" else 1


if __name__ == "__main__":
    raise SystemExit(main())
