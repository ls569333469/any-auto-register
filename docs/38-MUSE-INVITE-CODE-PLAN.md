# 38 Muse 邀请码批量兑换方案

日期：2026-12-05。前置：[03 架构](03-MUSE-AUTO2-PLUGIN-EXECUTION-PLAN.md)（平台插件 + 协议层 + 存储 + 任务流水）、[26 激活链路](26-MUSE-ACTIVATION-CHAIN-RESULTS.md)、[35 状态模型](35-MUSE-LIMITS-ANALYSIS.md)。

**目标**：输入邀请码（可批量），让指定账号完成兑换，兑换后自动进入后续激活链路（`admitted` → VM）。

---

## 1. 客户端证据（已从 APK 源码确认）

| 项 | 内容 |
| --- | --- |
| 接口 | `POST /hatch/invite_code/redeem`（`StefiHatchPath` 与 `ConnectionsInvitesStefiPath` 同一路径） |
| 请求模型 | `RedeemInviteCodeRequestJson` —— **只有一个字段 `code`** |
| 响应模型 | `RedeemInviteCodeResponseJson` —— **只有一个字段 `waitlist_status`** |
| 错误模型 | `{"type": "...", "detail": "..."}`，类型集合固定四种 |
| 相关接口 | `POST /hatch/invite_code/generate`（生成码）、`GET /hatch/feature_invites/mine`（我发出的邀请） |
| 客户端状态影响 | 兑换后 `updateHasRedeemedInviteCode(result)` → `has_redeemed_invite_code=true` |

### 1.1 错误类型对照（`InviteCodeServerErrorKt.USER_FACING_ERROR_TYPES`）

| 服务端 `type` | 客户端展示分类 | 含义 | 我们该怎么做 |
| --- | --- | --- | --- |
| `inviteCodeInvalid` | `invalid_code` | 码不存在/格式错 | 换码，不重试 |
| `inviteCodeUsedUp` | `code_used_up` | 码已被用尽 | 标记该码作废，换号换码 |
| `inviteCodeRevoked` | `code_revoked` | 码被撤销 | 标记作废 |
| `inviteCodeWindowExpired` | `redemption_window_expired` | 兑换窗口过期 | 标记过期 |

> 这四类都是**码本身的问题**，与账号无关 → 绝不重试同一码。

---

## 2. 与现有架构的衔接

现有链路（已跑通，40+ 账号 `FULLY_ACTIVATED`）：

```
建号 → accept_tos(disclosure_text) → wearables/link → lease_vm(type=0) → admitted + vm
                                                          ↑
                                                  本方案插在这里
```

**邀请码兑换的位置**：在 `accept_tos` 之后、`lease_vm` 之前。

兑换成功后服务端会改 `waitlist_status`（可能直接 `ADMITTED`），此时 `lease_vm` 就能拿到 VM。
因此**兑换完成后必须立刻调用 `platforms/muse/advance.py::advance()`**，否则账号会停在候补态。

```
账号 → [兑换 redeem] → 成功 → advance()（刷新 + 补 lease_vm + 回写状态）
                     → 失败 → 记录错误类型，不重试该码
```

---

## 3. 数据模型（新增表）

### 3.1 `muse_invite_codes`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | int | 主键 |
| `code` | str（唯一） | 邀请码原文 |
| `status` | str | `available` / `used` / `invalid` / `expired` / `revoked` |
| `bound_email` | str | 成功绑定到哪个账号（一码一账号） |
| `bound_at` | datetime | 绑定时间 |
| `attempts` | int | 尝试次数（失败也计） |
| `last_error` | str | 最近一次错误类型 |

**核心约束：一码一账号**（`used` 后不再分配给其它账号，避免 `code_used_up` 浪费）。

### 3.2 `muse_invite_runs`

| 字段 | 说明 |
| --- | --- |
| `id` / `created_at` / `state` | 批次标识与状态 |
| `params_json` | 全部参数（见 §4） |
| `submitted` / `success` / `failed` / `codes_exhausted` | 计数 |
| `csv_path` | 明细导出路径 |

---

## 4. 参数（全部可自定义，沿用 batch 的 schema 模式）

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `codes` | — | 邀请码列表（多行粘贴 / 文件导入） |
| `target_mode` | `auto` | `auto`=自动挑未兑换的候选账号；`emails`=指定邮箱；`recent`=最近 N 个 |
| `target_emails` | [] | `target_mode=emails` 时使用 |
| `target_limit` | 10 | 目标账号上限 |
| `only_unredeemed` | true | 只对 `has_redeemed_invite_code != true` 的账号操作 |
| `interval_seconds` | 30 | 两次兑换之间的间隔 |
| `concurrency` | 1 | 固定 1（同一设备单会话） |
| `max_failures` | 5 | 连续失败上限 |
| `stop_when_codes_exhausted` | true | 码用尽即停 |
| `auto_advance` | true | 兑换成功后立即走 `advance()` |

---

## 5. 接口设计（`api/muse.py` 追加）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/api/muse/invites/import` | 导入码：`{"codes": ["...", ...]}`，返回新增/重复/去重后数量 |
| `GET` | `/api/muse/invites` | 码池统计：`available / used / invalid / expired` + 最近记录 |
| `POST` | `/api/muse/invites/runs` | 创建兑换任务（参数见 §4），返回批次 |
| `GET` | `/api/muse/invites/runs/{id}` | 进度：成功/失败/剩余码/下一个账号 |
| `POST` | `/api/muse/invites/runs/{id}/stop` | 停止 |
| `POST` | `/api/muse/invites/runs/{id}/resume` | 续跑（与批次的续跑同语义） |
| `GET` | `/api/muse/invites/runs/{id}/csv` | 明细导出 |

**执行器**：新增 `platforms/muse/invite.py`，与 `batch.py` 同构（线程 worker + 间隔闸门 + 进度落库 + CSV）。

---

## 6. 执行流程（单次兑换）

```
1. 取一个 available 码 + 一个候选账号（未兑换）
2. 用账号凭证构造请求头（abra_access_token + device_identity）
3. POST /hatch/invite_code/redeem  body={"code": "..."}
4. 解析结果：
   200 且 waitlist_status 存在 → 成功
   4xx type ∈ 四类码错误    → 失败，码标记为 invalid/expired/revoked/used
   其它（401/403/5xx）      → 账号侧问题，码回池，记录并跳过该账号
5. 成功：把码标记 used + bound_email；回读 activation_statuses
   → 若 auto_advance：调 advance()（补 lease_vm）
6. 写 CSV 一行：时间/账号/码/结果/错误类型/兑换后 waitlist/是否拿到 VM
```

---

## 7. 前端交互

Muse 账号页新增 **「邀请码」** 入口（与「批量自动注册」并列）：

| 控件 | 说明 |
| --- | --- |
| 邀请码输入 | 多行文本框（一行一个），显示去重后数量 |
| 目标账号范围 | 自动 / 最近 N 个 / 指定邮箱 |
| 间隔（秒） | 默认 30 |
| 兑换后自动激活 | 开关，默认开 |
| 启动按钮 | 创建并启动兑换任务 |
| 进度区 | 成功 x / 失败 y / 剩余码 z / 当前账号 |
| 结果表 | 账号 · 码 · 结果 · 错误类型 · 兑换后状态 |
| 导出 | CSV |

**颜色**：成功绿；`code_used_up` / `invalid_code` 红；`redemption_window_expired` 橙。

---

## 8. 实施步骤

| 步 | 内容 | 产出 |
| --- | --- | --- |
| **0** | **请求形状探测**：拿 1 个码 + 1 个账号，验证 `{"code": x}` 是否被接受（客户端还有两个布尔参数，先用最小体探测） | 探测记录 + HAR |
| 1 | `platforms/muse/invite.py`：码池 + worker + 结果解析 | 执行器 |
| 2 | 建表 `muse_invite_codes` / `muse_invite_runs` | 迁移 |
| 3 | `api/muse.py` 六个端点 | 接口 |
| 4 | 前端「邀请码」面板 | UI |
| 5 | 实跑：3 个码 × 3 个账号验证 | 验收数据 |
| 6 | 回归测试 `pytest -k muse` | 全绿 |

---

## 9. 验收标准

| # | 判据 |
| --- | --- |
| A1 | 导入去重正确（重复码不重复入库） |
| A2 | 一码只成功绑定一个账号，重复使用会被服务端拒绝且码不回收 |
| A3 | 四类码错误全部被正确分类并落库 |
| A4 | 兑换成功后账号在 15 分钟内到达 `FULLY_ACTIVATED`（auto_advance 生效） |
| A5 | 中断后 `resume` 能从中断处继续，不重复消耗码 |

---

## 10. 风险与边界

| 风险 | 处理 |
| --- | --- |
| 码是一次性资源，试探会消耗 | **探测阶段用已作废码或单码单账号**；正式跑时一码一账号、不重试 |
| 兑换接口可能有额外布尔参数（客户端传了 2 个） | 步骤 0 先探测；若必须，再补参数并写入 `muse_*` extra |
| 兑换成功但服务端未立刻放行 | `auto_advance` + 后台 2 分钟循环兜底 |
| 账号侧 401（凭证过期） | 跳过并标记 `no_token`，不消耗码 |
| 码来源不明（无效/过期） | 全部标 `invalid/expired`，不再复用 |

---

## 11. 已确认的字段速查（实现时直接照抄）

```jsonc
// 请求
POST /hatch/invite_code/redeem
{"code": "ABC123"}

// 成功响应
{"waitlist_status": "admitted"}   // 也可能是 "waitlisted"

// 失败响应
{"type": "inviteCodeInvalid", "detail": "..."}
// type 取值：inviteCodeInvalid | inviteCodeUsedUp | inviteCodeRevoked | inviteCodeWindowExpired
```

**请求头**：与其它 Muse 接口一致 —— `Authorization: Bearer <abra_access_token>` + 设备身份四件套（`X-FB-Device-ID` / `X-ANDROID-ID` / `X-FB-Integrity-Machine-Id` / `X-FB-Family-Device-Id`），经 tigon 模块 `/forward` 发出。

---

## 12. 实测关联（2026-12-05 21:40）：激活必须兑换邀请码

### 12.1 数据

统计全库 178 条尝试记录的 `has_redeemed_invite_code` 与最终激活状态：

| 激活状态 | 已兑换邀请码 | 数量 |
| --- | --- | --- |
| **完全可用（FULLY_ACTIVATED）** | **True** | **72** |
| 候补中（ALREADY_WAITLISTED） | False | 40 |
| 需年龄核验（AGE_VERIFICATION） | False | 39 |
| 未刷新 / 数据未齐 | None | 24 |

**所有 72 个「完全可用」账号的 `has_redeemed_invite_code` 都是 True；所有「候补中」都是 False，无一例外。**

### 12.2 单账号探测（新设备建号后 20 分钟仍候补）

```
waitlist_status              = waitlisted
waitlist_available           = True
has_cleared_acquisition      = False
invite_code_entry_available  = False
has_hatch_access             = True
has_provisioned_vm           = False
ccv_status                   = not_required
hatch_wearables_linked       = True
has_redeemed_invite_code     = False

POST /hatch/waitlist/join → 200 {"status":"waitlisted","eligibility_error":null}
POST /hatch/lease_vm      → 200 {"error_title":"你还没有访问权限",
                                 "error_summary":"访问权限目前受限。我们希望很快能扩大可用范围。"}
```

### 12.3 结论（**已修正，见 12.5**）

| 结论 | 说明 |
| --- | --- |
| `waitlist/join` 只把账号排队，**不放行** | 需要额外的放行条件 |
| 之前能自动激活的账号 | `has_redeemed_invite_code=True` |
| 新设备建号后 | 无自动放行 → 一直 `waitlisted`，`lease_vm` 恒报「没有访问权限」 |

**12.5 修正：这不是「必须由我们兑换邀请码」**

后续核对发现以下事实，推翻 12.3 的强推断：

| 核对项 | 结果 |
| --- | --- |
| 我们在所有 HAR 里调用过 `/hatch/invite_code/redeem` 吗 | **0 次**（从未调用） |
| 代码里 `invite_code` 的引用 | 仅 4 处，且都是**读字段/标签**（`live_state.py`），没有调用接口 |
| 那 72 个 `True` 是谁写的 | **服务端写入**（放行瞬间自动标记） |
| 放行是否仍在继续 | **12:13 UTC 之后停摆**：之后建号 14 个，只有 12:13 那一个被放行；其余全部候补（最长已等 2 小时） |
| 候补账号的 `invite_code_entry_available` | 全部 **False**（服务端当前不开放邀请码入口） |

**因此正确表述是**：`has_redeemed_invite_code=True` 是「已越过邀请环节」的**服务端记账标记**，
而不是「有人输入了邀请码」。当前真正的瓶颈是**服务端放行（admission）在 12:13 UTC 停止**，
而不是缺少邀请码输入动作。

**待验证的唯一分支**：若拿到真实邀请码，调用 `POST /hatch/invite_code/redeem` 是否能让账号立刻 `admitted`
（本方案步骤 0 即是此验证）。在拿到码之前，只能观察服务端下次放行窗口。


### 12.4 对实施顺序的影响

原计划「先做兑换、再看激活」的顺序要改成：**兑换是激活的前置条件**，`advance()` 里应在 `waitlist/join` 之后、`lease_vm` 之前尝试兑换（若有可用码）。

```
accept_tos → waitlist/join → 【invite_code/redeem】 → lease_vm（成功即 admitted + vm）
```

---

## 13. 步骤 0 实测结果（2026-12-05 21:55）

### 13.1 请求形状：已验证正确

```http
POST /hatch/invite_code/redeem
{"code": "0I2IH2"}
→ 400 {"title":"Invite Code Redemption Failed",
        "detail":"推荐码无效，请检查并重试。",
        "type":"inviteCodeInvalid","status":400}
```

**关键判断**：服务端返回的是**「码无效」而不是「参数缺失/形状错误」**，
说明客户端的两个布尔参数并非必填，`{"code": ...}` 就是完整形状 —— 步骤 0 通过。

### 13.2 码有效性：`0I2IH2` 无效

| 变体 | 结果 |
| --- | --- |
| `0I2IH2`（原样） | `inviteCodeInvalid` |
| `0i2ih2`（小写） | `inviteCodeInvalid` |
| `0I2IH2␠`（尾空格） | `inviteCodeInvalid` |
| `␠OI2IH2`（前空格 + O/0 混淆） | `inviteCodeInvalid` |
| `0l2lh2`（l/I 混淆） | `inviteCodeInvalid` |

**结论：该码在服务端不存在/已失效/非本地区可用**；
且因为这些尝试都返回 `inviteCodeInvalid`（不是 `inviteCodeUsedUp`），
说明码并未被消耗，重试不会浪费。

### 13.3 兑换前后账号状态（无变化）

| 字段 | 兑换前 | 兑换后 |
| --- | --- | --- |
| `waitlist_status` | `waitlisted` | `waitlisted` |
| `has_cleared_acquisition` | `False` | `False` |
| `has_redeemed_invite_code` | `False` | `False` |
| `has_provisioned_vm` | `False` | `False` |
| `lease_vm` | 「你还没有访问权限」 | 「你还没有访问权限」 |

---

## 14. 单个账号的完整卡点定位（实测，2026-12-05 21:52）

以 `f70pdaz1p8@ymee.eu.cc`（建号 13:13 UTC）为例，逐层结果：

| 层 | 检查项 | 结果 | 判定 |
| --- | --- | --- | --- |
| **L1 注册** | `result_code` | **`created`** | ✅ 注册成功 |
| | `account_id` / `abra_user_id` | `146` / `1554091167777661` | ✅ 账号已存在 |
| | `abra_token` / `frl_token` | 有 / 有 | ✅ 凭据完整 |
| **L2 条款** | `has_accepted_tos` | **`True`**（版本 `HATCH_ROW_v0`） | ✅ 已记账 |
| **L2 穿戴** | `hatch_wearables_linked` | **`True`** | ✅ 已关联 |
| **L3 年龄** | `age_verification.state` | **`NOT_REQUIRED`** | ✅ 不拦 |
| **L4 放行** | `waitlist_status` | **`waitlisted`** | ⛔ **卡在这里** |
| | `has_cleared_acquisition` | `False` | ⛔ 未放行 |
| | `invite_code_entry_available` | `False` | ⛔ 服务端未开放入口 |
| | `has_redeemed_invite_code` | `False` | ⛔ 未兑换 |
| **L5 交付** | `lease_vm` | 「你还没有访问权限」 | ⛔ 因未放行而拒绝 |

**结论：注册链路（L1–L3）全部成功，唯一卡点是 L4「服务端放行」；L5 的失败是 L4 的下游结果。**
