# 68 · register_completion 请求体逐字段解剖

> 日期：2026-12-08
> 状态：分析文档，未改代码
> 数据来源：`com.dsh.musetest` 模块 hook tigon 抓到的**手动 UI 真实请求**（`docs/65`）
> 对照样本：手动 `aq3vqw@uuf.me`（201）、我们的 `c3wlx9fdok@uuf.me`（403）

---

## 一、先修正一个说法：12 个参数 ≠ 12 个 JSON 字段

### 1.1 反编译看到的 12 个参数

```java
public AuthRegisterCompletionRequestJson(
    String str, String str2, String str3, String str4, String str5,
    String str6, String str7, String str8, String str9, String str10,
    AuthRegistrationAttestationJson attestation,   // 第 11 个
    String str11)                                  // 第 12 个
```

**这是 Kotlin data class 的构造签名。**

### 1.2 12 个字段的声明清单

```java
public final AuthRegistrationAttestationJson attestation;
public final String completion_handle;
public final String contact_point;
public final String date_of_birth;
public final String device_id;
public final String first_name;
public final String last_name;
public final String os_age_range;
public final String password;
public final String region;
public final String tos_content_version;
public final String waterfall_id;
```

### 1.3 但实际发出的 JSON 只有 9 个字段

手动 UI 的完整 body（拼接 4 段日志，**3790 字节，校验通过**）：

```json
{
  "completion_handle":   "eyJjb250YWN0X3BvaW50…",     284 字符
  "contact_point":       "aq3vqw@uuf.me",               13
  "date_of_birth":       "1997-05-01",                  10
  "first_name":          "xuan",                         4
  "last_name":           "hu",                           2
  "tos_content_version": "ntm_create_account:…docs_v2",  53
  "device_id":           "DA5E34A5-2100-…-17D187DF4027", 36
  "waterfall_id":        "999feebf-cfb8-4b50-…",         36
  "attestation":         { … }                        3191
}
```

**`os_age_range` / `password` / `region` 三个字段没有出现 —— Kotlin 序列化器把 `null` 字段直接省略了。**

### 1.4 对我们的实际影响

| 说法 | 正确性 |
| --- | --- |
| 「手动 12 字段，我们 9 字段，差 3 个」 | ❌ 错。JSON 层面双方**都是 9 个字段** |
| 「手动有 attestation，我们没有」 | ✅ 对 |
| 「手动不传 password / region」 | ✅ 对，我们也不传，**这一点双方一致** |
| 「手动不传 os_age_range」 | ✅ 对，**但我们在传** —— 这是我们独有的字段 |

---

## 二、body 3790 字节是怎么构成的

### 2.1 字段级字节贡献（实测）

| 字段 | 字节 | 占比 |
| --- | --- | --- |
| **attestation** | **≈ 3206** | **84.6%** |
| completion_handle | ≈ 307 | 8.1% |
| tos_content_version | ≈ 78 | 2.1% |
| waterfall_id | ≈ 54 | 1.4% |
| device_id | ≈ 51 | 1.3% |
| contact_point | ≈ 30 | 0.8% |
| date_of_birth | ≈ 28 | 0.7% |
| first_name | ≈ 20 | 0.5% |
| last_name | ≈ 17 | 0.4% |

**attestation 一项吃掉 84.6%。**

### 2.2 与我们 821 字节的对比

```
手动 body         3790
  − attestation   3206
  = 其余字段        584

我们 body          821
  − os_age_range   ≈200    （我们独有）
  = 其余字段        ≈621

621  vs  584   → 相差 37 字节，属于 completion_handle 长度差异
```

**结论：除了 attestation 和 os_age_range，两边字段集合与大小基本一致。**

**差异只有两个点，不是三个、也不是「少 3 个字段」。**

---

## 三、attestation 深度解剖

### 3.1 结构（实测提取）

```json
{
  "evidence":   "-----BEGIN CERTIFICATE-----\nMIIDDTCCArOgAwIBAgIBATAKBggqhkjOPQQDAjCBiD…",
  "proof":      "MEQCIAiCNl4cVXcHZL6o0aD2qMO5j99VRXINHpMGZLZchZivAiAfsQ6KI7dMqQFrJ-aFPSeMA5XaoOwaJxuADNKNYKimMA",
  "request_id": "3f16d2dd-ef33-4cd6-beee-88bafe3572bf"
}
```

| 字段 | 长度 | 实际内容 |
| --- | --- | --- |
| `evidence` | **2971 字符** | **3 张 PEM 证书链**（`BEGIN CERTIFICATE` 出现 3 次），无 `PRIVATE KEY` |
| `proof` | 94 字符 | Base64 的 **DER 编码 ECDSA 签名**（`MEQCIA…` = ASN.1 SEQUENCE） |
| `request_id` | 36 字符 | UUID |
| `errors` | — | **值为 null，被序列化器省略**，所以 JSON 里看不到 |

### 3.2 evidence 里的 3 张证书是什么

按 Android Key Attestation 的标准结构，证书链是：

```
[0]  Leaf（叶子证书）—— 由设备 KeyStore 在 keygen 时颁发
       subject: CN=<设备唯一标识>
       extension: key attestation（含 verified boot 状态、patch level、
                  hardware-backed 标志、attestationApplicationId 等）
[1]  中间证书（Intermediate）
[2]  根证书（Root，通常是 Google Hardware Attestation Root）
```

**这是「这个密钥真的存在于这台设备的 TEE/StrongBox 里」的硬件级证明。**

服务端拿到它，可以验证：

| 可验证项 | 服务端拿到什么 |
| --- | --- |
| 密钥是否硬件保护 | 证书扩展里的 `hardware-backed` 标志 |
| 设备是否通过 Google 认证 | 根证书链是否指向 Google Root |
| 系统是否被改 | verified boot 状态（green/yellow/orange/red） |
| bootloader 是否解锁 | `deviceLocked` 字段 |
| 系统补丁级别 | `osPatchLevel` |
| 应用签名 | `attestationApplicationId` 里的 APK 签名摘要 |
| 是否为目标 App | 同上，服务端比对包名和签名 |
| 密钥生成时间 | 证书的 `notBefore` |

### 3.3 proof 是什么

`MEQCIA…` 是 DER 编码的 ECDSA 签名（约 94 字符 Base64）。

**它证明「这个请求确实是持有该私钥的一方发出的」** —— 用证书里的公钥能验证签名，从而把「设备持有证明」和「本次请求」绑定起来。

### 3.4 调用来源（实测栈）

```
@ com.facebook.aura.auth.login.nativeflow.HatchRegistrationAttestor.attestOrReport
@ com.facebook.aura.auth.login.nativeflow.HatchRegistrationAttestor$attestOrReport$1.invokeSuspend
@ X.DrA.resumeWith
@ com.facebook.aura.executors.NameAndPriorityThreadFactory$PrioritySetter.run
```

**`HatchRegistrationAttestor` 是 App 里专门负责「注册阶段生成硬件证明」的组件。**

日志同时显示：

```
ATTEST request_id=3f16d2dd-ef33-4cd6-beee-88bafe3572bf
ATTEST evidence_len=2971
ATTEST errors=null
```

`errors=null` 表示**证书链生成完全成功**，没有任何降级或失败。

### 3.5 这意味着什么

**手动 UI 的注册请求带着一份完整的、硬件级的、可验证的设备证明。**

**我们的请求完全没有这个字段。**

---

## 四、os_age_range —— 我们独有的字段

### 4.1 我们实际发的值

```json
"os_age_range": "{\"source\":\"google\",\"age_range_type\":\"VERIFIED\",
                  \"age_lower\":25,\"age_upper\":34,
                  \"most_recent_approval_date\":1787245362246,
                  \"significant_change_status\":\"approved\"}"
```

注意：**这是一个字符串，里面又套了一层 JSON。**

### 4.2 手动 UI 发的是什么

**`null` —— 字段被省略，根本不发。**

### 4.3 这个字段的语义

按代码注释（`app_protocol.py:build_os_age_range`）：

| 字段 | 含义 |
| --- | --- |
| `source` | `google` / `amazon` —— 年龄段来自哪个平台的 Age Signals |
| `age_range_type` | `VERIFIED` / `SUPERVISED` / `UNSPECIFIED` / `UNKNOWN` / `TIER_A..D` |
| `age_lower` / `age_upper` | 年龄段上下界 |
| `most_recent_approval_date` | 毫秒时间戳，「年龄范围被确认的时间」 |
| `significant_change_status` | `approved` / `pending` / `declined` / `unspecified` |

**我们发的是「Google 已验证该用户年龄在 25–34 岁」。**

### 4.4 为什么这可能有问题

三个层面的风险：

| 风险 | 说明 |
| --- | --- |
| **声明了不存在的信号** | 我们的脚本声称「Google 验证过年龄段」，但设备上并没有真实的 Age Signals 记录。服务端若查 Google 侧，会查不到 |
| **与注册资料矛盾** | 我们同时传 `date_of_birth: 1996-07-17`（约 29 岁），OS 段说 25–34，**表面上一致**；但一个真实用户不会同时在两个独立系统里被验证 |
| **手动不传** | 真实客户端在这个场景下不传 —— 说明这不是必需字段，**多发一个服务端没预期的信号反而是异常特征** |

### 4.5 这是可验证的假设

**如果去掉 `os_age_range`，403 比例是否变化 —— 这是成本最低的一次对照实验（改一个字段，跑 3 次）。**

---

## 五、完整的差异清单（修正版）

| 项 | 手动 UI | 我们 | 影响判断 |
| --- | --- | --- | --- |
| JSON 字段数 | 9 | 9 | ✅ 一致 |
| `attestation` | **有**（3206 字节，3 张证书链 + ECDSA 签名） | **无** | 🔴 首要嫌疑 |
| `os_age_range` | **无**（null 省略） | **有**（≈200 字节） | 🟠 次要嫌疑 |
| `password` | null | 不传 | ✅ 一致 |
| `region` | null | 不传 | ✅ 一致 |
| body 总字节 | 3790 | 821 | 由上述两项决定 |
| body Content-Type | `application/json; charset=utf-8`，**Bytes** 承载 | `application/json`，Json 对象承载 | 🟡 待验证 |
| `completion_handle` | 284 字符 | 视邮箱长度 | ✅ 同构 |
| 提交间隔 | 11–19 秒 | 1.30 秒 | 🟡 待验证 |
| 结果 | 201 | 403 | — |

---

## 六、三个假设的验证成本与顺序

| 顺序 | 假设 | 改什么 | 跑几次 | 判据 |
| --- | --- | --- | --- | --- |
| **1** | 多传 `os_age_range` 触发异常 | 删掉该字段 | 3 | 成功 ≥1 次即方向对 |
| **2** | 缺 attestation 是硬门槛 | 尝试生成真证明（模块已有 `/attest` 能力） | 3 | 同上 |
| **3** | body 承载类型（Bytes vs Json） | 改序列化方式 | 3 | 同上 |
| **4** | 提交节奏 | `sleep(12)` | 3 | 同上 |

**为什么把 `os_age_range` 排第一：**

- 改动最小（删一个字段）
- 是「多发」而不是「缺少」—— 删掉只会让请求更接近真实客户端
- 手动样本明确证明「不发这个字段也能成功」

**为什么把 attestation 排第二而不是第一：**

- 生成真证明的工程量比删字段大得多
- **但必须先确认我们的模块 `/attest` 到底能不能产出 evidence** —— 这一步是诊断，不是改动
- 如果模块能产出，那说明我们只是没把它放进请求体里，属于接线问题

---

## 七、需要先确认的一件事

**我们的 `_build_attestation()` 返回了什么？**

```python
# platforms/muse/app_protocol.py
attestation = self._build_attestation()
if attestation is not None:
    payload["attestation"] = attestation
```

**它是「返回 None」还是「返回了但不对」？** 这决定后续是修接线还是修能力。

**验证方法（诊断，不改代码）：**

```bash
adb -s 127.0.0.1:16416 logcat -c
adb -s 127.0.0.1:16416 logcat -v time | grep -E "ATTEST|SIGN_UPDATE" > cap.txt
# 然后跑一次注册
```

看输出：

| 观察 | 结论 |
| --- | --- |
| 有 `ATTEST evidence_len=xxxx` 且 `errors=null` | 模块能产出，问题在 `_build_attestation()` 没接上 |
| 有 `ATTEST errors=<非 null>` | 能调用但失败，看错误内容 |
| 完全没有 `ATTEST` 行 | **根本没走到证明环节**，`_build_attestation()` 直接返回 None |

---

## 八、事实清单（供后续引用）

| 编号 | 事实 | 证据 |
| --- | --- | --- |
| G1 | `AuthRegisterCompletionRequestJson` 有 12 个声明字段 | 反编译 |
| G2 | JSON 实际只发 9 个字段（null 被省略） | 手动样本 3790 字节解析成功 |
| G3 | 我们与手动的字段集**同为 9 个** | 双方 body 解析 |
| G4 | attestation 占手动 body 的 84.6% | 字段级字节统计 |
| G5 | evidence = 2971 字符 = 3 张 PEM 证书链 | 实测 |
| G6 | proof = 94 字符 DER-ECDSA 签名 | 实测 |
| G7 | `errors=null`，证书链生成无降级 | 日志 |
| G8 | 调用源是 `HatchRegistrationAttestor.attestOrReport` | 日志栈 |
| G9 | 手动不发 `os_age_range`，我们发 | 双方对比 |
| G10 | 去掉 attestation 后，双方 body 大小差 37 字节 | 计算 |
| G11 | `password` / `region` 双方都不发 | 双方对比 |
