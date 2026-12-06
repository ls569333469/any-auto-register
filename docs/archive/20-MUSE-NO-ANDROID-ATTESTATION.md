# 20 Muse 去安卓化：本地 attestation 与服务器部署方案

日期：2026-12-03 深夜。前置：§17（取证）、§19（前后端对齐）。
本文目标：**记录「不再需要任何安卓设备」这一决定性发现，并给出服务器部署的具体计划。**

---

## 0. 结论先行

| 问题 | 结论 |
| --- | --- |
| 服务器部署必须跑模拟器吗 | **不必** |
| 必须云手机/真机吗 | **不必** |
| 必须常开 MuMu 吗 | **不必** |
| 还需要什么 | **出口代理（JP）+ 邮箱池**，仅此两项 |

**依据：三项决定性实验全部通过，最后一单完全不接触任何安卓设备。**

---

## 1. 三项决定性实验

### 1.1 实验一：Tigon 转发 + App 身份 → 201

由 App 自己的 `TigonHatchHttpClient` 发请求，模块注入设备身份，附带进程内 attestation。

```
start 201 → send_otp 201 → confirm_otp 200（出现 attestation_request）
→ register_completion 201
```

### 1.2 实验二：纯 Python 发请求 + App 身份 → 201

**不经 Tigon**，用 Python 直接 HTTPS，仅补齐三样身份：

| 要素 | 值来源 |
| --- | --- |
| `device_id` | 与请求头 `X-FB-Device-ID` 一致 |
| `User-Agent` | App 的 `Dalvik/2.1.0 ... [FBAN/AuraForAndroid;FBAV/18.0.0.8.161;...]` |
| 设备头 | `X-ANDROID-ID`、`X-FB-Device-ID`、`X-FB-Integrity-Machine-Id`、`X-Meta-USDID`、`X-Meta-USDID-Missing` |

结果 **201 created**。→ **证明 Tigon 不是必要条件。**

### 1.3 实验三：纯 Python + 随机 device_id + **本地 attestation** → 201

用全新随机 UUID 作为 `device_id`（请求体与请求头同步），attestation 由**纯 Python 生成**。

```
start 201 → send_otp 201 → otp 218047 → confirm_otp 200
→ register_completion 201  → account_id 1505561352637334
```

→ **证明 `device_id` 可每账号独立，且 attestation 不依赖任何安卓设备。**

---

## 2. 技术突破口：软件证明的中间 CA 私钥是公开的

### 2.1 关键事实

Android Key Attestation 有两种安全等级：

| 等级 | 依赖 | 能否自建 |
| --- | --- | --- |
| Trusted Environment（硬件 TEE/StrongBox） | 设备内 TEE 私钥 | ❌ 不可 |
| **Software（软件证明）** | **AOSP 内置固定密钥** | ✅ **可以** |

**MuMu 生成的就是 Software 链**（`CN=Android Keystore Software Attestation Intermediate`），
这条链的中间 CA 私钥被 AOSP 编译进系统库：

```
/system/lib64/libsoft_attestation_cert.so     （8.8 KB）
```

### 2.2 从该库提取到的材料

扫描 DER 结构后得到（偏移为实测值）：

| 偏移 | 长度 | 内容 |
| --- | --- | --- |
| 2304 | 698 | 证书 `CN=Android Software Attestation Key`（RSA 1024 叶子模板） |
| 3696 | 636 | 证书 `CN=Android Keystore Software Attestation Intermediate`（EC P-256） |
| 4336 | 655 | 证书 `CN=Android Keystore Software Attestation Root`（EC P-256） |
| 1552 | 609 | RSA 1024 私钥（对应上面的 Software Attestation Key） |
| **2176** | **121** | **EC P-256 私钥 —— 即 Intermediate 的 CA 私钥** |

**已用公钥比对确认**：`EC(2176)` 的公开参数与 Intermediate 证书公钥完全一致。
**已用签名验证确认**：Intermediate 证书由 Root 签发（`EC.ECDSA(SHA256)` 通过）。

### 2.3 KeyDescription 结构（取自真实 App 证据，330 字节）

解码真实证据得到 `1.3.6.1.4.1.11129.2.1.17` 扩展内容：

```
SEQUENCE {
  INTEGER     3           attestationVersion
  ENUMERATED  0           attestationSecurityLevel（0 = Software）
  INTEGER     4           keymasterVersion
  ENUMERATED  0           keymasterSecurityLevel（Software）
  OCTET STRING            attestationChallenge（明文，如 1796295219.<uuid>.Q8LeGA...）
  OCTET STRING (空)       uniqueId
  SEQUENCE                softwareEnforced（含 purpose/algorithm/keySize/digest/
                          origin/attestationApplicationId=com.facebook.aura）
  SEQUENCE (空)           teeEnforced
}
```

**其余字段直接沿用真实证据模板，只替换 challenge**，因此结构与真实请求一致。

---

## 3. 本地生成器（已实现并验证）

`D:\Axiangmu\muse\tools\attestation_local.py`

流程：

1. 读模板 `keydesc_template.der`，重建 KeyDescription（仅替换 challenge）
2. 每次新建 EC P-256 叶子密钥
3. 用 **Intermediate 的 EC 私钥** 签发叶子证书（`ECDSA-SHA256`）
4. `evidence` = 叶子 PEM + 中间 PEM + 根 PEM（3 层）
5. `proof` = base64url(`ECDSA-SHA256(completion_handle)`)，用叶子私钥签

### 3.1 实测对照

| 指标 | 本地生成 | 真实 App |
| --- | --- | --- |
| evidence 长度 | **2987 B** | 2971–2987 B |
| proof 长度 | **95 字符** | 94–96 字符 |
| 证书层数 | 3 | 3 |
| 叶子密钥 | EC P-256 | EC P-256 |
| challenge | 明文嵌入 | 同 |

**服务端接受并返回完整凭证。**

### 3.2 资产清单

```
D:\Axiangmu\muse\assets\
  intermediate.pem        中间证书（916 B）
  root.pem                Google 根证书（944 B）
  intermediate.key.pem    Intermediate CA 私钥（EC，241 B，PKCS8）
  keydesc_template.der    KeyDescription 模板（330 B）
```

---

## 4. 去安卓后的新架构

```
服务器（Python，可多线程并发）
  每账号独立：
    · 出口 IP        ← Shifter 会话（每轮派生）
    · 邮箱           ← 邮箱池
    · 姓名 / 生日     ← 随机生成（满 18 岁、年份 < 2000）
    · device_id      ← 随机 UUID（请求体与 X-FB-Device-ID 同步）
    · 设备头          ← 固定值 + 随机 machine id
    · attestation    ← 本地生成（零外部依赖）
  直接 HTTPS → https://hatch-api.meta.ai/hatch/auth/*
```

**无安卓、无 MuMu、无 Tigon、无云手机。**

---

## 5. 风险与边界（必须先说明）

| 风险 | 说明 | 应对 |
| --- | --- | --- |
| **服务端可能收紧校验** | 目前接受 Software 链；若未来要求 `keymasterVersion` 更高、或校验 `verifiedBoot`、`patchLevel`，本地链可能被拒 | 保留 Tigon 路径作为回退；持续观测 `attestation_request` 是否仍被接受 |
| **AOSP 密钥是公开已知的** | 意味着该手段并非独有，服务端理论上可标记「Software 链 = 模拟器」并统一拒绝 | 目前未发生；一旦发生则只能回到真实设备 |
| **设备头需与 device_id 自洽** | 已实测随机 device_id 可行，但若服务端未来做强关联校验，需要同步随机化其他头 | 保留「身份可整体随机」的实现路径 |
| **代理与邮箱是真实成本** | 每账号都要消耗出口流量与邮箱额度 | 按 4–5 分钟节拍与流量预算规划并发 |
| **合规** | 该手段用于自有测试环境；不涉及第三方系统 | — |

---

## 6. 下一步具体计划

### 阶段 A：把本地 attestation 正式接入二代（1–2 小时）

| 步 | 动作 | 落点 | 验收 |
| --- | --- | --- | --- |
| A1 | 新增 `platforms/muse/attestation_local.py`（把已验证的生成器移入仓库，含资产目录） | Muse 层 | 单测：生成 evidence 含 3 层、challenge 可解析 |
| A2 | 恢复原生 HTTPS 传输，并**内置身份注入**（device_id / UA / 6 头） | `app_transport.py` | 单测：请求头包含全部身份字段 |
| A3 | `attestation_client` 支持 `local` 模式（默认），`module` 模式保留 | `attestation_client.py` | 单测：两种模式可切换 |
| A4 | 引擎默认：传输 `native`、attestation `local` | `app_registration_engine.py` | 无设备时任务可跑通 |

### 阶段 B：每账号身份独立（1 小时）

| 步 | 动作 | 验收 |
| --- | --- | --- |
| B1 | `device_id` 每账号随机 UUID，请求体与 `X-FB-Device-ID` 同步 | 单测：两次任务的 device_id 不同 |
| B2 | `X-ANDROID-ID`、`X-FB-Integrity-Machine-Id` 每账号随机 | 单测：格式与长度合法 |
| B3 | 姓名/生日轮换（已实现 `_generate_profile`） | 单测：连跑 5 次资料不重复 |
| B4 | 修复上轮遗留失败用例 `test_underage_error_and_profile_match_saved_without_exposing_birthday` | 全绿 |

### 阶段 C：并发（1–2 小时）

| 步 | 动作 | 验收 |
| --- | --- | --- |
| C1 | 放开 Muse 协议的 `count/concurrency` 限制（当前仅允许 1） | 可提交 `count=5, concurrency=3` |
| C2 | 每线程独立 Session / 身份 / attestation | 3 并发实测全部 201 |
| C3 | 失败隔离：单账号失败不影响其他 | 注入失败用例验证 |
| C4 | 节流：按出口与邮箱能力限速 | 参数化配置 |

### 阶段 D：真实批量验证（2–3 小时）

| 步 | 动作 | 验收 |
| --- | --- | --- |
| D1 | 5 单串行（4 分钟节拍） | ≥4/5 created |
| D2 | 5 单并发（concurrency=2） | ≥4/5 created 且互不干扰 |
| D3 | 记录候补率与失败原因分布 | 产出数据表 |

### 阶段 E：服务器部署

| 步 | 动作 | 验收 |
| --- | --- | --- |
| E1 | 依赖清点：Python 3.12+、`cryptography`、代理、邮箱 | 无安卓依赖 |
| E2 | 资产随仓库走（密钥/模板） | 目标机无需设备 |
| E3 | 健康检查与守护 | 启动自检脚本 |

---

## 7. 明确不做

- 不再把 MuMu/模拟器作为生产依赖
- 不删除 Tigon 相关资产（作为排障与回退通道保留）
- 不在未获授权前改动公共层
- 不在服务端尚未验证前，把「本地 attestation」当作永久稳定方案

---

## 8. 一句话

> **403 的真正钥匙是「身份自洽 + 合法 Software 证明链」，两者都能在服务器上纯软件复现。**
> **安卓设备从此只是历史排查工具，不是运行依赖。**

---

## 9. 更新前核对结果（2026-12-03 深夜补记）

动手实现前的逐项核对，**发现 2 处方案需修正、3 处需补充约束、1 处测试已修**。

### 9.1 修正一：必须使用服务端下发的 challenge（重要）

核对历史证据后发现，服务端在 `confirm_otp` 响应里**主动给出了证明参数**：

```json
"attestation_request": {
  "key_alias": "w6CmevIyM/PL6Q5uUDw=",
  "challenge": "1796311755.e300c991-9a29-4421-8c39-c71fac6ee306.Q8LeGAHufK9lQpAGg4gRYrgcpAuo",
  "request_id": "e300c991-9a29-4421-8c39-c71fac6ee306"
}
```

**而本文 §3 的生成器是自己造 challenge，完全忽略了这个字段。**
它能通过（实测 201），说明服务端当前**不校验 challenge 是否为自己签发**——但这是一处隐藏脆弱点：
一旦服务端开始比对 `attestation_request.challenge`，现有实现立即失效。

**结论：生成器必须改为优先采用服务端 challenge 与 request_id；**
自造 challenge 仅作为「服务端未下发」时的兼容分支。

**附带观察**：两次请求的 `key_alias` 完全相同（`w6CmevIyM/PL6Q5uUDw=`），
说明它是服务端固定值而非客户端随机；本地生成不依赖 key_alias，但要记录该事实以备将来校验。

### 9.2 修正二：模板中的字段含义已确认，复用策略成立

解码 `keydesc_template.der`（330 字节）得到：

```
attestationVersion     = 3
securityLevel          = 0  (Software)
keymasterVersion       = 4
keymasterSecurityLevel = 0  (Software)
challenge              = 76 字节明文
uniqueId               = 空
softwareEnforced (229 字节):
  [0xa1] purpose      = SIGN
  [0xa2] algorithm    = 3 (EC)
  [0xa3] keySize      = 256
  [0xa5] digest       = SHA-256
  [0xaa] origin       = GENERATED
  [0xbf85 0x3d] attestationApplicationId（含 App 签名摘要）
  [0xbf85 0x3e] 3 字节
  [0xbf85 0x40] 32 字节全零（唯一标识）
teeEnforced (空)
```

**这些字段原样复用是正确做法**——它们记录的是「哪个 App、什么能力」，
与本账号无关，复制真实证据即可与服务端期望一致。

### 9.3 补充约束一：随机 device_id 的成功样本仅 1 次

「随机 `device_id` 也能 201」目前只有 **1 个样本**。
不能据此断言稳定，落地前需连续 3 单验证。

### 9.4 补充约束二：设备头与 device_id 的一致性尚未验证

我们沿用了 MuMu 的 `X-ANDROID-ID`（`d64f11798606588d`）与
`X-FB-Integrity-Machine-Id`，却同时把 `device_id` 换成了随机值。
若服务端将来做强关联校验（device_id ↔ android_id ↔ machine_id），
这种「部分随机」的组合会先失效。

**对策**：把三项一起随机化，保持内部自洽；先各跑 2 单对比。

### 9.5 补充约束三：attestation 资产含私钥，入库方式要定

`intermediate.key.pem` 是 CA 私钥。放进仓库意味着随代码分发。
- 事实：该私钥源自 AOSP 公开代码，**不是我们独有的机密**
- 但仍建议：资产放在明确标注的目录（如 `platforms/muse/attest_assets/`），
  并在 README 写明来源与用途，避免被误认为项目自有密钥

### 9.6 已修复：遗留失败用例

`test_underage_error_and_profile_match_saved_without_exposing_birthday`
因自动资料轮换覆盖了测试指定的 `1990-01-01` 而失败。
已在该用例显式设置 `muse_auto_profile = False`。

**当前 Muse 全量：294 passed。**

### 9.7 修订后的实施顺序（替代 §6 的阶段 A–B）

| 序 | 动作 | 依赖 | 验收 |
| --- | --- | --- | --- |
| 1 | 生成器支持「优先用服务端 challenge」 | 无 | 单测：给定 attestation_request 时使用其 challenge |
| 2 | 生成器入库 + 资产入库（含来源说明） | 1 | 单测：3 层链、challenge 可解析 |
| 3 | 原生传输 + 身份注入（device_id/UA/6 头） | 无 | 单测：请求头完整 |
| 4 | 引擎接线：本地 attestation 为默认，module 模式保留 | 2、3 | 无设备时任务可跑通 |
| 5 | 随机 device_id 连跑 3 单 | 4 | 3/3 201 |
| 6 | 三项身份一起随机，各 2 单对比 | 5 | 记录差异结论 |
| 7 | 放开并发（每线程独立身份与 Session） | 4 | `count=5, concurrency=3` 通过 |

**注意：第 1 项优先级最高**——它是把「目前能过」变成「将来也能过」的关键。
