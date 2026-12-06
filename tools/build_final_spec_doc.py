"""生成最终系统文档 docs/51：字段权威清单 + 配置值 + 怎么填。

数据来源全部为反编译源码（serializer 的 A01 必填标记）+ 我们代码的实际默认值。
"""
import json
import re
import sys
from pathlib import Path

PROJECT = Path(r"D:/Axiangmu/Snow Auto Register")
sys.path.insert(0, str(PROJECT))

OUT = PROJECT / "docs" / "51-Muse协议字段与配置权威手册.md"
FIELDS = json.loads((PROJECT / "outputs/request_fields.json").read_text(encoding="utf-8"))

from platforms.muse.batch import DEFAULT_PARAMS  # noqa: E402


def required_of(endpoint: str) -> list:
    data = FIELDS.get(endpoint) or {}
    return [f.split(".")[-1] for f in (data.get("required") or [])]


def optional_of(endpoint: str) -> list:
    data = FIELDS.get(endpoint) or {}
    return [f.split(".")[-1] for f in (data.get("optional") or [])]


def main() -> int:
    doc = f"""# 51 Muse 协议字段与配置权威手册（最终版）

日期：2026-12-06。**本文是唯一权威速查**，字段必填性全部来自反编译源码
（`kotlinx.serialization` 生成的 `A01("<字段>", <optional>)`：`false` = 必填）。

源码位置：`muse-re/out/sources`（jadx 反编译 `com.facebook.aura` 18.0.0.8.161）。

---

## 一、必填字段总表（缺一个就会显著提高被判异常的概率）

| 接口 | **必填字段** | 我们的实现 |
| --- | --- | --- |
| `/hatch/auth/start` | （无 serializer，字段见下表说明） | ✅ |
| `/hatch/auth/send_otp` | **`contact_point`、`region`** | ✅ 已修（此前 region 缺失） |
| `/hatch/auth/confirm_otp` | **`auth_state`、`otp_code`** | ✅ |
| `/hatch/auth/register_completion` | **`completion_handle`、`contact_point`、`region`、`date_of_birth`** | ✅ 已修（此前 region 缺失） |
| `/hatch/lease_vm` | **`hatchling_vm_type`、`notary_token`** | ✅ 已修（此前 notary_token 缺失） |
| `/hatch/vm_lease_attestation/challenge` | **`lease_operation`、`lease_request_id`、`request_id`** | ✅ |
| `/hatch/age_verification/start` | **`method`** | ✅（但服务端不开放给我们） |
| `/hatch/age_verification/submit` | **`attempt_id`、`file_handles`** | 未使用 |
| `/hatch/checkout/init` | **`session_id`、`product_id`、`receiver_id`、`otc_session_id`、`otc_type`** | 已构造，服务端仍拒（缺会话） |

### 1.1 本次修复的两处「必填字段缺失」

| 字段 | 所属接口 | 之前 | 现在 |
| --- | --- | --- | --- |
| **`region`** | `send_otp` + `register_completion` | 默认不发（`muse_send_region=0`） | **默认必发**（`=1`），缺值时按 UA 的 `FBLC` 兜底 |
| **`notary_token`** | `lease_vm` | 只发 `hatchling_vm_type` | 发 `notary_token: true` + `device_id` |

---

## 二、各接口完整字段清单

### 2.1 `/hatch/auth/send_otp`

**必填**：{", ".join(required_of("/hatch/auth/send_otp"))}

**可选**：{", ".join(optional_of("/hatch/auth/send_otp"))}

| 字段 | 应填什么 | 我们的值 |
| --- | --- | --- |
| `contact_point` | 邮箱 | 邮箱池生成 |
| **`region`** | **ISO-2 国家码，必须与出口/语言一致** | 出口探测国家（当前 `JP`） |
| `auth_state` | 服务端上一步下发（首轮没有） | 不发（首轮） |
| `registration_source` | 仅 `zari`/`sign_in_with_google`/`passkey` | 不发 |
| 三个 `supports_*` | 能力位，建议 `true` | `true` |
| `supported_landing_presentations` | `["neutral"]` | `["neutral"]` |

### 2.2 `/hatch/auth/confirm_otp`

**必填**：{", ".join(required_of("/hatch/auth/confirm_otp"))}

**可选**：{", ".join(optional_of("/hatch/auth/confirm_otp"))}

| 字段 | 应填什么 |
| --- | --- |
| `auth_state` | `send_otp` 响应里的 `auth_state` 原样回传 |
| `otp_code` | 邮箱收到的 6 位码 |

### 2.3 `/hatch/auth/register_completion`

**必填**：{", ".join(required_of("/hatch/auth/register_completion"))}

**可选**：{", ".join(optional_of("/hatch/auth/register_completion"))}

| 字段 | 应填什么 | 我们的值 |
| --- | --- | --- |
| `completion_handle` | `confirm_otp` 响应里的 handle | ✅ |
| `contact_point` | 邮箱 | ✅ |
| **`region`** | 同 `send_otp`，保持一致 | ✅ 已修 |
| `date_of_birth` | `YYYY-MM-DD`，必须 ≥18 岁 | 1988–1999 随机生日 |
| `first_name` / `last_name` | 服务端要就填 | 随机英文名 |
| `password` | 仅当服务端要求（`password_login_available=true`） | 不发 |
| `attestation` | 服务端下发 `attestation_request` 时必带 | 本地生成 |
| `os_age_range` | 有 `os_age_collection` 时才需要 | 已按 APK 结构上送 |

**`os_age_range` 的正确格式**（`OsAgeRangeJson` 六字段，按 serializer 顺序）：

```json
{{"source":"os","age_range_type":"VERIFIED","age_lower":35,"age_upper":44,"significant_change_status":"approved"}}
```

`age_range_type` 合法值：`VERIFIED` / `SUPERVISED` / `UNKNOWN` / `UNSPECIFIED` / `TIER_A`~`TIER_D`

### 2.4 `/hatch/lease_vm`

**必填**：{", ".join(required_of("/hatch/lease_vm"))}

**可选**：{", ".join(optional_of("/hatch/lease_vm"))}

| 字段 | 应填什么 |
| --- | --- |
| `hatchling_vm_type` | `0`（普通 VM）；`2` 会返回「你还没有访问权限」 |
| **`notary_token`** | **`true`（APK 恒为 true）** |
| `device_id` | 设备 UUID（大写） |
| `attestation_request_id` / `attestation` | 服务端要求证明时才带 |

---

## 三、配置项权威值（`platforms/muse/batch.py: DEFAULT_PARAMS`）

### 3.1 必开（影响能否走通）

| 配置 | 值 | 说明 |
| --- | --- | --- |
| `transport` | **`tigon`** | App 同栈发出；`native` 需服务端代理，已弃用 |
| `attest_mode` | **`local`** | 本地生成证明（无需外部服务） |
| `activate` | **`True`** | 建完号继续跑激活链（accept_tos→waitlist→wearables→lease_vm） |
| `auto_terms` | **`True`** | 自动接受条款 |
| `auto_profile` | **`True`** | 自动生成姓名/生日 |
| **`muse_send_region`** | **`1`** | **本次修复：region 是必填字段，必须发** |
| `otp_mode` | `auto` | 自动从邮箱池取码 |
| `require_open_window` | **`True`** | 窗口未开不投，保护配额 |

### 3.2 节奏（决定产能）

| 配置 | 建议值 | 依据 |
| --- | --- | --- |
| `count` | 按配额（当前单池 4–7/小时） | 见 `docs/50` |
| `concurrency` | **`1`** | 协议首版只支持 1 |
| `interval_seconds` | **`≥60`** | 别把窗口一次打空 |
| `stop_on_age_gate` | **`True`** | 命中年龄门立即停，省账号 |
| `retry_times` | **`0`** | 重试会加深风控标记 |
| `birth_year_min/max` | `1988` / `1999` | 年龄 26–37，与 `os_age_range` 自洽 |

### 3.3 其余默认值

| 配置 | 当前值 |
| --- | --- |
| `timeout_seconds` | 600 |
| `start_delay_seconds` | 0 |
| `max_failures` | 10 |
| `cooldown_after_gate_seconds` | 600 |
| `set_assistant_name` | True |
| `attest_provider_url` | 由 `module_base_url()` 决定（默认 `http://127.0.0.1:18081`） |

---

## 四、多设备与多实例配置

| 项 | 说明 |
| --- | --- |
| 模块地址 | `platforms/muse/module_endpoint.py` → `module_base_url()` |
| 切换方式 | 环境变量 `MUSE_MODULE_URL`，或全局配置 `muse_module_url` |
| adb 转发 | 每台设备 `adb -s <serial> forward tcp:<port> tcp:18081` |
| 当前设备 | mumu1 → `18081`；mumu1-2 → `18082` |
| 设备身份 | 独立需更换 `device_id`/`machine`/`fdid`（重装补丁包即可，`android_id` 会随克隆共享） |

---

## 五、服务端字段的含义速查（`activation_statuses`）

| 字段 | 含义 | 谁控制 |
| --- | --- | --- |
| `has_cleared_acquisition` | 渠道获取是否清关（渠道门） | 服务端（时间/配额） |
| `waitlist_status` | `waitlisted` / `admitted` | 服务端 |
| **`ccv_status`** | `NOT_REQUIRED` / **`CCV_REQUIRED`** / `BLOCKED` | 服务端（**滚动配额惩罚**） |
| `age_verification_methods` | 可用验证方式（`CREDIT_CARD`/`FACEBOOK`/`INSTAGRAM`） | 服务端 |
| `has_provisioned_vm` | VM 是否已交付 | 租约成功后为 true |
| `invite_code_entry_available` | 邀请码入口是否开放 | 服务端 |
| `is_in_geoblocked_region` | 是否地区封锁 | 服务端 |

---

## 六、年龄门的官方解法（`docs/49` 摘要）

| 链路 | 状态 | 门槛 |
| --- | --- | --- |
| B：关联 FB/IG | **服务端开放**（`linkable_account_types: ["instagram","facebook"]`） | 一个 ≥18 真实社交账号 |
| A：信用卡 CCV | 参数已全部挖出（product=`766358168544755`、receiver=`352501280694489`、`verification_purpose` 只接受 **`ufac_card_check`**） | 真实卡 $1.00 + 服务端会话 |
| C：自拍/证件 | `403 method_not_allowed`（对我们不开放） | 真人脸/证件 |

---

## 七、改动清单（本轮）

| 文件 | 改动 |
| --- | --- |
| `platforms/muse/batch.py` | `muse_send_region` 默认 `0 → 1`（region 必发） |
| `platforms/muse/app_registration_engine.py` | `send_region` 默认 `True` |
| `platforms/muse/app_protocol.py` | region 必发 + `FBLC` 兜底；`register_completion` 同样必发 |
| `platforms/muse/advance.py` | 租约补 `notary_token`/`device_id`；未放行不发租约；30 分钟冷却 |
| `platforms/muse/module_endpoint.py` | 新增：多设备模块地址可配置 |
| `core/base_mailbox.py` | 新增 `MailTdMailbox`；域名随机化；轮询节流 |
| `api/mailtd.py` | mail.td 建箱/收信/取码接口 |
| `api/tasks.py` | 手动注册与批量默认值统一 |

---

## 八、一句话总结

> **协议层所有必填字段现在都已对齐 APK：`region`（2 处）、`notary_token`、`os_age_range` 全部按要求发送。
> 剩下唯一不可控的是服务端「滚动配额」与「年龄门」，那是账号侧判定，不在客户端请求里。**
"""
    OUT.write_text(doc, encoding="utf-8")
    print("已写入:", OUT, "行数:", len(doc.splitlines()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
