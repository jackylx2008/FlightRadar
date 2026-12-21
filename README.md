# FlightRadar

面向个人出行的往返机票监控。群晖作为中心服务，Mac mini 经 HTTP 领取采集任务；Windows、手机和平板使用同一 Web 页面。

当前为 **0.1 开发首版**：已经实现策略管理、定时与手动任务、节点心跳、限时租约与恢复、幂等回传、月度请求预算、往返日历候选采集和报价核验规则。**尚未完成销售渠道实价核验、自动加入重点盯盘、多渠道、历史曲线、每日简报及飞书实际发送**，不能当作已完成全部 PRD 的生产系统。告警规则模块目前用于离线测试和预览，日历任务无法生成已核验报价。

## 最近更新

[2026-12-18 更新记录](docs/更新记录_2026-12-18.md)汇总首版实现、任务诊断与重试、验证结果及未完成项。

- 页面支持新增、编辑、暂停、恢复策略与手动查询。
- 系统状态区分无在线节点、节点缺少渠道密钥、采集就绪，任务显示具体查询条件和等待原因。
- 失败分类覆盖预算耗尽、密钥授权、渠道限流、访问拒绝、网络超时及数据格式异常；失败或过期任务可单独重试。
- 重试限制在当前启用策略版本内，重复点击不会重复排队，旧租约无法回传结果。

## 本地运行

需要 Python 3.11 及以上；各设备分别创建虚拟环境，不同步或复用 `.venv`。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pip install --no-deps -e .
cp common.env.example common.env
.venv/bin/python -m flows.standalone
```

打开 http://127.0.0.1:8765 。此命令需持续运行，关闭终端进程或按 Ctrl+C 后该地址会停止服务；仅关闭浏览器页面不会停止服务。

先保存策略；未设置 `SERPAPI_KEY` 时，节点仍显示在线，但不领取渠道任务，也不编造报价。页面显示具体等待原因，并区分无节点、节点缺少密钥和采集就绪。密钥应配置在采集机本地 `common.env`，保存后重启采集进程生效。令牌只存当前页面内存，刷新页面后重新输入。

单机模式固定使用 `data/standalone.sqlite3`、本机 HTTP 地址及通知预览，忽略正式数据库路径和远端中心地址。中心与采集由同一进程管理，按 Ctrl+C 退出。启动不会自动打开浏览器。

Windows 仅需浏览器。若要在 Windows 开发测试，以上解释器路径替换为 `.venv\Scripts\python.exe`。

## 分布式运行

中心：

```bash
.venv/bin/python -m flows.server --config-file config.yaml
```

采集节点在自己的 `common.env` 配置 `SERVER_URL`（群晖局域网地址）、相同的 `API_TOKEN`、独立 `NODE_ID` 和 `SERPAPI_KEY`，然后启动：

```bash
.venv/bin/python -m flows.worker --config-file config.yaml
```

业务参数通过网页修改，无需重启。任务列表显示机场对、日期窗、停留天数及渠道；失败或过期任务可单独重试。策略已变更或暂停时，旧任务不能重试，需从策略页面重新查询。渠道失败按密钥无效、限流、预算耗尽、超时及网络等类型展示，原始异常 URL 和凭据不会写入结果。中心只通过本机持久化 SQLite 访问数据库，采集节点不直接读写数据库。不要在多台设备上同时打开同一个同步目录中的数据库。

`config.yaml` 中的 `${VAR:-default}` 支持环境覆盖，`common.env` 不覆盖已经存在的进程环境变量。相对数据库路径基于配置文件所在目录。日志在配置目录的 `logs/`，按入口区分并轮转，不输出渠道异常中的完整 URL、密钥或响应正文。`CLOUDSTATION_ROOT` 可从平台专用环境变量解析；正式数据库不依赖该同步根目录。

非本机监听必须配置 `API_TOKEN`。API 使用 `Authorization: Bearer ...`；网页也需填写令牌。服务只面向可信局域网；如需远程接入，应通过 VPN 或 HTTPS 反向代理。

## 数据源和价格口径

首个适配器按 [SerpApi 往返日历文档](https://serpapi.com/google-flights-calendar-api)实现，使用 `type=1`、`date_range_start/end` 和 `round_trip_days`。每个出发机场 × 目的机场 × 停留天数生成一个任务，每次调用前向中心预留额度。额度统计是保守的请求次数上限，包含失败和缓存请求，不等于供应商实际账单。

首版建议使用明确机场对，如 PEK/HND。城市聚合代码暂未提供到供应商 kgmid 的映射；不能保证 TYO、OSA 等城市代码可直接查询。中转模式的日历只提供“一次以内”候选，精确一次中转、指定机场与换机场条件必须留待完整航段核验。

候选报价始终是 `pending`。满足以下证据要求后，未来的销售渠道适配器才可产生 `verified`：同一完整往返产品、明确非拆票、公开可用票价、所有必付费用和支付条件已确认、完整双程航段、带时区的时间、销售方和核验证据。明确拆票为 `rejected`；其余未知或过期状态为 `pending`，不得进入有效历史最低价及告警。金额用 Decimal 保存，不用两张单程相加；行李额度未知时显示未知，行李需求与实际额度分别保存。

当前没有真实销售页报价样本，不保证日历价格可购买。所有测试使用合成样本或 mock，不消耗渠道额度、不发送通知。

## 部署文件

群晖：编辑本地 `common.env` 的令牌，在项目根目录执行：

```bash
docker compose -f docker/compose.yaml up -d --build
```

使用本地 Docker 命名卷保存正式数据库与日志，服务异常或系统重启后自动恢复。只有中心容器可访问数据库。部署文件尚未在 DS1821+ 实机验证。

Mac：`docker/worker.launchd.plist.example` 提供后台采集示例，替换其中路径后安装到本机 launchd。LaunchAgent 在用户登录后启动；要实现开机未登录即可运行，需按本机权限配置 LaunchDaemon、执行用户和网络环境。该模板尚未安装或实机验证。

## 验证

```bash
.venv/bin/python -m pytest -q
.venv/bin/ruff check flows tests logging_config.py
.venv/bin/python -m compileall -q flows logging_config.py
node --check flows/web/static/app.js
```

依赖通过 `uv.lock` 锁定，`requirements.txt` 为运行依赖，`requirements-dev.txt` 包含开发工具；已安装 uv 时也可使用 `uv sync --locked --extra dev`。Docker 使用锁定的运行依赖。

可选真实浏览器检查（使用临时数据库和本机随机端口）：

```bash
.venv/bin/python -m pip install -e '.[browser]'
.venv/bin/python -m playwright install chromium
.venv/bin/python tests/browser_smoke.py
```

如使用本机 Chrome，可用 `BROWSER_CHANNEL=chrome .venv/bin/python tests/browser_smoke.py`。

截至 2026-12-18，43 项 pytest 测试和实际 Chrome 冒烟检查通过，Ruff、Python 编译和 JavaScript 语法检查通过。测试过程中有一项上游 Starlette TestClient 关于 httpx 的弃用提示，尚未影响测试执行。Windows、群晖容器及 launchd 自启仍需实机验证。

测试覆盖价格证据门槛、拆票和未知费用拦截、比较条件、跨机场换乘、并发领取、超时恢复、策略变更、重传幂等、预算并发上限、HTTP 策略生命周期、持久化恢复及渠道参数。测试数据库全部在临时目录。

## 目录与下一步

- `flows/modules/`：配置、数据模型、存储及渠道适配。
- `flows/workflows/`：采集与结果处理、告警预览规则。
- `flows/web/`：中心 HTTP API 与浏览器页面。
- `flows/server.py`、`worker.py`、`standalone.py`：三个独立入口，使用 `python -m` 运行。
- `docs/`：项目需求、调研、开发约定及更新记录。其他项目的银行流水、桌面启动器和多资料库说明仅保留本地，不同步到仓库。

需求和数据源口径依次参考[项目需求书](docs/PROJECT_REQUESET.md)、[往返全费用复核](docs/往返机票全费用口径与数据源复核.md)及[首轮渠道调研](docs/机票数据源调研.md)。全费用复核覆盖旧调研中的单程拼接建议和旧预算；实现以复核后的口径为准。

后续优先取得 SerpApi 双程明细、预订选项和销售页的同产品样本，再实现 Playwright 核验适配器与自动重点盯盘，接通飞书及价格历史。原调研中两张单程相加的建议已被最新的往返全费用复核文档替代。

## Git 同步

仓库：[jackylx2008/FlightRadar](https://github.com/jackylx2008/FlightRadar)，SSH 地址：`git@github.com:jackylx2008/FlightRadar.git`，主分支为 `main`。

```bash
git clone git@github.com:jackylx2008/FlightRadar.git
cd FlightRadar
git fetch origin
git status -sb
```

切换开发设备前先保存、测试并提交推送，在另一设备通过 Git 拉取版本。GitHub 保存版本历史；群晖同步不能替代 Git，也不能用于多端同时读写 SQLite。详见 [Git 同步约定](docs/GitHub.md)。

源码、测试、配置示例、依赖锁及项目文档进入仓库。本机 `common.env`、真实密钥、数据库、日志、运行状态、浏览器数据和虚拟环境不提交；各设备自行重建环境和本地配置。
