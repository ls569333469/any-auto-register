# Muse App 差异解决方案

日期：2026-12-02，Asia/Shanghai。承接07第三十三节、08部署基线、09公共服务边界。本文落实差异的解决路径，执行状态统一登记在05，不替代08。

后续实施统一采用[10方案v1.1](../10-MUSE-GROK-SEVEN-POINT-IMPLEMENTATION-PLAN.md)。APK复核补充：os_age_collection是开户前系统年龄收集标记，与开户后REQUIRED分开；r4统一停止是保守处理，尚未复原原生osAgeRange/rangeJson/null路径。发码模型默认、调用方实参及首次/重发条件分别核对，不能由默认值直接推断实际请求。本文其余交付状态保留r4历史范围。

## 1. User-Agent 与设备上下文

现状：MuseAppClient未显式传User-Agent，requests会在PreparedRequest中加入其默认值。APK另有AuraTigonHttpClient.headersWithPolicies按addUserAgent开关添加AuraUserAgent，但本轮确认Hatch实际入口是TigonHatchHttpClient，不能把另一adapter的开关直接套到注册请求。

已核对路径：TigonHatchHttpClient.executeInternal编码正文、取得observer额外头，再经buildTigonRequestInternal构建请求并enqueue。resolvedHeaders合并授权、Content-Type/Length、条件OHAI analytics tag与request.headers，此方法未直接调用AuraUserAgent或addUserAgent；UA是否来自底层native配置仍待实际证据。解决路径是继续沿真实client factory和native配置定位，而非修改无关adapter。Python客户端保持如实标识；标准HTTP实现升级以协议兼容性为验收目标。

验收：四步逐条保全PreparedRequest头，确认请求策略是否采用；加密记录保存原值，公开结果只显示已核对状态和字段名。已存在的完整HAR采集可复用，无需另建一套抓包服务。

## 2. 传输实现

现状：requests/urllib3与APK Tigon是不同实现。TigonTransportFactory.willUseTigon固定true；AuraTigonServiceProvider还配置Fizz、HTTP/2、OHTTP等路径。一个HTTP/2客户端不等于Tigon。

本轮修复：connection_evidence增加从当前业务连接读取http_version、tls_version、alpn、tls_cipher，在关闭流或耗尽正文前采集。分别容错，缺失记未知；保留网关peer和tunnel_host，禁止将网关解释成住宅出口。现有捕获记录和准入查询记录直接复用该结构。

后续方案：若目标是标准HTTP/2互操作，可在Muse传输层抽出post/get/close适配器，保留显式代理、TLS证书校验、禁止重定向、超时、关闭资源及零重试语义，再用本地HTTP/2服务验证。若要求原生Tigon行为，则使用受支持的Android运行时/开发版调试入口取得证据，不将Python transport更名为Tigon，也不复制TLS指纹作为修复。

验收：逐请求HTTP版本、TLS、ALPN和连接目标有现场记录；协议升级后先通过本地故障注入，不用连续开户试探。

## 3. 能力声明与交互实现

07已落实普通入口：beginOtp → claimOtp → requestOtp → sendOtp$2，afterDeclinedUpsell=false时发码三项supports为true；首次发码还存在silent_auth_capability。当前Python对应能力未实现。

解决方案是扩展现有app_interaction与MusePending，而非单改布尔值：

| 能力/返回分支 | 所需实现 | 通过条件 |
| --- | --- | --- |
| account_selection / inactive_account_labels | 解析候选账号、展示状态、接收用户选择并绑定原auth_state | 不把既有账号登录当新注册，不丢本轮waterfall |
| muse_link_transparency / disclosure_presentations | 渲染服务端披露、版本、逐项内容；保存用户选择 | 以当前响应原文和版本确认，不自动接受新内容 |
| NTP upsell / account choice / two-factor | 解析分支与允许动作，支持取消、返回及必要用户输入 | 按对应接口契约继续，缺失端点时保留待处理状态 |
| reactivation | 展示原账号状态与服务端动作，单独确认恢复 | 不自动恢复账号，不归为新开户 |
| silent_auth_capability | 实现服务端要求的静默认证处理链和真实平台依赖 | 有真实完成能力再声明，不用占位值代替 |

每项实施顺序：提取实际响应模型和继续请求方法 → 后端状态机 → 前端交互 → 密文持久化与中断恢复 → 隔离契约测试 → 启用对应能力。当前前端只有otp/terms两种输入，后端confirm_otp遇到其他挑战停止，故尚不能验收这些能力。

## 4. 设备头及安装生命周期

将设备字段拆为三类：本客户端持久安装/流程ID、真实Android运行时信息、服务端下发或平台签名令牌。建立provider → interceptor → client factory → Hatch request的调用链表，记录适用域、启用条件、缺值行为、缓存生命周期。

AuraTigonServiceProvider.createConfig中出现DeviceIdentifiersInterceptor排序配置，但还需追踪interceptor实际注册和执行路径。优先核对X-FB-Device-ID、X-ANDROID-ID、family ID的来源和适用请求；USDID、machine-id等走真实生成/下发链路，不用随机字符串代替。

安装ID保持该客户端安装域持久化，waterfall按认证流程管理；支持显式区分多个真实安装上下文时，必须配套存储、任务归属和恢复规则。旧成功安装身份不复制到其他客户端，每邮箱换ID不列为默认方案。

验收：每个头均有实际消费者、值来源、适用域和缺值行为证据；不能仅凭存在provider就全局添加。

## 5. 出口核验

复用公共代理服务，不在Muse重建Shifter配置。单轮代理URL和截止期限锁定，核验只观察、不派生新sid。

已实施并部署r4：公共代理check_connectivity增加compare_direct=False只读模式，配合persist=False使用原代理快照，不直连比较、不派生新sid、不回写配置。开户完成或提交后拒绝时，在期限允许的情况下执行一次尾部观测。停止/跳过/期限不足标未执行，异常或无效IP/国家记失败，不覆盖已收到凭证或403。

已接入结果字段：exit_observations=[{phase, checked_at, ip, country, outcome, reason}]；exit_consistency取same_at_observed_times、changed、unknown。前后端和导出同步。两个时点相同仅说明探测时点一致；业务socket记录单独保留，服务器所见IP仍需服务器回显。

## 6. 结果识别与验证顺序

复用现有registration/access/persistence分维度。registrationBlocked保留最终拒绝；ccv_required保留已开户且需要年龄核验；null保留unknown。不以HTTP 201单独判完整可用。

已完成传输观测、代理尾部观测与展示、真实Hatch adapter定位；设备interceptor实际注入和完整交互能力仍待落实。后续按交互逐项实现能力，通过隔离测试后再做获授权的单账号业务验证。每次验证保留原请求与结果；遇到拒绝不自动换标识、IP重开。

## 7. APK空对象交互标记漏判修复

AuthCredentialsJson包含os_age_collection、attestation_request、ntp_upsell及其choice/pending和tos_consent_screen。其中AuthOsAgeCollectionJson是无字段标记类，可序列化为{}。旧代码按Python真值判断，会忽略空对象并误继续completion；现改为字段非null即识别交互，同时补入ntp_upsell_choice。null仍视为未要求交互。

命中后停止后续completion，保存requires_interaction及required_interactions字段名，前端详情展示具体交互类型，安全导出同步；挑战原文不进入公开摘要。APK依据位于outputs/muse-apk-registration-review-2026-12-02/bytecode/app/com/facebook/aura/auth/login/nativeflow/下AuthCredentialsJson.txt与AuthOsAgeCollectionJson.txt。该修复不能证明旧轮次收到过这些标记，也不能回推为ccv_required根因。

## 本轮交付边界

- Muse、Shifter及任务控制相关234项隔离回归通过，前端构建通过；1条既有Starlette弃用警告。临时目录使用本轮独立basetemp。
- r4已部署到统一8000，build=muse-app-v2-20261202-r4，前端资源与HTTP哈希一致；现场只读详情页及刷新验收通过，账号2、任务17保持不变。详见[r4发布证据](muse-r4-apk-repair-release-2026-12-02.json)。
- 完整交互能力、HTTP/2适配器与设备头接入尚未完成；未新注册、发码或重放已有账号凭证，年龄核验或注册拒绝根因仍未确认。
