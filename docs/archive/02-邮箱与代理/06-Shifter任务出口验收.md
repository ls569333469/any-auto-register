# 06 首版验收说明 · 注册任务出口接入

2026-11-29（Asia/Shanghai）· 给 Codex 的验收材料。本文记录已经实现的内容、验证方法和已知限制，**不是验收通过声明**。请勿把 05 / 06 方案勾成已验收。

范围已按用户纠正：注册任务按已保存的「任务出口」走。ChatGPT 与 Muse 的注册（含已有的 Muse 模拟入口）都遵守该出口；若 iCloud 走同一条 `_run_register()` / `_get_proxy()`，一并遵守。不再使用 `chatgpt` + `extra.authorized_test` 收窄范围。

仍须保留的已审规则：管理页浏览切换不改变任务出口，须用「设为任务出口」写入 `registration_task_exit`；运行中任务在启动时快照，已排队和新任务开始执行时再读；出口为 Shifter 时用已配置连接，失败必须显式，禁止回退直连或手动池；不自动写入手动池；不泄露 Token、口令或完整连接。

补 RT、绑 2FA、支付取代理仍属 06「后续研究」，本轮未改。未启动 03 的 Muse 真实协议接入，也未把模拟当成 Muse 已真正接通。

## 做了什么

- 独立配置键 `registration_task_exit`，由 `PUT /api/proxies/task-exit` 和代理管理页「设为任务出口」写入。不复用浏览开关 `proxy_management_provider`。
- ChatGPT 等走 `api/tasks.py` `_run_register()` / `_get_proxy()` 的注册任务，在开始执行时读取并快照任务出口。
- Muse 走独立入口 `enqueue_simulate_registration_task` / `_run_simulation()`，在开始执行时读取同一设置并快照；出口为 Shifter 时把连接交给 `SimulationContext`（不写入日志），失败则模拟任务明确失败。出口为手动时，模拟仍是本地夹具，不因此改走手动池。
- 出口为 Shifter 时使用已配置的 `shifter_proxy_url`，任务开始做一次新鲜的用量确认和一次连通性确认（含当次直连对照）。连通检测与任务实际使用共用同一份启动快照中的连接，检测不再另行读取可能已变化的配置。未配置、用量不可用、连通失败，或与直连 IP 相同而不能确认时，任务失败，不回退。
- Muse 模拟的出口准备已纳入任务异常处理。异常路径只对已捕获的错误做正则脱敏并写入 failed，不再回读配置存储（避免配置持续不可读时第二次异常逃逸、任务停在 running）。
- Shifter 出口不计入手动池成功 / 失败次数。表单里的可选代理字段会被忽略，并在日志说明仍使用 Shifter 出口。日志、接口和任务元数据均脱敏。

## 没做什么

- 补 RT、绑 2FA（`_resolve_proxy()`）、`get_next()` 本身、支付 `get_next("US")`、支付任务经 `_configured_payment_proxy` / `_run_payment_task` 的取代理
- 手动池 `report_success` / `report_fail` 与 `traffic.record_traffic()` 的实现（只是 Shifter 出口上不调用前者）
- 03：Muse 真实协议 / HAR / useapi 接入

## 如何验证

管理页 IP Info 只能作辅助。本机直连也曾是日本，必须以当次直连对照的 IP 为准，不能只看国家或城市。不要对真实 ChatGPT 或 Muse 发起会创建正式账号的注册。

1. 隔离测试：`tests/test_shifter_registration_task_exit.py`（第一性原理用例，含快照共用连接、Muse 出口准备异常有终态），以及既有 `tests/test_shifter_proxy_management.py`。
2. 任务侧现场证据：注册 / 模拟任务在启动时经快照中的那份 Shifter 连接，向获授权端点 `https://ip-info.com/json` 发出请求，再做一次 `Session.trust_env=False` 的直连对照。管理页 IP Info 只作辅助，不能代替该任务请求。

查看管理页（隔离实例，不要用 Muse 的 5173 / 8010）：[http://127.0.0.1:5174/proxies](http://127.0.0.1:5174/proxies)

## 测试结果

2026-11-29 22:52（Asia/Shanghai），项目 `.venv`，未写入本机生产库。按审核意见补了快照共用连接、Muse 异常终态，以及任务侧现场证据。本文仍不是验收通过声明，不能据此收口。

- 复审指出：若配置存储持续不可读，原异常处理会再调用 `get_api_token()`，第二次异常逃逸后任务仍可能停在 running；原先只 mock 出口准备函数的用例未覆盖这一点，已按最小改法修复。
- `pytest tests/test_shifter_registration_task_exit.py tests/test_shifter_proxy_management.py`：35 passed（2026-11-29 23:00，Asia/Shanghai）。回归用例 `test_muse_config_store_unreadable_finishes_task` 模拟配置存储持续不可读，并断言 Muse 模拟任务进入 failed、可查到原因。本文仍不是验收通过声明，不能据此收口。

### 任务侧现场证据

在临时库中把任务出口设为 Shifter 后，走真实的任务启动路径（用量确认 + 经启动快照连接请求 `https://ip-info.com/json` + `Session.trust_env=False` 直连对照）。未对真实 ChatGPT 或 Muse 发起会创建正式账号的注册：ChatGPT 走 `_run_register()`，但平台入口使用替身，不接触官网；Muse 走 `_run_simulation()` 的本地成功场景，同时由任务在启动时发出上述请求。两次结果如下。两边同在日本，若只看出海归属地会误判；以当次直连 IP 为准。两次任务的 Shifter 出口 IP 不同，符合动态出口。管理页探测未作为本证据。

- ChatGPT 注册路径（`_run_register()`，替身平台）：任务成功。经快照出口观测到 `153.134.64.14`，JP / Tokyo / Chiyoda City；直连对照 `69.33.182.78`，JP / Tokyo / Shibuya City。两边 IP 不同，可确认为 Shifter 出口。
- Muse 模拟路径（`_run_simulation()`）：任务成功。经快照出口观测到 `219.104.140.196`，JP / Tokyo / Tama；直连对照 `69.33.182.78`，JP / Tokyo / Shibuya City。两边 IP 不同，可确认为 Shifter 出口。

## 已知限制

- 现有 Muse 模拟仍是本地夹具，不访问官网。任务出口会约束这次运行能否开始，以及上下文中的出口连接；它不能被理解成 Muse 已真正接通。
- ChatGPT 任务侧证据是在真实 `_run_register()` 路径上用替身平台完成的，没有创建正式账号。若还需要「平台引擎向官网发出请求时的出口」证据，须在获授权且明确允许创建测试账号之后另做，不在本轮进行。
- 任务开始时的用量查询仍受官方每分钟 60 次限制，不得按账号后台轮询。
- 隔离开发实例使用 8011 + 5174，不得把本次工作部署到正在使用的 8000，也不得当成 Muse 已接入。

## 主要文件

- `core/shifter.py`：任务出口读写，以及任务开始时的用量与连通性确认
- `api/proxies.py`：`PUT /api/proxies/task-exit`
- `api/tasks.py`：`_run_register()` / `_get_proxy()`，以及 `_run_simulation()`
- `core/simulation.py`、`platforms/muse/plugin.py`：模拟上下文携带任务出口
- `frontend/src/pages/Proxies.tsx`、`frontend/src/components/ShifterProxyPanel.tsx`
- `tests/test_shifter_registration_task_exit.py`
