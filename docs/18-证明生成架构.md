# 18 Muse attestation 生成服务：架构决策

日期：2026-12-03。状态：架构待确认，代码未改。

本文件只定义架构位置与接口契约，不写实现。确认后再动 `D:\Axiangmu\Snow Auto Register` 的代码。

---

## 1. 约束来自哪里

两份既有方案给出了不可突破的边界：

**03 §399–430（架构图）**

```
UI → API → TASK[公共任务层] → EXIT[统一出口] → FACTORY[公共邮箱工厂]
  → DISPATCH[core.registry 选插件] → MUSE[MusePlatform.register]
MUSE → BROWSER[MuseRegistrationEngine]
MUSE -.未来选择执行器.-> HTTPS[Muse 独立 HTTPS 执行层]
```

**08 §2（架构必须保持）**

| 模块 | 边界 |
| --- | --- |
| registry / catalog / manifest | 沿用，不建第三套注册表 |
| 公共任务层 | 创建/调度/控制/日志/快照/保存归现有框架，**不复制队列/数据库/调度器** |
| 公共邮箱 | 直接用 `create_mailbox` / `resolve_mailbox_account` |
| 公共代理 | 直接用现有出口选择，**不另建配置源，不自己生成 SID** |
| **Muse 执行器** | **只实现 App 四步、资料编码、会话绑定、当前条款、挑战识别和只读查询** |
| 保存 | 公共幂等保存服务 |
| 前端 | 平台隔离 |

**08 §2.2 补一条硬约束**：Muse 安装、attempt、提交锁、密文证据留在现有数据库，**不能再据此新建任务队列、调度器或独立账号库**。

**结论：attestation 不能变成新的公共层，也不能引入新调度。**

---

## 2. attestation 在架构里的位置

### 2.1 它是什么类型的东西

它在性质上等同于**代理和邮箱**——都是「Muse 执行器依赖的外部能力」：

| 外部能力 | 归属 | 谁提供 |
| --- | --- | --- |
| 出口 IP | 公共层（EXIT） | Shifter |
| 邮箱 | 公共层（FACTORY） | MaliAPI / YYDS |
| **attestation** | **Muse 执行层** | **MuMu 内 KeyStore 服务** |

**关键区别**：代理和邮箱是公共层能力（GPT 也用），attestation 是 **Muse 专有**（只有 Meta 系要 KeyStore 证明）。

**所以它必须放在 Muse 执行层，绝不能进公共层。**

### 2.2 画在 03 架构图的哪里

在原图基础上**只新增一个虚线节点**，其余不动：

```
MUSE[MusePlatform.register]
  → APPENGINE[MuseAppRegistrationEngine]
      → CLIENT[MuseAppClient<br/>四步协议]
          -.外部依赖.-> ATTEST[Muse attestation provider<br/>MuMu KeyStore 服务]
```

**与 03 原图的关系**：
- 03 的 `BROWSER[MuseRegistrationEngine]` 是旧执行器（保留代码，不自动回退，见 08 §2.1）
- 03 的 `HTTPS[Muse 独立 HTTPS 执行层]` 虚线 = 就是现在的 `app_protocol.py`
- **新增的 `ATTEST` 是 `HTTPS 执行层` 的子节点**，不是公共层节点

### 2.3 为什么不能放进公共层

| 理由 | 说明 |
| --- | --- |
| GPT 不用它 | 放公共层会给 GPT 引入无用依赖 |
| 它绑定设备 | 公共层不该知道「某台 MuMu」的存在 |
| 它是有状态服务 | 公共层是纯编排，不该持有设备连接 |
| 08 §2.2 明文禁止 | 不新建独立服务到主干 |

---

## 3. 接口契约

### 3.1 方向

```
Python（Muse 执行层）  →→→  MuMu（attestation 服务）
     ↓ 请求                     ↓ 响应
{challenge, key_alias,         {evidence, proof}
 message}
```

**单向调用，Python 不解析 evidence 内容。**

### 3.2 契约定义

**请求**

```json
{
  "challenge":  "1796296822.<request_id>.<nonce>",
  "key_alias":  "<客户端随机生成>",
  "message":    "<完整 completion_handle>"
}
```

| 字段 | 谁生成 | 说明 |
| --- | --- | --- |
| `challenge` | Python | `<时间戳>.<request_id>.<nonce>`，时间戳必须是当前时间 |
| `key_alias` | Python | 任意随机串，MuMu 侧按此别名建密钥 |
| `message` | 服务端 | 就是 `completion_handle` 原样整串 |

**响应**

```json
{
  "evidence": "-----BEGIN CERTIFICATE-----...（3 层 PEM）",
  "proof":    "<base64url ECDSA 签名>",
  "error":    null
}
```

| 字段 | 说明 |
| --- | --- |
| `evidence` | KeyStore 生成的 3 层证书链，challenge 已嵌入叶子证书扩展 |
| `proof` | 对 `message` 的 ECDSA-SHA256 签名 |
| `error` | 非空表示失败，Python 侧按不可重试处理 |

**Python 侧只做一件事**：把 `{evidence, proof}` 加上自己的 `request_id`，组装成

```python
payload["attestation"] = {
    "evidence":   resp["evidence"],
    "proof":      resp["proof"],
    "request_id": request_id,
}
```

### 3.3 失败语义

| 情况 | Python 行为 |
| --- | --- |
| 服务不可达 | 视为**不可重试**，本单失败，不重发 `register_completion` |
| `error` 非空 | 同上 |
| 返回字段缺失 | 同上 |
| 响应超时 | 同上（**绝不重发 completion**） |

**这条与现有 `OfficialResultUnknownError` 的语义一致：completion 只提交一次。**

---

## 4. 数据流（完整一次开户）

```
① 公共任务层
   ├─ 选出口（Shifter）
   ├─ 申请邮箱（MaliAPI/YYDS）
   └─ 注入 MuMu 服务地址（新增配置项）

② MuseAppClient
   ├─ auth/start         → access_token
   ├─ send_otp           → 验证码
   ├─ confirm_otp        → completion_handle（服务端下发）
   ├─ terms              → tos_content_version
   └─ register_completion
        ├─ 生成 challenge（时间戳 + uuid + nonce）
        ├─ POST → MuMu /attest {challenge, key_alias, message=completion_handle}
        ├─ 收 {evidence, proof}
        └─ payload["attestation"] = {evidence, proof, request_id}
        → POST /hatch/auth/register_completion

③ 公共保存
   └─ save_account（不变）
```

**②里新增的只有两处**：一次 HTTP 调用 + 一个字段。

---

## 5. 配置项（新增）

按 08 §2 的边界，**不新增配置源**，只在 Muse 的 `RegisterConfig.extra` 里加：

| 键 | 默认 | 说明 |
| --- | --- | --- |
| `muse_attest_provider_url` | `http://10.0.2.2:18080` | MuMu 服务地址（MuMu 里 10.0.2.2 映射到宿主） |
| `muse_attest_enabled` | `true` | 关闭时直接报「未配置 attestation」，不静默跳过 |

**不加新的配置表、不加新的环境变量体系、不加新的代理源。**

---

## 6. 代码改动清单（确认架构后才执行）

### 6.1 项目内（`D:\Axiangmu\Snow Auto Register`）

| 文件 | 改动 | 规模 |
| --- | --- | --- |
| `platforms/muse/attestation_client.py` | **新建**：HTTP 客户端 + challenge/keyAlias 生成 | ~60 行 |
| `platforms/muse/app_protocol.py` | `complete()` 里加 1 行 `payload["attestation"] = ...` | ~5 行 |
| `platforms/muse/app_contract.py` | 加配置键常量 | ~3 行 |
| `tests/test_muse_attestation_client.py` | **新建**：校验 challenge 格式、字段组装、失败语义 | ~80 行 |

**合计约 150 行，其中真正改既有代码的只有 `app_protocol.py` 那一处。**

### 6.2 项目外（`D:\systemCache\muse-attestor`）

| 组件 | 说明 |
| --- | --- |
| `AttestServer` | NanoHTTPD 子类，`POST /attest` |
| `AttestationBuilder` | KeyStore 生成证书链 + 签名 |
| `MainActivity` | 前台 Service 启动 |
| `build.ps1` | 复用现有 javac + d8 + aapt2 + apksigner |

**不属于项目代码，不改项目构建。**

### 6.3 明确不动的

| 文件 | 原因 |
| --- | --- |
| `app_transport.py` | 传输层已验证 201 |
| `app_registration_engine.py` | 编排不变 |
| `app_terms.py` | 条款已验证 |
| 前四步 payload | 全部原样 |
| `api/tasks.py` / `core/*` | 公共层 |
| 所有 `android_*.py` 脚本 | 另一条 App 模式路径 |

---

## 7. 与 08 §2 边界的一致性自检

| 08 约束 | 本方案是否违反 |
| --- | --- |
| 不建第三套注册表 | ✅ 不建 |
| 不复制队列/数据库/调度器 | ✅ 不建 |
| 不另建配置源 | ✅ 只用 `extra` 两个键 |
| 不自己生成 SID | ✅ 出口仍走公共层 |
| Muse 执行器只做 App 四步 / 资料 / 会话 / 条款 / 挑战识别 / 只读查询 | ✅ attestation 属于「挑战识别」范畴 |
| attempt 表只记录协议事实 | ✅ 只记录 challenge/request_id 等事实 |

---

## 8. 待确认的三个问题

1. **MuMu 的软件 KeyStore 能否生成合法证书链？** 这是前提，失败则整个方案作废。需要先做最小验证。
2. **`challenge` 时间戳的有效窗口是多久？** 服务端可能校验时效，需要在真实注册里测出边界。
3. **多个 MuMu 实例时如何选？** 当前只有一台，先按单实例实现，预留 `muse_attest_provider_url` 可换。

---

## 9. 执行顺序

| 步 | 动作 | 前置 |
| --- | --- | --- |
| **A** | 最小验证：MuMu 生成一次证书链，openssl 检查 challenge | 无 |
| **B** | 架构确认（本文件） | A 通过 |
| **C** | 写 `AttestServer` + `AttestationBuilder` | B 确认 |
| **D** | 写 `attestation_client.py` + 改 `app_protocol.py` | C 可用 |
| **E** | 单测 | D |
| **F** | 真实注册验证 1 单 | E |

**A 未通过之前，不碰项目代码。**
