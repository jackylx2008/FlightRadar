# 2026-12-23 Travelpayouts 接口准备与人工配置

> 后续决策（2026-12-25）见[询价技术路线与飞书手机推送](../01-需求与方案/询价技术路线与飞书手机推送.md)。原先仅查 HTTP 接口的限制已解除，Travelpayouts 作为可选缓存来源。以下保留当时的进度。

继续执行[阶段决策与交接](../04-历史记录/2026-12-21-阶段决策与交接.md)与[已知接口清单](2026-12-21-已知接口与HTTP验证.md)。用户本轮明确：按现有技术路径推进；需要 API 配置或人工登录时联系用户。本轮只推进原参考项目 `krisaruz/flight-monitor` 中已有的 Travelpayouts / Aviasales Data API，未增加数据源、依赖或采集技术。

## 已完成

- 核对[官方 Data API 文档](https://support.travelpayouts.com/hc/en-us/articles/203956163-Aviasales-Data-API)：`prices_for_dates` 支持 `return_at` 和 `one_way=false`；支持 `X-Access-Token` 请求头认证。该端点返回用户搜索缓存，不是实时全费用核验。
- 核对[官方 Token 获取说明](https://support.travelpayouts.com/hc/en-us/articles/13024069738386-Where-to-find-API-token)：注册账号后，在 Profile → API token 获取令牌。未替用户注册、登录或申请其他服务。
- 配置：`config.yaml` 新增 `travelpayouts_token`，使用 `TRAVELPAYOUTS_TOKEN` 环境变量，示例写入 `common.env.example`。实际 `common.env` 不提交。配置对象的 repr 隐藏该字段。
- 基础模块：`flows/modules/travelpayouts_probe.py`，固定 GET `https://api.travelpayouts.com/aviasales/v3/prices_for_dates`，带城市、去回日期、`one_way=false`、`currency=cny` 和最多 5 条结果，仅请求第 1 页。
- 工作流：复用 `flows/workflows/interface_probe.py` 的独立诊断保存逻辑。
- 入口：`flows/probe_travelpayouts.py`，沿用项目配置、日志和 `python -m` 方式。令牌不放命令行参数或 URL；不重试、不跟随登录跳转。HTTP 401、403、429 等继续使用已有公开错误分类，服务端错误正文不写报告。
- 诊断只保存请求条件、返回总数、精确城市及去回日期匹配数；始终 `verified=false`，不输出有效票价、不写数据库或发送通知。空缓存明确为 `cache_empty`，不能解释为无票；非空但匹配数为 0 也不能解释为目标行程有报价。

## 当前阻塞与需要用户完成的操作

本轮读取现有配置确认尚无 `TRAVELPAYOUTS_TOKEN`。实际运行入口返回：

```text
checked_at: 2026-12-23T02:35:18.608335+00:00
state: missing_token
requests: 0
verified: false
```

报告为 `output/interface-probes/travelpayouts-20261223T023518608335Z.json`，目录被 Git 忽略。**这只是缺少配置检查，并非已完成远端实测。**

已联系用户完成以下操作：

1. 登录 [Travelpayouts](https://app.travelpayouts.com)，进入 Profile → API token；若无账号，先注册并确认能否取得令牌。
2. 在项目根目录本机 `common.env` 中新增或填写 `TRAVELPAYOUTS_TOKEN=实际令牌`，无需将令牌发到聊天，也无需更新已有令牌。
3. 回复已配置；若注册或获取令牌受阻，说明阻塞位置即可，再按既有路线评估。

配置后执行：

```bash
.venv/bin/python -m flows.probe_travelpayouts --origin BJS --destination TYO --departure 2027-02-01 --returning 2027-02-08
```

日期必须晚于执行当天。入口每次重新加载配置，验证不需要重启常驻服务。需先查看 HTTP 认证与返回结构，再判断城市、日期及缓存覆盖情况；取得记录后仍须另行核实同一非拆票往返产品、机场级航段和全部费用，才有条件接入有效价格链路。

同程之前的受限结论维持，尚无证据表明单纯人工登录可以使独立 HTTP 调用成功，因此本轮未要求用户登录同程，也未开发页面采集。携程、飞猪日历仍缺已确认的原生往返契约，避免为不符合产品口径的接口要求用户配置账号。

## 验证与运行边界

相关 28 项测试及完整 72 项 pytest 均通过，覆盖缺令牌零请求、头部认证、错误正文和令牌不进入报告、重定向不跟随、空缓存、去回日期/城市不匹配不计数、诊断不创建数据库，以及配置读取。Ruff 和补丁空白检查通过；保留上游 Starlette TestClient 弃用提示。

保留原有工作区改动，未提交或推送；常驻服务未重新部署，本轮新增能力仅由独立验证入口运行。自动报价采集、有效历史价格与真实告警仍未接通。
