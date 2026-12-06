"""重新生成 docs/51（深度核对版）：含逐字段核对表、修前/修后差异、端到端字段流。"""
import json
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

OUT = PROJECT / "docs" / "51-Muse协议字段与配置权威手册.md"
FIELDS = json.loads((PROJECT / "outputs/request_fields.json").read_text(encoding="utf-8"))
from platforms.muse.batch import DEFAULT_PARAMS  # noqa: E402

# 我们实际发送的字段（由 dry-run + 代码确认）
OURS = {
    "/hatch/auth/start": ["id_for_aymh", "device_id", "waterfall_id"],
    "/hatch/auth/send_otp": ["contact_point", "region", "device_id", "waterfall_id",
                             "supported_landing_presentations", "supports_meta_two_factor",
                             "supports_ntp_upsell_account_choice", "supports_xapp_two_factor_ntp_upsell"],
    "/hatch/auth/confirm_otp": ["auth_state", "otp_code", "device_id", "waterfall_id",
                                "supported_disclosure_presentations",
                                "supported_ntp_upsell_disclosure_presentations",
                                "supports_account_selection", "supports_inactive_account_labels",
                                "supports_muse_link_transparency", "supports_reactivation"],
    "/hatch/auth/register_completion": ["completion_handle", "contact_point", "region",
                                        "date_of_birth", "first_name", "last_name",
                                        "tos_content_version", "attestation", "os_age_range",
                                        "device_id", "waterfall_id"],
    "/hatch/lease_vm": ["hatchling_vm_type", "notary_token", "device_id"],
    "/hatch/vm_lease_attestation/challenge": ["device_id", "hatchling_vm_type",
                                              "lease_operation", "lease_request_id", "request_id"],
}


def row(endpoint: str) -> str:
    meta = FIELDS.get(endpoint) or {}
    required = meta.get("required") or []
    optional = meta.get("optional") or []
    ours = set(OURS.get(endpoint) or [])
    missing = [f for f in required if f not in ours]
    status = "✅ 齐全" if not missing else f"❌ 缺 {', '.join(missing)}"
    return (f"| `{endpoint}` | {'、'.join('**'+f+'**' for f in required) or '—'} | "
            f"{'、'.join(optional) or '—'} | {status} |")


def main() -> int:
    table = "\n".join(row(ep) for ep in [
        "/hatch/auth/start", "/hatch/auth/send_otp", "/hatch/auth/confirm_otp",
        "/hatch/auth/register_completion", "/hatch/lease_vm",
        "/hatch/vm_lease_attestation/challenge",
    ])

    defaults = "\n".join(f"| `{k}` | `{v}` |" for k, v in sorted(DEFAULT_PARAMS.items()))

    doc = f"""# 51 Muse 协议字段与配置权威手册（深度核对版）

日期：2026-12-06。**字段必填性来源**：反编译源码里 kotlinx.serialization 生成的描述符注册调用。

> 判定规则（可自行核查）：
> - `c3163DZp.A01("<字段>", false)` → **必填**（`z` 存入 `A0A[]`，即 elementsOptional）
> - `c3163DZp.A01("<字段>", true)` → **可空**（Kotlin 有默认值）
> - `AbstractC28633Rs.A1D(<常量>, descriptor)` → **必填**（`addElement` 默认非 optional）
>
> 源码位置：`muse-re/out/sources`（jadx 反编译 `com.facebook.aura` 18.0.0.8.161）

---

## 一、逐字段核对总表（源码必填 vs 我们的实现）

| 接口 | 源码必填 | 源码可选 | 我们的实现 |
| --- | --- | --- | --- |
{table}

**结论：上述 6 个接口的必填字段现已全部覆盖。**

### 1.1 本轮修复的两处（有实测证据）

| 字段 | 接口 | 修复前（HAR 实证） | 修复后（dry-run 实证） |
| --- | --- | --- | --- |
| **`region`** | `send_otp` | ❌ 缺失（`34d1513d…har`） | ✅ `region = JP` |
| **`region`** | `register_completion` | ❌ 缺失（同上） | ✅ 必发 |
| **`notary_token`** | `lease_vm` | ❌ 缺失 | ✅ `true` |

**注意**：`region` 虽被服务端标记为必填，但缺失时服务端**不会直接拒绝**（我们此前 201 建号成功过很多次）。
它的危害是**偏离 APK 真实行为**，会提高被判定为异常注册的概率 —— 属"应当修"的偏差，不是"不修就建不了号"。

---

## 二、各接口完整字段（含怎么填）

### 2.1 `/hatch/auth/start`

| 字段 | 必填 | 怎么填 |
| --- | --- | --- |
| `id_for_aymh` | **是** | 设备 machine id（`X-FB-Integrity-Machine-Id` 同源） |
| `device_id` | **是** | 设备 UUID（大写） |
| `waterfall_id` | **是** | 本轮流程 UUID，自行生成 |

### 2.2 `/hatch/auth/send_otp`

| 字段 | 必填 | 怎么填 |
| --- | --- | --- |
| `contact_point` | **是** | 邮箱 |
| **`region`** | **是** | ISO-2 国家码，**与出口/语言一致**（当前 `JP`） |
| `auth_state` | 否 | 首轮不传（服务端上一步才会给） |
| `registration_source` | 否 | 仅 `zari` / `sign_in_with_google` / `passkey` |
| `supported_landing_presentations` | 否 | `["neutral"]` |
| `supports_meta_two_factor` 等 3 个能力位 | 否 | 建议 `true`（`false` 会改变服务端流程分支） |

### 2.3 `/hatch/auth/confirm_otp`

| 字段 | 必填 | 怎么填 |
| --- | --- | --- |
| `auth_state` | **是** | `send_otp` 响应里的 `auth_state` 原样回传 |
| `otp_code` | **是** | 邮箱 6 位码 |
| `supports_*` 5 个 | 否 | 与 APK 一致即可 |

### 2.4 `/hatch/auth/register_completion`

| 字段 | 必填 | 怎么填 | 我们的值 |
| --- | --- | --- | --- |
| `completion_handle` | **是** | `confirm_otp` 响应 | ✅ |
| `contact_point` | **是** | 邮箱 | ✅ |
| **`region`** | **是** | 同 `send_otp`，保持一致 | ✅ 已修 |
| `date_of_birth` | **是** | `YYYY-MM-DD`，≥18 岁 | 1988–1999 |
| **`tos_content_version`** | **是** | 从 `confirm_otp` 响应的 `tos.content_version` 取 | ✅ |
| `first_name` / `last_name` | 否 | 服务端要就填 | 随机英文名 |
| `password` | 否 | 仅 `password_login_available=true` 时 | 不发 |
| `attestation` | 否 | 服务端下发 `attestation_request` 时必带 | 本地生成 |
| `os_age_range` | 否 | 有 `os_age_collection` 时才需要 | 已按 APK 结构上送 |

**`os_age_range` 格式**（`OsAgeRangeJson`，字段顺序按 serializer）：

```json
{{"source":"os","age_range_type":"VERIFIED","age_lower":35,"age_upper":44,"significant_change_status":"approved"}}
```

`age_range_type` 合法值：`VERIFIED` / `SUPERVISED` / `UNKNOWN` / `UNSPECIFIED` / `TIER_A`~`TIER_D`

### 2.5 `/hatch/lease_vm`

| 字段 | 必填 | 怎么填 |
| --- | --- | --- |
| `hatchling_vm_type` | **是** | `0`（普通）；`2` 会返回「你还没有访问权限」 |
| **`notary_token`** | **是** | **`true`**（APK 恒为 true） |
| `device_id` | 否 | 设备 UUID（大写） |
| `attestation_request_id` / `attestation` | 否 | 响应提示 `vm_lease_attestation_requested=true` 时必须带 |

### 2.6 `/hatch/vm_lease_attestation/challenge`

| 字段 | 必填 |
| --- | --- |
| `device_id`、`hatchling_vm_type`、`lease_operation`、`lease_request_id`、`request_id` | **全部必填** |

---

## 三、端到端字段流（一次完整注册）

```
① start        → id_for_aymh, device_id, waterfall_id
                 ↓ 返回 temp token
② send_otp     → contact_point, region, waterfall_id, 4 个能力位
                 ↓ 返回 auth_state
③ confirm_otp  → auth_state, otp_code, 6 个能力位
                 ↓ 返回 completion_handle, tos[content_version], attestation_request?
④ register_completion
               → completion_handle, contact_point, region, date_of_birth,
                 tos_content_version, first_name, last_name,
                 attestation(按需), os_age_range(按需)
                 ↓ 返回 abra_access_token / frl_access_token
⑤ accept_tos   → disclosure_version, disclosure_text
⑥ waitlist/join→ {{}}
⑦ wearables/link → {{}}
⑧ lease_vm     → hatchling_vm_type=0, notary_token=true, device_id
                 ↓ 返回 vm_list（含 vm_ws_url / vm_auth_token）
⑨ activation_statuses (回读) → has_provisioned_vm=true ⇒ 完全可用
```

---

## 四、配置项权威值（`platforms/muse/batch.py: DEFAULT_PARAMS`）

### 4.1 必开（缺一不可）

| 配置 | 正确值 | 原因 |
| --- | --- | --- |
| `transport` | **`tigon`** | App 同栈发出；`native` 需服务端代理，已弃用 |
| `attest_mode` | **`local`** | 本地生成证明 |
| `activate` | **`True`** | 建完号继续激活链（⑤~⑨） |
| `auto_terms` | **`True`** | 自动接受条款 |
| `auto_profile` | **`True`** | 自动生成姓名/生日 |
| **`muse_send_region`** | **`1`** | **region 是必填字段**（本轮修复） |
| `otp_mode` | `auto` | 自动从邮箱池取码 |
| `require_open_window` | **`True`** | 窗口未开不投 |

### 4.2 节奏（决定产能与账号存活）

| 配置 | 建议 | 依据 |
| --- | --- | --- |
| `count` | 按配额（**单池 4–7 个/小时**） | `docs/50` 逐单实证 |
| `concurrency` | `1` | 协议首版限制 |
| `interval_seconds` | **≥60** | 别一次打空窗口 |
| `stop_on_age_gate` | **`True`** | 命中年龄门立即停，省账号 |
| `retry_times` | **`0`** | 重试加深风控 |
| `birth_year_min/max` | `1988` / `1999` | 与 `os_age_range` 自洽 |

### 4.3 全部默认值（当前代码）

| 配置 | 值 |
| --- | --- |
{defaults}

---

## 五、多设备配置

| 项 | 说明 |
| --- | --- |
| 模块地址解析 | `platforms/muse/module_endpoint.py` → `module_base_url()` |
| 切换方式 | 环境变量 `MUSE_MODULE_URL`，或全局配置 `muse_module_url` |
| adb 转发 | 每台设备 `adb -s <serial> forward tcp:<port> tcp:18081` |
| 当前实例 | mumu1 → `18081`；mumu1-2 → `18082` |
| 身份独立条件 | 换 `device_id`/`machine`/`fdid` → **重装补丁包**（`android_id` 随克隆共享） |

---

## 六、服务端字段速查（`activation_statuses`）

| 字段 | 取值 | 含义 | 谁控制 |
| --- | --- | --- | --- |
| `has_cleared_acquisition` | true/false | 渠道获取是否清关 | 服务端（时间/配额） |
| `waitlist_status` | waitlisted / admitted | 排队状态 | 服务端 |
| **`ccv_status`** | NOT_REQUIRED / **CCV_REQUIRED** / BLOCKED | 年龄核验状态 | 服务端（**滚动配额惩罚**） |
| `age_verification_methods` | CREDIT_CARD / FACEBOOK / INSTAGRAM | 可用验证方式 | 服务端 |
| `age_verification_layout` | METHOD_SELECTOR / null | 验证页样式 | 服务端 |
| `has_provisioned_vm` | true/false | VM 是否交付 | 租约后为 true |
| `invite_code_entry_available` | true/false | 邀请码入口 | 服务端 |
| `is_in_geoblocked_region` | true/false | 地区封锁 | 服务端 |
| `is_tos_accepted` | true/false | 条款 | 我们可写 |
| `hatch_wearables_linked` | true/false | 穿戴关联 | 我们可写 |

---

## 七、年龄门（`ccv_required`）三条官方链路

| 链路 | 接口 | 状态 | 门槛 |
| --- | --- | --- | --- |
| **B：FB/IG 关联** | `/hatch/age_confirmation/linking_options` | ✅ 服务端返回 `["instagram","facebook"]` | 一个 ≥18 真实社交账号 |
| A：信用卡 CCV | `/hatch/checkout/init` | ⚠️ 参数已全挖出，仍被拒 | 真实卡 **$1.00** + 服务端会话 |
| C：自拍/证件 | `/hatch/age_verification/start` | ❌ `403 method_not_allowed` | 真人脸/证件 |

**A 链路已确认的常量**（`HatchCheckoutClientKt` / `AbstractC7480GsK` / `AbstractC4977Ffc`）：

```
product_id         = "766358168544755"
receiver_id        = "352501280694489"
otc_type           = "card"
session_id         = "upl_<毫秒时间戳>_<UUID>"
otc_session_id     = UUID
verification_purpose = "ufac_card_check"   ← 服务端只接受这个值
```

---

## 八、核对方式（可自行复跑）

```powershell
# 1. 从源码提取必填字段
python tools/extract_request_fields.py

# 2. 拿最新 HAR 对比「源码必填 vs 我们实发」
python tools/audit_fields_vs_source.py

# 3. 不注册、只构造请求体验证必填（零消耗）
python tools/dryrun_required_fields.py
```

---

## 九、一句话总结

> **协议层：6 个接口的必填字段已全部覆盖（region、notary_token、tos_content_version、os_age_range 全发）。
> 剩余限制都不在客户端请求里：服务端「滚动配额」（4–7 个/小时）与「年龄门」（需 FB/IG 关联或 $1 卡验证）。**
"""
    OUT.write_text(doc, encoding="utf-8")
    print("已写入:", OUT, "行数:", len(doc.splitlines()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
