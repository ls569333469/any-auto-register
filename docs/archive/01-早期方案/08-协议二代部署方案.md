# 08 Muse App 协议二代部署方案

修订日期：2026-12-02，Asia/Shanghai。版本：产品流程修订版2，统一发布r5。

**本文件是实施和实际部署基线，已完成代码、隔离回归及统一发布。** 正式入口为<http://127.0.0.1:8000/accounts/muse>；18109预览已停止，原HTML保留为历史参考。架构遵守03，协议依据07，09保留审核问题，05维护唯一验收清单。HTML假数据和模拟过程不是官网注册证据。

r3补充：Shifter用量控制API使用独立Session，关闭系统/环境代理继承且保留TLS校验，避免Reqable桌面抓包代理影响。91项相关回归及部署后用量API实测通过，见[修复证据](evidence/shifter-reqable-proxy-fix-2026-12-02.json)。

## 1. 实际起点与范围

目标：Muse拥有独立账号管理、注册任务与App协议流程，直接调用二代已实现的公共邮箱、代理、任务调度和保存接口。不复制公共服务，不依赖GPT认证接口或Token交换，不固定YYDS、Shifter或JP。

最新发布核对：8000由PID36220运行，build=`muse-app-v2-20261202-r5`、结果schema=2、取证schema=2、`otp_modes=[auto_global_mailbox,manual]`。前端`index-DsZl4ey8.js`的HTTP与本地SHA256一致。r5的259项相关回归、前端构建、候选表单及现场只读详情/刷新通过。r2/r4回归保留为历史范围。以05及[r5发布记录](evidence/muse-r5-seven-point-code-release-2026-12-02.json)为准，D7官网新注册未执行。

r5字段与行为：新前端请求增加`extra.muse_transport`（httpx_h2或requests），默认标准HTTP/2协商；旧API未指定保持requests。两者使用真实产品UA，不伪造Android；HTTP/2仅支持HTTP/HTTPS代理，实际协商可为HTTP/1.1，不回落直连或自动重试。结果增加`profile_validation`、`client_context`和`interaction_requirements`，前端/持久化/安全导出同步；生日原值不进入公开结果。错误说明区分underageRegistration、registrationBlocked和开户后年龄REQUIRED。高级交互、原生Tigon、Android年龄及证明依赖未实现，详见[10方案实施表](10-MUSE-GROK-SEVEN-POINT-IMPLEMENTATION-PLAN.md)。

r4字段补充：`required_interactions: string[]`记录待处理交互类型名；APK的`os_age_collection`等对象字段非null即命中，包括空对象，停止误推进completion。`exit_observations`保存首尾的phase/outcome/ip/country/checked_at/source/reason，`exit_consistency`为same_at_observed_times、changed或unknown；前端详情与安全导出同步，旧记录不补造。尾部探测使用公共代理原快照且不直连对照、不改配置，失败或期限不足不覆盖开户/403事实。业务连接取证补充HTTP/TLS/ALPN/密码套件，缺失保留未知。

r2已增加实际请求URL/method/时序/连接密文保全、条款与资料查询、安装上下文准入查询、未知候补一次有限复查；r3修复公共Shifter控制API环境代理干扰。r4继续复用03公共服务边界，没有改变Android能力声明或提交设备证明。完整交互及服务端年龄核验/拒绝根因仍未验收。

首期数量1、并发1、整轮自动重试0；不是永久限制。未获新注册授权时完成代码与隔离验收；官方挑战/拒绝如实记录，不自动换ID或出口继续开户。

## 2. 03架构必须保持

```mermaid
flowchart TD
  MU[Muse独立页面及字段] --> API[现有 POST /api/tasks/register]
  GU[GPT现有页面及字段] --> API
  API --> TASK[现有公共任务调度 / 配置快照 / 控制]
  TASK --> EXIT[现有公共代理与本轮出口]
  TASK --> MAIL[现有公共邮箱工厂与适配器]
  EXIT --> REG[现有 registry / manifest 分发]
  MAIL --> REG
  REG --> M[MusePlatform → MuseAppRegistrationEngine → MuseAppClient]
  REG --> G[ChatGPTPlatform → GPT自己的执行器]
  M --> ACCOUNT[统一 Account / 公共保存与历史]
  G --> ACCOUNT
  M --> ATT[Muse安装 / attempt / 提交锁 / 密文证据]
  ATT --> MV[Muse专属结果视图]
  ACCOUNT --> MV
```

| 模块 | 复用与实现边界 |
| --- | --- |
| registry、catalog、Muse manifest | 沿现有平台发现与能力检查；不建第三套注册表。当前manifest只有register，未实现动作不能声明已支持 |
| 公共任务层 | 创建、调度、控制、日志、快照、保存仍归现有框架；Muse参数和结果适配封装在插件边界，不复制队列/数据库/调度器 |
| 公共邮箱 | 直接用create_mailbox、resolve_mailbox_account、邮件基线、wait_for_code；供应商差异由已有适配器处理 |
| 公共代理 | 直接用现有任务出口选择、指定代理/代理池/Shifter等能力；Muse消费本轮上下文，不另建配置源或自己生成SID |
| Muse执行器 | 只实现App四步、资料编码、会话绑定、当前条款、挑战识别和只读查询；不混入浏览器注册 |
| 保存 | 正常保存和补存使用公共幂等保存服务；Muse安装/attempt表保留必要协议事实及提交锁 |
| 前端 | 可复用组件；路由状态、表单、数据和结果适配按平台隔离，不合并GPT/Muse业务 |

03历史图的“HTTPS未实现”是当时状态；07后续新增App证据仅更新Muse执行层，不改变公共主干。公共层不再新增Muse硬编码；现存分支向适配边界收拢，不以本次为由重写全平台框架。

### 2.1 与03逐项复核结论

结论：**公共主干一致；下列业务与部署细节是明确的后续修订，不能称为03原文完全相同。** 代码/隔离、发布与只读页面验证已完成；官网注册另按D7验收。

| 03依据 | 08对照与处理 | 判定 |
| --- | --- | --- |
| “复用二代公共链路”：register → Account → save_account → 历史/快照 | 保留同一入口、任务和保存链；Muse执行器禁止自己正常调用save_account | 一致；执行顺序已澄清 |
| “当前代码架构”：registry负责类，catalog/manifest负责能力 | 沿用interface_version=1、id=muse、register能力；schema_version=2仅为Muse结果版本，不升级插件接口 | 一致 |
| “复用二代公共链路”：create_mailbox/BaseMailbox、统一出口 | 直接消费公共服务；不重建供应商或代理配置，指定邮箱由适配器解析 | 一致 |
| “页面与配置”：Muse独立，GPT/iCloud保留，公共运行/历史可复用 | Muse业务视图过滤platform=muse；可复用公共容器，不新增队列或任务历史库；全站管理员总览仍可显示全部平台 | 一致；独立指业务数据与交互隔离 |
| `/platforms/muse`注册、`/accounts/muse`账号 | 根据后续用户要求，改为Muse账号页注册弹窗，旧地址兼容跳转 | 明确修订，不是03原入口不变 |
| 浏览器执行层、HTTPS暂不可用 | 依据07后续成功契约，首期产品只开放App协议；浏览器历史代码保留但不自动回退 | 明确修订，只改Muse执行层 |
| HTTPS段建议curl_cffi、Cookie/CSRF跟踪 | 以07核实的App契约和实际MuseAppClient为准，不强行移植浏览器Cookie/CSRF字段；HTTP库选型不改变插件接口 | 明确修订，传输选择不等于架构一致性证明 |
| “候补才成功”的当时浏览器判据 | App完整凭证确认created，年龄/候补独立；兼容Account.status，不把需核验当invalid | 07证据支持的业务修订 |
| “复用二代公共链路”：Muse无外部上传适配，2FA/补RT/支付后置 | 公共后处理入口保留，Muse当前返回空同步结果；不因GPT已有能力而给Muse开放这些动作 | 一致；本版补明确 |
| 03部署在5174/8011、使用指定库且不重启8000 | 用户最新明确授权清理旧实例，统一新版到8000；保留项目现有账号、配置、密钥，旧库归档 | 已由最新授权覆盖旧约束；现场发布通过 |

插件成功入口维持`MusePlatform.register(email=None, password=None) -> Account`；配置仍为RegisterConfig，邮箱/日志/任务控制由公共层注入。插件公开的其他动作沿`get_platform_actions`/`execute_action`既有扩展点；Muse专属API仅适配结果、交互和本地恢复，不得承担独立调度。

正常开户路径由Muse执行器保全凭证、完成允许的只读聚合，再返回Account；公共任务层保存并更新历史。补存也调用相同幂等保存服务。公共后处理仅在符合现有成功/保存条件后执行；Muse无外部同步适配时不上传任何GPT目标。

### 2.2 再次核对的边界与剩余差异（2026-12-02）

复核03“复用二代公共链路”“页面与配置”“当前代码架构核对与链路图”和“验收与部署顺序”：**公共架构主干一致，业务修订有依据；部署差异已由用户最新统一部署授权解决。**

- 业务隔离是Muse/GPT各有页面状态、表单、任务和账号范围；共用账号表必须按platform查询。共用组件、任务API及全站总览不等于合并业务。03历史共用RegisterTaskPage的图由本版独立业务视图取代。
- Muse安装、attempt、提交锁和密文证据留在现有数据库，是协议域记录；不能再据此新建任务队列、调度器或一套独立账号库。任务执行状态以公共任务为准，attempt只记录本次协议事实及关联引用。
- `services/registration_persistence.py`是公共保存适配入口，最终仍调用`core.db.save_account`；可选插件回调仅用于同事务关联结果，不可让公共层承担Muse协议判断。没有回调的平台保留原保存行为，须用GPT/iCloud回归验证。
- 03的浏览器优先、Cookie/CSRF及“候补才成功”是历史执行器约定；本版依据用户后续要求与07证据采用App协议、完整凭证确认created和独立准入维度。不得将这些差异称为03原文未变。
- 发布目标由用户最新授权确定为8000，前端同源调用API；项目account_manager.db与既存密钥文件保持使用。旧8011库归档到受保护备份目录，旧启动入口转统一脚本。实际进程、资源hash及备份证据见05与发布清单。

本次已完成公共保存适配回归、前后端统一发布及只读页面验收；未向官网发码或注册。

## 3. 按新版HTML落地的产品流程

正式保留现有应用整体导航。HTML仅预览Muse模块，不要求重做全站侧栏。

| 页面/操作 | 最终行为及实施要求 |
| --- | --- |
| Muse账号管理 | 目标`/accounts/muse`独立列表；邮箱、完整device_id/waterfall_id、账号状态、出口和时间；旧`/platforms/muse`兼容跳转，不保留第二套注册表单 |
| 账号统计 | 已保存、候补、需核验、待补存分别计数；候补和需核验可重叠，不能相加当总数 |
| 搜索筛选 | 邮箱/设备ID/流程ID，多维状态；后端分页和统计使用同范围；历史缺ID显示未记录 |
| 待补存 | created且完整凭证可恢复、Account尚未保存的attempt；不混入正常账号或把unknown一概当可恢复 |
| 注册弹窗 | Muse App协议、姓名、生日、邮箱模式、公共服务摘要、1/1/0与确认框；不提供浏览器切换，不固定供应商和国家 |
| 邮箱/代理入口 | 跳转现有`/settings`邮箱配置与`/proxies`；Muse不重建服务商、密钥、代理配置表单 |
| 注册任务 | Muse独立记录；执行、开户、保存、HTTP分别展示；从公共任务按platform=muse过滤 |
| 详情 | 账号/任务/attempt完整关联ID，准入维度、观察来源时间、错误阶段和出口；无证据unknown |
| 导出 | 当前Muse选择/筛选范围的安全记录；不含OTP/Token/代理认证/密文，不走GPT专用适配器 |
| 刷新列表 | 只重新读本地列表和统计，不触发官网查询或注册 |
| 刷新账号状态 | Muse只读动作；未实现前隐藏/禁用，不能接通用恒False有效性检查或重跑四步 |
| 补存 | 本地幂等恢复原账号，不发注册POST，不覆盖备注/密码/后续状态 |

HTML按钮只表达目标交互。统计、ID搜索、只读刷新、待补存查询等须真实接通后再开放，不能用toast或静态数据代替功能。

## 4. 注册请求字段：前后端唯一映射

复用现有RegisterTaskRequest与`POST /api/tasks/register`，不增加Muse专用任务创建API。

| 控件/来源 | 请求路径与类型 | 后端规则与去向 |
| --- | --- | --- |
| 平台 | `platform: "muse"` | Account和任务platform均muse |
| 注册方式 | `executor_type: "protocol"` | MuseApp执行器；结果executor为app_protocol，不能fallback |
| 名 | `extra.muse_first_name: string` | trim且非空→completion.first_name |
| 姓 | `extra.muse_last_name: string` | trim且非空→completion.last_name |
| 生日 | `extra.muse_birthdate: "YYYY-MM-DD"` | DatePicker提交前ISO序列化；后端校验真实日期且早于今天，不替用户改生日 |
| 资料创建确认 | `extra.muse_accept_terms: boolean` | 严格true；不代替具体版本条款确认 |
| 自动领取及收码 | `extra.muse_otp_mode: "auto"`、`email: null` | 公共适配器一次获取并绑定邮箱 |
| 指定邮箱自动收码 | `extra.muse_otp_mode: "auto"`、`email: string` | 公共适配器支持固定地址才执行，否则发码前拒绝，不另领新箱 |
| 指定邮箱手动收码 | `extra.muse_otp_mode: "manual"`、`email: string` | 地址必填；OTP绑定task/attempt/当前步骤 |
| 数量/并发/重试 | `count:1`、`concurrency:1`、`register_retry_times:0` | 后端强制，不能只禁用控件 |
| 延迟 | `register_delay_seconds:0` | 沿公共字段，不新增Muse延迟设置 |
| 邮箱供应商 | 公共配置快照mail_provider | 公共准备层/邮箱工厂解析；Muse不硬编码默认供应商或复制密钥字段 |
| 代理 | 公共配置、任务出口上下文；现有proxy沿公共规则 | Muse不维护另一份代理设置 |
| 地区 | 前端不提交muse_region/region | 本轮探测国家→send_otp.region；completion省略region，不发null |
| 安装/流程ID | 前端不任意生成或覆盖 | 后端持久安装ID+新流程ID，同轮四步绑定；完整返回用于复制 |

三种邮箱UI对应两种wire值：email是否存在区分两种auto。不能把HTML的fixed直接发后端；`/muse/status.otp_modes`是能力字符串，适配器映射后发送auto/manual，不能直接发auto_global_mailbox。

```json
{
  "platform":"muse", "executor_type":"protocol", "email":null,
  "count":1, "concurrency":1, "register_retry_times":0, "register_delay_seconds":0,
  "extra":{
    "muse_first_name":"Demo", "muse_last_name":"User",
    "muse_birthdate":"1990-01-01", "muse_accept_terms":true, "muse_otp_mode":"auto"
  }
}
```

示例不包含供应商和代理认证，由现有公共层提供。当前Accounts.handleRegister复制供应商字段的做法要复用公共请求构造器收拢，不能再维护一份Muse供应商配置。UI的确认框不等于接受任意新条款；仅已有可核对版本授权可复用，新版本/新增同意项再显示内容确认。

## 5. API与交互契约

“补齐/拟新增”均为待实现，不宣称现有API已支持。

| 用途 | 现有接口及目标 | 前后端约束 |
| --- | --- | --- |
| 创建 | `POST /api/tasks/register` | 维持现有task_id返回，提交后轮询当前任务 |
| 任务列表 | `GET /api/tasks`补platform=muse过滤 | 当前无该参数，必须服务端补过滤；GPT列表同样隔离 |
| 详情/日志 | `GET /api/tasks/{task_id}`及`/{task_id}/logs/stream` | 校验实际平台，Muse视图拒绝GPT任务，切平台撤销旧订阅 |
| 结果 | 快照meta.muse_attempts和`GET /api/muse/tasks/{task_id}` | 目标公共快照携带结果及待交互；兼容接口读相同源，不维护重复状态 |
| 输入 | `POST /api/muse/tasks/{task_id}/input` | `{attempt_id,kind,value}`，kind=otp/terms；OTP六位字符串，terms为当前version；过期/错步骤409 |
| 待输入 | pending数组 | 已有attempt_id/kind/email或version/terms；补平台校验、有效期及重启失联协调 |
| 控制 | `POST /api/tasks/{task_id}/stop`、`skip-current` | 不吞控制异常；提交后不宣称撤销开户，保留created/unknown事实 |
| 账号 | `GET /api/accounts?platform=muse` | 补ID搜索、多维过滤；详情、导出核对记录实际平台 |
| 统计 | `/api/accounts/stats`已有muse_dimensions | 补相同筛选范围和待补存统计，不能用全站total或done/registered当开户数 |
| 待补存列表 | 拟`GET /api/muse/attempts?recoverable=true` | created+可恢复凭证+账号未保存；返回安全结构 |
| 补存 | `POST /api/muse/attempts/{attempt_id}/recover` | 修为公共幂等保存，返回account_id及同一结果契约 |
| 状态刷新 | 未实现；拟经公共平台动作分发Muse只读动作 | 发布前定请求/返回类型及能力；不能复用会误写invalid的检查 |
| 导出 | 复用/api/accounts现有导出服务，补Muse安全适配 | 服务端锁定muse和选择/筛选范围；任务记录从相同结果读取 |

平台校验保护业务一致性，仍沿现有面板鉴权；不能据此声称实现了多租户权限体系。

## 6. 结果字段：v2定版，保留现有平铺结构

当前v1实际为平铺registration/credentials/access，与旧08嵌套示例不一致。目标采用schema_version=2，保留平铺类型，补执行/保存字段；旧v1通过兼容适配器读取，不共用同一版本暗改类型。

| 字段 | v2类型/规则 | 展示和存储 |
| --- | --- | --- |
| schema_version / executor | `2` / `app_protocol` | Muse类型，不迁移GPT结构 |
| task_id / attempt_id | string | 关联公共任务/Muse尝试 |
| account_id | integer或null | 公共保存成功回调后才写入 |
| email | string | 本轮实际绑定地址 |
| device_id / waterfall_id | string | 安装持久大写UUID、流程新建；列表/详情/任务/导出一致 |
| abra_user_id / frl_account_id / server_account_id | string或null | 分别取真实返回，不拼接、不替代 |
| stage | string | 实际步骤：start/send_otp/awaiting_otp/confirm_otp/awaiting_terms/register_completion/credentials_received/finished等 |
| execution | queued/running/waiting_input/completed/failed/stopped/skipped/interrupted | 从公共控制和attempt映射，不用stage推断成功 |
| registration | not_started/in_progress/created/rejected/unknown | v1 not_created按证据转换，不明为unknown；GET失败不撤销created |
| credentials | not_received/received/stored/unconfirmed | stored要求密文保全成功；received不代表已保存 |
| persistence | not_applicable/pending/saved/recovery_only/failed | saved须真实account_id，独立于远端事实 |
| result_code / message | string | 摘要不代替独立维度，wire错误原值保留 |
| http_status | integer或null | 与开户/失败阶段绑定，不被最后GET200覆盖 |
| error | `{stage,http_status,server_type,message}`或null | 脱敏错误；具体拒绝原因无证据则unknown |
| access | object | age_verification/waitlist/geo_access/terms/activation/hatch_access/vm/chat；沿account_status既有枚举，缺失unknown |
| access_observations | array | 安全观察：来源、阶段、HTTP、时间与状态；冲突不静默覆盖 |
| registration_exit | `{ip,country,checked_at,source}`或null | 本轮观察，不含代理认证；历史缺时间不补造 |
| send_otp_region | 两字母国家或null | 本轮探测生成；Account.region仅表示该发码地区，不等于服务端准入地区 |
| evidence_storage | saved/incomplete/failed/unknown | 证据失败独立显示，保留created |
| retryable / recoverable | boolean | 首期不自动重开；recoverable只指原凭证可本地补存 |
| created_at / updated_at | 带时区ISO时间或null | 区分开户/任务/状态观察时间，前端按本地展示 |

```json
{
  "schema_version":2, "executor":"app_protocol",
  "task_id":"example-task", "attempt_id":"example-attempt", "account_id":101,
  "email":"demo@example.test",
  "device_id":"11111111-1111-4111-8111-111111111111",
  "waterfall_id":"22222222-2222-4222-8222-222222222222",
  "stage":"finished", "execution":"completed", "registration":"created",
  "credentials":"stored", "persistence":"saved", "result_code":"created_waitlisted", "http_status":201,
  "access":{"age_verification":"not_required","waitlist":"joined","geo_access":"unknown","terms":"not_accepted","activation":"incomplete","hatch_access":"unknown","vm":"not_provisioned","chat":"unknown"},
  "retryable":false, "recoverable":false
}
```

示例仅为目标字段子集，不是现有API实测。Account.extra.muse_result、attempt.public_json、任务快照、详情和安全导出共用序列化器；保存/补存成功统一回调更新account_id/persistence。任务历史保留当次快照，后续只读刷新不改写开户历史。

Account.status仍兼容registered/waitlisted等；年龄required不写invalid。Account保存当前账号，attempt保存协议事实，Task保存执行状态，通过ID关联，不维护三套独立成功布尔值。密码/备注/后续订阅状态在恢复时保留。

## 7. 必须落实07经验

| 07依据 | 实现和验收要求 |
| --- | --- |
| 22、23 | encodeDefaults/explicitNulls语义：false和空列表保留，null不输出；completion省略region；能力只声明真实支持。以请求形状验证，不只看HTTP201 |
| 22、23、36 | 安装ID持久、waterfall每流程；token/auth_state/handle取同轮响应，不重放成功历史句柄；换邮箱不意味着必换device |
| 21、25、34 | 先取连接再耗尽正文；出口探测与业务连接分别取证，代理网关peer不是住宅出口 |
| 26、27、32 | created与年龄required可共存；用Abra读准入。无生日回读不宣称填错/保存正确的因果结论 |
| 29–31 | CONNECT HAR/URL只佐证目标，不当完整正常App POST，不补造正文 |
| 34成功轮052729Z | 201/201/200/201、完整凭证、当前无需核验、最终候补；独立TOS未接受、未激活，不写可聊天 |
| 35拒绝轮054119Z | 201/201/200/403 registrationBlocked、无凭证；rejected，不做账号GET，不自动重开 |
| 36对照 | 未发现会话串用，具体拒绝规则仍未知；保存类型/HTTP/阶段，不宣称IP、域名或ID已定位为原因 |

发码region跟随出口是用户选择的产品策略，不是APK已证明的强制来源规则。使用公共服务当轮实际出口，国家未知停止，不默认JP或直连回退。

## 8. 实际执行和故障收尾

顺序：能力/字段 → 密钥与既存密文可解密/可写预检 → 公共代理快照与本轮探测 → 邮箱能力校验/获取或绑定 → 邮件基线 → 安装/attempt锁 → start/send/收码/confirm → 当前版本条款确认 → 持久提交意图 → completion一次 → 执行器密文保全凭证 → 允许的只读查询与聚合 → `MusePlatform.register()`返回Account → 公共任务层幂等保存 → 保存回调更新attempt/账号/快照 → 公共日志、历史、后处理和页面刷新。

执行器不得为提前保存而直接调用公共数据库save_account。已取得Account后若聚合/控制/存储出现异常，通过既有已开户收尾机制把Account交还公共任务层保全并保存；不得因此重跑register。保存成功后用户另行“刷新状态”，通过既有平台动作接口完成只读更新，不再进入注册执行链。

本地可发现的错误必须在领取邮箱/发码前阻止。当前AppJournal在领取邮箱后创建，须修正，不能以注释当实现。TTL从同轮会话首次使用起算，等待收码不延长，不换SID继续。

| 情况 | 真实结果和后续 |
| --- | --- |
| 预检/国家未知 | not_started及错误阶段，无账号，不领邮箱/发码，不默认JP |
| 收码读取/超时 | 独立错误与阶段，不换邮箱重开，不打印OTP |
| 官方挑战/条款 | waiting_input和准确类型；仅支持的交互继续，其余正常官方入口处理 |
| completion明确403 | rejected+原server_type；无凭证不建账号，不再投 |
| completion已发无响应/坏JSON/缺必要凭证 | unknown+持久提交锁，不推断成功或失败，不重发 |
| 完整凭证但Account保存失败 | created+stored/recovery_only，仅补存原账号 |
| GET失败/停止/Skip/TTL | 保留created和凭证，控制异常不得吞掉，不继续下一GET；走安全保存收尾 |
| 重启 | 等待槽失联标interrupted，已提交未确认保留unknown；不假pending，不自动续码/开户 |
| 重复补存 | 幂等返回相同账号；并发锁，不覆盖密码/备注/后续状态，不执行注册POST |

关闭窗口只关视图，停止按钮才调用公共控制。提交后不能保证撤销服务端开户，不能显示“停止=未开户”。只有完整凭证可恢复才开放补存；unknown先核对原证据，不能一概提供补存成功按钮。

## 9. GPT隔离和字段贯通验收

1. Muse请求platform=muse，GPT为chatgpt；账号/统计/分页/详情/任务/导出/恢复都核对实际平台，服务端不能只靠前端过滤。
2. 共享组件按平台渲染，表单/筛选/选择ID/任务ID/本地缓存隔离；切平台清旧轮询，Muse输入不投GPT任务。
3. GPT路由、执行器默认、邮箱代理、Token和保存行为不改成Muse规则；1/1/0仅约束Muse首期App。
4. 三种邮箱UI→两种wire、日期/boolean、指定邮箱能力、无muse_region等请求测试；v1兼容、v2序列化、保存回调结果测试。
5. 从真实前端入口保存后刷新/重开，对照列表、详情、任务、历史、导出字段一致；按钮可点或构建通过不代表验收。

## 10. 实际部署顺序与完成条件

隔离测试在导入数据库前设置临时DATABASE_URL和密钥。部署沿现有本机服务，不再新增生产系统。保持用户未提交工作及运行数据。

| 阶段 | 必须交付 | 当前状态 |
| --- | --- | --- |
| D0 | 本08、03架构对照、07经验、字段和HTML流程核对 | 通过（文档） |
| D1 | 09 A04–A08：保存回调/幂等恢复、控制异常、重启协调、连接取证、密钥预检 | 通过（代码/隔离） |
| D2 | Muse页面闭环，公共服务直接接入，平台过滤，统计/搜索/补存/导出与能力控制 | 通过（隔离真实React流程） |
| D3 | 四项复现转回归；断线/429/5xx/缺凭证/磁盘失败；受影响GPT/iCloud公共回归 | 通过：253 passed、14 subtests passed |
| D4 | 最终diff、数据库与密钥可恢复备份、迁移兼容、前端构建、唯一版本和回退点；核清第2.2节部署目标差异并记录实际端口/进程/库及发布范围 | 通过：可恢复备份、权限、构建及目标核对 |
| D5 | 按用户最新授权统一发布到8000；核对PID、后端build、实际JS及能力 | 通过：8000同版本r1，静态hash一致 |
| D6 | Muse/GPT各自真实入口、平台过滤、保存后刷新、日志/历史/导出，不加载旧缓存 | 通过（发布后只读）；新开户保存刷新见D7 |
| D7 | 经授权单次官网验收：本轮路由→公共收码→条款→四步→凭证→Account→刷新/导出 | 未执行 |

D1–D3达标才准备发布。D7遇服务端拒绝，运行部署事实可单独记录，成功路径仍未通过；不能反复换身份凑成功。失败/受阻列具体证据，不以“已部署”覆盖业务失败。

发布记录包含：代码/构建标识、构建时间/JS文件、备份与迁移、配置来源、PID、运行status、真实task/attempt/account引用及各项结果。Token/OTP/代理密码不公开。

回退先停止新任务，保全运行attempt与凭证；核对数据库兼容，不能用旧库覆盖发布后的新账号。密钥与密文匹配，实际验证解密/恢复；回退后重查运行版本及只读数据一致性。

## 11. 尚未交付及文档关系

当前不承诺已实现独立tos/profile、已存账号只读刷新、标准HAR下载、安装ID导入、密钥轮换或跨进程续码。未实现就隐藏/禁用，不用HTML表现代替。

03约束公共架构，07保存协议证据；08为当前产品流程/字段/实施/部署基线；09保存审核问题，泛称“统一页面”仅指Muse内部去重和公共组件复用；05是唯一验收清单。文档通过、模拟通过、代码完成、部署完成和官网结果分别记录。
