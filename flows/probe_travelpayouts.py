"""Travelpayouts 往返缓存接口验证入口。

用途：单次请求参考项目既有 Data API；仅核对缓存数量，不产生有效报价或通知。
配置：config.yaml、common.env；令牌仅通过 TRAVELPAYOUTS_TOKEN 配置。
参数：--origin、--destination 为必填城市码；--departure、--returning 为必填
ISO 日期；--config-file 可选，默认 config.yaml。
示例：python -m flows.probe_travelpayouts --origin BJS --destination TYO
      --departure 2027-02-01 --returning 2027-02-08
输出：output/interface-probes/ 诊断，logs/probe_travelpayouts.log 轮转日志。
退出：0 表示收到缓存响应（含空缓存），1 表示缺令牌或接口失败，2 表示参数错误。
"""
import argparse
from datetime import date

from flows.modules.config_loader import load_context
from flows.workflows.interface_probe import run_cache_probe
from logging_config import setup_logger


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config-file", default="config.yaml")
    parser.add_argument("--origin", required=True)
    parser.add_argument("--destination", required=True)
    parser.add_argument("--departure", required=True, type=date.fromisoformat)
    parser.add_argument("--returning", required=True, type=date.fromisoformat)
    args = parser.parse_args()
    context = load_context(args.config_file)
    setup_logger("probe_travelpayouts", context.root, context.settings.log_level)
    try:
        report, path = run_cache_probe(context, args.origin, args.destination, args.departure, args.returning)
    except ValueError as exc:
        parser.error(str(exc))
    print(f"{report['state']} · verified=false · {path}")
    return 0 if report["state"] in ("cache_response", "cache_empty") else 1


if __name__ == "__main__":
    raise SystemExit(main())
