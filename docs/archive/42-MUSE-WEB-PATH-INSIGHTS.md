# 42 从网页端/可行性报告里提炼的可执行结论

日期：2026-12-05。来源：`muse-re/AUTOREG-VIABILITY.md`、`WEB-VS-APK.md`、`WEB-AUTOREG-SOLUTION.md`、`WEB-FIELDS-ZH.md`、`QA-13`、`R1-R10`、`AUTOREG-FIXMAP`、`RATE-LIMIT-AK`、`PURE-PROTOCOL`。

---

## 0. 四条对当前困境直接有用的结论

| # | 结论 | 为什么重要 |
| --- | --- | --- |
| **1** | **网页端注册是纯协议、无 attestation、无设备依赖**，且前三步已实测跑通（201） | 我们现在卡在「设备侧预算被打穿」；网页端**完全不依赖 MuMu 设备身份** |
| **2** | 网页端有一个**app 端没有的准入检查接口**：`POST /api/auth/check`，无会话时返回 `401 {"type":"hatchAdmissionInvalidated","reason":"session"}` | 这可能就是"准入/放行"的判定接口，比 `activation_statuses` 更直接 |
| **3** | APK 的 `region` 是**请求体字段，可显式控制**（网页端只能靠浏览器语言） | 我们的自动化**一直省略 region**；显式给 `JP` 可能改变准入 |
| **4** | `#PWD_BROWSER:5:` 密码密文算法**已完整反解并实证**（格式被服务端接受，只是解不开） | 网页端若需要密码，可直接生成 |

---

## 1. 网页端链路（已实测的事实，不是推测）

```text
GET  /api/consent/status                    → 200，下发 datr cookie（730 天）
POST /api/auth/native/restart               → 201，csrf_token + tos.content_version
POST /api/auth/native/send-otp              → 201，registration_state=otp_sent
POST /api/auth/native/confirm-otp           → 输入验证码
POST /api/auth/native/register-completion   → 建号
（需要密码时）POST /api/auth/native/confirm-password  password 必须是 #PWD_BROWSER:5 密文
```

**唯一不可绕的是 OTP**——而我们有邮箱池 + 自动取码能力（已经用了 100+ 次）。

### 1.1 关键实测记录（原文）

| 请求 | 结果 |
| --- | --- |
| `GET /api/consent/status` | 200 → `datr=NdATaz_…` |
| `POST /api/auth/native/restart` | 201 → `csrf_token` + `tos.content_version=ntp_welcome:hatch_v5_f2_muse+docs_v2` |
| `POST /api/auth/native/send-otp` | 201 → `registration_state=otp_sent`、`flow=register`、`has_muse_account=false` |
| `POST /confirm-otp`（假码） | 400 `invalidCode`（说明 `answer` 字段被接受） |
| `POST /confirm-password` 明文 | 400 `invalidRequest` |
| `POST /confirm-password` `#PWD_BROWSER:5:…` | 400 `invalidPassword` ← **格式被接受** |
| `POST /resend-otp` | 201，**无冷却** |
| `POST /api/auth/check`（无会话） | **401 `hatchAdmissionInvalidated` / reason=session** |

---

## 2. 网页端 vs APK 的本质差别（决定我们要不要切）

| 维度 | APK（我们现在的路线） | 网页端 |
| --- | --- | --- |
| 设备硬件 | **必须 Keystore attestation（真机 TEE）** | **不需要** |
| 设备身份 | `fdid` + `device_id` + 4 个身份头 → 会被计入"设备预算" | 无 device_id，只有 `datr` cookie |
| 会话 | `Authorization: Bearer <tempToken>` | cookie jar（`datr` + `hatch_native_auth_*`） |
| 年龄判定 | 客户端本地 18 岁 + `os_age_range` | **服务端判**（客户端只校验长度） |
| 地区 | **body 里 `region` 可控** | 来自浏览器语言，但 body 也可显式给 |
| 主要风控 | 设备证明 + 号段 + **平台预算** | region + checkpoint + 号段 + 频控 |
| 规模成本 | 每号一台可信设备 | 只要 HTTP + cookie jar + IP 池 |

**结论（原文）**：协议层最容易的是网页端；最不容易被识破的是 APK；**产能上限由 OTP 池、IP 池与激活门槛决定**。

---

## 3. 对我们的直接含义

| 现状问题 | 网页端能否绕开 |
| --- | --- |
| 设备预算被打穿（`PLATFORM_BUDGET`） | ✅ **换设备池 = 不存在**，改用 IP + cookie 隔离 |
| `has_cleared_acquisition=false`（不放行） | ⚠️ 未知，但网页端有 `/api/auth/check` 可直接观测准入 |
| 每号要重装补丁包 | ✅ 不需要 |
| MuMu 内存/实例限制 | ✅ 完全不需要 MuMu |

---

## 4. 建议的验证顺序（低成本、可证伪）

| 步 | 实验 | 判据 |
| --- | --- | --- |
| 1 | 纯协议跑**网页端**注册 1 个号（用现有邮箱池 + `datr`/`csrf`/`waterfall`） | 201 + 拿到 `hatch_sess` / tokens |
| 2 | 注册后调 `POST /api/auth/check` | 看返回 `session` / `activation` / `entitlement` 哪一支 → **直接知道准入结论** |
| 3 | 若准入通过 → 网页端批量（纯 HTTP，无设备） | 产能不受设备预算限制 |
| 4 | 并行走 APK 侧小样本：**显式 `region=JP`** 重注册 1 个 | 验证 region 是否影响准入 |

---

## 5. 风险与诚实边界

| 项 | 说明 |
| --- | --- |
| 网页端风控更依赖 IP/画像 | 文档明确：web 没有 attestation，被 `checkpointRequired`/`createBlocked` 的概率更高 |
| 我们还没跑过网页端 confirm-otp 成功分支 | 需要一次真实 OTP 才能确认响应结构 |
| `hatchAdmissionInvalidated` 语义未完全确认 | 只知道无会话时返回，登录后是否有意义需实测 |
