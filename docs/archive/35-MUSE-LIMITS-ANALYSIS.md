# 35 Muse 注册限制的技术分析

日期：2026-12-05。范围：**只陈述观测事实与推断，不含任何操作步骤或建议。**

---

## 1. 观测口径

所有数据来自两类请求：

| 通道 | 说明 |
| --- | --- |
| 建号链路 | App 内网络栈发出的 `POST /hatch/auth/{start,send_otp,confirm_otp,register_completion}` |
| 状态查询 | `GET /hatch/age_verification/status`、`/hatch/tos_status`、`/hatch/activation_statuses`、`/hatch/viewer/profile`、`/hatch/checkpoint/status` |

判定依据一律取**接口原始响应**，不取本地聚合结果。

---

## 2. 观测事实（有数据支撑）

### 2.1 建号本身不受限

| 指标 | 数值 |
| --- | --- |
| 建号成功 | 40+ 次，均 `HTTP 201` / `result_code=created` |
| `registrationBlocked` / 403 | 0 次（身份对齐后） |
| 凭据落库 | `abra_access_token`、`frl_access_token`、`refresh_token` 均返回 |

### 2.2 年龄/身份核验存在两个状态

```json
{"state":"NOT_REQUIRED","methods":[],"attempt":null,"retries_left":3}
{"state":"REQUIRED","methods":["SELFIE"],"attempt":null,"retries_left":3,
 "selfie_head_movements":["RIGHT","UP","LEFT","UP","RIGHT"]}
```

`REQUIRED` 要求的是**自拍人脸 + 转头动作序列**，不是证件上传。

### 2.3 同一账号、同一 token、换查询设备，结论不同

| 账号 | 建号设备 | 服务器设备身份查询 | 另一台 Android 设备身份查询 |
| --- | --- | --- | --- |
| A | 服务器侧设备 | `REQUIRED` | **`NOT_REQUIRED`** |
| B | 服务器侧设备 | `REQUIRED` | **`NOT_REQUIRED`** |
| C | 服务器侧设备（另一个实例） | `REQUIRED` | `REQUIRED` |

**该组数据说明：判定是 (账号, 查询设备) 的二元函数，并非账号的固有属性。**

### 2.4 早先建立的账号用新设备身份查询仍为放行

| 账号 | 建号时间 | 用当前服务器设备身份查询 |
| --- | --- | --- |
| D | 12-04 05:02 UTC | `NOT_REQUIRED` |
| E | 12-04 05:22 UTC | `NOT_REQUIRED` |

**说明设备身份本身不构成"一票否决"，存在账号维度的差异。**

### 2.5 速率与并发对命中率的量化影响

| 提交间隔 | 并发 | 提交数 | `NOT_REQUIRED` | `REQUIRED` |
| --- | --- | --- | --- | --- |
| 5 秒 | 2 | 28 | 4 | **22** |
| 5 秒 | 1 | 10 | 8 | 2 |
| ≥60 秒 | 1 | 6 | **6** | 0 |

**并发从 2 降到 1，在同一 5 秒间隔下把命中率从 79% 降到 20%。**

### 2.6 激活相关字段的实际分布

| 字段 | 观测结果 |
| --- | --- |
| `has_hatch_access` | 调 `accept_tos` + `waitlist/join` 后全部为 `true` |
| `waitlist_status` | `waitlisted` 为多数；`admitted` 仅 1 例（自然发生） |
| `has_provisioned_vm` | 仅 `admitted` 的那 1 例为 `true` |
| `has_completed_activation` | 全部 `null/false` |
| `has_accepted_tos` | 调用后接口返回 `success:true`，回读仍为 `false`（`admitted` 账号例外） |

### 2.7 设备画像差异（UA 内可见）

| 字段 | 设备甲 | 设备乙 |
| --- | --- | --- |
| 机型 | `NTH-AN00` | `redroid12_x86_64` |
| 厂商 / 品牌 | `HONOR` | `redroid` |
| 运营商 | `CHINA+MOBILE` | 空 |
| 屏幕 | `3.0 / 1080×1920` | `2.0 / 720×1184` |
| 语言 | `zh_CN` | `ja_JP` |
| Google 服务 | 有 | 无（另一镜像有） |

**设备头集合两端一致（`X-FB-Device-ID`、`X-ANDROID-ID`、`X-FB-Integrity-Machine-Id`、`X-FB-Family-Device-Id`），只有取值不同。**

### 2.8 设备画像改造尝试的结果

| 改造维度 | 结果 |
| --- | --- |
| 机型/品牌字符串 | 判定不变 |
| Google 服务（换带 GMS 的镜像） | 判定不变 |
| 系统版本（Android 15） | App 无法运行 |
| 屏幕 / 语言 | 未单独构成变量（与其它改造同时进行） |

**结论：可观测的这几项设备特征都不足以改变判定。**

---

## 3. 约束分类（按作用域）

| 作用域 | 约束 | 证据强度 |
| --- | --- | --- |
| 账号 | 年龄/身份核验状态 | 强（直接字段） |
| 账号 | 条款接受回读不一致 | 强 |
| 账号 | `viewer/name` 返回 `accountNotFound`（部分账号） | 强 |
| 设备 | 设备身份参与判定（同账号换设备结论不同） | 强 |
| 设备 | 设备画像具体项不改变判定 | 强 |
| 会话 | `start` 会话 token 与账号 token 看到的 `waitlist_status` 不同 | 强 |
| 会话 | `id_for_aymh` 与建号会话强绑定（缺失即 `saveFailed`） | 强 |
| 时间 | 提交间隔与并发影响命中率 | 强（量化数据） |
| 时间 | 同一设备的建号密度是否影响判定 | 弱（仅一次手动换 IP 的旁证） |
| 服务端 | `admitted` / `vm` 由服务端异步推进 | 强（无对应客户端接口） |

---

## 4. 判定模型的推断（按置信度）

**推断 A（置信度高）**
判定输入至少包含三组信号：账号自身状态、查询所用设备身份、提交节奏；
三者线性叠加，任一维度变差都会提高命中率。

**推断 B（置信度中）**
`REQUIRED` 不是建号时的"快照"，而是每次查询时按当前信号重新计算；
因此同一账号在不同时间/不同设备上可以得到不同结论。

**推断 C（置信度中）**
`has_accepted_tos` 的记录落在会话/设备作用域，账号作用域回读需要服务端同步；
这解释了"接口 200 但回读 false"。

**推断 D（置信度低）**
`admitted` 与 `vm` 的推进存在服务端排队机制，客户端不具备触发能力。

---

## 5. 尚未确定的问题（纯问题陈述）

| 序 | 问题 | 现有数据为何不足 |
| --- | --- | --- |
| 1 | 判定中"设备信号"具体由哪些字段构成 | 已改造的 4 项均无效，字段集不完整 |
| 2 | 是否存在设备级的建号计数阈值 | 只有一次换 IP 的旁证，缺对照 |
| 3 | 出口 IP 在判定中的权重 | 出口一直在同一地区，未做地区内 IP 对照 |
| 4 | `id_for_aymh` 是否可跨会话复用 | 老账号未持久化该值，无法回放 |
| 5 | 是否存在离开候补的接口 | 已枚举的 `/hatch/*` 中未见 |
| 6 | `saved_account_id` 是否改变账号归属 | 出现 `accountNotFound` 与之同时发生，因果关系未定 |
| 7 | `viewer/name` 的 404 是否可逆 | 未对 404 账号做后续观测 |

---

## 6. 关键字段与接口索引（供检索）

**接口**
```
/hatch/auth/start            /hatch/auth/send_otp          /hatch/auth/confirm_otp
/hatch/auth/register_completion
/hatch/auth/save_account      /hatch/auth/dbl_provision     /hatch/auth/sso_account_info
/hatch/accept_tos             /hatch/waitlist/join
/hatch/viewer/name            /hatch/viewer/profile
/hatch/activation_statuses    /hatch/age_verification/status
/hatch/tos_status             /hatch/checkpoint/status      /hatch/feature_invites/mine
```

**字段/枚举**
```
state: NOT_REQUIRED | REQUIRED | PENDING | CONFIRMED | FAILED_RETRYABLE | FAILED_FINAL | NOT_SUPPORTED
ccv_status / enable_native_ccv / is_geo_gated / waitlist_status
has_hatch_access / has_provisioned_vm / has_completed_activation / is_tos_accepted
disclosure_version / HATCH_ROW_v0 / disclosure_entity
selfie_head_movements / retries_left / accountNotFound / saveFailed
id_for_aymh / aymh_device_id / frl_access_token / abra_access_token / saved_account_id
```

**标识符**
```
device_id / X-FB-Device-ID / X-ANDROID-ID / X-FB-Integrity-Machine-Id / X-FB-Family-Device-Id
X-Meta-USDID / X-Meta-USDID-Missing
```
