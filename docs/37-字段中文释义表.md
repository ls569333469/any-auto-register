# 37 MusE 字段中文释义表

日期：2026-12-05。**仅释义，不含结论。**按「状态枚举 → 布尔字段 → 条款 → 年龄核验 → 设备身份 → 账号令牌 → 请求体 → UA 段 → 我方 CSV 列」顺序。

---

## 1. 状态枚举

### 1.1 `age_verification.state`（年龄验证层）

| 取值 | 中文含义 | 说明 |
| --- | --- | --- |
| **`NOT_REQUIRED`** | **不需要年龄验证** | 我们最想要的状态；账号可直接往下走 |
| **`REQUIRED`** | **需要年龄验证** | 我们遇到的就是这个；`methods:["SELFIE"]` 表示要自拍+转头动作 |
| `PENDING` | 审核中 | 已提交材料，服务端在审 |
| `CONFIRMED` | 已验证通过 | 验证完成，不再拦 |
| `FAILED_RETRYABLE` | 失败，但还能重试 | 看 `retries_left` 还剩几次 |
| `FAILED_FINAL` | 失败，且终局 | 该账号这条通道用尽 |
| `NOT_SUPPORTED` | 该账号/地区不支持此验证方式 | 走不通 |

### 1.2 `ccv_status`（年龄确认层，信用卡验证）

| 取值 | 中文含义 | 说明 |
| --- | --- | --- |
| `NOT_REQUIRED` | 不需要信用卡年龄确认 | 三项里最好的状态 |
| `CCV_REQUIRED` | 需要信用卡年龄确认 | 要提交卡并过 3DS |
| `BLOCKED` | 被判定不符合 | 直接进封锁态 |
| `UNSET_OR_UNRECOGNIZED_ENUM_VALUE` | 未设置 / 无法识别的枚举值 | 通常代表服务端没给有效值 |

> **注意**：这一层与 `age_verification` 是两套独立字段。我们此前只读 `age_verification`，没读 `ccv_status`。

### 1.3 `waitlist_status`（候补状态）

| 取值 | 中文含义 | 说明 |
| --- | --- | --- |
| `WAITLISTED` | 已进入候补队列 | 我们绝大多数账号是这个 |
| `LIMITED` | 受限候补 | 候补中但被限流 |
| `ADMITTED` | 已放行 | 被服务端批准，可以往下走 |
| `ACTIVATED` | 已激活完成 | 全流程走完 |

### 1.4 `ActivationState`（激活总状态，17 态）

| 状态 | 中文含义 | 卡在哪 |
| --- | --- | --- |
| `LOADING` | 数据未到齐 | 某字段为 null，客户端还在等 |
| `RETOS` | 需要重新确认条款 | `retos` 载荷非空 |
| `REQUEST_INVITE_CODE` | 需要邀请码 | 没有邀请资格 |
| `REQUEST_WAITLIST` | 需要申请候补 | 候补开放但没加入 |
| `ALREADY_WAITLISTED` | 已在候补中 | 只能等 |
| `LIMITED_WAITLIST` | 受限候补中 | 同上 |
| `GEO_BLOCKED` | 地区被封锁 | `is_pass_geogating` 为真 |
| `NO_ACCESS` | 没有访问资格 | `has_hatch_access=false` |
| `NDA` | 需要签 NDA | `is_nda_required=true` |
| `BLOCKED` | 被封锁 | `ccv_status=BLOCKED` |
| `AGE_VERIFICATION` | 需要年龄核验 | 自拍/证件，或信用卡确认 |
| `DISCLOSURE_ToS` | 需要接受披露条款 | `has_accepted_tos=false` |
| `WEARABLES_LINKING` | 需要关联穿戴设备 | `hatch_wearables_linked` 不为真 |
| `NAME_REQUIRED` | 需要补名字 | `requires_name=true` |
| `CONFIDENTIAL_VM_SETUP` | 需要选择虚拟机机型/套餐 | `is_vm_type_selection_required=true` 且未分配 |
| `VM_PROVISIONING` | 虚拟机正在交付 | 未分配但已排队 |
| `FULLY_ACTIVATED` | **完全可用** | 客户端的"真正注册完成" |

### 1.5 认证层错误码（`/hatch/auth/*` 的 `type`）

| 错误 | 中文含义 |
| --- | --- |
| `registrationDisabled` | 注册功能整体关闭 |
| `registrationBlocked` | 注册被封（针对性，可能是环境/设备） |
| `createBlocked` | 建号被封 |
| `underage` / `underageRegistration` | 未成年 |
| `phoneAlreadyInUse` | 手机号已注册 |
| `emailAlreadyInUse` | 邮箱已注册 |
| `checkpointRequired` | 需要过人机/身份复核 |
| `additionalVerificationRequired` | 需要额外验证 |
| `registrationRecoveryRequired` | 需要走注册恢复流程 |
| `accountCreatedWithoutSession` | 号建了但没会话（半成功） |
| `already_loading` | 同一流程已有请求在处理（并发互顶） |
| `superseded_attempt` | 本次尝试被后续请求取代（并发互顶） |
| `rate_limited` | 触发频率限制 |

### 1.6 限流分类

| 取值 | 中文含义 |
| --- | --- |
| `PLATFORM_BUDGET` | 平台级配额（整个平台给我的额度用尽） |
| `ATTEMPT_BLOCK` | 单次尝试被拦（这一次不允许） |

---

## 2. `activation_statuses` 的布尔/数值字段

| 字段 | 中文含义 |
| --- | --- |
| `has_hatch_access` | 是否拥有访问资格（我们全部为 true） |
| `has_cleared_acquisition` | 是否已"清出获取环节"（即已越过邀请/候补） |
| `invite_code_entry_available` | 是否可以输入邀请码 |
| `waitlist_available` | 候补是否对本账号开放 |
| `has_provisioned_vm` | 是否已分配虚拟机（我们仅 1 个为 true） |
| `has_completed_hatch_activation` | 是否完成激活（服务端字段，我们全为 false/null，**不代表可用**） |
| `is_nda_required` | 是否需签保密协议 |
| `requires_name` | 是否需补名字 |
| `is_vm_type_selection_required` | 是否需选虚拟机机型 |
| `is_vm_type_plan_required` | 是否需选虚拟机套餐 |
| `age_verification_layout` | 年龄验证的页面形态（服务端决定 UI） |
| `age_verification_methods` | 服务端允许的年龄验证方式列表 |
| `retos` | "重新确认条款"的载荷（非空即需重签） |
| `vm_lease_attestation_requested` | 虚拟机租约是否要求 attestation |
| `is_in_geoblocked_region` | 是否处于地区封锁区（服务端判断） |
| `hatch_wearables_linked` | 是否已关联穿戴设备 |

---

## 3. 条款相关

| 字段 | 中文含义 |
| --- | --- |
| `has_accepted_tos` | 是否已接受 **HATCH 披露条款**（账号作用域） |
| `has_accepted_meta_ai_tos` | 是否已接受 **Meta AI 条款**（另一条，客户端不消费） |
| `disclosure_version` | 披露条款版本号（例如 `HATCH_ROW_v0`） |
| `disclosure_entities` | 条款涉及的实体列表 |
| `disclosure_text` | 条款正文（日文全文） |
| `disclosure_title` | 条款标题 |
| `disclosure_button_text` | 接受按钮文案 |
| `disclosure_sections` | 条款分段结构 |

**`AcceptTosRequestJson` 只有两个字段**：`disclosure_version` + `disclosure_text`。

---

## 4. 年龄核验字段

| 字段 | 中文含义 |
| --- | --- |
| `state` | 当前验证状态（见 1.1） |
| `methods` | 可用的验证方式（我们见到 `["SELFIE"]` = 自拍） |
| `attempt` | 最近一次尝试：`method` 方式 / `status` 结果 / `updated_time` 时间 |
| `retries_left` | 还能重试几次 |
| `selfie_head_movements` | 自拍时需要做的转头动作序列 |

---

## 5. 设备身份（请求头）

| 头 | 中文含义 | 取值样式 |
| --- | --- | --- |
| `X-Meta-USDID` | 设备唯一标识的**签名令牌**（JWS） | 我们两台设备都是空 |
| `X-Meta-USDID-Missing` | 是否**缺少** USDID：`"1"`=缺，空串=有 | 我们两台设备都是 `1` |
| `X-FB-Integrity-Machine-Id` | 设备**机器码**（与 `id_for_aymh` 同源） | `06kRa2G4CXSx8hHxuZoe1496` |
| `X-FB-Device-ID` | App **安装级**设备 UUID（必须与请求体 `device_id` 一致） | `3b25749b-d2d1-4a55-9102-6dc8396b449c` |
| `X-ANDROID-ID` | 系统 `android_id`（同一次系统安装内稳定） | `d64f11798606588d` |
| `X-FB-Family-Device-Id` | 家族设备 ID（同一用户多设备归组用） | `1162EEBC-…` |
| `datr` | 由机器码参与派生的设备指纹 cookie | — |

---

## 6. 账号与令牌

| 字段 | 中文含义 |
| --- | --- |
| `id_for_aymh` | **AYMH 设备身份 ID**，同时也是机器码；`save_account`/`dbl_provision` 的 `aymh_device_id` 就用它 |
| `aymh_device_id` | 上述 ID 在请求体里的字段名 |
| `abra_access_token` | Abra 会话令牌，状态查询用它 |
| `frl_access_token` | FRL 令牌，`save_account` 要用 |
| `refresh_token` | 刷新令牌 |
| `abra_user_id` | Abra 侧用户 ID |
| `account_id` | 账号 ID |
| `frl_account_id` | FRL 侧账号 ID |
| `saved_account_id` | `save_account` 后生成的"本机已保存账号"记录 ID |
| `waterfall_id` | 本次注册流程的追踪 ID（客户端生成） |
| `attempt_id` | 本次尝试的 ID |

---

## 7. 请求体字段

| 字段 | 中文含义 |
| --- | --- |
| `device_id` | 设备 UUID（与 `X-FB-Device-ID` 一致） |
| `waterfall_id` | 流程追踪 ID |
| `attestation` | 设备完整性证明：`evidence` 证据、`proof` 证明、`errors` 错误、`request_id` 请求号 |
| `os_age_range` | 系统侧推断的年龄段（**我们未发送**） |
| `date_of_birth` | 出生日期 |
| `first_name` / `last_name` | 名 / 姓 |
| `tos_content_version` | 注册时提交的条款版本 |
| `password` | 密码（网页端要加密成 `#PWD_BROWSER:5:` 格式） |
| `contact_point` | 联系方式（手机号或邮箱） |
| `return_to` | 完成后跳转路径 |

---

## 8. UA 里的 FB 段

| 段 | 中文含义 | 我们的值（MuMu） |
| --- | --- | --- |
| `FBAN` / `FBAV` | App 名称 / 版本 | `Aura` / `18.0.0.8.161` |
| `FBDV` | 设备机型 | `NTH-AN00` |
| `FBMF` / `FBBD` | 制造商 / 品牌 | `HONOR` |
| `FBCR` | 运营商及国家 | `CHINA+MOBILE` |
| `FBDM` | 屏幕密度与分辨率 | `3.0, 1080×1920` |
| `FBLC` | 语言与地区 | `zh_CN` |
| `FBSV` | 系统版本 | Android 12 |
| `FBCA` | CPU 架构 | `arm64-v8a` |

---

## 9. 我们 CSV 里各列含义

| 列名 | 中文含义 |
| --- | --- |
| `age_state` | 年龄验证状态（1.1） |
| `age_methods` | 允许的验证方式 |
| `tos_accepted` | 是否已接受 HATCH 条款（我们回读多为 false） |
| `waitlist` | 候补状态（1.3） |
| `hatch` | 是否有访问资格 |
| `vm` | 是否已分配虚拟机 |
| `completed_assistant` | 是否完成激活（服务端字段） |
| `age_years` | 提交时的年龄（岁） |
| `note` | 激活摘要（`accepted` + 步数） |
