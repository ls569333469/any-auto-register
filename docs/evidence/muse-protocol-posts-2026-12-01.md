# Muse 协议 POST 与结果分支核对

2026-12-01，Asia/Shanghai。供 Grok 测试与后续协议实现查阅。本轮只读分析本机三份 HAR 及其中保存的官网脚本，不重放请求、不开户、不操作测试浏览器，不修改 Grok 正在处理的代码或 03/05。

## 证据范围

- `muse.ai.har`：96 条，含跨域 bootstrap、回调、年龄核验页和鉴权检查。
- `muse3.ai.har`：246 条，含初始化、发码、验码和开户拒绝。
- `muse4.ai.har`：275 条，含初始化、发码/再次发码、验码和开户拒绝。
- 共 617 条。本次另生成 [脱敏结构证据](muse-protocol-posts-2026-12-01.json)：文件 SHA-256、13 条认证 POST 的索引、字段类型、HTTP 状态及动态值一致性；不含邮箱、验证码、Token、Cookie、字段值。
- 以下「实录」代表 HAR 实际发生；「静态」代表保存的官网脚本存在实现。静态调用不等于当前官网仍使用，也不等于已实测成功。材料来自 11-29/30，本轮未重新下载官网，须与 Grok 当次测试对齐。

## 1. 已实录的新邮箱路径

前四项均以 `https://muse.ai` 为主机，POST JSON。索引从 0 开始。

| 顺序 | 路径 | 请求字段 | 返回与下一步 | 证据 |
| --- | --- | --- | --- | --- |
| 1 | `/api/auth/native/restart` | 初次为 `{}`；后续重置带 `resume: boolean` | 201；返回 `csrf_token`、`flow_state`、`tos`、saved_accounts 等，建立本次流程 | muse3 #81/#206；muse4 #80/#247 |
| 2 | `/api/auth/native/send-otp` | `contact_point: string`、`region: string` | 201；返回 `registration_state`、`password_login_available`、`flow`、`has_muse_account`；下一步取决于返回，不能固定都当新用户 | muse3 #119；muse4 #199/#232 |
| 3 | `/api/auth/native/confirm-otp` | `otp_code: string`、`remember_device: boolean`、`supports_muse_link_transparency: boolean`、`security_key_related_origins: boolean` | 200；本次响应有 `registration_state`、`requires_name`、`masked_contact`、`tos`；验证码通过仍不等于完成开户 | muse3 #193；muse4 #237 |
| 4 | `/api/auth/native/register-completion` | `date_of_birth: string`、`first_name: string`、`last_name: string`、`tos_content_version: string`、`remember_device: boolean` | 两次均 403，响应结构 `type/title/detail/status`；成功响应未实录 | muse3 #203；muse4 #243 |

重复 send-otp 与专门的 resend-otp 不能混淆：muse4 #232 实际仍是 send-otp。

### 动态字段来源及可证边界

1. **CSRF**：后续三个 POST 的 `X-Hatch-CSRF-Token` 与本文件中最近一次 restart 响应的 `csrf_token` 相等；两份录制均验证一致。不能硬编码旧值。
2. **条款版本**：两次 register-completion 的 `tos_content_version` 均与本会话最新返回的 tos.content_version 相等。官网脚本使用当前完成页 tos，不能固定复制历史版本。
3. **Waterfall**：实录有 `X-Hatch-Waterfall-Id`。muse3 #55 脚本显示流程上下文生成/接纳 waterfall ID（含 crypto.randomUUID 路径），不是 API Key；完整重启与页面种子规则应沿官网逻辑，不随请求重建。
4. **注册入口**：实录含 `X-Hatch-Caa-Reg-Entry-Point`；muse3 #55/#61 显示来源为当前页面入口上下文。`X-Hatch-Activation-Source` 是条件头，静态实现仅在上下文已有值时附加，不能声明每次必填。
5. **region**：muse3 #61 的 send-otp 调用从 `Intl.Locale(navigator.language).region` 取值，有值才发送。它不证明实际代理出口国家，也不能直接拿 Shifter 国家代填并宣称等价。
6. **remember_device**：muse3 #61 由页面勾选状态及功能条件生成；不是全流程恒定硬编码要求。
7. **security_key_related_origins**：共享请求封装仅在 confirm-otp 等指定操作注入，根据浏览器能力判断。不能从某次布尔值推导无浏览器协议的正确值。
8. **registration_state**：本次 HAR 只证明它出现在响应，没有观察到将它作为这四步 JSON 的请求字段。Cookie 被剥离，不能据此断言流程是无状态的，也不能擅自新增请求字段。
9. **条件字段**：官网静态完成请求还允许 `return_to`、加密的 `password`；姓名由 requires_name 分支决定。当前实录没有 password，不能给本次路径强加随机密码，也不能照抄 GPT 的密码加密方式。restart 的 password_encryption 字段只是来源线索，完整算法另行核对。

## 2. 开户后的会话链，不可省略 GET 与跳转

| 步骤 | 方法/路径 | 当前依据 | 尚缺什么 |
| --- | --- | --- | --- |
| 读取完成结果 | 上述完成响应 | muse3 #61 定义读取 `auth_meta_session.frl_access_token`、`frl_account_id`、`redirect_to`、`checkpoint_url` 的逻辑 | 同一次成功开户实际返回哪些字段；frl_access_token 不等同 GPT access/refresh token |
| 跨域会话建立 | POST `https://auth.meta.com/hatch/session/bootstrap/`，表单 `application/x-www-form-urlencoded`，字段 `frl_access_token` | muse.ai #0 实录 302；muse3 #55 创建隐藏表单，带一次性 sessionStorage 防重复标记 | 从当次完成响应到这个表单的成功连续记录；不能拼接两个会话 |
| OIDC 回调 | GET `https://auth.meta.com/oidc/callback/`，查询参数名 `code/state`，继而 302 | muse.ai 实录 | 完整重定向、Cookie 演变及最终落地状态；查询值必须脱敏 |
| 本设备保存 | POST `https://muse.ai/api/auth/save-account`，静态封装无显式正文 | 旧清单指向 muse.ai #58 脚本；三份无实际请求 | 触发时机和是否为该注册分支必经；不是「加入候补接口」 |
| 会话检查 | POST `https://muse.ai/api/auth/check`，无显式正文 | muse.ai #76 实录 403：`hatchAdmissionInvalidated`、`reason=activation` | 成功响应结构及其与候补/正式使用权限的关系 |

muse3 #61 的完成处理先识别 checkpoint，再读取 auth_meta_session 并进入 bootstrap；其他授权/账号关联分支另有处理。不能只看 HTTP 200、重定向到首页或某段翻译文案就计注册成功。

三份 HAR 的认证请求未保留 Cookie/Set-Cookie，当前不能确定必要 Cookie 集合；也未证实 Muse 的 refresh token、id token、Session 恢复方式。

## 3. 已定位的条件 POST，不能强塞进每次注册

下表是静态分支，不是本轮已跑通。调用前必须先由实际响应/页面确认分支。

| 接口 | 请求及用途 | 来源/状态 |
| --- | --- | --- |
| `/api/auth/native/start` | `{}`，bootstrap.flow_state 为 new 时初始化；不等于本次实录 restart 必须再串接 start | muse3 #61，静态 |
| `/api/auth/native/saved-accounts` | `{}`，读取可选已有账号 | muse3 #61，静态 |
| `/api/auth/native/resend-otp` | `{}`，已建立流程中的重发；响应仍可能转 password_required | muse3 #61，静态 |
| `/api/auth/native/register-completion-linked` | 当前 remember-device 条件字段、可选 return_to、linking_disclosure_version；返回可能仍是 linking_disclosure_required 或 completion_required，并非发出即完成 | muse3 #61，静态；这是四步之外新增核对的关联开户分支 |
| `/api/auth/native/aymh-cards` | `handle`，带当前 CSRF，已有账号入口兑换 | muse3 #61，静态；不是新邮箱默认步骤 |
| `/api/auth/session/reset` | `sessionBindingId`，重置/终止会话 | 既有清单中的 muse.ai #39/muse3 #50 静态分支；不是换 RT |
| `/api/auth/checkpoint/terminate` | urlencoded：destination、return_to 及条件 sessionBindingId/checkpoint_url | 既有 muse.ai #39 静态分支；不是注册完成 |
| `/api/hatch/age-verification/start` | JSON：ID 路径为 method=ID、id_sides；自拍路径为 method=SELFIE；返回 attempt_id/uploads | muse.ai #73 静态；本轮只核对结构，不执行身份材料提交 |
| `/api/hatch/age-verification/upload` | multipart：attempt_id、kind、upload_medium、file；返回 file_handle | muse.ai #73 静态 |
| `/api/hatch/age-verification/submit` | JSON：attempt_id、file_handles；返回 status | muse.ai #73 静态 |
| `/api/hatch/age-confirmation/linking-web-auth-completion` | JSON：attempt_id；解析 next_action | muse.ai #73 静态；不能把任一 2xx 当核验完成 |
| `/api/auth/caa-events` | JSON events，实录 202/accepted | muse3 12 次、muse4 16 次；是否影响开户尚未对照验证，不声明必需或可删 |

验证码后脚本还识别 two_factor_required、account_selection_required、completion_required 等状态。这里只列明状态存在，尚不新增这些业务能力。登录/恢复等操作不属于本次新邮箱最小流程，不能因发现路径就全部执行。

## 4. 终点必须分支判断：候补不是唯一可能

用户 2026-12-01 提醒：可能出现不能新建、加入名单、注册完成等不同结果。以下是取证和后续实现的判定要求，不代表所有分支已有真实样本，也不在本轮扩大产品功能。

| 观察结果 | 应如何判断 | 当前证据/处理边界 |
| --- | --- | --- |
| 明确显示「你已加入等候名单」 | 本阶段成功，保存 waitlisted；正式使用权限单独判断 | 用户认可的成功口径；现有候补观察与三份失败录制分开 |
| 明确提示完成注册/账户已创建 | 记录该次官网完成证据，再核对账号身份、会话和最终落地；不能自动改写成 waitlisted 或 subscribed | 完整成功样本尚缺；需 Grok 当次响应及页面，未观察文案不能预造 |
| 提示不能新建，或 register-completion 返回 registrationBlocked | 该次开户失败，记录实际错误、阶段、HTTP 状态，不计成功 | 本地两次完成接口 403；具体限制原因未确认 |
| 识别到已有账号/进入登录选择 | 不是新账号创建成功；停止新开户链，保留已有身份 | 静态返回 has_muse_account、账号选择分支；不能自动关联到此前候补结果 |
| 需要年龄/身份/安全核验、checkpoint | 记录需处理的具体步骤；不能计成功，也不能自行跳过核验 | muse.ai 为年龄核验上下文，静态 checkpointRequired 分支存在 |
| 验证码错误/条款版本过期/限流 | 记录分支及当前状态；按已确认契约处理，不将所有错误归为邮箱质量或 IP | 静态有 invalidCode、tosContentVersionMismatch 等；当前任务重试 0 |
| 完成请求网络中断、5xx、超时，无法判断服务器是否建号 | 记录结果未知，禁止盲目重新开户；先查同会话可核对结果 | 不能以页面没有候补文案就断言未建号 |
| 已明确候补/完成后，Cookie 收集或本地保存失败 | 官网结果保留，本地失败单独记录及恢复；不再次注册 | 属于现有部署前修复范围 |

「完成注册」「加入候补」「已获服务权限」「本地保存成功」是四个不同事实，验收分别记录。HTTP 200 只代表某个请求成功处理，不能单独覆盖这四项。

## 5. Grok 当次测试需要补的最小证据

1. 从首次导航前开始记录同一新 BrowserContext，全程同一邮箱/同一轮出口。记录方法、主机/路径、状态、时间和响应结构，原始凭证只在本机受保护材料保留。
2. 连续覆盖 completion 响应或重定向 → bootstrap → GET 回调 → 最终页面；若直接走其他路径，也按实际记录，不为符合图示强行插入 POST。
3. 记录实际终点：候补、明确注册完成、拒绝、需核验或未知；保存其对应响应与页面观察。同会话刷新，核对身份和状态是否保留。
4. 若 completion 成功却未走 bootstrap，重点核对真实重定向/Cookie 路径，而不是复用历史 bootstrap 的凭证或请求值。
5. 当前无法确认任何独立的「加入等候名单 POST」。`/access/waitlist` 和 `/request-early-access` 仅有旧路由线索；不能凭页面名字虚构接口，也不通过盲发 POST 探测。

**本轮结论：** 初始化、发码、验码和完成提交的实录请求结构及动态 CSRF/条款来源已核对；后续会话与条件分支已有静态定位。完整成功响应、同一次回调到终点、必要 Cookie/恢复契约仍须当次测试证据，尚未达到可直接上线纯 HTTPS 执行器的条件。
