# 40 Muse 接口/状态机框架（从「猜」改为「按规则执行」）

日期：2026-12-05。**目的**：把已有的 APK 反编译结论变成可执行的规则，避免再靠猜测去试接口。

---

## 1. 唯一的规则来源（三份，不再另找）

| 来源 | 提供什么 | 用法 |
| --- | --- | --- |
| `muse-re/out/sources/.../StefiHatchPath.java` | **全部 54 个 `/hatch` 路径**及所属类 | 接口的唯一权威清单 |
| `muse-re/ACCOUNT-STATE-MAP.md` §2/§4 | `ActivationState` 17 态判定顺序 + **每个状态客户端下一步** | 动作的唯一权威依据 |
| `muse-re/QA-13-VERIFY.md` / `R1-R10-VERIFY.md` | 字段语义、请求形状、必填字段 | 参数的唯一权威依据 |

**纪律（本文件生效后必须遵守）**：

1. 任何新动作，必须先能在 `ACCOUNT-STATE-MAP §4` 的状态表里找到对应的一步；找不到 → **不做**。
2. 任何接口，必须先在注册表里确认存在、且请求模型来自 APK（不试猜字段）。
3. 现象与规则冲突时，先回查这三份文档，而不是新开实验。

---

## 2. 接口注册表（自动生成，可重复跑）

生成脚本：[tools/endpoint_registry.py](../tools/endpoint_registry.py)
产物：`outputs/muse-endpoints.csv`

统计（2026-12-05）：

| 分类 | 数量 |
| --- | --- |
| 已使用（HAR 里有真实调用） | **11** |
| 代码引用但未实际走过 | 6 |
| **状态机需要但从未调用** | **4** |
| 未使用且与状态机无关 | 37（不做） |

### 2.1 状态机需要、但我们从未调用的 4 个

| 接口 | 所属状态 | 说明 |
| --- | --- | --- |
| `/hatch/auth/register_completion_linked` | `NAME_REQUIRED` | 带名字补全（`supports_name_completion`） |
| `/hatch/cvm-chip-selection` | `CONFIDENTIAL_VM_SETUP` | 选 VM 机型（需 `env_id` 等） |
| `/hatch/invite_code/redeem` | `REQUEST_INVITE_CODE` | 兑换邀请码（需 `{code}`） |
| `/hatch/vm/wake` | `VM_PROVISIONING` | 唤醒 VM（需 `vm_id`） |

**注意**：这 4 个都属「其它状态」的下一步，与我们当前账号所处状态无关（见 §3）。

---

## 3. 状态机 → 动作映射（唯一允许的动作表）

| 当前状态 | 允许的客户端动作 | 我们的账号是否处于该状态 |
| --- | --- | --- |
| `RETOS` | `POST /hatch/accept_tos` | 否（`retos=null`） |
| `REQUEST_WAITLIST` | `POST /hatch/waitlist/join` | 否（已 joined） |
| **`ALREADY_WAITLISTED`** | **无（只轮询 `activation_statuses`）** | **是 ← 我们全部候补账号在这里** |
| `REQUEST_INVITE_CODE` | `POST /hatch/invite_code/redeem` | 否（`invite_code_entry_available=False`） |
| `DISCLOSURE_ToS` | `POST /hatch/accept_tos` | 否（已 True） |
| `WEARABLES_LINKING` | `POST /hatch/wearables/link` | 否（已 True） |
| `NAME_REQUIRED` | `register_completion_linked` | 否（`requires_name=False`） |
| `CONFIDENTIAL_VM_SETUP` | `cvm-chip-selection` / `lease_vm` | 否（`is_vm_type_selection_required=False`） |
| `VM_PROVISIONING` | `vm/wake` | 否（`has_provisioned_vm=False`） |
| `AGE_VERIFICATION` | 自拍/证件/CCV | 否（`ccv_status=not_required`） |

**结论（按规则，而非猜测）**：我们账号处于 `ALREADY_WAITLISTED`，
而该状态在客户端**没有任何自助动作**——只能等服务端放行。

---

## 4. 由此得到的两个明确答案

### 4.1 「为什么总能发现新接口」

因为此前没有把 `StefiHatchPath` 的 54 个路径当规则用，而是遇到现象就临时试接口。
本文件生效后：**接口清单固定、动作表固定**，不再有「新发现」这一说；
超出 §3 动作表的调用一律不做。

### 4.2 当前账号到底卡在哪

| 层 | 状态 | 依据 |
| --- | --- | --- |
| 注册 | ✅ 成功 | `result_code=created` |
| 条款 | ✅ 已记账 | `has_accepted_tos=True` |
| 穿戴 | ✅ 已关联 | `hatch_wearables_linked=True` |
| 年龄 | ✅ 不拦 | `age_verification.state=NOT_REQUIRED` |
| **放行** | ⛔ **`ALREADY_WAITLISTED`** | 状态机规定此状态无客户端出口 |
| VM | ⛔ 未交付 | 因未放行，`lease_vm` 返回「没有访问权限」 |

### 4.3 邀请码在当前状态下是什么定位

`GET /hatch/invite` 实测返回：

```json
{"invite_state":"eligible","has_redeemed_invite_code":false,
 "show_redeem_button":true,
 "title":"邀请好友，获得额外使用额度",
 "subtitle":"邀请好友，只要 TA 在加入后 48 小时内通过设置兑现邀请码，你们就能分别获得 10 亿个 Muse 词元。"}
```

按文案与字段，**兑换入口的用途是「好友邀请的额外额度」**，且当前
`invite_code_entry_available=False`（`activation_statuses` 里该开关为关）。
因此「兑换码」不是本状态的放行手段；`0I2IH2` 返回 `inviteCodeInvalid` 是码本身无效。

---

## 5. 后续工作纪律（写死）

| 规则 | 说明 |
| --- | --- |
| 阶段推进只按 §3 动作表 | 表里没有的动作，不写代码、不发请求 |
| 新接口进入代码前 | 必须先更新本注册表并注明所属状态 |
| 任何实验 | 必须先声明「验证哪条规则」，并给出通过/不通过的判据 |
| 现象与文档冲突 | 以 APK 文档为准，冲突写入「待确认」；不据冲突结论改代码 |

---

## 6. 实测更新（2026-12-05 22:40）：三个被推翻/确认的点

### 6.1 推翻：App 登录不会触发放行

| 时间 | 操作 | 结果 |
| --- | --- | --- |
| 22:05 | 我在 MuMu 用 App 登录 `v66o62cj994tm`（waitlisted） | 页面停在**「你已加入等候名单」** |
| 22:12 | 用户手动登录 `w9mel2mfhn`（**早已 admitted**，vm=True） | 页面进入「嘿 Hayes，我是你的个人助手」 |
| 判定 | 助手命名页来自**已放行账号**的会话，与登录动作无关 | 登录 ≠ 放行 |

补充：`w9mel2mfhn` 的 `name_prefill = "Hayes Xenia"`，与页面「嘿 Hayes」吻合，可确证会话归属。

**副作用**：App 登录会**踢掉协议会话**（原 token 立刻 `401 Session Invalid`）——自动任务与手动登录互斥。

### 6.2 确认：邀请码路径当前不可用

| 码 | 来源 | 结果 |
| --- | --- | --- |
| `0I2IH2` | 用户提供 | `inviteCodeInvalid` |
| **`3IFQPE`** | **已放行账号 `w9mel2mfhn` 在 App「邀请好友」页展示的自家邀请码** | `inviteCodeInvalid` |
| `3IF-QPE` / `3 I F Q P E` | 同上，格式变体 | `inviteCodeInvalid` |

并且候补账号的 `invite_code_entry_available = False`（入口未开放）。
→ **兑换不是当前状态的可行放行手段。**

### 6.3 新发现：候补账号会被「后置」判定为需要年龄验证

同一批账号，建号时 `ccv_status=not_required`，约 1 小时后复查：

| 账号 | 建号时间 | 建号时 | 复查（22:30） |
| --- | --- | --- | --- |
| `f70pdaz1p8@ymee.eu.cc` | 13:13 UTC | `NOT_REQUIRED` | **`ccv_status=ccv_required`，age `REQUIRED`** |
| `jcvv17mbv3te9@vip.mssk.eu.cc` | 13:14 UTC | `NOT_REQUIRED` | **同上** |

同时 `has_cleared_acquisition` 由 `False` 变 `True`、`waitlist_available` 由 `True` 变 `False`。

`age_verification_methods = ["CREDIT_CARD", "FACEBOOK", "INSTAGRAM"]`。

**因此当前真正的卡点不是 WL，而是「年龄验证（CCV）」**：
服务端在账号进入候补流程后追加年龄门槛，要求三选一：

| 方式 | 含义 | 可行性 |
| --- | --- | --- |
| `CREDIT_CARD` | 信用卡年龄确认 | 需真实卡片 |
| `FACEBOOK` | 通过 Facebook 账号验证年龄 | 需 ≥18 的 FB 账号 |
| `INSTAGRAM` | 通过 Instagram 账号验证年龄 | 需 ≥18 的 IG 账号 |

### 6.4 年龄验证：三种"方法"在接口层并不都是可用的

`activation_statuses.age_verification_methods = [CREDIT_CARD, FACEBOOK, INSTAGRAM]`（UI 展示用），
但真正的验证入口 `/hatch/age_verification/start` **只接受 `SELFIE` 或 `ID`**：

```
POST /hatch/age_verification/start {"method":"FACEBOOK"} →
400 enum 约束：Expected values '[SELFIE, ID]' but got FACEBOOK
（INSTAGRAM / CREDIT_CARD 同样被拒）
```

而 `SELFIE` 与 `ID` 在该账号上又都返回：

```
403 {"title":"Method not allowed",
     "detail":"This verification method is not available for this account",
     "type":"method_not_allowed"}
```

**结论：该账号当前既不能自拍、也不能上传证件、也不能用社交账号——年龄验证通道对它是关闭的。**
（CCV 的信用卡路径走 `/hatch/age_confirmation/*` 与 `/hatch/checkout/*`，属另一层，同样需要真实支付凭据。）

### 6.5 语言（地区）实验：`ja_JP` 不改变结果

| 步骤 | 结果 |
| --- | --- |
| `setprop persist.sys.locale ja-JP` + 重启实例 | 生效，App UA 变为 `FBLC/ja_JP` |
| 注册 1 个账号（22:37） | `result_code=created`，`ccv=not_required`，`waitlist=waitlisted`，`cleared=False` |

**语言不是放行的决定因素**（至少不立即改变）；App 界面上的「Muse 尚未在你的国家或地区开放」提示
与该账号的服务端字段（`is_in_geoblocked_region=False`）并不一致，属 UI 文案层。
