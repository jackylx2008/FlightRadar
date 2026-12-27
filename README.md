# FlightRadar

[文档总目录](docs/README.md) · [群晖 Docker 部署](docker/README.md) · [项目需求书](docs/01-需求与方案/项目需求书.md)

面向个人出行的往返机票监控。群晖作为中心服务，Mac mini 经 HTTP 领取采集任务；Windows、手机和平板使用同一 Web 页面。

**当前阶段（2026-12-27）**　先读[询价技术路线与飞书手机推送](docs/01-需求与方案/询价技术路线与飞书手机推送.md)。优先验证飞常准 MCP 和飞猪 FlyAI，再用 Mac mini 上的 OpenClaw 或 Hermes 操作浏览器核验重点行程。Python 负责筛选、核价和调度。

**手机提醒目标**　匹配行程通过完整往返全费用核验后，群晖通过飞书专用群推送手机卡片。默认无需等到降价，同一报价命中多条规则合并提醒。详见[需求书第 5 节](docs/01-需求与方案/项目需求书.md#5-飞书统一通知中心)。

**当前可保存策略，尚不能自动询价。** 0.1 版已实现策略管理、定时与手动任务、节点心跳、限时租约与恢复、幂等回传、月度请求预算、日历渠道注册和报价核验规则。**尚未完成销售渠道实价核验、自动加入重点盯盘、多渠道、历史曲线、每日简报及飞书实际发送**，不能当作已完成全部 PRD 的生产系统。告警规则模块目前用于离线测试和预览，日历任务无法生成已核验报价。

## 原有四个参考项目

- [krisaruz/flight-monitor](https://github.com/krisaruz/flight-monitor)：初筛、预算、价格跟踪和通知编排。
- [liuzhunai/flights_monitor](https://github.com/liuzhunai/flights_monitor)：分批查询、携程接口解析及中转筛选。
- [dengmeiluan/ticket-monitoring](https://github.com/dengmeiluan/ticket-monitoring)：渠道能力、健康状态和同程国际往返接口线索。
- [yuaoze/FlightScanner](https://github.com/yuaoze/FlightScanner)：独立渠道适配器、注册表和同程往返详情解析。

源码快照见[12 月 21 日交接](docs/04-历史记录/2026-12-21-阶段决策与交接.md)。继续排除两张单程拼接。新增 [OpenCLI 携程适配器](https://github.com/jackwener/OpenCLI/blob/main/docs/adapters/browser/ctrip.md)作为浏览器操作参考，仍需独立核对返程与全部费用。

## 最近更新

[2026-12-27 采集渠道重构](docs/04-历史记录/2026-12-27-采集渠道重构.md)移除了旧渠道依赖。正式渠道接入前，节点保持心跳，手动和定时查询均不创建任务。

[2026-12-25 文档整理与重构准备](docs/04-历史记录/2026-12-25-文档整理与重构准备.md)记录文档迁移、部署说明和测试结果。

[询价技术路线与飞书手机推送](docs/01-需求与方案/询价技术路线与飞书手机推送.md)记录渠道优先级、实测步骤和手机验收场景。新方案尚未接入运行服务。

[已知接口清单与 HTTP 验证](docs/02-渠道调研/2026-12-21-已知接口与HTTP验证.md)记录四个项目的接口边界和本轮同程访问受限样本。

[Travelpayouts 配置与验证进度](docs/02-渠道调研/2026-12-23-Travelpayouts接口准备.md)记录下一条既有往返缓存接口、人工配置步骤及当前阻塞点。

[2026-12-18 更新记录](docs/04-历史记录/2026-12-18-任务诊断.md)汇总首版实现、任务诊断与重试、验证结果及未完成项。

- 页面支持新增、编辑、暂停、恢复策略与手动查询。
- 系统状态区分尚未接入渠道、无在线节点、节点不支持当前渠道、采集就绪，任务显示具体查询条件和等待原因。
- 失败分类覆盖预算耗尽、密钥授权、渠道限流、访问拒绝、网络超时及数据格式异常；失败或过期任务可单独重试。
- 重试限制在当前启用策略版本内，重复点击不会重复排队，旧租约无法回传结果。

## 本地运行

需要 Python 3.11 及以上；各设备分别创建虚拟环境，不同步或复用 `.venv`。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pip install --no-deps -e .
test -f common.env || cp common.env.example common.env
.venv/bin/python -m flows.standalone
```

打开 http://127.0.0.1:8765 。此命令需持续运行，关闭终端进程或按 Ctrl+C 后该地址会停止服务；仅关闭浏览器页面不会停止服务。

先保存策略。当前没有接通新的公开接口采集适配器，页面显示“公开接口调研中 / 自动采集尚未接通”；点击立即查询会给出明确提示，不生成无效任务。此阶段不需要配置机票渠道 API 密钥。令牌只存当前页面内存，刷新页面后重新输入。

单机模式固定使用 `data/standalone.sqlite3`、本机 HTTP 地址及通知预览，忽略正式数据库路径和远端中心地址。中心与采集由同一进程管理，按 Ctrl+C 退出。启动不会自动打开浏览器。

Windows 仅需浏览器。若要在 Windows 开发测试，以上解释器路径替换为 `.venv\Scripts\python.exe`。

## 分布式运行

中心：

```bash
.venv/bin/python -m flows.server --config-file config.yaml
```

采集节点在自己的 `common.env` 配置 `SERVER_URL`（群晖局域网地址）、相同的 `API_TOKEN`、独立 `NODE_ID` ，然后启动：

```bash
.venv/bin/python -m flows.worker --config-file config.yaml
```

业务参数通过网页修改，无需重启。任务列表显示机场对、日期窗、停留天数及渠道；失败或过期任务可单独重试。渠道已移除、策略已变更或暂停时，旧任务不能重试，需从策略页面重新查询。渠道失败按密钥无效、限流、预算耗尽、超时及网络等类型展示，原始异常 URL 和凭据不会写入结果。中心只通过本机持久化 SQLite 访问数据库，采集节点不直接读写数据库。不要在多台设备上同时打开同一个同步目录中的数据库。

`config.yaml` 中的 `${VAR:-default}` 支持环境覆盖，`common.env` 不覆盖已经存在的进程环境变量。相对数据库路径基于配置文件所在目录。日志在配置目录的 `logs/`，按入口区分并轮转，不输出渠道异常中的完整 URL、密钥或响应正文。`CLOUDSTATION_ROOT` 可从平台专用环境变量解析；正式数据库不依赖该同步根目录。

非本机监听必须配置 `API_TOKEN`。API 使用 `Authorization: Bearer ...`；网页也需填写令牌。服务只面向可信局域网；如需远程接入，应通过 VPN 或 HTTPS 反向代理。

## 数据源和价格口径

单次验证归档源码中的同程往返日历接口：

```bash
.venv/bin/python -m flows.probe_tongcheng --origin BJS --destination TYO --departure 2027-02-01 --returning 2027-02-08
```

参数是渠道城市码，不能作为 PEK/HND 机场报价；日期必须晚于当天。入口沿用 `config.yaml`、`common.env` 和统一日志，仅发一次 HTTP GET，不加载浏览器会话、不重试。诊断报告保存到被 Git 忽略的 `output/interface-probes/`，不写数据库或发送通知。退出码 0 只表示收到尚未核验的 JSON，1 表示请求失败或受限，2 表示参数错误。本轮结果为 HTTP 200 但业务拒绝访问，自动采集仍未接通。

浏览器询价已列入新阶段试验计划。首页可访问、出现往返表单或 HTTP 200 都不代表已取得目标日期的有效报价；未通过全费用核验的结果不得触发提醒。

参考项目的 Travelpayouts / Aviasales 往返缓存接口也有独立验证入口：

```bash
.venv/bin/python -m flows.probe_travelpayouts --origin BJS --destination TYO --departure 2027-02-01 --returning 2027-02-08
```

在本机 `common.env` 配置 `TRAVELPAYOUTS_TOKEN`，或设置同名进程环境变量。令牌来自 Travelpayouts 账号的 Profile → API token；只需配置这一家。缺令牌时记录 `missing_token`、请求数 0，不联网。配置后仅发一次 GET，用请求头认证，不重试、不跟随跳转；诊断保存在 `output/interface-probes/`，包含返回数量与匹配去回日期、城市的记录数，不保存原始正文或预订链接。退出 0 代表收到缓存响应（包括空缓存），退出 1 表示缺令牌、受限或失败，退出 2 表示参数错误。空缓存不表示无票，匹配记录也不是已核验全费用报价；当前未将此接口接入调度、数据库或告警。

首版建议使用明确机场对，如 PEK/HND。城市聚合代码暂未提供到供应商 kgmid 的映射；不能保证 TYO、OSA 等城市代码可直接查询。精确中转次数、指定机场和换机场条件必须用完整航段核验。

候选报价始终是 `pending`。满足以下证据要求后，未来的销售渠道适配器才可产生 `verified`：同一完整往返产品、明确非拆票、公开可用票价、所有必付费用和支付条件已确认、完整双程航段、带时区的时间、销售方和核验证据。明确拆票为 `rejected`；其余未知或过期状态为 `pending`，不得进入有效历史最低价及告警。金额用 Decimal 保存，不用两张单程相加；行李额度未知时显示未知，行李需求与实际额度分别保存。

当前没有真实销售页报价样本，不保证日历价格可购买。所有测试使用合成样本或 mock，不消耗渠道额度、不发送通知。

## 部署文件

[群晖 Docker 部署与 Mac 采集节点](docker/README.md)包含首次配置、启动、健康检查、数据卷和排障步骤。当前部署模板尚未在 DS1821+ 和 Mac 开机自启环境完成实机验收。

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

截至 2026-12-25，72 项 pytest 测试和实际 Chrome 冒烟检查通过，Ruff、Python 编译和 JavaScript 语法检查通过。测试过程中有一项上游 Starlette TestClient 关于 httpx 的弃用提示，尚未影响测试执行。Windows、群晖容器及 launchd 自启仍需实机验证。

测试覆盖价格证据门槛、拆票和未知费用拦截、比较条件、跨机场换乘、并发领取、超时恢复、策略变更、重传幂等、预算并发上限、HTTP 策略生命周期、持久化恢复及渠道参数。测试数据库全部在临时目录。

## 目录与下一步

- `flows/modules/`：配置、数据模型、存储及渠道适配。
- `flows/workflows/`：采集与结果处理、告警预览规则。
- `flows/web/`：中心 HTTP API 与浏览器页面。
- `flows/server.py`、`worker.py`、`standalone.py`：三个独立入口，使用 `python -m` 运行。
- [文档总目录](docs/README.md)按需求与方案、渠道调研、开发规范和历史记录分类。报价判定以[往返报价核验规则](docs/01-需求与方案/往返报价核验规则.md)为准。

下一步用 PEK ⇄ HND 样本确认官方工具的往返产品和费用语义，再接入渠道调度与匹配提醒。飞书发送和手机锁屏提醒需分别验证。

## Git 同步

仓库：[jackylx2008/FlightRadar](https://github.com/jackylx2008/FlightRadar)，SSH 地址：`git@github.com:jackylx2008/FlightRadar.git`，默认分支为 `main`，当前开发分支为 `refactor`。

```bash
git clone --branch refactor git@github.com:jackylx2008/FlightRadar.git
cd FlightRadar
git fetch origin
git status -sb
```

切换开发设备前先保存、测试并提交推送，在另一设备通过 Git 拉取版本。GitHub 保存版本历史；群晖同步不能替代 Git，也不能用于多端同时读写 SQLite。详见 [Git 同步约定](docs/03-开发规范/GitHub.md)。

源码、测试、配置示例、依赖锁及项目文档进入仓库。本机 `common.env`、真实密钥、数据库、日志、运行状态、浏览器数据和虚拟环境不提交；各设备自行重建环境和本地配置。
