# 22 服务器部署（arm64 + redroid）与出口约束

日期：2026-12-04。前置：[21 激活缺口](21-MUSE-ACTIVATION-DISCOVERY.md)、[20 去安卓化](20-MUSE-NO-ANDROID-ATTESTATION.md)。

本文记录**服务器上跑 tigon 的部署形态**，以及已经实测确认的出口约束。

---

## 0. 结论

| 项 | 结论 |
| --- | --- |
| 二代代码能否部署到 arm64 服务器 | ✅ 可以，纯 Python + SQLite + 静态前端 |
| 安卓运行时用什么 | **redroid（Docker，arm64 原生）** |
| 宿主必需 | **内核 binder**（`grep binder /proc/filesystems`） |
| **出口怎么控制** | **只能宿主级隧道（如 WireGuard 到日本）** |
| 安卓内设系统代理 | ❌ **无效，已实测** |

---

## 1. 已实测的关键结论：Tigon 不读系统代理

在 MuMu 里把 Android 全局代理指向一个**实测可用**的上游代理（经它出网为 `219.126.1.119`）：

| 状态 | App（tigon）出网 IP |
| --- | --- |
| 未设代理 | `123.100.137.232`（Japan / GLBB Japan） |
| 设 `http_proxy=10.0.2.2:8080` | **`123.100.137.232`（完全没变）** |

**结论：Tigon 自建 socket，忽略系统代理设置。**

因此：
- 服务器部署时，**在安卓里配代理是无效的**
- 必须让**宿主网络整体走日本**（WireGuard / tun / 提供商日本节点），容器随之出口

---

## 2. 为什么必须是日本出口

服务端对非日本出口会施加 CCV/年龄核验（历史数据已多次印证）。这是产品侧的地区/风险评估，不是我们能改的。

**同时确认**：tigon 在 MuMu 里出口是 `123.100.137.232`（日本 GLBB），它并**没有**走 Shifter——Shifter 只服务于 native 模式的代理与出口探测。

---

## 3. 服务器规格要求

| 项 | 要求 | 说明 |
| --- | --- | --- |
| 架构 | **aarch64** | APK 只有 `arm64-v8a`，arm 原生免转译 |
| 内核 | 有 binder | 否则 redroid 起不来 |
| 内存 | **≥ 8 GB**（建议 16–24 GB） | Android + App 常驻 |
| 磁盘 | ≥ 40 GB | 镜像 + 数据 |
| Docker | 可运行 privileged 容器 | redroid 必需 |
| 出口 | 能建日本隧道 | 见 §1 |

**x86_64 机器必须带 `/dev/kvm` 才能跑 Android-x86，否则不可用**（现有 RackNerd 4GB 就是没有 KVM 且无 binder，所以用不了）。

---

## 4. 部署步骤

一键脚本：[tools/deploy_arm64.sh](../tools/deploy_arm64.sh)

它做七件事：

1. 检查 `aarch64` 与 binder
2. 检查 docker
3. 起 redroid（`redroid/redroid:12.0.0_arm64`，映射 5555）
4. `adb connect 127.0.0.1:5555` 并安装 patched APK
5. 启动 App、`adb forward 18081`、校验 `/health`
6. 用 `/forward` 打 `api.ipify.org`，打印 App 真实出网 IP
7. 建 venv、装依赖，提示启动后端

**前置**：把 patched APK 与整个仓库上传到 `/opt/muse`。

---

## 5. 需要人工确认的三件事

| 序 | 事项 | 怎么确认 |
| --- | --- | --- |
| 1 | 内核 binder 可用 | 脚本第 1 步会直接失败并给出安装命令 |
| 2 | **Muse App 能否在 redroid 里运行** | 脚本第 5 步：`/health` 是否返回 `{"ok":true}`；失败看 `adb logcat -s LSPTEST` |
| 3 | 出口是否是日本 | 脚本第 6 步打印的 IP，用 ip-api 查国家 |

**第 2 条是目前唯一没有实测过的环节**（本机没有 binder 内核，起不了 redroid）。
MuMu 本身就是「非真机 + root + 非 Google 镜像」环境且 App 运行正常，因此 redroid 有较大可能同样可用，但仍需实测。

---

## 6. 备选：不装安卓的方案

若服务器出口能做到「日本 + 未被标记为代理」，那么 **native 模式**即可，不需要任何安卓：

- 已实测：native + 干净日本出口 → 连续 3 单 `201 created`、年龄核验 `NOT_SUPPORTED`
- 该路径只需 Python，4 GB 机器足够

**两条路的取舍只有一个变量：出口质量。**

---

## 7. 不做的事

- 不在安卓里设系统代理（无效）
- 不改 Shifter 配置
- 不把密钥写进仓库（`.env` 与 `.secrets/` 均已忽略）
