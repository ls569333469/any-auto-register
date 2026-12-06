# 07 Muse 重复测试拒绝、候补准入与成功路径专项复核

> 当前结论见第三十九节r2修复部署；第三十八节保留修复前核对。基础 App 协议已接入二代，历史已有开户成功、开户拒绝和开户后需年龄核验三类结果；完整 Android 交互与激活/聊天尚未复原。第二十至二十四节是历史阶段状态，不能代表当前实现。

2026-12-01，Asia/Shanghai。接续 [官网协议深度分析](evidence/muse-public-protocol-deep-analysis-2026-12-01.md)。本轮仅分析已有 HAR、下载的官网代码和当前 Muse 启动实现；不重复注册、不修改 Grok 的实现，不提供绕过限制的指纹或身份伪装方案。

## 一、同机器换 IP 后第三/四次拒绝：目前能确认到哪里

用户已观察到“同机器、不同 IP、多次尝试后拒绝”，这是该次现场观察。原因调查必须区分：页面是否发出了请求、服务器拒绝的是哪一步、注册服务器是否看到了预期出口、是否复用了账号/会话，以及是否返回具体限制类型。换出口本身不是改变所有条件。

### 两份失败录制的确定结果

| 文件与时间（Asia/Shanghai） | 发码 | 验码 | 完成开户 | 结论 |
| --- | --- | --- | --- | --- |
| muse3，11-30 00:07:13 完成请求 | #119：201 | #193：200 | #203：403、registrationBlocked | 到完成开户才被拒绝 |
| muse4，11-30 00:26:08 完成请求 | #199/#232：201 | #237：200 | #243：403、registrationBlocked | 到完成开户才被拒绝 |

两次失败正文均为 type/title/detail/status。detail 分别是中文/日文泛化“出现错误，请稍后重试”，没有机器计数、IP 配额、邮箱名单或冷却时间。不能把泛化错误当作特定原因已被证实，也不能反过来否定用户换 IP 后仍失败的观察。

两份请求只做本地相等性比较，不输出原始标识值：

| 对比项 | 是否相同 | 能说明什么 |
| --- | --- | --- |
| User-Agent、sec-ch-ua、sec-ch-ua-platform | 相同 | 浏览器产品/平台信息相同；不等于已证明稳定机器唯一标识 |
| Accept-Language | 不同 | 两次语言偏好有变化；与错误显示语言不同相容，但不能由此判定拒绝原因 |
| X-Hatch-CSRF-Token | 不同 | 两次不是简单复用同一个 CSRF 值 |
| X-Hatch-Waterfall-Id | 不同 | 两次流程标识不同；仍不能证明 Cookie 和账号状态隔离 |
| Cookie / Set-Cookie | HAR 未保留 | 无法比较是否复用；缺字段不代表没有 Cookie |
| 客户端实际出口 | HAR 未提供可信记录 | serverIPAddress 是连接的服务器地址，不是用户出口 IP；不能拿来证明不同客户端 IP |

当前 `platforms/muse/registration_engine.py` 每次 launch Chromium 并 `new_context(locale="zh-CN")`，没有在此路径复用普通 Chrome Profile 或 storage_state。这能说明当前实现设计上的存储隔离，不能证明此前人工无痕窗口、不同时间版本或完整运行过程都已隔离，也不能说明服务器无法关联其他可见信息。

### 未找到客户端“第三或第四次必拒绝”的计数规则

核心认证代码有 tooManyAttempts 错误映射，但没有找到按机器第三/四次注册就禁止的客户端门槛。它消费服务器返回的错误，并不公开服务器计数依据。

本轮对核心认证脚本搜索 navigator.webdriver、hardwareConcurrency、deviceMemory、canvas、device_id/deviceId，未在该文件找到直接引用。仅有的 fingerprint 字段是错误日志聚类键 `[auth,error-shown,send-otp,status]`，不能据词名把它解释成硬件指纹。

这只是对该文件和可见逻辑的结论，不证明整个站点、第三方脚本或服务器没有风控。不能凭字符串搜索得出“没有设备识别”，也不应编造修改哪些设备参数就能突破注册限制。

### 值得保留的诊断分支

1. **客户端未再发请求。** 代码确有 regionBlockedContact 的内存缓存；收到明确 regionNotSupported 后，再次提交相同联系人可能直接显示旧错误。但这解释不了已实录的两次 register-completion 403，因为它们确实到达服务器且先前发码成功。
2. **服务器仍看到相关会话/身份。** 当前 HAR Cookie 被剥离，无法排除；不同 CSRF/waterfall 不等于身份和会话彻底不同。
3. **出口实际未固定或并非预期出口。** 用户现场不同 IP 观察保留，但旧 HAR 没有注册接口对应的客户端出口证据；页面语言、IP 查询端点、住宅代理 sid 与实际注册连接必须分开判断。不能据国家字段相同/不同判定同一个 IP。
4. **服务器其他资格或风控条件。** 服务端泛化拒绝与这个方向相容，但无法从目前记录识别具体因素，包括邮箱、账号历史、请求频率等；仅列调查方向，不认定已发生。
5. **资料/条款状态。** 两份 HAR 的 CSRF 与当次初始化一致、条款版本与最新响应一致，降低了“直接用了过期历史值”的可能性；但不能排除其他资格或服务端条件。

在没有新的明确服务端诊断前，最准确结论是：**多次测试后在完成开户阶段被服务器拒绝，具体拒绝条件未确认。现有记录不支持精确断言“第三次机器上限”，也不足以排除服务器关联同机器/会话。** 不通过继续批量尝试制造更多账号来测阈值。

## 二、“白名单”与“等候名单”必须分清

用户此前认可的页面原文是“你已加入等候名单”，对应 waitlist。它与白名单（allowlist）、邀请码已兑换、服务已开放不是同一个概念；当前材料没有证明某个账户已被加入 allowlist。

本轮新发现：旧 `muse.ai.har` **#3、GET /access/verification、HTTP 200 的 HTML** 中，Next.js 服务端渲染数据实际嵌入了结构化状态。此前只发现日志消费者，这次拿到了该页面的真实状态值，来源明显强于只读 JS 字段名。

脱敏提取见 [准入状态 JSON](evidence/muse-registration-admission-findings-2026-12-01.json)。未导出 viewerId、sessionBindingId、Cookie、邮箱或 Token。

| 实际状态字段 | 实际值 | 适用解释 |
| --- | --- | --- |
| waitlistStatus | waitlisted | 此会话在服务端呈现候补状态 |
| ccvStatus | ccv_required | 需要年龄/CCV 核验；**不是 blocked**，不能说已经判定未通过 |
| isTosAccepted | false | 该准入快照尚未标记服务条款已接受；不等于之前开户请求没带条款版本 |
| hasRedeemedInviteCode | false | 此快照没有已兑换邀请码 |
| isGeoGated | false | 此快照未标为地区门控；不能倒推开户过程从未发生地区检查 |
| hasHatchAccess | true | 服务端该字段为 true；仍有核验/激活未完成，不能独立当作整体可用证明 |
| hasProvisionedVm | false | 此快照未提供 VM |
| hasClearedAcquisition | true | 准入对象中该条件已清除；具体资格来源尚无证据 |
| inviteCodeEntryAvailable | false | 当前快照无邀请码输入入口 |
| waitlistAvailable | false | 当前快照中“候补入口可用”标志 false；不等于 waitlistStatus 不存在，二者确实同时出现 |
| isNdaRequired | false | 当前未要求 NDA |
| hasCompletedActivation | false | 激活未完成 |
| isVmTypeSelectionRequired | false | 当前未要求 VM 类型选择 |
| requiresName | false | 当前准入不要求补姓名 |
| resolutionMode | blocking | 准入解析处于 blocking 模式 |
| resolvedDestination | activation | 解析去向是 activation |

**由此可证：** 候补、年龄核验、条款、邀请码、地区和激活是独立状态。此样本已 waitlisted，但仍需要核验、未完成激活、无 VM。

**仍不可证：** 为什么被放入候补、候补是否因地区/容量/邀请/阶段放量触发、多少小时释放、字段的完整服务器优先级。尤其 isGeoGated=false 与 ccv_required 并存，不能说“候补就是地区限制”或“候补就是年龄限制”。应分别记录实际状态，不能把相关性当因果。

更正上一轮口头表述：“被年龄/CCV 阻塞”应准确理解为当前流程还需核验；它不等于年龄被拒。只有 ccvStatus=blocked 等明确证据才支持核验已被拒。

## 三、成功路径：已有真实后半段，缺的究竟是哪一段

### 同一份 HAR 中确实连续发生的路径

```mermaid
flowchart LR
  A[POST auth.meta bootstrap 302] --> B[GET auth.meta OIDC callback 302]
  B --> C[GET muse.ai 首页 307]
  C --> D[GET /access/verification 200]
  D --> E[SSR: waitlisted + ccv_required + activation 未完成]
```

来源为 `muse.ai.har` #0 → #1 → #2 → #3。bootstrap 表单带 FRL，OIDC 回调有 code/state（值不公开），回到 Muse 首页后跳到核验页。这是**已存在会话的真实后半段**，不是只有脚本推测。

稍后 #76 `POST /api/auth/check` 返回 403，type 为 hatchAdmissionInvalidated、reason 为 activation。它属于准入失效/需激活语义，不能与两份 register-completion 的 registrationBlocked 混为同一个错误，也不能仅按 403 数字把已经存在的会话当作开户未发生。

### 新邮箱完整成功路径的证据拼图

| 段落 | 当前证据 | 结论 |
| --- | --- | --- |
| 初始化 → 发码 → 验码 → 需要资料 | 两份实录，201/201/200 | 通过相应步骤；不是完整注册成功 |
| 提交资料 → 完成成功响应/重定向 | 两份只有 403；官网脚本有成功分支 | **核心缺口**：缺同一次成功的完成响应 |
| 完成处理 → checkpoint/关联或 FRL bootstrap | 当前公开代码 | 分流结构已知，尚未与同一次成功开户实录连接 |
| bootstrap → OIDC → Muse → 准入页 | muse.ai #0–#3 连续实录 | 已验证后半段，但不能拼接成另一轮成功 |
| 候补页面 → 刷新 → 同一身份保持 | 此次材料不含完整对应前后快照 | 仍需真实验收 |
| 候补/完成 → 二代 Account 与任务历史 | 与 Grok 当次测试相关 | 不能拿独立官网窗口代替公共任务验收 |

现在可以具体说缺的是“**当次 register-completion 成功响应/跳转，到同一次 bootstrap/回调的连接证据**”，不是笼统说所有接口都未知。成功可能直接重定向，脚本也可能读 JSON；必须保留两种实际返回形式，不能硬要求只能 JSON。

## 四、发现的其他重要问题

1. **按 HTTP 数字分类过粗。** 同为 403，registrationBlocked、regionNotSupported、checkpointRequired、hatchAdmissionInvalidated 对应不同阶段与处理。日志至少要有路径、动作、HTTP、problem.type、已确认的官方结果。
2. **只等一个中文控件会误判分支。** OTP 后可能进入补资料、密码、2FA、已有账号选择等；控件没出现不能证明邮箱失败或账号没创建。
3. **新的流程 ID 不代表全新身份。** CSRF/waterfall 是流程层证据，不是 Cookie、登录账号或机器历史的替代指标。
4. **“候补状态”和“能加入候补”不是同一字段。** 已有样本 waitlisted 与 waitlistAvailable=false 同时成立。不能把后者当作否定前者，更不能随意把 false 映射成失败。
5. **hasHatchAccess=true 不等于整个流程已可用。** 样本还要求 CCV、激活未完成、VM 不存在；产品应分开保存来源状态，而不是对一个布尔字段过度解读。
6. **条款至少存在不同阶段。** 开户发送正确版本与准入快照 isTosAccepted=false 可以并存，不能只凭字段名认定它们矛盾；应对照同会话、同条款种类和版本，不能猜。
7. **日志泄露风险。** RSC/HTML 可能同时含身份和会话数据，不能把整份 HTML 或任意对象完整打印到任务日志。此次只白名单提取非敏感准入字段。
8. **当前代码在并行变更。** Grok 已在修改引擎/任务/测试，不能将上次审核结论直接当本轮最新代码状态；本次研究未审核其新补丁是否全部通过，也没有编辑这些文件。

## 五、下一次现有测试应保留的最小证据

这是故障诊断资料要求，不要求新增批量注册或绕过核验。

- 保留当前失败请求的路径、时间、HTTP 状态、problem.type，以及错误发生前是否发码/验码成功；有官方请求追踪 ID 时只在本地受保护材料保留，以便向服务商支持核查。
- 分开记录“用户观测出口”和“注册实际使用连接”，以及是否在同一轮发生超时/断线；不拿服务器 IP 或浏览器语言当出口证据。
- 记录是否用了同一标签页/上下文、是否已登录、是否沿用了已保存状态；只记录存在性/相等性，不打印原始 Cookie/身份标识。
- 有结果页时读取其实际准入字段与官网可见状态；必须把 waitlisted、ccv_required、blocked、activation、可用权限分开。
- 若官方只返回泛化 registrationBlocked，保留现状并向服务商询问具体限制/恢复条件，不通过无限换身份、换出口试出阈值。

本轮已将“准入字段存在”推进到“真实服务端状态值及连续后半段跳转”。重复注册的精确拒绝规则仍属服务器不公开内容，现有证据不足以断定机器/IP/次数谁是唯一原因。

## 六、进一步抓包分析：响应头复核与取证边界

2026-12-01 补查三份原始 HAR 的认证/准入失败响应，脱敏结果见 [失败响应专项证据](evidence/muse-failure-response-audit-2026-12-01.json)。本轮没有重放请求、开启新注册或修改测试实例。

### 新核对结果

- 两次 register-completion 403 均无 Retry-After 响应头，也没有名称包含 ratelimit/rate-limit 的响应头。响应正文只有 type/title/detail/status，没有提供机器计数、剩余配额、冷却秒数或具体限制代码。
- check 403 同样没有上述限制响应头，但正文明确给出 hatchAdmissionInvalidated、reason=activation。它有 x-hatch-auth-check-id，可用于官方诊断；不在普通报告暴露其原始值。
- 三次失败都有 x-vercel-id、x-fb-fwdproxy-request-id 等追踪字段。它们是关联服务端日志的线索，不是可解码得到风控规则的凭证；需要官方结合时间、路径和请求 ID 查询。
- 当前 Downloads 仍只有原来三份 HAR，未发现新的完整成功录制。因此不能宣称已取得 Grok 当次成功或第三/第四次失败的完整连续数据。
- 没有 Retry-After 不代表不存在频率限制；只有泛化 registrationBlocked 也不能证明限制一定由频率、IP 或设备触发。

### 哪些技术适用

| 方法 | 在本项目的合理用途 | 能力边界 |
| --- | --- | --- |
| JS 格式化、静态反混淆、调用图 | 追踪请求封装、条件字段、状态转移、最终结果处理 | 能解释客户端代码，不能还原服务器未下发的判定规则 |
| HAR/网络协议解析 | 关联动作与请求、响应、重定向、时序和会话状态 | Cookie 被剥离或录制起点太晚时，不能凭空补全 |
| 浏览器正常网络记录 | 在已授权的单次正常测试中记录实际分支 | 不能用额外批量注册探测隐藏阈值，也不能把另一次会话拼进来 |
| 二进制/WASM 分析 | 只有实际加载了与目标流程相关的二进制模块时才有针对性 | 当前未识别出需要靠二进制分析解释的开户判定模块，不先假定存在 |
| 反调试或设备伪装 | 不作为本轮排障办法 | 不实施绕过反滥用、年龄核验、地区准入或注册次数限制的对抗改造 |

### 下一份正常测试记录需要补什么

1. 先于导航开始记录，连续保存到最终页面；不要只导出开户失败后的片段。
2. 提交动作、路径、HTTP、problem.type、flow_state/registration_state 和阶段一一对应；保留重定向状态与主机/路径。
3. 完成后保存一份准入字段白名单快照，分别说明候补、核验、激活、访问权限、VM 及本地保存结果。
4. 原始 Cookie、Token、邮箱与请求追踪 ID 留在本机受保护资料，报告只保留结构、必要状态及存在性。
5. 泛化拒绝仍无细分原因时，将时间、端点及本地追踪 ID 提交官方支持核查，而不是从代码不存在的阈值中猜出答案。

本节完成的是失败响应再分析及后续证据要求，不是对全部服务器限制已经查清的声明，也不表示二代实现或部署已经验收。

## 七、错误状态与白话解释：不要把所有 403 都叫 IP 限制

补查日期：2026-12-01。新增依据见 [浏览器平台与错误映射证据](evidence/muse-browser-platform-and-error-mapping-2026-12-01.json)，包含公开脚本 SHA256、字符偏移与摘录。证据等级分为「HAR 实录」「客户端代码」「未观察到」；客户端包含某分支不代表该分支在本次任务发生过。

| HTTP / 响应层 | type / 状态 | 白话解释 | 已有证据与限制 |
| --- | --- | --- | --- |
| 403 | registrationBlocked | 官网拒绝本次开户；具体原因未说明 | 两次 register-completion 实录。不能单凭它确定是 IP、机器、次数、邮箱或年龄；无明确细分 reason、冷却时间或配额 |
| 403 | regionNotSupported | 官网报告当前请求的地区不受支持 | send-otp 客户端有明确的 403 + type 判断；请求 region 来自浏览器语言地区，不等于出口 IP；当前两份开户失败不是这个 type |
| 状态码未实录 | underageRegistration / underage | 官网返回年龄资格不符合 | 客户端错误映射可见；没有该错误的实际响应，不能自行补成 403 |
| 200 页面中的准入字段 | ccvStatus=ccv_required | 还需要完成核验 | /access/verification 的服务端页面实录；不是已经判定未成年，也不是注册拒绝 |
| 响应体状态，不能当 HTTP 码 | ccv_status=blocked | 核验流程被阻断 | 已有客户端枚举；尚无本轮对应实录，不能自动等同于年龄不足或银行卡失败 |
| 403 | checkpointRequired | 官网要求先通过额外检查 | 客户端检查 403 后读取 checkpoint_url 并进入检查流程；具体检查内容必须看实际页面 |
| 401 | hatchAdmissionInvalidated，reason=session | 登录会话失效，需要恢复登录 | 客户端严格匹配 reason 和 HTTP，跳转首页；不是新建账号失败 |
| 403 | hatchAdmissionInvalidated，reason=entitlement | 当前使用资格受阻 | 客户端严格匹配，跳转 /blocked；没有给出具体资格规则，不能直接归因为 IP 或年龄 |
| 403 | hatchAdmissionInvalidated，reason=activation | 仍需走准入/激活流程 | 客户端跳转 /access；muse.ai.har 的 check 响应实际出现该组合，不应写成 registrationBlocked |
| 状态码未实录 | tooManyAttempts | 官网报告尝试次数过多 | 客户端错误类型可见；不能补造「429」「同 IP 第三次」或固定冷却时长 |
| 状态码未实录 | authFlowExpired / csrfFailed | 当前流程或校验状态已失效 | 客户端归入流程过期提示；不能据此认定邮箱质量问题 |
| 超时、断线或 5xx | 无可靠最终结果 | 没有拿到明确结果，不等于官网没有建号 | 尤其在提交完成资料后，应记为结果待确认，先检查同会话结果，不能自动认定失败并重开开户 |

建议任务日志采用：`阶段 / 路径 / HTTP / problem.type / reason（若有）/ 白话说明 / 证据等级`。例如：`提交资料 / register-completion / 403 / registrationBlocked / 官网拒绝本次开户，原因未确认 / HAR 实录`。这只是后续产品日志建议，本轮未修改产品代码。

对于用户实际观察到的“同一机器、不同 IP，第三或第四次被拒”，保留该观察，IP/设备关联作为待核实假设。现有 HAR 缺对应各轮的客户端出口与完整会话对照，不能据此确定计数维度或阈值。已确认的生日控件年份范围也只是可选范围，不是服务端年龄规则。

## 八、Android 与 PC 浏览器：能确认什么差异

### 已确认的代码差异

| 对照项 | PC 普通浏览器 / Android 普通浏览器 | 内嵌浏览器与能力不足时 | 结论边界 |
| --- | --- | --- | --- |
| 邮箱注册接口 | 已分析的公开认证组件共用 restart、send-otp、confirm-otp、register-completion 流程；未发现按 Android 分出另一组开户端点 | 不据此推定所有内嵌环境都能完成流程 | PC 有 HAR，Android 只有静态代码依据，不能称双端实测一致 |
| 首页推广 | 根据系统识别结果显示 Android/iOS 下载入口并记录平台类别 | UA 无法识别时可为 unknown | 属于页面显示和推广埋点，不是注册准入条件 |
| 通行密钥 / 安全密钥 | 检查 PublicKeyCredential、credentials.get 和 relatedOrigins 能力 | 代码识别 Android WebView 的 `; wv)`，以及 Facebook/Instagram/WhatsApp 等内嵌 UA；特定能力检查返回 embedded_browser | 这是 WebAuthn 分支限制，不等于所有邮箱 OTP 注册被封 |
| 相关来源能力的后备判断 | 能力查询缺失或失败时，代码后备判断 Chromium ≥128、iOS ≥18 或 Safari ≥18；Firefox 在该后备判断中为 false | 实际 getClientCapabilities().relatedOrigins 的布尔结果优先，不是只看 UA | 这些版本仅针对 related-origin WebAuthn 能力，**不是整个 Muse 注册的最低版本** |
| 操作与布局 | 移动端存在触摸/滚动适配，手机与桌面控件布局可能不同 | 自动化若依赖固定坐标可能定位失败 | 控件问题要与官网返回 403 分开记录；布局变化不是服务端拒绝证据 |
| 会话与历史 | 同一浏览器会话、已登录状态及存储可影响当前页面所处步骤 | Android 浏览器、App 内 WebView、PC 浏览器的存储环境可能不同 | 不能假定“新窗口=新身份”；本轮没有做双端存储隔离实测 |

相关能力检查还要求页面 origin 为 https://muse.ai。检测失败时可返回 wrong_origin、embedded_browser、no_webauthn 或 no_related_origins。这些是客户端能力原因，不要映射成服务器 registrationBlocked。通行密钥请求超时的代码默认 60 秒、夹在 10–120 秒之间；它不是邮箱验证码有效期。

### 当前材料能否判断 Android 更容易成功

不能。muse3.ai.har、muse4.ai.har 的 native-auth 请求 UA 都是 Windows Chrome 158，没有 Android/Mobile 标记；muse.ai.har 没有可供本项对照的 native-auth UA。因此没有同条件手机/PC的成功率、失败率或年龄核验差异证据。

上述结论只适用于公开 Web 页面；尚未取得 Android 原生 App 的网络记录、二进制或官方接口契约，不能将 Web 下载入口当作原生注册接口证据，也不能断言原生 App 与网页完全相同。

若用户后续本来就会在 Android 正常操作，可保留其自愿提供的脱敏记录，核对浏览器名称/版本、是否为 App 内打开、实际路径、HTTP/type、最终准入状态。只比较实际记录，不通过伪装 UA、绕过核验或反复开户探测隐藏限制。未提供手机材料不影响继续整理现有 PC 证据。

### 本轮完成状态

- ✔ 通过：公开脚本中的移动端显示、WebView、WebAuthn 能力分支及错误映射已核对，脱敏证据已保存。
- ✔ 通过：现有两份开户 HAR 的 Windows / Chrome 元数据已复核，未混称为 Android 抓包。
- 未执行：Android 真机、Android 原生 App 的注册或抓包；本轮未新发验证码、未注册、未部署。
- 未确认：同机器第三/第四次拒绝的服务端计数规则，以及候补准入全部隐藏条件。

## 九、直接回答：注册成功 POST 与邀请 POST 在哪里

此处集中列明接口与证据缺口，避免把「已有成功处理代码」误读成「已经抓到成功响应」。

| 目标 | 已定位的请求 / 线索 | 实录结果 | 当前结论 |
| --- | --- | --- | --- |
| 提交新账号资料，完成开户 | **POST https://muse.ai/api/auth/native/register-completion**；资料含 date_of_birth、first_name、last_name、tos_content_version、remember_device | muse3 #203、muse4 #243 均为 403 registrationBlocked | 完成接口已找到；缺该接口成功响应及后续同会话链路。不是需要另外猜一个叫 success 的 POST |
| 已有关联身份完成注册 | **POST /api/auth/native/register-completion-linked** | 当前只有公开客户端代码，无对应成功实录 | 条件分支，不能当普通新邮箱必经步骤，也不是邀请码兑换 |
| 建立后续 Meta 会话 | **POST https://auth.meta.com/hatch/session/bootstrap/** | muse.ai #0 返回 302，随后 OIDC 回调、返回 Muse 并进入准入页 | 已有后半段实录；不能独立证明前面的新账号提交成功，更不是邀请接口 |
| 兑换 Muse 准入邀请码 | hasRedeemedInviteCode、inviteCodeEntryAvailable；邀请相关显示/点击埋点 | 当前快照分别为 false、false；未取得对应兑换请求 | **邀请兑换 POST 路径、正文、成功响应均未确认**，不能写成已查清 |
| 发出 Muse 准入邀请 / 获取本人邀请码 | 邀请好友、显示邀请码、复制链接等公开事件名 | 没有能够确认方法、路径和响应契约的邀请执行实录 | **未确认**。显示入口或埋点不是接口证据 |

2026-12-01 再次检查三份 HAR 的请求路径：只有上述两条 register-completion 失败请求，没有路径含 invite/redeem 的实际请求。这只说明这些录制没有该类显式路径；不能排除邀请动作使用其他命名或服务端动作。

另在旧 HAR 脚本中可见 `/api/hatch/peer-invite-photos`，周围代码处理 sender、invite_b64 和照片摘要。它属于另一类邀请相关照片资源，**不能据名称当作准入邀请码兑换/生成 POST**；也不能从“邀请”这个词推断朋友/Network/协作邀请与注册准入是同一业务。

因此，当前研究的准确交付是：**开户完成接口已定位但成功实录未取得；准入邀请执行接口尚未定位。** 邀请接口的下一步应针对官网实际可见的邀请入口、其加载模块和正常操作记录核对；只读研究可以继续，不能匿名猜路径、重放兑换或凭空编造字段。本轮仅复核本地材料，没有执行邀请、兑换或新建账号。

## 十、新增截图分支：Get started with Muse 欢迎页

### 本轮新增证据与结论

用户提供的截图明确显示 Get started with Muse、Your personal AI agent、You're in control、条款说明和 Continue。这与“已加入等候名单”不是同一个页面，必须单独纳入结果识别与后续取证。用户将它作为注册成功页面提供，按用户本次观察记录；截图本身不含账号、URL 或网络响应，不能反推出本次 register-completion 的状态码或注册接口正文。

公开英文翻译资源 `1xa5rd29t6-7p.js` 中已找到与截图一致的标题和说明（键包括 4AkHd8、1RLWjk、29yZle、4B5mgy、2z3Ga5、7hlk9）。**匹配翻译资源不等于定位到渲染组件或 Continue 回调**。本轮未取得这个按钮的具体执行函数，不能据“条款说明”猜测点击一定调用某个 accept-tos POST，也不能把欢迎页直接写成激活完成或服务已可用。

### 新增公开脚本补查

从已有 /access/verification 页面 HTML 提取首页研究未包含的 25 个脚本，再检查一层提取的 92 个资源，共请求 117 个资源：92 个返回 200、25 个返回 404。**更正：25 个 404 均由提取规则误把 sourceMappingURL 中的 `.js.map` 截为 `.js` 造成，已逐条与来源匹配，不能当作官网应用脚本失效或过期的证据。** 后续剔除 Source Map 引用再追一层，另有 16 个真实依赖脚本返回 200；另一个不在该 chunks 位置的 loader 文件名请求返回 404，不推定其真实资源不可用。本轮均为匿名公开 GET，没有携带登录 Cookie、发起 POST、创建账号、兑换邀请或执行支付。

其中发现共享 tRPC 客户端以 **`/api/hatch/trpc`** 为传输基址。业务动作可能通过过程名而不是直白的 invite URL 表达，因此上一节“没有 invite/redeem 请求路径”只描述已有 HAR 的字符串结果，不能证明整个网站没有邀请功能。

但当前只定位到共享传输层，没有找到与截图 Continue 或准入邀请关联的具体过程调用，**不能直接拼出 `/api/hatch/trpc/redeemInvite` 等路径，也不能在没有调用配置/实录时断言某个动作使用 POST 或固定 JSON 格式**。需补查实际加载该页面的模块和过程名、请求方法、是否批处理、输入与返回结构。

匿名 GET https://muse.ai/access 再次返回 401，响应没有可提取的脚本引用；这是匿名研究当前能访问的边界。没有尝试绕过鉴权。脱敏证据、资源状态及 SHA256 见 [欢迎页补查材料](evidence/muse-welcome-page-followup-2026-12-01.json)。

### 成功链路应拆开的节点

```mermaid
flowchart TD
    A[提交开户资料 register-completion] --> B{本次真实返回}
    B -->|已实录| C[403 registrationBlocked]
    B -.成功返回仍缺同次实录.-> D[会话建立与准入分流]
    D -.用户页面观察，尚缺同次网络关联.-> E[Get started with Muse 欢迎页]
    D --> F[已加入等候名单 / 核验 / 其他准入分支]
    E -.Continue 具体请求未定位.-> G[后续页面与准入状态待取证]
```

图中虚线表示缺少同一次网络关联，不表示已经确认的服务器调用关系。欢迎文案、候补、激活完成、服务可用四类结果应分别识别；当前产品只等候补文案的逻辑可能在欢迎页出现时超时，此为兼容性风险，不冒称已用真实任务复现，本轮不修改产品代码。

### 下一份已有成功窗口记录的重点

1. 获取该欢迎页实际 URL（报告去掉查询参数）、同一次进入前的 completion 响应、跳转链与最终准入字段。
2. 若用户正常继续，完整记录 Continue 的请求方法、路径或 tRPC 过程、输入字段名、HTTP、返回状态及随后页面；当前未授权本轮代点条款或执行付费。
3. 邀请分开确认“生成/展示本人码”“兑换准入码”“Network/协作邀请”，不能用照片接口或埋点替代。
4. 没有新网络记录时，上述 Continue 和邀请执行契约仍标为未确认，不重复开户试探。

✔ 通过：截图文案与公开翻译资源匹配、准入页公开资源补查和 tRPC 共享基址定位。

未确认：Continue 的真实接口、邀请执行接口及开户成功到欢迎页的同次完整链。研究范围没有扩大为注册、部署或产品补丁。

### 已找到的欢迎路由线索

`3vxjr-k8eo84u.js` 的路由追踪分类函数明确识别 **`/access/welcome`**；另一个链接分类模块把 welcome 与 invite、terms、verification、waitlist 一起识别为 /access 下的路径。此证据确认站点代码包含欢迎路由，但并未取得该路由的服务端准入判定或页面渲染组件，不能只按路径名认定截图一定位于此处，也不能由路由埋点推导 Continue 请求。

## 十一、从本机旧记录追溯成功注册

用户补充：约 2026-11-26 22:40，首次注册失败时提示地区未开放，后来使用香港、日本出口重新注册并进入成功页；候选账号是用户提供的三个 Gmail 地址。此观察作为当次事实记录，地区相关条件作为重要工作假设，不无故否定，也不据此推导所有香港/日本 IP 必然准入。

### 当前找到的本地记录

1. **Chrome 历史**：只读复制 Default、Profile 1、Profile 2 的 History，在北京时间 11-26 22:20–23:00 筛选 Muse 与认证域名。Profile 1 有 18 次访问，集中于 22:30 和 22:47；可见 `/access`、`auth.meta.com/oidc/`、`auth.muse.ai/aymh/` 和 `/aymh/redirect-cycle/`。未找到本时段 `/access/welcome` 历史条目。不存在该条目不证明用户未成功，也不能排除站点当时以其他路径显示相同内容。证据见 [本地访问历史摘要](evidence/muse-local-history-2026-11-26-2240.json)。
2. **Codex 本地操作记录**：在 11-26 的既有会话中命中候选账号 `a3360809309@gmail.com`，同一会话后续的浏览器可访问性记录明确出现“你已加入等候名单”“Muse 尚未在你的国家或地区开放”。这是可追溯的页面结果；不是完成 POST 的成功响应，也不是这次截图的欢迎页。会话工具输出时间为 `2026-11-26T04:59:04Z`（按 UTC 换算北京时间 12:59），与用户约 22:40 的记忆并非同一时间点，不能硬拼成同一次。文件名时间与记录 timestamp 也不相同，不能只按文件名断言操作时刻。
3. **候选账号关联范围**：另外两个候选邮箱在本次检查的 11-26/27 Codex 会话中未命中；三个地址在二代运行账号库和既有 Shifter 开发库的 accounts/task_logs 中均未命中。本次只读取 platform/email/status/时间元数据，不读取密码、Cookie、Token。未命中不代表账号不存在，旧注册可能没有由二代入库。
4. **额外 NetLog**：发现本地保留的 7 份 Chrome NetLog，文件时间在 11-29/30；尚未确认其事件覆盖 11-26，因此不作为这次成功证据。NetLog 即使有请求路径/状态，也未必保留响应正文，不能承诺还原全部 JSON。

### 当前能与不能恢复什么

浏览器历史和操作记录可以找回时间、页面路径、可见文案及部分账号关联，**不能自动补回未保存的 HAR 请求/响应正文**。目前没有找回这次成功的 register-completion 响应、邀请调用或欢迎页 Continue 请求。浏览器缓存若仍有公开脚本或页面残片，可用于后续组件分析；不解密浏览器凭证，不把缓存残片与其他会话拼成成功证据。

用户实际观测应保持三个结果的区别：“地区未开放”的官网提示、换出口后的成功页面、以及本地找到的另一条候补记录。明确到达欢迎页所需的完整服务端条件仍待同一账号/同一次链路证据；目前不将其缩写成“只要换成香港或日本 IP 就成功”。

## 十二、NetLog 新证据与注册全程的拒绝节点

### 1. 已找回一次完成接口 HTTP 200，但终点是核验页

本地 `chrome-netlog-2.json` 的事件时间按其 timeTickOffset 与单调 tick 合成，转为 Asia/Shanghai。记录范围为 **2026-11-30 00:00:53–00:06:01**。同一录制中：

| 时间（北京时间） | 动作 / 返回 | 证据结论 |
| --- | --- | --- |
| 00:01:11 起 | POST restart → 201 | 流程初始化有响应 |
| 00:01:45 起 | POST send-otp → 201 | 发码步骤有响应；不独立证明邮件送达 |
| 00:02:00 起 | POST confirm-otp → 200 | 验码步骤有响应 |
| 00:02:12.187 发出；00:02:17.541 响应 | **POST register-completion → HTTP 200，application/json** | 真实完成接口的非 403 返回已找到；不能只按 HTTP 判定其正文一定是最终开户成功 |
| 00:02:17.602 起 | POST auth.meta.com/hatch/session/bootstrap/ → 302 | 同一 NetLog 随后建立 Meta 会话 |
| 随后，同一导航 source 内 | GET auth.meta.com/oidc/callback/ → 302 → GET muse.ai/ → 307 | 可见连续重定向 |
| 00:02:24.204 导航；00:02:26.116 响应 | **GET /access/verification → 200** | 这次进入的是核验页，不是欢迎页 |

completion 的读取事件只留下 byte_count（压缩 216、过滤后 244），没有 bytes 正文。因此未恢复该 JSON 中的 registration_state、FRL 或其他状态，不能编造字段值。现有 `muse.ai.har` 的 bootstrap 起点为北京时间 **11-29 23:42:12**，与这里的 11-30 00:02:17 不同；两份材料不能当成同一次请求链。此前 SSR 的 waitlisted/ccv_required 也不能直接移植到这个新样本。

另外三份完整 NetLog 中可见四次 completion 403：11-30 00:07:13、00:17:00、00:26:08、21:56:09。仅凭 NetLog 响应头不能给没有正文的样本补上 registrationBlocked 类型。三个 snap 文件不是有效完整 JSON，本轮没有把解析失败当成无请求，也没有将其自动修补后冒称原始完整录制。

脱敏证据与文件哈希见 [NetLog 注册专项摘要](evidence/muse-netlog-registration-audit-2026-12-01.json)。新增记录扩充了成功/失败样本，但没有补出 11-26 的成功 HAR。

### 2. 从注册开始，各节点怎样失败或转入其他流程

下表按可证的步骤拆解；通用错误类型来自公开客户端错误映射，**没有绑定实录端点时不虚构其必然发生位置或 HTTP 码**。

| 节点 | 继续所需的已知条件 | 已知失败或分流 | 尚未公开的部分 |
| --- | --- | --- | --- |
| 初始化与会话 | 获取并沿用当轮 CSRF/流程状态，按返回 flow_state 展示下一步 | 客户端处理 authFlowExpired、csrfFailed、invalidRequest；也有恢复账号、关联披露等 flow_state | 服务端会话有效期、设备关联与风控全部规则 |
| 输入联系人 / 发码 | 地址提交成功；按真实 registration_state 继续 | send-otp 的 403 regionNotSupported 有明确代码分支；通用错误映射含 tooManyAttempts、otpSendFailed；可能进入已有账号/密码/2FA，而不是新建资料页 | 地区是如何由服务端综合出口/账号/输入判定、发送次数阈值、邮箱接受策略 |
| 收信 / 验码 | 实际收到当轮验证码，官网接受，返回允许继续的状态 | 本地收信超时只是未读到码；官网拒码要按实际响应。客户端支持 OTP、密码、账号选择、2FA 等不同路径 | 不能用“邮箱没收到”直接判邮箱被拒；也不能把验码 200 一律解释为新建号完成 |
| 姓名、生日、条款资料 | 前端姓名非空、生日格式/控件有效、最新条款准备完成；资料按当轮状态提交 | 客户端映射含 tosContentVersionMismatch、underage/underageRegistration、emailAlreadyInUse、phoneAlreadyInUse、registrationDisabled、registrationBlocked；具体发生位置依真实响应 | 年龄之外的服务端综合拒绝规则、地区/机器/IP 次数阈值 |
| register-completion | 读取实际返回，区分完成、后续步骤、检查或错误 | 已有 200 与多次 403；403 细因不能由状态码推定。断线/超时属于结果待确认，不能自动再开户 | 新找回的 200 缺正文，未知当轮具体字段 |
| 会话建立与回到 Muse | 若返回要求 bootstrap/回调，应完成该次会话衔接 | checkpointRequired、关联事务、缺少会话或身份恢复可产生不同路径；不能只看 302 判最终可用 | 哪条成功分支由哪个返回字段在所有版本决定，仍需实际完整成功响应 |
| 准入分流 | 由官网解析当次准入状态选择实际页面 | 已实录核验页与候补；客户端认识 activation、entitlement、session 的不同失效原因；欢迎路由 /access/welcome 存在 | **尚未取得选择欢迎页的服务端判定函数，无法给出字段组合的充要条件** |
| 欢迎页 Continue | 已到达用户截图页面，随后按用户正常操作记录执行 | 欢迎页本身不是账号被拒；按钮后仍可能进入设置/激活/其他步骤，具体以实录为准 | Continue 请求方法、业务过程与输入/响应仍未取得 |

### 3. 最终满足什么条件能到欢迎页：当前能给出的准确回答

已确认的结构是：**官网接受注册或已有身份的认证流程 → 建立当前身份会话 → 官网准入分流 → 欢迎页或其他页面**。但不能把这条结构写成“一组已查清的充分条件”。

- 用户观察支持“地区未开放提示与换香港/日本出口后成功”这一事实关联；因此地区是重点排查维度。没有同轮出口与完整响应时，不能宣称它是唯一因素，或规定所有香港/日本出口必然成功。
- 通过年龄要求和验码不代表必然到欢迎页。已有 HTTP 200 完成接口样本随后去了核验页，直接证明“完成接口 200 → 必到欢迎页”不成立。
- 不能要求 hasRedeemedInviteCode=true、isTosAccepted=true 或某个 waitlistStatus 值就断言足够。当前尚未取得这些字段选择欢迎页的代码，甚至不能证明所有注册都需要邀请码。
- 用户当前截图不含 URL/身份信息；公开代码认识 /access/welcome，只能将其作为候选路由，不能倒推截图的实际地址。

### 4. 本轮恢复范围与剩余阻塞

已检查三个 Chrome Profile 的普通缓存元数据入口（Default 459 个文件、Profile 1 35 个、Profile 2 85 个），没有找到可识别为 muse.ai 的缓存键或明文欢迎文案命中。这是当前普通缓存检查结果，不声称穷尽内存、无痕临时缓存、所有压缩残片或系统恢复空间；不以不可靠的碎片恢复扩大敏感资料读取范围。

用户已确认成功窗口早已关闭。当前可用三份 HAR、四份完整 NetLog、三份不完整 snap、普通访问历史、已保存公开脚本与截图，均未保留欢迎页渲染/准入判定模块或对应完整请求链。浏览器读取又曾因工具无法可靠确认当前 URL 被安全检查终止，本轮没有绕过该限制。

✔ 通过：找回一次 completion HTTP 200、明确其后核验页跳转；扩充四次 403 的时间记录；更正“只有两次失败响应”的样本范围与 Source Map 误提取说明。

未完成：欢迎页组件与实际入口、欢迎准入条件的完整判定、Continue 和准入邀请契约、11-26 成功账号与网络链的准确关联。需官网正式说明、已有完整成功记录，或后续用户授权的正常单次操作留存其中之一提供新增证据；不通过反复换身份/出口探测隐藏门槛。

### 5. 公开欢迎路由的最终边界复核

2026-12-01 分别匿名 GET `/access/welcome`、`/access/terms`、`/access/invite`：三者均返回 **401、application/json、35 字节**，正文 SHA256 相同，无可提取脚本引用，无重定向。此结果说明这些请求在匿名入口先遇到共同鉴权边界；**不能用同一 401 证明每个页面都真实存在，也不能据此取得各页面的服务端准入逻辑**。欢迎路由存在的依据仍是公开路由分类代码，而非这次匿名响应。

取证见 [公开路由边界复核](evidence/muse-public-welcome-route-boundary-2026-12-01.json)。本轮没有使用账号 Cookie、绕过登录、代点条款或注册。

按原目标逐项验收：

| 原目标 | 当前结果 | 缺口 |
| --- | --- | --- |
| 找到截图对应的真实页面组件 | 未完成 | 已匹配文案、找到候选欢迎路由；没有实际页面 URL 与渲染组件 |
| 从注册开始梳理拒绝节点 | 已完成公开可见部分 | 第十二节已区分初始化、发码、验码、资料提交、会话和准入；隐藏服务器规则仍未公开 |
| 确定进入欢迎页的必要和充分条件 | 受阻 | 无欢迎页同次准入快照、完整网络链或服务端判定代码；不能编造字段布尔组合 |
| 补齐成功链路 | 部分通过 | 已找回 completion HTTP 200 到核验页；没有到欢迎页的同次链 |

继续匿名抓同批脚本或猜测 tRPC 过程名无法补足此缺口。成功窗口已关闭，现有本地记录范围已核查；下一步需要新增的正常登录会话取证或官方说明。当前目标未完成，状态应为受阻，不能把静态分析报告写成真实成功链验收。

### 6. 恢复研究后的资源覆盖核对

本轮恢复后，重新扫描全部已下载脚本的真实动态依赖（剔除 Source Map），核对欢迎文案键、welcome 路由和点击事件的引用。两个尚未取得的具名动态资源已从父模块用途确认：`14cuw5kl40iwz.js` 属于电子表格解析 worker，`1tuk6u-4gxp2t.js` 属于 immutable/media 下的视觉 WASM 辅助脚本。它们不是已识别的欢迎页模块，不为凑数量继续下载。

当前欢迎页点击事件只找到枚举定义；文案键位于翻译字典，路由字符串位于导航/追踪分类。**没有定位到消费这些事件/文案的欢迎组件。** 因此既不能说公开依赖已包含成功页执行代码，也不能反过来断言欢迎页必然为纯服务端渲染。资源覆盖核对摘要见 [欢迎页资源覆盖](evidence/muse-welcome-resource-coverage-2026-12-01.json)。

要补足目标，无需再次创建账号：若用户后续正常登录其已有成功账号，可在登录前开始记录 Network，直到显示实际准入页面，保留对应 HAR 与 URL。登录后如果显示欢迎页，即可取得当前组件及准入分流；若显示候补/核验/主页，也应记录真实状态，不能把它改称欢迎成功。此为下一步取证建议，本轮没有登录、发验证码或点击条款。

## 十三、已有账号进入聊天界面的新证据

用户于 2026-12-01 提供当前登录截图，并明确账号为 `a3360809309@gmail.com`。截图来源：`D:/systemCache/codex-clipboard-eaaeff74-aa60-42c9-a7ac-1c6aeee8d8c2.png`。

截图可直接确认：

- 地址栏显示 muse.ai，标签标题为 Chat — Muse；当前呈现聊天内容、导航和邀请按钮，不是候补提示或欢迎页。
- 右侧 Muse 状态显示“已连接”。这证明页面当前显示连接状态，不冒称本轮已实际提交消息并验证回复。
- Network 列表可见多条 `check` 与 `session?vm_state=live` 返回 HTTP 200。截图只有短名称，没有完整请求 URL、方法或响应正文，不能补成已确认的接口契约。
- 浏览器未显示账号邮箱；该界面与账号的关联来自用户明确说明，不是从截图自行识别所得。

**更新结论：该账号曾在旧操作记录中显示候补，现在用户展示的会话已进入聊天界面并显示连接。** 两个时间点的变化成立，但中间何时完成准入、是否因地区/邀请/等待放量或其他因素改变，仍未由连续记录证明。当前截图不能补回注册当天的 completion JSON、欢迎页 Continue 请求，也不能证明系统所有功能正常。

当前 Network 的 Keep log 未勾选。应优先导出已有记录，再根据需要开启 Keep log 保留后续导航；不要先刷新清掉现有列表。只导出资料不需要退出登录、重建账号或兑换邀请。导出的原始 HAR 留在本机，解析时仅输出脱敏结构。当前聊天页记录可用于研究当前会话/准入检查与已加载模块；不能标为新注册全链。

## 十四、muse5.ai.har：已有账号的登录后会话实录

用户提供 `C:/Users/ls569/Downloads/muse5.ai.har`，关联账号由用户明确为 `a3360809309@gmail.com`；本节不从追踪 ID 推断账号。原始文件保留本机，不复制进仓库。脱敏摘要见 [muse5 会话核对](evidence/muse5-session-audit-2026-12-01.json)。

- 文件 955,816 字节，33 条请求；记录时间为 2026-12-01 **14:09:27.516–14:14:50.464（Asia/Shanghai）**。
- `POST /api/auth/check` 共 5 次，全部 HTTP 200，JSON 均为 `ok=true`、`outcome=validated`；响应确有 `access_token` 字段（不输出值）。只证明当前身份校验及该字段存在，不证明注册流程签发点、有效期或刷新协议。
- `GET /api/session?vm_state=live` 共 5 次，全部 HTTP 200；均为 `status=assigned`、`vm_type=hatch_vm`、`vm_state=UNKNOWN`、`vm_state_source=live`，`vms` 数组含 1 项。已分配实例与运行状态 UNKNOWN 应同时保留，不能改写为实例健康已全面通过。
- `POST /api/falco` 共 23 次，全部 HTTP 200；本节不公开其遥测正文，也不将其视为注册/邀请业务端点。

**本轮新增的确定结果：** 当前页面的身份检查通过，且会话返回已分配实例；结合第十三节聊天界面、已连接状态和本轮 UI 读取到的 11月26日 22:56 首条欢迎消息，支持用户此前成功进入产品的观察。欢迎消息时间不是账户创建时间的精确证明。

**此次没有捕获：** `/api/auth/native/`、register-completion、`/access/welcome`、欢迎页 Continue、准入邀请、注册后的跳转或页面脚本加载。33 条请求仅含上述三种路径，不能从中还原注册当日的成功 POST 或解释同机器多次注册被拒的具体阈值。没有实际提交聊天消息，因此新消息交互仍未验证。

状态：✔ 通过——新 HAR 解析、身份检查与实例分配证据核对；未执行——本轮注册、邀请、聊天提交；受阻——仅靠此文件还原欢迎页成功链和隐藏拒绝条件。未修改产品代码、运行数据库、凭证或服务。

## 十五、MuMu 安卓现有日志：候补到完全激活的连续状态

2026-12-01，用户报告同一模拟器先用本地出口注册，提示地区未开放并加入名单，随后启用 Shifter 日本出口、登录后进入产品。此为用户亲测的操作顺序；本轮只读日志与查看当前界面，没有重注册、切代理、提交条款或清理数据。

先检查 MuMu 9 份宿主日志，未命中 Muse 域名或注册端点。由既有配置确认 ADB 转发在本机 127.0.0.1:16384，连接后只读导出安卓现有 logcat 至进程内分析，未保存原始敏感日志。脱敏证据见 [安卓状态核对](evidence/muse-android-logcat-audit-2026-12-01.json)。

`HatchGatewayOwnership` 记录如下；时间为安卓日志显示值，本轮没有独立校准其时区：

| 12月1日时间 | 状态变化 | hasProvisionedVm | 普通话解释 |
| --- | --- | --- | --- |
| 16:58:33.163 | null → REQUEST_WAITLIST | false | 客户端进入申请候补步骤；不能把状态名当成某个已确认的 POST |
| 16:58:36.739 | REQUEST_WAITLIST → ALREADY_WAITLISTED | false | 客户端显示已在名单中 |
| 16:59:55.536 | null → ALREADY_WAITLISTED | false | 后续一次状态初始化仍显示候补 |
| 16:59:59.724 | ALREADY_WAITLISTED → DISCLOSURE_ToS | false | 从候补进入条款说明步骤 |
| 17:00:16.542 | DISCLOSURE_ToS → VM_PROVISIONING | false | 进入实例开通步骤 |
| 17:00:19.024 | VM_PROVISIONING → FULLY_ACTIVATED | true | 客户端报告完全激活，实例已开通 |

UI 同时看到约 17:00 的首次介绍、用户选择 Milo、Muse 回复确认名字，以及设置显示免费版。此次证据强于单纯 HTTP 200 或首页加载：**候补 → 条款说明 → 实例开通 → 完全激活**有同一日志来源的连续状态记录，且有真实交互展示。没有证明所有功能均可用。

边界：日志没有找到 send-otp、confirm-otp、register-completion、registrationBlocked 或欢迎路由，未取得 HTTP 正文、状态码和当次实际出口 IP。Shifter 日本切换的操作关联来自用户观察；不将客户端状态记录写成服务端地区判定函数，也不由此推出其他出口或账号必然准入。当前账号邮箱尚未核对，不与前面 Gmail 样本自动合并。

✔ 通过：安卓既有日志读取、候补到 FULLY_ACTIVATED 的状态链核对、当前聊天交互展示。未取得：安卓注册 POST 契约和欢迎页 Continue。后续优先正常浏览器取证：模拟器 Chrome 如启用可用的远程调试并提前开启 Network，可记录之后的导航/登录并导出 HAR；是否能调试该设备须现场确认。现有安卓 App 不保证提供 WebView 调试，也不能靠事后抓包补回已经结束的 HTTPS 正文。不为取证关闭证书校验或绕过应用证书保护。


## 十六、MuMu App 安装包静态还原：安卓开户和邀请接口

本轮新增只读 APK / DEX 分析，非旧 HAR 重复分析。安装包 `com.facebook.aura` 18.0.0.8.161；未触发真实注册或核验。完整报告和代码定位见 [安卓 App 接口还原](evidence/muse-android-apk-interface-audit-2026-12-01.md)，原始代码摘录见 [静态证据](evidence/muse-android-apk-interface-audit-2026-12-01.json)。

✔ 通过（静态确认）：安卓开户默认主机 `https://hatch-api.meta.ai`，POST JSON，四条路径 `/hatch/auth/start`、`/hatch/auth/send_otp`、`/hatch/auth/confirm_otp`、`/hatch/auth/register_completion`。默认主机允许 sandbox 重写，非成功现场主机实录。

✔ 通过（静态确认）：`AuraActivationRepository` 调用 POST `/hatch/waitlist/join`、GET `/hatch/tos_status`、POST `/hatch/accept_tos`、POST `/hatch/invite_code/redeem`。因此安卓邀请码兑换路径已找到；未证明此前成功依赖邀请码。这些请求走独立 `HatchHttpApi`，其主机未完整确认，不能套用开户主机。

✔ 通过（模型确认）：`AuthRegisterCompletionResponseJson` 包含 `abra_access_token`、`frl_access_token`、`refresh_token` 等字段；这更新了此前“没有安卓 Token 模型依据”的研究边界，但不是成功实录或可直接用于二代的凭证契约。

未执行：动态重放、正式注册、年龄核验和邀请兑换。未取得：此前成功 HTTP 正文、首次实例开通准确调用、全部必填字段及证明/会话契约、服务端准入的充分必要条件。`/hatch/provision_and_prepare_migration` 有迁移/降级调用，不能把它认作新号首次激活接口。

## 十七、2026-12-02：APK 契约与三份 HAR 联合复核

目标是让二代独立调用 App 的正常协议，App / MuMu 用于研究和对照。证据见 [模型、字节码与 HAR 时序](evidence/muse-app-contract-and-har-review-2026-12-02.json)。分析对象仍为第十六节同一 APK，SHA256 `076b644e92248b41c77b192422e5c73025642ff3acd2df1008c1f36348e78354`。

### 1. 时间与操作顺序

以下时间均为 2026-12-02 北京时间，由记录的 UTC 时间换算，文件名不是首条请求时间。

| HAR 文件 | 实际记录时间 | 编号 | 内容 |
| --- | --- | --- | --- |
| 00_40_35 | 00:41:09.730–00:43:44.707 | 1–49 | 43 CONNECT、2 POST、4 GET；混入 PC Chrome / Telegram，两个 POST 是 Telegram `/api`，未见 Muse 域名 |
| 00_47_43 | 00:47:57.805–00:48:53.636 | 50–100 | 51 CONNECT，包含 Hatch、Graph、Agent 及图片域名 |
| 00_53_22 | 00:53:25.285–00:53:36.084 | 101–114 | 14 CONNECT；用户明确报告该轮直接成功，包含两次 Hatch 连接 |

三份编号恰好覆盖 **1–114，无重复、无缺号**，支持连续采集顺序。第一份数组并未完全按编号排序。时间空档和 PC 混入意味着不能进一步证明是单账号一次注册的完整 HTTP 业务链。

成功轮 Hatch 连接为 **#108 00:53:29.385、#110 00:53:32.575**，可用于定位操作时间。CONNECT 是代理建立 HTTPS 隧道的记录，不能将这两条分别指定成验码和完成开户。后两份均无内部请求/响应正文，`status=0` 与 `time/timings=-1` 不代表实际业务失败或耗时。

### 2. 请求模型已补全

默认主机 `https://hatch-api.meta.ai`，四条均为 POST JSON，允许 sandbox 重写。

| 路径 | 序列化非 optional 字段 | 序列化 optional 字段 |
| --- | --- | --- |
| `/hatch/auth/start` | 无 | `id_for_aymh`, `device_id`, `waterfall_id` |
| `/hatch/auth/send_otp` | `contact_point`, `region` | `auth_state`, `registration_source`, `supports_xapp_two_factor_ntp_upsell`, `supports_ntp_upsell_account_choice`, `supported_landing_presentations`, `supports_meta_two_factor`, `silent_auth_capability`, `device_id`, `waterfall_id` |
| `/hatch/auth/confirm_otp` | `auth_state`, `otp_code` | `supports_account_selection`, `supports_muse_link_transparency`, `supports_reactivation`, `supports_inactive_account_labels`, `supported_disclosure_presentations`, `supported_ntp_upsell_disclosure_presentations`, `device_id`, `waterfall_id` |
| `/hatch/auth/register_completion` | `completion_handle`, `contact_point`, `region`, `date_of_birth` | `first_name`, `last_name`, `password`, `tos_content_version`, `device_id`, `waterfall_id`, `attestation`, `os_age_range` |

optional 仅指客户端序列化描述，不是服务器必填规则。共享 descriptor helper 补出的 `device_id` / `waterfall_id` 已计入，字段数分别为 3、11、10、12。

基础头确认有 `Accept: application/json`、`X-API-Version: 1.0.0`，正文类型 `application/json; charset=utf-8`；传入非空 token 时加入 Bearer 授权。统一 transport 可能增加其他头，尚未完整追踪。`postWithFamilyDeviceId` 等待 `AuraFamilyDeviceId.awaitFamilyDeviceId()`，但尚未确认 family ID 最终注入的位置。

### 3. 响应驱动的会话链

静态工作流程为：开始认证 → 发码 → 验码 → 解析凭证/挑战 → 满足资料与核验要求后完成开户 → 准入与激活。各请求与模型已有证据，但临时 token 的上游赋值、全部条件分支和动态更新仍需追踪；这不是同次成功 HTTP 实录。

- start 响应模型有 `access_token`、`id_for_aymh`。虽然字段为 optional，调用逻辑会对缺失 access_token 报错，不能将空 JSON 当成初始化成功。
- sendOtp 接受 `$tempToken`，响应包含 `registration_state`、`auth_state`、`password_login_available`、`flow`、`ntp_source_app`、`has_muse_account`、`password_copy`、`silent_auth`，应区分新用户和已有账号分支。
- confirmOtp 同样接受 `$tempToken`，解析 51 字段的 `AuthCredentialsJson` 并转为内部 challenges。包括 `completion_handle`、资料要求、`attestation_request`、`os_age_collection`、双因素、checkpoint、账号选择、重新激活等。HTTP 200 不等于这些要求已满足。
- registerCompletion 接受 `$completionHandle` / `$tempToken`；存在 attestationRequest 时调用正常 attestor。序列化 optional 不表示服务器允许省略证明。
- 完成响应模型包含 `abra_access_token`、`abra_user_id`、`frl_access_token`、`frl_account_id`、`refresh_token`。转换逻辑将空白 refresh_token 规范为 null；模型存在不代表必然签发或可以直接刷新。
- 开户凭证、候补、条款、实例开通与 `FULLY_ACTIVATED` 分开验收。第十五节旧日志不能与新 HAR 合并成同一次会话。

### 4. 验收清单与下一步

| 项目 | 状态 | 下一步或边界 |
| --- | --- | --- |
| APK 路径、方法及八个模型解码 | 通过 | 静态字段和序列化描述已保存 |
| 三份 HAR 时序与编号复核 | 通过 | 连续编号与成功轮时间锚点已确认 |
| 临时 token 上游、family ID 注入和完整请求头 | 未执行 | 继续追踪调用者与统一 transport |
| 动态挑战与证明依赖 | 未执行 | 确认正常生成机制和触发条件，评估独立客户端依赖 |
| 正常 POST 的契约验证 | 未执行 | 按 APK 方法、参数来源与会话顺序验证，记录业务响应 |
| 同次成功 HTTP 对照 | 受阻 | App HAR 目前只有 CONNECT；不因此停止可做的静态分析 |
| 激活主机、首次开通、刷新与下游可用性 | 未执行 | 逐项追踪、验证，不能用收到 token 代替 |
| 二代脱离 App 的全链路 | 未执行 | 初始化、认证、准入、凭证保存及后续可用性全部验证才算通过 |

## 十八、官方调用文档与 URL 返回内容实测

2026-12-02 北京时间约 01:27，本机匿名 GET 实测，不带账号 Cookie / Token。证据见 [URL 响应记录](evidence/muse-url-response-review-2026-12-02.json)。使用当前本机网络环境，未独立校验出口，不用于解释此前地区差异。

已阅读官方 [Graph API 概览](https://developers.facebook.com/docs/graph-api/overview) 与 [处理错误](https://developers.facebook.com/docs/graph-api/guides/error-handling)。官方明确有 GET 读取、POST 写入及访问令牌要求，并按 `type`、`code`、`error_subcode` 等诊断。**Graph API 并非整体不支持 GET，要判断具体 URL、方法和身份。** Graph 文档可指导调用和排错，但没有直接提供 Hatch 私有认证的完整契约。

| URL | 当前实际响应 | 解释 |
| --- | --- | --- |
| `https://hatch-api.meta.ai/` | 403 JSON；`Forbidden`，`Path '' is reserved and cannot be accessed.` | 根路径被保留，不代表子路径不可用 |
| `https://hatch-api.meta.ai/hatch/auth/start` | 405 JSON；`Bad Method`，`No path defined with the given http verb : GET.` | 本次 GET 方法未定义；POST 的独立依据来自 APK |
| `https://hatch-api.meta.ai/hatch/auth/send_otp` | 同上 | 应按发码 POST 契约继续分析 |
| `https://hatch-api.meta.ai/hatch/auth/confirm_otp` | 同上 | 应按验码 POST 与当前会话分析 |
| `https://hatch-api.meta.ai/hatch/auth/register_completion` | 同上 | 应按完成开户 POST、handle 和挑战分析 |
| `https://graph.facebook.com/` | 400；`GraphMethodException`，code 100 / subcode 33，`Unsupported get request`；附官方文档链接 | 此次根路径 GET 不受支持；没有提供注册端点，也不能推广为整个 Graph 不支持 GET |
| `https://graph.meta.ai/` | HTTP 500；`ABRAApiException`，code 190，`Invalid OAuth 2.0 Access Token` | 收到明确的令牌错误，须同时记录 HTTP 与业务错误；不能仅按 500 判为宕机，也未确认具体业务需要哪种 token |
| `https://agent.meta.ai/` | 跟随跳转后为 `https://muse.ai/`，200 HTML | 本次根地址最终落到 Muse 官网；HTML 含 Next.js 资源和构建信息，不是注册 API JSON。中间每一跳状态码此次未保留 |

四条 Hatch GET 正文哈希相同，未返回 Allow 头。405 本身不足以证明每条具体路径存在；POST 路径的依据为 APK，当前 POST 是否可执行仍需按正常契约验证。HAR 中的 Graph 域名仅提供连接记录，尚不能分辨它承担注册、配置、遥测或其他业务。

后续对照官方说明、APK 调用与实际响应推进。错误正文是诊断线索，不是停止分析的理由；方法、动态参数来源、会话和业务结果全部验证后，才称为完整复现。

## 十九、2026-12-02：独立客户端正常认证实测与缺口收敛

用户授权使用其提供的邮箱和验证码进行一次账号注册测试，并提供姓名与生日。下列为真实网络结果，不是模拟；前一阶段使用本机现有出口，随后按用户要求切换 Shifter。未将测试账号写入业务运行库。

证据：[初始化 POST](evidence/muse-start-post-diagnostic-2026-12-02.json)、[认证阶段实测](evidence/muse-normal-auth-diagnostic-2026-12-02.json)、[新增 APK 调用链](evidence/muse-registration-gap-findings-2026-12-02.json)。认证证据保留脱敏响应；临时客户端会话在缓存目录由 Windows DPAPI 加密保存，不能把加密文件当成可移植账号导出。

| 步骤 | 状态 | 实际结果 |
| --- | --- | --- |
| 匿名 POST start，正文 `{}` | 通过 | HTTP 201，返回非空 access_token / id_for_aymh，另有 password_encryption 和 tos。无需先运行 App 才能初始化 |
| 首次 send_otp，region=null | 失败 | HTTP 400，JSON Schema 明确要求 region 为 string。这补充了客户端模型不能独自证明服务器允许 null 的事实 |
| 修正 region=JP 后 send_otp | 通过 | HTTP 201，registration_state=otp_sent、flow=register、has_muse_account=false |
| 使用用户提供的验证码 confirm_otp | 通过 | HTTP 200，registration_state=proceed_to_completion、requires_birthday=true、requires_name=true，并返回 completion_handle / tos |
| 本次验码响应的设备挑战 | 通过 | 已核对响应顶层字段，没有 attestation_request、checkpoint_required 或 two_factor_required；仅说明该次响应没有要求这些挑战 |
| register_completion | 失败 | 改用 Shifter 日本出口后已提交，HTTP 403 registrationBlocked；完整结果见第二十节 |
| 准入、激活与凭证后续可用性 | 未执行 | 完成开户成功后再独立验收，不与创建账号混同 |

第一次诊断进程仅实现到验码，导致无法在原进程继续完成开户，随后补充完整提交步骤并重建会话。此额外发码属于测试工具衔接问题，不是服务器要求重复注册。第二个会话已发码、未验码，用户要求更换出口后停止；它不作为完成注册记录。后续凭证状态采用 DPAPI 保护，避免同类衔接问题再次导致丢失。

出口核对：本机当前网络查询返回日本东京、Amazon AS16509；这不能当成 Shifter。使用既有 `D:/systemCache/snow-shifter-dev-taskexit.db` 中的代理配置，在本次临时连接加入 country=jp 后，探测返回日本、KDDI AS2516。代理口令未输出，未改写已保存配置。注册客户端对 IP 查询与业务 POST 使用同一 requests.Session 和同一代理参数，且每步前检查国家及 IP 是否变化；探测仍不能证明供应商对所有目标始终使用同一出口。

本轮新增静态结论：

- `HatchTempTokenProvider.get` 调用 start，将 `HatchAuthStart.accessToken` 缓存为 session，保存 idForAymh；发码/验码/完成开户各调用者传递临时 Bearer。因此此前“临时令牌上游不明”的一项已补齐。
- `AuraFamilyDeviceIdProvider` 的 headerName 是 `X-FB-Family-Device-Id`，headerValue 从存储取出后转大写。已确认 provider 的输出位置，但不能据此断定所有 transport 都安装它，也不能认定所有端点都必须提供；本机最小初始化、发码和验码未主动添加此头而已通过。
- 正常 attestation 路径确实涉及 KeyStore PrivateKeyEntry 和 SHA256withECDSA 签名，不能当作普通固定字符串。但本次成功验码没有返回 attestation_request，故目前没有证据认为它阻塞该次注册；若后续响应要求挑战，再按真实条件处理。
- `AuraActivationViewModel` 后续根据状态调用 `fetchAndCacheExistingVm` 或 `leaseVmWithRetries`；创建身份与取得实例是独立步骤。尚未将其升级为已验证的首次开通 HTTP 契约。

当前差距已经从“接口能否调用”收敛为：Shifter 下同次初始化/发码/验码对照、完成开户实际响应、以及需要时的后续激活。不能再用 GET 405 或缺少 App HTTP 正文断言独立协议无法推进。

## 二十、Shifter 日本出口：完成开户真实提交结果

2026-12-02 北京时间，同一独立 Python 进程、同一临时 Bearer / auth_state / completion_handle 链，使用用户授权邮箱、验证码、姓名和生日进行正常注册。出口设置来自既有 Shifter 连接，本次 country=jp；没有将业务请求回退至直连。时间按 UTC 记录换算为 Asia/Shanghai。

| 时间 | POST 动作 | HTTP / 业务结果 | 状态 |
| --- | --- | --- | --- |
| 01:39:48.556 | start | 201，返回临时认证凭证 | 通过 |
| 01:39:49.586 | send_otp | 201，otp_sent / flow=register / has_muse_account=false | 通过 |
| 01:41:26.893 | confirm_otp | 200，proceed_to_completion，要求生日与姓名；返回 handle / tos | 通过 |
| 01:41:43.819 | register_completion | 403，Registration Blocked / registrationBlocked | 失败 |

四步前同进程代理探测均返回 `14.11.176.100`、JP、AS2516 KDDI CORPORATION；认证 POST 与探测使用同一个 requests.Session 和代理参数。此为客户端出口探测证据，不是注册服务器返回的来源 IP 回执。

完成开户正文包含 `completion_handle`、`contact_point`、`region`、`date_of_birth`、`first_name`、`last_name`、`tos_content_version`。handle 和条款版本取自该会话刚通过的验码响应；日期为用户提供生日的 ISO 格式，region=JP，姓名使用用户授权值。服务端 detail 仅为日文泛化“发生错误，请稍后重试”，没有给出字段错误、设备证明缺失、邮箱限制、IP 判定或冷却时长。

### 已排除和仍不能确认的内容

- 已确认接口可调用、发码成功、验证码被接受并进入新用户完成阶段。此次问题不是 GET 方法错误、收不到验证码，或拿登录分支冒充注册成功。
- 完成开户返回的是业务拒绝，不是此前 region=null 的 JSON Schema 错误。不能将其改称“缺少某个必填字段已经确认”，也不能仅凭泛化正文断言是 Shifter IP、邮箱或账号被拒。
- 当次验码没有返回 attestation_request；APK 也只在存在该请求时调用 attestor。因此不能将此次失败直接归咎于没有伪造设备证明，更不能为此捏造证明。
- 本次实现是按已知契约构造的最小独立客户端，尚不是所有 App 网络行为的完整复刻。APK 在构造完成请求时还读取 `HatchAttestationDeviceId.get()` 与流程 waterfallId，并由统一 transport 处理网络。本次未主动加入 device_id / waterfall_id 或 family-device provider 输出，存在客户端行为差异；但其是否影响这次拒绝没有证据，不能以改变标识反复提交来冒充已找出原因。
- password / os_age_range / attestation 是条件数据，不能仅因模型中有字段就强行填入。本次响应没有要求密码或额外年龄证明。

### 当前结论与后续缺口

**独立协议已真实走到完成开户，但最终开户未通过。** 接口契约存在与最终获准创建身份是两件事，当前不能承诺更换代理或补两个字段即可成功。注册失败后没有自动重复提交、轮换出口或扩大账号数量。

后续研究应继续沿合法客户端调用链核对底层请求构造，并优先对照用户已有成功 App 流程的实际 HTTP 字段/服务端诊断，而不是继续猜测隐藏门槛。现有 App HAR 的 CONNECT 只能提供时序，不能直接补出成功提交正文；APK 可补客户端行为，却不能恢复服务器当次拒绝依据。此次尚未拿到开户凭证，也未执行后续准入/实例开通，不能报告激活成功。

证据已追加到 [同次认证实测记录](evidence/muse-normal-auth-diagnostic-2026-12-02.json)，最终 outcome 为 registration=failed、failed_stage=register_completion。账号数据没有写入业务运行库；临时会话由本机 DPAPI 保护，供核对而不打印原始 token / OTP。

## 二十一、Shifter 路由独立复核与 App 环境差异

用户提出“实际可能仍走本机出口”，本轮改为检查底层 TCP peer 与 HTTPS CONNECT 目标，而不只读取代理配置。2026-12-02 01:45 北京时间只读 GET 复核，未再发码或提交开户。证据见 [socket 路由核对](evidence/muse-shifter-socket-routing-audit-2026-12-02.json)。

| 检查 | 实际结果 |
| --- | --- |
| 不设置代理，trust_env=false | IP Info 返回 13.159.223.97，JP，Amazon AS16509；没有 CONNECT tunnel_host |
| 显式 Shifter，trust_env=false | socket peer 为 168.144.246.248:443，连接主机 p.shifter.io；CONNECT 目标为查询服务 |
| 两个独立 IP 回显服务 | ipinfo.io 与 api.ipify.org 同时返回 14.13.84.96，前者定位日本 KDDI AS2516 |
| 显式 Shifter 访问 Hatch 根路径 | socket peer 168.144.246.248:443，proxy_host=p.shifter.io，tunnel_host=hatch-api.meta.ai:443，返回该服务的根路径 403 JSON |

因此本轮当前请求确实建立 Shifter 代理隧道，不能说“只是配置代理却仍直接连接 Hatch”。代理网关 IP 与住宅出口 IP 不同是该链路的实际结构。本轮住宅出口已经不同于 01:39–01:41 注册期间的探测 IP 14.11.176.100，说明不能把 sid 或 TTL 理解成永久固定出口；本轮没有人为轮换 sid 来再次提交注册。

历史边界：注册时业务 POST 使用显式代理 requests.Session，且每步前探测得到同一 14.11.176.100；但当时没有保存 POST socket peer，也没有注册服务器回显源 IP。本轮新 GET 的 socket 证据不能倒填为旧 POST 的独立现场证据，更不能证明代理供应商不会按目标采用不同出口。

用户另提出 App 与浏览器入口和设备环境可能不同。已核对本次 Python 直接使用 App 的 `/hatch/auth/...`，没有经过 Chrome，没有读取 Chrome Cookie 或 Profile，也没有使用网页 `/api/auth/native/...`。这排除了“实际仍在调用 Chrome 网页注册代码”的说法，但不代表已完整复现 App 环境：Python 的 HTTP / TLS 实现、默认 User-Agent、设备标识、waterfall、family-device provider 与 App Tigon 客户端存在差异。服务端究竟采用哪些信号、哪项造成拒绝，仍无证据。

继续静态追踪已确认 `HatchAttestationDeviceId.get()` 取 `AuraDeviceId.get()` 后转为大写；Tigon `resolvedHeaders` 合并请求头、授权、正文类型和长度，并按条件加入请求分析标签。以上是客户端构造证据，不授权将 MuMu 现有身份或设备绑定密钥复制成其他客户端身份，也不能认定更换设备标识即可通过服务器限制。后续应按正常客户端契约比较实际请求结构，避免以字段名推断隐藏拒绝规则。

## 二十二、怎样对齐 App：逐项差异与实施边界

本轮继续追踪真实调用参数、构造器默认值与序列化代码；没有再次发码、验码或提交开户。新增 [对齐研究证据](evidence/muse-app-alignment-research-2026-12-02.json) 包含 64 个方法摘录，不含 MuMu 私有设备标识、账号 token 或签名密钥。

### 1. 最明确的新差异：不能把发码 region 直接搬到完成开户

`NativeLoginViewModel$completeRegistration$1$result$1.invokeSuspend` 调用 `registerCompletion-jLovISM` 前将对应 region 的 v9 置零；调用参数顺序为 tempToken、handle、contactPoint、region、isoDate、firstName、lastName、encryptedPassword、tosVersion、attestationRequest、osAgeRange。该正常新用户分支传入 **region=null**。随后 wrapper、协程构造器和请求模型按该值传递，完成模型的 region 走 nullable 元素序列化。

之前 Python 将完成开户 region 固定为 JP，确实没有按这条 App 调用分支对齐。发码的 region=null 曾被服务器拒绝，不能将此规则推广到完成开户；这是两个不同请求模型。**是否输出 `region:null` 或省略 null，还要核对最终 JSON encoder 的 explicit-null 设置或成功 HTTP 正文；不能只看 descriptor 的 optional 标记。** 没有证据表明此前 JP 就是 403 的原因，本轮没有修改参数后再次提交测试。

### 2. 设备与流程标识是不同生命周期

| 项目 | APK 的实际行为 | 此前 Python | 对齐原则 |
| --- | --- | --- | --- |
| device_id | AuraDeviceId 从永久偏好 DEVICE_IDENTIFIERS/device_id 读取；不存在时生成 UUID.randomUUID 并保存；HatchAttestationDeviceId 返回大写 | 未主动提供 | 合法独立客户端应有自己的持久安装标识，同一安装持续复用；不每次请求重建，不复制另一安装的身份 |
| waterfall_id | adoptOrBeginFlow 保留已有 ID，否则生成 UUID.randomUUID；属于认证流程上下文 | 未提供 | 同一流程共用，按 App 的新流程/恢复语义更新；不是请求级随机值 |
| family device ID | 单独存储/同步，由 provider 输出 X-FB-Family-Device-Id | 未主动提供 | 先确认正常获取/同步契约和实际安装路径，不等同于 device_id，不任意拼一个值冒充 |
| temp token / auth_state / handle | 由正常服务器响应与临时会话管理器串接 | 已串接且验码通过 | 保留；不硬编码历史值，不将完成 handle 混到另一会话 |

因此不能将 device_id 解释为“Python 自动上传 Windows 硬件序列号”。已检查的脚本没有读取 Windows 硬件或 Chrome Profile；服务器仍能看到请求网络与 HTTP / TLS 客户端特征，但它是否据此拒绝尚未确认。

### 3. 能力声明要看有效默认值，不能机械补齐所有字段

confirmOtp 的 Kotlin 构造器默认四个 supports 布尔值为 true，两个 supported-disclosure 列表默认来自 DRAWN。对应序列化代码在 encode-defaults 未开启且字段等于默认值时可以省略。DRAWN 包含 dedicated_prose_screen 和 itemized_consent_screen；不等于该类的所有枚举值。

这纠正一个容易误判的方向：Python JSON 中没有这些键，不能单独证明它比 App 少声明能力，App 自己也可能省略默认值。应比较最终 JSON 与服务端响应分支，并仅声明客户端能实际处理的交互；复制 Android 能力而不实现其条款/账号选择流程不算对齐。

### 4. 新找到的 USDID 是条件依赖，不能当成普通请求头文本

`AuraUsdidHeaderProvider` 输出 X-Meta-USDID，读取 JWS 管理器的 cached-lite-token；`AuraUsdidMissingHeaderProvider` 在读取结果为空时返回字符串 1，否则为空字符串。JWS 管理器读取还受 enableTokenManager 功能开关影响。依赖注入工厂中确有这些 provider 的创建分支，但创建分支不等于认证请求一定携带它们。

关联 `AuraUsdidStefiTransport` 的默认服务为 https://api.accounts.meta.com，也可 sandbox 重写。这是设备令牌相关传输的主机，**没有证明它是替代四条 Hatch 认证接口的新注册入口**。

仍未确认：这些 provider 的实际注册/域名作用范围、该 MuMu 会话运行时是否启用、Lite token 的完整正常签发链，以及完成开户服务器是否要求它。不能在缺少这些证据时宣称 USDID 必填，更不能将另一安装的签名令牌或密钥复制到 Python 来试图解除拒绝。

### 5. 网络一致性与验收顺序

App 使用 Tigon，Python 使用 requests；User-Agent、HTTP 协议协商、TLS 与默认头不相同。改成 Android User-Agent 只能改一个字符串，不能把 Windows 进程变成 Android，也不能建立真实设备签名依赖。当前不以浏览器/设备伪装或签名重放作为解决方案。

具体推进顺序：

1. **先修正契约表达。** 按每个端点分别核对 nullable / optional / encode-defaults、region 来源、条件字段与响应驱动状态；同一客户端持久安装 ID 与流程 ID 不能混用。当前已完成静态差异核对，编码及回归未执行。
2. **补齐可审计的网络证据。** 若之后再次正常测试，在每个实际业务请求的 response 仍打开时记录代理 TCP peer、CONNECT 目标、时间和响应状态，而不是事后用另一 GET 替代；记录请求头名、正文结构及 cookie 变更，凭证值保持脱敏。当前已有 socket 只读核对，旧 POST 连接不能追溯补造。
3. **对照真实 App 的正常成功样本。** 优先利用已有完整记录；只有 CONNECT 时，不足以比较最终头与 JSON。本轮没有以关闭证书校验、导出设备密钥或改变账号/设备身份来补足该缺口。
4. **若正常协议依赖 Android 绑定证明。** 独立 Python 能否完成签发必须单独验证正常受支持的机制；若确实需要 Android 的绑定环境，就不能仅靠补 HTTP 字段承诺彻底脱离 App。是否触发此条件目前未证明，不能提前说一定可行或一定不可行。

| 本轮研究项 | 状态 |
| --- | --- |
| 完成开户 region 调用差异定位 | 通过 |
| device_id 生成/保存与 waterfall 生命周期定位 | 通过 |
| confirm 能力默认值及序列化省略规则 | 通过 |
| USDID provider、缓存读取、开关和相关服务主机定位 | 通过 |
| USDID 对本次认证链的实际强制性 | 未执行 |
| 最终 JSON 的 explicit-null 配置与 App 成功 HTTP 精确对照 | 未执行 |
| 对齐后的独立客户端实现与注册复验 | 未执行 |

当前结论：已经有具体可修正的请求差异，不能再只说“环境没对齐”；但没有证据将 403 精确归因到其中某项。先落实契约与可观测性，再以正常单账号流程验证，不能将补字段、复制设备信息或更换 IP 本身作为注册成功保证。

## 二十三、深入追踪：哪些发现能直接用于实现

本轮只做本地静态分析和离线结构核对，没有发出新的认证请求。证据见 [JSON 配置与编码器](evidence/muse-app-json-semantics-2026-12-02.json)；可复用的结构样本见 [App 请求结构样本](evidence/muse-app-request-shape-fixtures-2026-12-02.json)。样本含占位符，不是可直接提交的账号请求，也不表示独立 Python 已实现 Android 的所有交互能力。

### 1. JSON 配置已从“待确认”推进为确定

追踪链为 HatchJsonKt → HatchJson 配置 lambda → DcH builder → DcF 创建 DcG → DcG.toString 的具名字段映射 → 实际 nullable encoder。不能仅靠混淆变量名推断选项。

| 配置 | 确认值 | 直接影响 |
| --- | --- | --- |
| encodeDefaults | true | 默认布尔值和默认能力列表也会序列化 |
| explicitNulls | false | nullable 字段为 null 时不输出键，即使其 descriptor 标为非 optional |
| ignoreUnknownKeys | true | App 解码时容忍新字段，不代表可忽略业务挑战 |
| coerceInputValues | true | 属于 JSON 解码兼容设置，不等于可将错误参数改成任意值 |

DcH.A0A / A0B / A0C / A08 分别映射到 encodeDefaults / explicitNulls / ignoreUnknownKeys / coerceInputValues；App lambda 将其设为 true / false / true / true。DcT.AAT、DcV.AAT 均在值为 null 且 explicitNulls=false 时跳过输出，形成编码行为的独立代码证据。

**对上一轮说法的精化：** 该新用户完成开户分支的 region 最终应当省略，不是发送 `region:null`。此前 Python 发送 `region:"JP"` 是确定差异，但不是已确定的拒绝原因。发码仍按其独立契约提供实际 region 字符串。

### 2. 能力字段确实存在可利用的契约差异

第二十二节对“默认字段可能省略”的讨论是配置尚未定位时的条件判断；现在确认 encodeDefaults=true，Android 实际会输出默认值。本次解码的 confirmOtp 分支四个 supports 字段为 true，两个 disclosure 列表为 dedicated_prose_screen、itemized_consent_screen。发码的 supported_landing_presentations 默认 DRAWN 仅有 neutral，而不是 standard、neutral 全部枚举值。

此前 Python 验码仅发送 auth_state / otp_code，没有按此 App 结构声明能力。服务器可能因此选择不同的条款呈现或账号交互，但当前响应记录不足以证明这造成拒绝。**可以利用这些发现完善状态机和请求契约；只有对应界面/确认流程实际支持时才声明该能力。** 不能先写 supports=true，再忽略服务端返回的选择、条款或核验步骤。

### 3. “没有 attestation_request”不能排除其他设备令牌

开户请求内的 attestation 与底层 X-Meta-USDID 是两套组件。前者由验码返回的 attestation_request 决定是否生成；后者由网络层 provider / JWS 缓存管理器供给。此前验码未返回 attestation_request，只能排除该次响应显式要求开户 attestation，不能据此推出底层没有设备令牌。

JWS 管理器先查看进程内已存在的非空令牌；没有时才判断 enableTokenManager，并查询 cached-lite-token。故“功能开关关闭就绝对没有头”也不能由当前方法单独成立。AuraUsdidConfig 的 headerDomainAllowlist 初始化为空集合，已用该集合类 size=0 / isEmpty=true 独立核实；但其消费逻辑尚未建立，空集合可能有不同语义，不能解释成所有域名都启用或全都禁用。

这些信息可用于正常依赖调查和解释为什么只复制公开 JSON 不一定完整，不能用于把 MuMu 的签名令牌、私钥或设备绑定身份直接移植到 Python。完整正常签发协议、认证域名作用范围和本次运行时状态仍未确认。

### 4. 可利用性分级与当前实施结果

| 发现 | 能否用于实现 | 当前结果 |
| --- | --- | --- |
| JSON 默认值/null 规则 | 可以，直接用于端点序列化 | 通过：代码映射与 encoder 行为核对；离线样本已写入 |
| 完成开户 region 应省略 | 可以，修正该分支构造 | 通过：样本已按 App 分支省略；网络复验未执行 |
| 临时 token、auth_state、handle、当前条款版本 | 可以，按同次响应驱动 | 通过：此前独立客户端已走到验码与开户提交 |
| 持久安装 ID / 单流程 waterfall | 可以，建立合法客户端自身生命周期 | 静态通过；实现未执行，不能当作规避拒绝的身份轮换机制 |
| 条款/账号选择能力 | 可以，但需要实际实现相应交互 | 静态通过；Python 的完整交互状态机未执行 |
| USDID / family ID / Android 证明 | 仅可按正常签发与绑定机制调查 | 受阻：没有足够运行时/协议证据确认独立生成依赖，不以伪造或重放代替 |
| 改 UA、复制模拟器身份、复制 TLS 特征 | 不能当成可验证的修复结论 | 未执行；无证据表明这样会消除 registrationBlocked |

本轮交付的是可用于实现审查的字段结构与编码依据，业务注册客户端仍未改造成完整版本。原失败会话不重放完成请求，不继续换标识/换出口试探拒绝规则。若要继续实现，应先把正常状态机、字段语义、显式代理与每次业务请求连接证据做好；遇到服务器要求的设备绑定能力，则按受支持机制处理。**这些发现能减少此前客户端的契约差异，但不能保证服务器允许完成注册。** 后续基础客户端实现见第二十四节，本节保留研究阶段状态。

## 二十四、结合昨晚实测与第 22、23 节的代码迭代（2026-12-02）

新增 [App 基础客户端](../platforms/muse/app_protocol.py) 与 [隔离测试](../tests/test_muse_app_protocol.py)。该客户端可供代码调用，尚未接入 `MusePlatform.register()` 或页面执行器；现有产品仍走浏览器，不将未经真实验收的路径静默启用。

### 发现与实现核对

| 来源 | 已落实行为 | 状态 |
| --- | --- | --- |
| 第 20 节昨晚最后开户 403 | `registrationBlocked` 为不可重试终态；不将错误泛化归因为 IP、语言或年龄 | 通过（代码/隔离） |
| 第 21、22 节实际业务路由证据不足 | 必须提供可解析代理，每个 POST 显式传入代理，关闭环境代理继承、重定向和传输自动重试；在响应关闭前读实际连接 host、CONNECT 目标和 socket peer | 通过（替身连接测试）；现场证据未执行 |
| 第 22、23 节完成开户 region | 发码保留实际 region；新用户完成开户省略 region，不把 JP 或 null 搬入完成请求 | 通过（代码/归档契约比对） |
| 第 22 节标识生命周期 | 调用者提供自身持久安装 ID 和本次 waterfall；四步复用，device_id 大写；库内不重建或轮换标识 | 通过（代码/隔离）；产品持久化接入未执行 |
| 第 23 节 encodeDefaults / explicitNulls | 顶层 nullable 为 None 时省略；保留 false、空列表和空字符串；发码与验码显式发送本客户端能力 | 通过（代码/隔离） |
| 第 23 节能力与条款 | 能力默认 false/空列表，避免冒称 Android 完整能力；必须确认本次响应条款版本。遇证明、年龄采集、额外同意、账号选择/恢复等交互立即停止 | 通过（代码/隔离）；额外交互处理未执行 |
| 临时 token / auth_state / handle | 按同一会话响应串接，错误顺序不发请求；当前条款仅返回深拷贝，调用方不能改写内部版本 | 通过（代码/隔离） |
| 不重复开户 | 完成提交后超时、非 JSON、重定向、429/5xx 或凭证缺失均保留结果未知终态，禁止再次 complete | 通过（代码/隔离） |
| 成功边界 | 四个非空凭证仅标记 `credentials_received`；空白 refresh_token 归一 None，不当作激活、候补或聊天可用 | 通过（代码/隔离）；真实恢复与准入未执行 |
| 第 22、23 节 USDID / family ID | 未拼造请求头或复制 MuMu 绑定身份；正常签发、同步、域名范围及服务端必要性仍需证据 | 受阻（协议/运行证据不足） |

连接诊断只保留字段名、时间、状态和连接元数据，不保留邮箱、验证码、token、handle 或代理认证。诊断私有 API 失败仅标记不可用，不抹掉已收到的业务结果。TCP peer 仍是代理网关证据，不表示注册服务端看到的住宅出口；没有把新证据倒填到昨晚的 POST。`checkpoint` 供上层接入停止与现有 TTL 检查；基础库自身不承诺代理 TTL 或出口稳定性。

### 验证与尚未完成项

在项目 `.venv` 运行以下定向回归，`tests/conftest.py` 在导入业务模块前创建独立临时数据库：

```text
python -m pytest -q tests/test_muse_app_protocol.py tests/test_muse_registration.py tests/test_muse_review_fixes.py tests/test_muse_predeploy_fixes.py tests/test_muse_codex_second_review.py
64 passed, 1 warning in 0.95s
```

其中新客户端 34 项，既有 Muse 回归 30 项；警告为已有 Starlette/httpx 弃用提示。没有访问官网、发送验证码、重放原失败会话、修改运行数据库或部署服务。

| 后续验收 | 状态 |
| --- | --- |
| 公共任务/邮箱/条款交互/安装 ID 存储接入 App 协议 | 未执行 |
| 新实现正常单账号全链及每个业务请求现场路由 | 未执行 |
| USDID 正常依赖、family ID 同步与域名范围 | 受阻 |
| 403 根因、完整成功契约、刷新/会话恢复、准入与激活 | 未执行 |
| 部署与真实页面保存/刷新验收 | 未执行 |

当前实现消除了已确认的请求差异并限制未知结果重提；**没有证明 registrationBlocked 已解决，也没有将此轮隔离测试算作真实注册成功。**

## 二十五、新客户端单账号真实注册成功（2026-12-02）

用户在代码迭代后要求实测，并提供了本次邮件验证码。实测调用仓库 `MuseAppClient`，不是原浏览器执行器，也不是通过 MuMu 点击提交。采用此前授权的同一邮箱和资料，只测试一个账号，不自动重试。脱敏证据：[四步业务连接与结果](evidence/muse-app-client-live-20261202T035000Z.json)。

| 阶段 | 请求发起时间（Asia/Shanghai） | 实际结果 |
| --- | --- | --- |
| start | 11:50:02 | 201，临时会话建立 |
| send_otp | 11:50:05 | 201，客户端校验 flow=register、has_muse_account=false、otp_sent |
| confirm_otp | 11:52:33 | 200，proceed_to_completion，收到 handle 与条款；没有触发客户端已列明的额外交互 |
| register_completion | 11:52:35 | **201**，收到非空 abra_access_token、abra_user_id、frl_access_token、frl_account_id 及 refresh_token |

最终响应另含 account_id、expires_in。普通诊断仅保存响应字段名和凭证存在布尔值；客户端按凭证白名单提取。凭证与可恢复会话保存在仓库外本机 DPAPI 加密文件，没有写入证据正文、输出包或现有账号运行库。`credentials_received` 表示本次开户成功取得凭证，不表示账号已激活、已获候补准入或聊天可用。

### 对第 22、23 节的现场验证

- 完成开户的实际请求字段中不含 region，发码仍带实际 JP。四步复用本客户端自己的持久安装标识和同一个 waterfall。
- 发码与验码显式发送 false/空列表能力声明；没有冒称 Android 完整交互能力。这组参数在本次正常新用户分支可以完成注册。
- 没有主动添加 X-Meta-USDID、X-FB-Family-Device-Id 或复制 MuMu 证明/密钥，仍取得开户 201。**因此它们没有阻止本次客户端完成开户；不能外推为所有安装、账号或后续激活均不需要。**
- 与昨晚失败样本同时存在参数、标识、网络与时间差异，本次不是单变量对照。不能把成功唯一归因于省略 region，也不能宣称已确定原 403 的原因。

### 网络、恢复与验收边界

发码前出口探测为 **222.7.79.11 / JP / AS2516 KDDI CORPORATION**。四次实际业务响应均记录到 p.shifter.io 和 hatch-api.meta.ai CONNECT 目标。前两次 TCP peer 为 178.128.52.9:443，后两次为 168.144.246.248:443；这些是代理网关，不是服务端观察到的住宅出口。

首个脚本因标准输入关闭而退出，未重新发码；收到用户验证码后，从 DPAPI 恢复同一 token、auth_state、设备/流程 ID、原派生代理与原截止期限继续。恢复前检查原 180 秒期限；验码与开户均在期限内发出。恢复会新建 TCP 连接，因此网关不同不足以证明出口改变。尾部住宅出口探测因剩余安全时间不足而未执行，不宣称完成首尾 IP 一致性验收。

| 验收项 | 当前状态 |
| --- | --- |
| 新 App 客户端单账号四步真实开户 | 通过 |
| 四次实际业务请求代理连接元数据 | 通过 |
| 收到并加密保存 refresh_token 与开户凭证 | 通过；刷新与账号使用未执行 |
| 相同会话中断后继续，未重新 start/send_otp | 通过 |
| 全程住宅出口一致性 | 未执行完整验收，仅有首部探测 |
| 公共页面/邮箱自动收码/账号落库接入与刷新 | 未执行 |
| 候补、激活、聊天、凭证刷新与部署 | 未执行 |

**结论：独立 Python App 协议已在这次授权测试中真实完成注册。** 后续应围绕已有成功账号验证恢复与准入、接入产品任务，不重复注册该邮箱。

## 二十六、年龄核验来源、APK 状态机与分维度结果（2026-12-02）

用户报告换浏览器和 IP 登录后出现“验证年龄”页面，截图提供信用卡或 Instagram/Facebook 核验入口。该观察确认**这次登录要求年龄核验**，不证明已核验失败、生日填错或 IP 是唯一触发因素。此前“加入等候名单”截图仅能确认存在加入入口，不能当成已加入候补。截图与开户 JSON 是不同来源，不能互相冒充。

07 第二节的年龄状态来源是旧 HAR `/access/verification` 中的真实 SSR 对象 `ccvStatus=ccv_required`；第五节 underage/underageRegistration 等规则来自客户端错误映射，未在本次开户实录中出现。这些不是根据生日或信用卡输入框推测的规则。

### APK 独立复核

证据：[带类名、DEX、指令偏移与源码摘要的复核](evidence/muse-age-gate-apk-review-2026-12-02.json)。

1. `ActivationState$Companion.isAgeVerifiedRequired` 在 0x00–0x1c 将当前 `ageConfirmationStatus` 与 `LX/BDp.A03` 比较，再读取 `HatchUtil.isAgeVerificationEnabled()`。`BDp.<clinit>` 的 0x38–0x48 确认 A03 是 **NOT_REQUIRED**；另有 CCV_REQUIRED、BLOCKED 与未知枚举。该判断不计算出生年份；非 NOT_REQUIRED（包括未明确状态）在开关启用时也可能进入要求核验的分支。运行时开关值尚未读取。
2. `getCurrentActivationState` 在 0x74–0xfc 先处理候补、邀请码、地区、无访问权、NDA、BLOCKED 等分支；到 0xfc–0x104 才返回 AGE_VERIFICATION。它说明**页面有选择顺序，先显示候补不等于年龄已核验**。这是所分析 APK 的客户端顺序，不能直接套成网站或服务端完整规则。
3. `AgeVerificationState` 单独定义 NOT_REQUIRED、REQUIRED、PENDING、CONFIRMED、FAILED_RETRYABLE、FAILED_FINAL、NOT_SUPPORTED；这与 Web `ccvStatus` 不是同一枚举。`AgeVerificationStatusResponseJson.toDomain` 按 state 和 methods 解码，SELFIE / ID 是该接口声明的方法，不能当成网站全部方法。
4. `AgeVerificationClient.status-IoAF18A` 在 0x72–0xb0 发出只读 GET；从原 DEX 静态字段值确认路径是 `/hatch/age_verification/status`。CCV 的信用卡流程另有 `/hatch/checkout/init` 等业务，不能混成发码或开户步骤；本轮没有提交支付、信用卡、自拍、证件或账号关联核验。
5. 注册阶段的 `date_of_birth`、服务器可选要求的 `os_age_collection` / `os_age_range`、注册后 ageConfirmationStatus 是不同契约。此前客户端按 `1990-01-01` 构造生日，本次成功验码未返回 os_age_collection；没有证据支持主动伪造 OS 年龄结果，也没有证据证明缺该字段导致后续核验。

**实际代码缺口：完成开户后只保留凭证，没有继续读取准入状态。** 这是后处理尚未接入，不能把它误写为生日已经填错或注册失败。

### 本轮实现与验证

新增 [状态解释模块](../platforms/muse/account_status.py)。`MuseAppClient.complete()` 继续按原接口返回凭证，同时新增不含凭证的 `registration_result`：注册 created/unknown、凭证 received/unconfirmed 与 access 快照分开。快照分别记录年龄核验、候补、地区门控、条款、激活、Hatch 权限、VM 与聊天，支持并存；缺字段为 unknown，不从 token、HTTP 200、access=true 或 VM 存在推断聊天可用。

SSR、App 原生年龄状态和用户页面观察分别标注来源、观察/记录时间和调用方提供的非敏感上下文；不合并其他账号或其他出口的旧状态。截图中的“需要核验”与“核验被拒”、候补“可加入”与“已加入”分别编码。服务端新枚举保留 unknown，严格检查布尔值类型。

定向六文件回归 **91 passed，1 条已有弃用警告**，包含状态解释 27 项及原 64 项回归；测试使用临时数据库、不访问官网。产品页面/任务保存接入未执行。用户另授权新的 `…31` 邮箱做一次正常测试，复用自身持久安装 ID，新建 waterfall 与本轮代理 sid，不复用 `…30` 的 token、auth_state、handle 或验证码；真实进展以单独证据文件为准。

## 二十七、新邮箱注册及真实年龄/准入状态复验（2026-12-02）

用户明确授权新邮箱 `…31`，不复用 `…30` 的注册会话。第一条新流程仅完成 start/send_otp，收到验证码时已超过原 180 秒期限，**本地停止，未发 confirm 或完成开户**；证据 [期限停止记录](evidence/muse-app-client-live-20261202T040821Z.json)。随后为人工供码诊断单独派生 900 秒连接，未修改已保存的全局代理配置，也没有在旧流程中途换 sid。新的 waterfall、代理 sid、临时 token/auth_state/handle 独立；同一客户端的永久 device_id 保留。用户确认最新收到的验证码，即使与上一封数字相同，也由当前服务器流程验证，不据此推断验证码可跨会话复用。

### 真实结果

证据：[开户、状态查询与首尾出口](evidence/muse-app-client-live-20261202T041734Z.json)，脱敏结构样本：[原生准入字段](evidence/muse-app-native-status-fixture-2026-12-02.json)。

| 项目 | 实际结果 |
| --- | --- |
| start / send_otp | 各 201，当前新用户分支 |
| confirm_otp，12:18:02 发起（Asia/Shanghai） | 200，进入完成开户 |
| register_completion，12:18:04 发起 | **201**，完整开户凭证和 refresh_token 已加密保存 |
| GET /hatch/activation_statuses | **200**，已读取当前账号服务端准入对象 |
| GET /hatch/age_verification/status | **200**，state=REQUIRED、methods=[]、retries_left=3 |
| 发码前与状态读取后出口探测 | 均为 218.41.92.99 / JP / AS2527 Sony；仅证明两个探测时点相同 |

### 查询鉴权错误与修正证据

首次状态诊断脚本误用 frl_access_token 作 Bearer，两个只读 GET 都返回 401；没有把它判成年龄失败、凭证全无效或注册失败。逐寄存器追踪确认：

`NativeLoginViewModel` 的完成登录路径在 0x1ea–0x216 依次传 FRL token/account ID、Abra user ID/token、refresh token → `AuraSessionManagerImpl.applyLoginLocked` 0x4c–0x62 将 FRL 留在独立安全存储，将 **Abra user ID/token** 传给 buildLoginSession → buildLoginSession 0x12–0x1c 进入 AHE/AHA → `SessionSnapshot` 读取该会话 token → `AuraStefiClient.execute` 使用该 Bearer。

修正为 **abra_access_token** 后，对同一账号、原代理与同一路径各正常重查一次，均为 200。此处确认的是后处理脚本用错 token 的问题，不是生日提交有误；未重新开户，未切换身份或绕过核验。两次 401 和后续 200 均保留在证据中。

### 当前账号多维状态

| 服务端字段 | 本次值 | 解释 |
| --- | --- | --- |
| ccv_status | ccv_required | 需要年龄核验，不是年龄不足或核验已失败 |
| age-verification state | REQUIRED | 原生年龄核验接口独立确认需要核验 |
| age_verification_methods（准入接口） | CREDIT_CARD、FACEBOOK、INSTAGRAM | 此会话提供这些核验方式 |
| age endpoint methods | [] | 该自拍/证件接口未列出方法，不否定准入接口的信用卡/关联账号入口 |
| age endpoint retries_left | 3 | 仅原样记录服务器字段；本轮没有提交核验 |
| is_in_geoblocked_region | false | 此准入快照未处于地区封锁 |
| has_hatch_access | true | 访问权维度为 true，其他条件仍未完成 |
| waitlist_status | null | 没有明确候补状态，不标“已加入”或“无需候补” |
| has_completed_hatch_activation | false | 激活未完成 |
| has_provisioned_vm | false | 尚未开通 VM |
| is_tos_accepted | false | 准入条款尚未接受；与开户提交了 tos_content_version 分开记录 |
| enable_native_ccv | false | 本次开关原值，不推断“不需年龄核验” |

这说明本次日本出口下**开户成功后仍确实要求年龄证明**，与用户看到的年龄页相容。不能据此判定生日格式错、IP 唯一触发或某一注册参数必然导致核验。页面准入分支和服务端年龄要求必须分开看。

### 写回代码与验收

- `classify_native_activation_status` 按本次真实 snake_case 字段映射；不把 Web camelCase 解析器直接套到 App 响应，也不混用两种 methods 列表。
- `MuseAppClient.read_activation_status()` / `read_age_verification_status()` 明确使用 Abra、原显式代理、deadline checkpoint、禁用重定向与自动重试。每次查询独立保存到 `registration_result.access_observations`；401、非 JSON、超时均不覆盖注册成功结论或再次开户。
- 六文件定向回归 **96 passed，1 条已有弃用警告**，覆盖真实状态样本、Abra 鉴权、查询失败保留已开户状态、缺凭证不发查询。网络实测来自前述诊断脚本，新增产品方法由隔离替身验证；公共页面、任务保存和部署仍未执行。

本次没有提交信用卡、关联 Facebook/Instagram、自拍或证件，没有激活 VM、发起聊天或重新注册 `…30`。后续应接入已有账号的准入/条款与正常年龄证明流程，不能通过再次开户替代。


## 二十八、用户指出正常 App 无额外年龄核验后的资料复核（2026-12-02）

**验收结论：尚未复现用户观察到的正常 App 注册结果。** 第二十七节的 201 和凭证只证明开户；额外年龄核验原因仍未定位，不能据此宣称完整 App 流程已经对齐。用户的 App 现场观察保留为该次结果，不能外推所有账号都无需核验。

证据：[资料与 APK 对照](evidence/muse-birthday-input-recheck-2026-12-02.json)。本轮只做本地复核，没有发新验证码、重注册或修改现有账号资料。

| 核对项 | 证据与结论 | 状态 |
| --- | --- | --- |
| 31 诊断脚本输入 | `app-client-live-resume-31.py:73` 使用 first_name=qiu、last_name=xue、`date(1990,1,1)` | 通过（代码输入） |
| 协议生日构造 | `complete()` 用 `birthday.isoformat()` 写入 `date_of_birth`，结果为 `1990-01-01` | 通过（构造逻辑） |
| APK 生日顺序 | `NativeLoginBirthdayKt.birthdayDigitsToLocalDate` 解析 UI 的 MMDDYYYY，再由 `parseBirthday` 调用 LocalDate.toString() 生成 ISO 日期；UI 数字顺序不能直接作为接口格式 | 通过（静态契约） |
| 服务端保存的生日 | 旧诊断只保存请求字段名，没有最终正文或服务端资料回读 | 未执行（未独立确认） |
| Android 能力对齐 | Android confirm 默认四个 supports=true、两组 disclosure 列表非空；当前 Python 为 false/[]；landing 默认也不同 | 失败（尚未完整实现） |
| OS 年龄采集 | ViewModel 按 osAgeCollectionRequested 条件执行，不是每次注册都调用；当前无证据说明应主动补交 OS 年龄值 | 通过（条件调用核对）；真实分支未执行 |
| 无额外核验的正常结果 | 31 两个服务端接口明确返回需核验，与用户正常 App 观察有差异；未完成因果对照 | 未执行（目标未达成） |

目前没有发现生日格式或年月日顺序错误，但不能声称已回读确认服务器存值。能力和后处理差异真实存在，尚无证据证明哪个导致 CCV；因此本轮没有盲目改能力布尔值、生日或地区再试。后续需要同版本正常 App 请求与响应的逐字段对照，或现有账号在正常 App 入口下的状态对照，才能区分请求差异与账号准入差异。


## 二十九、两次注册记录导出及原 App HAR 有效性复核（2026-12-02）

已生成 [脱敏链路包](../outputs/muse-registration-chain-review-2026-12-02.zip) 和 [分析与定位计划](../outputs/muse-registration-chain-review-2026-12-02/链路分析与修复计划.md)。两次 Python 实测没有保存完整原始 HAR；本包的 HAR 明确标记为 RECONSTRUCTED-INCOMPLETE，不可作为原始抓包或重放依据。30 四步、31 四步及状态查询；从 DPAPI 恢复两次 confirm 对象，均 requires_birthday=true、requires_name=true；31 的两个状态接口正文可恢复，凭证与个人标识已脱敏。JSON 解析、ZIP CRC 已通过。

本次直接复查桌面三份原 HAR：00:47:43 的 hatch-api/graph 相关条目37条，00:53:22 相关条目13条，均为 CONNECT、status=0、响应正文为空。它们不是已解密的注册业务 HTTP 请求，不能提供正常 App 成功 POST 的字段或返回 JSON。此前将连接目标与可复原业务契约混同的判断应以本节复核为准。

定位顺序：先补诊断采集，再验证正常 App HTTPS 是否真的解密，优先对现有31账号正常登录做状态对照，随后以运行时实包比较 APK/协议差异，修确认的遗漏后验收。当前生日构造未发现错误，CCV 原因未定位；本轮未新增网络操作、账号或参数修改。具体每步状态与判据见导出报告。


## 三十、MuMu HAR 的域名与扩展字段仍有证据价值（2026-12-02）

进一步逐条核对原HAR，结果见 [MuMu原始HAR证据复核](../outputs/muse-registration-chain-review-2026-12-02/MuMu原始HAR证据复核.md) 和同目录时间线 CSV、域名 JSON；已合入第二十九节下载包。00:47 的 graph.facebook.com 25条、Hatch 12条、agent.meta.ai 1条、graph.meta.ai 1条、b-www 5条；00:53 的 Graph 11条、Hatch 2条。Hatch 与 Graph 的共同出现支持扩大正常 App 调用链对照，但不证明 Graph 负责注册或解除年龄核验。

所有这些 CONNECT 记录 request._status=aborted、response.status=0，扩展字段包含时间、远端地址、局域网客户端地址；无业务路径、查询参数和正文。部分 b-www CONNECT UA 为 Android/Dalvik，属于 Android 特征证据，不是进程归属证明，也不是内部业务请求头。不能从 aborted 独立断定证书错误，更不能将连接记录状态解释为用户实际注册失败。URL线索有效，业务契约仍待解密。

定位计划保留 Graph/agent 候选域名，优先核对调用方和注册后刷新；抓包验收必须看到目标业务路径、方法、真实状态码及JSON。本轮未向这些域名新发请求，未更改注册参数。


## 三十一、MuMu 正常账号现场基线（2026-12-02 12:44—12:52 Asia/Shanghai）

用户授权检查已登录成功账号并按需使用YYDS接码。本轮现场确认当前为邮箱尾号26账号，主聊天页显示 Arlo 和已有对话，设置显示免费版/额度；Meta账户身份页核对账号，信息与权限页显示生日 **1989-12-02**。与30/31脚本的1990-01-01均为成年人；这不是生日必然触发CCV的证据。未修改生日或其他账号设置。

[脱敏现场证据](evidence/muse-mumu-success-account-baseline-2026-12-02.json)：当前实例127.0.0.1:16384，正式APK版本18.0.0.8.161。设备日志12:43:14记录FULLY_ACTIVATED、hasProvisionedVm=true，随后网关连接/keepalive成功。日志同进程先前还有AGE_VERIFICATION，但没有账号标签，不能当作同一账号自行解除核验。没有新发聊天消息，也没读取26的年龄/准入接口JSON。

抓包现状：Android全局http_proxy=null；run-as因正式包不可调试被拒绝；未发现WebView devtools socket。Android Reqable配置192.168.1.219:9000且显示桌面设备离线，重新连接后仍离线。Windows没有Reqable进程及9000监听；找到已有D:/软件目录/6/Reqable.exe（3.3.17），两次sky.launch_app超时，后续窗口/进程检查未确认启动。没有修改证书、VPN或信任配置。

**通过：正常账号UI身份、实际生日和激活/网关运行基线；受阻：恢复Reqable桌面连接及业务JSON采集；未执行：新注册、YYDS发码接码、30/31服务端生日回读、CCV根因修复。** 恢复桌面端后先验证已有账号只读业务响应能解密，再决定有区分力的新测试。授权继续有效，不应在采集缺失时重复相同开户流程。


## 三十二、回到 POST/APK：补齐遗漏的用户仓库与年龄状态来源（2026-12-02）

用户要求以POST/APK分析为主，Reqable恢复仅作辅助。本轮直接扫描原APK七个DEX，发现此前导出包含user/provider而未包括user/repo，现补导出25个相关类：[补充字节码与结论](../outputs/muse-apk-age-state-trace-2026-12-02/分析结论.md)，[结构化证据](evidence/muse-apk-post-age-state-trace-2026-12-02.json)。

1. `AuraUserRepositoryJsonKt.toAuraUserData` 0x42–0x4c从activation返回的ccv_status生成ageConfirmationStatus；toAgeConfirmationStatus按Locale.ROOT大写映射BDp，未知/UNSET回null。该链路没有根据生日直接计算CCV，说明页面依赖服务端状态；不代表服务端创建时不使用生日。
2. `fetchFromStefi$2$activationStatusesDeferred$1` 0xca–0x128正常GET带supported_retos_presentations，设备ID在100ms内可取时还带device_id查询参数。`HatchAttestationDeviceId.get()`实际返回自身持久AuraDeviceId的大写形式，不是另造的年龄证明。此前Python裸查询未完全对齐。但31实际App也需核验，不能把该遗漏直接判为根因。
3. 同次仓库刷新还读取GET `/hatch/tos_status`、GET `/hatch/viewer/profile`（原DEX字段静态值已确认）。原生用户模型hasAcceptedTos取独立TosStatusResponseJson.has_accepted_tos，不能把此前activation.is_tos_accepted单独观察当作完整条款契约。profile这里只见姓名/username/图片，不是生日回读。
4. 重新追踪完成开户caller：isoDate/firstName/lastName/terms version及条件attestation/osAgeRange传入registerCompletion，尚未发现新的生日顺序错误。postWithFamilyDeviceId等待family ID，但被检查的方法未直接把等待结果追加到JSON；需继续查同步/头消费者，不能臆造body字段。

**通过：年龄状态来源、仓库缺口和额外GET契约的静态追踪；未执行：这些新差异的网络因果对照；CCV根因及修复仍未完成。** 本轮未发新OTP、注册、年龄证明或猜测性修改产品代码。后续按“请求结构保全→准确查询上下文/状态来源→创建POST明确差异→受控测试”推进，不以抓包恢复作为继续静态分析的门槛。

## 三十三、POST 实际调用方、入口归因与诊断补齐（2026-12-02）

结论：发现明确的客户端能力差异，尚未定位服务端为何选择额外年龄核验。不能将以下差异写成已验证的免核验修法。证据：[12 个类的调用方法与源文件 SHA256](evidence/muse-apk-post-caller-review-2026-12-02.json)。本轮没有网络调用或新注册。

| 核对项 | APK 实际路径 | 当前客户端与结论 | 状态 |
| --- | --- | --- | --- |
| 普通 OTP 入口 | NativeLoginViewModel.beginOtp 0x00/0x0e 将 afterDeclinedUpsell=false 传入 claimOtp；claimOtp 的闭包再传入 requestOtp | 不能只依据模型默认值推断真实调用参数 | 通过 |
| 发码三项能力 | requestOtp$result 0x62 传入 afterDeclinedUpsell；sendOtp$2 用其反值显式设置 supports_xapp_two_factor_ntp_upsell、supports_ntp_upsell_account_choice、supports_meta_two_factor | 普通入口这三项为 true；Python 为 false。Python 未实现对应交互，不能只改为 true 冒充支持；未验证与 CCV 的因果关系 | 通过（静态差异）；未执行（因果测试） |
| 静默认证 | requestOtp$result 0x66–0x6a 用 !isResend；true 时构造 AuthSilentAuthCapabilityJson，默认 use_cases=[muse_dry_run] | 首次与重发有区别；是声明可处理的另一条交互，不是通用年龄证明。当前未实现 | 通过（静态契约） |
| registration_source | sendOtp 读取 HatchAuthFlowContext.snapshot().registrationSource；ViewModel 存在清空来源、Google 入口设置 SIGN_IN_WITH_GOOGLE、Passkey 分支设置 PASSKEY | 来源随入口变化，不能固定造出 android_native，也不能因为接口 synthetic default 为 null 就推断所有 App 请求均省略 | 通过（已检查分支）；未执行（正常成功请求实值） |
| family ID | awaitFamilyDeviceId 返回 Unit；独立 AuraFamilyDeviceIdProvider 提供 X-FB-Family-Device-Id，AuraDeviceIdProvider 提供 X-FB-Device-ID | 是等待本地状态与传输头消费者的关系，不是把 await 返回值放进 JSON。仍需验证目标域运行时注入 | 通过（静态来源）；未执行（实包） |
| completion 布尔值 | attestation/osAgeRange 是否存在，经 HatchAuthClient.post 传至 HatchHttpRequest.skipBodyObserver；followRedirects 是另一个位置 | 排除把此布尔值当作“是否要求年龄核验”开关的解释 | 通过 |

### 已实施的诊断改动

`platforms/muse/app_protocol.py` 发送前只构造一次去 null 的 wire_payload，实际发送与诊断使用同一份参数。新增 request_diagnostic：保留 supports_* 布尔值、supported_* 列表数量/元素类型，以及 date_of_birth 是否为规范 ISO 日期；其他值只记类型与是否存在。邮箱、验证码、生日原值、姓名、设备标识、流程标识和凭证不进入快照。

这解决“只见字段名，不知实际声明 true/false/空列表”的证据缺口，**不等同完整 HAR 或完整原文保全**：仍未保存请求生日原值、列表具体枚举、完整响应或服务端生日回读。旧30/31记录不能由新增逻辑补造；后续需另配安全原文采集后才可逐值对照。

验收：App 协议与账号状态两文件隔离回归 **67 passed**，核对实际待发送参数与快照一致、敏感数据不泄露、异常日期与未知嵌套内容不写原值。未访问官网、邮箱或运行数据库，未接入公共任务或部署。

下一步应先补安全原文采集与正常 App 成功请求的差异证据，再选择有区分力的单次验证；查询上下文/条款状态应独立对齐。不得把能力声明、生日、地区和设备身份同时改动后，将一次结果归因到某个参数；服务端 CCV 要求仍按实际状态识别。

## 三十四、新发现后的单账号实测：开户成功且当前无需额外年龄核验（2026-12-02 13:27–13:28 Asia/Shanghai）

用户明确要求跑一次注册测试。run_id=`20261202T052729Z`；[本次脱敏记录](evidence/muse-app-captured-live-20261202T052729Z.json)。仅领取一个 YYDS 新邮箱、执行一次四步注册，未重发、重试或重复开户；没有修改运行数据库、公共执行器或部署。姓名 qiu/xue、生日1990-01-01沿用授权，安装ID沿用自身持久标识，流程ID新建。本次完整采集实际请求 URL、头、正文与响应头/正文，11条业务HTTP记录加密保存在仓库外 Windows DPAPI 文件，未公开凭证。

| 验收项 | 实际结果 | 状态 |
| --- | --- | --- |
| 显式代理及地区 | 首尾探测均 JP / AS17511 OPTAGE Inc. / 121.86.188.35；业务连接记录 proxy_host=p.shifter.io、tunnel_host=hatch-api.meta.ai | 通过（已观察路由及两个探测时点）；服务端所见公网IP未独立回显 |
| YYDS 自动接码 | 一个新地址，发码201，自动取得本轮新邮件验证码并验码200；未输出验证码 | 通过 |
| 四步开户 | start201 → send_otp201 → confirm_otp200 → register_completion201，收到完整必要凭证 | 通过 |
| 提交资料复核 | 从本次加密采集的实际请求正文核对 date_of_birth=1990-01-01、first_name=qiu、last_name=xue | 通过（实际发送）；服务端保存生日回读未执行 |
| 准入年龄状态 | activation HTTP200，原文 ccv_status=not_required | 通过（当前无需额外核验） |
| 年龄接口状态 | HTTP200，原文 state=NOT_REQUIRED、methods=[]、attempt=null、retries_left=3 | 通过（独立接口一致） |
| 查询上下文与候补 | 首次裸查询 waitlist_status=null；随后带自身device_id查询为waitlisted；约一分钟后同一代理连续裸/带device_id复查，均waitlisted且ccv_status=not_required | 通过（最终候补）；不能将初次差异直接归因查询参数 |
| 条款、激活与聊天 | /hatch/tos_status HTTP200且has_accepted_tos=false；has_provisioned_vm=false、has_completed_hatch_activation=false；profile200 | 未执行（后续条款/激活/聊天验收）；开户不等于已可聊天 |

### 对既有假设的影响

本次**没有**把三项发码能力从false改成true，也没声明未实现的静默认证、提交设备证明或借用MuMu身份。confirm能力仍false/[]、completion省略region、同样1990-01-01生日。结果说明这些配置并非“必然触发CCV”的充分条件；不能再把简单改三项true当作已确认修法。同样成年生日在不同轮次得到不同CCV结果，也不支持此前“肯定生日填错”的断言；旧账号的服务端存值仍未回读。

本次邮箱/域名、出口、流程与时间不同，属于一轮注册结果验证，不是只改变一个变量的因果实验。不能确定邮箱、IP、时间或服务端规则中的哪项解释与31账号的差异，也不能承诺以后所有注册无需核验。先前31确实需核验与本次无需核验均保留，不覆盖历史证据。

结论：**单次协议开户与当前无额外年龄核验结果已真实复现；完整激活/聊天、既有31账号核验原因与根因修复仍未完成。** 没有继续提交条款、加入/退出候补或激活VM，没有新发聊天。脚本留有本次执行锁防止误重跑；下一次测试需另立明确范围，不应复用本次脚本创建第二个账号。

## 三十五、用户指定35邮箱实测：验码通过，完成开户被拒绝（2026-12-02）

用户提供 `xue1qiu35@nqmo.com` 并提供本轮验证码，run_id=`20261202T054119Z`；[脱敏记录与两轮结构对照](evidence/muse-app-captured-live-20261202T054119Z.json)。未新领取邮箱。原流程内手动输入验证码，未重发或重试，未轮换安装ID或声明未实现的能力。

| 验收项 | 结果 | 状态 |
| --- | --- | --- |
| 开始/发码 | 201 / 201，确认新用户 register / otp_sent 分支 | 通过 |
| 验码 | 200，registration_state=proceed_to_completion | 通过 |
| 最终开户 | 403，type=registrationBlocked，title=Registration Blocked；无账号凭证 | 失败 |
| 真实提交资料 | 从加密HTTP请求核对 qiu/xue、1990-01-01；completion字段集合、资料、条款版本、安装ID均与第三十四节成功轮一致；发码能力声明也相同 | 通过（请求对照） |
| 代理 | 发码前探测 JP / AS9824 JCOM Co., Ltd. / 210.194.191.166；业务连接证据逐请求记录 | 通过（已观察证据）；结束出口探测未执行 |
| 年龄/候补/激活查询 | 开户未获得凭证，没有发送这些账号查询 | 未执行 |
| 原始证据保全 | 四条业务请求/响应完整内容已Windows DPAPI加密保存在仓库外；公开记录不含OTP或凭证 | 通过 |

与第三十四节的成功轮相比，邮箱及域名、出口、流程和时间不同，多个因素并存，不能据此断定 nqmo.com 或本轮IP就是拒绝原因。403 registrationBlocked不能解释成“账号已创建但需要年龄核验”，也不能把发码/验码成功当作最终开户成功。本轮没有取得账号凭证，开户目标失败；停止原流程，保留本次锁与证据，不执行自动重试、补发或再次提交。

## 三十六、成功/拒绝两轮原始 POST 离线调查：未发现会话串用，具体拒绝规则仍未知（2026-12-02）

用户同意先调查问题，本轮未发任何网络请求、未注册或更换标识。从两份DPAPI采集直接解析实际发送正文、请求头和响应，输出[逐字段比较与APK证据](evidence/muse-success-rejection-offline-comparison-2026-12-02.json)，不输出OTP、令牌或设备标识原值。调查目标是检查实现错误，不能用错误分类推导不存在的服务端规则。

### 已核实的调用一致性

| 检查 | 成功轮052729Z与拒绝轮054119Z结果 | 状态 |
| --- | --- | --- |
| 临时Bearer | 各自使用本轮start返回的access_token；后续三步均匹配；跨轮token不同 | 通过，无已发现串用 |
| 验码上下文 | confirm提交的auth_state等于本轮send返回值；跨轮不同 | 通过 |
| 最终提交句柄 | completion_handle等于本轮confirm返回值；跨轮不同 | 通过 |
| ID一致性 | 每轮四步device_id一致、waterfall_id一致；两轮安装ID相同而waterfall不同 | 通过（实际值对照） |
| 请求字段/资料 | 四步URL及字段集合相同；姓名、ISO生日、条款版本和能力值相同，没有发现失败轮漏字段 | 通过（两轮Python互比） |
| 实际请求头 | 除各轮Bearer及由正文长度产生的Content-Length不同外，字段和值一致；Content-Length均匹配实际UTF-8正文 | 通过 |
| Cookie与路由 | 八条注册请求均未带Cookie；各轮每步显式代理配置都匹配本轮配置，禁用重定向 | 通过，无已发现旧Cookie串用；不代表服务端公网IP逐请求可独立回显 |
| 前三步响应 | start仅access_token/id_for_aymh值不同；send仅auth_state不同；confirm仅completion_handle不同，其余JSON值相同 | 通过；无法从这些响应区分最终拒绝原因 |

时间方面，start到completion提交为9.63秒/44.62秒；send到confirm提交为6.51秒/41.71秒。confirm到completion仅0.56秒/0.61秒，均立即使用新句柄。没有观察到本地状态过期或代理TTL触发，但临时令牌无法按JWT解码，因此不宣称独立验证了令牌服务端有效期。

### 错误含义与原生 ID 生命周期

失败响应原文type=registrationBlocked、title=Registration Blocked、status=403；detail为日文通用提示，含义为“发生错误，请稍后再试”。没有Retry-After或限流响应头；这不能排除服务器内部节流，也不构成应立即重试的证据。

APK `HatchAuthErrorKt` 将registrationBlocked映射为独立RegistrationBlocked，与underage、completionHandleInvalid等类型分开。`HatchCaaFailureClassificationKt.hatchCaaAccountErrorType` 0xe8–0xf4检查RegistrationBlocked，跳到0x28c返回INTEGRITY_ERROR；未映射wire类型的fallback集合也将其列入INTEGRITY_ERROR_WIRE_TYPES。**这是客户端的错误分类，不等于服务器公开了风控细则，更不证明封锁了某个设备ID。**

`AuraDeviceId.get()` 0x02–0x1e读取AuraDevicePermanentPrefs的DEVICE_IDENTIFIERS/device_id，非null时继续使用；仅null路径0x24–0x4a生成并保存UUID，再返回存值。被检查方法显示其为持久安装标识，没有“每换一个邮箱就生成新值”的规则。这不证明所有App清理/重装路径都不会改变它，也不能排除服务端考虑设备历史。用户提出的“累计注册后受限”保留为假设，现有一成一败无法验证或否定。

**调查结果：请求绑定、句柄传递、已检查字段与Cookie未发现实现错误；失败发生在最终开户，由服务端返回拒绝。具体触发输入仍未知。** 两轮相同Python契约也不证明完整Android请求已对齐，正常App成功POST实包仍缺失。邮箱/域名、出口、流程与时间同时变化，不应选取其中一项直接当作根因。

后续可用已保全的服务器request/trace ID向官方定位具体拒绝记录，或只读观察已有授权App会话的原生上下文；本轮未向任何第三方发消息。没有实施“随机改ID”或猜测性更改能力、生日、地区的修法。


## 三十七、18:53–18:55 MuMu 新注册截图与 APK 域名交叉复核

用户提供六张操作截图与 `beacons4.gvt2.com_2026_12_02_18_56_16.har`。已逐图核对，界面链路为欢迎输入、xue1qiu34@nqmo.com 验证码、姓名生日资料、正在准备、助手命名引导；这些画面未显示年龄核验，但没有服务端年龄、候补或VM状态JSON，也没有消息往返证据。不能用界面推定NOT_REQUIRED或完整激活。

新HAR仅1,413 bytes、1条CONNECT：北京时间18:55:40.608的 `https://beacons4.gvt2.com`，200为隧道层状态；没有注册POST。截图可见电脑端应用与后台流量混入，不能将所有同期URL归为Muse依赖。疑似仅导出所选行，尚未确认导出动作。原件副本、六图哈希及阶段说明已保全，详见[新证据复核](../outputs/muse-registration-compare-2026-12-02/MuMu新注册截图与HAR复核.md)和[结构化清单](../outputs/muse-registration-compare-2026-12-02/mumu-1853-1855-evidence.json)。

APK静态证实 `graph.facebook.com` 至少用于未登录MobileConfig；配置设备值读取AndroidID，与注册持久UUID分开。GraphQL服务另有 `graph.meta.ai/graphql`、`meta.graph.meta.com/graphql` 默认主机。Datr桥接已找到Web调用者；Tigon头provider引用目前主要落实到构造工厂，尚不能证明每条Hatch请求携带对应头。永久prefs清理方法未找到直接调用者不代表没有动态/native清理路径。以上均不能证明遗漏这些环节导致开户拒绝，亦不支持每个邮箱必须换安装ID。

验收：通过——新HAR解析、原件一致性、六图阶段/哈希与静态代码出处复核；受阻——正常App业务POST逐字段对照、连续注册差异因果定位；未执行——本轮新发码、标识修改、注销和运行库写入。优先从现有Reqable会话导出全部记录；若仍仅CONNECT，继续定位路由与解密条件，不必先再注册。

## 2026-12-02 18:28轮与13:27 YYDS成功轮：离线HAR保全和年龄状态对比

本轮四步201/201/200/201，开户并保存成功，但两个接口一致要求年龄核验。已从运行库密文只读提取6条实际请求/响应，并恢复下午DPAPI中的11条记录，分别导出带来源说明的HAR转换件；未脱敏版和加密源保留在受限.secrets目录，分享包只含脱敏文件。

两轮四步字段集合、能力开关、API/条款版本、发码JP和completion省略region一致；各轮token/auth_state/handle/邮箱及ID绑定全部通过。当前实际生日2000-12-03、姓名li/peng，与表单一致；下午1990-01-01、qiu/xue。跨轮邮箱、设备ID、流程ID和出口不同。第一次准入查询已经分别返回not_required与ccv_required；第二接口确认NOT_REQUIRED与REQUIRED。两轮is_tos_accepted均false，不能将其当作年龄差异根因。本轮候补只观察到null；下午首次null后续waitlisted，不能据此判定本轮永久不进候补。

取证缺口：本轮没有保存原始URL/method、精确请求起始/耗时，HAR按stage推导URL/method、以响应Date近似时间并明确标注，不能冒充浏览器原始HAR。当前未发现协议串用或漏字段，服务端年龄决定原因未定位。本次无网络调用、无新注册和产品修改。详见[对比分析](../outputs/muse-registration-compare-2026-12-02/对比分析.md)、[脱敏文件包](../outputs/muse-registration-compare-2026-12-02.zip)、[验收证据](evidence/muse-two-run-har-comparison-2026-12-02.json)。


## 三十八、二代与 APK 注册流程当前核对（2026-12-02）

核对报告见 [二代与APK流程核对](../outputs/muse-registration-compare-2026-12-02/二代与APK流程核对.md)。protocol 确为 App 接口，基础开户契约已实现；完整认证交互、原生登录生命周期、条件配置和传输依赖、后续激活聊天尚未完整复原。当前产品也缺成功脚本的 tos/profile 及延迟准入复查。上述差异尚未证明是 registrationBlocked 或 REQUIRED 的原因。

完整 HAR 标准核对未通过：密文原文已有，但实际 method/url/精确时序及 POST 连接诊断未完整持久化。111项隔离回归通过，1条既有警告；本轮未注册、发码、改ID或部署。


## 三十九、APK核对后确认缺口修复及r2部署（2026-12-02）

用户授权修复并部署，已更新统一8000实例为 muse-app-v2-20261202-r2。证据见 [r2发布记录](evidence/muse-apk-fix-release-2026-12-02.json)。

- 密文采集新增实际PreparedRequest的method/URL、请求起始/响应到达/正文读取完成时间、单调时钟耗时、可观测HTTP版本及响应读取前连接证据；没有PreparedRequest或版本证据时保留null，不根据stage猜造。响应正文明确标为requests解码后的HTTP实体，不冒充TLS原始包。传输失败记录异常类型和时间，不记录异常文本里的潜在凭证。
- 开户后保全凭证，再依次读取会话准入、年龄、当前安装准入、tos_status及viewer/profile；条款仅映射真实布尔值，资料正文只进入密文，公开摘要不包含姓名生日原值。每次查询结果即时持久化。
- 安装上下文准入查询成功但候补未知时，等待3秒后仅再查一次；支持停止/跳过/TTL检查，不延长代理期限，不重试开户。持续null仍为unknown，已知状态冲突仍保留conflict，不覆盖原观察，也不保证异步状态3秒内完成。
- 前端显示每次观察属于账号会话或当前安装上下文。App客户端顶部“未接入”旧注释已修正。

118项定向隔离测试通过；完整260项回归及14项子测试通过；前端构建通过。发布后真实入口只读检查通过，静态JS的HTTP与本地SHA256一致；账号2、任务15、日志15、配置117、Muse尝试3、安装1均保持一致；既有密钥未变，4个密文信封验证通过。PID25836，启动器42668。回退目录位于.secrets/muse-apk-fix-backup-20261202-200103，含更新前相关文件、前端、数据库及密钥，未输出秘密值。

本轮没有调用官网注册/发码，没有替旧记录补造缺失字段。Android额外交互、登录初始化及条件证明依赖仍未完整移植；registrationBlocked/REQUIRED根因未确认，后续激活/聊天仍未执行。这些是证据尚不足的研究项，不能将本次上线描述为完整App复原或免核验修复。

## 四十、APK空对象交互与真实Hatch传输入口复核（2026-12-02，r4）

明确代码问题：AuthCredentialsJson中的os_age_collection类型为无字段AuthOsAgeCollectionJson，可编码成{}。二代原真值判断会漏掉这种标记；现对年龄收集、设备证明、NTP三类分支及条款页面等对象字段采用非null判断，补入ntp_upsell_choice。命中即保存requires_interaction及required_interactions并停止completion；null仍兼容正常流程。公开记录只存类型名，不暴露challenge原文。此发现不证明历史轮次收到过该标记，也不能回推为既有ccv_required的原因。

传输入口修正：Hatch走TigonHatchHttpClient.executeInternal → buildTigonRequestInternal/resolvedHeaders → enqueue；resolvedHeaders未直接调用AuraUserAgent或addUserAgent，不能套用另一AuraTigonHttpClient.headersWithPolicies的开关。设备interceptor排序配置已知，但真实注册请求注入及native UA配置尚待证据。

已部署r4：增加业务连接HTTP/TLS/ALPN/密码套件观测；公共代理以原快照执行一次期限内尾部探测，不直连对照、不更换会话、不改配置。结果保存exit_observations与exit_consistency，前端和导出一致；探测失败不覆盖开户或403。首尾一致仅代表两个探测时点。

234项相关隔离回归、前端构建、8000现场只读详情与刷新通过。账号2、任务17保持，未新发码/注册。详见[解决方案](evidence/muse-app-gap-solutions-2026-12-02.md)与[r4发布证据](evidence/muse-r4-apk-repair-release-2026-12-02.json)；完整Android能力和服务端根因修复仍未验收。

## 四十一、七点方案r5代码实施（2026-12-02）

已实现真实产品UA、可替换标准HTTP2传输、生日严格格式与表单预览、任务资料深拷贝及实际发送布尔核对、精确未达龄说明、更多APK交互分支识别和开户前/后年龄路径分开展示。selection_state为正常字符串上下文且服务端允许completion时不再单独误停；two_factor对象与show_muse_transparency不再漏掉。类型或分支不完整仍停止，不把未实现的能力声明为true。

新标准传输经本地真实TLS、CONNECT及四步HTTP2成功/拒绝/断线验证，连同相关回归共259项通过；服务器可协商HTTP/1.1，标准HTTP2不等于Tigon。Muse不再为避开上轮IP重新分配，同流程仍锁定代理快照。资料、客户端和交互摘要已同步前端与安全导出。

部署8000/r5及新静态资源核对通过。发布时账号4、任务20、尝试7、配置和密钥保留；这些数量包含用户此前操作，本轮没有新建账号或发码。旧2020-12-09的原表单输入来源仍缺证据，不能宣称找到了改写年份的代码。原生Android年龄与证明、高级交互继续路径和重启恢复仍未完成；详见[10实施表](10-MUSE-GROK-SEVEN-POINT-IMPLEMENTATION-PLAN.md)、[r5发布记录](evidence/muse-r5-seven-point-code-release-2026-12-02.json)。
