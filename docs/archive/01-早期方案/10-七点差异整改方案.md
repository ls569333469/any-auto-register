# 10 Muse：Grok 七点差异整改与验收方案

日期：2026-12-02，Asia/Shanghai。修订：v1.3（增加注册APK独立提取包及核对附录）。v1.2的r5实施记录保留；本次增量仅为静态资料提取与整理，未更新业务代码或部署。完整原生运行时及高级认证交互尚未完成。执行状态以05和下表为准；UA后续实施与取证以12号为准。

## 目标与现状

目标：逐项落实Grok提出的七点差异，形成可验证的客户端行为、认证交互、安装上下文和网络证据。最终交付仍以二代Muse独立页面和App协议客户端为主，复用公共邮箱、代理、任务调度和保存服务。

03定义架构，07提供历史证据，08是部署基线，05是唯一执行状态清单；本文是后续整改设计，不能把计划写成已实现。r4发布、234项回归和现场只读页面验收见现有发布证据，不代表本文新增功能已通过。

## 本轮实际交付（r5）

证据：[r5代码发布记录](evidence/muse-r5-seven-point-code-release-2026-12-02.json)。259项相关回归通过；包含本地真实TLS/CONNECT/HTTP2的四步成功、403拒绝、断线结果未知以及证书错误、HTTP/1.1协商、禁止重定向和不重试测试。前端构建及候选表单验证通过；部署后详情、刷新和历史未达龄任务说明只读检查通过。没有调用官网注册或发码。

| Grok项目 | 本轮已更新 | 尚未完成与限制 |
| --- | --- | --- |
| 1 UA | 四步及状态查询显式发送真实产品UA，密文捕获保留实际头，结果显示客户端来源 | 原生App的native UA注入链仍缺实际发送证据；未伪造Android UA |
| 2 传输 | 新增requests/httpx_h2适配器，新建前端任务默认标准HTTP/2协商；旧API调用未指定模式仍为requests。实际协商结果记录，证书校验及零重试保留 | 标准HTTP/2不等于Tigon；原生Tigon未接入。HTTP/2当前支持HTTP/HTTPS代理，其他代理须明确使用兼容模式，不自动回落 |
| 3 能力与交互 | 增补two_factor对象和transparency分支识别，正常completion不因字符串selection_state单独误停；公开保存类型、开户前阶段及缺运行时原因；年龄两路径独立展示 | 账号选择、恢复、NTP、双因素完整继续流程及重启恢复未实现；supports保持真实能力。Android年龄与设备证明受运行时依赖限制 |
| 4 设备 | 结果明确local_client安装域、Python运行时和不具备Android设备信号；持久ID和流程ID沿用 | 未新增设备证明头或多安装上下文；真实值来源和最终注入需证据 |
| 5 出口/安装 | Muse任务不再以避开上轮IP为目标重新分配；同流程原代理快照和安装上下文保持，公共配置不改 | 仍按任务准备代理会话；跨任务稳定会话和多安装映射未新增，不宣称已复现Android VPN |
| 6 首尾观测 | r4能力保持，相关回归通过，字段与导出保持一致 | 观测不代表全程或服务端所见出口 |
| 7 入口隔离 | 协议执行器保持App接口；新前端请求、结果client_context及HTTP2实测均与该入口绑定，GPT功能未接入Muse认证 | 原生登录生命周期并未完整移植 |

前置资料修复：前后端严格YYYY-MM-DD校验，不生成生日默认值；独立页面改用明确的日期输入并在提交前显示生日和年龄。引擎深拷贝本轮资料，实际请求正文与资料快照作布尔核对（证据缺失保留未知），普通摘要不保存生日原值。underageRegistration与registrationBlocked给出不同说明；旧任务也由前端准确解释。旧2020-12-09轮缺原表单快照，仍不能回推其输入来源。

当前证据需要分开：

- 历史有开户完成后出现年龄核验要求的记录，也有register_completion返回registrationBlocked的记录。
- 最新已读取任务task_1796219332609：start/send_otp/confirm_otp依次201/201/200，register_completion返回403 underageRegistration；保存的实际请求生日为2020-12-09。这与此前指定的1990-01-01不同，来源仍需定位。
- 该轮首尾探测均为日本147.192.21.99，只能证明两个探测时点一致。
- 用户观察到后续可以开户但需要年龄核验，作为现场观察保留；尚不能据此确认历史registrationBlocked根因已修复。

验收分成三层：代码及契约通过、部署入口通过、实际账号结果。年龄核验REQUIRED必须保留并提供官方处理入口；消除核验要求不能作为本方案保证的结果。真实生日与服务端年龄核验分开处理。

官方处理入口须从已核实的账号页面或服务端响应取得，限定合法协议和已确认域名；没有可靠入口时只说明待处理，不拼接token或猜造跳转URL。开户前的系统年龄信息收集os_age_collection，与开户后的年龄核验REQUIRED是两条独立路径，详见第3节。

## 架构与实施约束

维持现有调用链：Muse页面 → 公共任务调度 → MuseAppRegistrationEngine → MuseAppClient → Muse接口；邮箱、代理、存储由现有公共服务提供。Grok七点不创建第二套邮箱服务、代理服务或GPT认证路径。

新增传输抽象只位于Muse模块；公共代理增加配置或观测功能时保持默认行为兼容。新增字段须同步后端摘要、任务详情、账号详情和安全导出；未知旧记录不补造。任何schema改动须先做兼容评审和迁移验证。

Python协议客户端继续作为默认模式。官方Android App可用于用户操作下的对照；若必须依赖原生运行时才能完成某项功能，记录明确依赖和受阻项，不把安装APK、复制so或换HTTP库称为已经接入Tigon。Android运行模式若要成为产品执行路径，另行设计其部署和生命周期。

## 0. 前置项：生日和错误分类

目的：排除已经有直接证据的资料问题，避免把所有拒绝都归到客户端环境。

1. 追踪Muse表单 → 提交payload → 公共任务配置快照 → validate_profile → complete → 实际PreparedRequest，逐站核对生日；检查日期默认值、编辑控件、格式转换及历史配置回填。
2. 用户输入必须使用真实资料；生日为空时明确要求填写，不以静默生成的成年日期替代。不擅自把本轮生日回填成旧账号资料。
3. 在用户提交时展示生日和计算年龄，后端再次校验日期格式和适用条件；年龄不符合已确认的当前注册要求时在本地解释原因。地区最低年龄规则须先核对当前官方依据，未知时不编造规则。代理IP国家不自动等于用户居住地或适用法律地区，不用出口国家替代年龄规则来源。
4. underageRegistration、registrationBlocked、已开户且年龄REQUIRED、交互所需os_age_collection分别映射；保留原始server_type，不能统称“注册失败”。
5. 生日原值留在既有受限证据或用户明确查看的资料确认流程，普通任务日志只记录是否一致与错误原因。

验收：表单生日到发送JSON完全一致；空值、格式错误、闰日、生日未到边界均正确处理；收到underageRegistration时页面显示未达龄拒绝，不能显示为开户后年龄核验；已有凭证不会因状态查询失败丢失。

主要位置：frontend/src/components/MuseProtocolFields.tsx、frontend/src/pages/MuseAccounts.tsx、platforms/muse/registration_engine.py、app_registration_engine.py、app_protocol.py，以及现有结果映射模块。先定位真实入口再改，不预设错误一定在前端。

## 1. 客户端标识：User-Agent

现状：Python仍使用requests默认UA。APK存在AuraUserAgent生成器，但Hatch真实入口是TigonHatchHttpClient，不能直接套用另一AuraTigonHttpClient的addUserAgent开关。

实施：

1. 沿TigonHatchHttpClient、client provider、native config追查默认UA来源、覆盖顺序和注册四步是否一致，建立带类/方法出处的调用链。
2. 检查现有实际请求采集是否包含最终PreparedRequest UA及敏感头过滤；补齐“实际值来源”“显式设置或库默认”记录。
3. Python客户端如需显式UA，使用真实产品名和版本标识；原生App的运行时UA只用于对照。不得把手机厂商、系统或版本的虚构值作为整改。
4. 输出差异表，明确哪些差异已知、哪些只能由实际App发送证据确认。

验收：本地接收端与PreparedRequest记录一致，四步均可追溯；缺值记未知；不把仅存在生成器当作注册必带头的证据。UA是否造成服务器拒绝仍需独立证据。

## 2. 传输：requests与Tigon

现状：r4已增加HTTP/TLS/ALPN/密码套件观测，未替换requests。

实施：

1. 从MuseAppClient抽出最小传输接口：发送请求、响应读取、连接诊断、关闭；先用现有requests适配器保持业务不变。
2. 评估标准HTTP/2客户端的代理CONNECT、流式响应、连接诊断及依赖兼容性；依本地验证选择实现，不先承诺库名。
3. 新适配器必须保持显式代理、证书校验、超时、禁止自动重定向、开户零自动重试、资源释放，以及先保存凭证的现有语义。
4. 用本地HTTP/1.1和HTTP/2服务验证协商成功、回落、证书错误、代理错误、超时及断线后的提交结果未知处理。
5. 把“标准HTTP/2互操作”和“原生Tigon”分别记录。Tigon/Fizz若只有APK内部native依赖且无受支持接入方式，原生替换项保持受阻，协议客户端可继续保留经过验证的标准传输。

验收：实际协商证据而非配置字符串证明HTTP/2；新旧适配器请求契约一致；失败不能自动重发completion。不得复制TLS指纹或宣称标准库等于原生Tigon。

## 3. 能力声明与完整认证交互

现状：相关supports仍为false或空数组。r4修复了空对象挑战漏判，但只识别、停止和展示，尚未完成对应交互。

APK标准须区分模型默认值、调用方实参和最终序列化结果：AuthSendOtpRequestJson的三项supports在模型缺省分支为false；HatchAuthApi$sendOtp$2把它们显式设为!declinedNtpUpsell，所以普通未拒绝入口为true。AuthConfirmOtpRequestJson四项supports的模型默认值为true。发码supported_landing_presentations的DRAWN为[neutral]；验码两个disclosure列表的DRAWN均为[dedicated_prose_screen,itemized_consent_screen]。这些是当前APK的具体行为，不等于Python已实现对应能力。

silent_auth_capability也不是无条件存在：NativeLoginViewModel$requestOtp$result$1传supportsSilentAuth=!isResend；HatchAuthApi$sendOtp$2据此决定对象或null。对象默认use_cases为[muse_dry_run]。后续实现必须区分首次与重发，不能所有请求照填一个常量。

实施顺序：每项提取APK响应模型与后续请求方法 → 建立状态转换 → 展示服务端内容 → 接收用户动作 → 原流程继续 → 保存/恢复 → 隔离验证 → 启用对应声明。

| 能力组 | 实现内容 | 启用门槛 |
| --- | --- | --- |
| 账号选择与失效账号标签 | 候选列表、状态说明、明确选择、原auth_state继续 | 区分既有账号登录与新注册，不串候选或流程 |
| 披露与条款展示 | dedicated_prose_screen/itemized_consent_screen模型、版本和服务端原文、逐项确认 | 明确用户确认，恢复后不跳过或自动同意 |
| NTP提示、选择和双因素 | 解析允许动作，接入真实后续接口、验证码/取消/返回 | 所声明的分支都有完整处理，不猜端点或参数 |
| 账号恢复 | 展示恢复对象与影响，接收明确动作 | 恢复不计新开户，取消可安全终止 |
| silent_auth_capability | 追查实际静默认证依赖和返回分支 | 具备真实完成能力才声明；缺依赖继续关闭 |
| 开户前系统年龄信息 | 识别os_age_collection；追踪osAgeRange → awaitOsAgeRange → completion.os_age_range | 使用真实支持的系统集成；准确区分成功、无答案、不可用与取消，不伪造年龄范围 |
| 开户前设备证明 | 识别attestation_request，追踪真实证明生成与completion.attestation | 证明由真实支持的机制完成，缺依赖保留待处理 |
| 开户后年龄核验 | 查询age_verification/status与activation_statuses，展示准确状态及已核实的官方入口 | 不把已开户REQUIRED写成未达龄拒绝；未完成核验不标完整可用 |

复用app_interaction与MusePending，不将所有挑战改为一个通用“继续”按钮。待处理记录绑定task_id、attempt_id、waterfall_id、分支类型和当前步骤。按分支保存auth_state、completion_handle、selection_state、two_factor_state、reactivation_token等实际需要的状态；版本仅适用于有版本的披露，不假设所有分支都有auth_state或同一种有效期。句柄和令牌只存密文。

现有app_interaction输入槽仅在内存中，不能直接承诺进程重启恢复。新增恢复需保存可恢复状态、用户确认和服务端实际期限；内存单调时钟deadline不能直接持久化使用。重启先协调中断状态、核对服务端期限及代理剩余期限；不满足条件就明确结束。OTP明文仍不落库，completion已提交或结果未知不重放。

响应覆盖不得只围绕几个布尔值：AuthCredentialsJson还包含requires_birthday、requires_name、show_muse_transparency、tos_consent_items、selection_state、two_factor_decline/linking/meta_account/state等字段。先对每种有据可查的响应组合定义分支优先级，再实现选择、披露、资料、恢复、证明与完成路径；不能把任意非空selection_state都当作必须人工处理，也不能假设所有os_age_collection都会进入独立页面。

系统年龄的静态边界：AuthRegisterCompletionRequestJson包含字符串os_age_range以及attestation对象；NativeLoginViewModel.awaitOsAgeRange可返回rangeJson或null，osAgeRange还检查真实integration和Activity。r4遇到os_age_collection即停止是本客户端的保守处理，不能称为完整App行为。须继续核对调用条件、异常及空值路径后才决定何时允许继续；不把{}本身当作开户后REQUIRED或必须提交非空年龄证明的证据。

验收：每个已启用能力均有正向、取消、过期、恢复和错流程输入用例；空对象{}与null语义不回退；缺少契约或实现的能力保持关闭并列受阻。

## 4. 设备信号与安装上下文

现状：正文有持久device_id和流程waterfall_id，未接入APK列举的设备头。

实施：

1. 建立provider → interceptor → client factory → Hatch实际请求的逐头证据表，记录值来源、域名范围、启用条件、缺值行为和缓存生命周期。
2. 区分客户端安装UUID、真实Android系统值、服务端下发值、平台签名令牌，不混用为一个“设备ID”。
3. 仅在适用契约已确认时使用该客户端真实安装字段；真实Android信息留在对应Android运行上下文。USDID、integrity/machine令牌使用官方生成或下发机制，不以随机值、旧账号值代替。
4. 多个真实安装上下文如需管理，增加显式installation_context归属，任务创建时锁定、恢复时沿用；现有local上下文保留，不批量改写旧记录。

验收：新增每个头都有发送位置和来源证据；无值遵循真实缺值分支；头/正文/存储归属一致；重启安装ID不变，同流程waterfall不变，不同流程不串。受平台限制不能生成的证明列受阻。

本轮已落实一段比provider列表更直接的调用链：HatchAuthApi$sendOtp$2调用postWithFamilyDeviceId；该方法awaitFamilyDeviceId后调用HatchAuthClient.post。HatchAuthApi$registerCompletion$2也走该helper，并根据attestation或osAgeRange是否非null传递一个布尔参数。这里只证实初始化等待与传参；参数具体策略、family值后续注入及最终发出的头仍须继续追踪，不能凭方法名直接断言已添加X-FB-Family-Device-Id。正文device_id经HatchAttestationDeviceId.get读取AuraDeviceId并按Locale.ROOT大写，可与当前上下文规则核对。

## 5. 出口方式与安装ID策略

现状：Android VPN与Python HTTP CONNECT存在结构差异；Python使用持久local安装ID，任务派生代理会话。不能由此直接断言“每邮箱必须换设备ID”。

实施：

1. 在现有公共代理快照中明确出口模式、会话锁定、截止期限和是否允许回落；Muse只消费任务快照，不自行重建供应商配置。
2. 一轮认证锁定同一代理快照和真实安装上下文；发码、验码、completion、后续查询均使用它，过期停止，不暗中直连。
3. 核对并收敛“尽量避开上轮IP”的现有任务策略：正常任务可按公共配置使用稳定会话；供应商有时长限制时展示期限，不在认证中途续出另一个出口。
4. VPN对照仅在可确认路由、用户操作的官方App环境中进行，记录实际模式；不在生产机全局切换VPN影响GPT和其他进程。
5. 同一安装跨任务的策略独立于邮箱管理；不以拒绝后自动换设备或IP重新开户作为恢复动作。

验收：所有实际请求采用同轮快照；代理失效不会回落直连；任务恢复不换安装；公共代理和GPT路径无回归。网络模式差异是否影响准入仍作为待验证假设。

## 6. 首尾出口观测

现状：r4已实现并部署，最新已读轮次首尾一致。本项以维护和验证为主。

实施：保留compare_direct=False、persist=False、原代理快照及TTL预算；校验observed/failed/not_executed和原因的前后端一致性；确认成功与completion拒绝都覆盖，停止/过期不新增多余调用。公开摘要不得显示代理用户名、口令或完整URL。

验收：一致、变化、失败、无效结果、缺观测入口、期限不足、中断及403均正确持久化和导出。两个时点一致不宣称全程或服务端所见IP一致。

## 7. 网页与App入口隔离

现状：Muse协议四步调用App接口，网页HAR留作历史对照；业务页与GPT独立。

实施：

1. 在任务与证据中明确client_mode和实际method/URL的来源，不凭stage推断原始请求。
2. 检查Muse默认执行器、旧路由和恢复入口，确保App协议任务不静默转浏览器、不借用GPT登录或令牌交换。
3. 用户手动打开官网查看账号时单独标记观察来源和时间；浏览器产生新年龄要求不能倒写为此前App开户响应。
4. 网页HAR、App原始记录、从旧密文转换的HAR分别标注来源；旧HAR缺正文时明确缺口。

验收：App任务不会启动Chrome或切网页执行器；GPT不会请求Muse认证接口；页面刷新和恢复保持原执行模式；导出能区分来源。

## 前后端结果契约

继续保留registration、credentials、execution、persistence及access的独立维度。新增字段先核对现有结构，避免重复同义字段：

| 信息 | 存放与展示 |
| --- | --- |
| 真实服务端拒绝 | 现有error.server_type/http_status/stage，补准确中文说明 |
| 年龄核验 | 现有access.age_verification及access_observations，保留REQUIRED/NOT_REQUIRED/unknown/conflict的来源与时间 |
| 待处理认证交互 | required_interactions与待输入槽；展示动作和未实现原因，机密句柄仅存密文 |
| 出口观测 | 现有exit_observations和exit_consistency |
| 安装与流程归属 | 现有device_id/waterfall_id；多上下文确有必要再评审新增context字段 |
| 传输与最终请求头 | 既有受限capture记录；公开只展示安全诊断摘要 |
| 执行模式 | 若现有任务字段不足，再统一增加client_mode并做旧记录兼容 |

每项先定义后端字段、枚举、空值语义，再接页面、保存、恢复、导出。旧记录缺字段显示未记录，不能用当前配置覆盖历史事实。

年龄字段具体标准：原始App年龄接口state保留大写原值，公开access.age_verification使用当前小写规范值required/not_required/pending/confirmed/failed_retryable/failed_final/not_supported/unknown；多次冲突另保留conflict及所有观察。activation_statuses中的ccv_status是另一来源，不能将它当成同一接口的state。前端和导出不得把原始大写与公开小写枚举混在同一字段中。

序列化纳入契约核对：依据已有HatchJson审计复核encodeDefaults=true、explicitNulls=false，逐模型验证false、[]、{}与null的差异及嵌套对象；配置类字段名被混淆，须连同映射依据检查。region在发码和completion分别追踪调用者；某个新用户completion分支传null而省略，不外推为所有分支永远不带region。资料、状态、错误模型均以当前APK版本为准，不将其视为公开API稳定性保证。

## APK标准与证据等级

本方案的“APK标准”指该版本的模型、序列化与控制流契约，不是Kotlin编码风格。当前导出MANIFEST标记APK SHA256为076b644e92248b41c77b192422e5c73025642ff3acd2df1008c1f36348e78354；本轮对选用导出文件与清单哈希核对，结果见[evidence/muse-grok-seven-point-plan-apk-review-2026-12-02.json](evidence/muse-grok-seven-point-plan-apk-review-2026-12-02.json)。导出完整性核验不等于独立重新反编译或原生运行验证。

| 结论 | APK出处（导出根目录bytecode/app/com/facebook/aura/） | 证据边界 |
| --- | --- | --- |
| 发码默认与普通入口值不同 | auth/login/nativeflow/AuthSendOtpRequestJson.txt、HatchAuthApi$sendOtp$2.txt | 模型和调用方静态已核对，App实际发送仍待实包 |
| 首次/重发的silent auth不同 | auth/login/nativeflow/NativeLoginViewModel$requestOtp$result$1.txt、AuthSilentAuthCapabilityJson.txt | !isResend与对象默认use_cases已核对 |
| 验码默认能力与presentation | auth/login/nativeflow/AuthConfirmOtpRequestJson.txt、HatchLandingPresentation.txt；auth/login/tos/HatchDisclosurePresentation.txt | true默认及DRAWN集合已核对 |
| 空年龄标记与系统年龄提交 | auth/login/nativeflow/AuthOsAgeCollectionJson.txt、AuthRegisterCompletionRequestJson.txt、NativeLoginViewModel.txt、NativeLoginViewModel$completeRegistration$1.txt | 无字段标记、rangeJson/null和请求字段已核对；完整集成条件尚待落实 |
| Hatch走Tigon | network/tigon/transport/TigonTransportFactory.txt、TigonHatchHttpClient.txt | willUseTigon固定true，不能由此断言每次HTTP/2或某个TLS版本 |
| 家族安装初始化与正文ID | auth/login/nativeflow/HatchAuthApi.txt；auth/deviceid/HatchAttestationDeviceId.txt | 初始化等待和ID来源已核对，不能替代最终头证据 |

每项验收区分：模型静态证据、调用链静态证据、本地替身验证、真实请求证据、服务端业务结果。仅有低一层证据不自动升级后一层结论。

## 实施顺序与阶段验收

| 阶段 | 覆盖项 | 产物与通过条件 | 当前状态 |
| --- | --- | --- | --- |
| A 资料与结果准确性 | 前置生日、3/6/7现有识别 | 资料快照及实际发送核对、精确错误文案、旧记录兼容 | 通过（新增保障）；旧轮原始输入来源受阻 |
| B 客户端与路由契约 | 1、4、5、7及序列化 | 固定上下文/代理策略、真实UA、执行器隔离；完整native注入链仍缺证据 | 通过（本轮代码范围），完整原生对齐受阻 |
| C 认证交互 | 3 | 分类、缺依赖说明已接入；高级交互继续接口及恢复尚未完成 | 未执行（完整交互）；Android依赖受阻 |
| D 标准传输适配 | 2 | 可替换传输、本地真实HTTP/2/代理/TLS与故障验证 | 通过（标准传输）；原生Tigon受阻 |
| E 集成及部署 | 本轮已完成项 | 259项回归、前端、备份及8000版本/只读入口检查 | 通过（r5范围） |
| F 单账号现场验收 | 已完成项 | 使用用户提供真实资料，记录完整实际请求和结果；保存后刷新核对 | 未执行 |

每阶段在05登记「通过、失败、未执行、受阻」及证据路径。无法确定契约或依赖的平台能力独立列受阻，不拖成“所有七项都已完成”。先做本地验证和已有数据复核，避免连续注册排查。

现场验收记录开户结果、凭证、本地保存、年龄、候补、地区、条款、激活、准入与聊天；未调用的项目标未执行。若已开户但年龄REQUIRED，保存为需官方核验，沿官方要求处理，不重复注册同一账号。若403拒绝，保留本轮资料一致性、错误原文和网络证据后结束，不自动换身份重试。

## 部署与回退

部署继续使用统一8000、account_manager.db及既有密钥；先备份源文件、静态资源、数据库和密钥，确认无运行中的注册任务再切版本。数据库新增字段先在隔离副本验证，默认兼容旧记录。回退不覆盖发布后新增数据，不清用户账号、邮箱配置和代理配置。

本轮r5已更新代码并重启统一8000；未发起官网注册。完整Android能力、高级认证继续流程和新账号现场验证不属于已通过项，不将部分实施写成七点全部完成。

## 附录A：注册APK内容独立提取包（v1.3）

本次按“提取注册部分，归入方案10”的要求，从已有全量静态提取目录筛选并核验注册及其依赖内容。上文的r5发布与测试属于历史实施记录，本附录没有新增线上测试结果。

### A.1 交付与完整性

- [独立提取包 ZIP](../outputs/muse-registration-plan10-extract-20261202.zip)：3,196个类反汇编文件，压缩后4,807,857字节，便于交给其他工具独立审核。
- [包内说明](../outputs/muse-registration-plan10-extract-20261202/README.md)：范围、限制与阅读顺序。
- [请求响应原始字段](../outputs/muse-registration-plan10-extract-20261202/01-请求响应字段.md)：15个重点模型及接口路径；字段存在不代表必填，布尔默认值须看构造器及调用方。
- [关键方法原始指令](../outputs/muse-registration-plan10-extract-20261202/02-关键方法原始指令.md)：11段完整方法指令，含条款校验、开户入口、基础请求头、安装ID与Tigon选择。
- [逐类索引](../outputs/muse-registration-plan10-extract-20261202/INDEX.json)：class、DEX、方法签名、字段、文件位置、字节数及SHA256。
- [导出脚本](../scripts/export_muse_registration_evidence.py)：本地读取、筛选、校验和压缩；不联网，目标已存在时停止以防覆盖。

样本：`com.facebook.aura`，`18.0.0.8.161` / `1062301896`。

原APK：`D:/systemCache/muse-apk-audit-16ec209406304a8899235543f6d080e0/base.apk`。

APK SHA256：`076b644e92248b41c77b192422e5c73025642ff3acd2df1008c1f36348e78354`。

ZIP SHA256：`c2440bb6616b5aabc40b41f6539e4204ecbeccd0022a5294225e9c43e3349c83`。

原APK哈希与已有MANIFEST一致；选入的3,196个反汇编文件逐一与MANIFEST哈希比对通过；ZIP完整性检查通过。这里复用了已有DEX提取结果，未重新反编译全部APK。哈希核验确认本地样本一致，不证明第三方下载样本的发行签名真实性。

原始DEX和更完整依赖仍在`outputs/muse-apk-registration-review-2026-12-02/original-dex`与该目录下的`bytecode`。本独立包不重复打入原APK/DEX，也不含原始HAR、业务数据库、邮箱验证码或用户登录凭证；未上传到外部服务。

### A.2 阅读调用链

以包内`bytecode/app/com/facebook/aura/`为相对根：

| 层次 | 优先文件 | 核对内容 |
| --- | --- | --- |
| 用户动作与流程控制 | `auth/login/nativeflow/NativeLoginViewModel.txt`及同名协程类 | 首次/重发、验码结果分流、资料与条款确认、completion、年龄系统调用 |
| 临时令牌与认证上下文 | 同目录`HatchTempTokenProvider.txt`、`HatchAuthApi.txt`；`auth/logging/authflow/` | 临时令牌使用、family ID就绪等待、waterfall生命周期 |
| 四步接口构造 | 同目录`HatchAuthApi$start$2.txt`、`HatchAuthApi$sendOtp$2.txt`、`HatchAuthApi$confirmOtp$2.txt`、`HatchAuthApi$registerCompletion$2.txt` | 调用方参数、默认掩码、请求模型、序列化和path选择 |
| 请求/响应模型 | 同目录`Auth*RequestJson.txt`、`AuthSendOtpResponseJson.txt`、`AuthCredentialsJson.txt`及`$$serializer` | 模型字段、默认值、必填掩码及序列化名称；不能只看字段表照抄 |
| 基础网络契约 | `auth/login/hatchauth/HatchAuthClient.txt`、`network/api/StefiHatchPath*.txt` | host、POST、Accept/API版本、可选Authorization、JSON body |
| 实际传输选择 | `network/tigon/transport/`、`network/transport/` | Hatch选择Tigon；Java/native边界 |
| 设备值与provider | `auth/deviceid/`及其`tigon/`子目录、`AuraTigonServiceProvider*` | 安装值来源、provider注册、缺值行为；最终发送仍需独立证据 |
| 开户后状态 | `activation/repo/`、`activation/model/`、`activation/ageverification/` | 年龄、条款与激活各自模型及调用；不是四步成功就全部完成 |

为了保留上下文，包中也包含相邻登录、恢复与认证分支，不代表所有类都是新注册的必经步骤。DEX指令不是原始Kotlin/Java源码，也不能单靠它恢复native实现或服务端规则。

### A.3 四步及分支契约

默认host为`https://hatch-api.meta.ai`，有sandbox改写分支。基础Java头部方法显式加入`Accept: application/json`、`X-API-Version: 1.0.0`，令牌非空时加入`Authorization`；请求体类型为`application/json; charset=utf-8`。该方法没有设置UA，不等于最终网络请求必定没有UA。

| 步骤 | POST路径 | 模型与关键要求 |
| --- | --- | --- |
| 开始认证 | `/hatch/auth/start` | `AuthStartRequestJson`：device_id、waterfall_id、可选id_for_aymh；令牌流程须继续看HatchTempTokenProvider |
| 发码 | `/hatch/auth/send_otp` | `AuthSendOtpRequestJson`：contact_point、region、auth_state、registration_source、能力声明及上下文；首次与重发的silent_auth不同 |
| 验码 | `/hatch/auth/confirm_otp` | `AuthConfirmOtpRequestJson`：auth_state、otp_code、能力和presentation列表及上下文；返回以`AuthCredentialsJson`判定后续分支 |
| 普通开户完成 | `/hatch/auth/register_completion` | `AuthRegisterCompletionRequestJson`：completion_handle、contact_point、姓名、生日、条款版本、上下文，以及按分支存在的password、region、attestation、os_age_range；不能认定所有字段必发 |
| 账号选择分支 | `/hatch/auth/select_account` | `AuthSelectAccountRequestJson`：selection_state、服务端account_ref、supports_reactivation、上下文；不能用本地序号代替account_ref |
| 关联开户分支 | `/hatch/auth/register_completion_linked` | `AuthRegisterCompletionLinkedRequestJson`：使用link_handle和linking_disclosure_version等；不能套用普通completion_handle契约 |

接口路径常量摘自既有静态审计的DEX字段值，完整列表在字段文件中。列出路径不表示它们已由二代实现、已经本轮实测，或均可用于新注册。

### A.4 本次核对后应遵循的APK要求

1. **默认值与调用方实参分开。** 发码三项supports在普通未拒绝NTP入口由`!declinedNtpUpsell`得到true；验码四项supports模型默认true。`encodeDefaults=true`会写出默认值；Python是否能声明它们，还取决于实际交互实现。
2. **首次与重发分开。** 首次`supportsSilentAuth=!isResend`可构造`use_cases=[muse_dry_run]`，重发不直接照搬首次对象。
3. **普通开户与关联条款分开。** `NativeLoginViewModel.onItemizedConsentConfirmClicked`按Completion/Linking目标分流；普通条款确认回到`completeRegistration`。`HatchItemizedConsent.allowsConfirm`要求选择列表长度与items相同、所有mandatory项为true；optional可为false。普通completion模型没有额外的勾选向量字段，不能凭空添加`selected_consents`。
4. **账号选择保留服务端句柄。** `HatchAuthApi$selectAccount$2`使用selection_state/account_ref，调用方supports_reactivation=false。“创建新账号”按钮在ViewModel中回到`restartFromPhoneEntry()`，不是拼造一个`create_new`account_ref。
5. **null、省略与业务空值分开。** 已审调用链的普通completion传入region=null，结合`explicitNulls=false`推导省略该字段；不能推广为发码也不传region，或所有入口都固定null。保留序列化器与调用方共同证据。
6. **两类年龄流程分开。** `os_age_collection`为开户前系统年龄收集，可能提供`os_age_range`；开户后年龄REQUIRED由激活/年龄核验流程处理。真实生日、系统年龄与服务端核验状态不能互相代填，也不能把REQUIRED改报为注册失败或已可用。
7. **设备ID生命周期分开。** `AuraDeviceId.get`读取永久偏好，缺失才生成UUID并保存，再返回大写值；waterfall按认证流程保留或创建。字段表中的device_id并不是每换邮箱就必换的要求。
8. **传输与头部只报告证据。** `TigonTransportFactory.willUseTigon`固定true；不证明Python HTTP/2已复现Tigon。provider存在、provider注册、某域名某请求最终发送是不同证据。原生最终UA、设备头的逐请求注入及签名令牌要求尚未全部确认，后续沿12号追踪。

以上是客户端静态控制流和模型要求，不能据此证明年龄REQUIRED或registrationBlocked的服务端根因。包中的static-evidence含早期审计语境，涉及“尚未证明注册成功”等动态描述须按其时间理解，不能覆盖后续已保存的现场结果。

### A.5 本次验收清单

| 项目 | 状态 | 证据 |
| --- | --- | --- |
| 原APK与已有提取MANIFEST哈希一致 | 通过 | SHA256见A.1 |
| 注册与相关分支内容筛选、逐文件校验 | 通过 | 3,196类，INDEX.json逐项哈希 |
| 字段及关键方法形成可阅读材料 | 通过 | 15个重点模型、11段关键完整方法 |
| ZIP可完整读取 | 通过 | ZipFile.testzip通过；哈希见A.1 |
| native实现及真实App最终请求头验证 | 受阻 | 本次DEX包不包含native实现或新解密抓包 |
| 新发码/新注册、业务代码更新、部署 | 未执行 | 本次交付仅为资料提取 |
