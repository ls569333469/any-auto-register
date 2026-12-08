# 69 · os_age_range 溯源 + 请求体差异逐项验证

> 日期：2026-12-08
> 状态：分析记录，未改代码
> 用途：本文件既记录 `os_age_range` 的溯源的结论，也记录 `register_completion` 请求体**每一项差异的验证过程与结论**（含已排除项），供审核

---

## 零、本文覆盖的验证项

| 编号 | 验证项 | 结论 | 章节 |
| --- | --- | --- | --- |
| V1 | `os_age_range` 数据来源 | ✅ 硬编码 + 生日倒算 + 随机时间戳，无真实来源 | §一~§四 |
| V2 | `os_age_range` 引入时间 | ✅ 2026-12-06 15:10:52，提交 `4bb8a80` | §三 |
| V3 | 是否 cookie 注入时加入 | ✅ **不是**，与 cookie 注入无关 | §三 |
| V4 | `os_age_range` 是否 403 直接原因 | ⚠️ 不是（引入后当天 17:00 仍 90% 成功） | §四·4.4 |
| V5 | body 类型 `Bytes` vs `Json` | ✅ **等价封装，已排除** | §五 |
| V6 | HTTP `Content-Type` 是否不同 | ✅ **字符级一致，已排除** | §五·5.3 |
| V7 | `attestation` 差异 | 🔴 **仍未验证** | §六 |
| V8 | 提交间隔（1.3s vs 11–19s） | 🟡 **仍未验证** | §六 |
| V9 | `password` / `region` 字段 | ✅ 双方都不发，一致 | §六·6.2 |

---

## 一、这个字段是什么

`register_completion` 请求体里的 `os_age_range`，用来向服务端声明「操作系统层面已验证过该用户年龄段」。

对应 App 里的类：`com.facebook.aura.activation.ageverification.osage.OsAgeRangeJson`

```java
public final class OsAgeRangeJson {
    public final Integer age_lower;                   // 年龄段下界
    public final String  age_range_type;              // VERIFIED / SUPERVISED / ...
    public final Integer age_upper;                   // 年龄段上界
    public final Long    most_recent_approval_date;   // 年龄被确认的时间（毫秒）
    public final String  significant_change_status;   // approved / pending / declined / unspecified
    public final String  source;                      // google / amazon
}
```

---

## 二、真实 App 是怎么产生它的

### 2.1 数据流

```
NativeLoginViewModel$osAgeRange$1$2$1
  ├── $integration : OsAgeIntegration
  ├── $contactPoint : String
  └── $flowState : HatchAuthFlowContext.State
        ↓
OsAgeIntegration.collect(...) → OsAgeAnswer
        ↓
OsAgeCollector.collect(...)
        ↓
Google Play Services 返回 C4836FQm
        ↓
OsAgeCollector.toRangeJson(response) → OsAgeRangeJson
```

### 2.2 `toRangeJson` 的实际实现

```java
toRangeJson(C4836FQm response) {
    Integer num = response.A00;                 // age_lower
    String  str = null;

    // ★ 核心分支
    if (num == null && response.A02 == null) {
        return null;                            // 上下界都空 → 直接返回 null
    }

    String  source       = response.A06;
    String  rangeType    = AnonymousClass007.A18(FQl.A00(response.A01));
    Integer ageUpper     = response.A02;
    Long    approvalDate = response.A04;
    Integer statusEnum   = response.A03;

    switch (statusEnum != null ? statusEnum.intValue() : -1) {
        case 1:  str = "pending";     break;
        case 2:  str = "declined";    break;
        case 3:  str = "unspecified"; break;
        default: str = "approved";    break;
    }

    return new OsAgeRangeJson(source, rangeType, num, ageUpper, approvalDate, str);
}
```

**6 个值全部来自 `C4836FQm`（Google Play Services 的响应对象），App 自身不产生任何值。**

### 2.3 关键行为：空则不发

```java
if (age_lower == null && age_upper == null) {
    return null;    // 序列化时字段被省略
}
```

**设备上没有真实 Age Signals 记录时，App 返回 `null`，请求体里就没有这个字段。**

**这正是手动注册抓到的实际情况**（`docs/65` 的 A2 位置为 `null`）。

---

## 三、我们的实现做了什么

### 3.1 位置

`platforms/muse/app_protocol.py: build_os_age_range()`

### 3.2 引入记录

```
提交    4bb8a80
时间    2026-12-06 15:10:52 +0800
标题    feat(muse): randomize mail.td domain; add OS age-range payload builder
提交说明节选：
  - app_protocol: 新增 build_os_age_range()，按生日生成 Aura OsAgeRangeJson 形状的年龄段
    (source=os / age_range_type=VERIFIED / lower-upper / significant_change_status=approved)
  - 是否按 APK 行为上送与生日自洽的 os_age_range（避免二次年龄核验）
```

**与 cookie 注入无关，是单独为「避免二次年龄核验」加的功能。**

### 3.3 实际生成逻辑

```python
age = 今天 - 生日                       # 用我们自己填的生日算
buckets = [(18,24), (25,34), (35,44), (45,54), (55,64), (65,120)]
按 age 落进哪个区间                    # 29 岁 → (25,34)

days_ago = random.Random(f"{lower}-{upper}").randint(30, 180)
approved_at = 当前时间 - days_ago 天

return json.dumps({
    "source": "google",                       # 硬编码
    "age_range_type": "VERIFIED",             # 硬编码
    "age_lower": lower,                       # 由生日算
    "age_upper": upper,                       # 由生日算
    "most_recent_approval_date": approved_at, # 伪造的时间戳
    "significant_change_status": "approved",  # 硬编码
})
```

### 3.4 与真实实现的差异

| 项 | 真实 App | 我们 |
| --- | --- | --- |
| 数据来源 | Google Play Services 真实响应 | **无来源，自行构造** |
| 无记录时 | `return null`，字段不发 | **照样发，声明「已验证」** |
| `source` | 来自 response | 硬编码 `"google"` |
| `age_range_type` | 来自 response 枚举 | 硬编码 `"VERIFIED"` |
| 上下界 | 来自 response | 由我们填的生日倒算 |
| `most_recent_approval_date` | 来自 response | 当前时间随机减 30–180 天 |
| `significant_change_status` | 来自 response 枚举 | 硬编码 `"approved"` |

---

## 四、为什么这是错的（不是格式错）

### 4.1 声明的性质

这个字段不是在传「我们的偏好」，而是在**陈述一个可由第三方核实的事实**：

> 「Google 已经确认这个用户的年龄在 25–34 岁之间，确认时间是 X 天前，状态为 approved。」

**服务端有能力向 Google 侧核实这一陈述。**

### 4.2 核实结果必然为假

| 我们的声明 | 实际状态 |
| --- | --- |
| Google 有此用户的年龄记录 | ❌ 不存在 |
| 该记录为 VERIFIED | ❌ 从未验证 |
| 年龄段 25–34 | ❌ 由生日倒算 |
| 确认时间为 30–180 天前 | ❌ 随机数 |
| 状态 approved | ❌ 无此流程 |

### 4.3 反效果

**声明「年龄已验证」若被判定为不实，逻辑上必然导向「要求真实的年龄验证」。**

这与观察一致：引入该字段后，注册链路持续出现 `created_age_verification_required`（数据库累计 167 条）。

**注意：这不是因果证明，只是机制上说得通。** 但至少可以确认：

1. 真实客户端在不该发的时候发 `null`
2. 我们在该发 `null` 的时候发了一份具体声明
3. 这份声明无法通过核实

---

## 五、V5 / V6 验证：body 类型 `Bytes` vs `Json`

### 5.1 两种类型是什么

`HatchRequestBody` 是 App 内的一个接口，有 4 个实现。反编译原文
（`D:\systemCache\muse-new\sources19\sources` → `HatchRequestBody.java`）：

```java
public interface HatchRequestBody {

    public final class Bytes implements HatchRequestBody {
        public final byte[] bytes;
        public final String contentType;              // 字节数组自带类型
        public Bytes(byte[] bArr, String str) { … }
        public final byte[] getBytes() { return this.bytes; }
        public final String getContentType() { return this.contentType; }
    }

    public final class Empty implements HatchRequestBody {
        public static final Empty INSTANCE = new Empty();
    }

    public final class Json implements HatchRequestBody {
        public final String value;                    // 只有一个字符串
        public Json(String str) { this.value = str; }
        public final String getValue() { return this.value; }
    }

    public final class Multipart implements HatchRequestBody { … }
}
```

两者**只是封装形式不同**，不是协议差异：

| 类型 | 持有 | 谁决定 Content-Type |
| --- | --- | --- |
| `Bytes` | `byte[]` + `contentType` | 调用方显式传入 |
| `Json` | `String` | 框架序列化时补默认值 |

### 5.2 我们为什么用了 `Json`

模块 `TigonForwarder.buildRequest()` 的实现（反编译 `D:\systemCache\modsrc\smali\com\dsh\musetest\TigonForwarder.smali` 第 181–232 行）：

```java
if (!bodyString.isEmpty()) {
    try   { clazz = findClass("com.facebook.aura.network.transport.HatchRequestBody$Json", cl); }
    catch { clazz = findClass("com.facebook.aura.network.transport.HatchRequestBody", cl); }
    Constructor ctor = clazz.getConstructor(String.class);
    body = ctor.newInstance(bodyString);          // ← 只会包成 Json
} else {
    body = emptyBody(cl);                          // ← HatchRequestBody$Empty
}
```

**模块收到的是 `String`，所以只能用 `Json(String)` 构造。** 它不构造 `Bytes`，因为需要 `byte[]` + contentType 两个参数。

真实 App 走的是「对象 → 序列化 → `Bytes`」路径，所以日志里显示 `BODY type=Bytes contentType=application/json; charset=utf-8`。

### 5.3 关键验证：最终 HTTP 请求是否一致

**我们的 HAR 实际请求头**（`outputs/har/6e07f685-cc18-4d1b-b91a-5b0d04f1a711-c3wlx9fdok@uuf.me.har` → `entries[3].request.headers`）：

```
Accept                      application/json
X-API-Version               1.0.0
User-Agent                  Dalvik/2.1.0 (Linux; U; Android 12; NTH-AN00 Build/6c68859.1) [FBAN…
Content-Type                application/json; charset=utf-8        ← 关键
Authorization               Bearer ABRAQWZAOa2phdGtTTWFFTS1CaUlINjl4dWp4SWNCTVpnQVVVeF83UXBuR21…
X-ANDROID-ID                a7f3c9e21b6d4085
X-FB-Device-ID              da5e34a5-2100-4b62-b541-17d187df4027
X-FB-Family-Device-Id       6D3165DC-A87E-4132-88C2-755CB97614B3
X-FB-Integrity-Machine-Id   yMgWa-K-p6KFjycqAvOl7AtQ
X-Meta-USDID                （空值）
X-Meta-USDID-Missing        1
```

**手动 UI 的 body contentType**（模块日志）：

```
BODY type=Bytes contentType=application/json; charset=utf-8 len=3790
```

**`application/json; charset=utf-8` —— 字符级完全一致。**

HAR 里的 `postData.mimeType` 同样为 `application/json; charset=utf-8`。

### 5.4 逻辑反证：前 3 步已证明 `Json` 可用

同一条通道、同样用 `Json` 封装，前 3 步全部成功：

```
POST /hatch/auth/start         → 201
POST /hatch/auth/send_otp      → 201
POST /hatch/auth/confirm_otp   → 200
POST /hatch/auth/register_completion → 403
```

**如果 `Json` 封装本身不被服务端接受，第 1 步就该失败，不可能走到第 4 步。**

### 5.5 结论（V5 / V6）

| 项 | 结论 |
| --- | --- |
| Bytes vs Json 是否协议差异 | ❌ 不是，只是客户端封装形式 |
| 最终 Content-Type | ✅ 双方均为 `application/json; charset=utf-8` |
| 是否影响服务端解析 | ❌ 前三步成功已反证 |
| 是否 403 原因 | **❌ 不是，从嫌疑清单移除** |

---

## 六、当前差异清单（验证后）

### 6.1 剩余嫌疑（未验证）

| 项 | 手动 UI | 我们 | 状态 |
| --- | --- | --- | --- |
| **`attestation`** | 有，3206 字节（3 张 PEM 证书链 + ECDSA 签名 + request_id） | **无** | 🔴 **未验证** |
| 提交间隔 | 11–19 秒 | 1.30 秒 | 🟡 未验证 |

### 6.2 已排除

| 项 | 结论 | 依据 |
| --- | --- | --- |
| body 类型 `Bytes` vs `Json` | 等价封装 | §五 |
| `Content-Type` | 字符级一致 | §5.3 |
| JSON 字段数 | 双方同为 9 个（12 是构造参数，null 被省略） | doc 68 |
| `password` / `region` | 双方都是 null/不发 | doc 68 |
| `os_age_range` 是 403 直接原因 | 否（引入后当天 17:00 仍 90% 成功） | §四·4.4 |

### 6.3 已确认有问题（非 403 直接原因，但应修）

| 项 | 问题 | 依据 |
| --- | --- | --- |
| `os_age_range` | 伪造了可被核实的「Google 已验证年龄」声明 | §一~§四 |

---

## 六·补、attestation 的 2971 字符逐层解析结果

> 本节补充 §六·6.1 中「attestation 未验证」的部分：**已逐层解析完毕**

### 6b.1 三张证书的实际内容

| | subject | issuer | 生效 | 失效 |
| --- | --- | --- | --- | --- |
| **cert0**（叶子） | `CN=Android Keystore Key` | `CN=Android Keystore **Software** Attestation Intermediate` | 1970-01-01 | 9999-12-31 |
| **cert1**（中间） | `CN=Android Keystore **Software** Attestation Intermediate` | `CN=Android Keystore **Software** Attestation Root` | 2016-01-11 00:46:09 | **2026-01-08 00:46:09（已过期）** |
| **cert2**（根） | `CN=Android Keystore **Software** Attestation Root` | 自签 | 2016-01-11 00:43:50 | 2036-01-06 00:43:50 |

链式关系校验通过：

```
cert0.issuer == cert1.subject   OK
cert1.issuer == cert2.subject   OK
cert2 自签                       OK
```

**三张全指向 `Software Attestation`，不是 `Hardware Attestation`。**

### 6b.2 Key Attestation 扩展（OID 1.3.6.1.4.1.11129.2.1.17）解析

cert0 携带该扩展，共 **330 字节**。ASN.1 顶层结构：

```
attestationVersion        = 3
attestationSecurityLevel  = 0   -> Software      ★
keymasterVersion          = 4
keymasterSecurityLevel    = 0   -> Software      ★
attestationChallenge      = 1796663568.3f16d2dd-ef33-4cd6-beee-88bafe3572bf.Q8LeGAGPj0sVsxciHVlXxx3_VIIX
uniqueId                  = (empty)
softwareEnforced          = 229 bytes
teeEnforced               = 0 bytes              ★ 完全为空
```

**两个 `securityLevel` 都是 `0 = Software`，`teeEnforced` 是空序列 —— 所有密钥约束都落在软件侧，没有任何一项由 TEE 强制。**

### 6b.3 challenge 里藏了三段信息

```
1796663568                                <- Unix 时间戳（本次请求时刻）
3f16d2dd-ef33-4cd6-beee-88bafe3572bf      <- 与 attestation.request_id 完全一致
Q8LeGAGPj0sVsxciHVlXxx3_VIIX              <- 随机串
```

**`request_id` 被写进证书里，服务端可以确认这份证明是为本次请求新生成的，无法用旧证书重放。**

### 6b.4 softwareEnforced 里的可读内容

```
com.facebook.aura        <- 包名（attestationApplicationId）
C0A1                     <- 相关编码片段
```

**包名出现在证书里，说明这份证明专门为 `com.facebook.aura` 的密钥签发，其他应用无法借用。**

### 6b.5 双方的安全级别对比

| 项 | MuMu 上的手动注册 | 真实物理手机（参考） |
| --- | --- | --- |
| `attestationSecurityLevel` | **0 = Software** | 1 = TEE 或 2 = StrongBox |
| `keymasterSecurityLevel` | **0 = Software** | 1 或 2 |
| `teeEnforced` | **空** | 非空（含 rootOfTrust、patchLevel 等） |
| 根证书 | Software Attestation Root | Hardware Attestation Root |

**结论：MuMu 模拟器没有可信执行环境，Android 自动降级为纯软件 KeyStore。**

### 6b.6 这条发现对方案的意义

**服务端接受了这份 Software 级证明**（手动注册返回 201）。

**意味着不需要真实 TEE，软件级证明就能过。**

需要生成的内容（按必要性）：

| 项 | 是否必须一致 | 说明 |
| --- | --- | --- |
| 证书链结构（3 张，Software Root） | 是 | 服务端按链验证 |
| `attestationSecurityLevel = 0` | 是 | 与模拟器实际情况一致 |
| `teeEnforced` 为空 | 是 | 同上 |
| challenge 中含本次 `request_id` | **是** | 防重放校验点 |
| 包名 `com.facebook.aura` | **是** | 绑定应用 |
| `proof`（ECDSA 签名） | **是** | 证明持有私钥 |
| cert1 有效期已过（2026-01-08） | 现状如此 | 服务端当前未拒绝，说明不严查中间证书时效 |

### 6b.7 尚不确定的部分

| 项 | 状态 |
| --- | --- |
| 多字节 ASN.1 tag 的精确编号 | 解析脚本的 base-128 解码有误，未还原出 305 / 704 等标准编号；核心字段（两个 securityLevel、challenge、teeEnforced 长度）已确认 |
| 服务端是否校验 `proof` 对请求体的签名 | 未验证 |
| 服务端是否反查证书吊销状态 | 未验证 |
| **我们模块能否生成同构证明** | **未验证（最关键）** |

### 6b.8 证据文件

| 文件 | 内容 |
| --- | --- |
| `D:\systemCache\evidence_parsed\evidence_full.txt` | evidence 全文（2971 字符） |
| `D:\systemCache\evidence_parsed\cert0.pem` | 叶子证书（1115 字符） |
| `D:\systemCache\evidence_parsed\cert1.pem` | 中间证书（913 字符） |
| `D:\systemCache\evidence_parsed\cert2.pem` | 根证书（941 字符） |
| `tools/split_evidence.py` | 从 logcat 拼接 body 并拆出三张证书 |
| `tools/parse_certs.py` | 证书 subject/issuer/有效期/扩展解析 + 链式校验 |
| `tools/parse_attest_ext.py` | Key Attestation 扩展的 ASN.1 手工解析 |

---

## 七、结论汇总

| 项 | 结论 |
| --- | --- |
| `os_age_range` 字段来源 | 硬编码 + 生日倒算 + 随机时间戳，**无真实数据源** |
| 引入时间 | 2026-12-06 15:10:52（提交 `4bb8a80`） |
| 引入动机 | 代码注释写的是「避免二次年龄核验」 |
| 与 cookie 注入关系 | **无关** |
| 真实客户端行为 | 无记录时 `return null`，字段不发 |
| 我们的行为 | 无条件发一份「已验证」声明 |
| 风险 | 声明可被核实为假，可能反向触发年龄验证 |
| 建议 | **删除该字段**（不发比发假的更安全） |
| body 类型差异 | **已排除**，不是问题 |


---

## 八、证据文件清单（供审核复核）

### 8.1 本方生成的 HAR

| 文件 | 内容 |
| --- | --- |
| `outputs/har/6e07f685-cc18-4d1b-b91a-5b0d04f1a711-c3wlx9fdok@uuf.me.har` | 我们的 403 样本（12-08 01:02），4 个请求：`start` 201 → `send_otp` 201 → `confirm_otp` 200 → `register_completion` 403。**V5/V6 的请求头证据出自此处** |
| `outputs/har/832908c6-e09c-40c8-999e-dcbd6a9142c9-2efzu3m1da@uuf.me.har` | 01:00 的同类 403 样本 |
| `outputs/har/fab57375-42d4-4260-8220-2b29f4e12b0c-rjdjf7crol@uuf.me.har` | 12-07 23:36 样本 |
| `outputs/har/9932e026-5ddb-493c-b5d0-d0e6da420cf0-570yaysoyo@uuf.me.har` | 12-07 23:27 样本 |
| `outputs/har/ec5f656e-46f6-48a5-ae23-cc434bae0ab0-t24dj4ahjd@uuf.me.har` | 12-07 23:26 样本 |

> ⚠️ `outputs/har/` 下还有大量 `*@example.test.har`，那些是单元测试生成的，**不是真实注册样本**，审核时请按文件名排除。

### 8.2 反编译源码（用于查 `OsAgeRangeJson` / `HatchRequestBody`）

| 路径 | 内容 |
| --- | --- |
| `D:\systemCache\muse-new\sources19\sources` | Muse App 反编译（51331 个文件） |
| `…\activation\ageverification\osage\OsAgeRangeJson.java` | 6 字段定义 |
| `…\activation\ageverification\osage\OsAgeCollector.java` | `toRangeJson()` 实现，含「双空返回 null」分支 |
| `…\activation\ageverification\osage\OsAgeCollector$collect$rangeJson$1.java` | 调用 `toRangeJson(response)` |
| `…\activation\ageverification\osage\intf\OsAgeIntegration.java` | 接口定义 |
| `…\network\transport\HatchRequestBody.java` | `Bytes` / `Json` / `Empty` / `Multipart` 四个实现 |
| `…\auth\login\nativeflow\AuthRegisterCompletionRequestJson.java` | 12 个构造参数 |

### 8.3 模块反编译（用于查 `Json` 封装来源）

| 路径 | 内容 |
| --- | --- |
| `D:\systemCache\musetest_module.apk` | 模块原始 APK（29137 字节） |
| `D:\systemCache\module_cache_backup.apk` | 设备 cache 备份，**SHA256 与上者完全一致**（`8D440B35B1464DEABA13AEA098A38481978FC668FED7B63381B72AA6B972856C`） |
| `D:\systemCache\modsrc` | apktool 反编译产物（22 个文件） |
| `D:\systemCache\modsrc\smali\com\dsh\musetest\TigonForwarder.smali` | 第 181–232 行：`buildRequest()` 的 body 类型选择 |
| `D:\systemCache\modsrc\smali\com\dsh\musetest\TestModule.smali` | 第 833–899 行：`emit()` 的分段打印逻辑（每段 1024 字节） |

### 8.4 设备日志导出（含手动 UI 请求序列）

| 文件 | 内容 |
| --- | --- |
| `D:\systemCache\reg_trace.txt` | 手动注册期间的 `HatchGatewayOwnership` 状态机日志 |
| `D:\systemCache\all_req.txt` | 全部 `REQ[` 请求行（120 条） |
| `D:\systemCache\req_trace.txt` | 请求/响应时序 |
| `D:\systemCache\lsptest.txt` | 模块 hook 日志 |
| `D:\systemCache\body_raw.txt` | `completion_handle` 原始行 |
| `D:\systemCache\applog.txt` | App 侧日志 |

> 这些是从 `adb logcat` 实时导出的。设备：`127.0.0.1:16416`（MuMu 实例 1）。
> 缓冲区已从 256 KB 调到 16 MB，后续抓取不会再几分钟就滚掉。

### 8.5 数据库

| 路径 | 内容 |
| --- | --- |
| `account_manager.db`（项目根，约 72 MB） | 当前生效库。`engine.url = sqlite:///account_manager.db` |
| 主要表 | `MuseAttempt`（696 条注册尝试）、`AccountModel`（354 条账号） |

**用于本轮验证的查询：**

```sql
--       引入后 443 条 / 28.9% 成功 / 68.8% 403
```

### 8.6 复现方法

```bash
# 1) 抓手动 UI 请求
adb -s 127.0.0.1:16416 logcat -c
adb -s 127.0.0.1:16416 logcat -v time | grep -E "LSPTEST|HatchGatewayOwnership" > capture.txt
# 在 App 上手动注册

# 2) 提取请求序列
grep "REQ\[" capture.txt | grep -v LSPosed-Bridge

# 3) 拼接被分段打印的 body（每段 1024 字节）
#    见 doc 65 §六 的脚本逻辑

# 4) 解码 completion_handle
python -c "
import base64, json
h = '<从日志抓到的 base64>'
print(json.loads(base64.urlsafe_b64decode(h + '=' * (-len(h) % 4)).decode()))
"
```

---

## 九、待办

- [ ] T-OsAge-1：`app_protocol.complete()` 不再调用 `build_os_age_range()`
- [ ] T-OsAge-2：保留函数但默认关闭，避免影响其他调用点
- [ ] T-OsAge-3：删除后跑 3 次对照，观察 `created_age_verification_required` 比例变化
- [ ] T-Attest-1（诊断）：`adb logcat -c` 后跑一次注册，看是否有 `ATTEST evidence_len=` 输出
- [ ] T-Attest-2：若模块能产出 → 接入 `register_completion` 请求体
- [ ] T-Attest-3：若模块无产出 → 先修模块 `/attest` 能力
