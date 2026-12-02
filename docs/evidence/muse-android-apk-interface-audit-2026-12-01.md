# Muse MuMu App 接口静态还原（2026-12-01）

## 取证结果

本轮从运行中的 MuMu 只读提取 `com.facebook.aura` 安装包（18.0.0.8.161，versionCode 1062301896），解析 DEX 字节码及 Kotlin 序列化模型。这是新增的 App 静态分析，不是重复解析旧 HAR。未操作页面、登录、发码、提交注册、核验年龄或兑换邀请码；未读取账号私有数据。工具依赖装在本轮临时目录，没有改变项目 `.venv`。

APK SHA256：`076b644e92248b41c77b192422e5c73025642ff3acd2df1008c1f36348e78354`。

代码摘录及类/方法定位见 [静态证据 JSON](muse-android-apk-interface-audit-2026-12-01.json)。本报告的“确认”指客户端代码证据，不代表此前成功那一次已经抓到 HTTP。

## 1. 安卓开户：已确认默认主机、方法和内容格式

`HatchAuthClient.buildUrl()` 把 `https://hatch-api.meta.ai` 与 `StefiPath.getValue()` 拼接，随后允许 `AuraSandbox.rewriteUrl()` 重写；因此这是默认地址，不能当成成功现场的实际主机实录。

`HatchAuthClient.post()` 构造真实 POST，正文类型为 `application/json; charset=utf-8`；头部代码有 `Accept: application/json`、`X-API-Version: 1.0.0`，按上下文加入 Bearer 授权。此处只记录字段名，不读取或输出值。

| 动作 | 安卓默认 URL（客户端代码） | 调用证据 |
|---|---|---|
| 开始鉴权 | POST https://hatch-api.meta.ai/hatch/auth/start | `HatchAuthApi$start$2.invokeSuspend` → `postWithFamilyDeviceId` → `HatchAuthClient.post` |
| 发送验证码 | POST https://hatch-api.meta.ai/hatch/auth/send_otp | `HatchAuthApi$sendOtp$2.invokeSuspend`，同上 |
| 确认验证码 | POST https://hatch-api.meta.ai/hatch/auth/confirm_otp | `HatchAuthApi$confirmOtp$2.invokeSuspend`，同上 |
| 完成开户 | POST https://hatch-api.meta.ai/hatch/auth/register_completion | `HatchAuthApi$registerCompletion$2.invokeSuspend`，同上 |

**安卓路径与网页 `/api/auth/native/...` 不同，不能直接互换。** 本轮尚未恢复完整字段必填性、会话生命周期及完整请求头契约。

完成开户请求的序列化代码出现：`completion_handle`、`contact_point`、`region`、`date_of_birth`、`first_name`、`last_name`、`password`、`tos_content_version`、`attestation`、`os_age_range`。这是已提取到的字段，不声明完整无遗漏或全部必填。

开户调用还会执行 `HatchRegistrationAttestor.attest(...)`，并使用设备标识相关组件。这说明不能只照抄邮箱、姓名、生日就宣称具备完整可执行协议；本轮未伪造证明、未绕过年龄/地区/风控。

## 2. 候补、条款、邀请码：已有实际调用代码

| 用途 | 方法与路径 | 证据及限制 |
|---|---|---|
| 加入候补 | POST `/hatch/waitlist/join` | `AuraActivationRepository.joinWaitlist` 使用 `StefiHatchPath$WaitlistJoin`、`RequestType.POST`；请求模型有 `source`，响应模型有 `status`、`eligibility_error` |
| 读取条款/准入元数据 | GET `/hatch/tos_status` | `AuraActivationRepository.fetchTosMetadata` 使用 `TosStatus`、`RequestType.GET` |
| 接受条款 | POST `/hatch/accept_tos` | `AuraActivationRepository.acceptTosConsent` 使用 `AcceptTos`、`RequestType.POST` |
| 兑换邀请码 | POST `/hatch/invite_code/redeem` | `AuraActivationRepository.redeemInviteCode` 使用 `InviteCodeRedeem`、`RequestType.POST`，请求对象 `RedeemInviteCodeRequestJson` |
| 准备实例迁移 | POST `/hatch/provision_and_prepare_migration` | `ConfidentialVmMigrationOperation.requestPreparation-gIAlu-s` 与 downgrade 分支都有调用；不能认定它就是新账号首次开通实例的请求 |

这些激活请求走 `HatchHttpApi`；本轮没有完整追踪其主机选择，不能直接套用开户的默认域名。另发现 `/hatch/cvm/waitlist`、`/hatch/cvm/waitlist/join` 路径，不能与普通候补混为一谈。

**邀请码接口已经从“未知路径”推进到“安卓客户端方法与路径确认”。** 仍未证明它是此前成功的必要步骤，也未兑换任何邀请码。

## 3. Token：现在有模型证据，但没有成功响应值

`AuthRegisterCompletionResponseJson` 序列化描述包含：`abra_access_token`、`abra_user_id`、`frl_access_token`、`frl_account_id`、`refresh_token`。

`AuthCredentialsJson` 还认识 `registration_state`、`requires_birthday`、`requires_name`、`requires_consent`、`completion_handle`、`attestation_request`、`two_factor_required`、`checkpoint_required` 等分支字段。字段存在不是某一账号实际触发这些分支的证明。

可以确认 App 有接收 RT 的模型；不能据此说网页一定返回 RT，不能把 `frl_access_token` 直接映射为二代通用 access token，也没有证明 RT 换取/刷新接口、ID Token、Session 或 Cookie 导出契约。

## 4. 与刚才成功的关系

既有安卓日志已记录 `ALREADY_WAITLISTED → DISCLOSURE_ToS → VM_PROVISIONING → FULLY_ACTIVATED`，且 `hasProvisionedVm=true`。本轮在安装包中找到了对应的条款、候补和开户模块，这是新的代码证据。

仍缺：那一次的实际请求/响应、首次实例开通的准确调用、完整准入状态判定，以及是否确由当次出口变化触发。不能事后用静态代码补造成功 HAR，也不能宣称已还原全部服务端拒绝条件。

后续优先继续静态追踪首次 `VM_PROVISIONING` 与 `FULLY_ACTIVATED` 的调用者和响应模型，再与已保存的状态日志对齐；如需补录动态通信，应单独安排正常会话观察，不重新注册来替代缺失证据。
