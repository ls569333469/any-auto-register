# Muse 当前官网公开协议深度分析

日期：2026-12-01，Asia/Shanghai。范围：当前匿名官网资源抓取、公开脚本及直接引用依赖追踪、旧 HAR 的准入/年龄核验脚本深挖。只研究，不注册、不发码、不支付，不动 Grok 的测试窗口和实现。

## 一、结论与本轮新增信息

此次不再只重复四个注册 POST。共下载 **113 个公开 JS，34,203,737 字节**，包括首页直接引用的 47 个脚本和它们直接引用的 66 个依赖。另读取当前条款和安全隐私页面；所有短暂连接失败均已有限重试成功。两个脚本明确声明的 Source Map 返回 404，没有取得原始未压缩源码。

抓取与证据清单：[JSON 原始结构和源码摘录](muse-public-protocol-deep-analysis-2026-12-01.json)。每个公开资源附 URL、HTTP 状态、SHA-256；关键代码附字符偏移和摘录。旧 HAR 脚本明确标为 archived，不能冒充此次官网加载的代码。未将数十 MB 原始文件或任何登录资料提交到仓库。

本轮新增的实质结论：

1. 注册不是固定四步到底。初始化已有 **8 种 flow_state 分支**，验码等响应还有 **7 种 registration_state 分支**，必须按响应推进。
2. 新邮箱资料提交与已有 Meta 账号关联是不同路径；后者有 `register-completion-linked`、披露确认和回退到补资料的逻辑。
3. 服务器返回地区不支持后，页面会记住本次地址；重复提交该地址可能在客户端停止，根本不产生新的 send-otp。
4. 官网成功处理会优先考虑 checkpoint 和账号关联事务，随后才选择 auth.meta bootstrap 或页面跳转；缺少 FRL 数据也有导航分支，不能假定所有成功都按同一跳转链走。
5. 官网消费的准入对象包含候补、年龄核验、条款、地区门控、邀请码、使用权限和 VM 是否已提供等字段；候补不是唯一结果，也不等同服务可用。
6. 年龄限制不只检查填写生日。当前条款说明年龄估算及必要时信用卡验证；旧核验脚本还有已有账号关联、证件/自拍和信用卡相关分支。
7. `/api/hatch/token` 的 `force_refresh` 是 VM/gateway 会话令牌路径，不能把它当作 Muse 的 OAuth refresh token；支付/核验端点也不能串进普通注册主链。
8. 可列出错误类型，但公开源码没有提供“一 IP 允许几个号”、冷却时间、临时邮箱名单、风险分数等服务器规则。没有这些规则不等于否定用户已观察到的 IP 限制。

**当前官网核心认证脚本与旧 muse3 #61 的文本完全一致，均为 449,042 字符。** 本轮不是发现官网刚换了一套注册协议，而是以当前公开资源印证旧版，并补追之前没有分析到底的分支。当前文件字节数与字符数不同，不能以此声称代码版本变化。

## 二、证据等级与边界

| 等级 | 含义 | 本轮例子 |
| --- | --- | --- |
| 当前公开资源确认 | 此次 GET 200，并从代码看到逻辑 | 原生认证请求封装、错误映射、完成处理、关联开户 |
| 历史实际响应确认 | 已有 HAR 真实请求/响应 | send-otp 201、confirm-otp 200、register-completion 403 |
| 历史静态分支确认 | HAR 保存的 JS 中有调用/消费逻辑 | 年龄核验、准入对象日志、CCV/checkout、VM token |
| 尚未证实 | 缺对应响应或执行链 | 完整成功会话、必要 Cookie 集合、候补写入动作、服务器阈值 |

当前匿名 `GET https://muse.ai/access` 返回 **401**。未使用用户凭证、未复用 Grok 会话，也未尝试绕过鉴权。因此不能宣称拿到了登录后准入接口的全部实现或当前用户准入结果。

## 三、初始化：先看状态，而不是始终从空白开始

当前代码：`0vkin0knyrcae.js`，初始化处理函数 `F`，字符位置约 403,300 起；精确来源见 JSON。

正常页面初始化先 `POST /api/auth/native/restart`，正文 `{}`，取得当前 CSRF、加密参数、条款和 flow_state。之后的分流为：

| flow_state | 官网代码的处理 | 对二代的含义 |
| --- | --- | --- |
| `new` | 再 POST `/api/auth/native/start`，正文 `{}` | start 是条件步骤，不能每次无条件增加 |
| `started` | 保存当前 CSRF，按需读取已有账号 | 才能继续当前邮箱输入流程 |
| `completion_required` | 恢复条款/联系人，进入补资料 | 页面可能直接显示资料，并不一定重新发码 |
| `two_factor_required` | 进入双重验证 | 不能继续等待“名”输入框直至超时 |
| `reactivation_required` | 显示恢复/撤销删除相关页面 | 不算本次新建账号成功 |
| `ntp_upsell_restart_required` | 恢复联系信息并回到入口选择 | 已有关联状态的专门路径 |
| `linking_disclosure_required` | SSO 续接分支要求关联披露 | 不能仅勾普通开户条款替代 |
| `registration_blocked` | SSO 续接分支标记拒绝 | 与已候补、已完成分开记录 |

后两项来自同脚本 SSO 续接的 bootstrap 处理，不冒充普通 restart 每次都会返回。它有 **GET** `/api/auth/native/bootstrap?resume_provider_completion=1`，不是新发现的开户 POST。

初始化和 saved-accounts 的网络恢复封装包含有界重试；这是官网特定读取/初始化动作的重试，不能推广成完成建号失败后无限重试。

### 页面会记住地区拒绝

`eZ`（发送验证码）开头将 `contact_point.trim()` 与 `regionBlockedContact` 比较。如果同一地址已被记录为地区不支持，直接显示错误并返回，不调用 send-otp。只有收到 **403 且 type=regionNotSupported** 时，相关失败分支才明确设置此记录。

因此后续排查必须看 Network 是否确有新请求，不能仅凭同一页又显示提示就判断新出口仍被服务器拒绝。二代每轮新 BrowserContext 的要求与此状态隔离有关；不要把这条前端行为当作服务器地区判定算法。

## 四、发码与验码：读取实际下一步

完整字段与实际状态见 [POST 实录清单](muse-protocol-posts-2026-12-01.md)。本节只补请求后的分支。

### 发码

- `send-otp` 输入经过 trim。
- region 来自 `Intl.Locale(navigator.language).region`，有两位有效地区才附加；不是服务器对 IP 的定位结果。
- 响应的 `flow` 可识别为 login/register，`has_muse_account` 是独立布尔信息。
- `password_login_available`、`registration_state=password_required` 会影响下一页；“发码请求 201”不保证随后一定出现六位码控件。
- 专门的 `resend-otp` 正文为 `{}`，它也可能返回 password_required。旧 muse4 第二次实际是 send-otp，不是这个专用接口。

### 验码等认证返回的 7 种状态

| registration_state | 后续 |
| --- | --- |
| `otp_sent` | 保持验证码路径，不算完成 |
| `password_required` | 转密码输入 |
| `two_factor_required` | 转 2FA |
| `account_selection_required` | 选择账号/身份，不应当成新开户完成 |
| `completion_required` | 取最新 tos、requires_name、masked_contact，再补资料 |
| `ntp_upsell` | 进入已有账号关联选择；条件不满足时回补资料 |
| `linking_disclosure_required` | 关联开户的附加披露确认 |

这些是当前脚本对多种认证操作的总体状态集合，不能理解为每次 confirm-otp 都会出现全部状态。其他返回仍应由完成处理或明确错误分支判断。

OTP 提交 UI 在普通六位码页面要求长度 6；错误 `invalidCode` 的展示包含“错误或已过期”，这并未公开服务端精确有效期。现有二代等码 180 秒是本地配置，不能推导官网验证码也恰好有效 180 秒。

## 五、姓名、生日、条款和可选密码

当前完成请求发送前，代码实际检查：没有正在提交的动作、生日字符串长度 10、要求姓名时名/姓 trim 后非空、密码分支密码非空、存在当前 tos 且条款展示就绪。若已有同意版本与当前版本不同，会回到同意步骤，不直接提交。

- `date_of_birth` 按 YYYY-MM-DD 组装，年月日选择器会校验月份天数、闰年等；年份选项为当前年向前 150 项。这是 UI 选项范围，不是服务年龄门槛。
- 代码未在这些选择器中把“选了成年人生日”作为免除年龄核验的保证。
- 姓名字段是否必须提交由 requires_name 决定，服务端还能返回 invalidName。没有证据说明随机日本名字必定被接受，也没找到姓名地域与出口强制一致的规则。
- `tos_content_version` 来自当前完成页条款。不能复用历史 HAR 的版本号，不能只在本地写一个 accept=true 就认为满足服务器契约。
- 无密码路径存在；若完成返回 passwordRequired，会进入 create-password，用当前密码加密参数处理。不能强行把 GPT 的随机密码和加密实现复制过来。

### 关联开户不是普通完成接口的别名

`POST /api/auth/native/register-completion-linked` 可带 remember_device、return_to、linking_disclosure_version。结果仍可能要求新的披露，也可能退回 completion_required，并附 linked_registration_failure_type。只有官网完成处理确认为完成，才能继续建立会话；仅调用该接口不是成功。

## 六、完成之后究竟怎样走

当前代码的 `continueAfterCompletedAuthentication`（源码本地名 e9）已追踪到完整处理，不再只列出 frl_access_token 字段：

```mermaid
flowchart TD
  A[完成响应或认证完成结果] --> B[读取 redirect_to / checkpoint_url]
  B --> C{存在 checkpoint?}
  C -->|是| D[校验对应流程并进入 checkpoint 路径]
  C -->|否| E[读取 auth_meta_session]
  D --> E
  E --> F{账号关联事务分支?}
  F -->|是且无 checkpoint| G[关联 consume，需要本次 FRL 和新鲜凭证]
  F -->|否| H{有 FRL bootstrap 数据?}
  H -->|有| I[隐藏表单 POST auth.meta.com bootstrap]
  I --> J[同标签页一次性执行保护]
  H -->|无| K[按 checkpoint 或 redirect_to 导航/报错]
  J --> L[跨域回调与最终页面]
  K --> L
  G --> L
  L --> M[分别确认官网结果、准入、服务权限]
```

此图表示公开代码的分支，不表示所有分支都有实录。checkpoint 校验失败会提前转阻断页面，不能直接继续；表单提交也不等于最终完成。

1. `redirect_to` 有归一化/限制逻辑，不能直接执行任意响应 URL。
2. 有 checkpoint_url 时先与当前 waterfall 关联；不能为等待候补而忽略 checkpoint。
3. 账号关联事务分支调用 POST `/api/auth/linking/consume`，JSON 字段为 `frl_access_token`、`method`。官网只有在响应 ok、`outcome=consumed` 且 `next_url` 为字符串时才导航，否则转关联不可用页面；要求本次 FRL Token 和新鲜凭证，不属于普通新邮箱默认步骤。
4. 一般分支存在 FRL 时，通过隐藏表单 POST `https://auth.meta.com/hatch/session/bootstrap/`。脚本使用 sessionStorage 标记 `auth_meta_session_bootstrap_attempted`，同标签页只能启动一次；重复使用上下文会改变是否真正发出这步请求。
5. 缺少 FRL、表单已尝试或提交报错时，代码还会按 checkpoint 状态导航或报错。不能把 FRL 字段缺失一律等同开户没发生，也不能因此盲目重试开户。
6. 旧 HAR 实录 bootstrap → GET OIDC 回调 → 跳转，但不是与旧失败 completion 同一轮。当前仍需 Grok 的成功连续日志把它们连接起来。

## 七、候补与准入：找到哪些结构化字段

旧 `muse.ai.har` #58 的 `useActivationStatusCheckLogger` 消费以下对象，并记录 activation_status_check：

| 字段 | 源码已证明的使用 | 不能直接推导的内容 |
| --- | --- | --- |
| `waitlistStatus` | 作为候补状态写入遥测，空值写 nil | 枚举全集、哪个值才代表已成功入列 |
| `ccvStatus` | blocked → age_blocked；ccv_required → age_confirmation_required | 每个账号被要求核验的原因 |
| `isTosAccepted` | 条款接受状态 | 是否已接受本轮最新全部条款 |
| `hasRedeemedInviteCode` | 是否兑换邀请 | 所有人都需要邀请码 |
| `isGeoGated` | 是否处于地区门控 | 完整地区名单、具体 IP 注册阈值 |
| `hasHatchAccess` | 是否有访问权限；未知值保留 unknown | 已开通所有功能或订阅 |
| `hasProvisionedVm` | 是否已提供 VM；未知值保留 unknown | 仅注册/候补就已有可调用服务 |
| `resolvedDestination` / `resolutionMode` | 最终去向和解析模式 | 多个条件同时满足时的完整判定优先级 |

**这证明官网有结构化准入对象，不证明已经找到它的完整网络响应。** 此处是消费者/遥测，不是新增的 status API。没有在已得材料中找到独立的加入候补调用，不能编造 `join-waitlist` POST，也不能把埋点 `ONBOARDING_JOIN_WAITLIST_CLICK` 当作接口路径。

目前可分别确认的事实应为：身份已创建、会话已建立、已加入候补、已获访问权限、VM 已提供、本地已保存。它们不能用一个 success 覆盖。

## 八、注册限制：已知、条件触发和未知

| 条件/错误 | 来源 | 可以确认什么 |
| --- | --- | --- |
| 年龄至少 18 岁，或当地更高要求 | 此次 GET 200 的官网 `/terms`「资格要求」 | 官方明确年龄资格；并说明年龄估算及必要时信用卡验证 |
| `underage` / `underageRegistration` | 当前认证脚本错误映射及拒绝对话框 | 官网有年龄拒绝分支；不能凭出生日期填成年就排除该分支 |
| `regionNotSupported` | 当前 send-otp 403 专门处理 | 对该次请求而言地区不支持；不能拿 locale.region 当 IP 归属证明 |
| `registrationBlocked` | 当前认证脚本 + 旧完成接口 403 | 本次被拒绝创建；错误本身不暴露 IP/邮箱/设备的具体判定原因 |
| `registrationDisabled` | 当前错误映射/关联回退 | 注册不可用的独立分支，不等同邮箱无效 |
| `emailAlreadyInUse` / `phoneAlreadyInUse` | 当前错误映射 | 联系方式已经关联账号，不算新建完成 |
| `invalidName` | 当前拒绝处理 | 姓名可能被服务器拒绝；具体规则未公开 |
| `invalidCode` | 当前错误映射 | 码错误或已过期；精确有效期、可尝试次数未知 |
| `tooManyAttempts` | 当前错误映射 | 存在尝试限制；精确阈值/窗口/按 IP 还是账号计数未知 |
| `tosContentVersionMismatch` | 当前完成接口处理 | 需重新取并展示当前条款；不能忽略继续 |
| `authFlowExpired` / `csrfFailed` / `session_invalid` | 当前恢复逻辑 | 会话失效/状态不匹配；不是“邮箱质量差”的证据 |
| `passwordRequired` / `weakPassword` | 当前完成处理/错误映射 | 某些分支要求密码；纯 OTP 路径不是无条件保证 |
| `checkpointRequired` / additionalVerificationRequired | 当前认证封装 | 需要额外检查，不能计完成或绕过 |

完整 **37 种认证 problem type** 保存在 JSON 中，含登录、恢复、关联等范围，不能宣称全部都是新注册限制。

本轮未拿到的后台规则：每 IP 账户上限、历史计数与冷却、住宅 IP 或国家的允许名单、临时邮箱/域名拒收名单、设备指纹权重、验证码精确时效、所有风控分数、候补释放时间。现有公开代码也未证明“等 24 小时必然通过”。这些未知项不改变用户的现场观察，只限制我们能书面确认的结论。

## 九、为什么还能看到支付/卡片相关代码

需区分三个对象：二代原有的独立支付中心、Muse 官网年龄信用卡验证、Muse 服务的付费/资源启用流程。不能因为脚本里有 checkout 就说 Muse 注册必须支付；此前截图中未显示的“微信收款”也不能由此解释。

旧年龄核验页面脚本定位到：

- GET `/api/hatch/age-confirmation/linking-options`：返回可关联账号类型，解析只接受 instagram/facebook。
- POST `/api/hatch/age-confirmation/linking-web-auth-completion`：返回 next_action，允许 pending/continue/blocked/use_credit_card/retry_auth/restart_linking。
- GET `/api/hatch/ccv-status`：读取 ccv_status；确认 not_required 才继续，blocked 走拒绝；不能收到 200 就认为已过核验。
- 证件/自拍视频的 start/upload/submit 条件路径，详见上一份接口清单。
- POST `/api/checkout/init`、`/api/checkout/card-processing-info`、`/api/checkout/save-and-finalize`：通用 checkout/CCV 代码包含这些请求、卡片状态和金额币种字段。具体执行目的取决于当次流程，不能把它们加入本阶段注册必需步骤。

本轮没有请求这些核验或支付接口，没有提交身份资料、卡片信息，也未产生扣款动作。

## 十、Token 与 Cookie：新增发现不能乱映射

旧 `muse.ai.har` #54 公开 JS 有：

`POST /api/hatch/token`，正文 `vmAddress`、可选 `vmName`、`force_refresh`，响应消费者读取 `token/notary_token`，并绑定 gatewayUrl/vmName。

这段属于 VM/gateway 通信凭证，源码还有约 10 秒请求超时。**force_refresh 不等于 GPT 的 refresh_token**，也不能拿该端点当开户末段的 RT 交换接口。普通候补账号是否能获得 gateway/VM 信息尚未证实。

同理 `auth_meta_session.frl_access_token` 当前已定位为跨域会话同步输入，不能直接放入二代 GPT access_token 字段就宣称 API 登录可用。Muse RT、ID Token、Session、Cookie 最小集合及跨上下文恢复，仍须逐项取得契约。

## 十一、给 Grok 当前测试的具体用法

本轮是研究材料，不要求正在修复的代码立即扩展全部分支。当前优先事项：

1. 先完成已约定的 5 处部署前修正，不在本轮额外实现账号恢复、2FA、关联、卡片或 VM 功能。
2. 测试日志至少记录当前动作、接口路径、HTTP 状态、脱敏 problem.type、flow_state/registration_state；精确页面文案作辅助，不只等一个固定输入框。
3. 碰到已有账号、关联、密码、核验等未支持分支，明确结束/记录需处理状态，保留会话证据，不编造成新注册成功。
4. 取一次完整完成响应及后续跳转。分别核对是否有 FRL、bootstrap 是否真正发出、是否被 sessionStorage 的一次性标记跳过、是否进入 checkpoint。
5. 若出现结构化准入响应，保留脱敏字段结构，重点看 waitlistStatus/ccvStatus/isGeoGated/hasHatchAccess 等；字段当前仅有消费者证据，不能先猜枚举值写死。
6. 当前用户口径仍是明确候补算本阶段成功。明确注册完成但未候补时独立记录官网结果，按本轮授权范围确认状态映射，不一概保存 waitlisted。
7. 候补/开户结果已确认后，本地保存失败只处理本地恢复，不重新发起开户。结果未知同样不盲目重试。

## 十二、本轮完成与尚缺

**通过：** 当前公开脚本及直接依赖抓取；认证请求封装、初始化、验码后分流、关联完成、完成后会话分流、错误映射和输入条件的源码定位；历史准入字段消费者、年龄核验和 VM token 路径深挖；全部证据来源和适用范围分开记录。

**未验证：** 同一次成功开户到候补/正式完成的网络链；当前登录后的全部准入接口；Cookie/RT/ID Token 恢复；真实 YYDS 收码；整轮 Shifter 出口稳定；后台具体风险阈值。匿名 /access 的鉴权边界和两个 Source Map 404 已记录，不能把公开研究完成说成真实协议注册已经跑通。

原始公开资源保留在本机 `D:\systemCache\codex-muse-public-zijwhkb4`，便于对照源码；脱敏、可交接的材料仅为 docs/evidence 中的 Markdown/JSON。本轮未修改生产实现、03、05，没有部署或推送。
