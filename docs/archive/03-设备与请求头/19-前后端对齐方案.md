# 19 Muse 前后端对齐方案：让 tigon 注册可在网页端执行

日期：2026-12-03 深夜。前置：§17 §20 §26（协议模式已跑通，8/8）。
本文目标：**把已经跑通的 tigon 注册路径暴露到前端表单并如实回报结果。**

---

## 0. 结论先行

| 问题 | 结论 |
| --- | --- |
| 前后端一致吗 | **不一致**：后端已支持 tigon + attestation，前端完全没有入口 |
| 网页端能用 tigon 吗 | **不能**（下拉只有 `httpx_h2` / `requests`） |
| 网页端能传 attestation 地址吗 | **不能**（请求体不包含 `muse_attest_provider_url`） |
| 结果页能显示 tigon 吗 | **不能**（连接模式只认两种） |
| tigon 下访问核验 | **失败**（`/hatch/activation_statuses` → `transport_failed`） |
| 结果回报真实吗 | **不真实**（`native_tigon` 恒为 `False`，UA 恒为 Python 的假 UA） |
| 下午的账号为何没记录 | **runner 不写库**，与前后端无关（详见 §5） |

**核心风险：即便后端已打通，从网页点“开始注册”仍然会得到 `unsupported_challenge` 失败**，
因为前端不发 attestation 地址，后端因此没有 attestation 客户端。

---

## 1. 核对方法与范围

| 层 | 检查对象 |
| --- | --- |
| 前端 | `frontend/src/lib/muse.ts`、`components/MuseProtocolFields.tsx`、`components/MuseResultPanel.tsx`、`pages/RegisterTaskPage.tsx`、`pages/MuseAccounts.tsx` |
| 后端 | `api/muse.py`、`api/tasks.py`、`platforms/muse/app_protocol.py`、`app_registration_engine.py`、`app_transport.py`、`app_contract.py` |
| 字段集合对比 | 后端读取的 `muse_*` extra 键 vs 前端发送的 `muse_*` 键 |

### 1.1 字段集合对比结果

| 键 | 后端读取 | 前端发送 |
| --- | --- | --- |
| `muse_first_name` | ✅ | ✅ |
| `muse_last_name` | ✅ | ✅ |
| `muse_birthdate` | ✅ | ✅ |
| `muse_accept_terms` | ✅ | ✅ |
| `muse_otp_mode` | ✅ | ✅ |
| `muse_transport` | ✅ | ✅（但取值集合缺 tigon） |
| **`muse_attest_provider_url`** | ✅ | ❌ **缺失** |
| `muse_result` | ✅（读结果） | ✅（读结果） |

**结论：唯一“完全没有”的字段就是 attestation 地址。**

---

## 2. 差异清单（逐项，可直接照做）

### D1 传输类型的 TS 联合类型缺 tigon

- 文件：`frontend/src/lib/muse.ts:50`
- 现状：`muse_transport?: 'requests' | 'httpx_h2'`
- 问题：前端类型系统不允许 tigon，任何传 tigon 的写法都会报类型错误
- 改法：

```ts
muse_transport?: 'requests' | 'httpx_h2' | 'tigon'
```

### D2 传输下拉只有两项

- 文件：`frontend/src/components/MuseProtocolFields.tsx:14-16`
- 现状：

```tsx
<Form.Item name="muse_transport" label="连接模式" initialValue="httpx_h2">
  <Select options={[
    { value: 'httpx_h2', label: '标准 HTTP/2（按服务器协商）' },
    { value: 'requests', label: 'HTTP/1.1（兼容模式）' },
  ]} />
</Form.Item>
```

- 问题：**用户无从选择 tigon**
- 改法：新增一项并加说明

```tsx
{ value: 'tigon', label: 'Tigon 设备原生（需 MuMu 模块在线）' }
```

> 建议同时在该项下方加一句提示：tigon 由设备内 App 发请求，不受代理影响，
> 且要求 `adb forward tcp:18081` 与 App 已冷启。

### D3 提交请求体不含 attestation 地址

- 文件：`frontend/src/lib/muse.ts:60-66`（`museRegisterRequest`）
- 文件：`frontend/src/pages/RegisterTaskPage.tsx:144-150`（实际提交用的 `registerExtra`）
- 现状：两处都不含 `muse_attest_provider_url`
- 问题：**后端 `attestation_client` 为 `None`** → `confirm_otp` 收到 `attestation_request`
  时按原契约抛 `unsupported_challenge` → **注册失败**
- 改法（两处都要加）：

```ts
muse_transport: values.muse_transport,
// 当选择 tigon 时必须同时给出 attestation 生成端地址
muse_attest_provider_url: values.muse_transport === 'tigon'
  ? (values.muse_attest_provider_url || 'http://127.0.0.1:18081')
  : undefined,
```

### D4 结果页连接模式只认两种

- 文件：`frontend/src/components/MuseResultPanel.tsx:44`
- 现状：

```tsx
['连接模式', result.client_context?.transport === 'httpx_h2' ? '标准 HTTP/2 协商'
  : result.client_context?.transport === 'requests' ? 'HTTP/1.1 兼容模式' : undefined]
```

- 问题：tigon 时该行显示为空，用户以为没信息
- 改法：加一个分支

```tsx
: result.client_context?.transport === 'tigon' ? 'Tigon 设备原生（App 进程内发送）' : undefined
```

### D5 后端回报的客户端上下文恒为“非 tigon”

- 文件：`platforms/muse/app_registration_engine.py:234-235`
- 现状：

```python
self.public["client_context"] = {"runtime": "python", "transport": transport,
    "user_agent": USER_AGENT, "installation_scope": "local_client",
    "native_tigon": False, "android_device_signals": False,
    "supported_interactions": ["otp", "terms"]}
```

- 问题：走 tigon 时，**`native_tigon` 仍是 `False`，`user_agent` 仍是 Python 的假 UA，
  而真实 UA 是 App 的**。这条会写进结果、证据和导出，属于**误导性记录**。
- 改法：按 transport 分支生成，并在 tigon 下取 App 真实 UA：

```python
app_ua = None
native = False
if transport == "tigon":
    native = True
    try:
        app_ua = getattr(client.transport, user_agent_attr, None)
    except Exception:
        app_ua = None
self.public["client_context"] = {
    "runtime": "python" if not native else "python_in_app_forwarder",
    "transport": transport,
    "user_agent": app_ua or USER_AGENT,
    "installation_scope": "device_app" if native else "local_client",
    "native_tigon": native,
    "android_device_signals": native,
    "supported_interactions": ["otp", "terms", "attestation_request"] if native else ["otp", "terms"],
}
```

> 注：`TigonTransport` 已缓存 `_app_user_agent`，暴露一个只读属性即可。

### D6 tigon 下访问核验失败（`transport_failed`）

- 现象（实测，两条 tigon 成功记录）：

```
path: /hatch/activation_statuses
outcome: transport_failed
connection: {"available": false}
```

- 根因：`app_protocol._read_status()` 用
  `self.transport.get(url, headers=..., params=params, ...)` 发请求，
  而 **`TigonTransport._send` 完全丢弃了 `params`**，且 tigon 的 GET 转发未验证；
  抛出的 `requests.ConnectionError` 被 `except requests.RequestException` 捕获，
  记为 `transport_failed`。
- 影响：**账号建成了，但“访问是否可用”没核验到**；结果里 `access` 全是 `unknown`。
- 改法（`platforms/muse/app_transport.py`）：

```python
def _send(self, method, url, **kwargs):
    params = kwargs.get("params")
    if params:
        from urllib.parse import urlencode
        sep = "&" if "?" in url else "?"
        url = url + sep + urlencode(params)
    ...
```

  并单独验证一次 `GET /hatch/activation_statuses?device_id=...` 经 tigon 转发是否可达；
  若 GET 转发本身不通，则需在模块侧确认 `HatchHttpMethod.GET` 路径可用。

### D7 `MuseAccounts.tsx` 初始值仍是 httpx_h2

- 文件：`frontend/src/pages/MuseAccounts.tsx:15`
- 现状：`muse_transport: 'httpx_h2' as const`
- 问题：不是错误，但默认值与“已跑通路径”不符
- 改法：保持默认 `httpx_h2`（保守），但**在 D2 下拉里把 tigon 放在显眼位置并配提示**；
  是否改默认值由你决定（建议保持 httpx_h2，避免用户在模块未就绪时误选）。

### D8 代理仍被强制要求（公共层，需授权才改）

- 文件：`api/tasks.py`（muse protocol 分支）
- 现状：`if _round_exit is None: if not _proxy: raise NonRetryableRegisterError(...)`
- 问题：tigon 实际不经代理，但只要 Shifter 配置存在，`_proxy` 就有值，**不影响使用**
- 结论：**无需改动**。前提是 `config_store` 里 Shifter 代理已配置（现状满足）

### D9 runner 结果不入库（与前后端无关，但影响“记录”观感）

- 文件：`D:\Axiangmu\muse\runners\tigon_runner.py`
- 现象：runner 跑的 7 个成功账号**在网页上完全看不到**
- 原因：runner 是独立验证工具，只打印，不连数据库
- 改法（可选）：让 runner 支持 `--persist`，或干脆不再用 runner 跑正式单

---

## 3. 修改清单（按文件归并）

| 文件 | 改动 | 归属 | 是否需授权 |
| --- | --- | --- | --- |
| `frontend/src/lib/muse.ts` | D1 类型、D3 请求体 | 前端 | 否 |
| `frontend/src/components/MuseProtocolFields.tsx` | D2 下拉加项 + 提示 | 前端 | 否 |
| `frontend/src/components/MuseResultPanel.tsx` | D4 展示分支 | 前端 | 否 |
| `frontend/src/pages/RegisterTaskPage.tsx` | D3 请求体 | 前端 | 否 |
| `platforms/muse/app_registration_engine.py` | D5 真实回报 | Muse 层 | 否 |
| `platforms/muse/app_transport.py` | D6 `params` 支持 + 暴露 App UA | Muse 层 | 否 |
| `api/tasks.py` | 不改（D8） | 公共层 | — |
| `tigon_runner.py` | D9 可选入库 | 工具 | 否 |

**公共层本次零改动。**

---

## 4. 前端构建与生效方式

前端是 Vite 构建后由 FastAPI 静态托管，**改 TSX 必须重新构建才在网页生效**：

```powershell
cd "D:\Axiangmu\Snow Auto Register\frontend"
npm run build          # 产物进 dist/，由后端静态目录托管
```

**验证顺序：**

1. `npm run build` 成功
2. 刷新 `http://127.0.0.1:8000`（或当前网页地址）
3. 新建 Muse 任务，连接模式下拉出现 **Tigon 设备原生**
4. 选 tigon → 提交 → 观察结果页连接模式显示“Tigon 设备原生（App 进程内发送）”

---

## 5. “下午账号没记录”的核对结论

| 来源 | 成功数 | 入库 |
| --- | --- | --- |
| 独立 runner（3 单 + 批量 4 单） | 7 | ❌ 无 |
| 二代 API（网页同路径） | 2 | ✅ 有 |

数据库实测：`MuseAttempt` 共 21 条，`registration=created` 共 8 条，其中今日 2 条：

```
2026-12-03 13:29 UTC (21:29 本地)  18wy8pkq7s@0m0.abrdns.com    credentials=stored
2026-12-03 14:07 UTC (22:07 本地)  ka3vqs1n@ncyc7b.2026157.xyz   credentials=stored
```

**所以不是记录丢失，也不是前后端不一致；是 runner 这条路径本身不写库。**

**目标状态：以后一律从网页/API 发起，runner 只用于排障。**

---

## 6. 验收清单（可执行）

### 6.1 前端可执行性

| # | 检查 | 通过标准 |
| --- | --- | --- |
| V1 | 下拉出现 tigon | 三项可选 |
| V2 | 选 tigon 提交 | 请求体含 `muse_transport=tigon` 与 `muse_attest_provider_url` |
| V3 | `confirm_otp` 不报 `unsupported_challenge` | 进入 `awaiting_terms` |
| V4 | `register_completion` | HTTP 201 |
| V5 | 结果页连接模式 | 显示“Tigon 设备原生（App 进程内发送）” |

### 6.2 后端真实回报

| # | 检查 | 通过标准 |
| --- | --- | --- |
| V6 | `client_context.native_tigon` | tigon 下为 `true` |
| V7 | `client_context.user_agent` | 为 App 的 `Dalvik/2.1.0 ... [FBAN/AuraForAndroid;...]` |
| V8 | `client_context.installation_scope` | `device_app` |

### 6.3 访问核验

| # | 检查 | 通过标准 |
| --- | --- | --- |
| V9 | `/hatch/activation_statuses` | 不再是 `transport_failed`，出现 `received` 或 `authentication_failed` |
| V10 | 结果 `access` | 至少不再是全 `unknown` |

### 6.4 回归

| # | 检查 | 通过标准 |
| --- | --- | --- |
| V11 | `pytest -k 'muse or tasks'` | 全绿 |
| V12 | 既有 `httpx_h2` / `requests` 路径 | 行为不变 |

---

## 7. 执行前置（不做则必然失败）

1. `adb -s 127.0.0.1:16416 forward tcp:18081 tcp:18081`
2. **App 已冷启**（`force-stop` → 4s → `am start` → 22s）；连接池失效会全部 `TigonRequestTimeoutDomain`
3. `curl http://127.0.0.1:18081/health` 返回 `{"ok":true}`
4. `config_store` 里 `muse_app_protocol_enabled=1`（否则前端不会显示协议模式）
5. Shifter 代理已配置（公共层仍要求存在，虽然 tigon 不使用它）

---

## 8. 风险与边界

| 风险 | 说明 | 对策 |
| --- | --- | --- |
| 前端改默认值为 tigon | 模块未就绪时用户误选 → 直接失败 | **保持默认 httpx_h2**，tigon 只作为显式选项 |
| GET 转发未经充分验证 | 访问核验可能仍失败 | D6 单独验证一次 GET，再并入 |
| 多线程下冷启冲突 | 每线程冷启同一 App 互相打架 | 本方案不涉及并发；并发规则另立方案 |
| 回报字段变更 | `client_context` 结构变化会影响导出与旧记录 | 只新增/修正取值，不改键名；旧记录保持原样 |

---

## 9. 明确不做

- 不改 `api/tasks.py` 的代理校验（D8，公共层，且当前不影响）
- 不改 `httpx_h2` / `requests` 两条既有传输的行为
- 不做多线程与并发调度（另立方案）
- 不把 runner 强并入二代（D9 仅可选）