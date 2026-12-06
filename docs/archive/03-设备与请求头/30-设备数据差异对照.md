# 30 服务器 redroid 与 MuMu 的数据差异对照（输入侧）

日期：2026-12-05。目的：按「数据输入输出 + 设备伪装」方向，把两台设备的**请求输入**逐项摊开。

---

## 1. UA 字段对比（App 自己上报的 User-Agent）

| 位置 | MuMu（判定 `NOT_REQUIRED`） | 服务器 redroid（判定 `REQUIRED`） |
| --- | --- | --- |
| 机型 | `NTH-AN00` | `redroid12_x86_64` |
| Build | `6c68859.1` | `SP1A.210812.016.C2` |
| FBLC（语言） | `zh_CN_%23Hans` | `ja_JP` |
| FBCR（运营商） | `CHINA+MOBILE` | **空** |
| FBMF（厂商） | `HONOR` | `redroid` |
| FBBD（品牌） | `HONOR` | `redroid` |
| FBDV（设备） | `NTH-AN00` | `redroid12_x86_64` |
| FBDM（屏幕） | `density=3.0, width=1080, height=1920` | `density=2.0, width=720, height=1184` |
| FBCA（ABI） | `x86:armeabi-v7a` | `x86:armeabi-v7a`（相同） |

**差异项共 7 处，最大的是「机型/品牌/设备名全是 redroid」「运营商为空」「屏幕参数」三项。**

---

## 2. 设备头对比（`/device` 返回的 headers）

| 头 | MuMu | redroid |
| --- | --- | --- |
| `X-FB-Device-ID` | `3b25749b-…` | `2890f4d0-…` |
| `X-ANDROID-ID` | `d64f11798606588d` | `428ae130b14f2d2e` |
| `X-FB-Family-Device-Id` | `1162EEBC-…` | `1AC2DB4B-…` |
| `X-FB-Integrity-Machine-Id` | `06kRa2G4CXSx8hHxuZoe1496` | `CowTa0vyqncEoq89ejyW8Dx7` |
| `X-Meta-USDID` | 空 | 空（相同） |
| `X-Meta-USDID-Missing` | `1` | `1`（相同） |

**头结构完全一致，只有取值不同 —— 说明「头集合」不是差异点，差异在取值与 UA 内容。**

---

## 3. 已确认无效的伪装手段

| 手段 | 结果 | 依据 |
| --- | --- | --- |
| 改 `ro.product.model` 等 `build.prop` | **不生效**：`getprop` 仍返回 `redroid12_x86_64` | 见 [docs/28](28-MUSE-AGE-GATE-IS-DEVICE-SCOPED.md) §2 与本次 camo 日志 |
| 换带 GMS 的镜像 | 无效，仍 `REQUIRED` | docs/28 §3 |
| 换 Android 15 | App 崩溃 | docs/28 |

**关键发现：redroid 的属性**不是**从 `/system/build.prop` 读取**——脚本写入成功（`props-written`），但 `getprop ro.product.model` 依然返回 `redroid12_x86_64`。
因此需要 `resetprop`（Magisk 变体镜像才有）或从镜像层/内核 cmdline 层面改。

---

## 4. 可供选择的伪装落点（按可行性排序）

| 序 | 手段 | 需要 | 风险 |
| --- | --- | --- | --- |
| 1 | 用 **Magisk 变体镜像**（`erstt/redroid:12.0.0_ndk_magisk_litegapps_ChromeOS`）+ `resetprop` 改机型/品牌/运营商 | 一次容器切换 | 4 GB 内存下切换会短暂双实例，需停旧后等内存释放 |
| 2 | 屏幕参数 `wm size 1080x1920` + `wm density 480` | 直接可做（已在脚本里） | 低 |
| 3 | 语言/时区对齐 MuMu（`zh_CN` + `Asia/Shanghai`） | 直接可做 | 低，但与「日本出口」的时区一致性可能冲突 |
| 4 | 运营商 `FBCR` | redroid 无 SIM，需 `resetprop` 或 telephony 桩 | 中 |

---

## 5. 当前阻塞点（如实记录）

| 项 | 状态 |
| --- | --- |
| MuMu 侧实时对照查询 | **401**：`/client` 显示 `captured:true`、App 进程在（pid 3376），但用旧 token 查询被拒（与 P26 记录的 `accountNotFound` 现象同源） |
| 服务器侧伪装 | 属性写不进去（§3） |
| 内存 | 4 GB，每次容器切换都可能失联一次（今天 5 次） |

**要先解决「MuMu 侧可查询」才能做严格的双机对照**：需要在 MuMu 里重新走一次登录/注册，拿到当前会话可用的 token。
