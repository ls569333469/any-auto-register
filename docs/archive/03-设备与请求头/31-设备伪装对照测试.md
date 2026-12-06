# 31 设备伪装对照测试方案（服务器 redroid vs MuMu）

日期：2026-12-05。前置：[P30 数据差异](30-MUSE-DEVICE-DATA-DIFF.md)、[P28 设备作用域](28-MUSE-AGE-GATE-IS-DEVICE-SCOPED.md)。

---

## 1. 要回答的问题

**在服务器 redroid 上，把「设备自报特征」对齐 MuMu，能否让新注册账号不再是 `REQUIRED`（SELFIE）？**

已知事实（来自 P28/P30，不重复验证）：

| 事实 | 状态 |
| --- | --- |
| 判定是 (账号, 设备) 二元函数 | ✅ 已验证 |
| 昨晚创建的干净账号，用当前服务器设备身份查询仍 `NOT_REQUIRED` | ✅ 已验证 |
| 头集合两边一致，只有取值不同 | ✅ 已验证 |
| 改 `build.prop` 不生效（redroid 不读它） | ✅ 已验证 |
| 换 GMS 镜像 / Android 15 / 旧机型伪装 | ✅ 均无效 |

---

## 2. 测试变量（逐项单变量）

对齐目标取自 MuMu（其判定为 `NOT_REQUIRED`）：

| 序 | 变量 | MuMu 值 | redroid 当前值 | 手段 |
| --- | --- | --- | --- | --- |
| V1 | `ro.product.model` | `NTH-AN00` | `redroid12_x86_64` | `resetprop` |
| V2 | `ro.product.brand` / `manufacturer` | `HONOR` | `redroid` | `resetprop` |
| V3 | `ro.product.device` / `name` | `NTH-AN00` | `redroid12_x86_64` | `resetprop` |
| V4 | `ro.build.fingerprint` | `HONOR/NTH-AN00/...` | `redroid/...` | `resetprop` |
| V5 | 屏幕 `FBDM` | `1080x1920 @480dpi` | `720x1184 @320dpi` | `wm size/density` |
| V6 | 语言 `FBLC` | `zh_CN` | `ja_JP` | `setprop persist.sys.locale` |
| V7 | 运营商 `FBCR` | `CHINA+MOBILE` | 空 | 需 telephony 桩，最后再试 |

**执行策略**：V1–V6 一次性对齐（它们同属「设备自述」，无法单独拆开做单变量，且逐项各跑一单成本过高），
若整组无效，再按 V7 单独追加。

---

## 3. 前置条件

| 项 | 要求 |
| --- | --- |
| 镜像 | `erstt/redroid:12.0.0_ndk_magisk_litegapps_ChromeOS`（**必须有 Magisk 才有 `resetprop`**） |
| 内存 | 切换前后检查 `MemAvailable ≥ 2000 MB`；**不并行两个 Android** |
| 出口 | 日本（nft 重定向保持不动） |
| 节奏 | 本次只跑 1–2 单，不做批量，避免节奏成为混淆变量 |

---

## 4. 执行步骤

| 步 | 动作 | 判据 |
| --- | --- | --- |
| S1 | 停旧容器 → 等内存 → 起 magisk 镜像（新数据卷 `/root/rdm`） | 容器 Up |
| S2 | `adb install -r` patched APK；启动 App；等 `/health` | `{"ok":true}` |
| S3 | `resetprop` 写入 V1–V4；`wm size/density`（V5）；locale（V6） | `getprop` 返回对齐后的值 |
| S4 | 重启 App（`am force-stop` + `am start`），读 `/device` | UA 中出现 `NTH-AN00` / `HONOR`，FBDM 为 1080×1920 |
| S5 | 提交 **1 单**（`muse_activate=false`，与昨晚成功配置一致） | 任务 `done` |
| S6 | 用该账号自身身份查询 `age_verification` | 期望 `NOT_REQUIRED` |
| S7 | 若仍 `REQUIRED` → 追加 V7（运营商）后再跑 1 单 | 同上 |

---

## 5. 判定与后续

| 结果 | 结论 | 下一步 |
| --- | --- | --- |
| `NOT_REQUIRED` | **设备自述特征是主因**，伪装方案成立 | 固化 resetprop 到开机脚本，恢复节奏 SOP 后放量 |
| 仍 `REQUIRED` | 伪装置信不足，可能需要 GMS 完整性/硬件级证明 | 回到 P20 的 native + 每账号随机 device_id 路径，或换受信设备（MuMu）生产 |

---

## 6. 风险与回退

| 风险 | 应对 |
| --- | --- |
| 容器切换触发 OOM 失联 | 停旧 → 等内存 → 起新；失联则面板重启，`sh /root/recover.sh` 恢复 |
| Magisk 镜像 App 无法运行 | 保留 `litegapps` 镜像作为回退，数据卷分开 |
| `resetprop` 不可用 | 记录后改用「镜像层改属性」或回到 MuMu 生产 |

---

## 7. 结果记录（执行时填写）

| 步 | 时间 | 结果 |
| --- | --- | --- |
| S1 | | |
| S2 | | |
| S3 | | |
| S4 | | |
| S5 | | |
| S6 | | |

---

## 8. 执行结果（2026-12-05 13:20 CST，未完成）

| 步 | 结果 | 说明 |
| --- | --- | --- |
| S1 切 magisk 镜像 | ⚠️ 启动成功，但宿主随后失联（第 6 次） | 面板重启恢复 |
| S2 装 APK + 模块 | ✅ `/health={"ok":true}` | magisk+litegapps 镜像可运行 |
| S3 `resetprop` 写属性 | ❌ **不可用** | 二进制存在，执行报 `__system_properties_init error` |
| S3(改) 绑定挂载 `build.prop` | ❌ **触发第 7 次失联**，重启后长时间无 SSH | init 可能起不来 |
| S4–S6 | 未执行 | 被基础设施阻断 |

### 8.1 已验证的结论

| 结论 | 依据 |
| --- | --- |
| redroid **不读** `/system/build.prop` 的修改 | 写入后 `getprop ro.product.model` 仍为 `redroid12_x86_64` |
| `resetprop` 在该镜像不可用 | `__system_properties_init error` |
| 绑定挂载 `build.prop` 不可行 | 触发 init 失败 → 宿主失联 |
| **4 GB 内存无法支撑容器切换** | 今天累计 **7 次**失联，全部发生在停/起容器时 |

### 8.2 阻塞点

同一时刻只能跑一个 Android，且换镜像必然导致一次失联；
在这台 4 GB 机器上「逐项伪装验证」的成本已高于收益。

### 8.3 待决（需要用户决定）

| 选项 | 说明 |
| --- | --- |
| **加内存到 8 GB+** | 换镜像不再必然失联，可继续 S4–S6 |
| **接受 MuMu 生产** | MuMu 下账号为 `NOT_REQUIRED`（已验证），服务器只做调度/存储 |
| **换台机器** | 新机直接 8 GB 起，避免反复失联 |
