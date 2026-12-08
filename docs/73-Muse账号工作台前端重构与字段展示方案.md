# P73 Muse 账号工作台前端重构与字段展示方案

版本：v1.6 · 2026-12-08。选定设计：A 版账号工作台。补充 P72/P75 计数、日志与能力边界审计；冲突内容以第 16 节为准。

本方案范围内，实施与验收状态统一记在第 12 节。P72 继续管理原有注册、模块和状态链路；P73 不重开或覆盖 P72 的暂缓事项。

## 1. 目标与当前交付状态

保留原应用左侧栏，只整理 Muse 内部的账号管理、注册任务、新建注册和详情。功能不因简化显示而丢失，后端字段不因为存在就全部铺到页面上。

本轮已经完成代码、接口及预览对照，编写本方案。正式前后端重构、部署及现场验收均未执行。HTML 的模拟按钮不代表接口已经接通。

参考预览：[A 版](http://127.0.0.1:18772/version-a.html?revision=3)。离线文件：`outputs/muse-ui-preview-20261208/version-a.html`。预览会继续改进，以下清单才是正式实施边界。

用户已经明确：不在主列表展示任务编号、尝试编号、本地数据库编号；不堆叠“已获准”“状态待复查”和出口诊断说明；空错误、空数组不展示；默认用中文业务描述。

## 2. 核对依据及确认的缺口

| 对象 | 实际核对文件 / 接口 | 结论 |
| --- | --- | --- |
| 原菜单与路由 | `frontend/src/App.tsx` | 保留仪表盘、任务运行、支付中心、平台管理、任务历史、代理管理、全局配置 |
| 账号与任务 | `frontend/src/pages/MuseAccounts.tsx` | 有账号/任务页签、待补存、分页、排序、搜索、导出、真实刷新、凭据修复和详情 |
| 两个注册入口 | `RegisterTaskPage.tsx`、`lib/muse.ts` | 页面注册与弹窗注册的 payload 不同；不能只把旧表单放一起 |
| 资料和能力 | `MuseProtocolFields.tsx` | 有生日校验、接码选择、固定模块模式、服务能力摘要；地区描述存在不一致 |
| 结果与输入 | `MuseResultPanel.tsx`、`MuseTermsConsent.tsx` | 有结果明细、验证码、版本化条款、逐项条款及原账号补存 |
| 人工控制 | `MuseNodeControlPanel.tsx`、`api/muse.py` | 接管、等待在途、交还复查及控制凭证恢复不能漏掉 |
| 日志和任务控制 | `TaskLogPanel.tsx`、`api/tasks.py` | 包括复制日志、跳过当前、停止、日志断线续读和结束回调 |
| 批次 | `MuseBatchPanel.tsx`、`platforms/muse/batch.py` | 有 schema、预设、轮询、进度、阶段覆盖、CSV；后端还有续跑接口，原面板未提供按钮 |
| 公开字段 | `platforms/muse/public_schema.py`、`lib/muse.ts` | 后端白名单比前端类型更完整，含 VM 标识、类型、名称、到期时间及凭据存在标记 |
| 服务现场 | 只读核对本机 8000 的 accounts/tasks/status、batches/schema | 记录返回结构；未写入账号、发码、注册或触发远端动作 |

当前批次 schema 为 21 项，defaults 还有额外字段。不能把“没有出现在 schema”统一判定为无效：例如 `require_open_window` 在当前 runner 中仍有调用。附录逐字段留账，实施时逐项核实消费路径。

确认需要修正的预览遗漏：复制/跳过日志、完整条款交互、条件化续跑、VM 详细资料、邀请状态、查询失败后的历史快照。必须纳入实现验收，不能照搬 HTML 后宣称全部完成。

## 3. 页面与交互结构

Muse 内部只有两个导航页签：**账号管理 / 注册任务**。**新建注册是唯一的主操作按钮，打开同一个抽屉，不另建第三个页面或第二个弹窗。** 单次和批量在抽屉中切换，使用一份当前表单状态，通过两种适配器提交。此处修订原稿“三个页签”与“抽屉”混用的歧义。

- 账号管理：账号列表与待补存子页签；批量勾选、搜索、状态筛选、时间排序、分页、刷新列表、刷新真实状态、停止后续查询、导出。
- 注册任务：单次/子任务与批次管理子页签；执行进度、处理验证码与条款、日志、停止/跳过、关联账号、任务导出。
- 新建注册：右侧抽屉中的单次/批量选择。常用资料直接显示，运行参数按组收起。完成创建后定位到任务记录。
- 账号详情：账号概况、设备与注册信息、查询记录。内部编号和技术诊断按需折叠。

不新增公共服务侧栏，不把 GPT 页面并入 Muse。旧 `/accounts/muse?view=tasks` 保持可访问；旧 `/register?platform=muse` 进入统一 Muse 创建入口，GPT 注册路由行为不变。

正式发布只存在一套 Muse 界面。旧地址只负责 `replace` 跳转，不渲染旧页面；旧注册弹窗、旧 Muse 单次表单、旧批次面板内的重复表单必须从活动渲染链移除。禁止用隐藏 CSS、折叠“旧版配置”、iframe、新旧页签或 feature flag 把两套产品界面同时保留。底层表单/日志/控制组件可复用，但同一动作只有一个界面实现。回退材料放发布备份，不作为用户可访问的“旧版入口”。

## 4. 展示原则与中文文案

### 4.1 信息分层

| 层级 | 展示内容 | 不展示内容 |
| --- | --- | --- |
| 主列表 | 邮箱、邮箱服务、设备/流程 ID、当前账号状态、VM 分配、探测 IP、创建时间、操作 | 内部任务/尝试/数据库编号、英文返回码、出口诊断段落 |
| 账号概况 | 状态、保存结果、实际注册资料、实际处理要求 | 推测的资料、空错误区、重复状态标签 |
| 设备与注册信息 | 设备和流程、服务端账号 ID、App/节点、有数据的网络记录 | 缺失字段整卡占位 |
| 查询记录 | 本次查询结果、时间、耗时、实际失败原因、必要历史快照 | 用历史成功冒充本次成功 |
| 折叠排查信息 | HTTP/业务码、内部编号、请求阶段、来源、接口和原始已脱敏响应 | 访问令牌、刷新令牌、验证码、密码、代理认证信息 |

### 4.2 空值与状态

`null`、`undefined`、空串、空数组、空对象默认不生成行或卡片。`false` 和数值 `0` 是有效值，不能误隐藏。未记录值与业务状态 `unknown` 分开：后者可以显示“状态未确认”。

**例外：用于状态判定的“对象是否存在”不能靠空对象通用规则过滤掉。** `retos={}` 在白名单中是存在性信号；保留给判定器，仅不直接把 `{}` 展示给用户。

错误只有实际存在时展示，并翻译为中文。多个失败记录不以“没有错误”代替“尚未取得结果”。

### 4.3 必须统一的文案

| 原值 | 默认文案 | 技术详情保留 |
| --- | --- | --- |
| `201 · otp_sent` | 验证码已发送 | HTTP 201、otp_sent |
| `待处理：OTP` / `waiting_input` | 等待邮箱验证码；若 kind=terms 则“等待确认条款” | kind、request_id、attempt_id |
| `B-207 / 第 1 次` | 批次 207 · 第 1 次注册 | batch_id、attempt_no |
| `registrationBlocked` | 服务端拒绝本次注册 | 原错误码，不推断具体原因 |
| `ccv_required` | 需要年龄核验 | 原业务码 |
| 上游查询 HTTP 401 | 账号认证失败 | HTTP、端点、查询范围；面板登录失效单独处理 |
| HTTP 403 | 请求被服务端拒绝 | 结合实际 business code；不能一律当成 registrationBlocked |
| HTTP 429 | 请求过于频繁 | 服务端实际提供的 Retry-After；不编造恢复时间 |
| `completed` / `done` | 任务已结束 | 不自动翻译成“注册成功” |
| 未知错误或新增枚举 | 状态待确认 / 操作未完成，并可查看详情 | 原值保留，不静默丢弃 |

采用共享语义映射函数，按字段/上下文映射，禁止对整段 HTML 或日志做字符串全局替换；例如不能把某个键名中包含的 `created` 替换掉。

## 5. 账号功能与字段

### 5.1 列表

保留序号（跨页连续）、邮箱、邮箱服务、设备 ID、流程 ID、中文账号状态、VM 分配、探测 IP/国家、创建时间和详情。设备/流程 ID 可复制并参与搜索；长值换行或省略显示，但复制完整值。

状态优先复用后端 `activation_state/activation_label`，完整状态映射覆盖 `account_state.py` 中所有分支；开户结果、保存、准入和 VM 仍保留独立维度，详情可检查。主列表不把每个维度都叠为标签，也不重写后端 E8 判定顺序。一次查询失败时不能保留上次绿色状态却不说明已过期。

探测 IP 标题明确标为“探测 IP”；详细来源移到悬浮说明/详情。有效 IP 才展示，缺失显示简短“—”，不假冒 Muse 实际出口，不显示整段“Windows 代理探测 / Muse 真实出口未确认”。

搜索、状态筛选、时间排序和分页继续使用真实后端参数，筛选变化回到第 1 页。默认页面保留当前 20 条约定，同一筛选下允许跨页选择并显示总选择数；搜索/状态/排序/子页签变化时清空选择。表头全选只选择当前页，不能默认为全库。执行前冻结选中的账号 ID，刷新期间不能改变本次范围。

搜索当前后端覆盖邮箱、device_id、waterfall_id，不包括本地账号 ID；搜索框不得额外承诺“账号 ID 搜索”。状态筛选当前只实现 `age`、`waitlist` 及空值；“VM 已分配”“状态未知”等预览选项必须先补后端过滤契约及统计/导出一致性测试才能上线，否则不显示。

### 5.2 详情

- 账号概况：开户/保存、当前业务状态、已记录姓名生日、条款和待办；不得像示例一样对所有账号写死 Preview / Example / 1990-01-01。
- 设备与注册信息：device_id、waterfall_id、Abra/FRL/服务端账号 ID、runtime_binding 中实际有的节点与 App 版本；本地账号/任务/尝试/日志编号进入折叠排查信息。
- VM 信息：读取实际存在的 vm_id、vm_name、vm_type、expires_at、vm_count、vm_captured_at；兼容嵌套 `vm` 与顶层旧字段。冲突需留痕，不能无条件用任意一份覆盖。UTC 时间统一显示 UTC+8，避免秒/毫秒误读。令牌只显示“已保存/未取得”标记，不显示值。分配、唤醒、连接、聊天可用性分别判断；“激活条件已满足”不能等价成聊天可用。
- 查询记录：展示最近查询时间、端点结果、耗时、认证/限流/连接/格式错误。历史有效快照仅在本次失败且有参考价值时展示，明确“历史记录”和原时间。动作记录、凭据刷新、修复结果仅有值时展示。
- 人工接管：保留原控制组件的 token 持久化、在途等待、手工完成确认、交还复查和异常恢复；不能把 HTML 的点击即接管当作真实行为。

### 5.3 邀请信息

已确认公开字段为 `activation_snapshot.invite_code_entry_available`，判定状态含 `REQUEST_INVITE_CODE`。可展示“邀请码入口开放/未开放”和“需要邀请码”；字段缺失则不展示邀请卡片，不能写成“无邀请资格”。

未确认本系统已具备：具体邀请码、剩余邀请次数、邀请记录、兑换状态的完整采集。历史工具里有相关操作不代表产品接口已接通。P73 不新增生成/兑换邀请的远端写操作；未来明确接口和数据来源后再接入。

### 5.4 查询、补存、修复与导出

- 刷新列表是读取保存记录；刷新真实状态仅查询勾选账号，最多 200 个，继续保留逐个进度、耗时、结果分类和停止后续查询。停止不承诺撤销已发出的查询。
- 待补存独立保留；补存原账号不发验证码、不重新注册。成功后刷新列表和详情，失败显示实际原因。
- 凭据修复保留预演和单账号确认，仅在后端允许 `refresh_token` 且预检通过时执行；不能与只读刷新混用，也不能据此称年龄/候补已解除。
- 导出支持已选账号与当前查询范围，明确无选择时的导出范围，避免误导为仅当前页；采用后端公开投影与脱敏策略。账号导出、任务记录 JSON、批次 CSV 不混为一种导出。凭据导出如有既定授权入口维持独立，不塞入普通展示。

## 6. 注册配置统一与全部参数处置

### 6.1 单次与批量共同字段

姓名、姓、出生日期、创建授权、条款确认、邮箱服务、邮箱模式、指定邮箱、接码方式、公共代理、模块地址有且只有一个当前来源。生日需为早于今天的真实有效日期，展示计算年龄供核对，不自动替换生日。

邮箱模式：自动分配自动收码、指定邮箱自动收码、指定邮箱手工验证码。指定邮箱必须校验；指定邮箱自动收码要求所选服务真正能访问该邮箱，不保证随便填地址都可收码。批次当前只支持自动收码。

公共邮箱选择复用现有服务注册表和配置，不硬编码 Reader/YYDS 两个选项；保留邮箱导入来源与 Outlook 后端等已有选择。Reader 使用公共配置，不在 Muse 表单复制 API 密钥或 OAuth 库存。其他服务已存在的域名等覆盖需求放高级配置，由现有服务组件提供；禁止丢失现有实际生效的字段。混合邮箱策略只有公共服务已有能力才开放，本次不新增混合调度引擎。

### 6.2 两种请求适配器

单次调用 `POST /api/tasks/register`，保留 platform=muse、executor_type、email、count=1、concurrency=1、register_retry_times=0、register_delay_seconds、proxy、extra。核对当前 modal 的 `museRegisterRequest` 与旧注册页 `registerExtra` 差异，将生效的邮箱/导入来源/代理字段统一透传。

批次调用 `POST /api/muse/batches`，提交 `{params, autostart}`，由既有 runner 创建单次任务。**批次当前没有与单次一致的邮箱选择透传，需补齐参数校验、保存、快照及传入公共邮箱入口**，不能只新增一个前端下拉框。请求里只发当前服务所需字段；不把所有提供商的密钥都打包给 Muse。

统一表单不代表单次与批次请求结构相同。前后端建立明确字段映射，模式切换保留用户输入，固定参数只读。验收必须检查实际 payload 和下游采用值。

### 6.3 批次参数规则

附录 A 列出全部 schema 字段、范围和消费位置。保留预设应用与逐项覆盖。预设是参数组合，不表示“高成功率”。目标交付数沿用当前判定，不能改成总尝试次数、成功开户数或聊天可用数。

地区：发码默认省略 region，只有显式开启且有地区提示才发送；最终开户默认省略 region。不得沿用旧弹窗“依据出口自动确定注册地区”的不准确承诺。

`transport=tigon` 对应当前模块执行选择，不单凭名称宣称已观测最终 Tigon/TLS。`attest_mode`、`attest_provider_url` 只是现有配置，不代表官方证明；官方证明未接入不因展示开关而改变。地址别名必须与模块地址一致。

“注册后自动激活”改成“开户后继续处理已支持步骤”，解释依赖后台已实现动作；不承诺 VM 唤醒/连接。“设置助手名字”保留实际 first_name/last_name 形状。冷却等无有效自动消费的兼容项只记录、不制造生效提示。

默认参数中 schema 外字段逐个分为：仍有消费、仅兼容、当前拒绝、待核对；不删除保存记录，不擅自开启 `require_open_window` 等隐藏门控。

## 7. 注册任务、输入与批次全功能

| 功能 | 页面要求 | 数据/约束 |
| --- | --- | --- |
| 单次/子任务列表 | 邮箱、中文进度、开户结果、保存情况、时间、来源、查看 | 内部 id 仍作 React key 与请求参数，不必展示给用户 |
| 任务关联 | 批次来源用“批次 207 · 第 1 次注册” | 只用 execution_origin 显式元数据，不按时间或邮箱猜测 |
| 验证码 | 说明收件邮箱，输入并提交，显示等待/过期/失败 | attempt_id、request_id、kind、value 必须匹配；清除旧验证码，不记录明文 |
| 条款 | 展示具体版本、内容与逐项选择；允许拒绝 | 保留 mandatory 校验、版本/摘要关联、confirmation_id 语义；没有内容不能直接确认 |
| 日志 | 实时日志、复制日志、断线提示与重连 | 使用 since 游标续读，卸载取消流、任务切换不串日志；日志按现有脱敏规则处理 |
| 跳过当前 | 仅支持的活动任务可用，提示已发送跳过请求 | 保留 `/skip-current`，不冒充远端已经撤销开户 |
| 停止单次 | “停止请求已发送”到实际结束分开 | 运行状态/控制字段驱动，不点击即写完成 |
| 任务导出 | 导出当前筛选记录，范围清楚 | 结果和日志不泄露凭据 |
| 批次列表 | 状态、交付/目标、提交/完成、待处理/失败/剩余、间隔、明细、停止、CSV | 现有计数语义不改，不增加胜率统计 |
| 批次详情 | 参数快照、last_error、关联子任务、阶段统计与覆盖 | 多阶段可重叠，不相加当总数；无关联即明确未覆盖 |
| 批次续跑 | 后端具备 resume；前端补条件化入口 | 需后端真实判断可恢复状态；未知提交不重放，不因按钮存在就保证恢复 |
| 关联账号 | 开户保存后进入账号库，任务仍保留 | 不把保存失败当开户失败；待补存可返回处理 |

## 8. 前后端接口清单

以下路径省略统一 `/api` 前缀；`apiFetch('/muse/...')` 自行加前缀，禁止调用方重复添加 `/api/api`。不新增一套 Muse 注册引擎。

| 用途 | 接口 |
| --- | --- |
| 账号列表/统计/详情 | GET `/accounts?platform=muse`、`/accounts/stats?platform=muse`、`/accounts/{id}?platform=muse` |
| 账号导出 | POST `/accounts/export-text` |
| 只读真实刷新 | POST `/muse/accounts/refresh`，`{account_ids}` |
| 能力 | GET `/muse/status`，折叠展示；代码声明不当作设备健康 |
| 待补存 | GET `/muse/attempts?recoverable=true`、POST `/muse/attempts/{id}/recover` |
| 凭据修复 | POST `/muse/accounts/{id}/repair`，先 dry_run，再明确 confirmed_account_id 与 actions |
| 人工控制 | GET/POST `/muse/accounts/{id}/control`，保留原控制令牌与完成确认 |
| 注册/列表/任务快照 | POST `/tasks/register`，GET `/tasks?platform=muse`、`/tasks/{id}` |
| 输入 | GET `/muse/tasks/{id}`、POST `/muse/tasks/{id}/input` |
| 日志/任务控制 | GET `/tasks/{id}/logs/stream?since=...`，POST `/tasks/{id}/skip-current`、`/tasks/{id}/stop` |
| 批次配置/创建 | GET `/muse/batches/schema`，POST `/muse/batches` |
| 批次列表/详情 | GET `/muse/batches`、`/muse/batches/{id}` |
| 批次停止/续跑/导出 | POST `/muse/batches/{id}/stop`、POST `/muse/batches/{id}/resume`、GET `/muse/batches/{id}/csv` |
| 公共服务 | 复用当前 config、邮箱导入及服务选项接口；字段和路由从现有组件核对，不在本方案虚构新接口 |

## 9. 实施文件与架构边界

建议在 `frontend/src/features/muse/` 按页面职责组织：账号表、详情、任务表、批次表、统一注册表单、字段映射与中文标签。具体文件数以复用为准，不为了分层制造大量空模块。

`MuseAccounts.tsx` 负责路由/页签协调；`MuseResultPanel` 转为分组和按需详情；`MuseProtocolFields`、`MuseTermsConsent`、`MuseNodeControlPanel` 保留有效逻辑。公共 `TaskLogPanel`、`RegisterTaskPage` 若需改动必须按 Muse 分支接入，不改变 GPT/其他平台语义。

后端仅为统一配置透传、公开字段类型对应、表单参数边界校验及必要展示元数据做局部修改，不变更注册协议契约、后台策略、身份轮换、设备证明、VM 唤醒实现，不执行历史归属/加密迁移。普通状态查询、页面刷新不得派发远端账号变更；已有读取过程中的本地孤儿任务协调不等于远端账号写操作。

类型必须以 `public_schema.py` 和实际接口为依据，补齐 VM 和诊断字段，不在 UI 随便 `as any` 或直接渲染未知对象。兼容旧记录缺值，不为排版填造 ID、姓名、生日、IP 或 VM。

## 10. 验收场景

1. 空库、正常账号、年龄核验、候补、凭据失效、地区限制、未知状态均能正确显示；所有现有状态码有覆盖。
2. 账号列表不出现本地编号、任务/尝试编号、`[object Object]`、英文业务码、空错误卡；设备和流程 ID 可完整复制搜索。
3. 查询 13 个账号可见逐个进度；401/403/429/超时分开；停止后续查询不误称已撤销当前查询；失败不覆盖历史有效快照。
4. 分页序号、筛选排序、选择和导出范围与实际记录一致；返回详情再回列表不重置用户筛选。
5. 三种邮箱模式及公共服务切换；指定地址、Reader、导入邮箱的实际下游配置采用正确。单次和批次分别断言 payload、服务分配和快照。
6. 单次/批次切换不出现两份矛盾表单；姓名、生日、日期边界、条款授权、数值范围、固定并发/重试通过真实校验。
7. 过期验证码、重复提交、任务切换、条款拒绝、必选条款未勾选、版本改变、日志断线/重连均有明确结果，不能重放旧提交。
8. 停止、跳过、补存、修复预演/确认、人工接管/交还、批次 CSV 和续跑按各自接口工作；不支持动作禁用且说明原因。
9. 有 VM 详细信息时显示实际名称/类型/到期时间；只有分配记录不能展示为已连接；邀请字段缺失不显示为有或无邀请资格。
10. 1920、1366、768、390 宽度检查：页面本身不横向溢出；表格允许区域内滚动；ID/长邮箱、弹窗/抽屉可阅读，键盘可关闭并恢复焦点。
11. GPT 页面及公共邮箱/代理入口做针对性回归，保证没有导航或字段污染。
12. 通过后再部署前端及必要后端，核对实际资源 hash、接口版本与真实入口；有回退材料。只有前端 build 成功不能记部署通过。

测试优先本地固定样例/隔离 API，必要时临时数据库；不为 UI 回归批量注册、自动兑邀请码或改已有账号。生产写操作的验收须沿用明确授权范围，不借测试扩大动作。

## 11. 本轮不做

不修改全站左侧栏，不修改 GPT 业务，不做“每小时 5 个号”等配额推断，不新增胜率/日产能图表；不为配色隐藏失败；不伪造设备身份、官方证明、IP 出口、邀请额度和 VM 可用状态。P72 暂缓的历史账号归属/绑定迁移及历史加密迁移仍暂缓。

## 12. 权威执行与验收清单

状态只用“通过、失败、未执行、受阻”。本次通过的是核对与方案，不是生产功能验收。后续逐条更新证据，不另外维护完成率。

| 编号 | 事项 | 状态 | 验收依据 / 后续证据 |
| --- | --- | --- | --- |
| P73-01 | 核对原页面、功能入口和后端接口 | 通过 | 第 2、7、8 节 |
| P73-02 | 按源码建立公开字段与参数覆盖附录 | 通过 | 附录 A/B/C/D，机器枚举后人工归类 |
| P73-03 | 确认 A 版与中文/空值展示规则 | 通过 | 用户选定 A；第 4、5 节 |
| P73-04 | 保留原菜单，统一 Muse 内页，移除重复表单，旧路由只跳转 | 未执行 | §14.1；只有一个创建入口/表单/抽屉，浏览器前进后退正确 |
| P73-05 | 账号表、筛选、排序、分页、选择、ID 复制 | 未执行 | 第 10 节 1/2/4 |
| P73-06 | 详情分组、空值规则、错误与中文映射 | 未执行 | 不出现空错误和原始对象；未知值不丢失 |
| P73-07 | VM 详情、邀请状态及缺值兼容 | 未执行 | 只展示实际来源字段，不增加邀请写操作 |
| P73-08 | 单次/批次统一表单与两种请求适配 | 未执行 | 实际 payload 与保存快照；§15 的四个开关，模式切换不串值 |
| P73-09 | 公共邮箱、Reader、导入源及代理透传和来源展示 | 未执行 | §14.2/14.3；补批次透传、公开邮箱字段错位，固定地址能力受限 |
| P73-10 | 全部参数、预设、历史 defaults 分类与前后端范围校验 | 未执行 | §14.4/15、附录 A/C；补软件证明/原文采集的批次缺口，越界不静默改值 |
| P73-11 | 注册任务列表、中文来源、记录导出 | 未执行 | 不泄露内部编号到主账号列表 |
| P73-12 | 验证码与完整条款交互 | 未执行 | 当前请求关联、拒绝、过期、重复提交 |
| P73-13 | 日志复制/续读、跳过与停止 | 未执行 | §16：SSE 补 incomplete、明确标记优先；原控制功能保留 |
| P73-14 | 批次统计、覆盖、明细、停止、条件化续跑、CSV | 未执行 | §16：仅 VM 分配计成功，补齐批次契约及恢复一致性；未知提交不重放 |
| P73-15 | 真实刷新进度、失败、历史快照、停止后续查询 | 未执行 | 选中账号流程与接口结果 |
| P73-16 | 待补存、凭据修复、人工控制 | 未执行 | 原确认与控制令牌逻辑保留 |
| P73-17 | 类型与后端投影对应、脱敏、鉴权与导出范围 | 未执行 | §14.2/14.5/14.6/15；软件证明级别据实显示，原文采集禁止直接明文开放 |
| P73-18 | 隔离测试及 GPT/公共组件回归 | 未执行 | 第 10 节，受影响路径 |
| P73-19 | 统一 UI/UX、响应式、键盘、长字段和真实入口验收 | 未执行 | §14.7/14.8；主题与组件一套标准，四档宽度及交互记录 |
| P73-20 | 审核最终 diff、构建、部署、加载版本和回退 | 未执行 | 明确实际发布文件与资源版本 |

## 13. 附录生成口径

以下附录由本轮读取的 `batch.py` 字面量与 `public_schema.py` 公开投影枚举生成，保留路径以便逐项核对；它是开发清单，不是要全部渲染到产品页面。后续接口增加字段时应更新对应条目，不能认为公开白名单中的字段必然对每个账号有值。


## 14. v1.1 复核修订：单一界面、契约与 UI/UX 基线

本节将原稿中未落定的实现选择改为可验收约定。是方案修订，不表示已修复正式代码。第 12 节仍是唯一执行清单。

### 14.1 一套界面及旧入口退役

| 现有对象 | 更新后唯一职责 | 必须移除的重复内容 |
| --- | --- | --- |
| `/accounts/muse` | 工作台页面；账号管理、注册任务两个页签，右上唯一“新建注册”按钮 | 原 `registerOpen` 弹窗及该弹窗单独维护的 MuseProfile/form/提交逻辑 |
| `/accounts/muse?view=tasks` | 同一工作台的任务页签 | 单独仿制的第二个 Muse 任务页面 |
| `/register?platform=muse` | `replace` 到工作台并打开同一新建抽屉；完成打开后清除一次性参数 | 旧 Muse 单次注册表单、上方旧批次表单、下方“基本配置” |
| `MuseBatchPanel` | 拆出可复用参数展示和批次列表，分别由统一抽屉和任务页承载 | 在工作台外再保留整块可创建任务的旧面板 |
| `RegisterTaskPage` | 保留非 Muse 平台流程；Muse 只走路由重定向 | 对 Muse 新旧两种注册 UI 并行渲染 |
| `MuseResultPanel` | 同一详情数据与展示组件，账号详情和任务结果按需要复用 | 旧长表和新详情同时出现、相同字段重复铺设 |

“新建注册”不是第三个导航页签，不新增“高级注册”“旧版注册”“基本配置”第二入口。账号详情抽屉打开新建抽屉时先关闭原详情；同一时刻最多一个业务抽屉。条款/验证码在任务处理区域展示，不用层层叠加弹窗。

抽屉关闭前有未提交修改则询问是否放弃；提交中禁止重复提交。一般草稿仅在当前工作台内存保留，不把验证码、条款确认、密钥存入草稿；模式切换可以保留姓名等共享值，但提交必须仅采用当前模式字段。工作台刷新后读取真实任务，不自动重放创建。

页面筛选放 URL 或明确的页面状态容器；两个页签各保留筛选，后退不重置到另一组筛选。旧路径的跳转不得因 effect 重跑再次打开抽屉，不能改变 GPT 路由或原菜单选中逻辑。

### 14.2 规范字段与请求映射（实施不得另起别名）

`mailbox_mode` 是前端控制状态，不是已存在的后端 request 字段。单次固定自动收码为 `email + extra.muse_otp_mode='auto'`，手动为 `email + 'manual'`；自动分配时 `email=null`。批次不发送手动验证码和指定单个邮箱，以免循环复用同一地址。UI 不再同时提供互相矛盾的“邮箱方式”和“接码方式”两组独立开关。

| 前端含义 | 单次 `/tasks/register` | 批次 `/muse/batches` | 返回/详情依据 |
| --- | --- | --- | --- |
| 平台/执行器 | `platform='muse'`, `executor_type='protocol'` | runner 构造同值 | `task.platform`、`result.execution_mode` |
| 邮箱地址 | `email` 或 null | 当前不提供指定地址 | `account.email` / `result.email` |
| 邮箱提供商 | `extra.mail_provider` | **需新增** `params.mail_provider` → `_task_payload.extra.mail_provider` | 公共 `extra_json.mailbox_provider`（见下文） |
| 邮箱导入源 | `extra.mail_import_source` | **需新增** `params.mail_import_source` → 同名 extra | 原公共邮箱适配器消费，不猜 provider |
| 服务配置覆盖 | 仅所选服务非敏感的既有字段 | **需新增**白名单 `params.mail_config_overrides` → 展平至对应 extra | 配置引用/版本与实际服务名，不公开密钥 |
| 注册资料 | `extra.muse_first_name/muse_last_name/muse_birthdate` | `params` 中同名 → extra 同名 | `muse_profile`；旧同名顶层资料仅兼容 |
| 创建授权 | `extra.muse_accept_terms=true` | 创建批次必须明确授权，runner 当前写 true；与自动条款选项分开 | `terms_confirmation` 和实际条款交互 |
| 验证码 | `extra.muse_otp_mode='auto'/'manual'` | `params.otp_mode='auto'` → extra.muse_otp_mode | `pending.kind` / `meta.muse_pending` |
| 模块地址 | `extra.muse_module_url` | `params.muse_module_url` → extra 同名 | `runtime_binding`；冻结端点，展示不得用最新全局值覆盖 |
| 代理覆盖 | 顶层 `proxy` | `params.proxy` → 单次顶层 proxy | `registration_exit` 等实际观测；不回写成 App 已覆盖 |
| 地区提示 | `extra.muse_send_region/muse_region` | params 同名 → extra | `send_otp_region`、`region_sources` |
| 后续处理 | `extra.muse_auto_terms/muse_activate/muse_set_assistant_name` | `params.auto_terms/activate/set_assistant_name` → 带 muse_ 前缀的 extra | 动作记录与重查结果，不根据开关推导已完成 |
| 单次固定值 | `count=1,concurrency=1,register_retry_times=0` | runner 每单同值；批次 count 是交付目标 | 任务计数与批次计数不可互换 |

新增邮箱字段须在创建时校验、保存并在每个子任务中采用；服务默认提供商在创建批次时解析一次，不能到下一单才意外切换为新的全局 provider。服务密钥由既有公共配置机制取得，不塞进批次 params、公开结果或日志。Reader 继续复用公共配置冻结与 revision 机制。`mail_config_overrides` 是本方案新增对象，尚非现有接口能力；仅允许所选 provider 的合法非敏感覆盖，未知键/其他 provider 键应明确拒绝。

**确认的邮箱显示错位：** 当前 `api/tasks.py` 保存 `account.extra.mail_provider`，`MuseAccounts.tsx` 读取它；但 `public_schema.EXTRA` 只允许 `mailbox_provider`、`mail_service_*` 等，`api/accounts._public_account` 投影会删除 `mail_provider`。不能认为前端下拉框改完就能正确显示来源。

统一方向：公共返回规范 provider 使用已有白名单键 `mailbox_provider`。在 `_public_account` 的临时返回副本中，将旧 `mail_provider` 兼容映射到缺失的 `mailbox_provider` 后投影；不修改历史 ORM 数据。前端只在同一读取适配器中处理兼容，展示名优先真实 `mail_service_name`，其次通过规范 provider 标签表显示（如 Reader）。两者都没有时显示“—”，绝不使用当前全局配置冒充历史账号邮箱来源。无需为 P73 执行历史数据迁移。

### 14.3 返回数据、缺值与优先级

| 数据 | 规范读取/适配 | 防漂移要求 |
| --- | --- | --- |
| 账号结果 | `account.extra_json` 解析后 `.muse_result` | 解析失败不崩溃；不能直接渲染对象 |
| 任务结果 | 初始/流式 `task.meta.muse_attempts/muse_pending`；独立结果接口 `{attempts,pending}` | 一个入口适配为相同结构，不能把 attempts 当 muse_attempts 直接读 |
| 当前账号状态 | 有效诊断结果中的状态，当前以 `result.access.activation_state/activation_label` 为主 | 顶层同名字段仅作旧记录回退；冲突保留来源，前端不重算 E8 |
| 查询新鲜度 | `diagnostics.last_check` 与端点 outcome、历史 stale 标记 | 无新证据不显示为“刚刷新成功”；保留历史业务状态与本次查询失败的区别 |
| VM 资料 | 同次记录的嵌套 vm 与顶层兼容字段，先比较各自来源/时间 | 无法确定先后时折叠提示冲突，不能拼成一个假的“最新 VM” |
| 日期 | 任务 `created_at` 明确 epoch 秒；账号/attempt 按 UTC ISO；生日是纯日期 | 复用 `formatMuseTimestamp`；其他 VM 时间先按真实类型规范化，不凭位数随意猜格式 |
| 用户标识/上下文 | 只读公开投影保留的字段 | `lib/muse.ts` 含 `client_context.user_agent`，当前白名单不返回该值；不承诺能展示完整 UA，不为补页面绕开白名单 |
| 系统能力 | `capabilities.source='code_configuration'`，版本符合当前 schema 才识别 | `device_checked=false` 不显示为“设备离线”；native_tigon=null 不显示为 false 或已接入 |

普通缺值“隐藏”只作用于展示 view model，不对原响应/状态输入做递归过滤，不删除存储字段。固定表格列缺值用“—”，详情可整行隐藏；业务明确 unknown 显示“未确认”。

### 14.4 表单校验需前后端一致

确认当前 `_merge_params` 存在 schema 与实际校验不一致：count/interval/timeout 只强制下限，没有对应 schema 上限；start_delay 和兼容冷却值没有完整上下限；部分非法数值回退默认而非提示。原稿“保留现有校验”不足以保证正确。

本次允许的后端小范围修正：新建/更新请求统一使用 schema 所列上下限与类型校验，非法值返回字段级 400，不静默改值；固定并发 1、任务内重试 0 保持。读取/展示历史批次不改写历史 params，旧参数不合法时续跑明确拒绝并指出字段，不偷偷改值继续派发。隐藏兼容字段未纳入可编辑 schema 的，不靠前端新增开关启用。

指定邮箱自动收码能力使用 `core.base_mailbox.mailbox_provider_supports_fixed_address` 的真实声明，后端为最终判定；Reader 并不因能自动领邮箱就必然支持指定已有地址。UI 没有可用能力信息时允许用户选择但保留清晰错误提示，不硬编码一份与后端不同的支持列表。

创建授权、当前版本条款同意、`auto_terms` 是不同环节；不能勾一次“创建授权”就视为已接受服务端所有未来条款。

### 14.5 鉴权、下载与提交关联

- 面板登录失效：仅在 401 且响应带 `X-Panel-Auth-Required` 时沿用 `apiFetch` 清登录态/跳登录页。Muse 上游 401 是账号查询失败，不能把整个面板踢出。
- CSV 当前 `<a href>` 不能携带 localStorage 中的 Bearer token。统一通过受鉴权 fetch 获取 Blob，并复用响应/401 处理，不能把 token 拼进下载 URL。JSON 与 CSV 分开处理，不用只支持 JSON 的 apiFetch 直接解析 CSV。
- 日志流使用相同 Bearer 头、取消与 since 续读；日志断线不把任务改为失败，不创建第二个任务。
- 输入 POST body 仅按当前 `TaskInput`：`attempt_id/kind/value/request_id`。条款 `confirmation_id/version/digest/accepted_items` 按原 `MuseTermsConsent` 编码进 value，不擅自新增顶层 request 字段。旧文本条款的接受仍按原版本字符串契约；拒绝/逐项条款仍用原 JSON 字符串。无有效当前请求时先重新读取，不编造 request_id。
- 续跑可见条件不能只看 stopped/failed；需后端检查关联任务已终止、无 unknown 提交、参数/节点可用及计数。现有 GET 没有 ready 标记，新增只读 `resume_eligibility:{allowed,reason}` 元数据或明确复用同一后端预检后才开放按钮。resume POST 仍在锁内重检，不允许前端认为预检通过就跳过服务器判断。此新增字段要有类型和公开投影，只服务批次操作，不扩成新的修复引擎。
- 批次 runner 当前通过本机 HTTP 派发单次任务；面板开启鉴权时需验证原有内部派发路径实际可用。不能把批次落库成功当作首个子任务已创建。若发现现有鉴权/内部派发缺陷，列为 P73-14 发布前失败项并定位既有公共派发机制，不向前端暴露服务凭据或另建注册引擎。

### 14.6 导出与副作用边界

账号导出有选中 ID 就只导选中，否则导当前后端筛选的全部，按钮旁明确范围；查询/统计/导出复用同一筛选对象。任务导出沿用当前筛选列表；批次 CSV 使用对应批次 ID，日志复制只复制已经脱敏的可见日志。

`api/accounts._public_account` 当前仅对 extra_json 做公开投影，通用顶层仍可能含 token/password。不能因 extra_json 已脱敏就认为整份账号响应已安全。Muse 展示 DTO/普通工作台导出需排除顶层 token/password/cashier_url 等无关或敏感字段；不得修改 GPT 响应契约，也不修改历史库。保存凭据及既定凭据导出保持各自已有授权，不复制到页面草稿或普通 JSON 导出。

普通路由进入、列表/统计轮询、能力读取、打开详情都不得触发创建、修复、接管、续跑等 POST；恢复打开的抽屉只读取，不重放动作。

### 14.7 统一 UI/UX 标准

正式 UI 用当前 React + Ant Design、`frontend/src/theme.ts` 和现有 CSS 变量，**不复制 HTML 自带的另一套颜色、按钮、输入框和表格实现**。A 版用于布局与信息取舍，主题以主程序为准，明/暗主题都支持。禁止另建 Muse 私有主题使颜色/圆角/控件尺寸漂移。

| 项目 | 统一标准 |
| --- | --- |
| 页面框架 | 原 sidebar 宽度/布局不动；Content 沿用原 24px padding；Muse 内容宽度 100%、min-width:0，不复制 GPT 的 800px 上限 |
| 页面层次 | 1 个页面标题、2 个导航页签、1 个主操作；子页签只用于账号列表/待补存及单次/批次，不增加第三层导航 |
| 字号与间距 | 标题使用统一 Typography；正文沿用 AntD 14px，辅助/ID 12px；8px 为间距基数，组内 8/16px，区域间 24px，不用预览中 10px 字号挤字段 |
| 颜色/圆角 | 复用 theme token（borderRadius=10）及 --bg-container/--text/--accent 等变量；成功/警告/失败使用同一语义色，状态同时有文字，不只靠颜色 |
| 账号表 | AntD Table，size=middle；字段顺序固定为序号、邮箱、邮箱服务、设备/流程、账号状态、VM分配、探测IP、创建时间、操作；缺值“—”；长 ID 完整复制 |
| 表单 | 同一 Form，常用字段两列、窄屏单列；共享字段一种控件和一套校验；高级设置为分组 Collapse，不另套旧版表单 |
| 控件 | Button/Input/Select 使用主题默认尺寸，不混用浏览器原生控件和仿制按钮；危险/普通/主操作职责固定，每个操作区最多一个 primary |
| 详情抽屉 | 使用同一 Drawer 宿主；桌面宽度 min(960px, 视口宽减32px)，移动端满宽；内部三个固定页签，不嵌套第二个抽屉；底部操作保持可达 |
| 加载/空/错误 | 初次 Skeleton/Spin；重载保留内容并显示 loading；空库与无搜索结果不同文案；错误提示具体动作，不整页堆技术参数 |
| 提交反馈 | 点击按钮立即显示处理中/禁重复；成功定位任务；失败保留输入和字段错误；已提交但响应丢失时提示结果待确认，不自动重试创建 |
| 焦点/键盘 | 有 aria-label、可键盘操作、错误与输入关联；抽屉关闭恢复触发焦点；验证码自动填充不能跨 request 沿用；移动端点击区域至少44px |
| 响应式 | 1920/1366/768/390 验收；小屏只在表格容器内横向滚动，页面不横溢；说明与按钮换行，不能遮住提交或详情操作 |
| 刷新 | 只有活动任务保持必要轮询/SSE；切页停止未使用监听，旧响应不能覆盖新任务/新筛选；延用 generation/cancel 防竞态逻辑 |

### 14.8 防漂移验收与本轮审计结果

后续 P73-04/08 验收必须同时提供组件引用检查和实际浏览器证据：只有一份新建表单、旧 Muse Modal 已移除、旧 `/register` 只有跳转、没有第二个基本配置、没有“旧版/兼容版”可见入口。复用组件可以多处调用展示，但创建状态与请求适配器只有一份。

字段契约样例至少覆盖：新账号/历史缺值、邮箱旧字段兼容、任务两种返回形状、VM 旧/新字段冲突、邀请字段 true/false/缺失、retos={}、false/0、未知状态、过期验证码、条款两种编码、面板401/上游401、受鉴权 CSV、批次上下限/未知提交/续跑竞态。UI截图与契约测试使用同一套固定样例，不能让设计图和接口测试各编一套状态。

本轮确认并修订了：导航/抽屉歧义、旧入口共存风险、搜索和筛选超出现有后端、邮箱来源公开字段错位、参数边界校验缺口、401语义、CSV鉴权、输入条款编码、任务结果形状、续跑预检缺失、顶层敏感字段遗漏、主题/UI/UX基线缺失。均已归入第12节既有条目；正式代码状态仍未执行。

## 15. v1.2 新增开关与 A 版预览同步

本节基于本轮现有源码，区别于 §2 的早先快照。`api/tasks.py` 已解析 `muse_attest_software`、`muse_debug_raw_capture`；引擎将它们传给协议客户端；当前批次 schema/defaults 与 `_task_payload` 尚未透传这两个参数。它们是新增配置缺口，不是原 21 项 schema 中早已有前端入口。

### 15.1 逐项结论与默认值

| 设置的中文名称 | 当前代码/单次默认 | 用户界面位置与默认 | 结果边界 |
| --- | --- | --- | --- |
| 开户后继续处理 | API 缺省 `muse_activate=true`；引擎直接调用缺省 false，以公共 API 行为为准 | 注册确认区直接显示，默认开启 | 执行已实现后续步骤；不保证准入、VM分配或连接，不写“不开永远不能有VM” |
| 软件证明（实验） | 注册引擎缺省 `muse_attest_software=true`；底层客户端独立构造缺省 false | 注册表单默认开启，以注册引擎为准 | 不是官方硬件/平台证明；只影响证明分支，服务端仍可拒绝；不作为推荐必开项 |
| 注册排障采集 | `muse_debug_raw_capture=false` | 高级排障区默认关闭；当前预览禁用，待本节保护落地才开放 | 不影响注册资格；原始响应可能含敏感凭据，不能放普通日志或下载 |
| 发送地区提示 | API 缺省 `muse_send_region=false` | 高级设置默认关闭，开启才显示地区输入 | 仅发码提示，最终开户省略 region；不自动根据探测IP填地区，不保证地区检查通过 |

资料仍由用户明确填写。创建授权、当前条款同意、自动条款和开户后继续处理分开记录。设置文案不直接暴露 Python 参数名，技术名称仅帮助提示/契约文档保留。

### 15.2 字段透传与结果

- 单次：上述开关明确写入 `extra.muse_activate/muse_attest_software/muse_debug_raw_capture/muse_send_region`，地区另写 `extra.muse_region`。提交布尔值而非字符串 `"1"`；不能依赖表单隐藏了值就自动采用后端正确默认。
- 批次：现有 `activate` → `extra.muse_activate`；现有 `muse_send_region/muse_region` 同名透传。新增 `params.muse_attest_software`、`params.muse_debug_raw_capture` 两个布尔 schema/defaults，进入严格校验与参数快照；`_task_payload` 传至同名 extra。新增后 schema 是23项，不继续硬写“21项已全覆盖”。本轮仍未实施后端修改。
- `attest_mode` 与 `muse_attest_software` 不是一回事；local/module 是现有生成路径，开关是是否允许尝试。默认不 force、不自动伪装为官方证明；本方案不新增证明生成器或改变现有证明实现。
- 当前 `public_schema.RESULT` 已增加 `attestation_level`，引擎在取得级别时保存。详情排查信息可展示 `software` 为“软件生成”、`module` 为“模块生成（级别未确认）”；后者不能翻译成硬件证明或官方认证。缺值不展示；配置开启不能推导成实际已生成。
- 设置快照与结果事实分开。首次发码、验证码、条款、开户、后查均不能因原文采集开关而放宽重试/同意/结果未知规则。

### 15.3 原文采集开放前必须修复的具体问题

当前 `_dump_raw` 将请求正文与响应文本直接追加到 `outputs/muse-debug-raw/YYYYMMDD.jsonl`；包含请求中的 OTP、响应中的 token/handle 等敏感值的可能性，按日期混写且时间未标明时区，不能宣称已加密或已脱敏。这是已读代码发现的事实，不是假设。

P73 内只处理这个新开关引入的前向数据：改为复用已有受保护证据存储或脱敏记录，按 task/attempt 关联、UTC明示、状态可核对，不新增公开原文下载接口；不改历史文件、不扩成历史迁移。前端不接受任意输出路径，不把敏感数据放 localStorage、普通导出或控制台。采集失败显示“采集未完成”，不改变已取得的业务结果。

保护未落地时，注册表单只显示禁用的“排障采集”及简短原因，提交 false；不得因 DeepSeek 建议值1就默认开启。保护落地后才允许本任务明确启用，并提示访问权限与存储范围。P73-17未通过前不将此开关发布为可用。

### 15.4 本轮预览与验收要求

A 版只保留账号管理/注册任务两个页签和唯一“新建注册”主按钮，与§14.1一致。抽屉使用一个“运行设置”区域，内分“常用设置、设备与网络、后续处理、实验与排障”四个局部切换组，不是新增业务页面或第二套表单。默认展示常用参数，其余按需查看；技术键名不直接铺设，长说明缩短为帮助提示。固定并行1/重试0集中显示一行。移除重复 activate/代理/OTP展示，字段仍共用同一状态与适配器。没有实际消费的兼容冷却值保留记录而不提供可编辑控件。

分组：常用设置含等待超时及批次启动延迟/年龄核验停止条件；设备与网络含模块地址、公共代理和地区提示；后续处理含继续处理/条款/助手命名；实验与排障含软件证明和受保护采集，历史证明路径放组内折叠技术设置。切换分组不能销毁已填值，单次不展示仅对批次有意义的策略。上方已有目标数/间隔/失败阈值不在组内重复出现。

预览支持模式切换、默认值、地区必填、软件证明限制提示和本地提交快照验证；任何按钮均不请求生产注册接口。原文采集保持禁用，不在HTML保存用户输入的验证码或原文。

新增验收：默认 true/false 四项正确；关闭继续处理真实发送 false；软件证明默认 true，开启不显示“已官方认证”；地区默认省略，开启缺地区阻止创建；batch两新增字段完整透传；条款/资料修改不被开关覆盖；原文采集默认及保护门槛正确；`attestation_level`三种已知/缺值情况不误导。正式验收仍记§12，不把预览本地通过记为生产已实现。

## 附录 A：全部批次表单参数

所有参数的数值范围、选项和默认值由后端 schema 提供；不在前端另写一套默认值。

| key | 中文名称 | 分组 | 类型 / 范围 | 展示与采用要求 |
| --- | --- | --- | --- | --- |
| `count` | 目标交付数 | 批次 | int 1—200 | 批次常用；交付目标，不是尝试数 |
| `concurrency` | 并发数 | 批次 | int 1—1 | 固定值/受限选项；只允许后端支持值 |
| `interval_seconds` | 提交间隔（秒） | 节奏 | int 60—86400 | 高级参数；保持现有校验与消费路径 |
| `timeout_seconds` | 单任务超时（秒） | 节奏 | int 120—3600 | 高级参数；保持现有校验与消费路径 |
| `start_delay_seconds` | 批次启动延迟（秒） | 节奏 | int 0—3600 | 高级参数；保持现有校验与消费路径 |
| `retry_times` | 任务内重试次数 | 节奏 | int 0—0 | 固定值/受限选项；只允许后端支持值 |
| `max_failures` | 连续失败上限 | 节奏 | int 1—100 | 高级参数；保持现有校验与消费路径 |
| `muse_module_url` | 模块地址（留空用全局） | 设备 | str | 高级参数；保持现有校验与消费路径 |
| `stop_on_age_gate` | 命中年龄核验即停 | 策略 | bool | 高级参数；保持现有校验与消费路径 |
| `cooldown_after_gate_seconds` | 命中后冷却（秒） | 策略 | int 0—86400 | 兼容记录；当前不承诺自动冷却重开，不当作有效策略 |
| `proxy` | 代理（留空=用全局） | 网络 | str | 公共代理覆盖；不等于 Android Muse 出口 |
| `transport` | 传输 | 引擎 | enum tigon | 固定值/受限选项；只允许后端支持值 |
| `attest_mode` | Attestation | 引擎 | enum local, module | 兼容技术设置；不等于官方证明；地址一致性检查 |
| `attest_provider_url` | Attestation 服务地址 | 引擎 | str | 兼容技术设置；不等于官方证明；地址一致性检查 |
| `otp_mode` | 验证码方式 | 引擎 | enum auto | 固定值/受限选项；只允许后端支持值 |
| `muse_first_name` | 名 | 资料 | str | 常用资料；单次/批次共享当前值 |
| `muse_last_name` | 姓 | 资料 | str | 常用资料；单次/批次共享当前值 |
| `muse_birthdate` | 出生日期 | 资料 | str | 常用资料；单次/批次共享当前值 |
| `auto_terms` | 自动接受条款 | 资料 | bool | 高级参数；保持现有校验与消费路径 |
| `activate` | 注册后自动激活 | 激活 | bool | 高级；改名“开户后继续处理已支持步骤” |
| `set_assistant_name` | 设置助手名字 | 激活 | bool | 高级参数；保持现有校验与消费路径 |

## 附录 B：公开结果全字段覆盖

以下每条都保留在数据契约中；“隐藏/折叠”只影响展示，不删除判定输入或保存记录。数组父节点与各元素字段分别列出。`retos` 的空对象是存在性信号，不能误过滤。

| 字段路径 | 位置 | 处理要求 |
| --- | --- | --- |
| `abra_user_id` | 账号详情 / 注册身份 | 非主列表；有值可复制 |
| `access` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.activation` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.activation_label` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.activation_state` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.age_methods` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.age_retries_left` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.age_verification` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.chat` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.checked_at` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.context` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.context.account_ref` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.context.client` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.context.country` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.context.egress_ip` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.context.session_ref` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.disclosure_version` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.geo_access` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.hatch_access` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.meta_ai_tos_accepted` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.next_action` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.observed_at` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.pending_reason` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.query_error` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.reason` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.recorded_at` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.repair` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.repair_steps` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.source` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.terminal` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.terms` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.vm` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.waitlist` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access.waitlist_device` | 详情多维状态 | 主列表只选有意义中文状态；判定器不改 |
| `access_observations` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].business_code` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].checked_at` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].connection` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].connection.alpn` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].connection.available` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].connection.diagnostic_failed` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].connection.http_version` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].connection.source` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].connection.tls_version` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].duration_ms` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].evidence_ref` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].evidence_status` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].http_status` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].outcome` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].path` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].query_context` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].response_received_at` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].retry_after` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.activation` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.activation_label` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.activation_state` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.age_methods` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.age_retries_left` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.age_verification` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.chat` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.checked_at` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.context` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.context.account_ref` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.context.client` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.context.country` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.context.egress_ip` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.context.session_ref` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.disclosure_version` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.geo_access` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.hatch_access` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.meta_ai_tos_accepted` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.next_action` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.observed_at` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.pending_reason` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.query_error` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.reason` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.recorded_at` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.repair` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.repair_steps` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.source` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.terminal` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.terms` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.vm` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.waitlist` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].snapshot.waitlist_device` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].time_utc` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].user_agent` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].user_agent.adapter` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].user_agent.available` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].user_agent.matches_configured` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `access_observations[].user_agent.source` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `account_id` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `attestation_level` | 详情折叠排查 | 据实区分软件生成、模块生成，不能当官方认证；缺值隐藏 |
| `action_intents` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `action_intents[].account_id` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `action_intents[].account_sync` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `action_intents[].account_synced_at` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `action_intents[].action` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `action_intents[].credentials_updated` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `action_intents[].dry_run` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `action_intents[].error` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `action_intents[].finished_at` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `action_intents[].http` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `action_intents[].http_status` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `action_intents[].id` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `action_intents[].need_manual` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `action_intents[].note` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `action_intents[].ok` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `action_intents[].operation_id` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `action_intents[].outcome` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `action_intents[].remote_request` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `action_intents[].state` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `action_intents[].status` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `action_intents[].step` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `action_intents[].submitted_at` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `action_intents[].writes` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `activation_label` | 中文业务状态 | 按字段上下文映射，避免重复标签 |
| `activation_snapshot` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `activation_snapshot.age_verification_methods` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `activation_snapshot.ccv_status` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `activation_snapshot.has_cleared_acquisition` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `activation_snapshot.has_completed_hatch_activation` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `activation_snapshot.has_hatch_access` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `activation_snapshot.has_provisioned_vm` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `activation_snapshot.hatch_wearables_linked` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `activation_snapshot.invite_code_entry_available` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `activation_snapshot.is_in_geoblocked_region` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `activation_snapshot.is_nda_required` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `activation_snapshot.is_tos_accepted` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `activation_snapshot.is_vm_type_selection_required` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `activation_snapshot.requires_name` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `activation_snapshot.retos` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `activation_snapshot.type` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `activation_snapshot.waitlist_available` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `activation_snapshot.waitlist_status` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `activation_state` | 中文业务状态 | 按字段上下文映射，避免重复标签 |
| `activation_verdict` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `activation_verdict.actions` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `activation_verdict.blockers` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `activation_verdict.state` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `activation_verdict.usable` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `attempt_id` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `attestation_challenge_source` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `client_context` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `client_context.android_device_signals` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `client_context.attestation_available` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `client_context.attestation_mode` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `client_context.attestation_provenance` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `client_context.identity_injected` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `client_context.installation_scope` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `client_context.native_tigon` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `client_context.proxy_policy` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `client_context.runtime` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `client_context.supported_interactions` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `client_context.transport` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `client_context.user_agent_source` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `created_at` | 列表 / 详情 | 按中文标签显示；ID 可复制 |
| `credentials` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `device_id` | 列表 / 详情 | 按中文标签显示；ID 可复制 |
| `diagnostic_snapshot` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.activation` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.activation_label` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.activation_state` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.age_methods` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.age_retries_left` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.age_verification` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.chat` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.checked_at` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.context` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.context.account_ref` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.context.client` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.context.country` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.context.egress_ip` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.context.session_ref` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.disclosure_version` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.geo_access` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.hatch_access` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.meta_ai_tos_accepted` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.next_action` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.observed_at` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.pending_reason` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.query_error` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.reason` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.recorded_at` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.repair` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.repair_steps` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.source` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.terminal` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.terms` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.vm` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.waitlist` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.access.waitlist_device` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.activation` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.activation.age_verification_methods` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.activation.ccv_status` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.activation.has_cleared_acquisition` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.activation.has_completed_hatch_activation` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.activation.has_hatch_access` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.activation.has_provisioned_vm` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.activation.hatch_wearables_linked` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.activation.invite_code_entry_available` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.activation.is_in_geoblocked_region` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.activation.is_nda_required` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.activation.is_tos_accepted` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.activation.is_vm_type_selection_required` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.activation.requires_name` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.activation.retos` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.activation.type` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.activation.waitlist_available` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.activation.waitlist_status` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.activation_valid` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.age_state` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.endpoint_error_types` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.endpoint_error_types.age` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.endpoint_error_types.terms` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.endpoint_http_statuses` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.endpoint_http_statuses.activation` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.endpoint_http_statuses.age` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.endpoint_http_statuses.terms` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.errors` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.has_credentials` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.http_status` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.registration` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostic_snapshot.result_code` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.activation` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.activation_label` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.activation_state` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.age_methods` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.age_retries_left` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.age_verification` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.chat` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.checked_at` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.context` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.context.account_ref` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.context.client` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.context.country` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.context.egress_ip` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.context.session_ref` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.disclosure_version` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.geo_access` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.hatch_access` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.meta_ai_tos_accepted` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.next_action` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.observed_at` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.pending_reason` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.query_error` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.reason` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.recorded_at` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.repair` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.repair_steps` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.source` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.terminal` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.terms` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.vm` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.waitlist` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.access.waitlist_device` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.checked_at` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].business_code` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].checked_at` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].connection` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].connection.alpn` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].connection.available` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].connection.diagnostic_failed` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].connection.http_version` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].connection.source` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].connection.tls_version` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].duration_ms` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].evidence_ref` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].evidence_status` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].http_status` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].outcome` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].path` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].query_context` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].response_received_at` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].retry_after` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.activation` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.activation_label` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.activation_state` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.age_methods` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.age_retries_left` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.age_verification` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.chat` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.checked_at` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.context` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.context.account_ref` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.context.client` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.context.country` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.context.egress_ip` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.context.session_ref` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.disclosure_version` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.geo_access` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.hatch_access` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.meta_ai_tos_accepted` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.next_action` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.observed_at` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.pending_reason` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.query_error` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.reason` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.recorded_at` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.repair` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.repair_steps` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.source` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.terminal` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.terms` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.vm` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.waitlist` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].snapshot.waitlist_device` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].time_utc` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].user_agent` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].user_agent.adapter` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].user_agent.available` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].user_agent.matches_configured` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_check.endpoints[].user_agent.source` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].business_code` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].checked_at` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].connection` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].connection.alpn` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].connection.available` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].connection.diagnostic_failed` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].connection.http_version` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].connection.source` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].connection.tls_version` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].duration_ms` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].evidence_ref` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].evidence_status` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].http_status` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].outcome` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].path` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].query_context` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].response_received_at` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].retry_after` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.activation` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.activation_label` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.activation_state` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.age_methods` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.age_retries_left` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.age_verification` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.chat` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.checked_at` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.context` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.context.account_ref` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.context.client` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.context.country` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.context.egress_ip` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.context.session_ref` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.disclosure_version` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.geo_access` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.hatch_access` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.meta_ai_tos_accepted` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.next_action` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.observed_at` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.pending_reason` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.query_error` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.reason` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.recorded_at` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.repair` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.repair_steps` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.source` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.terminal` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.terms` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.vm` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.waitlist` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.access.waitlist_device` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.activation` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.activation.age_verification_methods` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.activation.ccv_status` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.activation.has_cleared_acquisition` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.activation.has_completed_hatch_activation` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.activation.has_hatch_access` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.activation.has_provisioned_vm` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.activation.hatch_wearables_linked` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.activation.invite_code_entry_available` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.activation.is_in_geoblocked_region` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.activation.is_nda_required` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.activation.is_tos_accepted` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.activation.is_vm_type_selection_required` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.activation.requires_name` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.activation.retos` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.activation.type` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.activation.waitlist_available` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.activation.waitlist_status` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.activation_label` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.activation_state` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.activation_valid` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.age_methods` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.age_retries_left` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.age_state` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.age_verification` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.chat` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.checked_at` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.context` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.context.account_ref` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.context.client` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.context.country` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.context.egress_ip` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.context.session_ref` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.disclosure_version` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.endpoint_error_types` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.endpoint_error_types.age` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.endpoint_error_types.terms` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.endpoint_http_statuses` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.endpoint_http_statuses.activation` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.endpoint_http_statuses.age` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.endpoint_http_statuses.terms` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.errors` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.geo_access` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.has_credentials` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.hatch_access` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.http_status` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.meta_ai_tos_accepted` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.next_action` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.observed_at` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.pending_reason` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.query_error` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.reason` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.recorded_at` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.registration` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.repair` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.repair_steps` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.result_code` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.source` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.terminal` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.terms` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.vm` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.waitlist` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].snapshot.waitlist_device` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].stale` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].time_utc` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].user_agent` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].user_agent.adapter` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].user_agent.available` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].user_agent.matches_configured` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.last_valid_snapshot[].user_agent.source` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.next_action` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.next_action.action` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.next_action.executable` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.next_action.reason` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.next_action.state` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.schema_version` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.usability` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.usability.checked_at` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.usability.state` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.vm` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.vm.allocation` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.vm.connection` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `diagnostics.vm.wake` | 查询记录 / 折叠排查 | 历史/本次分开；原始快照不铺主页面 |
| `email` | 列表 / 详情 | 按中文标签显示；ID 可复制 |
| `error` | 有错误时中文提示 | 空值不生成错误卡；原码折叠 |
| `error.http_status` | 有错误时中文提示 | 空值不生成错误卡；原码折叠 |
| `error.message` | 有错误时中文提示 | 空值不生成错误卡；原码折叠 |
| `error.server_type` | 有错误时中文提示 | 空值不生成错误卡；原码折叠 |
| `error.stage` | 有错误时中文提示 | 空值不生成错误卡；原码折叠 |
| `evidence_storage` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `execution` | 中文业务状态 | 按字段上下文映射，避免重复标签 |
| `execution_mode` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `execution_origin` | 任务来源 | 中文批次来源；显式元数据关联 |
| `execution_origin.attempt_no` | 任务来源 | 中文批次来源；显式元数据关联 |
| `execution_origin.batch_id` | 任务来源 | 中文批次来源；显式元数据关联 |
| `execution_origin.source` | 任务来源 | 中文批次来源；显式元数据关联 |
| `executor` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `exit_consistency` | 网络详情 | 仅有效观测；IP 不冒充 Muse 真实出口 |
| `exit_observations` | 网络详情 | 仅有效观测；IP 不冒充 Muse 真实出口 |
| `exit_observations[].checked_at` | 网络详情 | 仅有效观测；IP 不冒充 Muse 真实出口 |
| `exit_observations[].country` | 网络详情 | 仅有效观测；IP 不冒充 Muse 真实出口 |
| `exit_observations[].ip` | 网络详情 | 仅有效观测；IP 不冒充 Muse 真实出口 |
| `exit_observations[].outcome` | 网络详情 | 仅有效观测；IP 不冒充 Muse 真实出口 |
| `exit_observations[].phase` | 网络详情 | 仅有效观测；IP 不冒充 Muse 真实出口 |
| `exit_observations[].reason` | 网络详情 | 仅有效观测；IP 不冒充 Muse 真实出口 |
| `exit_observations[].source` | 网络详情 | 仅有效观测；IP 不冒充 Muse 真实出口 |
| `expires_at` | 账号详情 / VM 信息 | 有值显示；分配不代表连接 |
| `frl_account_id` | 账号详情 / 注册身份 | 非主列表；有值可复制 |
| `http_status` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `installation_id` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `interaction_requirements` | 有待办时处理区域 | 中文描述；空数组不显示 |
| `interaction_requirements[].kind` | 有待办时处理区域 | 中文描述；空数组不显示 |
| `interaction_requirements[].phase` | 有待办时处理区域 | 中文描述；空数组不显示 |
| `interaction_requirements[].reason` | 有待办时处理区域 | 中文描述；空数组不显示 |
| `interaction_requirements[].status` | 有待办时处理区域 | 中文描述；空数组不显示 |
| `journal_installation_id` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `last_repair` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.after` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.attempt_id` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.before` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.dry_run` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.error` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.failed_step` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.final_query_error` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.need_cdp` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.need_manual` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.note` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.ok` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.outcome` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.planned_actions` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.precondition_changed` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.preflight` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.preflight.account_id` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.preflight.account_sync` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.preflight.account_synced_at` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.preflight.action` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.preflight.credentials_updated` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.preflight.dry_run` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.preflight.error` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.preflight.finished_at` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.preflight.http` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.preflight.http_status` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.preflight.id` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.preflight.need_manual` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.preflight.note` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.preflight.ok` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.preflight.operation_id` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.preflight.outcome` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.preflight.remote_request` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.preflight.state` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.preflight.status` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.preflight.step` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.preflight.submitted_at` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.preflight.writes` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.steps` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.steps[].account_id` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.steps[].account_sync` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.steps[].account_synced_at` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.steps[].action` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.steps[].credentials_updated` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.steps[].dry_run` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.steps[].error` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.steps[].finished_at` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.steps[].http` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.steps[].http_status` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.steps[].id` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.steps[].need_manual` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.steps[].note` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.steps[].ok` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.steps[].operation_id` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.steps[].outcome` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.steps[].remote_request` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.steps[].state` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.steps[].status` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.steps[].step` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.steps[].submitted_at` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.steps[].writes` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `last_repair.terminal` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `muse_birthdate` | 详情 / 注册资料 | 只显示有来源的实际值 |
| `muse_first_name` | 详情 / 注册资料 | 只显示有来源的实际值 |
| `muse_last_name` | 详情 / 注册资料 | 只显示有来源的实际值 |
| `muse_profile` | 详情 / 注册资料 | 只显示有来源的实际值 |
| `muse_profile.birthdate` | 详情 / 注册资料 | 只显示有来源的实际值 |
| `muse_profile.first_name` | 详情 / 注册资料 | 只显示有来源的实际值 |
| `muse_profile.last_name` | 详情 / 注册资料 | 只显示有来源的实际值 |
| `persistence` | 中文业务状态 | 按字段上下文映射，避免重复标签 |
| `profile_source` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `profile_validation` | 详情 / 注册资料 | 只显示有来源的实际值 |
| `profile_validation.age_years` | 详情 / 注册资料 | 只显示有来源的实际值 |
| `profile_validation.birthdate_format` | 详情 / 注册资料 | 只显示有来源的实际值 |
| `profile_validation.prepared_matches_snapshot` | 详情 / 注册资料 | 只显示有来源的实际值 |
| `profile_validation.source` | 详情 / 注册资料 | 只显示有来源的实际值 |
| `profile_validation.submitted_matches_snapshot` | 详情 / 注册资料 | 只显示有来源的实际值 |
| `recoverable` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `refresh_token_present` | 详情按需 | 仅凭据存在标记，不显示令牌 |
| `region_sources` | 网络详情 | 仅有效观测；IP 不冒充 Muse 真实出口 |
| `region_sources.network_country` | 网络详情 | 仅有效观测；IP 不冒充 Muse 真实出口 |
| `region_sources.register_completion` | 网络详情 | 仅有效观测；IP 不冒充 Muse 真实出口 |
| `region_sources.send_otp` | 网络详情 | 仅有效观测；IP 不冒充 Muse 真实出口 |
| `registration` | 中文业务状态 | 按字段上下文映射，避免重复标签 |
| `registration_exit` | 网络详情 | 仅有效观测；IP 不冒充 Muse 真实出口 |
| `registration_exit.checked_at` | 网络详情 | 仅有效观测；IP 不冒充 Muse 真实出口 |
| `registration_exit.country` | 网络详情 | 仅有效观测；IP 不冒充 Muse 真实出口 |
| `registration_exit.ip` | 网络详情 | 仅有效观测；IP 不冒充 Muse 真实出口 |
| `registration_exit.outcome` | 网络详情 | 仅有效观测；IP 不冒充 Muse 真实出口 |
| `registration_exit.phase` | 网络详情 | 仅有效观测；IP 不冒充 Muse 真实出口 |
| `registration_exit.reason` | 网络详情 | 仅有效观测；IP 不冒充 Muse 真实出口 |
| `registration_exit.source` | 网络详情 | 仅有效观测；IP 不冒充 Muse 真实出口 |
| `required_interactions` | 有待办时处理区域 | 中文描述；空数组不显示 |
| `result_code` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `retryable` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `runtime_binding` | 设备详情 / 排查信息 | 业务设备信息直接显示；内部引用折叠 |
| `runtime_binding.android_user_id` | 设备详情 / 排查信息 | 业务设备信息直接显示；内部引用折叠 |
| `runtime_binding.app_version` | 设备详情 / 排查信息 | 业务设备信息直接显示；内部引用折叠 |
| `runtime_binding.binding_state` | 设备详情 / 排查信息 | 业务设备信息直接显示；内部引用折叠 |
| `runtime_binding.binding_version` | 设备详情 / 排查信息 | 业务设备信息直接显示；内部引用折叠 |
| `runtime_binding.identity_observed_at` | 设备详情 / 排查信息 | 业务设备信息直接显示；内部引用折叠 |
| `runtime_binding.installation_id` | 设备详情 / 排查信息 | 业务设备信息直接显示；内部引用折叠 |
| `runtime_binding.module_version` | 设备详情 / 排查信息 | 业务设备信息直接显示；内部引用折叠 |
| `runtime_binding.node_key` | 设备详情 / 排查信息 | 业务设备信息直接显示；内部引用折叠 |
| `runtime_binding.package_name` | 设备详情 / 排查信息 | 业务设备信息直接显示；内部引用折叠 |
| `schema_version` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `send_otp_region` | 网络详情 | 仅有效观测；IP 不冒充 Muse 真实出口 |
| `server_account_id` | 账号详情 / 注册身份 | 非主列表；有值可复制 |
| `stage` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `task_id` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `terms_confirmation` | 详情 / 注册资料 | 只显示有来源的实际值 |
| `terms_confirmation.accepted_count` | 详情 / 注册资料 | 只显示有来源的实际值 |
| `terms_confirmation.item_count` | 详情 / 注册资料 | 只显示有来源的实际值 |
| `terms_confirmation.presentation` | 详情 / 注册资料 | 只显示有来源的实际值 |
| `terms_confirmation.status` | 详情 / 注册资料 | 只显示有来源的实际值 |
| `token_refresh` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `token_refresh.account_id` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `token_refresh.account_sync` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `token_refresh.account_synced_at` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `token_refresh.action` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `token_refresh.credentials_updated` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `token_refresh.dry_run` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `token_refresh.error` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `token_refresh.finished_at` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `token_refresh.http` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `token_refresh.http_status` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `token_refresh.id` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `token_refresh.need_manual` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `token_refresh.note` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `token_refresh.ok` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `token_refresh.operation_id` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `token_refresh.outcome` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `token_refresh.remote_request` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `token_refresh.state` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `token_refresh.status` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `token_refresh.step` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `token_refresh.submitted_at` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `token_refresh.writes` | 有操作时记录 | 状态与未知结果保留，不重放 |
| `updated_at` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `user_agent_observations` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `user_agent_observations[].adapter` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `user_agent_observations[].available` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `user_agent_observations[].matches_configured` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `user_agent_observations[].source` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `user_agent_observations[].stage` | 折叠排查 / 内部使用 | 不铺主列表；保留原字段与语义 |
| `vm` | 账号详情 / VM 信息 | 有值显示；分配不代表连接 |
| `vm.expires_at` | 账号详情 / VM 信息 | 有值显示；分配不代表连接 |
| `vm.vm_id` | 账号详情 / VM 信息 | 有值显示；分配不代表连接 |
| `vm.vm_name` | 账号详情 / VM 信息 | 有值显示；分配不代表连接 |
| `vm.vm_type` | 账号详情 / VM 信息 | 有值显示；分配不代表连接 |
| `vm_auth_token_present` | 详情按需 | 仅凭据存在标记，不显示令牌 |
| `vm_captured_at` | 账号详情 / VM 信息 | 有值显示；分配不代表连接 |
| `vm_count` | 账号详情 / VM 信息 | 有值显示；分配不代表连接 |
| `vm_id` | 账号详情 / VM 信息 | 有值显示；分配不代表连接 |
| `vm_name` | 账号详情 / VM 信息 | 有值显示；分配不代表连接 |
| `vm_type` | 账号详情 / VM 信息 | 有值显示；分配不代表连接 |
| `waterfall_id` | 列表 / 详情 | 按中文标签显示；ID 可复制 |

## 附录 C：schema 外 defaults 逐项处置

| 字段 | 本轮核对及处置 |
| --- | --- |
| `require_open_window` | 仍被 _should_stop 消费；保留高级兼容记录，不新增主界面开关、不默认开启 |
| `window_probe_interval_seconds` | 仍被 _wait_for_window 消费；与门控配置共同核对 |
| `max_gate_retries` | 本文件检索仅默认定义；不能写成有效自动重试策略 |
| `stop_on_registration_blocked` | 仍被停止策略消费；保留拒绝即停语义，不新增自动换设备/出口重试 |
| `blocked_cooldown_seconds` | 未找到本文件有效消费；不承诺一小时后恢复 |
| `muse_send_region` | 校验后透传 extra；仅显式地区提示，不改变实际网络 |
| `muse_region` | 透传 extra；与显式开启条件一起核对 |
| `auto_profile` | 当前 _task_payload 明确拒绝自动资料；不展示为可启用功能 |
| `birth_year_min` | 兼容透传，但自动资料被拒绝；不生成随机生日 |
| `birth_year_max` | 兼容透传，但自动资料被拒绝；不生成随机生日 |

## 附录 D：旧通用注册页 extra 字段防遗漏清单

这些字段说明旧页面提交了什么，不代表 Muse 或每个邮箱服务都会消费它们。实施时保留公共服务既有有效覆盖；只传所选服务需要的值。密码/密钥不能进入账号详情、日志或默认导出。

| 字段 | 归属与处理 |
| --- | --- |
| `applemail_base_url` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `applemail_mailboxes` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `applemail_pool_dir` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `applemail_pool_file` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `cfworker_admin_token` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `cfworker_api_url` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `cfworker_custom_auth` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `cfworker_domain_override` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `cfworker_fingerprint` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `cfworker_random_name_subdomain` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `cfworker_random_subdomain` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `cfworker_subdomain` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `cloudmail_admin_email` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `cloudmail_admin_password` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `cloudmail_api_base` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `cloudmail_domain` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `cloudmail_subdomain` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `cloudmail_timeout` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `duckmail_api_url` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `duckmail_bearer` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `duckmail_provider_url` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `freemail_admin_token` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `freemail_api_url` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `freemail_domain` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `freemail_password` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `freemail_username` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `gptmail_api_key` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `gptmail_base_url` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `gptmail_domain` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `laoudo_account_id` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `laoudo_auth` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `laoudo_email` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `luckmail_api_key` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `luckmail_base_url` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `luckmail_domain` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `luckmail_email_type` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `mail_import_source` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `mail_provider` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `maliapi_api_key` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `maliapi_auto_domain_strategy` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `maliapi_base_url` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `maliapi_domain` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `moemail_api_key` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `moemail_api_url` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `muse_accept_terms` | Muse 注册适配器；按当前有效契约校验与透传 |
| `muse_attest_mode` | Muse 注册适配器；按当前有效契约校验与透传 |
| `muse_attest_provider_url` | Muse 注册适配器；按当前有效契约校验与透传 |
| `muse_birthdate` | Muse 注册适配器；按当前有效契约校验与透传 |
| `muse_first_name` | Muse 注册适配器；按当前有效契约校验与透传 |
| `muse_last_name` | Muse 注册适配器；按当前有效契约校验与透传 |
| `muse_otp_mode` | Muse 注册适配器；按当前有效契约校验与透传 |
| `muse_transport` | Muse 注册适配器；按当前有效契约校验与透传 |
| `opentrashmail_api_url` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `opentrashmail_domain` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `opentrashmail_password` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `outlook_backend` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `skymail_api_base` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `skymail_domain` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `skymail_token` | 公共邮箱配置或所选服务覆盖；复用原组件，选中服务才透传 |
| `sms_country` | 公共通用表单字段；本轮不默认扩展 Muse 能力，保留其他平台行为 |
| `sms_max_phone_attempts` | 公共通用表单字段；本轮不默认扩展 Muse 能力，保留其他平台行为 |
| `sms_per_phone_timeout` | 公共通用表单字段；本轮不默认扩展 Muse 能力，保留其他平台行为 |
| `solver_url` | 公共通用表单字段；本轮不默认扩展 Muse 能力，保留其他平台行为 |
| `yescaptcha_key` | 公共通用表单字段；本轮不默认扩展 Muse 能力，保留其他平台行为 |

### D.1 其他返回结构与控制字段

| 对象 | 保留字段 | 展示方式 |
| --- | --- | --- |
| 账号分页 | items / total / page；账号 id / email / platform / status / region / created_at / updated_at / extra_json / user_id | id 等作内部引用；邮箱、来源、状态、时间按上文；不直接渲染 extra_json；password/token/cashier_url 等通用字段不自动出现在 Muse 页面 |
| 统计 | total / recoverable / muse_dimensions | 与当前筛选及返回口径一致；不新加胜率 |
| 任务 | id / platform / source / status / meta / total / progress / success / registered / skipped / errors / logs / error / created_at / updated_at / control | 中文任务视图；meta.muse_attempts 与 muse_pending；单次 success 与批次 success 语义分别核对 |
| 任务 control | stop_requested / pending_skip_requests / active_attempts / targeted_skip_attempts | 控制按钮和进度，不铺技术字段 |
| pending 输入 | attempt_id / request_id / kind / email / expires_at / version / terms / confirmation_id | 当前交互必须保留关联；用户看邮箱和正文，不看内部编号 |
| terms | content_version / presentation / confirmation_digest / consent_screen / consent_items / clause / groups；屏幕 title/subtitle/footer/confirm_label/decline_label；条款 title/mandatory/subtitle_runs.text | 复用原条款组件，不把结构压成一个勾选框 |
| 批次 | id / created_at / updated_at / state / params / stage_stats / submitted / completed / success / gated / failed / remaining / stop_requested / last_error / csv_path；详情还可有 runner | 参数快照与统计分开；csv_path 不直接作为本地文件路径暴露；用 CSV 下载接口 |
| stage_stats | linked_tasks / observed_tasks / unobserved_tasks / created / rejected / registration_unknown / age_required / manual_required / usability_available / usability_observed / coverage | 批次详情按需展示，非实时查询、不推算胜率 |
| 节点控制 | schema_version / account_id / node_key / phase / owned_by_account / manual_allowed / automatic_resumed / updated_at / error / page_observation | 保留控制状态机；页面 package/source/sha256/checked_at 仅技术详情；控制令牌不公开 |
| repair 响应 | before / after / planned_actions / preflight / steps / ok / error / outcome / account_sync 等 | 先预演后单账号确认；错误和不确定结果不隐藏 |
| 服务能力 | build / p72_release_revision / schema 版本 / execution_modes / capabilities 及其他诊断 revision | 折叠系统信息；能力声明不当现场健康，未知新增版本不伪装支持 |

### D.2 覆盖验收口径

源码公开白名单每个路径均必须有上述展示位置或内部用途；不要求全部显示。实现时补类型和字段测试，不绕过白名单公开私有数据。已读取的实际响应与源码不一致时，记录差异并明确目标发布版本，不能合并为一套未经验证的能力。

## 附录 E：现有账号状态全覆盖

原状态码保持内部使用，普通用户只看中文。下面使用当前判定器标签作为覆盖基线；最终简短文案可以统一调整，不能丢分支或改变判断优先级。

| 内部状态 | 当前中文含义 |
| --- | --- |
| `LOADING` | 数据未齐 |
| `QUERY_FAILED` | 状态查询失败 |
| `RETOS` | 需重新确认条款 |
| `REQUEST_INVITE_CODE` | 需邀请码 |
| `REQUEST_WAITLIST` | 待申请候补 |
| `ALREADY_WAITLISTED` | 候补中 |
| `LIMITED_WAITLIST` | 候补受限 |
| `GEO_BLOCKED` | 地区封锁 |
| `NO_ACCESS` | 无访问资格 |
| `NDA` | 待签 NDA |
| `BLOCKED` | 被封锁 |
| `AGE_VERIFICATION` | 需年龄核验 |
| `DISCLOSURE_ToS` | 待接受条款 |
| `WEARABLES_LINKING` | 待关联穿戴 |
| `NAME_REQUIRED` | 待补名字 |
| `CONFIDENTIAL_VM_SETUP` | 待选虚拟机 |
| `VM_PROVISIONING` | 虚拟机交付中 |
| `FULLY_ACTIVATED` | 激活条件已满足 |
| `CHECKPOINT_REQUIRED` | 需安全验证 |
| `CREDENTIAL_LOST` | 凭据缺失或失效 |
| `NOT_CREATED` | 本次开户被拒绝 |


## 16. v1.3 P72 新发现与 P75 审计修订（本轮权威补充）

### 16.1 结果与能力边界

仅适用于 Muse 注册；GPT 和其他任务保留各自成功口径。最终结果分「成功（VM 已分配）/ 未完成 / 失败 / 跳过」，进行中单独展示，不预先放进任何终态桶。

- 成功：账号已创建，并有有效证据确认 VM 已分配。仅获准、候补、激活完成均不足以计成功。
- 未完成：明确已创建账号，但没有确认 VM 已分配；说明年龄核验、候补或状态未知等具体原因。
- 失败：注册被拒或当前执行发生失败；若远端已创建、本地保存失败，必须同时保留“远端已创建、保存失败”的事实，不能隐藏或自动重建。
- 跳过：采用接口明确的 skipped 结果；不能由未知状态推断。
- VM 分配、唤醒、连接、实际可用性分开。P72-18 的领取与持久化已有，正式 wake/连接未接；VM 已分配不表示可连接。
- 官方证明未接。attestation_level=module 只表示模块来源，不是安全级别；software 表示软件生成方式。空值显示“未记录”，不推断未使用。不得用普通 UUID 替代证明，不把一账号一设备与官方证明混同。
- P72-11 的候选模块修复未证明在指定运行插件生效；页面不显示“模块修复已生效”的无依据结论，不增加自动更换模块入口。

### 16.2 当前代码缺口与前后端契约

2026-12-08 源码核对，非现场注册验收。P75 的“后端全部完成、禁止修改后端”不能作为本轮实施前提。

| 链路 | 当前事实 | 实施要求 |
| --- | --- | --- |
| 公共任务 REST | 快照/持久化已有 incomplete；errors 为数组 | 成功/未完成/跳过直接取接口，失败数使用 errors.length；registered 为已处理数，不由前端反算或覆盖 |
| SSE 日志 | api/tasks.py stream_logs counters 仍只有 success/registered/total | 后端补 incomplete，与 REST 一致；续读、终态事件及刷新后恢复均覆盖 |
| Muse 批次 | _batch_summary 返回 success/gated/failed；没有 incomplete/skipped | 批次完整补齐终态统计与持久化/恢复契约后再上前端；不得把 gated 不加核对就重命名，不能缺值兜底 0 冒充真实统计 |
| 批次成功判断 | batch._delivery_result 仍有 vm=true 或 waitlist=admitted 即成功 | 去掉 admitted 单独成功条件，统一 VM 分配依据，回归停止条件、目标剩余数及恢复计数；历史数据未重建时显示“旧口径/未记录”，不静默改写 |
| 目标数量 | count 为成功目标，不是最多发起次数 | 不因这次 UI 改动改变调度语义，明确目标尚差与已处理是不同指标 |
| 来源字段 | exit_consistency 的一致值是 same_at_observed_times | 与类型/后端保持一致，显示“首尾观测一致”，不写全程一致；reason 使用当前映射，未知码保留在排查详情 |

新批次契约：success、incomplete、failed、skipped 为互斥终态计数，completed 为已处理总数；submitted 单独表示已派发，不强行等于 completed。实施时补齐模型、存储、API、恢复和单次结果映射，不只增加前端列。对账关系仅用于同口径已完整记录的新数据；缺历史字段显示“未记录”，不得用差值补成功/未完成。保留 gated 的历史兼容读取，不与 incomplete 重复计数。

### 16.3 页面与日志规则

1. TaskLogPanel 同时满足 kind=register 与 platform=muse 才使用新文案；GPT、补 RT、支付等均不显示 Muse 的 VM 结果。
2. RegisterTaskPage、RunningTasks、TaskHistory、MuseBatchPanel 及账号任务详情统一接线。TaskHistory 才是 TaskLog 条目状态的实际展示入口；incomplete 是条目结果，不新增任务级状态。
3. 账号详情先检查 registration，再解释 VM：未创建、已创建但未完成、创建结果未知分别显示。查询失败保留历史快照的时间和非实时标识，不能变成当前确认成功。
4. 日志识别明确标记优先于“成功/失败”字样；未完成用警告色，失败/异常用错误色。中间步骤 OK 可显示“步骤完成”，不能自动升级为最终注册成功。完成汇总含多个结果时使用中性文本与独立计数，不整行染绿。
5. 普通列表只展示邮箱、中文结果、处理说明和设备/流程 ID；内部任务 ID、HTTP、业务码及证明来源放排查详情。无数据不生成空错误卡。
6. 四路计数与阶段统计分开：四路互斥，开户数/年龄核验数等阶段数据可能重叠。未完成数为 0 时可省略普通摘要，但批次对账与详情保留列，旧数据缺值不写 0。
7. 沿用第 15 节四组运行设置、原左侧栏和唯一创建入口，不叠加另一套旧/新面板；生产遵循现有主题。

### 16.4 执行与验收清单

仍以第 12 节为唯一生产清单，以下为对应项的细化，不额外计算完成率。

| 对应项 | 必须补充的验收 | 状态 |
| --- | --- | --- |
| P73-06/07 | 注册/VM/唤醒/连接分离，证明来源不冒充级别，未知不冒充成功 | 未执行 |
| P73-11/13 | REST、SSE、日志续读与终态计数一致；TaskHistory/RunningTasks 不遗漏 | 未执行 |
| P73-14 | 批次去掉 admitted 成功条件，补完整统计/持久化/恢复，旧数据缺值可辨认 | 未执行 |
| P73-17/18 | 新增证明类型；仅 Muse 生效，GPT/其他任务回归 | 未执行 |
| P73-19 | A v6 预览展示四路示例，保留四组设置、ID、表单切换与响应式 | 未执行 |
| P73-20 | 隔离构建后发布与版本验证；本轮不发布生产 | 未执行 |

预览入口：http://127.0.0.1:18772/version-a.html?revision=6 。预览计数为设计示例，不来自生产 API；批次示例已采用目标契约，不表示现有后端已支持。P75 仍需按此节修订，不能照旧前提直接实施。本轮只更新方案与 HTML，不修改主程序、运行数据库、模块或设备身份，不发起注册。


### 16.5 本轮预览验证记录

预览局部验证：通过。Chromium 实际打开 A v6，核对五条示例记录（四类终态 + 一条等待输入）、未完成警告日志、成功详情中的连接未确认提示、批次四路对账，以及原四组运行设置。1440/768/390 宽度无页面横向溢出，未捕获页面脚本错误；已查看任务页截图。证据：`outputs/muse-ui-preview-20261208/verification-v6.json`、`a-v6-task-outcomes.png`。生成入口：`iterate_a_v6.py`。

该记录只证明预览局部交互，不将 P73-19 的生产真实入口验收改为通过，第 12 节生产清单状态不变。没有执行后端修复、生产构建或部署。


## 17. v1.4 运行设置直接展开（替代四组切换交互）

用户反馈：运行设置藏得过深，逐组切换费时。本节覆盖此前四组设置的切换展示要求，参数与前后端契约不变。

- 单次/批次创建表单中，运行设置在一页连续展开，不使用标签页、逐步向导或分组切换按钮。
- 常用设置、设备与网络、后续处理、实验与排障四组都有标题，所有常用输入与开关直接展示；桌面两列、手机一列。
- 软件证明、地区提示等开关直接可见，默认值和限制说明保留；只有依赖开关的输入按条件显示。原文采集仍禁用。
- 仅极少使用的兼容参数允许保留“更多技术设置”折叠，不将注册必要参数放入其中。
- 切换单次/批次保持输入；各模式不适用的字段不参与提交。原左侧栏、账号/任务页和唯一创建入口不变，不增加第二套设置表单。

预览：http://127.0.0.1:18772/version-a.html?revision=7 。Chromium 验证通过：四组同时展示，常用控件无需切换即可访问，切换批次后超时与激活开关保留，批次停止条件可见，1440/768/390 页面无横向溢出、无脚本错误。证据：`outputs/muse-ui-preview-20261208/verification-v7.json`、`a-v7-settings.png`；生成入口 `iterate_a_v7.py`。本次仍只更新文档和预览，生产执行清单不改为通过。


## 18. v1.5 用户界面文案清理

用户要求：前端不展示分析过程和反复解释。普通页面只保留字段名称、实际状态、必要限制和可执行的下一步。技术依据留在方案或排查详情。本节覆盖之前预览中冗长说明的展示要求，不改变功能与默认值。

已清理的提示类别：

| 类别 | 例子 | 处理 |
| --- | --- | --- |
| 推理与免责长句 | “仅在服务端要求证明时尝试现有生成方式。服务端仍可能拒绝，不会因此显示为已核验。” | 删除；只保留“非官方设备证明”，默认值以第 19 节为准 |
| 重复讲解状态口径 | “已达到 VM 分配的成功口径”“不计为注册成功”“尚未证明……” | 删除提示卡，使用 VM 分配/唤醒/连接字段表达 |
| 分组自我介绍 | “开户后的处理与服务端最终结果分别记录”“仅在排查问题时调整……” | 删除；分组标题直接说明内容 |
| 开发与实施说明 | “等待敏感数据保护完成”“实际上线时配置需……” | 不作为普通表单说明；暂不可用的控件直接标明“暂不可用” |
| 无增量的字段释义 | 超时结束等待、延迟后开始、开启后停止等对标题的复述 | 删除；保留单位和实际约束 |
| 内部统计解释 | 互斥、阶段可以重叠等实现说明 | 放方案；页面只保留“目标按成功数量计算，不是尝试次数上限” |

必须保留：年龄核验的官方操作入口/下一步、缺失必填项与错误、禁用原因、会影响操作选择的限制，以及唯一的“示例数据”预览标识。不能通过删提示隐藏失败、未知状态或软件/官方证明的区别。

本轮更新 A v8 预览与此方案，未修改生产代码。验证：开关可操作、地区输入按条件出现、模式切换保留值、年龄核验下一步和 VM 状态字段保留，无页面脚本错误。证据：`outputs/muse-ui-preview-20261208/verification-v8.json`。预览入口：http://127.0.0.1:18772/version-a.html?revision=8 。


## 19. v1.6 与当前后端字段对齐

本节覆盖此前冲突默认值。注册入口以 AppRegistrationEngine 实际读取值为准，不用底层客户端独立初始化的默认值覆盖它。

| 控件 | 单次请求字段 / 默认值 | 当前批次字段 |
| --- | --- | --- |
| 开户后激活并领取 VM | extra.muse_activate=true | params.activate=true，映射为同名 extra.muse_activate |
| 姓 / 名 / 生日 | extra.muse_last_name / muse_first_name / muse_birthdate；明确必填 | params 中同名字段，由 _task_payload 透传 |
| 软件证明 | extra.muse_attest_software=true；用户关闭明确传 false | 当前 schema 与 _task_payload 尚未接该字段；预览批次不提交此参数，显示只读“使用后端默认值”。将来补后端契约后再开放编辑 |
| 发送地区提示 | extra.muse_send_region=false；关闭不传 muse_region | params.muse_send_region / muse_region，经现有映射传入 |
| 地区代码 | 开启提示后填写两位字母，extra.muse_region | 同上；数字 0 不是有效地区码 |
| 数量 / 并发 / 重试 | count=1 / concurrency=1 / register_retry_times=0 | 批次 count 是可调整的成功目标；每个子任务固定 1/1/0 |
| 排障原文采集 | extra.muse_debug_raw_capture=false；预览禁用 | 当前不提交未接入的批次参数 |

不改后端默认值、不新增接口。第 15 节提出的批次新增字段属于后续实施缺口，不能在当前预览把它伪装成现有可用能力。关闭软件证明后切换模式再回来保留显式选择；批次只读展示继承的选项不构成提交值。

预览 v9：http://127.0.0.1:18772/version-a.html?revision=9 。Chromium 核对初始激活/软件证明开启、地区提示关闭；单次关闭软件证明后切换模式仍保留，批次该项只读，无脚本错误。当前仍只更新方案与预览。
