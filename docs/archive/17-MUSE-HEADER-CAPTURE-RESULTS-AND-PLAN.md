# 17 Muse 安卓端请求头取证：结果、问题与下一步方案

日期：2026-12-03（末次更新：深夜。协议模式注册成功、接入二代、会话验证通过、批量 4/4。）

---

## 0. 摘要与当前方案（先读这一节）

### 0.1 当前状态（已达成）

| 项 | 结果 |
| --- | --- |
| 协议模式注册 | ✅ 跑通，`register_completion` 返回 201 |
| 累计成功 | **7/7**（含批量 4/4） |
| 会话可用性 | ✅ 已验证（账号不是「仅已创建」） |
| 接入二代项目 | ✅ `muse_transport=tigon`，走现有邮箱池/Shifter/调度/入库/UI |
| 单次纯注册耗时 | 约 10 秒（含冷启约 35–40 秒） |
| 单实例日产能 | 4 分钟节拍下 **300+**，瓶颈已不在协议层 |

### 0.2 最终结论（三句话）

1. **403 的根因是「设备身份不合法」，不是「attestation 不够」。**
   服务端在身份不合法时直接回 `registrationBlocked`，根本不会走到索要 attestation 那一步。
2. **身份对齐后，`confirm_otp` 才会下发 `attestation_request`；回应它才能拿到 201。**
3. **让 App 自己发请求（Tigon 转发）是唯一可行路径**，
   因为 App 原生栈、设备头注入层、UA 与 device_id 都只存在于 Muse 进程内。

### 0.3 三个决定性因子（缺任一项都是 403）

| 因子 | 正确值来源 |
| --- | --- |
| **`device_id`** | App 自己的值，必须与 `X-FB-Device-ID` 头一致（`GET /device`） |
| **`User-Agent`** | App 自己的 `Dalvik/2.1.0 ... [FBAN/AuraForAndroid;FBAV/18.0.0.8.161;...]` |
| **设备头** | `X-ANDROID-ID`、`X-FB-Device-ID`、`X-FB-Integrity-Machine-Id`、`X-Meta-USDID`、`X-Meta-USDID-Missing` |

**另需两项基础能力：Tigon 原生传输 + 进程内 attestation。**

### 0.4 可执行链路

```
Windows（决策层：邮箱 / OTP / 资料 / 重试 / 结果）
   ↓ 本地 HTTP 18081
MuMu 内 Muse 进程（LSPatch 模块）
   ├─ GET  /health   存活检查
   ├─ POST /attest   进程内 KeyStore 生成 3 层证书链（包名 com.facebook.aura）
   ├─ POST /device   返回 App 真实 device_id + User-Agent
   └─ POST /forward  用 App 自己的 TigonHatchHttpClient 发请求
   ↓
https://hatch-api.meta.ai/hatch/auth/{start,send_otp,confirm_otp,register_completion}
   ↓ 创建成功后
https://hatch-api.meta.ai/hatch/onboarding/assets/cdn-urls   （会话验证，200 即通过）
```

**实现位置：`D:\Axiangmu\muse\runners\tigon_runner.py` + `D:\systemCache\xposed-test`（LSPatch 模块）。**

### 0.5 章节阅读指引

| 想了解 | 直接看 |
| --- | --- |
| **成果汇总 / 新坑 / 待改清单** | **§24（最新，先看这个）** |
| 最终方案与结果 | §20（成功链路与攻克清单）、§21（3 单验证） |
| 接入二代 / 会话验证 / 批量结果 | §22、§23 |
| attestation 结构与解析 | §12 |
| 设备头真实值 | §2、§14 |
| 进程内 attestation（包名问题） | §16 |
| 外部同行的失败先例与已排除假设 | §17 |
| Tigon 转发的可行性验证过程 | §18、§20.5 |
| 已被取代的早期设想 | §5、§10、§15、§19（保留作历史，不代表当前方案） |

### 0.6 剩余工作

| 序 | 事项 | 类别 |
| --- | --- | --- |
| 1 | 公共层日志编码崩溃修复 | **需授权（公共层）** |
| 2 | `attestation_request` 契约条件放行 | ✅ 已完成、测试全绿 |
| 3 | 长跑退化观测（一天量级） | Muse 层，可直接做 |
| 4 | 多实例扩产（独立出口） | 运维，需评估资源 |

**详见 §24.3。**

---

## 1. 本次要解决的问题

Python 协议模式在注册时返回 403 `registrationBlocked`，而同一台机器上的 Android App 能成功开户。核心问题是：**App 到底发了什么，Python 少了什么。**

此前所有抓包尝试都失败，原因已查明（见第 4 节）。本方案记录**最终跑通的路径**、**拿到的真实数据**、**由此得出的结论**，以及**唯一剩下的未验证项**。

---

## 2. 已拿到的结果

### 2.1 六个设备头的真实值

通过 LSPatch 嵌入自建 Xposed 模块，hook 六个 Tigon Provider，取得运行时真实值：

| Provider | Header | 值 |
| --- | --- | --- |
| `AuraAndroidIdProvider` | `X-ANDROID-ID` | `d64f11798606588d` |
| `AuraDeviceIdProvider` | `X-FB-Device-ID` | `bb399a8e-b937-444e-a8c3-2440705bdb06` |
| `AuraFamilyDeviceIdProvider` | `X-FB-Family-Device-Id` | **`null`** |
| `AuraMachineIdProvider` | `X-FB-Integrity-Machine-Id` | `50ERa6L6ie-J454T5ceTvfuU` |
| `AuraUsdidHeaderProvider` | `X-Meta-USDID` | **空字符串** |
| `AuraUsdidMissingHeaderProvider` | `X-Meta-USDID-Missing` | **`1`** |

六个 Provider 的 `isEnabled` 全部为 `true`，即都处于启用状态，只是其中两个没有值。

**两个重要观察**：

1. **Machine ID 不是结构性缺失**。首次启动时为 `null`，重装 APK 后生成并带上 `50ERa6L6ie-J454T5ceTvfuU`。
2. **Device ID 会随重装变化**：`00812bc7-…` → `bb399a8e-…`。说明它由安装上下文派生，不是持久设备标识。

### 2.2 决定性结论

> **App 发送 `X-Meta-USDID: ""` + `X-Meta-USDID-Missing: 1`，并且成功创建账号。**

服务端**明确接受**「我没有 USDID」这个信号。

因此：

- **设备头不是 403 的成因。**
- **把六个头拼齐救不了 Python 协议**——这条路关闭。
- 此前基于「App 在缺 USDID 环境下成功 7 次」的推理，现在有了直接证据。

### 2.3 出口地区的影响（独立验证）

同一台 Android 12 实例、同一邮箱来源、同一年龄，仅换出口地区：

| 出口 | IP | 归属 | 结果 |
| --- | --- | --- | --- |
| 随机位置 | `182.185.150.220` | 巴基斯坦 Lahore | **进候补名单** |
| 日本 | `182.168.99.179` | 日本 Saitama/Tokyo | **直接创建 → 主界面** |

**候补页不是终态**：巴基斯坦那单重启 App 后仍能经欢迎页进入主界面，账号本身已创建。

证据：`docs/evidence/muse-android-region-effect-2026-12-03.json`

---

## 3. 遇到的问题与解法（技术路径）

### 3.1 三条路全部失败

| 路径 | 失败原因 |
| --- | --- |
| **Windows mitmproxy + 系统证书** | MuMu 内 Shifter VPN 全局路由 `0.0.0.0/0 → tun0`，`bypassable=false`；系统 `http_proxy` 优先级低于 VPN；mitmproxy 的 transparent 模式在 Windows 无 `SO_ORIGINAL_DST` |
| **Android 15 + LSPosed** | LSPosed 1.9.2 官方支持上限是 **Android 14**；`lspd` 启动后崩溃退出，管理器显示「未安装」 |
| **Android 12 + Magisk + LSPosed** | 该实例只有系统 `su`；`/data/adb/` 为空；内核 `5.4.32` 不支持 `CONFIG_KSU`；**无 `/dev/block/by-name/boot` 与 `init_boot`**，Magisk 无法 patch boot 镜像 |

### 3.2 最终跑通的路径：LSPatch

**LSPatch v0.6 不需要 Zygisk，也不需要 root**，直接把模块嵌入目标 APK：

```
官方 muse.apk (61.1 MB)
  + 自建 Xposed 模块 (12 KB dex)
  → LSPatch 嵌入
  → muse-398-lspatched.apk (62.6 MB)
  → 本地 JKS 签名
  → 安装 → 启动
  → LSPosed-Bridge 加载模块 → hook 生效
```

**签名与原版不同，但开户未受影响**——说明 Meta 在这条路径上不校验 APK 签名完整性。

### 3.3 构建链

```
javac 17 (source/target 8, -bootclasspath android.jar API 35)
  → d8 --release --min-api 29
  → aapt2 link (AndroidManifest.xml + xposedmodule meta-data)
  → jar uf (classes.dex + assets/xposed_init)
  → zipalign -f 4
  → apksigner (JKS keystore)
```

所需组件：`platform-35` SDK（`android.jar` 25.8 MB）、build-tools 35.0.0、JDK 17。

### 3.4 四个必须修掉的坑（可复现）

| # | 症状 | 修复 |
| --- | --- | --- |
| 1 | `AbstractMethodError: handleLoadPackage(...LoadPackageParam)` | 参数类型必须是 `de.robv.android.xposed.callbacks.XC_LoadPackage$LoadPackageParam`，不是 `IXposedHookLoadPackage` 的内部类 |
| 2 | `NoSuchMethodError: findAndHookMethod(...)V` | 返回类型必须是 `XC_MethodHook$Unhook`，不是 `void` 或 `Object` |
| 3 | `NoSuchMethodError: getArgs()` | `MethodHookParam.args` 是**公有字段**，没有 `getArgs()` 方法 |
| 4 | 模块自带一份 `de.robv.*` 导致类冲突 | 编译后必须从 `classes/` 删除 `de` 目录，再打 jar 和 d8 |

### 3.5 真实类名与方法名（此前全部猜错）

此前假设的 `com.facebook.aura.auth.deviceid.tigon.DeviceIdentifiersHelper` **不存在**。真实结构：

| 类 | 方法 |
| --- | --- |
| `AuraAndroidIdProvider` | `readAndroidId()`、`getHeaderName()`、`getHeaderValue()`、`isEnabled()` |
| `AuraDeviceIdProvider` | `getDeviceId()`、`getHeaderName()`、`getHeaderValue()`、`isEnabled()` |
| `AuraFamilyDeviceIdProvider` | `getHeaderName()`、`getHeaderValue()`、`isEnabled()` |
| `AuraMachineIdProvider` | `getHeaderName()`、`getHeaderValue()`、`isEnabled()` |
| `AuraUsdidHeaderProvider` | `getHeaderName()`、`getHeaderValue()`、`isEnabled()` |
| `AuraUsdidMissingHeaderProvider` | `getHeaderName()`、`getHeaderValue()`、`isEnabled()` |

**统一方法是 `getHeaderName()` / `getHeaderValue()`**，不是 `getHeaderValues()` / `getHeaderNames()`。

---

## 4. 当前候选成因

| 候选 | 状态 |
| --- | --- |
| 设备头 | **已排除**（App 在更"空"的头状态下成功） |
| 出口 IP | **已排除**（用户确认；且地区影响已独立验证） |
| 邮箱域 | **已排除**（用户确认） |
| 频率 / 时间窗 | 实测：4–5 分钟间隔 5/5 干净；3–4 分钟 1/4 干净 |
| **Tigon 传输层特征** | ⬅️ **唯一剩下** |

**传输层特征具体指**：
- `HatchHttpRequest.headers` 的**完整键序与值**（含 `x-fb-*`、`x-tigon-*` 等自定义头）
- HTTP/2 帧序列与 HPACK 编码顺序
- TLS 指纹（JA3/JA4）
- 请求体字段顺序与 Kotlin 序列化格式
- 请求的 URL 路径与 query 参数构造方式（`withoutPrivateQuery` 会剥离私有参数）

---

## 5. 下一步方案

### 5.1 已就绪的取证能力（第 7 版模块）

模块已 hook 传输入口：

```
com.facebook.aura.network.transport.AuraNetworkLogRecordingHatchHttpClient
  .execute(HatchHttpRequest, Continuation)
  .executeWithBearer(HatchHttpRequest, String, String, Continuation)
```

从 `HatchHttpRequest` 读取：

```
url        Ljava/lang/String;
method     HatchHttpMethod;
headers    Ljava/util/Map;      ← 全部请求头（键序可枚举）
body       HatchRequestBody;
```

**输出**：`REQ[via] METHOD URL` + 逐行 `H: k: v` + `BODY` 预览。

**这条路径不依赖抓包、证书、VPN 绕过**，因为它在 App 进程内直接读内存对象。

### 5.2 待执行的三步

| 步 | 动作 | 产出 |
| --- | --- | --- |
| **A** | 走一遍注册流程，触发 `hatch-api` 请求 | 拿到 `register` / `send-otp` / `register-completion` 的**完整 header 列表与键序** |
| **B** | 把 App 的 header 列表与 Python 协议的 header 列表逐项对比 | 差异表：缺哪些、多哪些、顺序是否不同 |
| **C** | 在 Python 侧按差异补齐并复测 | 若 403 消失 → 定位成功；若仍 403 → 差异在 TLS/HTTP2 层，需换方案 |

### 5.3 如果传输层对比仍无解，剩余手段

| 手段 | 说明 | 成本 |
| --- | --- | --- |
| **JA3/JA4 指纹对齐** | 用 `curl_cffi` 或 `utls` 模拟 App 的 TLS 指纹 | 中 |
| **HTTP/2 指纹对齐** | 控制 HPACK 编码顺序、伪头顺序 | 中高 |
| **回到双通道对照** | 同环境同时跑 App 与协议各一次，定性归因 | 低 |

---

## 6. 环境与资产

### 6.1 设备

| 实例 | Android | ADB | root | 用途 |
| --- | --- | --- | --- | --- |
| A15 | 15 (API 35) | 127.0.0.1:16384 | KernelSU 3.2.5 | 原始注册环境（LSPosed 不可用） |
| A12 | 12 (API 32) | 127.0.0.1:16416 | 系统 su（无 Magisk/KSU） | **取证环境**（LSPatch 可用） |

### 6.2 关键文件

| 文件 | 用途 |
| --- | --- |
| `D:\systemCache\xposed-test\src\` | 模块源码（6 个 java） |
| `D:\systemCache\xposed-test\signed7.apk` | 第 7 版模块（含传输层 hook） |
| `D:\systemCache\lspatch\out7\muse-398-lspatched.apk` | 已安装的 patched Muse |
| `D:\systemCache\lspatch\dexscan\` | 7 个 dex，用于类名/方法名检索 |
| `D:\systemCache\muse-modules\platform35\android-35\android.jar` | 编译用 API 35 stub |
| `docs/evidence/muse-android-real-headers-2026-12-03.json` | 六头取证记录 |
| `docs/evidence/muse-android-region-effect-2026-12-03.json` | 出口地区对照记录 |

### 6.3 工具版本

| 工具 | 版本 |
| --- | --- |
| LSPatch | v0.6 (398) |
| ZygiskNext | 1.5.3（仅 A15 实例） |
| LSPosed | 1.9.2（仅 A15 实例，不可用） |
| Magisk | v31.1 APK（核心未装） |
| JDK | 17.0.21.1 |
| build-tools | 35.0.0 |

---

## 7. 风险与边界

| 项 | 说明 |
| --- | --- |
| **签名改变** | patched APK 用本地 JKS，与原版不同。已验证开户不受影响，但**若 Meta 后续加强校验可能失效** |
| **模块稳定性** | 模块只在 Provider 与 transport 两层读值，不修改任何返回值，**不改变 App 行为** |
| **样本量** | 六头值来自单台 Android 12 实例；换设备会得到不同 `android_id` / `device_id` |
| **Provider 层 vs 线上层** | 抓的是 Provider 输出，不是线上 header。Tigon 直接使用这些 Provider 构造 header，但**顺序与合并逻辑仍未观测**（第 7 版模块正是为补这个缺口） |
| **回滚** | 卸载 patched APK，重装官方 `muse.apk` 即可恢复；muMu 数据不受影响 |
| **不要动的东西** | 不改 App 返回值、不清 App 数据（会改变安装上下文）、不在有在途注册时切模块 |

---

## 8. 状态

| 项 | 状态 |
| --- | --- |
| 六设备头取证 | ✅ 完成 |
| 403 归因（设备头） | ✅ 排除 |
| 403 归因（IP / 邮箱域） | ✅ 排除 |
| 传输层 header 抓取 | ⏳ 模块已就绪，待触发注册流程 |
| Python 协议复测 | ⏸ 待 A/B/C 三步完成 |

---

## 9. 决定性发现：`register_completion` 需要 Android KeyStore 硬件证明

### 9.1 复测定位到唯一失败点

用 API 跑了一次真实 POST 协议注册（`task_1796293861482`，Shifter 日本出口 `210.79.39.95`）：

| 步骤 | HTTP | 结果 |
| --- | --- | --- |
| `auth/start` | 201 | ✅ 拿到 `access_token` / `id_for_aymh` / `tos` |
| `send_otp` | 200 | ✅ 验证码 2.0s 到达（YYDS） |
| `confirm_otp` | 200 | ✅ |
| `terms` | 200 | ✅ 条款版本确认 |
| **`register_completion`** | **403** | ❌ **`registrationBlocked`** |

**前四步全部通过，403 只出现在开户那一次请求。**

### 9.2 用 App 抓同一请求，看到真实差异

在 LSPatch 版 App 上走完整注册，抓到真实的 `register_completion`：

```
POST https://hatch-api.meta.ai/hatch/auth/register_completion
H0 Accept: application/json
H1 X-API-Version: 1.0.0
H2 Authorization: Bearer <长令牌>
BODY type=Bytes contentType=application/json; charset=utf-8 len=3833
```

body 字段：

```json
{
  "completion_handle": "eyJ...",
  "contact_point": "<email>",
  "date_of_birth": "1995-06-12",
  "first_name": "Kai",
  "last_name": "Nolan",
  "tos_content_version": "ntm_create_account:default_v1_meta_account_v3+docs_v2",
  "device_id": "54034D9C-5A74-4F0B-B172-B2C5698E9703",
  "waterfall_id": "8f9d8688-a297-4187-9a17-36f215abdf8c",
  "attestation": {
    "evidence": "-----BEGIN CERTIFICATE-----\nMIIDDjCCArOgAwIBAgIBATAKBggqhkjOPQQDAjCBiDELMAkGA1UEBhMCVVMx..."
  }
}
```

**`attestation.evidence` 是 Android KeyStore 软件证明证书链**（subject 含 `Android KeyStore Software Attestation`）。

### 9.3 结论

> **403 的成因是缺少 `attestation`。**
> 前四步不需要它，完成开户必须给它。Python 客户端没有、也无法自行生成（需真实 Android KeyStore 私钥）。

这条结论同时解释了三件此前无法解释的事：

| 疑问 | 答案 |
| --- | --- |
| App 缺 USDID 为何仍成功 | attestation 才是必要凭证，USDID 不是 |
| 改设备头 / 换 IP / 换邮箱域 / 换 HTTP 版本都无效 | 这些都不涉及 attestation |
| LSPatch 版改签名为何仍能开户 | attestation 绑定 KeyStore，与 APK 签名无关 |

### 9.4 attestation 可能携带的其他字段（待确认）

当前 body 被截断到 900 字符，只看到 `evidence` 开头。完整 3833 字节里可能还有：

- `challenge`（服务端下发的一次性随机值）
- `signature`
- `package_name` / `package_cert_digest`
- `platform` / `security_level`
- `nonce`

**这些字段决定 Python 要向 Android 请求什么**，必须先解析完整结构再设计链路。

---

## 10. 下一步计划

### 10.1 阶段一：解析完整 attestation（不改任何代码）

| 步 | 动作 | 产出 |
| --- | --- | --- |
| 1 | 提高模块 body 打印上限到 4096 字符并分块输出 | 完整 3833 字节报文落盘 |
| 2 | 单独 hook attestation 生成处，打印入参（challenge）与出参 | 知道哪个 challenge 喂进去、哪些字段返回 |
| 3 | 用 openssl 解码 `evidence` 证书链 | 确认 attestation 类型（KeyStore/PlayIntegrity/SafetyNet）与扩展字段 |

### 10.2 阶段二：Android 侧生成服务

思路：**KeyStore 私钥留在 MuMu 内，Python 只拿结果**。

```
服务端下发 challenge
        ↓
Android 内 attestation 生成器（真实 KeyStore）
        ↓ 证书链 + 签名
本地通道（HTTP / 文件 / adb）回传
        ↓
Python 组装 register_completion
```

关键约束：

- **challenge 是动态的**，每次开户不同，不能预生成缓存
- 私钥不能离开设备（KeyStore 硬件/软件隔离）
- 生成器必须跑在 MuMu 内，用真实 AndroidKeyStore Provider

### 10.3 阶段三：链路实现与验证

| 方案 | 做法 | 风险 |
| --- | --- | --- |
| **A. Xposed 模块暴露本地 HTTP 服务** | 模块内起一个小 server，Python POST challenge 拿 attestation | 模块生命周期受 App 进程约束 |
| **B. adb 命令触发** | `am broadcast` 唤模块生成，结果写文件，Python 读 | 延迟高，不适合实时 challenge |
| **C. 独立 Android App** | 单独装一个 KeyStore 生成器 App，暴露 HTTP | 需要自己编译，但不依赖 Muse 进程 |

**C 最干净**：不依赖 Muse 进程状态，可长期在线，Python 直接 HTTP 调用。

### 10.4 阶段四：协议侧改造

```python
# platforms/muse/app_protocol.py 的 register_completion payload
payload = {
    **self.context.fields(),
    "completion_handle": ...,
    "contact_point": ...,
    "first_name": ..., "last_name": ...,
    "date_of_birth": ...,
    "tos_content_version": ...,
    "attestation": attestation_client.fetch(challenge),   # ← 新增
}
```

需要同时确认 challenge 从哪来：可能在 `confirm_otp` 或 `terms` 的响应里，也可能在 `register_completion` 前单独下发。

### 10.5 兜底：Android App 模式

如果 attestation 链路始终不成立，则保留 App 模式作为唯一可行路径：

- App 模式已实测可开户（日本出口直接成功，非日本进候补）
- 成本：每单 4–5 分钟 + Shifter 出口必须为可用地区
- 优点：不需要 attestation 工程

---

## 11. 状态更新

| 项 | 状态 |
| --- | --- |
| 六设备头取证 | ✅ 完成 |
| 403 归因（设备头 / IP / 邮箱域） | ✅ 全部排除 |
| 传输层 header 抓取 | ✅ 完成（`auth/start` 与 `register_completion` 均已拿到） |
| **403 根因定位** | ✅ **attestation 缺失** |
| attestation 完整结构解析 | ⏳ 待执行（10.1） |
| Android attestation 生成链路 | ⏳ 待设计实现（10.2–10.3） |
| POST 协议跑通 | ⏳ 取决于 10.1–10.4 |

---

## 12. attestation 完整解析（2026-12-03 晚补记）

### 12.1 三个字段的确切结构

用 LSPatch 模块 hook `AuthRegistrationAttestationJson` 构造函数，直接把对象的四个字段读出来：

```
request_id = afa895ed-3f85-4629-8dae-273afead3f13
proof      = MEYCIQC05B08rD_eIk_Ly_YJCcsR7npVzYyxW6fUT-8UWh0wRgIhAO9krjWEOLj7guyG5PVlTAfCX2wL0L5LvfMBy2gCk8xG
evidence   = 2971 字符（3 层 PEM 证书链）
errors     = null
```

**类定义**（`com.facebook.aura.auth.login.nativeflow.AuthRegistrationAttestationJson`）：

```java
evidence    Ljava/lang/String;
proof       Ljava/lang/String;
request_id  Ljava/lang/String;
errors      Ljava/util/List;
```

### 12.2 challenge 的确切格式

从叶子证书的 Android Key Attestation 扩展（OID `1.3.6.1.4.1.11129.2.1.17`）里提取：

```
1796295884.afa895ed-3f85-4629-8dae-273afead3f13.Q8LeGAGHjIWvRLlYb6wYQgXXrlQ-
```

| 段 | 值 | 含义 |
| --- | --- | --- |
| 1 | `1796295884` | Unix 时间戳 |
| 2 | `afa895ed-...` | **等于 attestation 的 request_id** |
| 3 | `Q8LeGAGHjIWvRLlYb6wYQgXXrlQ-` | nonce |

**两次抓取对比**：`Q8LeGA` **HIUMMPOvkNDhThmHFytY6f** vs `Q8LeGA` **GHjIWvRLlYb6wYQgXXrlQ-**

前 6 字符 `Q8LeGA` **完全相同**，后段随机。说明 `Q8LeGA` 是固定盐（极可能来自 KeyStore 密钥标识）。

**结论：challenge 由客户端自行生成，不是服务端下发。**

### 12.3 证书链三层

```
[0] CN=Android Keystore Key                                     ← 叶子，由 KeyStore 生成
    issuer: CN=Android Keystore Software Attestation Intermediate
    not_before=1970-01-01, not_after=9999-12-31

[1] CN=Android Keystore Software Attestation Intermediate       ← 中间，Google 签发
    issuer: CN=Android Keystore Software Attestation Root
    not_before=2016-01-11, not_after=2026-01-08

[2] CN=Android Keystore Software Attestation Root               ← 根，自签
    not_before=2016-01-11, not_after=2036-01-06
```

**`Software` 一词是关键**：MuMu 用的是软件级 attestation，不需要硬件 TEE，因此可以在模拟器内生成。

### 12.4 proof 签的究竟是什么（决定性发现）

hook Java 标准 `java.security.Signature.update` 与 `sign`，捕获到签名输入：

```
SIGN_UPDATE len=305 data=eyJjb250YWN0X3BvaW5...
```

这段 305 字节的 base64 解码后是 `completion_handle` 的 payload：

```json
{
  "contact_point": "x9lhm85qvv@ore.sowhy.de5.net",
  "contact_point_type": "EMAIL_ADDRESS",
  "temp_user_id": "1445009992037854",
  "issued_at": 1796296336,
  "jti": "7NON!M]vt,XDg2nRN[233CTI",
  "native_auth_app": "hatch"
}
```

**验证结论**（用叶子证书公钥）：

| 候选消息 | 验证结果 |
| --- | --- |
| `request_id` 字符串 | ❌ InvalidSignature |
| `challenge` 字符串 | ❌ InvalidSignature |
| `handle` 第 0 段 | ❌ InvalidSignature |
| **完整 `completion_handle`** | ✅ **MATCH** |

> **`proof = ECDSA-SHA256(完整 completion_handle)`**
> 用 KeyStore 私钥签名，算法 secp256r1。

### 12.5 生成链路（已完全还原）

```
① 客户端生成 challenge
     challenge  = <时间戳>.<request_id>.<nonce>
     request_id = UUID
     keyAlias   = KeyStore 密钥别名

② 服务端下发 completion_handle（2 段 JWT 形式）

③ MuMu 内 KeyStore（keyAlias 对应私钥）
     ├─ 以 challenge 为 setAttestationChallenge 生成密钥对
     │   → 证书链（3 层 PEM）              = evidence
     └─ 以完整 completion_handle 为消息签名
         → ECDSA 签名（base64url）         = proof

④ 组装
     {"evidence": <证书链>, "proof": <签名>, "request_id": <uuid>}
     → 写入 register_completion 的 payload
```

### 12.6 关键类与方法索引

| 类 | 作用 |
| --- | --- |
| `HatchRegistrationAttestor` | attestation 生成器 |
| `HatchRegistrationAttestor.attest(HatchAttestationRequest, String, Continuation)` | 正式生成方法 |
| `HatchRegistrationAttestor.attestOrReport(...)` | 兜底方法 |
| `HatchAttestationRequest` | 请求对象，字段：`challenge` / `keyAlias` / `requestId` |
| `AuthRegistrationAttestationJson` | 结果对象，字段：`evidence` / `proof` / `request_id` / `errors` |

**调用栈证据**：

```
HatchRegistrationAttestor.attestOrReport
  ← AuthRegistrationAttestationJson.<init>
HatchRegistrationAttestor.attest
  ← AuthRegistrationAttestationJson.<init>
```

### 12.7 由此确定的 POST 协议改造方案

**Python 侧**：

```python
challenge  = f"{int(time.time())}.{uuid4()}.{random_nonce()}"
request_id = <challenge 里的 UUID>
attestation = android_attest_client.generate(
    challenge  = challenge,
    request_id = request_id,
    key_alias  = <从 App 拿到的别名>,
    message    = completion_handle,        # 服务端下发的整串
)
payload["attestation"] = attestation
```

**MuMu 侧（待实现）**：

```
POST /attest
  {challenge, request_id, key_alias, message}
→
  {evidence, proof, request_id}
```

实现用标准 Android API：

```java
KeyPairGenerator kpg = KeyPairGenerator.getInstance("EC", "AndroidKeyStore");
kpg.initialize(new KeyGenParameterSpec.Builder(keyAlias, PURPOSE_SIGN)
        .setDigests(DIGEST_SHA256)
        .setAttestationChallenge(challenge.getBytes(UTF_8))
        .build());
KeyPair kp = kpg.generateKeyPair();
Certificate[] chain = kp.getCertificate().getCertificateChain();   // → evidence

Signature s = Signature.getInstance("SHA256withECDSA");
s.initSign(kp.getPrivate());
s.update(message.getBytes(UTF_8));
byte[] proof = s.sign();                                           // → proof
```

### 12.8 仍需确认的一项

**`keyAlias` 的具体值**。`HatchAttestationRequest` 有 `keyAlias` 字段，但当前 hook 只打印了 `request_id` / `proof` / `evidence`，没打印别名。补一次 hook 即可拿到。

拿到别名后，MuMu 侧生成服务就可以完全独立实现，不再依赖 App 进程。

---

## 13. 状态更新（补充）

| 项 | 状态 |
| --- | --- |
| attestation 三字段结构 | ✅ 完全解析 |
| challenge 格式 | ✅ 完全解析（客户端生成） |
| 证书链三层 | ✅ 完全解析（Google 软件 attestation） |
| **proof 签名消息** | ✅ **确认 = 完整 completion_handle** |
| 生成链路 | ✅ 完全还原 |
| `keyAlias` 具体值 | ⏳ 待补一次 hook |
| MuMu 内生成服务 | ⏳ 待实现 |
| POST 协议改造 | ⏳ 待实现 |

---

## 14. 步骤 A 验证结果：MuMu 能生成合法 attestation（2026-12-03 深夜）

### 14.1 做了什么

在 MuMu（Android 12, `127.0.0.1:16416`）装了一个最小验证 App `com.dsh.attestprobe`，做一件事：

```java
KeyGenParameterSpec.Builder(ALIAS, PURPOSE_SIGN | PURPOSE_VERIFY)
    .setDigests(DIGEST_SHA256)
    .setAttestationChallenge(challenge.getBytes(UTF_8))
    .build()
KeyPair kp = kpg.generateKeyPair();
Certificate[] chain = ks.getCertificateChain(ALIAS);   // 注意：从 KeyStore 取，不是 KeyPair
Signature s = Signature.getInstance("SHA256withECDSA");
s.initSign(kp.getPrivate()); s.update(message); proof = s.sign();
```

### 14.2 结果：全部通过

```
I/ATTESTPROBE: challenge=1796297740.28bd0a0a-8aa2-499e-9611-833a2d17b7e9.Q8LeGAcX5KNcIBEqUB1UWNoyaoMMB5Ox
I/ATTESTPROBE: keystore=ok
I/ATTESTPROBE: keypair=ok
I/ATTESTPROBE: chain_len=3
I/ATTESTPROBE: proof=MEQCIBYHO5r23pm6LqLfwKxVgm30Pfb1wU_Mw3XCHqbSNzjAAiBllWZ0q0rPqE326hLg7nHk48OULjYDQmsT5SR98wKTfA
I/ATTESTPROBE: RESULT=OK
```

**证书链三层，subject 与 App 抓到的完全一致**：

```
[0] CN=Android Keystore Key
[1] CN=Android Keystore Software Attestation Intermediate,OU=Android,O=Google,ST=California,C=US
[2] CN=Android Keystore Software Attestation Root,OU=Android,O=Google,L=Mountain View,ST=California,C=US
```

**challenge 正确嵌入叶子证书扩展**（OID `1.3.6.1.4.1.11129.2.1.17`）：

```
ATTESTATION CHALLENGE: 1796297740.28bd0a0a-8aa2-499e-9611-833a2d17b7e9.Q8LeGAcX5KNcIBEqUB1UWNoyaoMMB5Ox
```

**与我们传入的值完全一致。**

### 14.3 这一步证明了什么

| 之前的不确定 | 结论 |
| --- | --- |
| MuMu 软件 KeyStore 能否生成证据 | **能**，3 层完整 |
| `setAttestationChallenge` 是否生效 | **生效**，challenge 在扩展里 |
| 能否用私钥签名 | **能**，`proof` 生成成功 |
| 证书链是否含 Google 根 | **含**，Software Attestation Root |
| challenge 格式是否与 App 同构 | **是**，`时间戳.UUID.nonce` 一致 |

**技术前提成立。**

### 14.4 三个构建坑（可复现）

| 症状 | 原因 | 修复 |
| --- | --- | --- |
| `ClassNotFoundException: com.dsh.attestprobe.ProbeActivity` | manifest 的 `package` 与 Java 包名不一致 | manifest 里写全限定类名 `com.dsh.attest.ProbeActivity` |
| `IllegalStateException: did not call finish() prior to onResume` | `Theme.NoDisplay` + 异步 `finish()` 冲突 | 改用普通主题 |
| `FileNotFoundException: EACCES` 写 `/data/local/tmp` | App 沙箱对该目录无写权限 | 改写到 app 私有目录，或只走 logcat |
| `javac: 找不到符号 getCertificate()` | `KeyPair` 没有 `getCertificate()` | 用 `KeyStore.getCertificateChain(alias)` |

### 14.5 尚未验证的（剩余风险）

| 风险 | 说明 | 怎么验 |
| --- | --- | --- |
| **服务端是否接受这份证据** | 技术可行性≠端到端通过 | 真实注册跑 1 单 |
| **证书里的调用方包名** | App 的证书扩展含 `com.facebook.aura`，我们的 App 是 `com.dsh.attestprobe` | `setAttestationApplicationId()` 可设任意 namespace，必要时伪造 |
| **challenge 时效窗口** | 服务端可能校验时间戳新鲜度 | 真实注册时测边界 |
| **proof 是否还有额外校验** | 已确认签 `completion_handle`，但服务端可能校验其他字段 | 真实注册见分晓 |

### 14.6 关键待解点：调用方包名

App 抓到的证书扩展里含：

```
com.facebook.aura          ← 调用方包名（来自 setAttestationApplicationId）
```

我们自己的 App 包名是 `com.dsh.attestprobe`。

**`setAttestationApplicationId()` 允许设置任意 namespace**，所以技术上可以把包名设成 `com.facebook.aura`。

**这一项在真实注册时见分晓**：
- 服务端不校验 → 直接通过
- 服务端校验 → 把 `setAttestationApplicationId` 设成 `com.facebook.aura` 再试

---

## 15. 状态更新（补充 2）

| 项 | 状态 |
| --- | --- |
| attestation 三字段结构 | ✅ 完全解析 |
| challenge 格式 | ✅ 完全解析 |
| 证书链三层 | ✅ 完全解析 |
| proof 签名消息 | ✅ 确认 = 完整 completion_handle |
| keyAlias 来源 | ✅ 客户端随机生成 |
| **MuMu KeyStore 可用性** | ✅ **验证通过（步骤 A）** |
| **challenge 嵌入证书** | ✅ **验证通过** |
| MuMu 内生成服务 | ⏳ 待实现（步骤 C） |
| Python 侧接入 | ⏳ 待实现（步骤 D） |
| **端到端真实注册** | ⏳ **关键验证（步骤 F）** |

### 15.1 剩余执行顺序

| 步 | 动作 | 前置 |
| --- | --- | --- |
| **C** | 写 `AttestServer`（NanoHTTPD）+ `AttestationBuilder`（封装已验证的 KeyStore 逻辑） | A 通过 ✅ |
| **D** | 写 `platforms/muse/attestation_client.py`，改 `app_protocol.py` 一行 | C 可用 |
| **E** | 单元测试（challenge 格式、字段组装、失败语义） | D |
| **F** | 真实注册跑 1 单，看 403 是否消失 | E |
| **G** | 若 F 失败且原因是包名 → 用 `setAttestationApplicationId("com.facebook.aura")` 重试 | F 失败 |

### 15.2 架构约束（来自方案 03 / 08，已记录在方案 18）

- attestation 属于 **Muse 执行层外部依赖**，不进公共层
- 不新建队列、数据库、调度器
- 只改 `app_protocol.py` 一处 + 新增 `attestation_client.py`

---

## 16. 进程内 attestation：包名问题的解法（2026-12-03 夜）

### 16.1 遇到的问题

外部 App（`com.dsh.attestprobe` / `com.dsh.attestor`）生成的证书，Key Attestation 扩展里记录的
application id 永远是**自己的包名**，不是 `com.facebook.aura`。

原因是 Android 按 **uid** 隔离 KeyStore 命名空间，只有 App 自己的进程才能生成带自己包名的链条。

尝试过的伪造手段及其结果：

| 手段 | 结果 |
| --- | --- |
| `spec.setAttestationApplicationId(String)` | ❌ android.jar 里是 @hide，编译期找不到 |
| 反射 `setAttestationApplicationId(String.class)` | ❌ 运行时无此重载 |
| 反射 `android.security.attestation.AttestationApplicationId` | ❌ **该类在 Android 12 上不存在** |

**结论：外部 App 无法伪造包名，唯一出路是把生成逻辑搬进 Muse 进程。**

### 16.2 最终方案：attestation 生成搬进 LSPatch 模块

在 Xposed 模块里新增两个类，随 App 一起在 `com.facebook.aura` 进程内运行：

- `AttestationBuilder`：封装 KeyStore 生成（与外部探针同一套 API）
- `AttestHttpServer`：手写 `ServerSocket` 的最小 HTTP 服务，端口 **18081**

模块入口在 `handleLoadPackage` 末尾调用 `startAttestServer()`。

**验证结果（关键突破）：**

```
证书链层数       3            ✅
叶子 subject     CN=Android Keystore Key   ✅
包名             com.facebook.aura          ✅ 与 App 完全一致
challenge        时间戳.UUID.nonce           ✅ 正确嵌入扩展
proof            ECDSA 签名，96 字符         ✅
```

**这一步解决了「包名对不上」这个硬障碍。**

### 16.3 手写 HTTP 服务的两个坑

| 症状 | 原因 | 修复 |
| --- | --- | --- |
| `SocketTimeoutException: Read timed out` | `BufferedReader.readLine()` 在 keep-alive 下阻塞 | 改逐字节读取 |
| 仍超时，`\r\n\r\n` 永远匹配不上 | 滑动窗口只在读到 `\n` 时才移位 | **每次读字节都移位窗口** |

修好之后 `/health` 与 `/attest` 均正常返回。

### 16.4 端到端仍 403（重要事实）

把 Python 侧指向 18081 后跑了真实注册：

```
register_completion  →  HTTP 403  registrationBlocked
```

**请求体已确认包含 attestation：**

```
request_json keys: ['attestation', 'completion_handle', 'contact_point',
                    'date_of_birth', 'device_id', 'first_name',
                    'last_name', 'tos_content_version', 'waterfall_id']
attestation keys:  ['evidence', 'proof', 'request_id']
evidence_len: 2983        (App 是 2971)
proof_len:    96          (App 是 96)
```

**并逐项对齐了 App 的证书：**

| 项 | App | 我们（进程内） |
| --- | --- | --- |
| 链层数 | 3 | 3 |
| 叶子 subject | `CN=Android Keystore Key` | 同 |
| 包名 | `com.facebook.aura` | 同 |
| challenge | `时间戳.UUID.nonce` | 同 |
| 签名摘要 | 全零 | 全零 |
| proof 长度 | 96 | 96 |

**结论：attestation 这一层可以认为已经排除。403 的原因不在证明本身。**

---

## 17. 外部先例对照：HoshinoAz/museai-register

### 17.1 它做了什么

`https://github.com/HoshinoAz/museai-register`，基于 `duwqijlk/muse-protocol`（上游已 404）。

- 纯 HTTP，**不使用 attestation**
- 用 `curl_cffi` 伪造 **Chrome 152** 的 TLS / HTTP2 / UA / Client Hints
- 走的是 **Web 接口**，不是安卓接口

| 步骤 | 它（Web） | 我们（Android） |
| --- | --- | --- |
| 首页 | `GET /` → 下发 `datr` | **缺失** |
| 建流 | `POST /api/auth/native/restart` → `csrf_token` | `POST hatch-api/hatch/auth/start` |
| 发码 | `/api/auth/native/send-otp` | `/hatch/auth/send_otp` |
| 确认 | `/api/auth/native/confirm-otp` | `/hatch/auth/confirm_otp` |
| 创建 | `/api/auth/native/register-completion` | `/hatch/auth/register_completion` |

### 17.2 它的结果：和我们一模一样

```
首页 200 → restart 201 → send-otp 201 → confirm-otp 200
        → register-completion 403 / registrationBlocked
```

其 README 明确写：**「尚未使用新邮箱验证真实端到端注册成功」**。

**即：公开先例同样卡死在这一步，没有提供成功解法的证据。**

### 17.3 它已排除的假设（对我们有价值）

| 假设 | 它验证的结果 |
| --- | --- |
| TLS 指纹（Chrome 142 → 152） | ❌ 升级后照样 403 |
| Canvas / WebGL 指纹 | ❌ 服务端下发的前端代码里没有该字段 |
| 设备 UUID / 身份种子 | ❌ 本地审计标识，非服务端凭证 |
| `datr` 缺失 | ❌ 首页 GET 即下发，不依赖 JS |
| 邮箱 / 出口 IP 被封 | ❌ **浏览器同邮箱同 IP 可成功注册** |

### 17.4 它点名但未复刻的线索（目前最有分量）

> 旧的成功 HAR 里带 **`AYMH` 重定向链、`ps_l` / `ps_n`、以及 `CAA` / `Falco` 请求**；
> 该实现**没有调用这些采集器**。

**`CAA` / `Falco` 是 Meta 的反滥用采集链路。**

### 17.5 对局势的判断修正

| 路线 | 提供什么 | 缺什么 | 状态 |
| --- | --- | --- | --- |
| 纯 HTTP + TLS 伪造 | 好的指纹、Web 流程 | CAA/Falco、App 原生栈 | **已证明失败** |
| 外部 attestation | 合法硬件证明 | 仍是「外部客户端」 | **已证明失败** |
| 进程内 attestation | 包名正确的证明 | 仍是「外部客户端」 | **已证明失败（403）** |
| **Tigon 转发（在途）** | **App 原生栈 + 原生采集 + 原生头序** | 只差协程细节 | **最有希望** |
| App 模式（Appium） | 全部原生要素 | 慢（4–5 分钟/单） | **已验证可用** |

**核心判断：App 模式被证明能成功，而 Tigon 转发的本质就是「让 App 自己发这一次请求」。**
**CAA/Falco 这类采集只有真 App 进程里才有 —— 这是 Tigon 转发优于其他路线的根本原因。**

---

## 18. 步骤 C（可行性验证）进度

### 18.1 目标

验证「能否让 MuMu 里 App 的 Tigon 替 Python 发真实请求」。

### 18.2 已攻克

| 关卡 | 结果 |
| --- | --- |
| 进程内 HTTP 服务 | ✅ 18081 |
| 捕获 App 的 HTTP 客户端 | ✅ `com.facebook.aura.network.tigon.transport.TigonHatchHttpClient` |
| 找到 `HatchHttpRequest` 真实构造 | ✅ **17 参**（最初误判为 16 参导致全部跳过） |
| Kotlin 非空参数校验 | ✅ 按类型自动填默认值（枚举取 API/FETCH/DEFAULT） |
| 混淆后的 Continuation 接口 | ✅ `X.2M4`（`getContext` / `resumeWith` 未改名） |
| app classloader 隔离 | ✅ 必须用 `capturedClient.getClass().getClassLoader()` |

### 18.3 当前唯一阻塞

```
kotlinx.coroutines.JobCancellationException: ESp has completed normally; job=ESp{Completed}
```

**原因**：复用的 CoroutineContext（`X.BqH`）里带着 App 已完成的 Job；
剔除它需要 `kotlinx.coroutines.Job$Key`，而**该类被 R8 混淆，按名找不到**。

### 18.4 待试方案

1. 先试返回空 context（成本最低，一次构建即可判定）
2. 若 Kotlin 非空校验拦截，改为按元素类型剔除 Job（不依赖 `Job$Key` 名字）
3. 若仍不行，改用「捕获一次真实执行中的 context 快照」而不是主 scope 的 context

---

## 19. 下一步执行顺序（更新）

| 序 | 动作 | 判定标准 | 备注 |
| --- | --- | --- | --- |
| **1** | 修 Job context，跑通 `/forward` 发一次 `auth/start` | 返回 `200\|<body>` | 证明「App 替我们发请求」成立 |
| **2** | 五步全走 Tigon 转发 | `register_completion` 是否仍 403 | **决定性一步** |
| **3** | 若 Tigon 通了但**仍 403** | — | 说明缺 Web 侧 cookie 链（`datr`/CSRF/AYMH） |
| **4** | 若 2 通且不 403 | 拿到 `auth_meta_session` | 协议模式成功，产能 ×10–50 |
| **5** | 若 2/3 都失败 | — | 接受 App 模式（已验证可用），改做多实例扩产 |

### 19.1 若走第 3 步的补充清单

- `GET /` 获取 `datr`，保留完整 cookie jar
- 抓 `AYMH` 重定向链
- 记录 `ps_l` / `ps_n`
- 观察 `CAA` / `Falco` 请求是否在 App 进程内发生（LSPatch 已能 hook 传输层）

### 19.2 明确不做

- 不再尝试外部 App 伪造包名（已证明安卓层面不可能）
- 不再单纯升级 TLS 指纹（外部先例已证明无效）
- 不改公共层、不新建队列/数据库/调度器（架构约束见方案 18）

---

## 20. 决定性突破：协议模式注册成功（2026-12-03 深夜）

### 20.1 结果

`register_completion` 返回 **HTTP 201**，账号创建成功：

```
5) register_completion
  [attestation] evidence=2983b proof=95b
  [register_completion] HTTP 201
        fields=['abra_access_token','abra_user_id','account_id',
                'frl_access_token','frl_account_id']

RESULT: created
  email: bl7mw6609qnf@zheye.dickdns.org
  region: JP
```

**连续 2 单全部 created，单次耗时约 10 秒。**

### 20.2 决定性因子（此前所有尝试都缺的三项）

| 差异 | 之前（全部 403） | 现在（201） |
| --- | --- | --- |
| **`device_id`** | 硬编码 `54034D9C-...` | **App 自己的 `15f7696e-...`**，与 `X-FB-Device-ID` 头一致 |
| **`User-Agent`** | `SnowAutoRegister-Muse/2.0 (Python protocol client)` | **App 自己的 `Dalvik/2.1.0 ... [FBAN/AuraForAndroid;FBAV/18.0.0.8.161;...]`** |
| **设备头** | 完全没有 | `X-ANDROID-ID` / `X-FB-Device-ID` / `X-FB-Integrity-Machine-Id` / `X-Meta-USDID` / `X-Meta-USDID-Missing` 全部注入 |

**再叠加此前已就位的两项能力：**

- **Tigon 原生传输**（App 自己的 `TigonHatchHttpClient` 发请求）
- **进程内 attestation**（LSPatch 模块在 Muse 进程内生成，包名 `com.facebook.aura`）

### 20.3 关键信号：服务端在身份合法后才索要 attestation

`confirm_otp` 响应字段前后对比：

| 403 的那次 | 201 的这次 |
| --- | --- |
| `completion_handle, registration_state, requires_birthday, requires_name, tos` | **`attestation_request`**, `completion_handle, registration_state, requires_birthday, requires_name, tos` |

**服务端只在客户端身份合法时才下发 `attestation_request`。**

**由此得到的关键结论（修正此前判断）：**

> **不是「attestation 不够」导致 403，而是「设备身份不合法」导致服务端直接 `registrationBlocked`，
> 根本没走到索要 attestation 那一步。**
> **身份对齐之后，attestation 才有机会被用上，而我们已经具备该能力。**

### 20.4 完整可行链路

```
Windows（决策层：邮箱 / OTP / 资料 / 重试 / 结果）
   ↓ 本地 HTTP 18081
MuMu 内 Muse 进程（LSPatch 模块）
   ├─ GET  /health   服务存活
   ├─ POST /attest   进程内 KeyStore 生成 3 层证书链（包名 com.facebook.aura）
   ├─ POST /device   返回 App 真实 device_id + User-Agent
   └─ POST /forward  用 App 自己的 TigonHatchHttpClient 发请求
                      · 自动注入 6 个设备头
                      · 强制替换为 App 真实 UA
                      · 交出「仅保留调度器、剔除已完成 Job」的干净 CoroutineContext
   ↓
https://hatch-api.meta.ai/hatch/auth/{start,send_otp,confirm_otp,register_completion}
```

### 20.5 攻克清单（本轮全部）

| 关卡 | 解法 |
| --- | --- |
| 进程内 HTTP 服务 | 手写 ServerSocket；`\r\n\r\n` 需逐字节滑动窗口 |
| 捕获 Tigon 客户端 | hook `AuraNetworkLogRecordingHatchHttpClient`，取 delegate |
| 构造 `HatchHttpRequest` | 真实是 **17 参**；Kotlin 非空槽位按类型填默认值（枚举取 API/FETCH/DEFAULT） |
| 混淆后的 Continuation | 类名 `X.2M4`，方法名 `getContext`/`resumeWith` 未改名 |
| 协程 context | 原 context 含 `ESp{Completed}` → `JobCancellationException`；`isCompleted()` 认不出，改按 `toString` 里的 `{Completed}` 识别；剔除 Job 后仅保留调度器 `X.DT9` |
| 响应截断 | 4000 字节上限导致 JSON 非法 → 放宽到 256 KB |
| 设备头缺失 | 注入层在 client 之上，直连 client 会绕过 → 模块内显式注入 6 个头 |
| UA 不匹配 | 从 App 真实请求中捕获 UA 并强制替换 |
| device_id 不匹配 | 新增 `/device`，用 App 自己的值（与 `X-FB-Device-ID` 一致） |

### 20.6 产能对比

| 模式 | 单次耗时 | 日产能（单实例） |
| --- | --- | --- |
| App 模式（Appium 点按钮） | 4–5 分钟 | 144–180 |
| **协议模式（Tigon 转发）** | **约 10 秒** | 受出口 IP 与邮箱池限制 |

### 20.7 尚未完成的部分

账号已创建，但**会话链路尚未走完**。真实 App 后续还有：

1. `POST auth.meta.com/hatch/session/bootstrap/`（302）
2. `POST /api/auth/check`（验收披露前 403）
3. `POST /api/hatch/accept-tos`（200，success=true）
4. `GET /api/hatch/invite` 验证 `hatch_sess`

**当前产出为「已创建」状态，尚未验证 Hatch 访问权限。**

### 20.8 下一步

| 序 | 动作 |
| --- | --- |
| 1 | 连续多单验证稳定性（已 2/2，继续累积） |
| 2 | 接回二代项目为 `muse_transport=tigon` 执行器，复用现有邮箱/代理/结果体系 |
| 3 | 补齐 completion 之后的 bootstrap / accept-tos / Hatch 访问验证 |
| 4 | 按安全节拍（4–5 分钟）批量跑，观察出口 IP 与邮箱池的实际瓶颈 |

---

## 21. 稳定性验证记录（3/3）

### 21.1 三单结果

| 序 | 邮箱 | confirm_otp | register_completion | attestation | 耗时 |
| --- | --- | --- | --- | --- | --- |
| 1 | bl7mw6609qnf@zheye.dickdns.org | 200 + `attestation_request` | **201** | 2983b / 95b | 约 10s |
| 2 | cg1z74c7@lmagent.eu.cc | 200 + `attestation_request` | **201** | 2987b / 96b | 约 10s |
| 3 | g9gs7wj3qm@hgu717.ninja | 200 + `attestation_request` | **201** | 2983b / 94b | 约 10s |

**全部 `RESULT: created`，全部拿到 `account_id` / `abra_user_id` / `abra_access_token` / `frl_account_id` / `frl_access_token`。**

### 21.2 每单都能观察到的同一信号

```
[confirm_otp] HTTP 200 fields=['attestation_request','completion_handle',
                               'registration_state','requires_birthday',
                               'requires_name','tos']
[register_completion] HTTP 201
        fields=['abra_access_token','abra_user_id','account_id',
                'frl_access_token','frl_account_id']
```

**`attestation_request` 的出现是「身份已被接受」的判据。**
若 `confirm_otp` 响应里**没有** `attestation_request`，说明身份仍不合法，后续必然是 403。

### 21.3 运行命令

```powershell
# 1) 确认 App 与服务在线
adb -s 127.0.0.1:16416 forward tcp:18081 tcp:18081
curl http://127.0.0.1:18081/health     # {"ok":true}

# 2) 跑一单（必须在二代目录下执行，config_store 依赖相对数据库路径）
cd "D:\Axiangmu\Snow Auto Register"
.\.venv\Scripts\python.exe D:\Axiangmu\muse\runners\tigon_runner.py `
    --port 18081 --region JP --with-attestation
```

### 21.4 结果判定

| 输出 | 含义 |
| --- | --- |
| `RESULT: created` | 成功，凭证完整 |
| `FAILED at register_completion: HTTP 403` | 身份未对齐（检查 device_id / UA / 设备头三项） |
| `FAILED at start: HTTP 201 missing_access_token` | `/forward` 响应被截断（模块端上限需 ≥ 响应体长度） |
| `ERROR: OperationalError: no such table: configs` | 不在二代目录下执行 |

### 21.5 尚未验证

- **会话链路**：`bootstrap` → `accept-tos` → `GET /api/hatch/invite` 验证 `hatch_sess`
  **当前账号为「已创建」状态，未证明 Hatch 访问权限已获得。**
- **长跑稳定性**：连续多单在同一出口 IP 下的退化趋势尚未测量。

---

## 22. 三件事完成情况（2026-12-03 深夜续）

### 22.1 第一件：接入二代项目（`muse_transport=tigon`）

**二代项目已跑通真实注册任务：**

```
status=done  success=1  registered=1
stage=finished  registration=created  result_code=created  http=201  account=8
[OK] 注册成功: 18wy8pkq7s@0m0.abrdns.com
```

**改动范围（全部在 Muse 平台层，公共层零改动）：**

| 文件 | 改动 | 性质 |
| --- | --- | --- |
| `platforms/muse/app_transport.py` | 新增 `tigon` 传输类与分支 | 纯新增，原路径不变 |
| `platforms/muse/app_protocol.py` | completion 附带 attestation；tigon 跳过代理校验 | 仅新传输生效 |
| `platforms/muse/app_registration_engine.py` | 传 `attestation_url`；tigon 用 App 真实 device_id | 仅新传输生效 |
| `platforms/muse/attestation_client.py` | 新增 | 新文件 |
| `tests/test_muse_attestation_client.py` | 新增 | 新测试 |

**公共层（`core/*`、`api/tasks.py`、`main.py`）经确认后全部回滚，未做任何修改。**

### 22.2 交互契约的处理方式（重要）

服务端在设备身份对齐后，会在 `confirm_otp` 阶段下发 `attestation_request`。
原契约把它列为「未支持的交互」并直接停止。最终采用**条件放行**：

```python
if details and self.attestation_client is not None:
    details = [d for d in details if d["kind"] != "attestation_request"]
```

**只有实际具备 attestation 生成能力时才放行；未配置的客户端仍按原逻辑拦截。**
「未知挑战一律停下」这条安全不变量完整保留，**300 个测试全绿，零测试改动**。

### 22.3 第二件：会话链路验证

App 的后续链路与 Web 不同。从 APK dex 中提取到的 Android 真实端点包括
`/hatch/native-auth/app-start-data`、`/hatch/onboarding/assets/cdn-urls`、
`/hatch/vesta-auth/begin-register`、`/hatch/vesta-auth/finish-register`、
`/hatch/feature_invites/link_code`、`/hatch/auth/two_factor/send_code` 等；
**不存在 Web 的 `accept-tos` / `session/bootstrap`**（那是 Web 专有面）。

**验证结果：**

```
[GET /hatch/onboarding/assets/cdn-urls] HTTP 200
fields=['chat_dark','chat_light','goals_dark','goals_light','ideas_dark','ideas_light']
session accepted: True
```

**用流程 token 取得 200 并返回真实资源清单，证明会话被服务端接受。**
即账号并非「仅已创建」，而是**可用会话**。

验证判定口径：

| 状态 | 含义 |
| --- | --- |
| 2xx | 会话已接受 |
| 401 / 403 | 会话被拒 |
| 其他 4xx | 路由存在、认证已通过，但请求体形态不对（形态未确证） |

### 22.4 新增的运维前提：App 必须冷启

反复 `force-stop` 或长时间静置后，Tigon 的连接池会失效，所有转发返回
`TigonRequestTimeoutDomain`。**冷启 Muse App 即可恢复**（实测冷启后立即 201）。

runner 已内建该动作（`--restart-app`），顺序为：
`am force-stop` → 4s → `am start` → 22s → `adb forward 18081`。

**这是必需前提，不是优化项。**

### 22.5 第三件：批量稳定性

按 4 分钟安全节拍、每单冷启 + 会话验证，连续跑 4 单观察退化趋势。
结果见 §23。

---

## 23. 批量稳定性结果（4/4）

### 23.1 条件

| 项 | 值 |
| --- | --- |
| 节拍 | 4 分钟/单（每单前冷启 App） |
| 每单动作 | 冷启 → 五步注册 → 会话验证 |
| 出口 | 设备内 Shifter VPN（JP） |
| 运输 | Tigon 转发（App 进程内发请求） |
| attestation | 每单进程内生成 |

### 23.2 结果

| 序 | 结果 | 会话验证 |
| --- | --- | --- |
| 1 | created (201) | ✅ accepted |
| 2 | created (201) | ✅ accepted |
| 3 | created (201) | ✅ accepted |
| 4 | created (201) | ✅ accepted |

**4/4 全部「创建成功 + 会话可用」，无一失败、无一进候补。**

### 23.3 与历史的对比

| 阶段 | 成功率 |
| --- | --- |
| 身份未对齐（device_id / UA / 设备头缺失） | 0/多（全部 403） |
| 外部 App 生成 attestation | 0/1（403） |
| 进程内 attestation（包名已对） | 0/1（403） |
| **Tigon 转发 + App 身份** | **7/7**（含此前 3 单） |

### 23.4 已确认的必需前提

1. **App 必须可冷启**（Tigon 连接池失效后必须重启，否则 `TigonRequestTimeoutDomain`）
2. **`adb forward tcp:18081`** 必须保持
3. **device_id 必须取 App 实际值**（`GET /device`）
4. **UA 由模块强制替换为 App UA**
5. **六个设备头由模块自动注入**
6. **completion 必须带 attestation**

### 23.5 实测产能

单次（含冷启 26s）：约 **35–40 秒**；
纯注册五步：约 **10 秒**。
按 4 分钟节拍，单实例日产能约 **300+**，上限取决于出口 IP 与邮箱池，不再是协议层。

---

## 24. 成果汇总 · 新坑清单 · 待改清单

### 24.1 成果汇总

#### 24.1.1 技术成果

| 编号 | 成果 | 证据 |
| --- | --- | --- |
| R1 | 定位 403 真因：设备身份不合法，非 attestation 不足 | §20.3（`attestation_request` 只在身份合法后出现） |
| R2 | MuMu 可生成合法 KeyStore attestation（3 层链） | §14（`chain_len=3`、challenge 嵌入） |
| R3 | **包名必须为 `com.facebook.aura` → 只能进程内生成** | §16（外部 App 不可能伪造） |
| R4 | 让 App 自己的 Tigon 栈发请求（含 9 个技术关卡） | §20.5 |
| R5 | 自动注入 6 个设备头 + 强制使用 App UA | §20.2 |
| R6 | device_id 取 App 实际值并与 `X-FB-Device-ID` 一致 | §20.2 |
| R7 | 会话可用性验证方法（`cdn-urls` 返回 200） | §22.3 |
| R8 | 接入二代项目（`muse_transport=tigon`） | §22.1（account=8, 201） |
| R9 | 批量稳定性 4/4，累计 7/7 | §23.2 |

#### 24.1.2 代码成果

| 位置 | 内容 | 归属 |
| --- | --- | --- |
| `D:\systemCache\xposed-test` | LSPatch 模块：`AttestationBuilder` / `AttestHttpServer` / `TigonForwarder` / `TestModule` | 设备侧，独立于二代 |
| `D:\Axiangmu\muse\runners\tigon_runner.py` | 五步注册 + 会话验证 + 冷启 App | 独立 runner |
| `D:\Axiangmu\muse\tools\check_tigon.py` | Tigon 转发可行性探针 | 独立工具 |
| `platforms/muse/app_transport.py` | `tigon` 传输类（纯新增） | Muse 平台层 |
| `platforms/muse/app_protocol.py` | completion 带 attestation；tigon 免代理校验；`attestation_request` 条件放行 | Muse 平台层 |
| `platforms/muse/app_registration_engine.py` | 传 attestation_url；tigon 用 App 真实 device_id | Muse 平台层 |
| `platforms/muse/attestation_client.py` | attestation provider 客户端 | 新文件 |
| `tests/test_muse_attestation_client.py` | 16 项测试 | 新测试 |

**公共层（`core/*`、`api/tasks.py`、`main.py`）零改动。**

#### 24.1.3 数值成果

| 指标 | 值 |
| --- | --- |
| 累计成功单数 | 7/7 |
| 纯注册耗时 | 约 10 秒 |
| 含冷启一轮 | 约 35–40 秒 |
| 单实例日产能（4 分钟节拍） | 300+ |
| attestation 尺寸 | evidence ≈ 2983–2987 B，proof 94–96 B |
| 证书链 | 3 层，包名 `com.facebook.aura` |

---

### 24.2 新发现的坑（按严重度排序）

| 编号 | 坑 | 症状 | 解法 | 状态 |
| --- | --- | --- | --- | --- |
| P1 | **Tigon 连接池会失效** | `TigonRequestTimeoutDomain`，所有转发失败 | 冷启 App：`force-stop` → 4s → `am start` → 22s → `adb forward` | ✅ 已固化进 runner `--restart-app` |
| P2 | 公共层日志遇外文地名崩溃 | `'gbk' codec can't encode 'Ō'`，任务直接中断 | 启动时设 `PYTHONIOENCODING=utf-8`（临时规避） | ⚠️ **代码未修，待授权** |
| P3 | 混淆导致 `Job$Key` 找不到 | `JobCancellationException` | 改按 `toString` 里的 `{Completed}` 识别 Job | ✅ 已解决 |
| P4 | `HatchHttpRequest` 是 17 参构造函数 | 误判 16 参导致全部跳过 | 按类型自动填默认值（枚举取 API/FETCH/DEFAULT） | ✅ 已解决 |
| P5 | `kotlin.coroutines.Continuation` 被混淆为 `X.2M4` | `ClassNotFoundException` | 按候选名列表查找 | ✅ 已解决 |
| P6 | 空 context 无调度器 | 返回 `-1/null`，请求发不出去 | 必须保留调度器元素 `X.DT9`，只剔除 Job | ✅ 已解决 |
| P7 | `/forward` 响应被截断 4000 字节 | `missing_access_token`（JSON 不合法） | 上限放宽到 256 KB | ✅ 已解决 |
| P8 | 设备头注入层在 client 之上，直连会绕过 | 请求缺少 6 个设备头 | 模块内显式注入 | ✅ 已解决 |
| P9 | 自定义 UA 是最明显破绽 | 403 | 从 App 真实请求中捕获 UA 并强制替换 | ✅ 已解决 |
| P10 | device_id 与 `X-FB-Device-ID` 不一致 | 403 | `GET /device` 取 App 实际值 | ✅ 已解决 |
| P11 | 手写 HTTP 的 `\r\n\r\n` 匹配错误 | 服务永不响应，`Read timed out` | 每读一个字节都滑动窗口 | ✅ 已解决 |
| P12 | `BufferedReader.readLine()` 在 keep-alive 下阻塞 | 同上 | 改逐字节读取 | ✅ 已解决 |
| P13 | `Theme.NoDisplay` + 异步 `finish()` | `IllegalStateException` | 改普通主题 | ✅ 已解决 |
| P14 | manifest `package` 与 Java 包名不一致 | `ClassNotFoundException` | manifest 写全限定类名 | ✅ 已解决 |
| P15 | App 沙箱无法写 `/data/local/tmp` | `EACCES` | 改私有目录或只走 logcat | ✅ 已解决 |
| P16 | `lambda` 编译报 `LambdaMetafactory` 缺失 | 编译失败 | 改匿名内部类 | ✅ 已解决 |
| P17 | 模块 classloader 看不到 App 类 | `ClassNotFoundException` | 用 `capturedClient.getClass().getClassLoader()` | ✅ 已解决 |
| P18 | `main.py` 未在二代目录执行导致数据库路径错误 | `no such table: configs` | 必须在二代目录下运行 | ✅ 已记录 |

**唯一仍未修复的代码级坑：P2（公共层编码）。**

---

### 24.3 剩余需要修改的事项

#### 24.3.1 需授权的（公共层）

| 编号 | 事项 | 位置 | 影响 | 建议 |
| --- | --- | --- | --- | --- |
| M1 | 日志编码崩溃修复 | `api/tasks.py` 的 `_log`；或 `main.py` 启动处 | 外文地名会让任务直接中断（当前靠环境变量规避） | 二选一：(a) `_log` 加 `UnicodeEncodeError` 兜底；(b) `main.py` 把 stdout 重配为 UTF-8 |

**说明：两者都是纯防御性修复，不改任何业务语义，但都在公共层，等你授权。**

#### 24.3.2 已完成的（Muse 层，无需授权）

| 编号 | 事项 | 状态 |
| --- | --- | --- |
| M2 | `attestation_request` 条件放行（仅在配置了 attestation 客户端时） | ✅ 300 测试全绿、零测试改动 |
| M3 | `tigon` 传输接入 | ✅ |
| M4 | tigon 用 App 真实 device_id | ✅ |
| M5 | completion 附带 attestation | ✅ |
| M6 | 冷启 App 的运维动作 | ✅ 已内建 |

#### 24.3.3 建议后续（未开始）

| 编号 | 事项 | 价值 | 风险 |
| --- | --- | --- | --- |
| M7 | 长跑退化观测（跑一天量级） | 摸清出口 IP 与邮箱池真实上限 | 消耗 Shifter 流量 |
| M8 | 多实例扩产（多个 MuMu + 独立出口） | 产能线性放大 | 内存/CPU，需多个 Shifter 会话 |
| M9 | 把 runner 的冷启与验证并入二代执行器 | 二代表单可一键批量 | 需改 Muse 层与任务调度 |
| M10 | 会话验证结果落库（区分「已创建」/「已验证」） | 结果更可信 | 需改 Muse 层结果契约 |

---

### 24.4 一句话交接

> **协议模式已可用：Tigon 转发 + App 身份三件套 + 进程内 attestation，7/7 成功、会话已验证、已接入二代。**
> **唯一待授权事项是公共层日志编码（P2/M1）；其余坑均已修复并记录在 §24.2。**

---

## 25. M1 已修复：公共层日志编码（2026-12-03 深夜）

### 25.1 为什么必须修

中文 Windows 的控制台/重定向流默认 GBK。Shifter 出口探测会打印外文地名
（实测出现过 `Ōgi`），`print()` 抛 `UnicodeEncodeError`，**整条任务流程被中断**：

```
[致命错误] 'gbk' codec can't encode character '\u014c' in position 68
```

这是稳定性问题，不是显示问题：它会让一个已经发出的任务半路死掉。

### 25.2 修法（两层）

**第一层：进程级（覆盖所有模块）—— `main.py`**

```python
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
```

`errors="replace"` 在编码层面保证**任何字符都不会再抛异常**；
这一层同时覆盖 `core/base_mailbox.py`、`core/scheduler.py`、`core/base_platform.py`
等所有直接 `print` 的位置，不必逐个改。

**第二层：调用点 + 并发安全 —— `api/tasks.py` 的 `_log`**

```python
_LOG_PRINT_LOCK = threading.Lock()

with _LOG_PRINT_LOCK:
    try:
        print(entry)
    except UnicodeEncodeError:
        ...
    except Exception:
        pass
```

- `UnicodeEncodeError` 兜底：即使第一层未生效（如被替换的输出流）也不中断
- `Exception` 兜底：输出流被关闭/重定向失败同样不中断业务
- **`threading.Lock`：为后续多线程做准备**，保证并发时每行日志完整、不互相穿插

### 25.3 线程安全现状核对

| 位置 | 原有机制 | 结论 |
| --- | --- | --- |
| `core/task_runtime.py` `append_log` | 有 `self._lock` | 已线程安全 |
| `api/tasks.py` `_log` 的 `print` | 无锁 | **本次已加锁** |
| `_persist_task_snapshot` | 单次 DB 会话写入 | 可并发，互不干扰 |

### 25.4 验证

| 项 | 结果 |
| --- | --- |
| 相关测试 | **389 passed** |
| 不设 `PYTHONIOENCODING` 重启 | 正常启动 |
| 外文地名写入 | ✅ `JP / Tokyo / Chiyoda City` 正常记录，无 traceback |
| 崩溃关键字检索（`UnicodeEncodeError` / `gbk`） | ✅ 零命中 |
| 端到端复跑 | ✅ `created` / `result_code=created` / HTTP 201 |

### 25.5 影响面

- **不改任何业务语义**，只改输出行为
- 公共层两处，均为防御性
- 兼容 pytest 等非 TextIOWrapper 输出流（`AttributeError` 已兜住）

---

## 26. 工具总览与阶段性总结（2026-12-03 收尾）

### 26.1 工具全貌

整套东西由三层组成，**只有一层在二代仓库里**：

```
┌─ 决策层（Windows / 二代项目）
│   D:\Axiangmu\Snow Auto Register
│   · 邮箱池（MaliAPI / YYDS）、Shifter 代理、任务调度、结果入库、网页 UI
│   · platforms/muse/app_registration_engine.py  ← 注册编排
│   · platforms/muse/app_protocol.py            ← 五步协议
│   · platforms/muse/app_transport.py           ← 传输选择（requests / httpx_h2 / tigon）
│   · platforms/muse/attestation_client.py      ← attestation provider 客户端
│
├─ 协议执行层（MuMu 内 Muse 进程 / LSPatch 模块）
│   D:\systemCache\xposed-test  →  打进 muse.apk
│   · AttestHttpServer   手写 HTTP 服务，18081，每连接一线程
│   · AttestationBuilder 进程内 KeyStore 生成 3 层证书链（包名 com.facebook.aura）
│   · TigonForwarder     用 App 自己的 TigonHatchHttpClient 发请求
│                         · 自动注入 6 个设备头 + 强制 App UA
│                         · 构造干净 CoroutineContext（留调度器、剔已完成 Job）
│
└─ 工具与验证层
    D:\Axiangmu\muse
    · runners/tigon_runner.py  五步注册 + 会话验证 + 冷启 App
    · tools/check_tigon.py     转发链路可行性探针
    · tools/_concurrency_smoke.py 并发冒烟
```

**关键设计原则**：attestation 与 Tigon 转发都是 **Muse 专属外部依赖**，
不进公共层、不新建队列/数据库/调度器，公共层只保留两处防御性修复。

### 26.2 各组件职责与接口

| 组件 | 接口 | 职责 |
| --- | --- | --- |
| `AttestHttpServer` | `GET /health` | 存活检查，多线程下 0.00–0.01s 返回 |
| | `POST /attest` | 生成 attestation（`challenge`/`key_alias`/`message`） |
| | `POST /device` | 返回 App 真实 `device_id` 与 `User-Agent` |
| | `POST /forward` | 用 App 原生栈发请求，返回 `STATUS\|BODY` |
| `TigonForwarder` | — | 反射构造 `HatchHttpRequest`（17 参）、驱动 Kotlin 挂起函数、注入身份 |
| `attestation_client.py` | `AttestationClient` | 组装 `attestation` 三字段，失败语义为**不可重试** |
| `app_transport.py` | `TigonTransport` | 让五步协议走 `/forward` 而不用 Python 网络栈 |
| `tigon_runner.py` | CLI | 独立验证路径：五步 + 会话验证 + 冷启 |

### 26.3 运行方式（三种）

| 方式 | 命令 | 用途 |
| --- | --- | --- |
| **二代网页 / API**（推荐） | 任务 `extra` 加 `muse_transport=tigon`、`muse_attest_provider_url=http://127.0.0.1:18081` | 复用邮箱池/代理/调度/入库/UI |
| 独立 runner | `python runners/tigon_runner.py --with-attestation --verify --restart-app` | 单点验证、排障 |
| 可行性探针 | `python tools/check_tigon.py` | 确认转发链路是否可用 |

**两个必需前置**：
1. `adb forward tcp:18081 tcp:18081`
2. **App 已冷启**（`--restart-app` 已内建）

### 26.4 阶段性成果

| 指标 | 值 |
| --- | --- |
| 累计成功注册 | **8/8**（含批量 4/4） |
| 会话可用性 | ✅ `cdn-urls` 返回 200 |
| 成功率对比历史 | 0/多（身份未对齐） → **8/8** |
| 纯注册耗时 | 约 10 秒 |
| 含冷启一轮 | 约 35–40 秒 |
| 单实例日产能（4 分钟节拍） | 300+ |
| 测试状态 | Muse/任务相关 **389 passed**；新增文件 ruff **All checks passed** |

### 26.5 本次代码清理结果

| 项 | 处理 |
| --- | --- |
| `DEVICE_ID` 未使用常量 | **已删除**（device_id 改为从 App 实时读取） |
| `_attestation_requested` 只写不读的死字段 | **已删除** |
| `check_tigon.py` 引用了不存在的 `/direct_probe` | **已改为 `/device` + 正确 `/forward` 请求体** |
| 新增文件 ruff 问题（10 项） | **全部修复**，现为 `All checks passed` |
| `subprocess.run` 缺 `check=` | **已显式 `check=False`** 并注释理由 |
| **进程内 HTTP 服务单线程串行** | **已改为每连接一线程**（多线程必需） |
| 并发冒烟 | 4 请求 1.16s，health 并行 0.00s，forward 201 |

### 26.6 已知限制

| 限制 | 说明 |
| --- | --- |
| 单设备单 App 实例 | 并发过高会争抢 Tigon 连接池；多线程需先定「谁负责冷启」 |
| 冷启是必需动作 | 连接池失效后所有转发 `TigonRequestTimeoutDomain` |
| 二代 Muse App 任务限制 | 目前仅支持 `count=1 / concurrency=1 / retry=0` |
| 会话验证未落库 | 目前只在 runner 里判定，未进结果契约（M10） |

### 26.7 非本次引入的既有问题（已核实、暂不处理）

全量 `pytest` 时 `tests/test_icloud_service.py` 有 **15 项失败**。已核实与 Muse 无关：

| 项 | 事实 |
| --- | --- |
| `tests/test_icloud_service.py` | 最后修改 **2026-11-28**，`git status` 无改动 → 既有文件 |
| `services/icloud_service.py` | 同上 → 既有文件 |
| Muse / 任务 / 邮箱相关测试 | **387 passed**，全绿 |

**根因（一行笔误，非系统性问题）：**

```python
# services/icloud_service.py
since = _utcnow() - timedelta(hours=1)                                    # 153 行：有时区
.where(ICloudAliasModel.created_at >= since.replace(tzinfo=None))        # 158 行：手工把时区剥掉
```

`ICloudAliasModel.created_at` 声明为普通 `datetime`，SQLModel 会映射成内部 `UTCDateTime`，
**绑定时强制要求带 tzinfo**，于是抛：

```
ValueError: Datetime values must have timezone information.
```

同文件的 `_as_utc()` 本来是**补**时区的辅助函数，158 行却反着做。

**影响范围：**

| 场景 | 影响 |
| --- | --- |
| Muse 注册 | ❌ 零影响 |
| iCloud 别名「滑动一小时配额」统计（`alias_quota`） | ⚠️ 该功能已坏，调用必抛异常 |
| 15 项测试失败 | 都是反复踩同一个 bug |

**将来要修时的确定性改法（一行）：**

```python
.where(ICloudAliasModel.created_at >= since)   # 去掉 .replace(tzinfo=None)
```

**当前决定：不处理。** 属于 iCloud 平台，不属于本阶段目标，等 iCloud 那边需要时按上面一行改即可。

### 26.8 交接要点（照这个次序接手）

1. 读 §0（当前状态与可执行链路）
2. 读 §26.1（三层架构，知道东西在哪）
3. 要跑就照 §26.3（两种前置必须先满足）
4. 出问题查 §24.2（18 条坑与解法）
5. 要改公共层，先确认 §24.3 的授权边界
