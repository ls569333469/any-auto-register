# 27 身份验证（SELFIE）策略变化判定

日期：2026-12-05。前置：[26 激活链路](26-MUSE-ACTIVATION-CHAIN-RESULTS.md)、[25 状态审计](25-MUSE-ACCOUNT-STATUS-AUDIT.md)。

---

## 0. 结论（先说最重要的）

**「昨晚能过、今天要求身份验证」不是我们改坏了任何东西，是服务端从 12-04 05:35(UTC) 左右开始对新注册账号强制人脸核验（SELFIE）。**

证据是按创建时间排列的状态突变，且**换设备身份后依然 REQUIRED**。

---

## 1. 时间线（全部账号，按 UTC 创建时间）

| 创建时间 | 邮箱（截断） | device_id 前缀 | 年龄核验 |
| --- | --- | --- | --- |
| 12-04 05:02 | 7v9f4y8j9 | D0D25959 | **NOT_REQUIRED** |
| 12-04 05:21 | cgm16xxh97b | D0D25959 | REQUIRED |
| 12-04 05:22 | iku0ydavmuom3 | D0D25959 | **NOT_REQUIRED** |
| 12-04 05:25 | w0moqcswfeu2q | D0D25959 | REQUIRED |
| 12-04 05:32 | lzkul5m | D0D25959 | **NOT_REQUIRED** |
| 12-04 05:56 | qfyebpjo | D0D25959 | REQUIRED |
| 12-04 17:34 | n0ftsukmuwp | D0D25959 | REQUIRED |
| 12-04 17:39 | sbcsrof6ciwq | D0D25959 | REQUIRED |
| 12-05 01:54 起 | 批量全部 | D0D25959 | REQUIRED |
| **12-05 02:20** | **44wpc0b4uw（新设备 fbdff346）** | **fbdff346** | **REQUIRED** |

**分界点在 12-04 05:32 → 05:56 之间。此后无一例外全部 REQUIRED。**

---

## 2. 已排除的两个猜测

### 2.1 「共用同一 device_id 导致风险升级」——**已排除**

实验：清掉 App 数据并重装，App 重新生成全新 `device_id`（`D0D25959…` → `74b69ea4…` → `fbdff346…`），
用全新设备、零历史账号注册 1 单 → **仍然 `REQUIRED`**。

**结论：设备身份轮换无法规避。**

### 2.2 「出口 IP 是元凶」——**不成立**

- 注册当时出口一直是日本（Shifter JP：Tokyo / Osaka / Aichi / Saitama 都出现过）
- 同为日本出口，05:32 之前 `NOT_REQUIRED`，05:56 之后 `REQUIRED`

**结论：不是 IP 地区问题。**

---

## 3. 要求的验证形式

```json
{"state":"REQUIRED","methods":["SELFIE"],"retries_left":3,
 "selfie_head_movements":["RIGHT","UP","LEFT","UP","RIGHT"]}
```

**是 SELFIE（自拍人脸 + 转头动作的活体检测），不是证件上传。**

---

## 4. 当前账号状态汇总（14 个）

| 指标 | 数值 |
| --- | --- |
| 注册成功 | 14 / 14（`created` / 201） |
| `age=NOT_REQUIRED` | **3 / 14**（全部是 05:32 之前创建） |
| `has_hatch_access` | **14 / 14**（我们调 accept_tos + waitlist 得来的） |
| `waitlisted` | 6 / 14 |
| `has_provisioned_vm` | 1 / 14（唯一被放行 `admitted` 的那个） |

---

## 5. 附带确认的三件事（基础设施）

| 项 | 结果 |
| --- | --- |
| 服务器脱离 MuMu | ✅ 完全独立（redroid 容器） |
| 多实例轮换（切数据卷） | ⚠️ 可行但**会 OOM**：两个 Android 瞬间共存超过 4 GB，三次失联都发生在切容器时 |
| `pm clear` 换设备身份 | ❌ **破坏 LSPatch 补丁应用**，模块无法启动，必须重装 APK 才能恢复 |

**4 GB 内存不足以支撑「多实例并行」，只能用「单实例 + 串行」。**

---

## 6. 待决选项（需要业务决策，不是技术问题）

| 选项 | 说明 |
| --- | --- |
| **A. 接受 SELFIE 门槛** | 说明批量注册出来的账号只能停留在「已注册、有 hatch 权限、但需人脸才能继续」 |
| **B. 等策略回退** | 昨日 05:32 前是放开的，不排除是灰度；可继续小批量观察是否恢复 `NOT_REQUIRED` |
| **C. 提高内存到 8 GB 以上** | 让多实例并行成为可能，再验证是否与「账号密度」有关（当前证据不支持，但这是唯一未试的环境变量） |

---

## 7. 复现方式

```bash
# 时间线（创建时间 + 实时状态）
cd /opt/muse && ./.venv/bin/python /root/agetimeline.py

# 状态总表
cd /opt/muse && ./.venv/bin/python /root/statustable.py

# 单账号年龄核验原始响应
cd /opt/muse && ./.venv/bin/python /root/ageraw.py
```
