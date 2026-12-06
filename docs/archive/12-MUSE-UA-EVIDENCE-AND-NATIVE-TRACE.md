# Muse UA取证实施与底层静态追查

日期：2026-12-02。初始范围：按四步UA方案更新代码、静态核对既有APK、本地接收端验收。随后用户明确要求部署，已更新8000实例；没有官网注册、发码、登录或代理/IP/安装ID调整。

## 实施结果

| 工作 | 状态 | 结果 |
| --- | --- | --- |
| 四步和状态查询的最终UA取证 | 通过 | requests读取Response.request的PreparedRequest；httpx读取build_request及send返回后的request，覆盖发送钩子可能修改头的情况 |
| 密文与公开摘要隔离 | 通过 | 密文保存request_headers和user_agent_evidence；公开增加user_agent_observations，只含stage、source、adapter、available、matches_configured；不新增UA原文或请求头副本 |
| 两种适配器本地接收验收 | 通过 | 每种模式四步+5次状态查询，共9个请求；PreparedRequest/最终Request、密文头及本地接收头一致 |
| 来源分类和改写识别 | 通过 | 显式值、库默认值均由本地接收端核对；发送钩子改写UA时保留实际值，matches_configured=false |
| 静态追查native配置 | 通过（至JNI边界） | 注册默认provider把AuraUserAgent.getInstance()送入底层服务构造器并传入initHybrid；native最终头部策略仍未知 |
| CrudoNet接入注册链证明 | 受阻 | 该独立分支可确认写入User-Agent，但未找到注册TigonHatchHttpClient绕经该拦截器的证据 |
| native最终注册请求UA | 受阻 | 没有原生函数实现的完整数据流证明或注册实包，不推断是否覆盖、追加、忽略 |
| 生产部署 | 通过 | 用户随后要求部署；在线修订ua-evidence-20261202-1，8000/PID19484，页面200，数据/密钥/资源一致 |
| UA导致年龄核验/403的因果验证 | 未执行 | 本轮没有官网业务测试；本地通过只说明取证准确 |

## 代码与字段

- `platforms/muse/app_transport.py`：保持USER_AGENT原常量；两适配器增加last_user_agent_evidence和last_request_headers，逐请求重置，来源为explicit/library_default/session_default/absent。没有最终请求对象时available=false、matches_configured=null，不用配置值冒充观测值。
- `platforms/muse/app_protocol.py`：四步和状态查询统一采集；成功/HTTP拒绝记录最终头，传输异常尽可能记录已构造请求，无法获取时保留未知；public只使用安全投影。同一步响应读取失败不会重复添加UA摘要。
- `platforms/muse/app_registration_engine.py`：阶段发布和异常结果保存user_agent_observations。沿用原密文证据、公开结果持久化通道；未新建一套邮箱、代理或账号状态源。
- `services/account_export.py`：安全结果导出同步增加user_agent_observations，只导出公开投影；本地测试验证落库后读取、导出仍不含密文中的UA原文或请求头。
- `tests/test_muse_standard_transport.py`：在原本地TLS/CONNECT/HTTP2接收器上补HTTP/1.1注册响应及完整读取请求正文，新增7项测试，覆盖两适配器各9请求、库默认、钩子改写和SQLite密文/公开读取。

私有结构示例：

```json
{
  "request_headers": {"User-Agent":"SnowAutoRegister-Muse/2.0 (Python protocol client)"},
  "user_agent_evidence": {
    "source":"explicit", "adapter":"requests", "available":true,
    "actual_user_agent":"SnowAutoRegister-Muse/2.0 (Python protocol client)",
    "matches_configured":true
  }
}
```

实际request_headers还含其他头，只进入既有加密证据，不应粘贴私有取证全文到外部审核平台。

公开增量示例：

```json
{"user_agent_observations":[{"stage":"start","source":"explicit","adapter":"requests","available":true,"matches_configured":true}]}
```

现有client_context.user_agent是原有配置说明，本次没有新增公开UA原文。available指最终或已构造请求对象可读取，并非证明服务器收到；只有本地接收测试有独立接收侧对照。网络中断记录不能声称已经发送或服务端已经接收。

## APK静态证据链

输入APK SHA256：`076b644e92248b41c77b192422e5c73025642ff3acd2df1008c1f36348e78354`。本次只读复用既有APK，未操作MuMu或读取账号私有数据。

原始提取：`outputs/muse-apk-registration-review-2026-12-02/bytecode/`。

1. `HatchAuthClient.headers`构造业务基础头；`TigonHatchHttpClient`自身没有直接设置UA的证据，不能据此推断底层不带UA。
2. `TigonTransportFactory.reportingClient`构造`TigonHatchHttpClient`，默认provider在`TigonHatchHttpClient$1.invoke`里调用`AuraTigonServiceProvider.get()`。
3. `AuraTigonServiceProvider$tigonHttpClient$2.invoke`调用`createNoiseEnabledClient`。后者偏移0x08–0x12读取`AuraUserAgent.getInstance()`到v4；0x92把v4作为第一个String参数传给`TigonHttpClientWithNoise$TigonHttpClientWithNoiseServiceHolder`构造器，随后包装为GJq。
4. 从APK新提取的ServiceHolder构造器继续把该String传给`initHybrid`。`initHybrid`标为native，到此可证明值到达原生初始化边界；没有证明其最终作为哪条请求头发送、是否被覆盖。
5. 独立的`TigonCrudoNet$factory$2`把UA supplier交给GIr；GIr创建GIs拦截器。新提取的`GIs.ARE`明确读取`fullUserAgent`并对请求Map执行`put("User-Agent", set(value))`。CrudoNet与Hatch默认客户端共享底层服务不等于共享该请求拦截器，未证明注册链使用GIs。

新提取文件在`outputs/muse-ua-native-review/`：`X_GIs.txt`、两种ServiceHolder、`com_facebook_tigon_TigonXplatService.txt`和`index.json`。提取脚本`outputs/inspect_muse_ua_native.py`可复核APK哈希、DEX来源与指令；没有修改APK。

**最终静态结论：已找到UA配置流入注册默认底层服务的证据；注册请求线上实际UA仍未知。二代不据此改成Android FBAN字符串。**

## 本地验收证据与限制

最终报告：`outputs/muse-ua-regression.xml`，276项通过，1条既有Starlette/httpx弃用警告。包含Muse、Shifter、任务控制和本次公共邮箱回归。早期HTTP/1.1接收器未完整读取请求正文导致的连接失败已修正，最终报告为修正后的完整回归。

本地真实TLS/CONNECT两模式UA比对、库默认和发送钩子改写检查通过；密文证据落临时SQLite后重新读取，UA原文只在解密记录出现，公开新增摘要不含请求头。所有测试使用隔离数据库和本地临时证书。

本次没有调整网络路由、证书校验、零重试、禁止重定向或生产部署；没有更新安装ID、能力声明或Android设备头，也没有把本地验收称作官网注册通过。

上述“没有生产部署”为初次本地验收时的范围；用户随后明确要求部署，更新如下。

## 授权部署结果

部署前重新执行276项回归，通过；报告`outputs/muse-ua-release-regression.xml`。确认无pending/running任务后，仅重启已核对身份的本项目8000进程。当前server PID19484、启动器42516。

`GET /api/muse/status`实际返回`user_agent_evidence_revision=ua-evidence-20261202-1`；既有build仍为`muse-app-v2-20261202-r5`，邮箱修订仍为`maliapi-20261202-1`。`GET /accounts/muse`返回200。新记录会在后续用户任务中采集，本轮没有为验收发起注册。

发布前后：账号5、任务23、日志22、配置117、尝试9、安装1；逐表内容哈希、密钥哈希、static/index.html及候选源码哈希一致。证据`outputs/muse-ua-deployment-check.json`。

备份索引`outputs/muse-ua-release-backup-path.txt`：保存SQLite在线备份、密钥、发布前状态接口文件和候选源码；UA改动前transport/protocol另见`outputs/muse-ua-backup-path.txt`。不将候选源码快照称为全部改动前源码备份，不用旧数据库覆盖后续用户新增数据。

## 四项后续方案清单

用户补充的四项方案作为后续范围记录，未据此扩展本轮实施：

上表与以下原清单为UA发布时快照。用户后续要求继续后的增量与最新完成范围见本文末节，不把历史“未执行”作为当前所有项目的状态。

| 项目 | 状态 | 下一步与边界 |
| --- | --- | --- |
| 传输 | 部分通过 | 既有协商取证和本地TLS/代理/断线测试保留；原生Tigon接入受阻，不复制指纹或改名冒充 |
| 能力声明 | 未执行 | 先补响应/继续请求契约，再实现账号选择、披露条款状态机及恢复，验收后启用对应声明；Android系统年龄/证明受阻；silent_auth_capability未实现 |
| 设备信号 | 未执行（逐头完整表） | 逐头核对provider注册、域名和缺值处理；本次provider初始化发现不等于各个头已实际注入注册请求，不加随机或伪造值；安装ID保持原持久值 |
| 出口方式 | 未执行（策略改动） | 每轮仍派生sid，一轮固定快照及期限；是否沿用任务sid为独立行为改动，本轮不调整；前后出口一致不代表全程一致 |

22:35与22:38已知结果和邮箱修复见`docs/11-MALIAPI-FIX-AND-MUSE-STATUS-HANDOFF.md`。这些差异目前未被证明能解释两轮不同结果；也不能由“没有停在交互分支”反向证明能力字段绝不影响服务端决策。

## 用户随后授权的现场单账号实测

用户在部署后明确要求直接实测，因而在前述本地验收与部署之外增加一次正式任务；此前“未执行官网注册”为当时范围，现以本节为最新状态。仅一账号、一并发、重试0，不更换安装ID；使用既有公共YYDS邮箱与Shifter服务、httpx_h2，生日采用用户此前提供的1990-01-01，姓名xue/qiu。

任务`task_1796224692009`；邮箱`ml3dxtoine09f@20220108.xyz`。四步HTTP状态为201/201/200/201，注册created，凭证stored，账号saved。最终结果`created_age_verification_required`：年龄required、候补joined、激活incomplete、条款not_accepted、VM未创建；开户条款确认与开户后tos_status的产品条款状态分别记录，不能因此声称账号已经完全可用。

本轮出生日期实际提交与任务快照一致，记录年龄36岁。首尾出口58.65.63.139/JP，在两个观测点一致，不证明所有中间请求出口相同。

9条密文请求头的UA均与原常量一致，来源explicit、适配器httpx_h2；四步和5次状态查询均覆盖。公开新增摘要9条、安全导出9条；重新读取数据库确认凭证密文和账号保存存在，本轮安装ID与当前持久安装ID相同。本轮不是独立服务器抓包，实际接收端UA的独立比对证据仍来自本地测试。

证据：`outputs/muse-ua-live-task.json`、`outputs/muse-ua-live-result.json`、`outputs/muse-ua-live-evidence-validation.json`。没有重放凭据、自动重试、提交年龄核验或进一步开户。UA取证现场通过不等于年龄核验或403根因已修复。

## 四项后续：首次代码增量与部署（2026-12-02）

用户要求继续后，本轮对照方案10的APK材料，落实普通completion的文本逐项条款和设备头静态证据表。没有新发码、新注册或修改安装ID/代理会话策略。四项整体尚未全部完成，以下区分已交付与剩余工作。

### 条款代码更新

- 新增`platforms/muse/app_terms.py`。仅接收`proceed_to_completion`、有效completion_handle、明确itemized_consent_screen、有效tos版本、完整screen和条目模型的普通开户分支。逐条mandatory必须为布尔、title必须有内容；未解析的token链接暂不支持，保留待处理状态，不把缺字段或关联披露当作普通条款通过。
- `app_contract.py`只对上述已验证的普通条款移除对应阻塞标记。NTP、账号选择、检查点、系统年龄、设备证明等同时存在时仍阻止；畸形requires_consent值不被清掉。通用supports和presentation列表仍保持原值，未将有限支持冒充完整认证交互。
- `app_interaction.py`在现有task/attempt输入槽上验证当前确认nonce、版本、内容摘要、选择数量、严格布尔类型及必选项。重复提交、过期、错流程及旧nonce均拒绝；公开槽返回深拷贝，不能通过读取结果修改服务器待确认内容。普通条款的旧版本字符串提交保留兼容。
- `app_registration_engine.py`在开户前将完整条款与用户确认回执写入现有加密AppJournal；确认保存失败则`terms_evidence_unavailable`，不提交开户；用户拒绝则`terms_declined`，不提交开户。保存后再次检查任务停止/代理期限。公开只增加terms_confirmation状态、呈现方式和数量，不复制确认nonce、摘要或条款全文。
- `app_protocol.py`在complete前再次校验确认结果。选择向量只作本地校验和加密回执；网络仍使用APK已有的tos_content_version，不新增selected_consents等字段，也不修改原四步路径、UA和传输策略。
- 前端新增`MuseTermsConsent.tsx`，以正文、必选/可选复选框和接受/拒绝操作展示条款，不预选。服务端文字作为React文本展示，不执行HTML。待处理输入放在任务窗口顶部；普通条款没有可读正文时，界面禁用接受并提示核对。结果面板与安全导出同步terms_confirmation，旧结果不补造确认状态。

认证输入槽仍在内存里。加密回执留存与“进程重启后继续认证”是不同能力，本次没有实现后者；重启后不自动开户。

### 四项最新验收范围

| 项目 | 本轮已通过 | 未完成或受阻 |
| --- | --- | --- |
| 传输 | 复用标准HTTP/2、TLS/CONNECT及故障回归；本次回归继续通过 | 原生Tigon接入、原生最终头策略受阻；没有声称标准HTTP/2等于Tigon |
| 能力声明 | 普通completion文本逐项条款展示、校验、拒绝停止、密文确认留存、摘要与导出 | token链接解析、完整账号选择/NTP/恢复/双因素、认证重启恢复未完成；Android年龄与证明受阻；能力开关未提前开启 |
| 设备信号 | [14号逐头静态证据表](14-MUSE-DEVICE-HEADER-EVIDENCE.md)，补查Interceptor→NativeProvider→Helper、六个provider的DI集合绑定及缺值处理 | 真实App逐请求头值、native域名过滤与最终注入未完成验证；二代未接入Android头 |
| 出口方式 | 同流程显式代理、期限和无直连回落保持，相关回归通过 | 跨任务沿用sid/安装到稳定会话映射未实施；原任务派生策略保持；首尾观测不代表全程 |

### 测试与部署

300项相关隔离测试通过，报告`outputs/muse-terms-final-regression.xml`。新增24项覆盖普通/逐项条款、真实HTTP输入入口、严格必选与布尔检查、旧nonce/摘要/版本、其他挑战不绕过、加密保存与导出、拒绝/存储失败不开户、停止/超时清理。既有重启和开户零重复提交保障继续回归通过。测试只使用假HTTP、临时数据库和本地TLS服务，没有访问目标平台注册。

前端构建通过；候选页面从Muse任务窗口实际勾选必选项、保留可选未勾选、提交与拒绝，浏览器均拦截为模拟响应，并核对nonce/摘要/向量和文本转义。报告`outputs/muse-terms-candidate-ui.json`。生产只读检查详情及刷新均通过，新增“开户前条款确认”字段可见；报告`outputs/muse-terms-live-ui.json`。没有现场注册验证本轮新分支。

已更新统一8000：状态接口返回`completion_terms_revision=completion-terms-20261202-1`，build仍为r5，UA及邮箱修订保留。发布时server PID23484、launcher14268；PID只表示本次记录，不作为后续进程定位依据。

发布前确认无pending/running任务。源码改前备份索引`outputs/muse-terms-backup-path.txt`，发布备份索引`outputs/muse-terms-release-backup-path.txt`，包含改前源码、旧static、SQLite在线备份及原密钥。发布前后账号6/任务26/日志25/配置117/尝试12/安装1一致，逐表内容和密钥哈希保持，在线static与候选构建逐文件匹配。证据`outputs/muse-terms-deployment-check.json`。

本轮修复的是已知契约下的条款处理与证据留存，不能据此宣称服务端年龄核验或registrationBlocked根因已解决。

## 2026-12-03 用户连续两轮实测：核心问题仍存在

用户在更新后亲自发起两轮测试，本次只读复核日志，没有额外发码或注册。[两轮安全对比记录](evidence/muse-consecutive-user-tests-2026-12-03.json)。

| 项目 | 第一轮 task_1796227239686 | 第二轮 task_1796227386081 |
| --- | --- | --- |
| 开户完成响应 | 201，created_age_verification_required | 403，registrationBlocked |
| 凭证/账号保存 | stored/saved | not_received/not_applicable |
| 开户前条款 | standard，accepted | standard，accepted |
| 提交资料 | 快照与实发一致，年龄25 | 快照与实发一致，年龄25 |
| 安装上下文 | 与第二轮相同 | 与第一轮相同 |
| 流程ID | 本轮独立生成 | 与第一轮不同 |
| 观测出口 | 219.104.168.141 / JP | 193.116.13.101 / JP |
| 首尾探测 | 本轮一致 | 本轮一致 |
| 实际客户端配置 | Python / httpx_h2，native_tigon=false，android_device_signals=false | 相同 |

结论：用户描述的本次“先创建账号、下一轮拒绝”已由两轮日志复现；第二轮在最终开户步骤被服务端拒绝，不是邮箱未收码或条款输入未确认。第一轮仍需年龄核验，未达到正常可用。两轮均为普通条款，未实际触发本次新增的itemized分支。该对比不能确定服务端拒绝的具体信号，也不能推广为所有环境严格只能创建一个账号。

验收状态：本轮协议条款/取证增量通过，不代表已复现原生App环境；连续注册表现与完整可用账号目标未通过。不得仅因H2、四步路径及HTTP成功而标为原生对齐，也不把轮换安装ID/IP当作已经定位和修复。

## 2026-12-03 原生接入研究

用户要求研究Tigon与真实Android信号接入，结果见[15号接入研究](15-MUSE-NATIVE-RUNTIME-INTEGRATION-RESEARCH.md)。本轮核对APK arm64/JNI依赖、SDK公开资料、ANDROID_ID作用域及MuMu现有运行环境，未发现可验证的受支持Windows/Python原生接入资源。官方App已有Android运行环境，可用于人工正常流程对照，但不等于满足“脱离App”目标。没有新注册、导出运行身份或修改生产执行器；原生接入仍未完成。
