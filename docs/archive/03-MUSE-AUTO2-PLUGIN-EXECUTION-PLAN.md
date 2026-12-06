> 2026-12-02 最新部署决定：用户明确授权结束旧进程、统一新版到8000，覆盖本文件历史“保护8000、部署5174/8011”的安排。已部署muse-app-v2-20261202-r1；当前库account_manager.db、既存密钥及配置保留，旧库归档。当前验收以05为准，08为实施基线；下文保留历史事实。

# 03 Muse 接入 AUTO 二代执行方案

更新日期 2026-12-01 11:43，Asia/Shanghai。

2026-12-02 补充：App 协议成功路径的二代接入与部署设计见 [08 方案](08-MUSE-APP-PROTOCOL-AUTO2-DEPLOYMENT-PLAN.md)，实施状态统一见 [05 清单](05-AUTO2-PLAN-CHECKLIST.md)。本文保留浏览器路径及其历史审核；08仍为待实施方案，本轮没有部署。

## 2026-12-01 Grok 实施：方案 A 已有材料保全与窗口缺口

**时间：2026-12-01 11:43 Asia/Shanghai。** 按方案 A 只保全已有材料、写脱敏索引，并把「现有候补窗口已不在桌面、第四份 HAR 未能从该窗口导出」记为缺口。未重开该窗口，未启动旧 Playwright 配置目录，未开始方案 B 新注册，未部署、未 commit/push、未改产品代码或 `.env`，未停止 `:8000` / `:18080`，未覆盖 Downloads 三份用户原件。不得把本轮保全写成已有完整成功契约，不得标为部署审核通过或方案正式收口。下一步仍是（窗口缺口已记录之后）YYDS + Shifter 定向取证；本轮未开始新注册。

### 现场核对与窗口缺口

约 11:40 Asia/Shanghai 现场核对：可见窗口中没有 Muse / 等候名单 / DevTools / Playwright Chromium；可见 Chrome 窗口不是候补页；没有 9222 等远程调试端口。因此无法再从该候补无痕窗口导出第四份现场 HAR，也无法核对该窗口的 URL、候补文案或 Network 起点。按 A：不重开窗口，不启动 `D:\systemCache\playwright_chromiumdev_profile-8tjNSb` 恢复会话。该配置目录仍在磁盘，目录对象 mtime 观测为 2026-12-01 01:26:20 Asia/Shanghai；本轮只核对其存在，未启动、未刷新、未清 Cookie。

### 采集目录与复制结果

采集目录：`D:\systemCache\muse-capture-20261201-1143-6a753ae4`。下列文件均为复制（不移动）；源文件大小与 mtime 未变，复制后 SHA-256 与源一致，HAR 均可按 JSON 解析。

| 复制件 | 字节 | 源 mtime（Asia/Shanghai） | SHA-256 |
| --- | ---: | --- | --- |
| `hars/muse.ai.har` | 5367566 | 2026-11-29 23:46:11 | `a96db0b7682d52994f4743027a0cc7e43950c29926241627f62925a580fbc653` |
| `hars/muse3.ai.har` | 18519504 | 2026-11-30 00:15:43 | `cdc550b80117c36e8388144e2aa1db5538d1b5bedacc17dca355592182e2a837` |
| `hars/muse4.ai.har` | 20113810 | 2026-11-30 00:26:56 | `0f7dce8b41e9afbea3d522c6a5736df5c3f9b1e568ca30a7316c431d49a076f2` |
| `netlogs/chrome-netlog-2.json` | 31299808 | 2026-11-30 00:06:01 | `97542bcc6c61c43571a4ced506e0fd65146d79b7f50c07fea7b40df9d96d1146` |
| `netlogs/chrome-netlog-3.json` | 32283830 | 2026-11-30 00:17:07 | `6f5bc0843d7befe7912ec3b562fb9c69c1b7b0d3724962102440bba2293a2371` |
| `netlogs/chrome-netlog-3-snap.json` | 21832439 | 2026-11-30 00:08:35 | `9b18d5cfe4a4f2ba610f16535722ba026766c2b5ef4c25695b133407b4f8777b` |
| `netlogs/chrome-netlog-4.json` | 31262041 | 2026-11-30 00:57:29 | `9bc3948b50b6e41e62763937f9181f5bd5e32e29b2d247f8eeff8ea33e8b1e2d` |
| `netlogs/chrome-netlog-4-snap.json` | 23354213 | 2026-11-30 00:27:11 | `0d930654be4792741eab6add68df8a8aad5feb84fcb7d34bd94481a352f0b608` |
| `netlogs/chrome-netlog-5.json` | 31450400 | 2026-11-30 23:06:16 | `a19540261b58a5d3dfe8c6f3829df606463fd0427dee8324bd08e4d15bc8041a` |
| `netlogs/chrome-netlog-5-snap.json` | 26726008 | 2026-11-30 21:58:44 | `4dc68f9841f2ee410376063da7ec874671ead9b369af464c8502677f3e376d73` |

脱敏索引在采集目录的 `INDEX.md` / `INDEX.json`，项目副本为 [muse-existing-materials-preserve-index-2026-12-01-1143](evidence/muse-existing-materials-preserve-index-2026-12-01-1143.md)。索引只保留主机/路径/HTTP 状态、条目数、时间跨度和哈希，不含 query、正文、Cookie、Authorization、邮箱、Token、验证码或完整代理 URL。muse-shifter-capture 中的会话配置目录与密钥类文件只做只读清单，未复制、未摘录正文。

### 脱敏覆盖范围

- `muse.ai.har`：96 条，2026-11-29 23:42:12～23:45:31 Asia/Shanghai（199 秒）。含 `/access/verification`、`/api/hatch/age-verification/status`、`/api/auth/check` HTTP 403，以及 `auth.meta.com` 主机出现 2 次；无 `/api/auth/native/*`。覆盖前置 bootstrap、年龄验证与鉴权检查一类请求，**不能称为一次完整新注册全链**，也不含候补成功终点。
- `muse3.ai.har`：246 条，2026-11-30 00:06:36～00:15:33 Asia/Shanghai（536 秒）。`restart` HTTP 201 × 2，`send-otp` 201 × 1，`confirm-otp` 200 × 1，`register-completion` 403 × 1。可见发码、验码与资料提交 403，**不能称为候补成功全链**，也不能代替第四份窗口 HAR。
- `muse4.ai.har`：275 条，2026-11-30 00:24:04～00:26:48 Asia/Shanghai（164 秒）。`restart` HTTP 201 × 2，`send-otp` 201 × 2，`confirm-otp` 200 × 1，`register-completion` 403 × 1。可见发码、再次发码、验码与资料提交 403，同样**不能称为候补成功全链**。
- 三份合计 617 条，与 11-30 拆解一致，只补充哈希与保全副本。
- chrome-netlog-2/3/4/5 及其 snap：仅流式扫描 muse.ai 路径出现次数（不是 HTTP 状态计数）。session-5 仅有 netlog，对应 HAR 此前未导出。
- **窗口缺口：** 现有候补窗口已不在桌面，第四份窗口现场 HAR 未能导出。本轮保全失败点不得写成已有完整成功契约。

### 本轮未做

- 未开始方案 B 新注册，未向官网发码或开户。
- 未部署、未 commit/push、未改产品代码或 `.env`，未停止 `:8000` / `:18080`。
- 未启动旧 Playwright 配置目录，未刷新或清理 Cookie。

## 2026-12-01 Codex 二次复核：88 项通过，仍有两项 P1

**本节为最新审核结论，后文历史记录保留。不能批准部署或正式收口。** 已按 Grok 记录的九文件组合复跑：88 passed，退出码 0；另做两项无网络边界复现。使用临时数据库与本次测试的临时加密密钥文件，没有修改产品代码、重启服务或向官网注册。

✔ 隔离通过：动作与已有 HTTP 响应关联；单账号保存失败后的加密恢复；停止/跳过时未提交邮箱回收；诊断 URL 脱敏与字符串 Request.failure 记录。

1. **失败 [P1]：TTL 起点仍偏晚。** api/tasks.py 在 prepare_attempt_exit(probe=True) 返回后才创建 deadline；core/shifter.py 内部已经使用派生连接探测。复现：首次代理使用 t=0，探测结束 t=30，TTL=180，当前 deadline=210，t=190 仍放行。最小改法：在最终被选中 sid 的第一次探测前记录起点并计算期限，随准备结果返回，任务复用；补探测耗时计入 TTL、准备返回时已过期的测试。
2. **失败 [P1]：提交后的无响应错误仍会重开。** 完成请求断线没有 HTTP 响应时，wait_for 抛普通 TimeoutError，任务按可重试异常处理。临时库真实任务 API + 替身执行器复现：记录 completion 请求及 ERR_CONNECTION_RESET，timeout=0 压缩等待、重试 2，register() 调用 3 次。最小改法：请求发出时记录最终提交结果待确认；之后断线、超时或已发请求后点击抛错均按不可重试未知结果处理，保留邮箱与阶段。补无响应及点击中断用例，并区别尚未提交的页面错误。

补充：tests/test_muse_review_fixes.py:288 的 `assert row.status in {...} or True` 永远通过，应准确断言恢复的 Muse 状态为 waitlisted。

详见 [二次复核材料](evidence/muse-grok-fix5-codex-review-2026-12-01.md)。先修两项 P1 和断言，再复验受影响路径；现场取证、真实任务与部署仍未执行。

## 2026-12-01 Grok 实施：Codex 二次复核三项最小修正

**时间：2026-12-01 11:16 Asia/Shanghai。** 按上文「Codex 二次复核」给出的最小修法改产品代码并补隔离用例。二次复核发现原文全部保留，不改写成复核当时已通过。本轮仍未部署、未 commit/push、未向 muse.ai 发起真实注册或发码，未改 `.env` 与已保存配置，未关闭或刷新现有候补无痕窗口。不得把整批标为部署审核通过或方案正式收口。本项隔离复现不能证明真实供应商固定同 IP。

### 改动文件

- `core/shifter.py`：在每个候选 sid 首次探测前记录单调起点并计算该 sid 期限；准备结果返回最终被使用 sid 的期限。
- `api/tasks.py`：复用准备结果中的期限，不在探测返回后重新起算；最终提交后的未知结果按不可重试处理。
- `platforms/muse/registration_engine.py`：`register-completion` 请求发出时标记最终提交已发出、结果待确认；此后超时、断线或点击期间已发请求再抛错，转为不可重试的未知结果。尚未发出该请求的页面异常保持原处理。官网候补文案仍优先。
- `core/task_runtime.py`：新增 `OfficialResultUnknownError`。
- `tests/test_muse_codex_second_review.py`（新增边界）
- `tests/test_muse_review_fixes.py`：恢复状态改为准确断言 `waitlisted`。

### 测试命令与结果

项目解释器：`D:\Axiangmu\Snow Auto Register\.venv\Scripts\python.exe`。`conftest.py` 在导入前把 `DATABASE_URL` 指到临时库。使用带随机后缀的独立 `--basetemp`。隔离测试未发真实邮件、未调官网注册。

```powershell
# 先跑新/相关边界
.\.venv\Scripts\python.exe -m pytest tests/test_muse_codex_second_review.py tests/test_muse_review_fixes.py --basetemp "D:\Axiangmu\LP Atlas\_muse_fix6_basetemp_e6d134f920" -q --tb=short
# 16 passed，退出码 0；一条 Starlette 弃用警告

# 再回归 TTL、重试/不重开、恢复、Muse 引擎及受 TTL 起点影响的公共/兼容路径
.\.venv\Scripts\python.exe -m pytest tests/test_muse_codex_second_review.py tests/test_muse_review_fixes.py tests/test_muse_predeploy_fixes.py tests/test_muse_registration.py tests/test_register_task_controls.py tests/test_shifter_attempt_sid.py tests/test_shifter_registration_task_exit.py tests/test_shifter_proxy_management.py tests/test_icloud_plugin.py tests/test_chatgpt_plugin.py --basetemp "D:\Axiangmu\LP Atlas\_muse_fix6_basetemp_0c328bad1f" -q --tb=short
# 96 passed，退出码 0；一条 Starlette 弃用警告
```

96 项包含本轮新增边界，不把此前 88 项复跑视为已覆盖这些新边界。GPT 与 Muse 共用 `prepare_attempt_exit` 的期限起点，成功路径语义未改。

### 三项是否按最小修法落地

1. **[P1] TTL 起点：已按最小修法落地（隔离通过，虚拟时钟）。** 探测耗时 30 秒、TTL 180、首次使用 t=0 时，返回期限为 180 而不是 210；t=190 停止。准备返回已过期（探测 200 秒）亦停止。换 sid 时分别记录，返回最终使用者的期限。现场全程耗时及首尾出口仍未做。
2. **[P1] 完成请求断线未知结果：已按最小修法落地（隔离通过）。** 临时库 TestClient 提交真实 `/api/tasks/register`，替换平台执行边界，在真实引擎 `wait_for` 前记录 completion 请求及 `ERR_CONNECTION_RESET`（另含超时、点击中已发请求再抛错）。`register_retry_times=2` 时 `register()` 只调用 1 次，结果为开户结果未知且不可重试。未关闭全部注册重试。候补文案仍优先，不被旧错误抹掉。无现场注册证据。
3. **恢复状态断言：已修正。** `row.status == "waitlisted"`，不再允许 `registered` 或 `or True`。其他密文恢复断言未削弱。

### 仍未做

- 部署：未动 `:8000` / `:8010` / `:5173`，未部 `5174` / `8011`。
- 定向取证、完整 HAR、现有候补窗口导出、YYDS 自动收码。
- TTL 现场全程耗时及首尾出口、真实页面任务与刷新验收。
- 方案正式收口或部署审核通过。


## 2026-12-01 部署前代码复核（Codex）

**结论：代码确已写回，部分修正通过；整批尚未通过部署审核。** 本轮仅静态核对、临时库隔离复验和文档更新；没有修改产品实现、部署、向官网注册或提交代码。下文 11-30 的「尚未实施」「34 项」等为历史基线，最新完成状态以本节与 05 顶部勾选为准。未发现单独的新阶段验收文件，故直接对当前工作区核对。

### 已复验与通过范围

项目解释器：`D:\Axiangmu\Snow Auto Register\.venv\Scripts\python.exe`。测试 `conftest.py` 在导入数据库前设置独立临时 SQLite，导入 config_store 后初始化，不读取运行库或真实供应商 Key。

```powershell
# 两组分别使用 Windows 临时目录中带随机后缀的 --basetemp
.\.venv\Scripts\python.exe -m pytest tests/test_muse_predeploy_fixes.py tests/test_shifter_attempt_sid.py tests/test_muse_registration.py tests/test_muse_simulation.py tests/test_register_task_controls.py tests/test_shifter_registration_task_exit.py tests/test_shifter_proxy_management.py --basetemp <独立临时目录A> -q --tb=short
# 78 passed，退出码 0；一条 Starlette 弃用警告
.\.venv\Scripts\python.exe -m pytest tests/test_chatgpt_plugin.py tests/test_chatgpt_registration_mode_adapter.py tests/test_icloud_plugin.py tests/test_task_runtime.py --basetemp <独立临时目录B> -q --tb=short
# 23 passed，退出码 0
```

首次使用 pytest 默认临时根目录时，6 项因目录权限失败；改用随机独立目录后 78 项全部通过。这是测试环境问题，未改产品代码。Grok 所述 80 项尚无确切命令，以上为本轮实际组合，共 101 项，不冒称复现同一组 80 项。

已确认：Muse 不支持检测时不写 invalid；已有地址解析下沉邮箱层；不支持指定地址时提前拒绝；官网候补后的辅助错误不重新开户；失败结果回传 task_id/实际邮箱；Shifter 每轮内存派生 sid、不回写基础配置；代理页旧模拟说明已替换。这些不代表 YYDS 自动收码、浏览器真实开户、Cookie 恢复或出口全程稳定已通过。

### 仍须修正的复核发现

1. **[P1] 当前请求错误可能被归入上一阶段。** `platforms/muse/registration_engine.py:306–308、319–321、337–342`：点击/填码后才由 wait_for 设置阶段；response_received 在回调时取 current_step，current_step_http_errors 又只取同阶段。隔离复现：先记录 register-completion 403，再进入候补等待，响应记录为 1、当前阶段错误为 0。结果可能退化成可重试 TimeoutError，开户结果未知却重开。最小改法：动作前建立阶段及请求关联，等待只消费本次动作对应响应；覆盖点击期间立即返回 403/429/5xx、旧响应延迟到达，以及 predicate 与错误同时满足的情况，不只手工构造两个不同 step。
2. **[P1] TTL 没有本轮到期保护。** `api/tasks.py:_do_one_round`、Muse 的 checkpoint/wait_for 只处理任务控制，未使用派生连接 TTL。保存 ttl-180 和轮内 sid 不变，不能防止第 181 秒的请求由供应商换 IP。最小改法：从派生连接首次代理使用前记录单调时钟期限，在后续外部步骤前及等待中检查，超时明确结束本轮，不换 sid 继续旧会话；官网结果未知时禁止盲目重开。增加虚拟时钟用例，现场再记录全程耗时及首尾出口。
3. **[P1] 保存失败只留下状态摘要，没有可恢复 Account。** `api/tasks.py:823–845、896–900`：正常保存失败返回的 detail 仅有 task_id/stage/official_result；返回的 Account 及 Cookie 随作用域丢失。恢复分支再次保存失败也只记异常类型。不重开已通过，但「保留可恢复结果」未完成。最小改法：沿用现有受保护存储保留结果或受控重试本地保存，不将原始凭证写入普通任务日志；验证恢复不重新访问注册接口、重启/重新读取后的恢复能力，不新增一套任务系统。
4. **[P2] 停止/跳过仍留下邮箱租用。** `platforms/muse/registration_engine.py:421–422` 直接重抛；真实临时 Outlook 记录在 get_email 领取后、基线抛 StopTaskRequested，状态仍为 in_use。现有测试只断言 statuses 为空。最小改法：按提交阶段和供应商策略释放或明确保留邮箱，未向官网提交的领取应可回收；停止/跳过不写 failed，不盲目回收结果未知或已开户的地址。补真实临时表的最终状态断言。本轮 YYDS 并不消除既有 Outlook 兼容要求。
5. **[P2] 页面诊断仍泄漏查询参数，网络失败原因丢失。** `platforms/muse/registration_engine.py:158–201`：page_diagnostic 原样输出 page.url，模拟 callback?code=DUMMY_SECRET 可见该虚构值；公共 _log 不再统一脱敏。Request.failure 实际为字符串，当前仅处理 callable/dict，模拟 ERR_PROXY_CONNECTION_FAILED 未保留原因。最小改法：日志 URL 仅保留主机/路径、移除 query/fragment，处理字符串 failure；用虚构凭证验证所有日志/历史输出均脱敏。

上述复现均只用临时库、虚构 URL 或替身对象，没有访问官网。修正后只补受影响边界回归；再进行 05 所列定向取证、真实任务保存刷新和部署验收。当前未批准把整批标为通过。

## 2026-12-01 Grok 实施：Codex 复核五项最小修正

**时间：2026-12-01 01:00 Asia/Shanghai。** 按上文 00:36 Codex 复核给出的最小修法改产品代码并补边界回归。Codex 复核发现的原文全部保留，未撤改。本轮仍未部署、未 commit/push、未向 muse.ai 发起真实注册或发码、未做真实 YYDS 读信，未改 `.env` 与已保存的 Shifter/YYDS 配置，未开放 HTTPS 产品选项，未将 1/1/0 永久锁为产品默认，未执行 `npm run build`。当前仍未批准把整批标为部署审核通过或方案正式收口。

### 改动文件

- `platforms/muse/registration_engine.py`
- `api/tasks.py`
- `core/task_runtime.py`
- `core/base_mailbox.py`（公共 `_checkpoint` 增加本轮派生连接 TTL 检查；GPT/iCloud 邮箱等待同样在到期时结束本轮，不换 sid 继续旧会话。注册成功路径语义未改。）
- `tests/test_muse_review_fixes.py`（新增五项边界回归）
- `tests/test_muse_predeploy_fixes.py`（停止/跳过改为断言未提交的自动领取回收为 `available`，仍不写 `failed`）

### 测试命令与结果

项目解释器：`D:\Axiangmu\Snow Auto Register\.venv\Scripts\python.exe`。`conftest.py` 在导入前把 `DATABASE_URL` 指到临时库，未触生产库和 `D:/systemCache/snow-shifter-dev-taskexit.db`。使用带随机后缀的独立 `--basetemp`。

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_muse_review_fixes.py tests/test_muse_predeploy_fixes.py tests/test_muse_registration.py tests/test_register_task_controls.py tests/test_shifter_attempt_sid.py tests/test_shifter_registration_task_exit.py tests/test_shifter_proxy_management.py tests/test_icloud_plugin.py tests/test_chatgpt_plugin.py --basetemp "D:\Axiangmu\LP Atlas\_muse_fix5_basetemp_fae082354b" -q --tb=short
# 88 passed，退出码 0；一条 Starlette 弃用警告
```

隔离测试未发真实邮件、未调官网注册、未外泄凭证。这是本轮五项边界加上已有相关隔离/兼容用例，不以此前 101 项替代这些新边界。

### 五项是否按最小修法落地

1. **[P1] 阶段与请求归属：已按最小修法落地（隔离通过，无现场证据）。** 动作前 `begin_step` 建立阶段；`request` 发出时绑定 `action_id`，响应按请求关联而非回调时的当前阶段打标；`wait_for` 只消费本次动作的错误。已覆盖点击期间立即返回 403/429/5xx、旧响应延迟到达、以及 predicate 与错误同时满足。若页面已明确显示「你已加入等候名单」，按官网成功口径返回，不以旧错误抹掉候补。
2. **[P1] TTL 本轮到期保护：代码与虚拟时钟用例已落地；现场全程耗时及首尾出口本轮未做。** 派生连接首次代理使用前用单调时钟记录期限；后续外部步骤前及 Muse `checkpoint`/`wait_for`、公共邮箱 `_checkpoint` 中检查。到期抛出 `ProxySessionExpiredError`（不可重试），结束本轮且不换 sid 继续旧会话。未回写已保存配置，未回退直连。
3. **[P1] 保存失败可恢复 Account：已按最小修法落地（隔离通过，无现场证据）。** 正常 `save_account` 受控重试；仍失败时用现有 `SecretBox` 将 Account（含 Cookie）写入任务 `meta_json` 密文，不把原始凭证/Cookie 写入普通任务日志或公开任务快照。提供重新读取并再次本地保存的恢复函数，恢复路径不访问注册接口。隔离用例覆盖「重启」丢掉内存任务后仍能从库恢复并落库，且注册只调用一次。GPT 同样：已返回 Account 后落库失败不得重跑开户；成功路径语义未改。
4. **[P2] 停止/跳过邮箱收尾：已按最小修法落地（隔离通过，无现场证据）。** 未向官网提交的自动领取在停止/跳过时回收为 `available`；已提交或结果未知、以及已开户/候补成功时不盲目回收；指定地址不擅自改状态；停止/跳过不写 `failed`。已补真实临时 Outlook 表的最终状态断言。无 `set_account_status` 的供应商（YYDS 映射）停止时保持兼容、不爆炸。本轮并不消除既有 Outlook 兼容要求，也未做 YYDS 自动收码。
5. **[P2] 诊断脱敏与字符串 failure：已按最小修法落地（隔离通过）。** 日志/诊断 URL 只保留协议、主机和路径，去掉 query、fragment 和用户信息；处理 Playwright 字符串 `Request.failure`；账号结果中的 `landing_url` 同样只保留主机和路径。已用虚构凭证 `callback?code=DUMMY_SECRET` 与 `ERR_PROXY_CONNECTION_FAILED` 验证日志、历史和公开快照均不出现该虚构秘密。

### 仍未做

- 部署：未动 `:8000` / `:8010` / `:5173`，未部 `5174` / `8011`。
- 定向取证、完整 HAR、现有候补窗口导出。
- 真实 Muse 任务、页面刷新验收。
- TTL 现场全程耗时及首尾出口。
- YYDS 自动收码。
- 方案正式收口或部署审核通过。


## 当前执行说明（2026-12-01 01:18 Asia/Shanghai）

用户于 2026-12-01 约 01:15 Asia/Shanghai 明确：本轮暂缓 Codex 审核，继续推进 03/05 方案清单更新。本次只更新文档，不改产品代码，不部署，不向官网注册，不开始定向取证，不 commit/push。方案未正式收口，亦未批准部署审核通过。

上文「2026-12-01 部署前代码复核（Codex）」00:36 发现原文作为历史复核结论保留，不改写成当时已通过。上文「2026-12-01 Grok 实施」01:00 节保留：五项为隔离通过，现场项未执行，不得把无现场证据的项勾成现场完成。下方「最新执行基线（用户确认）」23:55 选择原文保留，不覆盖。

清单当前状态已与 01:00 写回对齐：开工门槛中的 P1/P2 代码与针对性隔离回归已完成；保全证据、YYDS 自动收码、Shifter 定向取证（含 TTL 现场首尾出口）、临时库公共全链、部署 5174/8011、页面真实任务与刷新验收仍未执行。无新增现场证据的项目一律保持未执行。

下一执行顺序：保全证据 → YYDS + Shifter 定向取证 → 临时库公共全链 → 核对端口/进程/数据库后部署 5174/8011 → 页面真实任务与刷新验收。HTTPS 产品选项、Camoufox、补 RT、绑 2FA 和支付仍不在本轮。全局勾选与工作项状态以 [05 执行清单](05-AUTO2-PLAN-CHECKLIST.md) 为权威清单。

## 最新执行基线（用户确认）

以下为交给 Grok 的当前有效输入，后文历史材料不改变这些选择。

| 项目 | 当前决定 | 执行时核对 |
| --- | --- | --- |
| 分工 | Grok 先实施；Codex 复核、复验并在原范围打补丁 | 不同时修改同一实现；交接包含实际文件、测试命令和证据 |
| 邮箱 | **YYDS**，使用用户已保存的 API 配置 | 通过二代公共邮箱工厂和 YYDS 对应适配器读信；不打印 Key，不重新导入 Outlook |
| 代理 | **Shifter**，沿用管理页已设任务出口 | 基础连接取启动快照，每次注册派生独立 sid；轮内检测和执行共用该连接 |
| TTL | **180 秒，已保存并回读验证** | 按完整注册实际耗时再调整；不能只按邮箱超时判断足够，不在轮中主动换 sid |
| 浏览器状态 | 每次尝试全新 BrowserContext，不加载旧会话 | 新开普通 Chrome 无痕窗口不算隔离：仍可能与未关闭的无痕窗口共享状态 |
| 现场参数 | 数量 1、并发 1、重试 0 | 这是本轮取证和验收参数，未决定永久锁死产品能力 |
| 成功口径 | 官网明确“已加入等候名单” | 公共任务还须核对真实保存、日志历史及刷新；Token 完整度单独记录 |
| 开工门槛 | P1 修正及针对性隔离回归先完成 | 不能仅凭旧 34 项测试部署；HTTPS 产品选项保持未开放，直至有契约和验收 |

YYDS 首次执行必须先核对全局供应商标识如何映射到邮箱工厂的实际实现，不能仅改页面显示名。生成/领取地址与固定收件箱两种模式按该适配器实际能力选择；本轮未指定一个旧测试收件地址，禁止从历史记录擅自选用。新任务的地址必须在任务内记录并保持发码、基线、读码、结果同一地址；若适配器不支持指定地址，在提交前明确提示，不静默新建另一个邮箱。域名选择遵循已保存 YYDS 配置，不猜测“域名”和“收件箱”字段可互换。

Outlook 只保留为已有功能兼容性回归，不是本轮真实 Muse 任务的默认供应商。本轮不更改用户邮箱配置，不重复验证普通测试邮件来代替 Muse 自动收验证码验收。

## 审阅入口：本轮目标、真实进度和执行约束

本方案供用户、Grok 和后续执行者共同审阅。本节与“部署前问题清单”规定当前执行顺序；后文 HAR 表是证据，不能理解为接口已经全部实现。跨阶段状态以 05 为唯一权威清单。本文记录的端口、进程和页面是此前观察，执行前必须重新核对，不能当作本轮已探测结果。

**目标：** 给二代增加 Muse 平台，在用户选择的 Shifter 出口下，复用统一邮箱能力，完成注册直至官网明确显示“已加入等候名单”，再由公共任务层保存真实结果、日志和历史。用户认可候补是本阶段成功，但不等同已获得服务使用权。

**当前事实：** 真实入口和 Chromium 引擎已有工作区代码；人工供码的独立浏览器曾发码 201、验码 200、开户 403。另一个已有会话显示候补。两者不是同一次成功注册。34 项隔离回归通过，但 Muse 生命周期用例替换了整个引擎，未覆盖真实浏览器内部步骤。独立 HTTPS、完整成功会话及凭证链未验收，最新代码的运行部署也未在本轮核实。截至 2026-12-01 01:00，P1/P2 代码与针对性隔离已写回并通过后续回归；现场真实任务、部署与定向取证仍未执行。当前执行顺序以文首「当前执行说明」与 05 为准，不必再等 Codex 审核才能继续清单剩余项。

**本轮不扩展：** 不新增 Muse 独立任务系统、数据库或队列；不更换 GPT 协议；不自动实施 2FA、支付、邀请、激活和外部上传。Token 与续期需要完整调查，但没有证据时不承诺支持，不伪造字段。只替换邮箱供应商不需要改 Muse 协议。

推荐执行顺序如下，证据采集与产品修复可独立推进，但不能带着已知状态误写风险部署产品。

| 阶段 | 要做什么 | 输出及进入下一步的条件 |
| --- | --- | --- |
| 1 证据保全 | 导出现有候补窗口；保留三份原件和现有会话 | 原始资料本机保存，输出脱敏索引，说明覆盖范围；导出失败则记缺口 |
| 2 部署前修正 | 按下方 P1/P2 清单处理状态、YYDS/统一邮箱边界、错误和结果关联，接入每轮独立 sid | 最小代码改动及针对性隔离用例；不得用原 34 项代替新增路径验证 |
| 3 定向取证 | 独立 Chromium 完整录一次，YYDS 自动收码、Shifter 新 sid、TTL 180 秒、数量/并发 1、重试 0 | 明确成功或首个失败及实际耗时；成功后同会话刷新一次；按后文 A–E 执行 |
| 4 浏览器产品验收 | 复核实际服务与配置后部署浏览器实现，从二代页面提交 | 自动收码、候补、账号保存、任务历史刷新全链一致；失败如实记录 |
| 5 HTTPS 实现 | 依据已证实的状态机实现 Muse 协议执行器 | 公共层不复制；浏览器与协议是可选执行器，不串行叠加 |
| 6 协议单独验收 | 从同一公共注册入口选择协议执行器运行 | 同一完成标准；单独记录 Token 完整度、状态恢复和失败路径 |

若阶段 3 未取得成功契约，已明确的浏览器边界修正仍可完成；纯 HTTPS 未确认部分不能猜测实现。阶段 4 若无法达到候补，只能报告该次真实失败，不宣称 Muse 已上线通过。

### 部署前问题清单：证据、最小改法和验收

下表是源码复核发现的具体问题与最小改法，原文保留备查，不改写成复核当时就已通过。P1 表示影响正确结果或账号状态；P2 表示影响兼容、排错和可维护性。2026-12-01 01:00 起，对应代码与隔离已落地，现场与部署项仍未执行，见文首 Grok 实施节与当前执行说明。

| 编号 | 当前证据及影响 | 最小修改要求 | 必须验证 |
| --- | --- | --- | --- |
| P1-1 账号误标 | MusePlatform.check_valid 恒 False；api/accounts.py 的单账号检测会将其写为 invalid。scheduler 批量检测当前只选 registered/trial/subscribed，通常不选 waitlisted，不能笼统说所有批量候补检测都会误标 | 将未支持检测表示为“不支持/未确认”，调用方不写无效状态；不改成恒 True | 对真实模型替身调用单账号检测，候补状态不变；GPT 原检测不变；未来实现探测后再单独验 |
| P1-2 邮箱生命周期 | resolve_mailbox/get_current_ids 在浏览器 try 之前；若自动领邮箱后基线读取或 Playwright 初始化失败，现有 except 无法收尾。except Exception 还会把停止/跳过统一写 failed | 从邮箱领用后就有统一收尾；停止、跳过、读取失败、成功分别处理；清理异常不能覆盖原始错误；固定地址按供应商策略保留状态 | 基线失败、浏览器启动失败、读码停止、跳过、真实失败和成功各验证一次最终租用状态；运行库不参与 |
| P1-3 候补结果不应被辅助错误抹掉 | 官网候补识别后先 set_account_status，再构建含 context.cookies() 的 Account；任一步异常会丢失已确认结果并可能触发重试。save_account 失败也可能使公共层重跑开户 | 区分官网结果、邮箱收尾、凭证收集、账号持久化的完成状态；官网成功后不自动重做开户，保留可恢复结果和具体失败原因；沿用已有任务存储，不另建系统 | 注入邮箱更新、Cookie 读取及本地保存失败：不得再次发码/开户，不报虚构完整成功，能识别官网已候补、本地哪一步未完成 |
| P1-4 阶段与错误分类 | wait_for 任一 native HTTP >=400 都抛 NonRetryableRegisterError；响应仅按接口名覆盖，旧错误可能影响后续阶段；predicate 成功又先于错误检查 | 按当前请求/阶段和官网错误类型分类；暂态、拒绝、条款过期、验证码错误分别记录。不能把所有 403/429/5xx 归同一原因，也不能在未知开户结果时自动重试建号 | 历史错误不污染新阶段；明确 registrationBlocked、条款版本错误、429/5xx、超时和已成功后错误按各自策略处理。取证模式始终重试 0 |
| P1-5 失败历史关联 | api/tasks.py 成功历史带 task_id；最终失败 _save_task_log 调用没有 detail.task_id。current_email 在进入 register 前读取，自动领用后失败时未保证反映实际地址 | 所有结果统一携带本次 task_id、实际邮箱及已知失败阶段；沿用原历史表，日志字段脱敏；每个逻辑账号最终一条结果，轮次过程放实时日志 | 自动邮箱失败能按实际邮箱/任务 ID 找到，刷新可查；成功、失败、停止、跳过的计数与历史语义一致 |
| P2-1 邮箱供应商耦合 | Muse resolve_mailbox 直接查 Outlook 表并做 isinstance 判断，指定邮箱仅支持 Outlook | 已有地址解析归邮箱层，Muse 消费统一 MailboxAccount；自动分配保留现有供应商；不支持指定地址的供应商在提交前明确拒绝，不私自建新箱 | Outlook 指定地址及一种拟用供应商的隔离契约测试；真实收码只验所选供应商，不声称全部供应商都通过 |
| P2-2 页面等待与分支 | 当前中文精确选择器依赖 locale，进入资料页必须看到姓名；只记录少数 native 状态；未处理本次未观察到的所有分支 | 保持已证实流程，补阶段诊断、requestfailed、导航与可见提示；遇到已有账号、核验、未知页面准确停下，不编造跳转。选择器变更以实际页面为准 | 发码失败、验码失败、未知页、候补以及超时各能定位；headed/headless 分别验，不以 headed 成功代表 headless 通过 |
| P2-3 Shifter 真实路径覆盖 | 当前 Muse 生命周期测试使用 manual 出口并替换引擎；Shifter 旧 Muse 用例走模拟入口 | 增加真实 Muse 插件路径的隔离用例，核对快照传入浏览器 launch；实际网络与自动收码现场另验 | Shifter 成功/失败、不回退、运行中改配置仍用旧连接、浏览器拿到相同连接；探测 IP 不冒充注册请求全程固定 IP |

以上最小改法是本轮 Muse 接入质量修正，尚未执行。若实现时需要改变其他平台业务语义或扩大数据结构范围，先明确影响和最小替代方案，不借此重构整个项目。

### Grok 复核时需要明确回复的事项

1. 是否认可“统一任务层 → 平台插件 → 可选浏览器/HTTPS 执行器 → 统一 Account”的边界？邮箱解析是否应留在邮箱层？如不同意，请指出具体调用和替代方案。
2. P1-1 至 P1-5 的源码依据是否准确？尤其区分单账号检测与批量筛选、逻辑账号最终结果与每轮实时日志、官网已候补与本地持久化失败。
3. 修复是否只改变 Muse 必需路径？如需改公共层，明确 GPT/iCloud 受影响行为和对应回归，避免顺手重构。
4. 证据是否足以判定每个接口必要性？四步失败 HAR、独立 bootstrap 和已有候补页不能合并宣称同一次成功。补抓应验证这些连接关系。
5. RT、ID Token、Session 及上传哪些已有实际契约，哪些还没有？请逐项回复，不以 GPT 支持作为 Muse 支持的依据。
6. 是否满足部署前门槛？逐项引用隔离结果与现场证据。文档补全不算代码修复，代码修复不算部署，独立浏览器成功不算公共任务入库通过。

本轮审阅结果：需要上述修订，不能直接按旧顺序部署。本文和 05 已更新执行门槛，产品代码、服务和运行数据未在本次审阅中改变。

### Grok 六项反馈复核与执行边界补充（2026-11-30）

已对照当前源码复核 Grok 的六项反馈：架构边界、P1-1～P1-5、HAR 不能拼接为成功、凭证未证实和部署门槛均与当前证据一致。补充以下执行说明，避免实施时遗漏或扩大范围：

- 公共层原则上保持最小修改，但“只允许账号检测、失败历史、已有地址解析三类”不足以完成 P1-3。官网已确认候补后若公共 save_account 抛错，仍必须阻止外层重新开户。允许为此补充最小的结果/异常传递及重试判断，不改 GPT/iCloud 既有成功语义，必须有保存失败不重复注册的用例。每轮 Shifter 派生会话也按本方案已有要求接在统一出口入口，不另造配置源。
- `frontend/src/pages/Proxies.tsx` 当前仍有两处“Muse 模拟注册”文案，确属残留。改为描述当前真实注册入口的准确文案；需保留“浏览切换不等于设为任务出口”的说明。产品源码本轮尚未修正。
- 数量 1 / 并发 1 / 重试 0 是本次定向采集和现场验收的执行参数。将产品永久锁定为 1/1/0 是额外能力限制，目前没有用户明确决定；不得以本轮测试要求推导永久锁定。若仅调整 Muse 表单初始值，也需核对全局配置回填是否覆盖，不改变其他平台默认值。
- Grok 提及自动开户涉及官网条款属于待核对约束。本轮没有重新读取最新条款正文，不据该转述新增永久产品限制；实际操作使用官网当次条款及用户明确选择，必要的用户验证保留人工步骤。
- “真实任务全链”和“隔离全链”必须分开：隔离用例不得发真实邮件/调用开户/外传凭证，正式库不参与；真实任务按 1/1/0 执行并记录官网结果。

本次复核只更新文档，不开始 Grok 负责的 P1 实施、不部署。另有用户明确授权的配置变更：Shifter TTL 已从 60 改为 180 秒并回读核对，其他连接参数保持一致；单次出口查询 HTTP 200。此结果不代表 180 秒持续稳定或 Muse 注册成功，已有任务连接快照不被回写。

## 当前决定和完成标准

用户已明确要求把 Muse 接入二代真实注册任务，复用 GPT 的外围流程。正式页面切换到真实任务接口 `POST /api/tasks/register`。原 Muse 模拟入口退出产品流程，历史模拟资料和测试夹具仅作回归参考。

本阶段的完成标准是从注册入口填写邮箱、完成邮箱验证和账户资料提交，官网明确显示「你已加入等候名单」。该结果计为任务成功，账号保存为 `waitlisted`，展示「已加入等候名单」。邀请、激活和工作台使用权限分别记录，后续能力随真实依据接入。

缺少公开开发者注册文档时，可继续通过用户授权的官网操作和本机网络记录研究真实流程。接入必须以当次请求证据为准，保留官网返回的限制和错误。年龄或身份核验需要用户提供相应资料并按官网流程完成。

本轮采用两阶段实现顺序（浏览器和 HTTPS 为替代执行器，不是上下串行的架构层）。

1. 将真实浏览器执行层接入二代公共任务，使用已实测的官网页面完成发码、验码和资料填写，验证端到端任务记录。
2. 依据本机 HAR 和现场记录实现 Muse 独立 HTTPS 协议层。协议模式明确可用后，增加对应执行器选项。

浏览器执行和纯 HTTPS 协议执行各自验收，记录实际采用的方式。

## 已获取的现场依据

### 官网和本轮测试

- 已有会话在 `/access` 显示「你已加入等候名单」，用户确认候补阶段算成功。该证据来自已有会话。
- 此前独立浏览器测试指定邮箱为 `WarsingSoftich3492@outlook.com`，出口选择已保存的 Shifter 任务出口。这是历史输入；当前执行供应商已改为 YYDS。
- Playwright Chromium 使用独立 BrowserContext，通过已保存 Shifter 连接访问官网。任务出口启动校验通过。
- 官网发码后，用户提供验证码。`confirm-otp` 返回 HTTP 200，进入「完成账户创建」。
- 用户指定姓名随机采用日本姓名，本轮填写 `Haruto Tanaka`，生日由用户指定为 `1990-01-01`。
- 自定义生日控件最初被误当成原生 select，临时测试脚本已改为点击 combobox 后选择 option。现场核验年月日为 `1990`、`1 月`、`1`。
- 用户确认最终提交后，`register-completion` 返回 HTTP 403，页面显示「你目前无法创建新账户」。本轮开户到候补验收失败，拒绝原因未确认。
- 中途另一轮曾显示「我们的条款已更新。请重新开始查看条款」，已重新从官网入口发码。协议实现必须使用当前会话返回的条款版本。
- Camoufox 在创建页面阶段卡住，启动日志出现图形渲染异常，随后停止该测试进程。Camoufox 路线为受阻，具体启动故障仍待定位。

用户既有手动经验提出 IP 限制作为工作假设。当前 HTTP 响应没有提供足以确定原因的信息，后续只按新增证据更新判断。

### 本地网络材料

已只读检查以下材料，敏感值留在本机。

- `C:/Users/ls569/Downloads/muse.ai.har`
- `C:/Users/ls569/Downloads/muse3.ai.har`
- `C:/Users/ls569/Downloads/muse4.ai.har`
- `C:/Users/ls569/Downloads/Muse-age-verification-2026-11-29/`

本轮提取请求路径、方法、状态码、正文结构和头部名称。原始 Cookie、验证码、Token 和邮箱服务密钥不写入方案或任务日志。

## Muse 已确认的 HTTPS 请求序列

主机为 `https://muse.ai`。下表为本地 HAR 观察结果，正文类型为 `application/json`。

| 顺序 | 方法与路径 | 请求字段 | 已观察响应 |
| --- | --- | --- | --- |
| 1 | `POST /api/auth/native/restart` | 观察到空对象及含 `resume` 布尔字段的变体 | HTTP 201。返回 `csrf_token`、`flow_state`、`tos`、`saved_accounts_available`、`saved_accounts`、`password_encryption` |
| 2 | `POST /api/auth/native/send-otp` | `contact_point`、`region`，均为字符串 | HTTP 201。返回 `registration_state`、`password_login_available`、`flow`、`has_muse_account` |
| 3 | `POST /api/auth/native/confirm-otp` | `otp_code` 字符串，`remember_device`、`supports_muse_link_transparency`、`security_key_related_origins` 布尔值 | HTTP 200。返回 `registration_state`、`requires_name`、`masked_contact`、`tos` |
| 4 | `POST /api/auth/native/register-completion` | `date_of_birth`、`first_name`、`last_name`、`tos_content_version` 字符串，以及 `remember_device` 布尔值 | 当前 HAR 及本轮观察为 HTTP 403。错误对象有 `type`、`title`、`detail`、`status` |

`restart` 观察到 `x-hatch-waterfall-id`。其余三步观察到 `x-hatch-caa-reg-entry-point`、`x-hatch-csrf-token`、`x-hatch-waterfall-id`。

协议实现还需核对字段值的语义、Cookie 演变、CSRF 更新、条款版本结构、跳转与成功结果契约。字段名只作为已观察依据，不能直接推断所有账号和会话都具有相同要求。旧 HAR 中的会话凭据不得作为新任务的固定配置。

`POST /api/auth/check` 曾返回 HTTP 403，该接口状态与账户创建接口分别记录。`/api/auth/caa-events` 是观察到的事件请求，其对注册的必要性尚待核对。

## 复用二代公共链路

真实任务入口采用以下路径。

`Muse 注册页面 → POST /api/tasks/register → enqueue_register_task → _run_register → MusePlatform.register() → Muse 注册执行层 → Account → save_account → 日志、历史、计数及任务快照`

- 任务启动复用 `core.shifter.prepare_task_exit()`，固定本次连接快照。Shifter 校验失败时结束任务，记录原因。
- 邮箱复用 `create_mailbox()` 和 `BaseMailbox`，收码沿用邮件 ID 基线、发码时间窗和停止检查。指定已有地址时，必须绑定同一收件箱，避免消耗另一个地址后向指定地址发码。
- `register()` 成功返回 `Account`，保存邮箱、实际取得的会话资料和候补状态。密码、Access Token、Refresh Token、ID Token 按 Muse 实际返回的内容填写。
- 任务成功写历史并更新计数。批次完成沿用 `done`，单条失败明细明确记录错误。注册拒绝、条款过期等不可重试结果应结束该账号本轮处理。
- 历史中记录任务 ID 和账号阶段，刷新后仍可找到同一次结果。
- GPT 的外部同步入口当前按平台分支处理。Muse 上传目标和凭证格式未确认，现阶段同步函数对 Muse 返回空结果。后续有适配依据后再添加具体上传能力。
- 绑定 2FA、补 RT、支付、邀请、激活和多平台扩展列入后续独立范围。

## 执行层实现

### 浏览器执行层

使用项目 `.venv` 中的 Playwright Chromium，支持 `headed` 和 `headless`。每次运行建立独立上下文并传入任务代理。操作页面真实控件，按响应和页面状态推进，最终必须看到候补成功文案才返回成功。

收码从二代邮箱适配器取得。正常关闭本次创建的浏览器。遇到官网身份核验、限制、验证码或页面变更时准确记录当前阶段，保留失败原因。

Camoufox 先解决本机启动故障，再评估是否作为可选执行器。当前产品未声明该执行器可用。

### Muse HTTPS 协议层

复用项目已有 `curl_cffi` 和代理解析能力，Muse 维护独立会话与请求状态。按上方真实序列实现，跟踪当前会话返回的 Cookie、CSRF 和条款信息。

浏览器抓到的敏感头部只用于分析其来源及生命周期。新任务需要从自己的会话取得相应值。发码、验码、提交和候补结果各自处理 HTTP 错误、协议错误与超时。

最终以同一邮箱、同一任务 ID 的现场结果验收。当前尚缺成功开户响应和候补落地的完整请求证据，协议模式暂不在前端声明可执行。

## 页面与配置

- `/platforms/muse` 为 Muse 真实注册入口，复用注册页表单和任务日志。
- `/register` 增加 Muse 平台选项，支持本阶段实现的执行器。
- 表单包含姓名、出生日期、条款确认，以及现有邮箱、数量、并发、重试配置。
- `/accounts/muse` 展示 Muse 记录，候补状态显示「已加入等候名单」。
- `/running-tasks`、`/history` 复用公共查询和日志入口。
- `/proxies` 的「设为任务出口」控制真实任务，邮箱配置继续沿用现有设置。

## 当前实施和验证状态

| 项目 | 状态 | 依据 |
| --- | --- | --- |
| 四步开户结构提取 | 通过 | 已提取四步请求结构；完整成功契约仍未确认 |
| 官网 Chromium 发码、验码和资料填写 | 通过 | 现场发码 201、验码 200，生日选择已核验 |
| 本轮账户创建到候补终点 | 失败 | `register-completion` HTTP 403，页面提示无法创建新账户 |
| Muse 公共任务接入代码 | 代码/隔离已完成，现场未执行 | 真实入口、浏览器执行层、公共任务保存与 P1/P2 最小修法已写回，2026-12-01 隔离回归通过；线上真实任务尚未执行 |
| 定向隔离回归 | 通过 | 2026-11-30 的 34 项，以及 2026-12-01 预部署与五项边界相关隔离（含 GPT/iCloud 兼容，合计 88 项）均通过。成功路径仍使用替身或临时库，不能据此认定官网成功或部署通过 |
| 前端构建 | 通过 | 最终页面调整后 `npm run build` 复跑通过，存在现有大包体积提示 |
| Muse 纯 HTTPS 协议层 | 未执行 | 仅取得部分结构，完整候补及凭证契约未确认 |
| Camoufox 现场流程 | 受阻 | 创建页面阶段卡住，需要定位启动故障 |
| 部署和页面复查 | 未执行 | 现运行实例未重启加载本轮后端增量 |

「未执行」对应现场执行或部署验收，代码编写进度在依据栏单独记录。

## 验收与部署顺序

1. P1/P2 及每轮出口的代码与针对性隔离已完成，现有 34 项不能替代这些新增验收。当前先保全现有候补窗口证据；不得关闭、刷新或清理该窗口。导出失败则记缺口，不把未完成导出标成现场完成。
2. 再做 YYDS + Shifter 定向取证：独立 Chromium 完整录制，自动收码与人工供码分别验收，并记录 TTL 现场全程耗时及首尾出口。本次文档更新不开始取证。
3. 使用临时库验证从真实任务 API 到账号保存、日志、历史和任务快照的公共全链。失败测试核对零成功账号及终态可查询。
4. 核对端口、进程和数据库后，在此前的 `5174 / 8011` 实例部署本轮通过检查的代码，沿用 `D:/systemCache/snow-shifter-dev-taskexit.db`。启动使用项目 `.venv/Scripts/python.exe`，部署前记录并核对目标监听进程和数据库。该库包含用户现有配置，测试夹具只使用临时库。不重启现有 `:8000` / `:8010` / `:5173`。
5. 用户从 Muse 页面发起一次真实任务，确认二代邮箱适配器读码和任务使用 Shifter。记录任务 ID、各阶段 HTTP 状态与最终页面。
6. 官网明确进入候补后，核对账号为 `waitlisted`、成功数为 1，刷新历史和账号页再次确认。若返回 403，记录真实失败，继续调查当前失败点。
7. Muse 协议层（HTTPS）取得完整依据后再单独实现和验收，并回归受影响的 GPT、iCloud 入口和公共任务路径。HTTPS、Camoufox、补 RT、绑 2FA 和支付仍不在本轮。

用户已授权真实任务接入和部署。2026-12-01 约 01:15 明确本轮暂缓 Codex 审核、先对齐清单，不开始部署或定向取证。部署状态保持按现场事实记录。全局执行顺序和状态以文首「当前执行说明」和 [05 执行清单](05-AUTO2-PLAN-CHECKLIST.md) 为权威清单，Shifter 基线见 [06 验收材料](06-SHIFTER-TASK-EXIT-ACCEPTANCE.md)。

## 当前代码架构核对与链路图（2026-11-30）

本图依据当前工作区源码，不表示运行实例已加载这些增量。实线为已有代码调用，虚线为待实现能力。图中的网页步骤是执行器内部行为，不是新增架构层；两条执行器路径互为选择。

```mermaid
flowchart TD
    UI[共用 RegisterTaskPage<br/>GPT / Muse 注册页] --> API[POST /api/tasks/register]
    CAT[平台目录 / manifest<br/>展示与能力校验] --> API
    API --> TASK[公共任务层 api/tasks.py<br/>校验 / 调度 / 并发 / 重试 / 停止]
    TASK --> EXIT[统一任务出口<br/>手动代理或 Shifter 快照]
    EXIT --> FACTORY[公共邮箱工厂 create_mailbox]
    FACTORY --> DISPATCH[core.registry 选择平台插件<br/>注入配置 / 邮箱 / 日志 / 任务控制]
    DISPATCH --> GPT[ChatGPTPlatform.register]
    DISPATCH --> MUSE[MusePlatform.register]
    GPT --> GPTENGINE[GPT 注册执行层<br/>协议 / Token 处理]
    MUSE --> BROWSER[MuseRegistrationEngine<br/>当前 Playwright Chromium]
    MUSE -.未来选择执行器.-> HTTPS[Muse 独立 HTTPS 执行层<br/>尚未实现]
    BROWSER --> WEB[Muse 官网真实页面<br/>发码 / 验码 / 提交 / 候补识别]
    BROWSER --> MAIL[已注入的邮箱适配器<br/>邮件基线 / 等待验证码]
    WEB --> RESULT[统一 Account 结果<br/>Muse 明确候补才 waitlisted]
    GPTENGINE --> RESULT
    HTTPS -.待证实协议契约.-> RESULT
    RESULT --> SAVE[公共 save_account<br/>现有账号表 / extra_json]
    SAVE --> HISTORY[公共任务日志 / 历史 / 计数 / 快照]
    HISTORY --> QUERY[任务轮询 / 历史页 / 账号页]
    SAVE --> SYNC[公共后台同步入口<br/>按平台选择适配器]
    SYNC --> GPTSYNC[GPT 已有外部同步]
    SYNC --> MUSESYNC[Muse 当前无上传适配<br/>返回空结果]
    WEB --> FAIL[错误交回公共任务层<br/>失败终态 / 日志 / 不保存成功账号]
```

架构判断：共用任务、邮箱工厂、出口入口、数据库和后处理框架仍在；Muse 作为新增平台插件接入。当前未新增 Muse 独立数据库、独立队列或独立生产调度器。后续 HTTPS 实现应放在 Muse 执行层内，继续返回统一 Account，不复制公共任务系统。GPT 的具体认证接口和 Token 交换不能成为 Muse 的依赖。

当前需关注的边界问题（本次核对不修改产品逻辑）：

1. **单账号检测存在误标风险。** `platforms/muse/plugin.py` 的 check_valid 固定返回 False；`api/accounts.py` 的公共检测会据此把状态写成 invalid。候补不代表失效。部署前最小处理应使未实现检测保持“不支持/未确认”，保留原状态；不能改成恒 True。实际状态探测取得证据后再实现。
2. **指定邮箱存在平台耦合。** MuseRegistrationEngine.resolve_mailbox 直接引用 OutlookMailbox、OutlookAccountModel 和数据库，其他阶段则使用统一邮箱接口。后续应将“按已有地址解析邮箱”的供应商能力归还邮箱层，Muse 只消费 MailboxAccount。当前指定地址仅支持导入的微软邮箱，不宣称已覆盖所有供应商。
3. **平台目录有两处登记。** registry 负责实际插件类，catalog / manifest 负责展示与能力校验；目前职责可区分，但新增平台时必须核对两边一致，防止页面可选而执行不可用。无需为本轮另造第三套注册表。
4. **凭证链尚未完整。** Muse 目前成功返回代码只保存 Cookie 和候补信息，没有已实现的 RT、ID Token、Session Token 获取链。它们按上文调查清单保留待办，不添加占位值，不复用 GPT 协议。
5. **模拟已退出产品插件。** 公共模拟测试基础设施仍存在；默认 Muse manifest 只有 register，插件不提供模拟函数。测试夹具注入只发生在隔离测试中，不与真实账号保存相连。

验收口径：架构主干核对通过；账号检测风险尚未修复；供应商解析耦合需在后续最小改动中收拢；纯 HTTPS 和凭证链仍未实现。本次未部署、未写运行数据。

## 原有改动保护

工作树存在用户和既有任务的多处未提交改动。提交或回退前逐项核对本轮增量，保留既有 Shifter、邮箱、日志和 GPT 修复。运行数据与 `.env` 持续保留。临时测试脚本、隔离库和浏览器只清理本轮创建的资源。

## 2026-11-30 HAR 复核与完整流程拆解

本节补充并细化上文。所有“已确认”都附证据；静态代码分支与现场请求分别记录。上文“真实请求结构调查通过”仅指四步开户结构提取通过，完整候补成功协议契约尚未取得。

### 材料与缺口

三份文件已经在本机，无需重复下载，原件未修改。脱敏结构记录见 [HAR POST 取证清单](evidence/muse-har-post-inventory-2026-11-30.json)，包含 SHA-256、条目索引（从 0 开始）、状态码和字段类型，不含字段值和凭证。

| 文件 | 条目数 | 实际内容 |
| --- | --- | --- |
| muse.ai.har | 96 | bootstrap、OIDC 回调、年龄验证页、鉴权检查 |
| muse3.ai.har | 246 | 发码、验码、资料提交 403 |
| muse4.ai.har | 275 | 发码、再次发码、验码、资料提交 403 |

Downloads 递归查找只有这三份 HAR。现有无痕窗口 `/access` 本轮仍直接显示“你已加入等候名单”，但这不等同取得完整成功 HAR。Network 存有后续 check 403 和事件日志；导出未完成，窗口没有刷新或关闭。不能宣称第四份文件已经保存。

三份 HAR 的业务请求没有 Cookie / Set-Cookie 头，cookies 数组为空，不能据此认定网站不使用 Cookie。成功开户响应、Cookie 演变、候补判定与会话恢复仍缺证据。脚本翻译字典中的候补文案只证明有该翻译，不能作为开户成功证据。

2026-12-01 11:43 Asia/Shanghai 补记：上文「现有无痕窗口仍显示候补、导出未完成、窗口没有刷新或关闭」是 2026-11-30 当时记录。本轮现场核对该窗口已不在桌面；已复制三份原件与关键 netlog 并写脱敏索引，第四份窗口现场 HAR 仍未能导出。详见文首「方案 A 已有材料保全与窗口缺口」。不得把已有三份 HAR 或本次保全写成完整成功契约。

### 实际发生的业务 POST

前四项主机是 `https://muse.ai`，JSON 字段见上文。每个条目均可用原件索引复核。

| 路径 | muse.ai.har | muse3.ai.har | muse4.ai.har |
| --- | --- | --- | --- |
| /api/auth/native/restart | 未出现 | 81、206：201 | 80、247：201 |
| /api/auth/native/send-otp | 未出现 | 119：201 | 199、232：201 |
| /api/auth/native/confirm-otp | 未出现 | 193：200 | 237：200 |
| /api/auth/native/register-completion | 未出现 | 203：403 | 243：403 |
| https://auth.meta.com/hatch/session/bootstrap/ | 0：302 | 未出现 | 未出现 |
| /api/auth/check | 76：403 | 未出现 | 未出现 |
| /api/auth/caa-events | 未出现 | 12 次：202 | 16 次：202 |

bootstrap 为 urlencoded 表单，字段 `frl_access_token`；之后实际出现 `GET https://auth.meta.com/oidc/callback/`，查询参数名为 code、state，302 回到 Muse。GET 回调也属于协议链的一部分，不能只实现 POST。

check 的实际错误为 `type: hatchAdmissionInvalidated`、`reason: activation`、`status: 403`。它不是 register-completion 的错误，不能混为同一个失败。事件接口 caa-events 的必要性尚未验证。

其余 POST 有 falco、营销 context、访问统计、Vercel vitals 和第三方广告统计。取证清单保留归类与次数，没有证据把它们都列为开户必需。api.muse.ai 在三份文件里只有图片/视频 GET、OPTIONS，没有观察到开户 POST。

### 官网脚本中找到的后续分支

以下是随 HAR 保存的官网代码，不代表请求已经实测成功。

| 接口 / 分支 | 证据 | 方法和结构 | 结论 |
| --- | --- | --- | --- |
| auth_meta_session.frl_access_token | muse3 / muse4 条目 61 | 检查对象及非空字符串 | 存在这种响应读取逻辑，当前失败开户未取得该字段 |
| /hatch/session/bootstrap/ | muse.ai 条目 54、muse3 条目 55 | 隐藏 form POST，urlencoded：frl_access_token | 与实际 bootstrap 互相印证，仍不是同一会话的完整成功链 |
| /api/auth/save-account | muse.ai 条目 58 | POST，same-origin、no-store，无显式正文，sessionStorage 控制一次性执行 | 保存本设备账号的注册器；三份文件无实际请求，不能当加入候补接口 |
| /api/auth/check | muse.ai 条目 39 | POST，include credentials、no-store，无显式正文 | 会话检查和失效处理 |
| /api/auth/native/saved-accounts | muse3 条目 61 | POST `{}`，带当次 CSRF | 已有账号选择分支，未实测 |
| /api/auth/native/start | muse3 条目 61 | POST 初始化分支 | 本次走 restart，不能擅自增加必经步骤 |
| /api/hatch/age-verification/start | muse.ai 条目 73 | POST JSON，返回 attempt_id、uploads；入参字段仍待核对 | 条件核验分支，未实测 |
| /api/hatch/age-verification/upload | 同上 | POST multipart：attempt_id、kind、upload_medium、file | 本轮不上传核验资料 |
| /api/hatch/age-verification/submit | 同上 | POST JSON：attempt_id、file_handles | 未实测 |
| /api/hatch/age-confirmation/linking-web-auth-completion | 同上 | POST JSON：attempt_id | 条件年龄关联验证，未实测 |
| /api/auth/checkpoint/terminate | muse.ai 条目 39 | POST urlencoded：destination、return_to，条件字段 sessionBindingId、checkpoint_url | checkpoint 收尾，不是注册成功接口 |
| /api/auth/session/reset | muse.ai 条目 39、muse3 条目 50 | POST JSON：sessionBindingId | 重置/终止会话，不能误作刷新 Token |
| /api/hatch/trpc | muse.ai 条目 64 | 仅确认 RPC 客户端基址 | 过程名、方法、参数未确认，不能据此虚构候补请求 |

`/access/waitlist`、`/request-early-access` 目前只在路由识别代码中找到，没有可证的“加入候补 POST”。候补如何落地仍需成功会话取证，不虚构接口。

### 按 GPT 本机流程逐项对照

GPT 对照来源：`platforms/chatgpt/plugin.py`、`registration_engine.py`、`chatgpt_registration_mode_adapter.py`、`api/tasks.py`、`core/db.py`。下列“待确认”是具体待办，不表示 Muse 已支持。

| 环节 | GPT 作为对照 | Muse 当前情况与待办 |
| --- | --- | --- |
| 平台和入口 | 页面→公共任务 API→插件 register | 真实 register 增量已写，部署现场待验；产品退出模拟 |
| 表单 / 任务校验 | 邮箱、数量、并发、执行器、失败轮数 | 复用公共层，加 Muse 姓名、生日和条款校验 |
| 代理 / 出口 | 启动固定 Shifter 连接快照 | 复用；校验失败终态失败，禁止回退直连 |
| 邮箱分配 | 已保存配置→工厂→适配器 | 绑定本次指定邮箱，不消耗另一个地址；真实自动收码待验 |
| 邮件基线 | 旧邮件 ID、发码时间 | 已写对应调用，现场收码仍需验证 |
| 执行器 / HTTP 会话 | 独立协议层和浏览器执行器 | 当前 Chromium；纯 HTTPS 尚未实现，不能混称 |
| 首页 / CSRF / 初始化 | GPT 自己的 warmup、CSRF、授权 | Muse restart 和当前 CSRF 有证据，Cookie 生命周期未确认 |
| 平台请求校验 | GPT Sentinel | Muse Hatch 头来源与生命周期逐项核对，不能复制 Sentinel |
| 发码 | GPT 发码接口 | Muse send-otp 实测 201；官网 region 从 Locale 提取，不能当出口地区证明 |
| 收码 | 邮箱适配器 wait_for_code | 浏览器现场曾由用户供码；二代自动收码单独验收 |
| 验码 | 校验后读取下一步 | confirm-otp 200；读取 registration_state、requires_name、tos，不凭 200 认定开户成功 |
| 密码 | GPT 生成密码 | 本次 Muse OTP 分支没提交密码；脚本有条件 password 与 password_encryption，未实测，不填虚构密码 |
| 姓名生日条款 | GPT create_account | Muse register-completion 当前 403；条款版本必须来自当前会话 |
| 完成响应 / 跳转 | GPT AuthResult | Muse 成功契约缺失；脚本有 redirect 和 auth_meta_session，需实测 |
| 会话建立 | GPT 授权回调和 session | Muse bootstrap / OIDC 有片段证据，需同一次新会话串联 |
| Access Token | GPT access_token | Muse 同类 API Token 未确认，frl_access_token 不自动等同 |
| 注册末段换 RT | GPT refresh_token 模式尝试 Codex OAuth，access_token_only 跳过 | Muse 换取、刷新端点未确认，列入调查；不调用 GPT 端点代替 |
| ID Token | GPT id_token | Muse 来源、用途、账号归属未确认 |
| Session | GPT session_token | Muse 会话载体、恢复和失效方式未确认；sessionBindingId 不能当登录 Token |
| Cookies | GPT cookie_header | Muse 成功后 context.cookies() 保存代码已写，现场成功入库未验 |
| 账号 ID / 地区 | GPT 结果中的账号信息 | 脚本能读 frl_account_id，当前失败轮未取得；地区不从代理位置冒充 |
| 账号阶段 | GPT 已注册等状态 | Muse 明确候补才 waitlisted；激活和服务使用权分开 |
| 入库 | 公共 save_account，同平台同邮箱更新 | 只保存真实结果；403、超时、模拟结果不得写为真实成功账号 |
| 代理成功标记 | 手动池 report_success，Shifter 不写手动池 | 复用该分支；连接快照不保证动态 IP 不变 |
| 日志 / 历史 / 计数 | success 明细、task_id、持久化快照 | 同一邮箱、任务 ID、waitlisted、成功数对齐，刷新再查 |
| 自动上传 | 平台分支和用户配置控制 | Muse 接收方及凭证格式未确认，不能上传 GPT 格式 |
| 停止 / 跳过 / 重试 | 公共任务控制和 AttemptResult | 403和条款失效明确失败；不得重试后覆盖真实失败记录为虚构成功 |
| 绑 2FA / 手机核验 | GPT 有平台流程与独立开关 | Muse 接口、适用性未确认，后续研究 |
| 补 RT / 手动刷新 | GPT 平台动作 | Muse 未找到契约前不声明可用 |
| 状态探测 | GPT 本地/订阅状态检查 | Muse 登录、候补、激活、服务可用分别核对；check_valid 当前恒 False 不是最终探测实现 |
| 升级链接 / 支付 | GPT 可选后续操作 | Muse 无已确认链路，本轮不实施 |
| 收尾 / 部署 | 资源清理、加载版本核对 | 保留用户窗口和真实数据，只清理本次资源，部署待验 |

### 凭证完整度与注册末段的独立验收

GPT 的本机 RegistrationResult 确实有 access_token、refresh_token、id_token、session_token、cookie_header。默认尝试 RT 不代表每次必得；本机也有“账号已成功但 RT 缺失”的处理。Muse 不能因候补成功就被标成凭证齐全。

| 内容 | 必须取得的证据 | 保存 / 验收要求 | Muse 当前结果 |
| --- | --- | --- | --- |
| 邮箱 / 密码 | 实际认证方式和本次输入 | OTP 无密码保持空，邮箱密码不能当 Muse 密码 | 邮箱路径已写，成功入库未验 |
| frl_access_token | 成功返回位置、用途、有效期 | 单独保留真实语义，脱敏日志，不自动映射为 API Token | 静态结构和 bootstrap 片段 |
| Access Token | 来源、用途、有效期 | 证实后才确定 Account.token / extra 映射 | 未确认 |
| Refresh Token | 交换/刷新端点、方法、content-type、grant、客户端、作用域、轮换规则 | 用新凭证实测账号一致；失败单列，不篡改已确认候补结果 | 未确认 |
| ID Token | 响应、issuer、audience、subject、有效期 | 不能由其他 Token 拼造，不输出完整值 | 未确认 |
| Session | 响应/Cookie 载体、恢复及失效方法 | 新上下文验证恢复，不拿设备 ID 替代凭证 | 未确认 |
| Cookies | domain、path、expiry、Secure、HttpOnly、SameSite 与跨域变更 | 保存必要数据，重开核验；报告只留结构 | 保存代码已写，现场未验 |
| 持久化与归属 | 邮箱、账号 ID、任务 ID、凭证来源 | 保存后刷新核对，不能复用旧 HAR 的会话或混用账号 | 未执行 |

候补成功和凭证完整度分别验收。用户口径允许明确候补计成功；缺失 Token 必须明确记录，不能以占位值宣称具备 API 使用能力。RT、2FA、支付和上传的调查项目全部列明，但新增产品能力仍遵守原阶段范围。

### 模拟残留清理及下一步

Muse 插件的 run_simulation 和模拟结果常量已移到 tests 内，仅由隔离夹具注入。产品插件只保留真实注册，旧模拟启动脚本已删除，包说明改为真实注册。公共测试设施保留，不作为 Muse 功能入口。

本轮未删除或修改运行库中的历史记录。历史模拟数据如需删除，先确认确切来源与范围，不能按猜测邮箱清库。

后续先取得完整候补成功会话，补齐成功响应、跳转、Cookie、凭证来源和候补判定，再确定纯 HTTPS 状态机。当前不能写“所有必需 POST 已齐”。隔离回归、官网成功、凭证保存、刷新复查和部署分别验收。

## 定向补抓与接口还原执行办法（2026-11-30）

### 本次新增约定：每次注册独立 Shifter 会话，轮内保持出口

用户确认目标是“一次注册，一个 IP”。实现采用**每个账号的每一注册尝试分配唯一 sid，轮内不变；下一次尝试使用新 sid**。任务批次的基础服务商/连接配置仍固定为启动快照，sid 是从该快照在内存派生的每次尝试参数；不得回读变化中的全局配置，不持久化覆盖用户基础连接，不写手动代理池。并发尝试也不能共用 sid。

官方依据：[Shifter Sessions](https://shifter.io/docs/products/residential-proxies/sessions/)。官网说明：sid 在 TTL 内维持粘性会话，不同 sid 用于不同流程；TTL 到期后下一请求重新分配，底层住宅节点断开也可能提前结束会话。因此“一次注册一个 IP”是本项目需要验证的目标，不是供应商绝对保证。仅轮换 sid 不保证新 IP 与所有历史 IP 永不重复，也不证明注册限制已解决。

本轮只读出口实测（2026-11-30，非注册测试）：

| 条件 | 结果 |
| --- | --- |
| 保存的原 sid，三个独立 HTTP Session | 三次 HTTP 200，均为 213.231.32.203（UA） |
| 内存派生随机 sid A，两个独立 HTTP Session | 两次 HTTP 200，均为 223.19.65.206（HK） |
| 内存派生随机 sid B | 第一次 HTTP 200：170.84.143.176（BR）；第二次 ConnectionError，没有直连回退 |

七次出口查询共六次成功。已证实：更换 sid 可以改变当次出口，保持同一 sid 的 A 组短时间两次 IP 相同。尚未证明：一次完整注册全过程同 IP、整个 TTL 内持续稳定、真实注册成功。测试未更改保存配置、.env、产品源码，也未创建账号。

上述轮换探测时，本机保存连接带固定 sid 及 ttl-60，随后已按用户要求改为 ttl-180（见下段）。探测未输出用户名、密码、API Key 或实际 sid。最初按用户名子串查找 session/ttl 只用于定位，后续按完整 sid 参数解析已确认实际字段名是 sid；不可用子串匹配作为生产参数解析。

后续配置更新：用户要求先改 180 秒，再按实际完整注册耗时调整。已依据官方 Sessions 文档确认 ttl 以秒计且最小为 1，将已保存连接的唯一 ttl 参数从 60 改为 180，回读及其余参数一致性检查通过。单次探测 HTTP 200，观测出口 82.158.131.237（ID）；未进行整段 180 秒稳定性测试，没有修改 .env 或产品代码。180 秒不自动等于覆盖整个注册流程；收码等待本身可能达到 180 秒，必须记录全流程耗时再评估余量。不得在同轮注册中途主动切换 sid，轮换仍在下一次尝试开始时进行。

实施要求（2026-11-30 约定原文保留。每轮独立 sid、轮内固定出口及 TTL 本轮到期保护的代码与隔离用例已于 2026-12-01 写回，见文首实施节；现场首尾出口与「一轮一个真实 IP」仍未验收，「本轮尚未接入产品」不再作为当前状态）：

1. 先校验连接语法。按官方参数边界解析 sid / ttl，保留客户认证和地区等其他字段；重复/歧义参数明确拒绝，不能字符串全局替换凭据。每次尝试生成不可复用的新 sid，仅在内存派生代理 URL。
2. 任务基础快照与尝试快照分开：基础快照沿用现有入口；每轮派生连接后，检测、Chromium/HTTPS 执行器以及需要同出口的关联请求都使用该轮同一连接。批次旧启动探测不能代替实际派生连接的探测。
3. 当前生效参数为 ttl-180；原 ttl-60 已替换。官方文档已确认 TTL 以秒计且最小 1，180 秒已作连通性探测，最大允许值未在本轮确认。先按 180 秒记录本次全流程耗时（包括出口准备、导航、收码、提交、回调和结果确认）；余量不足则在下一次尝试前调整。不得为坚持 180 秒在注册中途主动换 sid，也不能假定 180 秒收码超时加其他步骤能在 180 秒 TTL 内完成。
4. 不采用“删除 sid 让每个请求轮换”。发码、验码、资料提交、回调和结果读取保持同轮 sid；超出时限或明确连接失败时停止该轮，记录结果，不能中途悄悄换 sid 继续旧会话。
5. 每轮开始至少用实际派生连接做出口探测；与上次已观测 IP 比较，若相同则明确记录“未确认换新”。若尝试有界重新分配，次数和停止条件需明确；不进行无界抽取。不能只凭随机 sid 宣称已换成新 IP。
6. 轮末可用同一 sid 再探测作对照。首尾相同只能证明首尾观测相同，不能宣称中间每个请求 IP 均已证明；首尾不同则轮内稳定性验收失败。注册失败原因仍按官网实际响应记录，不能归咎于 IP 或宣称更换必然解决。
7. 当前取证未保证日本，实测有 UA/HK/BR。若目标是日本，另按官方地区参数核对现有设置并验证；不能把浏览器语言、姓名或 region 字段当出口国家，不在本轮擅自改地区。
8. 测试覆盖：同轮连接参数一致、下轮 sid 不同、并发 sid 不重复、运行中改设置不影响基础快照、派生探测失败不回退、TTL/超时、参数脱敏。现场再验一次完整尝试的首尾出口和结果。既有 Muse Shifter 模拟用例不替代此验收。

基础配置快照固定与每轮 sid 更新并不冲突：固定的是用户选择和连接模板，变化的是明确设计的尝试参数。此项必须在公共出口准备入口实现并由 Muse 消费，不能在 Muse 内再造 Shifter 配置源。对 GPT 的行为变更由 Grok 明确受影响范围和回归；既有 GPT 路径不因临时测试而改动。

### 目标、工具核对与范围

目标是还原“邮箱提交→发码→验码→资料提交→会话建立→已加入等候名单”的完整状态机，以及随后刷新页面时的账号/候补确认方式。POST、GET、重定向、Cookie 和响应状态必须一起分析，不能只收集 POST 地址。

本轮已核对本机工具：

- 临时 `D:/systemCache/snow-muse-browser-check.py` 目前仅在 response 回调里输出 restart、send-otp、confirm-otp、register-completion 的路径和 HTTP 状态，没有配置 record_har_path，也没有完整会话落盘收尾；不能把之前的控制台输出当作完整 HAR。
- 项目 `.venv` 的 Playwright Browser.new_context 实际签名包含 record_har_path、record_har_mode、record_har_content、record_har_omit_content、record_har_url_filter。可在新测试上下文创建时启用 full + embed 录制，首次导航前就开始捕获。
- 先使用浏览器自身记录和 Playwright HAR，不需要为本次补抓安装中间人根证书、修改系统代理或安装 HTTPS 解密工具。HAR 是浏览器解密后的 HTTP 层记录，不含完整 TLS 握手；TLS 指纹问题必须另取证，不能从 HAR 推断。

本节仅规定执行方式。本轮没有开始新注册、发验证码、刷新已有候补窗口或实施协议重放；不修改生产任务引擎和配置。

### A. 先保全现有成功页面和 Network

1. 在现有无痕 Muse 窗口核对 URL、候补文案和时间，保存本机页面证据。先不刷新、不退出、不清 Cookie。
2. 从 Network 导出当前全部记录，清空的只能是过滤条件，不能点击“清除网络日志”。记录导出的条目数和时间跨度。HAR 可能只包含后续请求，必须明确其起点，不能称为新注册全链。
3. 使用新的唯一文件名保存到本机专用采集目录，例如 `D:/systemCache/muse-capture-<时间>-<随机后缀>/existing-waitlist.har`，不覆盖用户三份原件。
4. 先校验文件能解析，再提取脱敏接口摘要、文件哈希和候补截图。若用户正在操作窗口，停止输入，保留窗口，待恢复控制后继续。
5. 现有窗口用于证据保全，不为了补前序请求反复退出、重新开户。是否另录该会话的刷新，安排在导出并确认保全之后。

### B. 一次新注册的完整采集

1. 创建独立测试采集脚本和唯一输出目录，使用项目 `.venv`。只读取必要的已保存邮箱/代理配置，不在脚本硬编码 Key、邮箱密码或代理连接。生产源码、.env、运行库均不改写。
2. 使用统一 prepare_task_exit 取得任务出口快照。选择 Shifter 时把同一份连接配置传给 Chromium，记录脱敏的当次探测结果。失败即停止，禁止回退直连。启动探测证明的是当次探测 IP，不能证明动态出口后续每个请求都具有同一 IP。
3. 录制参数采用 record_har_path 指向该目录、record_har_mode="full"、record_har_content="embed"、record_har_omit_content=False。在首次导航前建立上下文；初次完整采集不加 URL 过滤，避免丢失跨域回调及动态加载脚本。解析时再筛 Muse/Meta 业务主机。
4. 收集所有新建页面/弹窗的导航、request、response 和 requestfailed，保留重定向关系。实时反馈仅输出阶段、URL 主机/路径、HTTP 状态和脱敏错误，不输出查询参数值、验证码或完整正文。
5. 按真实页面执行一次。数量 1、并发 1、自动重试 0；本轮邮箱固定选择 YYDS，核对已保存供应商配置、实际适配器和目标收件箱一致。记录发码前邮件 ID 基线和发码时间，再由适配器读码；如由用户提供验证码，要注明“人工供码”，不能计作自动收码通过。换用其他供应商需按用户后续选择更新，不能因失败擅自切回 Outlook。
6. 邮箱密码/邮箱 RT 与 Muse 账号密码/Token 分开记录。仅填写本次确认的真实资料。最终条款提交按当次操作授权执行；需要用户验证时保留上下文等待，不能绕过官网检查。
7. 到达明确候补页面，记录最后一次开户响应、完整重定向、当前 URL、截图和对应会话；若是开户拒绝 403、验证码超时、核验或其他页面，记录第一个失败环节，不自动换 IP/邮箱连续注册。后续是否重试以该次错误证据决定。
8. 在初始化后、验码后、提交后和候补/失败终点记录 Cookie 元数据差异。原始 Cookie 若为后续授权会话验证所需，仅留本机原始采集资料；脱敏摘要只保留名称、domain、path、expiry、Secure、HttpOnly、SameSite 和值是否改变，不保留值或值的哈希。
9. 正常结束时显式 context.close()，再关闭本次 browser 和 Playwright。HAR 通常在上下文关闭时写出，不能强杀后假定文件完整。需要用户继续操作时先保留浏览器，状态写为“待收尾”，文件完整性仍未验。
10. 关闭后立即验证 HAR JSON、条目数、录制时间、各关键请求是否有响应体，生成 SHA-256 和脱敏清单。检查缺失原因，不能把脱敏缺字段当作服务器没发字段。

这次是取证测试，不调用公共 save_account，也不自动上传外部系统。若需验证二代真实入库，应另走公共任务入口并明确记录该项，不能把采集脚本的成功写成二代任务成功。

### C. 成功后的刷新与恢复核对

1. 新注册确实进入候补后，在同一上下文中另记时间点，再刷新一次候补页，记录请求、状态和页面结论；通过时间标记区分“开户”和“刷新”，不必拆成新开户。
2. 现有候补窗口的刷新也只能在 A 项已保全之后进行。刷新前后是否仍显示候补、是否出现新 Cookie、check 的错误类型分别记录。check 403 本身不能等同账号无效。
3. 会话跨上下文恢复是后续独立用例：先确认必要存储载体及合法恢复方式，再用本机原始资料验证。Cookie、localStorage、sessionStorage 的需要分别调查；不能假定 storage_state 包含所有状态。
4. 若刷新失去候补状态，不重复开户，保留第一次成功及刷新失败的各自证据，先定位会话恢复失败点。

### D. 动态字段和分支还原

逐项生成“来源→携带位置→使用步骤→更新/失效条件”的表：CSRF、waterfall ID、条款版本、registration_state、回调 code/state、Cookie、frl_access_token，以及实际出现的其他凭证。没有出现的 RT、ID Token、Session Token 写“本次未观察到”，不能升级成“永远不支持”。

| 差异类别 | 核对方法 | 不允许的推断 |
| --- | --- | --- |
| 随会话变化的字段值 | 对齐步骤与字段来源，核对生成位置和消费方 | 把旧 HAR 中的值固定到新任务 |
| 新账号/已有账号/重试分支 | 结合 registration_state、响应体、页面和先后顺序 | 把不同账号的请求拼成一次成功链 |
| Cookie 与跨域回调 | 按时序对照主机、Set-Cookie、导航及上下文快照 | 只按 POST 顺序认定会话已建立 |
| 候补成功判定 | 同一会话的真实页面和实际响应相互核对 | 根据翻译资源、路由名或 HTTP 200 判成功 |
| Token/续期能力 | 查实际返回与使用、刷新请求；缺少时列明缺口 | 将 reset 当刷新，将 frl_access_token 当 GPT Access Token |
| 第三方统计 | 记录为旁路；是否必需需单独实测 | 因同时出现就全部照搬 |

现有三份记录作为失败分支对照。成功链分析后若仍无法区分某个关键字段是固定、会话生成或条件分支，才追加一次有明确区分目标的对照采集；默认不为“多收样本”重复注册。后续“最小请求集合”必须通过真实授权测试确认，不能仅凭脚本搜索认定必要性。

### E. 输出、脱敏与通过标准

本机原始 HAR 可能包含登录凭证、个人信息、验证码和响应令牌。原始文件留在本机采集目录，不提交 Git、不上传、不放入 docs。仅脱敏结构摘要和分析结果进入 `docs/evidence/`。脱敏覆盖 URL 查询值、请求/响应头、JSON/表单、多段正文、HTML 内嵌状态和响应体；DevTools 的“已清理”导出也需要复查，不能视为已无敏感数据。

最终交付：文件哈希及覆盖范围、脱敏请求时序、条件分支图、动态字段来源表、凭证完整度表、失败点及未确认项。结果更新本 03 和唯一权威清单 05，不另起新编号方案。

| 验收项 | 通过依据 | 本轮状态 |
| --- | --- | --- |
| 工具可行性核对 | 项目 Playwright 支持完整 HAR；旧脚本缺录制已查明 | 通过 |
| 现有候补窗口保全 | HAR 可解析、页面证据及录制覆盖范围明确 | 缺口已记录：已有材料已保全并索引；窗口已不在桌面，第四份现场 HAR 未能导出。不是完整成功契约 |
| 一次完整新注册采集 | 同一会话覆盖入口至候补；失败则如实失败 | 未执行 |
| 成功后刷新核对 | 保全后刷新，仍能确认同一账号候补状态 | 未执行 |
| 请求契约与字段来源还原 | 每项可回指原始条目和代码，缺口独立列明 | 未执行 |
| 凭证/续期核对 | 有实际响应与使用证据；未知项不伪造 | 未执行 |

停止条件：取得足以实现和验证候补链的证据后停止增加样本；遇到明确失败、需要用户核验或当前工具无法保全关键证据时，记录准确阻点并保留已有结果。纯 HTTPS 实现、产品边界修正和部署仍按前文各自验收，采集完成不能替代上线完成。
