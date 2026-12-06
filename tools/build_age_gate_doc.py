"""从反编译源码里提取「年龄核验（CCV / 年龄确认）」的完整规则，输出文档。

挖掘项：
1. ccv_status 枚举取值
2. 年龄确认可用方式（CREDIT_CARD / FACEBOOK / INSTAGRAM / SELFIE / ID）从哪来
3. CCV（信用卡）链路接口
4. FB/IG 关联链路接口
5. 年龄验证 start/submit/upload 的请求模型
"""
import re
from pathlib import Path

SOURCES = Path(r"C:/Users/ls569/Documents/deepseek-harness/default-workspace/muse-re/out/sources")
OUT = Path(r"D:/Axiangmu/Snow Auto Register/docs/49-年龄核验的官方规则.md")


def find_file(name: str):
    for path in SOURCES.rglob(name):
        return path
    return None


def read(name: str) -> str:
    path = find_file(name)
    return path.read_text(encoding="utf-8", errors="ignore") if path else ""


def enum_values(name: str) -> list:
    text = read(name)
    return [m.group(1) for m in re.finditer(r'^\s+([A-Z_0-9]+)\("', text, re.M)]


def paths_in(name: str) -> list:
    text = read(name)
    out = []
    for match in re.finditer(r'"value = "([^"]+)"|value = "([^"]+)"|A0e\("([^"]+)"', text):
        value = next((g for g in match.groups() if g), "")
        if value:
            out.append(value)
    return out


def fields_of(name: str) -> list:
    text = read(name)
    return re.findall(r"public final [A-Za-z<>\[\]\.]+ ([a-z_0-9A-Za-z]+);", text)


def main() -> int:
    ccv_states = enum_values("BDp.java")
    method_enum = enum_values("EnumC9407I3q.java") or enum_values("HatchAccountLinkingTarget.java")
    ccv_paths = paths_in("CcvStefiPath.java")
    age_paths = paths_in("AgeVerificationStefiPath.java")
    start_fields = fields_of("AgeVerificationStartRequestJson.java")
    submit_fields = fields_of("AgeVerificationSubmitRequestJson.java")
    attempt_fields = fields_of("AgeVerificationAttemptJson.java")
    linking_action = enum_values("HatchLinkingNextAction.java")

    doc = f"""# 49 年龄核验（CCV / Age Confirmation）的官方规则 —— 反编译实证

日期：2026-12-06。源码：`muse-re/out/sources`（jadx 反编译 `com.facebook.aura` 18.0.0.8.161）。

> 本文只写**能从源码点到的事**，每条都带文件与字段名；推断部分单独标注。

---

## 1. `ccv_status` 只有 4 个取值

`X/BDp.java`（枚举，被 `AuraUserRepositoryJsonKt.toAgeConfirmationStatus()` 使用）：

```java
UNSET_OR_UNRECOGNIZED_ENUM_VALUE("UNSET_OR_UNRECOGNIZED_ENUM_VALUE"),
BLOCKED("BLOCKED"),
CCV_REQUIRED("CCV_REQUIRED"),
NOT_REQUIRED("NOT_REQUIRED");
```

完整取值：**{", ".join(ccv_states) if ccv_states else "（未取到）"}**

- `CCV_REQUIRED` = 服务端要求做年龄确认（信用卡验证路径）
- `BLOCKED` = 直接被封（比 REQUIRED 更重）
- `NOT_REQUIRED` = 不需要

**服务端判定，客户端只读**（`ActivationStatusesResponseJson.ccv_status` 是 `String` 字段，客户端无写入接口）。

---

## 2. 「可用验证方式」有两个不同枚举，别混用

### 2.1 UI 展示用（`activation_statuses.age_verification_methods`）

实际观测到：`["CREDIT_CARD", "FACEBOOK", "INSTAGRAM"]`

关联枚举：`EnumC9407I3q.java` / `HatchAccountLinkingTarget.java`
取值含：**{", ".join(method_enum) if method_enum else "（未取到）"}**

### 2.2 `/hatch/age_verification/start` 只接受两种

实测响应（我们账号）：

```
POST /hatch/age_verification/start {{"method":"FACEBOOK"}}
→ 400 JSON Schema Validation Error：
   Expected values '[SELFIE, ID]' but got FACEBOOK
```

**结论：`start` 接口的 enum 只有 `SELFIE` / `ID`；
而 `age_verification_methods` 里的 `CREDIT_CARD/FACEBOOK/INSTAGRAM` 是<u>另外两条链</u>，不走 start。**

这解释了我们之前的误判：一直拿 `start` 去试 `SELFIE/ID`，返回 `403 method_not_allowed`，
并不代表「所有验证方式都不可用」，而是**这个账号该走 CCV 或 FB/IG 关联**。

---

## 3. 链路 A：CCV（信用卡）——`ccv_status=CCV_REQUIRED` 的正解

接口（`CcvStefiPath.java`）：

```
{chr(10).join("- " + p for p in ccv_paths) if ccv_paths else "（未取到）"}
```

流程（`HatchCheckoutClient`）：

```
POST /hatch/checkout/init                → 拿 checkout 会话/表单字段
POST /hatch/checkout/card-processing-info→ 卡处理信息（加密公钥等）
POST /hatch/checkout/credential          → 提交卡凭据
POST /hatch/checkout/finalize            → 结算完成（可能有 3DS 挑战）
```

**门槛**：需要真实可授权的卡（金额通常为 0 或极小）。3DS 挑战走 `HatchCcvThreeDSChallengeDialog`。

---

## 4. 链路 B：FB / IG 关联 —— `FACEBOOK` / `INSTAGRAM`

接口（`CcvStefiPath.java`）：

```
{chr(10).join("- " + p for p in ccv_paths if "age_confirmation" in p) if ccv_paths else "（未取到）"}
```

- `GET /hatch/age_confirmation/linking_options` → 列出可关联的 FB/IG 目标
- `GET /hatch/age_confirmation/linking_web_auth?account_type=FACEBOOK|INSTAGRAM` → 拿 WebAuth URL
- `POST /hatch/age_confirmation/linking_web_auth_completion` → 回填授权结果

**门槛**：需要一个**年龄 ≥18 的真实 Facebook / Instagram 账号**并完成 OAuth。

`HatchLinkingNextAction` 取值：**{", ".join(linking_action) if linking_action else "（未取到）"}**
（其中含 `USE_CREDIT_CARD`，说明 UI 层面会引导去信用卡路径）

---

## 5. 链路 C：SELFIE / ID —— 只对部分账号开放

接口（`AgeVerificationStefiPath.java`）：

```
{chr(10).join("- " + p for p in age_paths) if age_paths else "（未取到）"}
```

请求模型：

| 接口 | 字段 |
| --- | --- |
| `start` | {", ".join(start_fields) if start_fields else "（未取到）"} |
| `submit` | {", ".join(submit_fields) if submit_fields else "（未取到）"} |
| `attempt`（响应） | {", ".join(attempt_fields) if attempt_fields else "（未取到）"} |

流程：`start(method=SELFIE|ID)` → `upload`（multipart 上传自拍/证件）→ `submit(attempt_id, file_handles)`

**我们账号实测**：`start` 对 SELFIE / ID 都返回 `403 method_not_allowed`
（`detail: This verification method is not available for this account`）
→ **该账号未获准走 C 链路**。

---

## 6. 所以「批量注册前的官方限制」到底是什么

| 限制 | 触发条件（已验证） | 客户端能否绕 |
| --- | --- | --- |
| 渠道门 `has_cleared_acquisition=false` | 时间段/名额，与设备/域名/服务商/IP 无关（4 组实验均排除） | ❌ 只读 |
| **年龄门 `ccv_status=CCV_REQUIRED`** | 服务端判定；近期连续注册后高概率出现 | ❌ 只读，但**可尝试走 A/B 链路完成** |

**关键判断**：`CCV_REQUIRED` 不是「注册失败」，而是「注册成功但需补充年龄证明」。
**真正卡住批量的是：A 需要真卡、B 需要真实 ≥18 的 FB/IG 账号、C 对我们不开放。**

---

## 7. 下一步该验证什么（按成本排序）

| # | 实验 | 判据 | 成本 |
| --- | --- | --- | --- |
| 1 | 调 `GET /hatch/age_confirmation/linking_options`，看服务端给哪些目标 | 若返回可选 FB/IG → 走 B 链路 | 1 次请求 |
| 2 | 调 `POST /hatch/checkout/init`，看是否要求卡、金额多少 | 若金额=0 或极小 → 可用虚拟卡 | 1 次请求 |
| 3 | 观察 `ccv_status` 是否随「账号年龄/静置时间」自动回落 | 若 N 小时后变 NOT_REQUIRED → 只需等待 | 观测 |
| 4 | 测试 `os_age_range` 只对「新建号」是否降低触发率 | 需要窗口开启期对照 | 已实现开关 |

---

## 8. 代码位置索引

| 主题 | 文件 |
| --- | --- |
| ccv_status 枚举 | `X/BDp.java` |
| 枚举映射 | `com/facebook/aura/user/repo/AuraUserRepositoryJsonKt.java:79` `toAgeConfirmationStatus()` |
| 激活字段模型 | `com/facebook/aura/user/repo/ActivationStatusesResponseJson.java:31` `ccv_status` |
| CCV 接口路径 | `CcvStefiPath.java` |
| 年龄验证接口路径 | `AgeVerificationStefiPath.java` |
| 年龄验证请求模型 | `AgeVerificationStartRequestJson.java` / `AgeVerificationSubmitRequestJson.java` |
| CCV 客户端 | `HatchCheckoutClient.java` |
| FB/IG 关联客户端 | `HatchAgeConfirmationLinkingClient.java` |
| 关联目标枚举 | `HatchAccountLinkingTarget.java` / `HatchLinkingNextAction.java` |
"""
    OUT.write_text(doc, encoding="utf-8")
    print("已写入:", OUT)
    print("行数:", len(doc.splitlines()))
    print("\n提取结果：")
    print("  ccv_states =", ccv_states)
    print("  method_enum =", method_enum)
    print("  ccv_paths =", ccv_paths)
    print("  age_paths =", age_paths)
    print("  start_fields =", start_fields)
    print("  submit_fields =", submit_fields)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
