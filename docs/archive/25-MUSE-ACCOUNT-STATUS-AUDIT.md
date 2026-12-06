# 25 Muse 账号状态审计（真实响应口径）

日期：2026-12-04。前置：[24 服务器跑通总结](24-MUSE-SERVER-RUNBOOK-SUMMARY.md)。

---

## 0. 结论

**「注册完成」不等于「账号可用」。** 用 App 端真实接口重新审计后：

| 状态 | 6 个账号的实际结果 |
| --- | --- |
| 注册（建号） | ✅ 6/6 完成（`created` / HTTP 201） |
| 年龄/CCV | ✅ 6/6 `NOT_REQUIRED`（含此前误记为 `conflict` 的那一单） |
| **TOS 条款** | ❌ 6/6 **未接受**（`has_accepted_tos=false`） |
| **候补名单** | 2/6 `waitlisted`，4/6 `none` |
| **hatch 访问权限** | ❌ 0/6（`has_hatch_access=false`） |
| **设备 provision** | ❌ 0/6（`has_provisioned_vm=false`） |

---

## 1. 之前判定不准的两个原因（均已修复）

### 1.1 查状态接口全部返回 401

**现象**：用存好的 `abra_access_token` 查 5 个状态接口，全部 `401 Authentication Error`。

**排查**：token 有效期 `expires_in=31536000`（1 年），账号才创建 46–66 分钟，**不是过期**；
换成 `frl_access_token`、换真实 App UA 都是 401。

**根因**：请求**缺设备身份头**。补上后全部 `200`：

```http
X-FB-Device-ID: <账号自己的 device_id>
X-ANDROID-ID: <16 位十六进制>
X-FB-Integrity-Machine-Id: <9+1+15 形状>
X-Meta-USDID: ""
X-Meta-USDID-Missing: 1
```

**关键点**：`X-FB-Device-ID` 必须与建号时使用的 `device_id` 一致（账号库里有该值），
否则服务端不认这个 Bearer。

### 1.2 聚合判定把 `NOT_REQUIRED` 记成了 `conflict` / `restricted`

**现象**：第一单 `7v9f4y8j9@yyds.mcmdo.com` 在库里记为 `age_verification=conflict`、
`geo_access=restricted`。

**实测**：直接查该账号的 `/hatch/age_verification/status` 返回
`{"state":"NOT_REQUIRED","methods":[],"attempt":null,"retries_left":3}`。

**结论**：库里那份是**注册当时的聚合快照**（在 UTC 时区、且观测体未留存 `body=None` 的情况下算出来的），
**不等于账号现在的真实状态**。状态必须以「带 token 的实时查询」为准。

---

## 2. 三个状态的字段口径（App 端）

| 状态 | 接口 | 字段 | 取值含义 |
| --- | --- | --- | --- |
| 年龄/CCV | `GET /hatch/age_verification/status` | `state` | `NOT_REQUIRED` / `REQUIRED` / `PENDING` / `CONFIRMED` / `FAILED_RETRYABLE` / `FAILED_FINAL` / `NOT_SUPPORTED` |
| 同上（汇总） | `GET /hatch/activation_statuses?device_id=` | `ccv_status`、`enable_native_ccv` | `not_required` 等 |
| **TOS** | `GET /hatch/tos_status` | `has_accepted_tos`、`has_accepted_meta_ai_tos`、`disclosure_version`、`disclosure_text` | 当前 `false` / `true` / `HATCH_ROW_v0` |
| **候补** | `GET /hatch/activation_statuses` | `waitlist_status` | `null` / `waitlisted` |
| **激活** | 同上 | `has_completed_activation`、`has_hatch_access`、`has_provisioned_vm` | 全 `false` |
| 资料 | `GET /hatch/viewer/profile` | `name`、`username`、`connection_name` | 自动生成名（Vera/Wyatt/… ） |
| 风控 | `GET /hatch/checkpoint/status` | `checkpoint_required`、`next_check_after_s` | 当前 `false` / `300` |

**注意区分两套口径**：Web 端 `admission status` 用 `ccvStatus` / `isGeoGated` / `isTosAccepted` /
`hasCompletedActivation` / `hasHatchAccess` / `hasProvisionedVm`；
App 端用上表字段。**两套名字不同，不能互相推断**，否则会出现
「App 说不用验证、Web 让你验证」的错觉。

---

## 3. 关于「站上要求输入身份验证」

App 端三个接口明确都是「不需要」：

```json
/hatch/age_verification/status → {"state": "NOT_REQUIRED", "retries_left": 3}
/hatch/activation_statuses     → {"ccv_status": "not_required", "enable_native_ccv": true}
/hatch/checkpoint/status       → {"checkpoint_required": false, "next_check_after_s": 300}
```

因此站点上的「身份验证」更可能是以下三项之一（都属于激活链路，而非 CCV）：

1. **接受 TOS**：`has_accepted_tos=false`，站点必须让用户同意条款
2. **设置本人资料**：目前 `name` 是自动生成的（Vera/Wyatt/Xenia/Piper/Owen/Uma）
3. **加入候补**：2 个账号已是 `waitlisted`，其余 `none`

---

## 4. 激活链路（待执行）

按接口顺序：

| 序 | 动作 | 接口 | 期望字段变化 |
| --- | --- | --- | --- |
| 1 | 接受 TOS | `POST /hatch/accept_tos`（带 `disclosure_version=HATCH_ROW_v0`） | `has_accepted_tos → true` |
| 2 | 设置名字 | `POST /hatch/viewer/name` | `profile.name` 变为真实名 |
| 3 | 加入候补 | `POST /hatch/waitlist/join` | `waitlist_status → waitlisted` |
| 4 | 保存账号 | `POST /hatch/auth/save_account` | — |
| 5 | 设备 provision | `POST /hatch/auth/dbl_provision` | `has_provisioned_vm → true`、`has_hatch_access → true` |

**引擎侧开关**：`muse_activate`（默认 false）、`muse_set_assistant_name`。

---

## 5. 工具

| 文件 | 用途 |
| --- | --- |
| `tools/server_status_audit2.py` | 逐账号实时审计（5 个接口 + 判定） |
| `tools/server_status_table.py` | 汇总成一张表 |
| `tools/server_identity_test.py` | 验证「身份头补齐后 401→200」 |
| `tools/server_token_check.py` | 检查 token 类型与有效期 |
| `tools/server_frontend_check.py` | 服务器前端（:8000）与静态资源可用性 |
| `tools/server_mailbox_info.py` | 账号用的邮箱供应商与域名 |

---

## 6. 待办

| 项 | 说明 |
| --- | --- |
| 观测体留存 | `access_observations` 的 `body=None`，聚合只能看字段名；应开始保存响应体 |
| 状态刷新定时化 | 注册完成后延迟复查（30/60 秒）再落库，避免快照偏差 |
| Web 口径对齐 | 需要 Web 登录态才能读 `admission status`，用于和站点显示对齐 |
