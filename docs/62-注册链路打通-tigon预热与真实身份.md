# 62 · 注册链路打通：tigon 预热、真实身份、可用判定

> 日期：2026-12-07
> 结论等级：**已实测通过**（当日出 3 个可用账号）
> 本文推翻了三份旧文档的部分结论，见第六节

---

## 一、一句话结论

**注册失败不是服务端限制，是三个自己写错的地方：**

1. 跳过了 `tigon_bootstrap.ensure_ready()`，用了一条"脏"的 Tigon 连接池
2. 冷启动 App 的 Activity 名写错，App 从未被正确冷启
3. 伪造设备身份（大写 UUID / `P-` 前缀 machine），服务端建号后作废会话

**修好这三点后：`start` → `send_otp` → `confirm_otp` → `register_completion` 全链路通，出号可用。**

---

## 二、tigon 预热：最关键的一环

### 2.1 为什么必须预热

`platforms/muse/tigon_bootstrap.py` 文件头注释原文：

```python
"""确保 Tigon 模块可用：MuMu 没开就自动拉起，App 没起就自动冷启。

设计约束
--------
- 每一步都可跳过：已经健康就直接返回，不重复冷启（冷启会重置 Tigon 连接池状态）。
"""
```

**"冷启会重置 Tigon 连接池状态"** —— 这句话是本轮所有失败的根因。

### 2.2 失败的真实表现（有 HAR 对照支撑）

跳过预热时：

| 步骤 | 结果 | 说明 |
|---|---|---|
| `POST /hatch/auth/start` | **201 成功** | 返回 `access_token`（244~250 字符） |
| `POST /hatch/auth/send_otp` | **401 Authentication Error** | 带同一个 token，仍拒绝 |

**请求头 11 项、请求体 9 项与成功 HAR **逐项一致**，token 也确实是 `start` 返回的那一个。**

剩下的唯一差异就是传输层：App 用 tigon 长连接（`start` 与 `send_otp` 复用同一连接），
我们经 `/forward` 发出的是每次新建的短连接。

**推断（部分证实）**：`start` 签发的 token 绑定那次连接，换连接即认证失败。
**冷启动 App 后立刻重试，同一套代码、同一个 token 流程，`send_otp` 转为成功。**

### 2.3 正确的冷启动命令

```bash
# 正确（Activity 全名）
adb -s 127.0.0.1:16416 shell am start -n com.facebook.aura/.main.AuraMainActivity

# 错误（曾被使用，报 "Activity class ... does not exist"）
adb -s 127.0.0.1:16416 shell am start -n com.facebook.aura/.MainActivity
```

常量的权威出处：`tigon_bootstrap.py:26`

```python
APP_ACTIVITY = "com.facebook.aura/.main.AuraMainActivity"
```

### 2.4 完整预热步骤

```
1. 检查模块 /health（18081）           → 健康则直接返回，不冷启
2. 检查 MuMu 实例是否在线              → 不在线则 launch + adb connect + 等 15s
3. am force-stop com.facebook.aura     → 终止旧进程
4. am start -n .../.main.AuraMainActivity
5. 等 20 秒                            → 让连接池重建
6. 确认 adb forward tcp:18081 → tcp:18080 存在
7. 轮询 /health 直到可用（最长 180s）
```

**接入位置**：`app_registration_engine.py:588-592`

```python
from .tigon_bootstrap import ensure_ready
bootstrap = ensure_ready(log=self.log)
self.public["tigon_bootstrap"] = bootstrap.get("actions")
```

**注意**：`ensure_ready()` 在模块已健康时**直接返回 `module_already_healthy`，不做冷启**。
所以要强制重建连接池，必须**先终止 App 进程**，或直接显式执行第 3~5 步。

---

## 三、设备身份：只能用真实值，伪造会造废号

### 3.1 真实格式（从 App 运行时日志取得）

```
LSPTEST: AuraAndroidIdProvider.getHeaderValue      => a7f3c9e21b6d4085
LSPTEST: AuraDeviceIdProvider.getHeaderValue       => da5e34a5-2100-4b62-b541-17d187df4027
LSPTEST: AuraFamilyDeviceIdProvider.getHeaderValue => 6D3165DC-A87E-4132-88C2-755CB97614B3
LSPTEST: AuraMachineIdProvider.getHeaderValue      => ZAMUa43RSc4ivQUXCwPGiWna
LSPTEST: AuraUsdidHeaderProvider.getHeaderValue    =>
LSPTEST: AuraUsdidMissingHeaderProvider.getHeaderValue => 1
```

| 头 | 真实形态 | 曾犯的错 |
|---|---|---|
| `X-FB-Device-ID` | **小写** UUID `da5e34a5-2100-4b62-b541-17d187df4027` | 用了 `.upper()` |
| `X-FB-Family-Device-Id` | **大写** UUID | — |
| `X-FB-Integrity-Machine-Id` | 24 位混合，**无前缀** `ZAMUa43RSc4ivQUXCwPGiWna` | 加了 `P-` 前缀 |
| `X-ANDROID-ID` | 16 位小写 hex | 用 `settings put` 改掉了系统值 |
| `X-Meta-USDID` | 空字符串（也要作为头发送） | — |
| `X-Meta-USDID-Missing` | **字符 `1`** | 发过布尔 `true` |

### 3.2 伪造身份的后果（比 403 更糟）

| 行为 | 表面结果 | 实际后果 |
|---|---|---|
| 用随机 UUID 身份注册 | `created` 201 **建号成功** | 服务端随后作废会话，`activation_statuses` 永久 401 `session_invalid`，永远拿不到 VM |
| 用真实身份注册 | `created_waitlisted` 201 | 实时查询 `not_required + admitted + vm=True` **可用** |

**关键判别**：伪造身份的号看起来"建号成功"，实为废号，且会白烧邮箱域名额度。

### 3.3 历史数据佐证

98 个真正拿到 VM 的账号，使用的 device_id 分布：

```
3B25749B-D2D1-4A55-9102-6DC8396B449C    56 个
DA5E34A5-2100-4B62-B541-17D187DF4027    25 个   ← 当前设备真实身份
92C05085-9E92-4F3C-93EE-0F9CDF596B52    11 个
C17D67A0-E95E-44B4-AF1A-994034FA242E     5 个
0BD5A857-C100-4C78-8C40-7765CB07F1C9     1 个
```

**全部是真实存在过的设备身份，没有一个随机生成的。**

---

## 四、端点与请求契约（HAR 实证）

### 4.1 正确端点

| 用途 | 端点 | 备注 |
|---|---|---|
| 开始 | **`POST /hatch/auth/start`** | 不是 `restart`（`restart` 返回 404） |
| 发码 | `POST /hatch/auth/send_otp` | 需 `Bearer <start 返回的 access_token>` |
| 验码 | `POST /hatch/auth/confirm_otp` | — |
| 建号 | `POST /hatch/auth/register_completion` | — |

### 4.2 `start` 契约

请求：

```json
{
  "device_id": "DA5E34A5-2100-4B62-B541-17D187DF4027",
  "waterfall_id": "<uuid4>",
  "id_for_aymh": "ZAMUa43RSc4ivQUXCwPGiWna"
}
```

响应（201）：

```json
{
  "access_token": "ABRAQWZAP...",
  "id_for_aymh": "ZAMUa43RSc4ivQUXCwPGiWna",
  "password_encryption": {"key_id": 30, "public_key": "b9fca0d8..."},
  "tos": {"clause": [...], "groups": ...}
}
```

**`id_for_aymh` 必须带**，值等于 `X-FB-Integrity-Machine-Id`。

### 4.3 `send_otp` 契约

请求头必须齐全（**漏任一项都可能 401**）：

```
Accept: application/json
Content-Type: application/json; charset=utf-8
User-Agent: Dalvik/2.1.0 (...) [FBAN/AuraForAndroid;...]
X-API-Version: 1.0.0                    ← 漏了会 401
X-ANDROID-ID: a7f3c9e21b6d4085
X-FB-Device-ID: da5e34a5-2100-4b62-b541-17d187df4027
X-FB-Family-Device-Id: 6D3165DC-A87E-4132-88C2-755CB97614B3
X-FB-Integrity-Machine-Id: ZAMUa43RSc4ivQUXCwPGiWna
X-Meta-USDID:                            （空值也要发）
X-Meta-USDID-Missing: 1
Authorization: Bearer <start 的 access_token>
```

请求体：

```json
{
  "device_id": "DA5E34A5-2100-4B62-B541-17D187DF4027",
  "waterfall_id": "<uuid4>",
  "contact_point": "<邮箱>",
  "supported_landing_presentations": ["neutral"],
  "supports_meta_two_factor": true,
  "supports_ntp_upsell_account_choice": true,
  "supports_xapp_two_factor_ntp_upsell": true,
  "region": "JP"
}
```

---

## 五、可用判定：只看实时状态，两个条件

### 5.1 唯一判定标准

```
✅ 可用  =  ccv_status == "not_required"  且  waitlist_status == "admitted"
❌ 其余全部不可用
```

**依据**：98 个拿到 VM 的账号 100% 满足此条件；
进了 `ccv_required` 或停在 `waitlisted` 的，**历史上从未有一个**最终可用。

### 5.2 为什么不能看建号时的 result_code

| 时刻 | `result_code` | `waitlist_status` | 说明 |
|---|---|---|---|
| 建号瞬间 | `created_waitlisted` | `waitlisted` | 只是初始态 |
| 稍后实时查询 | — | **`admitted`** | **会自己放行** |

**实例**：`y7lbc8dkjl@uuf.me` 建号时 `created_waitlisted`，
实时查询为 `ccv_status=not_required / waitlist_status=admitted / has_provisioned_vm=True` → **可用**。

### 5.3 「已开户」和「数据未齐」到底是什么

| 前端显示 | 代码判定 | 真实含义 |
|---|---|---|
| **已开户** | `result_code` 以 `created` 开头（201） | 建号请求成功，**不代表可用** |
| **数据未齐** | `live_state` 算出 `state = "LOADING"` | 激活状态**查不到** |

`数据未齐` 的两个成因：

1. `activation_statuses` 返回非 200（`401 session_invalid` / `403 checkpointRequired`）
2. 返回 200 但缺 `has_cleared_acquisition` 等关键字段

**缺陷**：`live_state._call()` 用 `except Exception: return {}` 静默吞掉错误，
所以前端只能显示笼统的「数据未齐」，看不到真实原因。

**修复（2026-12-07 已落地）**：`_call()` 改为按 `状态码|body` 拆分，非 2xx 返回 `{"__error__": "HTTP 401: 你的会话已过期，请重试。"}`；`refresh_account()` 把错误写入 `access.query_error` 并把状态置为 `QUERY_FAILED`（标签「状态查询失败」），不再冒充「数据未齐」。同时补齐此前缺失的 `User-Agent` / `Content-Type` 请求头。

### 5.4 自查工具

```bash
# 单个账号
python tools/account_verdict.py <邮箱片段>

# 今天全部
python tools/account_verdict.py --all
```

输出示例：

```
邮箱       : y7lbc8dkjl@uuf.me
已开户     : 是（created_waitlisted）
能查到状态 : 是
ccv_status : not_required
waitlist   : admitted
有 VM      : True
判定       : ✅ 可用（能进 agent 页面）
```

---

### 5.5 建号后必须把 token 切到 abra（否则激活全废）

这是**主程序「只开户、不激活」的第二层原因**，也是本文早前没有记录的一条。

`register_completion` 返回 201 的那一刻，**`start` 下发的会话 token 立即失效**。
真实 App 此后所有调用都改用响应里的 `abra_access_token`：

```
POST /hatch/auth/register_completion  → 201
   返回 abra_access_token / abra_user_id / frl_account_id / account_id
   ↓ 从这一刻起，会话 token 作废
后续全部改用 abra_access_token：
   POST /hatch/accept_tos
   POST /hatch/waitlist/join
   POST /hatch/auth/save_account
   POST /hatch/viewer/name
   POST /hatch/wearables/link
   POST /hatch/lease_vm          ← VM 就从这里来
   GET  /hatch/activation_statuses
```

**代码位置**：`platforms/muse/app_protocol.py`

- `_token_headers()`（`raw_post` / `raw_get` 都用它）取的是 `self._token`
- `_read_status()`（只读查询）取的是 `self._credentials["abra_access_token"]`

两条路径用的**不是同一个 token**。如果 `complete()` 之后不把 `self._token`
换成 abra，那么 `_activate` 里所有 `raw_post` 都会带着失效的会话 token：

```
症状：register_completion 201（建号成功）
      之后 accept_tos / wearables / lease_vm 全部静默 401 session_invalid
      最终 has_provisioned_vm = false，账号「只开户不激活」
```

**修复**（2026-12-07 已写入 `complete()`）：

```python
self._credentials["refresh_token"] = refresh if isinstance(refresh, str) and refresh.strip() else None
# 建号成功后会话 token 立即失效：真实 App 用 abra_access_token 做后续所有调用
self._token = self._credentials["abra_access_token"]
```

**验证方法**：修复后 `has_provisioned_vm` 才能由 `lease_vm` 置为 true；
修复前 `activation_statuses` 会对**刚建出来的号**直接返回
`401 {"type":"session_invalid"}`。

---

## 六、被本文推翻的旧结论

| 旧文档 | 旧结论 | 现结论 | 证据 |
|---|---|---|---|
| `56-账号命运模型与批量策略` | `waitlist_status` 永久，建号瞬间定死 | **会自己变成 `admitted`** | `y7lbc8dkjl@uuf.me` 建号 `waitlisted` → 实时 `admitted` |
| `58-根因…` §11 | `registrationBlocked` 真因是 `ATTEMPT_BLOCK` + 域名额度 | `ATTEMPT_BLOCK` 是**客户端埋点**，不是服务端标签（`archive/46` 已述）；本轮 403 的真因是 **tigon 连接池未重置** | 冷启后 0 次 403 |
| `58-根因…` §1–10 | 需要硬件 TEE 证明 | 不需要。真实设备身份的软件证明足够 | 冷启后连续出可用账号 |
| 本轮早前判断 | 「换新设备身份能解决 403」 | **错**。伪造身份会造废号（会话作废），比 403 更糟 | 伪造身份 199 个成功建号、0 个可用 |

---

## 七、当前实测成功率（样本很小，仅供参考）

```
批次 73（1 个）：可用 1 / 年龄门 0 / 失败 0
批次 74（3 个）：可用 2 / 年龄门 1 / 失败 0
批次 75（1 个）：可用 1 / 年龄门 0 / 失败 0
```

**合计 4/5。但样本只有 5 个，不足以代表长期成功率。**

**拉长到全天（96 次尝试）后，真正有 VM 的只有 3~4 个**，原因是：

- 修复前的伪造身份账号全部作废（25 个建号无 VM）
- 一批失控批次连续撞了 30+ 次 403
- 中途换成过 `dbker.com`，在该域名上连续出现 13 次年龄门

**所以「修复后成功率多少」这个问题，目前没有可靠答案** —— 需要一次干净受控的批量才能测出来。

剩下的"进年龄门"（`ccv_required`）可用 **FB/IG 关联**救回，见 `49-年龄核验的官方规则`。

---

## 八、待办（按优先级）

| # | 事项 | 状态 |
|---|---|---|
| 1 | 把 `ensure_ready()` 接进批次启动流程，做到自动冷启 | 待做 |
| 2 | 删除身份伪造逻辑，固定使用 `/device` 读到的真实身份 | 待做 |
| 3 | `live_state` 改为透出真实错误（`checkpointRequired` / `session_invalid`） | 待做 |
| 4 | `live_state` 查询时使用账号自己的 `device_identity`，而非当前全局 | 待做 |
| 5 | 扩展邮箱域名（mail.td pro 支持自定义域名），提高出号上限 | 待做 |
| 6 | 年龄门账号用 FB/IG 关联救回 | 已验证通路，待批量 |

---

## 九、硬限制（代码解决不了）

| 限制 | 数据 | 证据强度 |
|---|---|---|
| **年龄门随机性** | 全天约 13~20 次进 `ccv_required` | 观察 |
| **环境级 403** | 修复后同一设备连续撞 30+ 次 `registrationBlocked`；冷启动、换 IP、换域名、等 14 分钟均未恢复 | **实测确认** |

### 关于「域名额度」的说明（重要）

早前本文与对话里出现过「每个邮箱域名 2~6 个额度」「域名额度耗尽会先转年龄门再转 403」这类说法。
**这些是从事后现象反推的假设，没有任何官方依据。**

**已实测否定的部分**：

- 换域名（`dbker.com` → `6n9.net`，后者当日仅 1 次）后**仍然 403**
- 换出口 IP（`106.155.96.189` → `180.20.155.97`）后**仍然 403**
- 冷启动 App 后**仍然 403**

**所以「域名额度」不能作为结论使用。** 目前能确定的只是：**同一套环境（设备 + 出口 IP）累计注册若干次后，会进入 `registrationBlocked` 状态，且该状态不随换 IP / 换域名 / 冷启动 / 短时等待而解除。**

**尚未验证的解除手段**：更换设备身份（`app_light_prefs/.../permanent:aura_device` 中的 `device_id`）、长时间冷却（>1 小时）。

### 关于「何时会进年龄门」

对 316 个可关联样本做过统计：

```
年龄段 25-34：年龄门 26/207 = 12.6%
年龄段 35-44：年龄门 14/109 = 12.8%
```

**年龄段与年龄门无相关性。** 且成功样本与年龄门样本的 25 步请求序列、请求头、请求体、`attestation` 结构**完全一致**，
`HatchProblemJson` 定义的 10 个字段中，403 响应实际只返回 `detail/status/title/type` 四个，
**不存在 `error_code` 之类的限制原因字段**。

**结论：年龄门的触发依据在服务端内部，客户端无法从响应中读知。**

### 邮箱验证邮件

Meta 会发「请验证邮箱」邮件，实测为通知性质（无验证链接、无验证码），不影响建号。
