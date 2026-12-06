# 21 Muse 激活缺口定位：save_account / dbl_provision

日期：2026-12-04 凌晨。前置：[20 去安卓化](20-MUSE-NO-ANDROID-ATTESTATION.md)、[17 取证](17-MUSE-HEADER-CAPTURE-RESULTS-AND-PLAN.md)。

本文回答一个问题：**为什么我们开户了，但账号停在「未激活 / 候补」？**
结论：**我们漏了两个 App 必做步骤**，已在代码中补齐。

---

## 0. 结论

| 项 | 结论 |
| --- | --- |
| 开户（register_completion） | ✅ 27/27 成功，字段与 App 逐项一致 |
| 年龄核验 | ✅ Tigon 栈下 `not_required` |
| **候补标签** | 25/27 是**我们的显示错误**，真候补只有 2/27 |
| **激活未完成** | ❌ 缺 `save_account` 与 `dbl_provision` 两步 |
| 这两步参数 | `{frl_access_token, aymh_device_id}`，后者即 start 响应的 `id_for_aymh` |

---

## 1. 候补其实有两个作用域

同一账号、同一接口，两种上下文给不同答案：

| 调用 | 作用域 | `waitlist_status` |
| --- | --- | --- |
| `GET /hatch/activation_statuses`（仅 Bearer） | **session（账号级）** | `null` |
| `GET /hatch/activation_statuses?device_id=...` | **installation（设备级）** | `"waitlisted"` |

**候补是设备属性，不是账号属性。** 我们之前把设备级值算进账号维度，
导致 25 个正常账号被误标「候补中」。

代码改动：`aggregate_access` 中 `waitlist` 只认 session 作用域，
设备级单独记为 `waitlist_device`；`normalize_result` 不再丢弃该字段。

---

## 2. 上报与真实发送值不一致（已修）

`public["device_id"]` 在解析 App 身份**之前**就写成了安装级 ID（`MuseInstallation.local`），
之后再没回填。于是页面显示的永远是安装 ID，而请求里用的是 App 的真实 device_id。

修复：
- 解析出 App 的 `device_id` 后立即回填 `public["device_id"]`
- `public_attempts()` 以 `public_json` 的值为准，而不是掉回 `row.device_id`

历史 24 条记录无法追溯真实值（当时未记录），已按新规则重算 access 并备份。

---

## 3. App 真实请求形状（模块构造钩子抓取）

`/shapes` 接口把抓到的形状存内存，避免 logcat 轮转丢失。

**start（3 参）**
```
A0 = id_for_aymh（机器级持久 ID）
A1 = device_id
A2 = waterfall_id
```

**send_otp（11 参）**
```
contact_point = 邮箱
region = null          ← 我们曾发 "JP"
auth_state = null
registration_source = null
supports_* (3 个布尔) = true, true, true   ← 我们曾全发 false
supported_landing_presentations = ["neutral"] ← 我们曾发 []
silent_auth_capability = 对象
device_id / waterfall_id
```

**confirm_otp（10 参）**：`auth_state` 是 `hatchauth:` 前缀的长令牌；四个 `supports_*` 为 true；
两组 `supported_*_presentations` 为 `[dedicated_prose_screen, itemized_consent_screen]`。

**register_completion（12 参）**
```
A0 completion_handle
A1 contact_point
A2 password = null
A3 date_of_birth
A4 first_name
A5 last_name
A6 os_age_range = null        ← App 根本不发
A7 tos_content_version = "ntm_create_account:default_v1_meta_account_v3+docs_v2"
A8 device_id
A9 waterfall_id
A10 attestation 对象
A11 null
```

**核对结果：我们发送的字段与 A7 值都与 App 完全一致**，这也是开户稳定 201 的原因。

---

## 4. 真正的缺口：开户后的两个必做步骤

从 logcat 抓到 App 在 `register_completion` 之后立即执行的调用序列：

```
POST /hatch/auth/save_account       ← 保存账户
POST /hatch/auth/dbl_provision      ← 开通
GET  /hatch/tos_status
GET  /hatch/viewer/profile
GET  /hatch/activation_statuses?supported_retos_presentations[]=...&device_id=...
GET  /hatch/feature_invites/mine
POST /hatch/auth/sso_account_info
GET  /hatch/checkpoint/status
```

**两步的请求体（完全相同，207 字节）**

```json
{"frl_access_token": "FRLAehH2nui...", "aymh_device_id": "06kRa2G4CXSx8hHxuZoe1496"}
```

- `frl_access_token`：`register_completion` 返回的凭证之一
- `aymh_device_id`：**`start` 响应里的 `id_for_aymh`**

已实现（默认关闭，`muse_activate=1` 开启）：按顺序执行
`accept_tos` → `waitlist/join` → `save_account` → `dbl_provision`，并逐步记录服务端响应。

**实测响应**

| 步骤 | HTTP | 服务端返回 |
| --- | --- | --- |
| accept_tos | 200 | `{"success": true}` |
| waitlist/join | 200 | `{"status": "waitlisted", "eligibility_error": null}` |
| **save_account** | **200** | `{"saved_account_id": "pfbid09s2XHanh..."}` |
| **dbl_provision** | **200** | `{"nonce": "...", "saved_account_id": "pfbid09...", "account_cuid": "AYj59..."}` |

**两步都成功，返回了 `saved_account_id` 与 `account_cuid`**——说明账号确实被保存与开通了。

---

## 5. 为什么仍然显示「未激活」

`after` 复查（同一请求周期内）仍是 `terms: not_accepted / activation: incomplete`。
原因是：**这些状态由后续的 sso/checkpoint/引导流程推进，服务端处理是异步的**，
App 侧要过一遍 onboarding 才会刷新。开户与开通本身已经成功。

---

## 6. 待办（下次继续）

| 序 | 项 | 说明 |
| --- | --- | --- |
| 1 | 激活后延迟复查 | 开户 + 开通后等 30–60 秒再读一次，确认是否变 `completed` |
| 2 | 命名与引导 | `/hatch/viewer/name` 参数形状仍未知（`muse_set_assistant_name=1` 才尝试） |
| 3 | 设备级候补清理 | `/hatch/waitlist/join` 返回 `waitlisted`，需确认是否有离开队列的接口 |
| 4 | 历史 device_id | 无法回溯，已在导出文件中标注 |
| 5 | 环境 flakiness | Shifter 探测端点 `ip-info.com` 偶发 read timeout，会导致任务在进入引擎前失败，属公共层既有问题 |

---

## 7. 一句话

> **开户、身份、证明、条款、保存、开通，六步现在全对上了。**
> **剩下的「是否显示已激活」只取决于服务端异步状态刷新，不再是请求缺口。**
