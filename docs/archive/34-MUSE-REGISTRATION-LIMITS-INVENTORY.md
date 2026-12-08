# 34 Muse 注册全限制清单（已知 + 猜测）

日期：2026-12-05。用途：把注册过程中**遇到的每一种限制**、以及**所有参与判定的 ID**一次列清，
标注「已知（有实测证据）」与「猜测（未证实）」。配合 [P33 反编译线索](33-MUSE-APK-REVERSE-ENGINEERING-QUESTIONS.md) 使用。

---

## 0. 限制总览（先看这张）

| 类别 | 限制 | 状态 | 我们能绕吗 |
| --- | --- | --- | --- |
| **身份** | 年龄/身份核验 `REQUIRED`（SELFIE + 转头动作） | 已知存在 | ❌ 未找到可行绕法 |
| **身份** | 地区门槛 `is_geo_gated` | 已知存在 | ✅ 日本出口可过 |
| **身份** | 条款 `has_accepted_tos` 回读不一致 | 已知 | ⚠️ 调接口能 200，回读仍 false |
| **身份** | `viewer/name` 404 `accountNotFound` | 已知 | ❌ 未解 |
| **设备** | 机型/品牌/屏幕/运营商不一致 | 已知 | ⚠️ 改不动（redroid 属性源不读 build.prop） |
| **设备** | GMS / Play 完整性 | 猜测 | ❌ 换 GMS 镜像无效 |
| **设备** | 同一设备多账号 | 猜测 | ⚠️ 换 IP 后手动顺利（线索） |
| **设备** | `aymh` 设备绑定（save_account 500） | 已知 | ⚠️ 新账号可做，老账号不可补 |
| **速率** | 提交间隔过短 | 已知（强） | ✅ 拉长间隔即可 |
| **速率** | 并发争抢 | 已知（强） | ✅ 并发 1 |
| **速率** | 单设备账号密度 | 猜测 | 未验证 |
| **激活** | `waitlisted` → `admitted` | 已知（服务端异步） | ❌ 无接口可控 |
| **激活** | `vm` provision | 已知（跟随 admitted） | ❌ 同上 |
| **协议** | `count>1 / concurrency>1` 被任务层拒绝 | 已知 | ✅ 由批量 worker 循环发起 |
| **协议** | `viewer/name` 必须 `first_name`+`last_name` | 已知 | ✅ 已适配 |
| **协议** | `save_account` 必须 `frl_access_token`+`aymh_device_id` | 已知 | ✅ 已适配（新账号） |

---

## 1. 身份类限制（Identity）

### 1.1 年龄/身份核验（最硬的墙）

| 项 | 内容 |
| --- | --- |
| 接口 | `GET /hatch/age_verification/status` |
| 返回 | `{"state":"REQUIRED","methods":["SELFIE"],"retries_left":3,"selfie_head_movements":["RIGHT","UP","LEFT","UP","RIGHT"]}` |
| 另一态 | `{"state":"NOT_REQUIRED","methods":[]}` |
| 兼容字段 | `/hatch/activation_statuses` → `ccv_status`、`enable_native_ccv` |
| **已知规律** | 同账号同 token：MuMu 身份查 = `NOT_REQUIRED`；redroid 身份查 = `REQUIRED` |
| **已知规律** | 5 秒 + 并发 2 → 28 单 22 命中；5 秒 + 串行 → 10 单 2 命中；≥60 秒 → 0 命中 |
| **猜测** | 判定 = f(账号信号, 设备信号, 请求节奏)；三者叠加 |
| **未证实** | 是否可用「真实设备」或「通过完整性校验的设备」规避 |

### 1.2 地区门槛

`is_geo_gated` / `geo_access`：非日本出口会进候补或受限（P17 实测巴基斯坦 → 候补，日本 → 成功）。

### 1.3 条款接受

`GET /hatch/tos_status` → `has_accepted_tos`、`has_accepted_meta_ai_tos`、`disclosure_version=HATCH_ROW_v0`、
`disclosure_entity`、`disclosure_text`（日文）。
**现象**：`POST /hatch/accept_tos` 返回 `200 {"success":true}`，但回读 `has_accepted_tos` 仍为 false
（只有已 `admitted` 的账号回读为 true）。**猜测**：接受记录在「会话/设备」作用域，账号作用域延迟同步。

### 1.4 资料/命名

`POST /hatch/viewer/name` 必须 `{"first_name","last_name"}`（204）；其它形状 400。
部分账号返回 404 `accountNotFound`（**猜测**：`save_account` 迁移了账号归属）。

---

## 2. 设备类限制（Device）

### 2.1 客户端自报特征（UA 内，可直接对比 MuMu）

| 字段 | MuMu（`NOT_REQUIRED`） | redroid（`REQUIRED`） |
| --- | --- | --- |
| 机型 `FBDV`/`FBMF`/`FBBD` | `NTH-AN00` / `HONOR` | `redroid12_x86_64` / `redroid` |
| Build | `6c68859.1` | `SP1A.210812.016.C2` |
| 运营商 `FBCR` | `CHINA+MOBILE` | 空 |
| 屏幕 `FBDM` | `density=3.0, 1080×1920` | `density=2.0, 720×1184` |
| 语言 `FBLC` | `zh_CN_%23Hans` | `ja_JP` |

### 2.2 设备身份头（结构一致，仅取值不同）

```
X-FB-Device-ID            （device_id，UUID）
X-ANDROID-ID              （16 位十六进制）
X-FB-Integrity-Machine-Id （9+1+15 形状，如 iWYRa6HKG-Y0EaJgblPLx1Kf）
X-FB-Family-Device-Id    （UUID）
X-Meta-USDID / X-Meta-USDID-Missing
```

**已知**：`X-FB-Device-ID` 必须与请求体 `device_id` 一致，否则注册 403。
**猜测**：其余三项由服务端用于设备去重/风险累积。

### 2.3 `aymh` 设备绑定

`POST /hatch/auth/save_account` 与 `/hatch/auth/dbl_provision` 需要：
```json
{"frl_access_token": "...", "aymh_device_id": "<start 响应里的 id_for_aymh>"}
```
传 `device_id` 或 `machine_id` 替代 → **500 `saveFailed`**（"Could not save the account on this device"）。
**猜测**：服务端把账号绑到「建号那次 start 的设备标识」，事后无法迁移。

### 2.4 无法使用的伪装手段（都已验证失败）

| 手段 | 结果 |
| --- | --- |
| 改 `/system/build.prop` | 不生效（`getprop` 不变） |
| `resetprop` | `__system_properties_init error` |
| 绑定挂载自定义 `build.prop` | init 起不来，宿主卡死 |
| 换带 GMS 的镜像（litegapps） | 判定仍 `REQUIRED` |
| 换 Android 15 | App 崩（LSPatch 不兼容） |

---

## 3. 速率类限制（Rate）

| 自变量 | 实测 | 结论 |
| --- | --- | --- |
| 间隔 5 秒 + 并发 2 | 28 单 → 4 干净 / 22 命中 | **最差** |
| 间隔 5 秒 + 并发 1 | 10 单 → 8 干净 / 2 命中 | 并发是主要变量 |
| 间隔 ≥60 秒 + 并发 1 | 6 单 → 6 干净 / 0 命中 | 可用 |
| 间隔 600 秒 | 文档记录 5/5 干净 | 最稳 |

**猜测（未证实）**：同一设备累计建号数量存在阈值；同一出口 IP 短时间内多次注册会提高风险分
（用户手动换 IP 后同一 MuMu 窗口顺利，是重要线索）。

---

## 4. 激活类限制（Activation / Waitlist）

| 字段 | 现状 | 说明 |
| --- | --- | --- |
| `waitlist_status` | `waitlisted` / `null` / `admitted` | 只有 1 个账号自然变 `admitted` |
| `has_hatch_access` | 我们调 `accept_tos`+`waitlist/join` 后 **全部 true** | 这部分可控 |
| `has_provisioned_vm` | 仅 `admitted` 的那个为 true | **猜测**：跟随 admitted |
| `has_completed_activation` | 全为 `null/false` | **猜测**：服务端异步作业置位 |
| 候补退出接口 | 未找到 | 需要 APK 里确认是否存在 |

---

## 5. 协议层限制（任务接口）

| 限制 | 报错 |
| --- | --- |
| `count>1` | `Muse App 首版仅支持数量1、并发1、重试0` |
| `concurrency>1`（单任务） | 同上 |
| `register_retry_times>0` | 同上 |

**绕过方式**：批量由 `platforms/muse/batch.py` 的 worker 循环发起单任务。

---

## 6. 全部 ID 清单（谁生成、什么作用域、能否复用）

| ID | 来源 | 作用域 | 我们是否持久化 | 备注 |
| --- | --- | --- | --- | --- |
| `device_id` | App 内生成（安装上下文本地派生） | 设备 | ✅ `public["device_id"]` | 与 `X-FB-Device-ID` 必须一致 |
| `X-ANDROID-ID` | App 读取系统值 | 设备 | ✅ `public["device_identity"]` | 16 位十六进制 |
| `X-FB-Integrity-Machine-Id` | App 生成 | 设备 | ✅ 同上 | `start` 的 `id_for_aymh` 来自它 |
| `X-FB-Family-Device-Id` | App 生成 | 设备族 | ✅ 同上 | 用途未知 |
| `id_for_aymh` | `start` 响应 | **建号会话** | ✅ `public["id_for_aymh"]` | `save_account` 必需 |
| `abra_access_token` | `register_completion` | 账号 | ✅ 加密存储 | 状态查询用它 |
| `frl_access_token` | `register_completion` | 账号（FRL） | ✅ 加密存储 | `save_account` 参数 |
| `refresh_token` | `register_completion` | 账号 | ✅ 加密存储 | 刷新用 |
| `abra_user_id` | `register_completion` | 账号 | ✅ public | — |
| `account_id` | `register_completion` | 账号 | ✅ public | — |
| `frl_account_id` | `register_completion` | 账号 | ✅ public | — |
| `saved_account_id` | `save_account` 响应 | 账号（新） | ⚠️ 仅在任务详情里 | 疑似账号迁移后的主键 |
| `waterfall_id` | 我们生成 | 任务 | ✅ | 本地追踪用 |
| `attempt_id` | 我们生成 | 任务 | ✅ | 本地追踪用 |
| `X-Meta-USDID` | 空 + `Missing:1` | — | — | 我们未提供 |

---

## 7. 上下文字段（每次请求都可能参与判定）

| 字段 | 我们的值 | 说明 |
| --- | --- | --- |
| `X-API-Version` | `1.0.0` | 固定 |
| `User-Agent` | 设备 UA（tigon）/ Python UA（native） | **对比重点** |
| `region` | send_otp 不带 region | 实测省略更稳 |
| `supported_landing_presentations` | `["neutral"]` | 实测 |
| 语言/时区 | `ja_JP` / `Asia/Tokyo`（redroid） | MuMu 为 `zh_CN` |
| 屏幕 | `720×1184 @2.0`（redroid） | MuMu `1080×1920 @3.0` |

---

## 8. 优先级结论（要突破必须先解决）

1. **P0：`REQUIRED` 判定输入是什么** —— 决定服务器路线能否成立（见 P33 Q1）
2. **P1：`admitted` 能否被触发** —— 决定账号能否真正可用（见 P33 Q2）
3. **P2：设备特征能否对齐到「受信」** —— 目前所有伪装手段失败（P31）
4. **P3：`aymh` 是否可复用** —— 决定老账号能否补激活
