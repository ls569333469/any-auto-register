# 26 激活链路执行结果（TOS / waitlist / name / provision）

日期：2026-12-05。前置：[25 状态审计](25-MUSE-ACCOUNT-STATUS-AUDIT.md)。

---

## 0. 结论摘要

| 项 | 结果 |
| --- | --- |
| 激活链路是否打通 | ✅ **是**，四个接口全部返回成功 |
| `accept_tos` | ✅ `200 {"success": true}` |
| `waitlist/join` | ✅ `200 {"status": "waitlisted", "eligibility_error": null}` |
| `save_account` | ✅ `200`，返回 `saved_account_id`（`pfbid0…`） |
| `dbl_provision` | ✅ `200`，返回 `nonce` + `saved_account_id` |
| `viewer/name` | ⚠️ 正确形状 `{first_name, last_name}` → 新账号返回 `404 accountNotFound` |
| **回读状态** | ⚠️ **不反映**：`has_accepted_tos=false`、`has_provisioned_vm=false` |

**6 个老账号**已被我们手动激活到「TOS 已接受 + waitlisted + hatch 有权限」；
其中 `iku0ydavmuom3@rdevmail.tokenized.name` 进一步变为 **`admitted` + `vm 已 provision`**。

---

## 1. 关键接口形状（实测确定，非猜测）

| 接口 | 正确 payload | 反例 |
| --- | --- | --- |
| `accept_tos` | `{"disclosure_version": "HATCH_ROW_v0", "disclosure_entity": ""}` | `{"version": …}` 不可用 |
| `waitlist/join` | `{}` | — |
| `viewer/name` | `{"first_name": "Kenji", "last_name": "Sato"}` → **204** | `{"name":…}` / `{"assistant_name":…}` / `{"display_name":…}` / `{"name":{"first_name":…}}` 全部 **400 JSON Schema** |
| `save_account` | `{"frl_access_token": …, "aymh_device_id": <start 响应里的 id_for_aymh>}` | 用 device_id 或 machine_id 替代 → **500 saveFailed** |
| `dbl_provision` | 同上 | 同上 |

**`viewer/name` 的 400 报错信息本身暴露了必填字段**：
`required for the JSON field 'first_name'` → 补上后要求 `last_name` → 两字段齐了就是 204。

---

## 2. 代码改动（已合入）

| 文件 | 改动 |
| --- | --- |
| `platforms/muse/app_protocol.py` | 新增 `raw_get(path, params)`：激活阶段用 GET 读状态（与 `raw_post` 同一套 token 头） |
| `platforms/muse/app_registration_engine.py` | ① 持久化建号身份与 aymh：`public["device_identity"]`、`public["id_for_aymh"]`<br>② `_activate` 增加 `last` 参数<br>③ 条款版本缺失时回退 `GET /hatch/tos_status` 取 `disclosure_version`（此前缺失会导致**整条激活被 skip**）<br>④ `viewer/name` 改用 `{first_name, last_name}` |

**测试**：`298 passed`（`-k muse`）。

---

## 3. 老账号「补激活」的限制（已确认）

| 步骤 | 老账号能否补 | 原因 |
| --- | --- | --- |
| accept_tos | ✅ 可以 | 只需 token + 身份头 |
| waitlist/join | ✅ 可以 | 同上 |
| viewer/name | ✅ 可以 | 形状对了就 204 |
| **save_account / dbl_provision** | ❌ 不能 | 需要 **start 响应下发的 `id_for_aymh`**，老账号当时没存；用 device_id / machine_id 替代均 **500 saveFailed** |

**因此：`has_provisioned_vm` 只能对新账号（已持久化 aymh）推进。**

---

## 4. 仍未解决的核心疑点

**接口返回 200，但回读状态不变**：

```
accept_tos        → 200 success:true
随后 /hatch/tos_status → has_accepted_tos = false
save_account/dbl_provision → 200（有 saved_account_id）
随后 /hatch/activation_statuses → has_provisioned_vm = false
viewer/name       → 404 accountNotFound
```

**可能解释（待验证）**：
1. 状态按「注册时那套设备身份」绑定，读取必须完全复刻该身份 —— 已按 `public["device_identity"]` 复刻，仍不生效；
2. `save_account` 把账号迁到 `saved_account_id` 之下，导致原 token 与账号绑定失效（`viewer/name` 的 `accountNotFound` 是强证据）；
3. 服务端存在异步/排队推进，`has_completed_activation` 由内部作业判定，不由这些接口直接置位（旁证：老账号 `Xenia` 在没有走 provision 的情况下变成 `admitted` + `vm=true`）。

---

## 5. 下一步建议

| 序 | 动作 | 目的 |
| --- | --- | --- |
| 1 | 用**站点 Web 端登录**该新账号，看实际页面状态与是否仍要求验证 | 与 App 口径对齐，确认「200 但状态不变」是显示差异还是真未生效 |
| 2 | 用 `save_account` 返回的 `saved_account_id` + `dbl_provision` 的 `nonce` 继续下一步接口 | 判断是否还有后续握手 |
| 3 | 保留 `muse_activate=1` 跑 3–5 单，观察是否有账号自然变为 `admitted` | 验证「异步推进」假说 |
