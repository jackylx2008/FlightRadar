"""开发单机入口。

用途：同进程启动中心与采集节点，使用开发数据库，通知强制为预览。
配置：config.yaml 保存运行参数，common.env 保存本机环境及密钥。
参数：--config-file 可指定独立开发配置，默认 config.yaml；无必填参数。
示例：python -m flows.standalone
输出：Web 地址默认 http://127.0.0.1:8765，数据库位于 data/，日志位于 logs/。
"""
import asyncio

from flows.modules.entry import context_for, standalone

if __name__ == "__main__":
    try:
        asyncio.run(standalone(context_for("standalone", __doc__)))
    except KeyboardInterrupt:
        pass
