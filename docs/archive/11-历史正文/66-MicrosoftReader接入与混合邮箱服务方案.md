# 66 · Microsoft Reader 接入与混合邮箱服务方案

日期：2026-12-08。版本：v1.5。状态：R1～R9 代码及本地验收完成；R10 真实收件受阻；R11 本地 8000 部署通过。用户已确定先接入 Reader；混合调度仅保留后续设计，本轮不实施。本文覆盖公共邮箱能力，不改注册协议、准入判断或业务出口策略。第 7～18 节为第一阶段具体实施契约；第 19 节记录代码交付与验收证据。

## 1. 结论及现场证据

- 可以接入，但它是已有 Outlook/Hotmail 的 Microsoft Graph 收件代理，不是邮箱售卖或随机地址生成服务。仍需本地导入真实邮箱的 refresh_token、client_id。
- 官网入口：https://microsoft-reader.duckdns.org/#inbox；API 文档：https://microsoft-reader.duckdns.org/api/；实际程序接口根地址为 **https://microsoft-reader.duckdns.org/v1**，不是 /api/。
- 现场 GET 官网及 API 文档均 200。无凭据 POST /v1/accounts、/v1/folder 均返回 401 JSON，明确要求 API Key；未发送真实邮箱凭据，也未读取私人邮件。
- 文档、页面及鉴权探测记录保存在本地 outputs/microsoft-reader-review/，不纳入 Git。真实凭据收件、稳定性、账号兼容性尚未测试。

## 2. 接口契约

| 项目 | 文档契约 | 本系统用途 |
| --- | --- | --- |
| 服务认证 | Authorization: Bearer <API Key>，也支持 X-API-Key | 后端发送；浏览器只显示掩码 |
| 邮箱认证 | line 包含 email、可选 password、refresh_token、client_id；服务解析器以邮箱、M. token、GUID 为锚点 | 从已导入邮箱构造规范字段；首版只承诺 M. token，不把密码作为必要条件 |
| /v1/accounts | POST，lines 数组 1–60，返回逐账号 success/messages/error | 按官网 initial login 用于单邮箱初始化；不批量探测整个库存 |
| /v1/folder | POST，line、folder、limit（1–50） | 获取邮件列表；默认 inbox、junkemail |
| /v1/message | POST，line、id，返回 success/message，正文为 text/html | 仅获取候选新邮件正文，提取验证码 |
| /v1/search | POST，line、query、folder、limit | 后续可选；首版不作为必需依赖 |

不接入发信、草稿、删除或自动标已读。POST 在此是查询 API 的请求格式，不能据 HTTP 动词认定它创建了新邮箱。

文档列明默认每 key 120 次/60 秒，可由服务商调整；按 IP 的 accounts 上限为 30 次/60 秒、folder 为 240、message 为 500，全站所有客户端共享并发门 40。以上为文档值，非本站压力实测，也不是分配给本系统的独享配额。429 遵守 Retry-After，503 有界退避，401 停止并提示服务密钥问题。502 同时可能表示 Graph 故障或邮箱 token 刷新失败，官网只保证 error 字符串，无法确定时统一报告上游失败，不能仅凭状态码或自由文本宣告授权失效。不能将收件错误当成空收件箱。

例如两个文件夹每 5 秒轮询，一个账号约 24 次/分钟，5 个并行账号已耗尽默认 120 次预算，且未计正文和连接测试。因此必须共享按 key 限流，而不是每个任务独立计数。

## 3. 当前系统的实际结构

- core/base_mailbox.py 的 create_mailbox(provider, extra, proxy) 每次只创建一个供应商；api/tasks.py 的 _build_mailbox 使用全局/任务快照中的单一 mail_provider。
- 系统已支持多种服务并保存对应配置，但这不等于同一批任务能够混合选用多个服务。
- 已有 OutlookMailbox、OutlookMailboxBackend、Graph/IMAP/mailapi_url 策略，以及 OutlookAccountModel 本地账号池和 services/mail_imports 导入流程。
- 新接入应复用本地微软账号池和库存状态，不建第二个微软池，也不要把这个 REST JSON 接口塞进只支持 GET URL 提码的 mailapi_url。
- 当前邮箱取号含线程锁和 in_use 状态；多进程混合调度上线前，应核验数据库条件更新抢占，不能仅靠 Python 线程锁宣称跨进程独占。

## 4. 第一阶段：接入独立 Reader 邮箱服务，保留单服务模式

1. 新增 MicrosoftReaderMailbox 独立服务适配器（mail_provider=microsoft_reader），遵循 BaseMailbox 契约；服务配置、测试、导入入口独立，公共凭据池及状态操作复用。
2. 底层 ReaderClient 与 Reader 收件实现独立；邮箱地址、refresh_token、client_id 仍来自已有微软导入池。原 Microsoft/Outlook 服务继续 Graph/IMAP，不在其收信方式中增加 Reader。可组合复用经拆分的池访问组件，但 Reader 不进入 Outlook 的后端归一化逻辑。
3. 候选配置字段：microsoft_reader_base_url、microsoft_reader_api_key、microsoft_reader_folders、microsoft_reader_poll_interval_seconds。默认根地址 /v1，文件夹 inbox,junkemail；在 api/config.py 白名单、后端工厂和 Settings.tsx 同步定义。密钥按项目既有秘密字段机制存取，确认是否满足加密与掩码要求，不声称现有配置已天然安全。
4. get_current_ids/get_registration_message_ids：逐文件夹建立旧邮件基线，查询失败明确抛错，不返回空集合掩盖失败。
5. wait_for_code：复用停止/跳过/总超时机制；按邮件 ID、收到时间、发件人/主题和关键词过滤；只有新候选才请求正文。复用项目验证码解析，避免匹配追踪 URL 中数字。收件时间用作辅助证据，不以时间戳单独代替 ID 基线。
6. 只使用固定已导入邮箱，不自动创建或购买；指定邮箱找不到时明确失败，不换成随机地址。
7. 服务收到邮箱 refresh_token 是此接入的必要数据流；仅后端通过 HTTPS 传输，不写进公开任务日志、结果或网页。连接日志仅记录端点、HTTP 状态、耗时和错误类别。
8. 文档没有提供轮换后的微软 refresh_token 回传字段，不自行假设它会返回或更新；真实测试需确认长期授权兼容性。

阶段验收：接口假响应测试通过；配置保存刷新后保持；用户在设置页提供服务 Key，并选定一封授权测试邮箱后，实际建立邮件基线并读取一封新测试邮件。首阶段不需要发起任何平台注册。

## 5. 第二阶段：公共混合调度

### 5.1 运行方式

保留现有“单服务”默认选项，新增“混合服务”。多选启用的邮箱来源并设置权重，例如 Microsoft Reader 服务与 YYDS Mail 各 1，表示长期分配比例接近 1:1，不承诺每一小批严格对半。

第一版可复用每个 provider 的既有配置；同一 provider 多套 API Key/不同实例作为后续扩展，不能在首版 UI 假装支持。

引入公共路由器，由任务在领取邮箱前选择一个 provider。返回带来源标识的 MailboxAccount，并绑定本次执行的实际邮箱实例。后续基线、取码、完成、失败、释放或归还必须调用同一实例。

选择结果持久保存安全引用：provider、来源配置版本、pool_account_id/lease_id。秘密值单独加密，不把整个 extra 放到公开任务快照。进程恢复先还原原服务引用，不重新随机选择。账号最终结果显示实际 mail_provider，而不是全局的混合配置名。

### 5.2 切换边界

- 只在尚未分配邮箱、未购买、未向目标发送该地址时，允许因库存空或明确服务不可用选择下一来源。
- 已分配或进入发码/等待验证码阶段，固定服务和邮箱。收件失败只报告本轮问题，不能改邮箱后继续旧流程。
- 采购/取号请求结果未知时，不盲目切换购买另一份。保留预留记录供核对。
- 明确的临时故障可以在原服务内有限退避；不能把认证失效、限流和库存耗尽统一无限重试。
- 指定邮箱场景按本地明确所属来源路由；歧义时报错，不逐个供应商泄露查询邮箱凭据。

### 5.3 配置与前端

候选字段（实施前需统一最终 schema）：mail_selection_mode=single|mixed，mail_sources=[{provider,enabled,weight}]。任务侧可继承全局，也可指定已配置来源子集。

设置页展示每个来源的配置状态、池剩余量（供应商支持时）和最近错误，未知值显示未知，不伪造“在线”。任务/账号展示实际使用的邮箱来源。连接测试一次只查选定邮箱，并显示实际查询结果。

## 6. 实施清单

| 编号 | 内容 | 状态 |
| --- | --- | --- |
| M1 | 官网页面、文档契约与无 Key 鉴权检查 | 通过 |
| M2 | Reader 独立服务、工厂与微软池复用 | 通过（对应 R 清单本地验收） |
| M3 | API 配置白名单、秘密处理与设置页 | 通过（对应 R 清单本地验收） |
| M4 | 基线/新邮件/正文提码/限流/停止/错误分类隔离测试 | 通过（对应 R 清单本地验收） |
| M5 | 授权测试邮箱真实收件验收 | 受阻：尚无本服务 API Key 与选定测试邮箱 |
| M6 | 公共混合路由、来源绑定与账号来源展示 | 未执行 |
| M7 | 混合调度阶段的恢复和来源切换边界验证；共享池基础预留已提前纳入 R3 | 未执行 |
| M8 | 单服务回归、混合模拟及生产部署 | 未执行 |

顺序：M2–M5 先完成，独立验证 Reader 能可靠取件，再实施 M6–M8；不将可访问的文档或 401 鉴权响应写成收件集成成功。

## 7. 第一阶段的最终产品位置

### 7.1 设置页放在哪里

沿用 `/settings` → 左侧「邮箱服务」，在「默认邮箱服务」下拉中新增与 YYDS Mail、邮箱导入并列的 **Microsoft Reader（Outlook/Hotmail 收件工具）**。它是第三方邮箱工具，不是微软官方统一服务或 Graph/IMAP 的界面子选项。不新增顶层导航，不在 GPT/Muse 各配置一份，也不复制底层库存表。

用户按以下层级选择：

1. 默认邮箱服务 = **Microsoft Reader（Outlook/Hotmail 收件工具）**。
2. 下方直接显示 Reader 专属配置卡：API 地址、Key、文件夹、轮询间隔及连接测试。
3. 再显示 Reader 区域的邮箱导入/库存卡，复用原 MailImportPanel 的组件和微软 OAuth 池；该区域只允许 Outlook/Hotmail OAuth 凭据，不展示 AppleMail/MailAPI URL 来源。
4. 原「邮箱导入」仍是另一服务入口；选择它时继续使用原 Graph/IMAP 方式，与 Reader 分开配置和展示。

服务身份为 **mail_provider=microsoft_reader**；底层凭据类型仍为 account_type=microsoft_oauth，物理库存仍为 OutlookAccountModel。Reader 不写 outlook_backend=microsoft_reader；原 outlook_backend 只保留 graph/imap，切服务不覆盖它。Outlook/Hotmail 仅是共享池的查看/筛选，不构成新的服务身份。

布局草图（字段标签属于最终用户界面，不展示内部调用过程）：

```text
全局配置 / 邮箱服务
┌ 默认邮箱服务 ───────────────────────────────────┐
│ 邮箱服务 [Microsoft Reader ▼] 验证码等待 [120]  │
└────────────────────────────────────────────────┘
┌ Microsoft Reader ──────────────────────────────┐
│ API 地址 [https://microsoft-reader.duckdns.org/v1]│
│ API Key [输入新密钥以替换；留空保留] [已配置]     │
│ 收件文件夹 [收件箱 ✓] [垃圾邮件 ✓]              │
│ 轮询间隔（秒）[5]                              │
│ 测试邮箱 [从已导入邮箱选择 ▼] [测试收件连接]      │
│ 上次测试：未测试 / 通过 / 失败（时间、具体原因）  │
│ 说明：读取已有微软邮箱，不会创建新邮箱。         │
└────────────────────────────────────────────────┘
┌ Microsoft Reader · 邮箱导入及库存 ──────────────┐
│ 共享微软 OAuth 池  粘贴/上传 [导入]             │
│ 邮箱 / 类型 / 库存状态 / …（原有表格保留）        │
└────────────────────────────────────────────────┘
                   [保存配置]（原悬浮按钮）
```

### 7.2 显示条件及操作约束

- Reader 配置卡：仅 mail_provider=microsoft_reader 时显示；切换到其他服务不删除 Reader 已存配置，也不覆盖原 Graph/IMAP 选择。
- Reader 导入卡使用受限来源视图，仅支持共享池的 microsoft_oauth 记录，不受隐藏的旧 mail_import_source=applemail/mailapi 影响；也不把 Reader 选择归一成 microsoft 或 mail_import。原导入服务的来源选择继续保留。
- splitMailboxSections 增加 microsoft_reader 独立服务映射，使 Reader 卡紧接「默认邮箱服务」，其后放 Reader 导入卡。Reader 被选中时不再无条件渲染另一份全来源 MailImportPanel。
- 已保存密钥只显示“已配置”，不返回真实密钥；重置密钥使用明确操作。切换其他邮箱服务不删 Reader 密钥。
- “测试收件连接”使用已保存配置；页面有未保存 Reader 改动时先提示保存并禁用测试，避免用户以为测试的是新值。保存失败不允许继续测试。
- 测试按钮显示 loading、禁止重复点击，结束后显示服务鉴权/邮箱授权/收件箱查询的真实结果。不把“配置字段齐全”显示为“连接通过”。
- 测试邮箱仅能选已有、启用、OAuth 类型的邮箱，后端仍按 ID 重新校验；不要向浏览器发送邮箱密码、refresh_token 或 client_id 供页面拼 line。
- 测试只查询，不改变邮箱 available/in_use/used 状态，不占用和消耗库存，不自动发验证码、发信或标已读。
- 其他后端继续原界面。第一阶段没有“混合模式”开关、权重或自动切换服务。

## 8. 配置字段与秘密保存契约

现有 config_store 将普通配置存为字符串，api/config.py 按 CONFIG_KEYS 返回值；secret:true 目前只是密码输入框，不能据此宣称密钥已加密。Reader 新字段按以下契约实现，不要求本次迁移其他服务历史密钥。

| 字段 | 前端控件 / 类型 | 默认值 / 校验 | 使用者 |
| --- | --- | --- | --- |
| mail_provider | 现有服务下拉 / string | 新增 microsoft_reader，独立于 microsoft/outlook | 任务、工厂、账号来源 |
| mail_import_source | 原导入服务字段 / string | 原值保留；Reader 不用此字段决定服务或池类型 | 原邮箱导入服务 |
| outlook_backend | 原微软直连收信方式 / string | 保留 graph/imap，Reader 不写入、不覆盖 | 原 OutlookMailbox |
| microsoft_reader_base_url | API 地址 / string | https://microsoft-reader.duckdns.org/v1；HTTPS、无认证信息/query/hash、规范尾斜线；拒绝误填 /api/ 或 #inbox | ReaderClient |
| microsoft_reader_api_key | 密码框 / 写入专用 string | 新值替换，空白或省略保留，不能把“已配置”当密钥写回 | 配置写入 API |
| microsoft_reader_api_key_configured | 只读 boolean | GET 返回是否有可用密钥，不回传密钥/密文 | 设置页 |
| microsoft_reader_api_key_clear | 写入专用 boolean | 只有显式 true 才清除；与新 key 同时提交应拒绝 | 配置写入 API |
| microsoft_reader_config_revision | 只读 string | 配置成功变更时生成非秘密版本；用于探测与配置快照关联 | 设置页、probe、任务 |
| microsoft_reader_folders | 多选 / 配置存 JSON 字符串数组 | ["inbox","junkemail"]；首版只允许这两个值，至少选一个并去重 | 列表基线和轮询 |
| microsoft_reader_poll_interval_seconds | 数字框 / 配置存整数字符串 | 5，范围 3～60；最终频率仍受共享预算约束 | 轮询 |

请求超时首版固定：连接 5 秒、单次读取不超过 15 秒，且随本轮剩余总预算缩短；重试也占用本轮验证码等待预算。list_limit 固定 50，避免额外高级选项。

密钥保存方式：使用既有 secret_box，将值存入内部 `microsoft_reader_api_key_cipher`。该内部字段不能进入 CONFIG_KEYS 的公开返回白名单，也不能被 GET /api/config 直接回显。新增 services/mail_reader/config.py 专门解析和解密，工厂只在服务端拿到私有配置。浏览器只提交新值或 clear 操作。

若允许环境变量 MICROSOFT_READER_API_KEY：仅当数据库未配置且未显式禁用环境回退时使用；选择“清除”时应显示环境回退是否仍生效，不能显示“未配置”而实际继续用环境密钥。首版可不支持环境变量回退，以简化清除语义；实施按此选择：**Reader 首版只使用页面保存的密文密钥**。

任务日志与公开 extra 只写 mail_provider=microsoft_reader、mailbox_pool_account_id、mailbox_pool_kind=microsoft_oauth，以及非秘密配置版本/测试摘要。不能把解密后的 key、line、整份 MailboxAccount.extra 或请求体写进任务元数据。已有微软池凭据的存储现状须如实记录，本次不声称整个历史邮箱池已加密迁移。

## 9. 后端文件级改动与依赖

| 文件 / 模块 | 具体改动 | 调用关系 |
| --- | --- | --- |
| 新增 services/mail_reader/client.py | MicrosoftReaderClient：HTTPS JSON 调用、密钥认证、严格响应检查、错误类别、限流、预算，不引用具体平台 | 后端、导入检测、连接测试共用 |
| 新增 services/mail_reader/mailbox.py | MicrosoftReaderMailbox 实现 BaseMailbox：get_email、resolve_existing_address、严格基线、wait_for_code、状态更新和归还；provider 固定 microsoft_reader | create_mailbox 独立分支 |
| 新增 core/microsoft_mailbox_pool.py | 从现有 OutlookMailbox 提取最小池访问组件；复用 OutlookAccountModel 查找、原子领取和按持有者更新状态，Reader 只取 OAuth | Reader 与原微软服务共用，不依附 Reader 模块 |
| 新增 services/mail_reader/config.py | 默认值、schema 校验、secret_box 存取，生成后端私有配置；全局配置一次解析后供工厂使用 | api/config、create_mailbox、probe |
| 新增 services/mail_reader/limiter.py | 所有 Reader 入口共享预算，按规范 base URL + key 指纹划分；不记录 key 原文 | ReaderClient 发送前申请 |
| core/base_mailbox.py / create_mailbox | 新增 provider=microsoft_reader 分支，按需导入 MicrosoftReaderMailbox 并传私有配置；原 microsoft/outlook 分支保持旧行为 | api/tasks._build_mailbox、公共工厂 |
| core/base_mailbox.py / OutlookMailbox | 只为复用池访问职责做必要提取；不注册 Reader 后端，不触发 Reader 密钥解密或访问 | 原微软直连服务 |
| mailbox_class_for_provider / mailbox_provider_supports_fixed_address | 注册独立 microsoft_reader，声明支持已有邮箱绑定；未知 provider 明确拒绝，不归一成 graph | 指定邮箱任务预检查 |
| MicrosoftReaderMailbox 凭据检查 | 要求 OAuth 字段齐全且类型匹配；拒绝 mailapi_url，不切 Graph/IMAP，不调用 OutlookMailbox._resolve_backend | 基线和等待验证码 |
| MicrosoftReaderMailbox.resolve_existing_address | 绑定邮箱时记录 provider=microsoft_reader 与池记录 ID，自动领取与固定地址路径一致 | 指定邮箱自动收码 |
| MicrosoftReaderMailbox.get_current_ids / get_registration_message_ids | 两者均使用 Reader 严格基线，错误上抛；不复用旧 Outlook 吞错入口 | 任务发码前 |
| services/mail_imports/schemas.py | 导入/快照请求增加可选 service_provider=microsoft_reader，type 仍 microsoft；区分物理池类型与所选服务，不接受 API Key | 导入 API |
| services/mail_imports/microsoft_import_rules.py | 为 Reader 增显式凭据解析规则和无密码 OAuth 校验，旧微软导入解析行为保留；顺序不明时报错 | 导入检测前的本地解析 |
| services/mail_imports/providers.py | 按 service_provider 选择 Reader 检测或原微软直连检测；Reader 用单邮箱 /accounts 初始化检测，绑定配置时保留 mail_provider=microsoft_reader | MicrosoftMailImportStrategy.execute |
| api/config.py | 新字段白名单、规范校验、写入秘密分流、GET 掩码状态；保持其他字段兼容 | 设置保存/读取 |
| api/mail_imports.py | 新增单账号 Reader probe 和候选邮箱只读列表；沿用面板鉴权 | 设置页测试卡 |
| core/db.py 与项目数据库迁移入口 | 共享池增加领取持有者/时间字段，兼容旧 in_use 行；迁移不解锁旧占用记录 | 共享池组件、删除/释放保护 |
| api/tasks.py | 接受独立 provider，固定地址预检支持 Reader，任务保存实际服务引用，普通配置快照不把其重写成 microsoft | 公共任务；不改平台协议 |
| services/chatgpt_otp_mailbox.py | 先检查已保存 mail_provider=microsoft_reader，优先调用 Reader 固定邮箱适配器；不得被 _build_outlook_provider 的共享池匹配抢占；prime 失败不切服务 | 已有账号登录取码 |
| platforms/chatgpt/protocol/mailbox_adapter.py | 现有 prime 读取 get_current_ids 并吞错；Reader 改走 get_registration_message_ids，严格基线失败向上传递 | 兼容公共收件契约 |
| scripts/muse_mailbox_claim.py / muse_mailbox_otp.py | 增独立 Reader provider 分支并复用工厂；严格基线失败停止；运行资料只留池/租约引用，禁止复制 OAuth 凭据进 JSON/stdout | 当前 Android 人工辅助取号/取码路径 |
| tests/ | 新增 Reader 客户端/后端/配置/probe/导入与工厂测试，回归旧微软后端 | 隔离测试，不用真实 token |

### 9.1 已定位的隐藏调用必须处理

1. providers.py 的 MicrosoftMailImportStrategy.execute 当前直接 `OutlookMailbox()`，并调用 `probe_oauth_availability`。只改运行时工厂不够，导入时仍会绕回直接 Graph；必须把导入检测纳入 Reader 路由。
2. 独立 Reader 工厂必须绕开 OutlookMailbox._normalize_backend_name；若沿用 microsoft+outlook_backend=microsoft_reader 的旧设计会静默退 Graph。v1.2 不修改原后端白名单，而是直接按 provider 分流。
3. OutlookMailbox.get_current_ids 捕获异常并返回空集合，会让旧邮件过滤失效。Reader 发码前要走严格基线；错误发生时本轮停止在发码之前。
4. services/chatgpt_otp_mailbox._prime 同样吞掉 prime 异常；Reader 需要明确的严格失败路径，不能日志记录一下就继续发码。已明确锁定 Reader 的账号收件错误不能流转其他 provider builder。
5. 导入默认最多 8 线程，并不意味着 Reader 可无限并行；Reader 的导入检测、连接测试、轮询必须共同进入限流器。只改线程数不能保证总预算。

## 10. 内部 API 及第三方 API 的调用清单

### 10.1 浏览器 → 本系统

| 触发位置 | 内部接口 | 请求与返回 |
| --- | --- | --- |
| 设置页打开 | GET /api/config | 返回普通配置及 microsoft_reader_api_key_configured；无 key/密文 |
| 保存配置 | PUT /api/config | 沿用 {data:{...}}；新增 key 仅写；服务器校验后原子保存，不先存部分字段 |
| 选择测试邮箱 | 新增 GET /api/mail-imports/microsoft-reader/candidates?query=&limit=20 | 只返回 id、email、status、enabled；过滤合法 OAuth 和占用项，最多 100，不回传凭据；不领取库存 |
| 测试收件连接 | 新增 POST /api/mail-imports/microsoft-reader/probe | {pool_account_id:123,expected_config_revision:"r..."}；后端校验配置版本、记录及凭据；只调用 Reader 列表接口 |
| 导入邮箱 | 既有 POST /api/mail-imports | 新增 service_provider:"microsoft_reader"、credential_format:"reader_pipe"，type 仍 microsoft；将 Reader 检测与绑定服务贯穿导入流程 |
| 查看库存 | 扩展 GET /api/mail-imports/snapshot?type=microsoft&service_provider=microsoft_reader | 原表中仅返回 OAuth 类型；库存仍共享，计数不解释为 Reader 独占 |
| 创建平台任务 | 既有任务注册接口 | mail_provider=microsoft_reader；不依赖隐藏的 mail_import_source/outlook_backend，不传密钥 |

probe 业务成功示例：

```json
{
  "ok": true,
  "provider": "microsoft_reader",
  "pool_kind": "microsoft_oauth",
  "pool_account_id": 123,
  "email": "demo@outlook.com",
  "checked_at": "2026-12-08T02:00:00+08:00",
  "elapsed_ms": 820,
  "folders": [
    {"folder": "inbox", "ok": true, "message_count": 4},
    {"folder": "junkemail", "ok": true, "message_count": 0}
  ],
  "error_code": null
}
```

测试结果不回传邮件主题、正文或验证码。业务测试失败可返回 200、ok=false、稳定 error_code 和中文 message；HTTP 401 专用于本系统面板登录失效，400 为参数错误，404 为池记录缺失或不可测试，409 为需先保存配置/记录被占用，429 为本机探测接口请求过密。Reader 上游 401 放在上游状态字段中，不伪装成本系统登录失效。两文件夹只成功一个必须显示“部分失败”，不能整体验收通过。

### 10.2 本系统 → Reader

| 时机 | 第三方接口 | 调用频率与作用 |
| --- | --- | --- |
| 单邮箱连接测试 | POST /v1/accounts → /v1/folder | accounts 只放选定邮箱一条 line，初始化并查询 inbox；随后读取其余配置文件夹，不获取正文 |
| 导入检测 | POST /v1/accounts | 每条解析后的实际邮箱单独初始化，folder=inbox、limit=1；成功只证明此时 inbox 可读 |
| 发码前基线 | POST /v1/accounts → /v1/folder | 单邮箱初始化 limit=50；配置含 inbox 时可直接采用本次返回的 inbox ID，再读其他配置文件夹，任一失败则不提交发码 |
| 等待新邮件 | POST /v1/folder | 在总预算、停止检查与 key 限流允许时轮询 |
| 新候选正文 | POST /v1/message | 只对本轮新 ID、符合过滤的邮件调用，提码后停止；不下载附件 |

首版遵循官网“initial login”顺序：每次独立导入检测、probe 或任务收件会话先调用单邮箱 /v1/accounts，再使用 /v1/folder 轮询，不在每次轮询时重复初始化。/folder 能否在服务冷启动或缓存过期后独立认证，仍需 R10 实测，未验证前不删除初始化步骤。首版不调用 /v1/search、/markread、/messages/action、/send、/draft、/img。连接测试、导入、轮询都通过同一个 MicrosoftReaderClient，不在 API 路由中各写一套 requests。

单邮箱 line 从已解析字段构造：`email||refresh_token|client_id`；不将实际邮箱密码交给 Reader。官网说明 password 可选且服务忽略，但没有无密码请求示例，因此空段编码须先经本地契约测试并在 R10 验证。官网明确解析锚点为 M. token：Reader 首版校验 refresh_token 以 `M.` 开头，client_id 为 GUID；其他 token 格式报告“Reader 凭据格式尚未支持”，保留原共享池记录供直连服务使用，不修改或删除 token。M. 前缀只表示格式符合，不证明授权有效。

## 11. 端到端运行时序与作用范围

```text
用户保存「邮箱服务 / Microsoft Reader」
  → PUT /api/config：普通配置 + 新 Key 分开保存
  → 导入邮箱：解析原有四段 → Reader 检测 → 保存同一个 OutlookAccountModel 池
  → 用户选择池邮箱测试：reader-probe → 单邮箱 /accounts → 其余配置文件夹 /folder → 展示可读/错误（不消费邮箱）

平台任务启动
  → api/tasks 准备配置快照
  → create_mailbox(microsoft_reader, extra=任务配置快照)
  → MicrosoftReaderMailbox 从共享 OAuth 池领取 / 解析指定邮箱
  → MailboxAccount 锁定 provider=microsoft_reader、pool_account_id
  → 单邮箱 /accounts 初始化，再读取其余配置文件夹，严格建立旧邮件 ID 基线
  → 平台按原有流程请求验证码
  → wait_for_code → Reader /folder → 新邮件 /message → 返回验证码
  → 平台继续原有步骤
  → 原有 set_account_status / requeue 处理成功、失败或未提交
  → 账号保存实际邮箱服务 mail_provider=microsoft_reader（不含秘密）
```

GPT、Muse 复用同一公共 Reader 实现；各平台不直接调用 duckdns 接口。用户选择手动验证码模式时不初始化或访问 Reader。切换全局配置只影响新任务，运行中的邮箱任务沿用已创建实例；任务恢复优先原账号保存的 provider，不随全局变更改道。

已存在但没有记录服务的旧账号仍沿用旧兼容规则；不能静默全量改 Reader。既有账号需明确选择 Reader 服务后再保存引用。若原任务只在内存持有 mailbox，不能宣称进程重启后自动恢复取码；首版停止旧输入并由用户重新开始已授权流程，不重放旧提交。

## 12. 错误、预算、并发与数据边界

| error_code | 条件 | 行为 / 展示 |
| --- | --- | --- |
| reader_not_configured | 未配置地址或 key | 保存后重试；取号前拒绝 |
| reader_key_invalid | 上游 401 | 停止并提示检查 Reader API Key，不改邮箱库存为已用 |
| reader_credential_invalid | 本地缺 client_id/refresh_token，或已可靠确认邮箱授权失效 | 标本次邮箱授权不可用；不改用 IMAP，不回显凭据 |
| reader_credential_unsupported | 非 M. token、client_id 非 GUID 或无法编码的分隔符 | 本地拒绝发送，说明 Reader 格式限制；不影响共享池中原服务的凭据 |
| reader_upstream_error | 502 且无法可靠区分 Graph/授权原因 | 显示服务端/微软读取失败，保留上游状态，不武断判密钥错 |
| reader_rate_limited | 429 | 读 Retry-After，等待计入总预算，超预算则停止 |
| reader_busy | 503 | 有界退避，最多 2 次，等待计入总预算 |
| reader_timeout / reader_unreachable | 超时或连接失败 | 不把结果当空收件箱；不输出请求体/凭据 |
| reader_invalid_response | 非 JSON、success 不是 true、messages/message 类型不符 | 失败并报告格式问题，不进行验证码猜测 |
| reader_baseline_failed | 发码前任一文件夹未成功 | 停在发码前，按原未提交规则归还 |
| reader_code_timeout | 到截止时间没有符合的新邮件 | 保留该轮失败原因，不换邮箱继续旧流程 |

邮件列表应验证每条 id 非空；invalid 对象不能当空列表。记录 folder+id 引用，轮询时用稳定消息 ID 去重；Graph 邮件跨文件夹移动可能改变 ID，结合发码基线时间、消息日期及内容摘要排除旧邮件移动。没有分页接口时 50 条上限存在窗口遗漏风险，出现列表满且无法确认覆盖时显示证据不足，不宣称“收件箱全部扫描”。

限流首版采用保守总预算 **100 次/60 秒/key**（为默认 120 留余量），测试/导入/轮询共用。多进程共享限流计数采用 SQLite 原子事务或经验证的现有共享组件；只做进程内限流时，部署必须限制为单进程并明确记录。该预算不是对第三方自定义配额的保证；收到 429 以 Retry-After 为准。限流等待和网络超时均须支持 checkpoint，客户端不继承业务住宅代理；使用本机明确的邮箱访问网络策略，不改变 Muse/浏览器业务出口。

不对读取接口自动附带未知重定向：禁止自动跳转，避免将 Authorization 与邮箱 line 发到其他地址。Reader base URL 改动后清除旧测试结果，已保存 Key 只发送给当前配置明确指定的 HTTPS 服务。

## 13. 前端逐文件改动

| 文件 | 改动 |
| --- | --- |
| frontend/src/pages/Settings.tsx | SELECT_FIELDS.mail_provider 新增 microsoft_reader；splitMailboxSections 映射独立 Reader 卡；选中后渲染 ReaderPanel + 受限导入池卡；原 outlook_backend 下拉不变 |
| 新增 frontend/src/components/settings/MicrosoftReaderPanel.tsx | 普通配置字段、write-only key 输入、配置状态、邮箱候选选择、测试 loading、成功/失败结果、未保存禁用测试；复用 Form 实例 |
| frontend/src/components/settings/MailImportPanel.tsx | 复用原组件，通过 serviceProvider="microsoft_reader"、allowedAccountTypes 等属性形成 Reader 专属区域；提交 service_provider；限定 OAuth、隐藏其他类型入口；不复制组件和底层表 |
| frontend/src/lib/mailImport.ts | Reader 不加入 MAIL_IMPORT_PROVIDERS 的归一集合，resolveEffectiveMailProvider 必须原样保留 microsoft_reader；物理池 UI 复用另用能力映射，避免把服务改写成 microsoft |
| frontend/src/pages/RegisterTaskPage.tsx | 邮箱服务列表新增 Reader，独立 provider 原样提交；Reader 下隐藏微软直连 Graph/IMAP 与其他导入类型选项，只显示使用已配置服务的摘要 |
| frontend/src/pages/MuseAccounts.tsx 等账号详情 | 显示“邮箱服务：Microsoft Reader”；共享池来源可附注，不能将实际 provider 展示为微软直连 |

设置表单 get_config/save 要兼容只写密钥和 configured 布尔值；不能把 configured 布尔值当字符串设置写回。所有邮箱服务选择器共用 Reader provider 定义；原 graph/imap 下拉保持原语义。Reader 选项不能在保存、任务准备或取码时被归一成 microsoft、mail_import 或 graph。

## 14. 分步交付清单（实施时逐项更新）

| 编号 | 交付内容 | 通过条件 | 当前状态 |
| --- | --- | --- | --- |
| R1 | Reader 私有配置、密钥加密及只写 API | 保存刷新保留；空白不清除；明确清除生效；GET/日志无 key 或密文 | 通过（本地隔离验收） |
| R2 | ReaderClient 与共享预算 | 200/401/429/502/503/非法响应分类正确；不重定向；有总截止时间 | 通过（本地隔离验收） |
| R3 | Reader 独立 Mailbox、工厂和共享池迁移 | provider 原样贯穿；缺 OAuth 拒绝；固定邮箱/自动领取均锁定 Reader；并发/归还/旧占用迁移保护通过 | 通过（本地隔离验收） |
| R4 | 发码前严格基线与正文提码 | 旧邮件不取码；任一文件夹失败不发码；停止/跳过/超时有效 | 通过（本地隔离验收） |
| R5 | Reader 凭据解析与导入检测 | 两种显式顺序、无密码均可导入；歧义拒绝；只走 Reader 检测；重复不占额外配额；表单服务不被改回旧值 | 通过（本地隔离验收） |
| R6 | 候选列表、共享库存管理和 probe API | 不回传凭据、不消费库存；占用时不探测/删除/改凭据；删除明确共享影响；部分失败可见 | 通过（本地隔离验收） |
| R7 | 设置页布局与保存 | 默认邮箱服务有独立 Reader 选项；专属配置+共享 OAuth 池卡；切页/刷新保留；不覆盖微软直连设置 | 通过（本地隔离验收） |
| R8 | 导入面板/任务页/账号收码/Android 辅助脚本 | provider 原样贯穿，claim/otp 工厂一致；不泄露凭据到运行文件；手动收码零 Reader 调用；原服务回归通过 | 通过（本地隔离验收） |
| R9 | 隔离及本地界面验收 | 临时数据库/假凭据；实际表单保存、重开、测试 loading/错误、配置变化无测试错用 | 通过（本地隔离验收） |
| R10 | 真实授权邮箱收件验收 | 真实 Key + 选定测试邮箱，先基线后收到新测试邮件，确认解析正文，不发平台注册 | 受阻：缺服务 Key 与选定测试邮箱 |
| R11 | 备份与部署 | 健康检查、加载版本、配置重开验证；保留旧 Graph/IMAP 设置，失败能切回 | 通过（本地 8000；真实收件仍待 R10） |

上述 R 清单替代第一阶段粗粒度 M2–M5/M8 的验收描述；混合调度 M6/M7 保留未执行，但共享池基础原子领取与持有者校验必须先在 R3 完成，不能拖到混合阶段。不能因本地假响应取码通过就勾选 R10。

## 15. 实施顺序和完成定义

顺序：R1 → R2 → R3/R4 → R5/R6 → R7/R8 → R9 → R10 → R11。缺真实 Key 时可完成代码、隔离测试和界面验收，R10 保持受阻；是否先部署应记录为“代码已部署、真实收件待验收”，不能写“Reader 全链路可用”。

本阶段完成效果：用户在默认邮箱服务中独立选择 Microsoft Reader 并保存 Key，在其专属区域导入和查看共享微软 OAuth 池；公共任务领取邮箱后，由 Reader 获取新邮件并返回验证码。任务记录能核对实际收件方式；查询错误会显示，不会悄悄换后端。混合邮箱服务另起实施阶段，不随本次接入自动启用。

## 16. v1.2 服务身份与共享池一致性补充

- 服务与库存分开：`microsoft_reader` 是独立第三方工具；`microsoft` 是原微软直连服务；`microsoft_oauth` 是双方可用的凭据类型。共享库存不代表两种服务可以同时领取同一邮箱。
- 复用库存必须共用领取/释放互斥与数据库条件更新；禁止 Reader 自造另一把线程锁后宣称不会重复。R3/R8 要增加直连与 Reader 并发争用同一记录时仅一方成功的测试。
- Reader 页面展示“与微软导入服务共享 OAuth 库存”，数量不作独占库存解释。一个服务领取后，另一个服务的同一记录也必须显示已占用。不会复制或自动重导入同一邮箱。
- 原通用导入请求 `type=microsoft` 表示数据结构与池策略；新增 `service_provider=microsoft_reader` 表示本次通过哪个工具检测与使用。`bind_to_config=true` 时写回 Reader，不允许旧导入实现把它改回 microsoft。未知 service_provider 或与池类型不匹配时拒绝。
- Reader 模式禁止别名拆分首版自动启用；只接受明确导入的邮箱地址，是否支持 Outlook 别名后续实测，不复用别名扩展后直接宣称 Reader 兼容。
- 已有账号取码路由先检查明确服务引用。账号保存 Reader 后，即使它也能在微软共享池查到，仍然走 Reader，不由旧 Outlook 自动探测抢占；错误不转直连。
- 测试补充：选择 Reader→保存→重开→创建任务→实际工厂→账号结果，所有环节 provider 均为 microsoft_reader；切回微软导入后原 Graph/IMAP 选项保持；Reader 下旧 mail_import_source=mailapi/applemail 不影响只取 OAuth。
- v1.2 当时仅修订方案，无代码、配置、数据库或服务变更；最新代码实施状态以第 14、19 节为准。

## 17. v1.3 遗漏核对与实施优化（本轮结论）

### 17.1 凭据格式不能直接套用原导入解析器

现场代码 `MicrosoftOAuthRowParser` 目前只认 `邮箱----密码----client_id----refresh_token`，且强制密码非空；Reader 官网示例则为 `邮箱|密码|refresh_token|client_id`，顺序不同。这不是换分隔符就能解决。

Reader 专属导入区增加明确的“凭据格式”选项，首版支持两个固定格式：

| 选择项 | 输入 | 解析规则 |
| --- | --- | --- |
| Reader 格式（默认） | email\|password\|refresh_token\|client_id | 严格四段，末段校验 client_id 的 GUID 结构，密码允许空 |
| 本系统微软格式 | email----password----client_id----refresh_token | 严格四段，第三段为 client_id，密码允许空，仅 Reader 模式放宽 |

导入 API 增 `credential_format=reader_pipe|system_four_dash`，Reader 不接受未知格式或静默交换字段，不生成或保存占位密码。内部模型仍保存规范 email/password/client_id/refresh_token；服务端发送 line 时才按 Reader 顺序组装，并使用空密码段，不转发已有实际密码。

首版不承诺支持官网所有容错语法（冒号、任意垃圾字符、任意顺序）。按用户选择的字段顺序解析，再校验 Reader 所需 `M.` 前缀和 GUID；不靠前缀猜测并交换字段，避免把邮箱密码中的分隔符误认成字段。无法明确解析时返回行号与格式错误，不回显整行。Reader 不强制密码；原微软直连导入保持原规则，不能为 Reader 改坏旧流程。

### 17.2 导入完成会改回旧服务，必须修到前端回调

现场 `MailImportPanel` 在微软导入完成、来源切换时均执行 `mail_provider:'mail_import'`，并调用 persistImportSource。v1.2 只要求服务端保留 provider，不足以防止下一次保存时被前端覆盖。

- Reader 模式将 provider 固定在组件属性中；导入成功保留 `microsoft_reader`，不执行旧 handleTypeChange/persistImportSource 的服务重写。
- 服务端导入响应在 meta 显式返回 service_provider，前端核对一致后展示；snapshot 也携带本次 service_provider，不能只从 type=microsoft 推导服务。
- Reader 的 `bind_to_config=true` 绑定独立服务，但不覆盖旧 mail_import_source/outlook_backend。原 Microsoft 导入当前主要由前端绑定，需分别改前后端，不能误写成“已有服务端逻辑会自动完成”。
- 单次导入在开始时固定已保存配置版本，整个批次用同一个地址和 key；用户中途保存新的 Reader 配置，不影响该批已开始的请求。
- 先本地解析、查重、检查已注册/禁用，再调用 Reader 验证，避免重复记录消耗 API 配额。只对本次新记录验证；不能对整个库存自动逐条发凭据。
- 失败记录保留原输入供用户修正，不因部分失败无条件清空导入框；展示成功/失败数量，错误只有行号、邮箱掩码和稳定原因。

### 17.3 共享库存必须有持有者，不能只用 in_use 状态

当前表只有 status/last_used，领取虽有线程锁，但没有领取持有者。仅把 UPDATE 改成条件更新可以防双领，仍防不了旧任务结束后把新任务的占用归还。

最小改法：在 OutlookAccountModel 增 `claim_id`、`claimed_at` 两个可空字段，统一放在 `core/microsoft_mailbox_pool.py`；复用项目迁移机制，禁止通过删除重建表迁移。claim_id 为随机不透明引用，不是 token。Reader 与原微软服务必须调用同一组件。

| 操作 | 必须满足的条件 |
| --- | --- |
| 自动领取 | enabled 且状态 available/旧空值，类型符合 OAuth，按原规则排除已注册；事务内条件 UPDATE，rowcount=1 才领取成功 |
| 更新/归还 | 同一 pool_account_id、claim_id 且当前确为 in_use；旧任务凭旧 claim_id 不能更新新占用 |
| 固定地址读取 | 明确授权邮箱，类型和凭据校验；已 used 仍可用于该账号登录收件，不重置为 available；与活跃写入/领取互斥 |
| 删除/批量删除/修改凭据 | in_use 拒绝，服务端按每条实际状态核对，批量部分失败逐条返回；前端禁用不能代替后端检查 |
| probe | 不消费库存，不改 status；用短时互斥阻止测试与修改/领取同时发生；忙则 409。Read-only probe 不持久设置 available→in_use |
| 进程崩溃 | 不因到期或重启自动归还；保留 in_use/claim_id 待核对，不重放提交 |
| 旧占用迁移 | 已 in_use 但 claim_id 为空，保留占用，不能当空闲；人工核对后再处置 |

状态回收：发码前基线明确失败且未提交地址时，按本次持有者归还；发码请求结果未知、已发码后中断或账号结果不确定，不自动变回 available。成功沿原规则标 used。这里只定义邮箱库存生命周期，不把网站注册结果与 Reader 服务是否健康混为一谈。

**不新增每个服务一套库存表、常驻租约续期服务或自动 TTL 解锁。** 本轮只收敛共享池少量操作与必要迁移，避免扩成整个邮箱系统重写。Reader 模式别名扩展关闭；旧别名/主地址是否指向同一邮箱不做猜测，Reader 首版按明确池 ID/精确邮箱绑定。

### 17.4 Android 辅助路径不能遗漏，也不能复制秘密到运行文件

现场 `scripts/muse_mailbox_claim.py` 只支持 MaliAPI/Outlook；`muse_mailbox_otp.py` 遇到非 MaliAPI 会直接建 OutlookMailbox。claim 脚本还将 mailbox_extra 字符串字段写进 JSON 并输出，可能包含 OAuth 凭据。Reader 不能直接沿用这条记录方式。

- 新增 Reader 分支，claim 和 otp 都按记录的 provider 使用公共 create_mailbox；禁止 otp 的 else 默认落 Outlook。
- Reader claim 文件只保留 provider、pool_account_id、claim_id、配置版本、必要基线引用；不含 API Key、refresh_token、client_id 或邮箱密码；stdout 同样不输出 mailbox_extra。
- 严格基线失败时停止并按 17.3 释放，不生成“可以继续发码”的成功记录。otp 必须先校验 claim 完整和所属，不能 baseline 缺失时按空集合继续。
- 取码完成/停止、进程恢复及结果未知沿同一库存规则。未知 provider 明确报错。
- 首版不承诺改造未被本次流程调用的所有历史工具脚本；以上两个当前公共辅助入口必须覆盖，其他工具列为范围外，不得宣称全仓所有收件通路已接入。

### 17.5 前端共享池管理与首次配置顺序

首次使用顺序固定为：选择 Reader → 保存 API 地址/Key → Reader 格式导入邮箱 → 从已导入池选择一封测试 → 建立基线并读取一封新邮件。没有邮箱时连接测试显示“先导入邮箱”；没有 Key 时导入检测明确提示先保存服务配置。不能让用户等待一个永远没有候选的测试下拉。

Reader 页面库存卡增加固定说明“与微软导入服务共享 OAuth 库存”。删除按钮文案为“从共享邮箱池删除”，确认中说明其他服务也会失去该条本地凭据；不删除第三方邮箱本身。先采用可逆的禁用/启用作为常用操作，原删除需明确确认并拒绝活跃占用。不能把服务切换动作等同于移除邮箱。

候选列表返回 id/email/status/enabled，屏蔽 in_use 和不兼容类型；允许选择 used 的已授权账号进行只读收件测试，不拿它重新注册。快照 count/items/摘要都在服务端应用 OAuth 过滤，不能只前端隐藏非 OAuth 行却显示整池数字。明确其计数为共享兼容库存，而不是 Reader 独占或已验证库存。

“上次测试”首版只在当前组件保存安全摘要，配置或测试邮箱变化即作废。页面重新打开显示“未测试”，不额外新增健康数据库表。用户即使刚通过连接测试，也只证明所选邮箱当时能读取指定文件夹，不证明未来验证码一定送达。

### 17.6 配置版本、密钥和错误收敛

- 采用配置 revision（不含 key 指纹）校验测试对象。probe 请求增加 `expected_config_revision`；保存返回 revision，GET 配置同时返回；服务端版本不符 409。仅靠前端 dirty 标记不能识别另一窗口修改配置。
- probe、导入和任务使用一次解析出的不可变 `{base_url,key,folders,interval,revision}` 私有对象。运行中不能拿旧地址搭配新 key。切换服务不重定向已运行任务。
- 新任务只存非秘密 revision 引用；重启后无法恢复旧配置时明确失败，不能假装恢复原网络上下文。密钥轮换后旧任务若收到 401 就停止，不反复尝试新旧密钥。
- secrets 必须在密钥预检、全部字段校验通过后原子保存；损坏密钥不能被空值覆盖。测试异常不打印 requests 请求对象、响应任意正文或整份配置。
- 读取和错误响应增加本系统自设的最大响应体限制（首版 2 MiB），避免正文或异常页无上限加载；超限显示 reader_response_too_large，不截断后继续提码。官网 /message 会处理内联图片，CID 图片可能成为 data URI；即使本系统不访问 /img，正文响应仍可能较大。2 MiB 不是官网限制，R10 应验证正常目标邮件是否适用。官网 30 MB 限制针对附件提交，不是收件响应上限；本项目不接入附件下载。
- 基线、轮询和重试使用同一 monotonic 截止时间；poll_interval/Retry-After/限流等待均不得延长总预算。逐个短等待检查停止，不能一次睡眠数分钟。
- 严格区分“无新邮件”与“服务请求失败”：持续超时不能最后只报“没收到验证码”；结果保留最后错误类别与成功轮询时间，不返回邮件正文。

### 17.7 可实施范围及验收加项

R1～R11 仍为唯一实施清单，以下用例归入原条目，不另造一份互相矛盾的完成统计：

| 对应项 | 补充验收用例 |
| --- | --- |
| R1/R6 | 新建配置、空白保留、显式清除、SecretBox 不可用、多窗口 revision 冲突；更新 key 后旧测试不显示有效 |
| R3 | 两进程 Reader/原微软争同一邮箱；旧 claim 不能释放新占用；迁移保留旧 in_use；固定 used 邮箱读取不重入空闲池 |
| R5/R7 | Reader 官网顺序与本系统旧顺序分别导入；Reader 无密码可用；旧微软规则回归；导入完成 provider 不被改回 mail_import |
| R6 | 快照/候选/删除都过滤类型并保护占用；共享池删除提示明确；部分批量删除结果可见 |
| R8 | Android claim→otp 都走 Reader；运行 JSON/stdout 无凭据；Reader 锁定账号不被 Outlook 自动路由抢占 |
| R2/R4 | 限流和停止共享总预算；响应过大；部分文件夹失败；邮件在文件夹间移动、前 50 条覆盖不足不误取旧码 |
| R9 | 实际 UI 从首次配置到导入、测试；失败输入保留；Reader 服务切换、旧参数残留、刷新重开及配置版本变化 |

**审核结论：** 独立服务入口和共享池方向可行，原 v1.2 仍有上述实施遗漏。v1.3 已补到字段、文件、生命周期和验收层面。这是 v1.3 的设计复核结论；最新代码实施状态以第 14、19 节为准，真实收件不能以本地测试代替。

## 18. v1.4 官网 API 文档二次核对（2026-12-08）

依据：https://microsoft-reader.duckdns.org/api/ 。本次 GET 返回 200；官网原文和抽取文本保存在 `outputs/microsoft-reader-review/official-recheck.html`、`official-recheck.txt`。官网标题为 API v2.0，但程序路径仍为 `/v1`，不能把地址改为 `/v2`。以下是文档契约，不代表真实邮箱验收通过。

### 18.1 认证、初始化和响应结构

- 两层认证必须分开：请求头 `Authorization: Bearer <Reader API Key>` 是服务密钥；正文 `line` 中的 refresh_token/client_id 是邮箱 OAuth 凭据。不得把邮箱 token 放成 Reader Bearer Key。
- 官网推荐 `/accounts` 作 initial login，`/folder` 作刷新及切换文件夹。按 10.2 的保守顺序实现；单邮箱初始化必须验证 `accounts` 是数组、恰好返回一个对应邮箱的结果、该条 `success === true` 且 `messages` 是数组。没有顶层 `success` 的保证；HTTP 200 或另一条邮箱成功都不能证明本邮箱通过。
- `/folder` 验证顶层 `success === true`、`folder` 与所请求文件夹对应、`messages` 为数组。`messages: []` 是合法空箱；缺字段、null、对象等不是空箱。
- 列表采用 Reader 自有字段 `id/fromName/fromAddress/subject/date/unread/hasAttachments/preview`。`date` 允许 null；`preview` 最长 200 字符。不能套用 Graph 的 `value`、`receivedDateTime`、`body.content` 解析。
- `/message` 请求使用 `{line,id}`，验证 `success === true` 及嵌套 `message` 对象、请求与响应 ID 对应；正文读取 `message.text`、`message.html`。HTML 只用于安全的文本提取，不在前端直接执行或加载其中图片。`attachments` 是元信息，不是可下载附件内容。
- 官网没有机器可读的稳定错误码保证，只有 `error` 字符串。本系统 error_code 是自己的分类；保存的上游安全摘要不得包含任意正文、邮箱凭据或 API Key。`/accounts` 单条失败须单独处理，不能当作整个 API 鉴权失败。

### 18.2 新邮件判定与不确定窗口

官网未保证列表排序、分页、增量游标、不可变消息 ID，也未提供 refresh_token 轮换回传字段。不能把 limit=50 写成“最新 50 封”的承诺，不能自行猜分页参数。每个配置文件夹均建立基线；跨文件夹移动、日期为 null、日期解析失败或列表满导致覆盖不足时，不能仅凭“本轮首次看到 ID”就当新验证码。

候选邮件可先按明确发件人和主题筛选；关键词可能只出现在正文，不能仅因 200 字预览不含关键词就丢弃候选。受共享预算约束获取正文后，再用平台对应提码规则核对。若无法排除旧邮件，应继续等待或报告证据不足，不返回猜测的旧验证码。缺日期且存在移动/覆盖风险时需其他可靠新邮件证据，不能将本地首次发现时间冒充收信时间。

### 18.3 官网要求、自设策略与待实测项

| 类型 | 内容 | 验收归属 |
| --- | --- | --- |
| 官网明确 | HTTPS `/v1`；API Key + 邮箱 line；M. token/GUID；accounts 逐项结果；folder/message 嵌套结构 | R2/R5 |
| 官网明确 | 每 key 默认 120/60 秒可定制；每 IP accounts 30、folder 240、message 500；全站共享并发 40；429 的 Retry-After 为秒 | R2 |
| 本系统自设 | 100/60 秒/key 预算、503 最多两次退避、2 MiB 响应上限、总截止时间和初始化生命周期 | R2/R4，不能标成服务商保证 |
| 待真实验证 | 空密码段编码、选定邮箱 token 授权兼容性、accounts→folder→message、缓存失效后的行为、正常邮件体积 | R10 |
| 首版不作保证 | folder 冷启动独立认证、非 M. token、服务端排序/分页、token 轮换回传、长期可用性 | 不以假响应测试宣告支持 |

共享预算除按 key 计数外，还须覆盖本系统同一出口 IP 的相关端点预算，特别是导入的 accounts 30/60 秒；不同 key 也不能突破该 IP 的端点配额。其他客户端共用 key/IP 的消耗无法由本系统完全掌握，收到 429 仍必须按实际响应处理。Retry-After 缺失或非法时有界退避，超过剩余总预算即结束，不忙循环。官网“不持久化凭据”的说明是服务方声明，未经本项目独立审计。

### 18.4 并入权威清单的验收用例

R1～R11 仍为唯一实施清单，当前状态不因本次文档复核而改变：

- **R2/R5：** 两层认证不混用；无密码四段编码；M. 格式限制；accounts 单条失败和部分失败；HTTP 200 但 schema 错误；合法空数组；message 嵌套字段；date=null；401/400/502 分类；按 key 与 IP 限流、Retry-After 缺失及超预算。
- **R4：** 预览不含关键词但正文含码；乱序列表；满 50 条窗口；旧邮件移动后换 ID；日期为空或错误；超大内联图片导致响应超限。无法证明新邮件时不取旧码。
- **R9：** 初始化或文件夹部分失败时 UI 显示失败；上游 401 不触发本系统退出登录；不把未支持 token 标成整个共享池无效。
- **R10：** 用授权测试邮箱先验证单邮箱 accounts→folder→message 和空密码编码，再建立基线、人工发送一封新测试邮件并取码；folder 冷启动及缓存过期需独立记录结果，不将其作为已通过事实。

**v1.4 官网复核结果：通过契约复核及方案修订。最新代码实施状态见第 14、19 节；R10 仍受阻于缺少 API Key 与选定授权测试邮箱。**

## 19. v1.5 代码交付与本地验收（2026-12-08）

本轮按“代码更新”范围完成 R1～R9。Reader 是独立 `microsoft_reader` 服务，沿用现有共享邮箱库存；没有启用混合调度。代码验收阶段未操作运行库；随后已按用户授权完成本地 8000 部署，见 19.3。

### 19.1 已落实的入口

- **设置页**：邮箱服务新增 Microsoft Reader，独立配置卡、只写密钥、显式清除、文件夹、轮询间隔、测试邮箱与连接测试；保存刷新后保留，配置变化使旧测试失效。
- **导入与库存**：Reader 区域复用 MailImportPanel；两种明确字段顺序、密码可空、M. token/GUID 校验；通过 Reader 单邮箱初始化检测，重复记录先本地拒绝；共享池有禁用/启用和占用保护，删除提示共享影响。
- **收件**：新增 `services/mail_reader/{config,client,limiter,mailbox,importer}.py`；accounts 初始化、folder 轮询、message 正文解析；严格基线、响应结构检查、限流、总预算、停止检查及安全错误分类。不切换到 Graph/IMAP。
- **共享池**：新增 `core/microsoft_mailbox_pool.py`；数据库条件领取和 claim_id 持有者检查，原 Outlook 路径同步使用。迁移新增 claim_id/claimed_at，保留历史 in_use；不新增独立库存或自动 TTL 回收。
- **公共任务与账号**：GPT/Muse 使用同一个 Reader 工厂；任务私有配置在内存固定，账号保存服务、池 ID 和配置版本引用。Muse 列表及详情显示来源；手动验证码任务不加载 Reader 密钥、不初始化邮箱。
- **已有账号与 Android 辅助脚本**：Reader 来源优先明确路由；旧 Outlook 匹配不能读取已占用邮箱；claim/otp 使用公共工厂，运行记录不复制 OAuth 凭据、密码或服务 Key。

### 19.2 验收证据和产物

合成凭据、临时数据库和本地 HTTPS 接收端下，共 **196 项测试通过**，其中 Reader 专项 **34 项**；前端 TypeScript/Vite 构建通过。覆盖两进程争用、旧持有者拒绝、历史占用迁移、客户端证书校验、真实本地请求序列化、正文提码，以及浏览器中的保存→刷新→导入→测试通过/失败→配置改变后禁用测试。上游请求使用合成响应，没有发起平台注册或读取真实邮箱。

- 测试记录：`outputs/p66-reader-review/verification.xml`。
- 页面验收截图：`outputs/p66-final-03/test_real_settings_ui_save_rel0/reader-settings.png`。
- 已部署前端构建：`outputs/p66-reader-dist/`；构建命令 `npm.cmd run build -- --outDir ../outputs/p66-reader-dist`（在 frontend 目录执行）。
- 测试命令中的 `P66_UI_STATIC` 指向上述构建目录；`tests/conftest.py` 将数据库和加密密钥隔离到临时目录。系统默认 pytest 临时目录曾出现 Windows 权限错误，已改用本次独立 `--basetemp=outputs/p66-final-03` 后通过。
- 现有生产前端保留原版本，避免新页面调用尚未加载的 Reader API。没有停止原服务、执行运行库迁移、修改真实邮箱配置或推送 GitHub。

### 19.3 剩余事项

**R10：受阻。** 尚无 Reader API Key 与选定授权测试邮箱；空密码段、实际邮箱授权兼容性、真实新邮件收取、服务缓存行为和正常邮件体积均待真实验收，不能由上述测试替代。

**R11：通过（本地 8000 部署）。** 2026-12-08 02:17（Asia/Shanghai）备份后重启。运行入口 `http://127.0.0.1:8000`，实际监听 PID `13624`，前端资源 `index-BMPL8Sdj.js`。Reader 三个接口已进入 OpenAPI，配置读取及候选邮箱读取返回 200；首页、设置页、Muse 页面及新 JS 资源返回 200。运行库已存在 `claim_id/claimed_at`，迁移前后各表记录数及 Outlook 状态分布保持一致。未切换或保存真实邮箱服务设置；设置保存重开沿用 19.2 的隔离浏览器证据，不冒充生产配置写入验收。

- 回退材料：`.secrets/p66-reader-deploy-20261208-021750/`，含 SQLite 在线备份、原静态目录、配置/密钥文件及工作区 diff。
- 部署核对：`outputs/p66-reader-review/deployment-verification.json`；运行日志 `logs/p66-reader-20261208-021750.{out,err}.log`。启动日志确认数据库初始化成功，Muse 自动续跑与定时推进保持关闭。
- 结论：代码已部署、真实收件待验收。R10 未通过前不能宣称 Reader 全链路可用。

### 19.4 部署后复查与修正（2026-12-08）

本次检查发现并修正三处问题，R1～R11 的权威状态不变，R10 仍未完成真实收件验收：

- 测试邮箱候选列表与领取条件不一致：带 MailAPI URL 的混合旧记录可出现在 Reader 候选列表，但不能被 Reader 领取。候选列表现排除这些记录，并与领取规则一致处理历史空状态。新增用例验证每个候选都可取得检查占用，且不展示不兼容、禁用或已占用记录。
- 连接测试的迟到结果：发起测试后修改配置、密钥或测试邮箱，旧结果可能重新显示“测试通过”。前端现按请求代次丢弃失效响应和错误；隔离浏览器测试覆盖请求尚在进行时修改配置、随后旧请求成功返回的场景。
- 邮箱服务下拉框会定位到当前选项，顶部 Reader 可能不在可见区域。现支持按名称搜索，在下拉框输入 `Reader` 可直接定位；此前仅凭资源检查将不可见归因于旧页面不充分。

验收：受影响路径 **131 项通过**（含 Reader 专项及配置保存、导入、共享池、旧 Outlook、GPT 取码和任务控制），前端 TypeScript/Vite 构建通过。测试使用隔离数据库与合成上游响应；记录 `outputs/p66-reader-review/review-verification.xml`。

修复已部署至本地 8000，监听 PID `2356`，前端 `index-BLuixpqL.js`。实际浏览器确认可以搜索并打开 Reader 配置卡，无 JS 异常；账号、邮箱库存与配置表逐行对比本次备份一致，没有保存或切换真实服务设置。现场记录 `outputs/p66-reader-review/followup-deployment.json`；回退材料 `.secrets/p66-reader-review-20261208-062612/`。Muse 自动续跑与定时推进保持关闭。
