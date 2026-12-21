"""中心服务入口。

用途：启动 HTTP API、Web 管理与持久化任务调度，不自动打开浏览器。
配置：config.yaml 保存运行参数，common.env 保存本机环境及密钥。
参数：--config-file 可指定配置文件，默认 config.yaml；无必填参数。
示例：python -m flows.server --config-file config.yaml
输出：数据库写入配置目录下 data/，轮转日志写入 logs/server.log。
"""
import uvicorn

from flows.modules.entry import context_for, server_config

if __name__ == "__main__":
    uvicorn.Server(server_config(context_for("server", __doc__))).run()
