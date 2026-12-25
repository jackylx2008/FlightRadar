# FlightRadar 群晖部署与 Mac 采集节点

[项目首页](../README.md) · [文档总目录](../docs/README.md) · [询价和飞书方案](../docs/01-需求与方案/询价技术路线与飞书手机推送.md)

群晖运行中心服务，负责 Web 管理、任务调度和数据库。Mac mini 独立运行采集节点，通过 HTTP 领取任务。以下命令从项目根目录执行。

| 文件 | 用途 |
| --- | --- |
| [compose.yaml](compose.yaml) | 部署 `flight-radar`，配置端口、环境、数据卷、重启策略及健康检查 |
| [Dockerfile](Dockerfile) | 从项目根目录构建 Python 3.13 镜像，以用户 `radar` 启动 `flows.server` |
| [worker.launchd.plist.example](worker.launchd.plist.example) | Mac 的后台采集启动模板，独立于群晖容器 |

**当前限制**　模板尚未在 DS1821+ 实机验收。中心健康只说明服务可以响应请求。自动实价查询和飞书手机提醒仍在开发中。

## 1. 首次部署群晖中心

1. 在群晖准备 Container Manager 和支持 `docker compose` 的终端。保留完整的项目目录结构，构建上下文为 `docker/` 的上一级目录。使用已有部署时沿用原 Compose 项目名，确保连接原数据卷。
2. 在群晖项目根目录准备本机 `common.env`。仅当文件不存在时复制[脱敏示例](../common.env.example)。

   ```bash
   test -f common.env || cp common.env.example common.env
   ```

3. 设置非空的 `API_TOKEN`，供网页和 Mac 节点访问。保持 `NOTIFICATION_DRY_RUN=true`。真实配置保留在设备本地，避免同步到其他设备。飞书 Webhook 只由群晖持有。
4. 确认主机端口 8765 可用并限制为可信网络访问。模板将容器监听地址设为 `0.0.0.0`，未提供 HTTPS。远程管理通过 VPN 或 HTTPS 反向代理进行。

```bash
docker compose -f docker/compose.yaml config --quiet
docker compose -f docker/compose.yaml up -d --build
docker compose -f docker/compose.yaml ps
curl -fsS http://127.0.0.1:8765/health
```

首次构建后等服务就绪再检查。健康端点应返回包含 `"status":"ok"` 的 JSON。浏览器访问 `http://群晖局域网地址:8765/`，将地址替换为实际 IP，填写访问令牌并确认策略列表可以加载。容器每 30 秒检查一次 `/health`，超时 5 秒，连续失败 3 次标记为不健康。

## 2. 连接 Mac mini

按[本地运行](../README.md#本地运行)准备 Mac 自己的虚拟环境和配置。只启动采集节点时无需启动单机服务。Mac 的 `common.env` 中设置以下三项。

| 配置 | 填写内容 |
| --- | --- |
| `SERVER_URL` | 群晖中心地址，例如 `http://192.168.1.20:8765`，替换成实际局域网地址 |
| `API_TOKEN` | 与群晖一致的令牌 |
| `NODE_ID` | 唯一的节点名称，例如 `mac-mini` |

```bash
.venv/bin/python -m flows.worker --config-file config.yaml
```

打开管理页面检查节点最后心跳。验证通过后再考虑后台自启。复制 launchd 模板，将工作目录和 Python 路径中的两处 `/absolute/path/to/project` 替换为 Mac 上的项目绝对路径。使用 LaunchAgent 时用户登录后才启动。若需开机未登录运行，应另行验证 LaunchDaemon 的执行用户、文件权限及网络。依赖桌面的采集能力还需要可用的图形会话。

## 3. 日常维护与数据保护

| Compose 卷名 | 容器内位置 | 保存内容 |
| --- | --- | --- |
| `radar-data` | `/data` | 正式库 `production.sqlite3` 及相关 SQLite 文件 |
| `radar-logs` | `/app/logs` | 中心轮转日志 `server.log` 等 |

正式 SQLite 只由群晖中心访问。不要将数据库放到同步文件夹，也不要让 Mac 直接打开它。升级前确认备份可恢复。采用文件级备份时，先停止中心服务，再备份整个数据卷，完成后启动服务。

```bash
# 查看最近的容器日志
docker compose -f docker/compose.yaml logs --tail 100 flight-radar

# 暂停和恢复既有容器，保留数据卷
docker compose -f docker/compose.yaml stop flight-radar
docker compose -f docker/compose.yaml start flight-radar

# 更新代码、镜像内的 config.yaml 或 common.env 后重新构建并应用配置
docker compose -f docker/compose.yaml up -d --build
```

模板使用 `unless-stopped`。手动停止后需手动恢复。**不要用 `down -v` 进行日常更新**，该选项会删除项目声明的命名卷。

## 4. 常见问题

| 现象 | 优先检查 |
| --- | --- |
| 构建缺文件或找不到环境文件 | 确认从项目根目录执行，`common.env` 和 `config.yaml` 位于根目录，未单独复制 `docker/`。 |
| 服务启动即退出 | 查看容器日志，确认已提供非空的 `API_TOKEN`，数据卷和日志卷可由 UID 10001 写入。 |
| 本机健康检查成功，其他设备打不开 | 检查实际群晖地址、主机防火墙和 8765 端口映射。修改主机端口时同步更新网页及 Mac 地址。 |
| 页面或采集节点返回 401 | 核对中心和客户端令牌，修改配置后重新应用并重启对应节点。 |
| 节点在线但无报价或手机提醒 | 查看渠道能力与核验状态。当前仅有探针和通知预览，配置 Webhook 本身无法开启真实发送。 |
| 升级后看不到历史数据 | 暂停写入，核对 Compose 项目名和实际挂载卷，保留原卷再排查。 |
