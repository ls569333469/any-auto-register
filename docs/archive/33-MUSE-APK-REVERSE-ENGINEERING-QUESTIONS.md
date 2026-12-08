# 33 Muse APK 反编译线索清单（给人看的排查工单）

日期：2026-12-05。用途：把当前**所有未确定项与猜测**列清楚，交给反编译 Muse APK 的人按图索骥找线索。

- 目标 APK：`com.facebook.aura` 18.0.0.8.161（arm64-v8a）
- 我们已打过 LSPatch 补丁并在 MuMu（Android 12）与服务器 redroid（Android 12）上运行
- 我们的请求走 App 自己的网络栈（模块 `TigonForwarder` 调 App 内的 `HatchHttpRequest`）

---

## 1. 已经确定的事实（不必再查，供对方了解上下文）

| 项 | 结论 | 证据来源 |
| --- | --- | --- |
| 注册建号 | ✅ 成功（`register_completion` → `201 created`） | 40+ 次实测 |
| 年龄/身份门槛 | 存在 `GET /hatch/age_verification/status`，返回 `state` | 实测 200 |
| 两种结果 | `NOT_REQUIRED` 与 `REQUIRED`（后者 `methods:["SELFIE"]` + 转头动作序列） | 实测 200 |
| 同账号换设备查询 | 服务器设备 → `REQUIRED`；MuMu → `NOT_REQUIRED` | 交叉矩阵（P28） |
| 节奏影响 | 5 秒 + 并发 2：28 单中 22 命中；5 秒 + 串行：10 单中 2 命中；60 秒以上：0 命中 | P16 + 本轮实测 |
| 激活链路 | `accept_tos`/`waitlist/join`/`save_account`/`dbl_provision` 均可 200 | P26 |
| `save_account` 前置 | 需要 `frl_access_token` + `aymh_device_id`（`start` 响应里的 `id_for_aymh`） | 实测 500/200 |
| `viewer/name` 形状 | `{"first_name","last_name"}` → 204；其它形状 400 JSON Schema | 实测 |
| 不可用的伪装手段 | 改 `build.prop` 无效、`resetprop` 失败、绑挂 `build.prop` 导致 init 崩、GMS 镜像无效 | P28/P31 |

---

## 2. 未确定项（每条都标了「猜测」与「要查什么」）

### Q1. `REQUIRED` 到底由什么决定？

**现象**：同一账号同一 token，用 MuMu 身份查是 `NOT_REQUIRED`，用服务器 redroid 身份查是 `REQUIRED`；
但昨晚在 redroid 上创建的账号，今天用 redroid 身份查仍然 `NOT_REQUIRED`。

**我们的猜测（按可能性排序）**
1. 服务端按「账号 + 设备风险分」判定，设备分由**机型/指纹/屏幕/运营商 + GMS 完整性**决定
2. 服务端按**提交节奏 + 出口 IP 信誉**判定（并发/短间隔拉高风险分）
3. `NOT_REQUIRED` 是建号当时的快照，之后被重新评估

**请在 APK 里查**
| 搜索目标 | 期望找到 | 若找到意味着 |
| --- | --- | --- |
| `ccv`、`ccv_status`、`enable_native_ccv`、`CCV` | 客户端如何解析该字段、是否有本地开关 | 客户端也能决定是否走核验 |
| `SELFIE`、`selfie`、`selfie_head_movements` | 核验流程入口、调用条件 | 找到触发条件的判断函数 |
| `is_geo_gated`、`geo`、`region` | 地区判定来源（IP？SIM？locale？） | 地区限制的真实输入 |
| `risk`、`risk_score`、`trust`、`integrity` | 是否有本地风险模型 | 客户端参与评分 |
| `PlayIntegrity`、`SafetyNet`、`attestation`、`DroidGuard` | 是否有完整性校验 | 决定 redroid 是否必然被拦 |

---

### Q2. `has_completed_activation` 由什么置位？

**现象**：我们跑完 `accept_tos → waitlist/join → save_account → dbl_provision` 全部 200，
但回读 `has_completed_activation` 仍是 `null/false`；只有一个账号在**没有走 provision** 的情况下变成 `admitted` + `vm=true`。

**猜测**：置位由服务端异步作业完成，客户端只是"申请"，不是"完成"。

**请在 APK 里查**
| 搜索目标 | 期望找到 |
| --- | --- |
| `has_completed_activation`、`hasCompletedActivation` | 客户端哪个页面/逻辑依赖它 |
| `dbl_provision`、`provision`、`provisioning` | 调用后是否还有后续轮询接口 |
| `waitlist`、`waitlisted`、`admitted`、`admission` | 是否存在「离开候补」的接口（我们没找到） |
| `/hatch/waitlist/` 全量路径 | 是否有 `leave`、`cancel`、`status` 之类 |

---

### Q3. `save_account` / `dbl_provision` 的确切语义与失败条件

**现象**：传 `id_for_aymh` 正确时 200；传 `device_id` 或 `machine_id` 替代时 **500 `saveFailed`**
"You could not save the account on this device"。

**猜测**：`aymh_device_id` 必须与**建号时那次 `start` 响应下发的值**严格一致，服务端据此做设备绑定。

**请在 APK 里查**
| 搜索目标 | 期望找到 |
| --- | --- |
| `id_for_aymh`、`aymh`、`AYMH` | 该字段的生成/保存/复用逻辑，是否本地持久化 |
| `save_account`、`saveAccount`、`saveFailed` | 调用时机与参数来源 |
| `frl_access_token`、`frl` | FRL token 的用途与作用域 |

**特别想知道**：`id_for_aymh` 是否**在同一设备上可复用**（决定我们能否补做老账号的激活）。

---

### Q4. `viewer/name` 为什么对某些账号返回 404 `accountNotFound`

**现象**：新账号 `viewer/name` 204 成功；另一些账号同一接口 404，但 `profile` 仍 200（还能读到 name）。

**猜测**：`save_account` 之后账号被迁到 `saved_account_id` 名下，原 token 与账号的绑定关系改变。

**请在 APK 里查**：`accountNotFound`、`saved_account_id`、`save_account` 的返回处理、token 刷新逻辑。

---

### Q5. 客户端是否会「上报」设备特征？

**现象**：MuMu 与 redroid 的差异只在 UA 内的机型/品牌/运营商/屏幕 + GMS；
如果我们能知道客户端到底上报了哪些字段，就能精准对齐。

**请在 APK 里查**（这些是我们抓到的头，需确认哪些由客户端生成）
```
X-FB-Device-ID / X-ANDROID-ID / X-FB-Integrity-Machine-Id / X-FB-Family-Device-Id
X-Meta-USDID / X-Meta-USDID-Missing
X-FB-Connection-Type / X-FB-Net-HNI / X-FB-SIM-HNI / X-FB-HTTP-Engine
X-FB-Request-Analytics-Tags / X-FB-Server-Cluster / X-FB-Friendly-Name
```
**要查**：这些头在哪个类里组装（找 `HatchHttpRequest`、设备信息工具类），
以及 `FBCR`（运营商）、`FBDM`（屏幕）、`FBLC`（语言）取值来源。

---

### Q6. 是否有「一次一设备」或「设备上限」的本地逻辑？

**现象**：redroid 上连续建号后命中率上升；MuMu 手动换 IP 后顺利。

**猜测**：服务端可能对「同设备多账号」有阈值；也可能是本地缓存了某些计数。

**请在 APK 里查**：`device_limit`、`max_accounts`、`account_switch`、`switch_account`、
`multi_account`、`logout` 相关逻辑（尤其是「切换账号」时是否清某个指纹）。

---

### Q7. 登出/切换账号到底重置了什么

**现象**：文档记录「每轮之间退出登录」能保持干净，但我们没有等价的协议级登出。

**请在 APK 里查**：`logout`、`logOut`、`signOut`、`SessionSnapshot`、`buildLoginSession`
——看登出时清除哪些状态（是否清 AYMH、device_id、machine id、cookie）。

---

### Q8. 是否存在「会话级」与「账号级」两套 token 作用域

**现象**：同一账号，`start` 会话 token 与 `abra_access_token` 读到的 `waitlist_status` **不一致**
（会话 token 能看到 `waitlisted`，abra 看不到）。

**请在 APK 里查**：`abra_access_token`、`frl_access_token`、`SessionSnapshot`，
以及状态查询接口用的是哪个 token。

---

## 3. 建议的搜索清单（可直接粘给反编译的人）

**类/文件**
```
com/facebook/aura/app/AuraApplication
TigonHatchHttpClient
HatchHttpRequest
HatchHttpMethod
HatchRequestBody$Empty
AuthStartRequestJson
AuthSendOtpRequestJson
AuthConfirmOtpRequestJson
AuthRegisterCompletionRequestJson
AcceptTosRequestJson
SessionSnapshot
```

**接口路径（字符串搜索）**
```
/hatch/auth/start
/hatch/auth/send_otp
/hatch/auth/confirm_otp
/hatch/auth/register_completion
/hatch/auth/save_account
/hatch/auth/dbl_provision
/hatch/auth/sso_account_info
/hatch/accept_tos
/hatch/waitlist/join
/hatch/viewer/name
/hatch/viewer/profile
/hatch/activation_statuses
/hatch/age_verification/status
/hatch/tos_status
/hatch/checkpoint/status
/hatch/feature_invites/mine
```

**字段/枚举**
```
NOT_REQUIRED / REQUIRED / PENDING / CONFIRMED / FAILED_RETRYABLE / FAILED_FINAL / NOT_SUPPORTED
ccv_status / enable_native_ccv / is_geo_gated / waitlist_status
has_hatch_access / has_provisioned_vm / has_completed_activation / is_tos_accepted
disclosure_version / HATCH_ROW_v0 / disclosure_entity
selfie_head_movements / retries_left / accountNotFound / saveFailed
id_for_aymh / ymmh? / aymh_device_id
```

---

## 4. 我们最想要的三个答案（优先级）

| 优先级 | 问题 | 找到后能解决什么 |
| --- | --- | --- |
| **P0** | `REQUIRED`（SELFIE）的触发条件是什么？客户端/服务端各自参与多少？ | 决定服务器路线是否可行 |
| **P1** | `id_for_aymh` 能否复用/持久化？ | 能否补做老账号激活 |
| **P2** | 是否存在「离开候补」与「激活完成」的显式接口？ | 账号能否从 waitlisted → admitted |

---

## 5. 附：我们当前的关键数据（供对方判断）

| 配置 | 提交 | 干净（NOT_REQUIRED） | 命中（REQUIRED） |
| --- | --- | --- | --- |
| 并发 2 + 5 秒 | 28 | 4 | 22 |
| 串行 1 + 5 秒 | 10 | 8 | 2 |
| 串行 1 + ≥60 秒 | 6 | 6 | 0 |

**MuMu 与 redroid 的差异（UA 内）**

| 字段 | MuMu | redroid |
| --- | --- | --- |
| 机型 | `NTH-AN00` | `redroid12_x86_64` |
| 厂商/品牌 | `HONOR` | `redroid` |
| 运营商 FBCR | `CHINA+MOBILE` | 空 |
| 屏幕 FBDM | `3.0 / 1080×1920` | `2.0 / 720×1184` |
| GMS/Play | 有 | 无（换 litegapps 镜像后有，但判定未变） |
