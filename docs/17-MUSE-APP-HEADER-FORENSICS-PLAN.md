# 17 Muse App 请求头取证方案

日期：2026-12-03。状态：方案待执行。目标是从真实 App 里拿到它实际发出的设备头，回答"Python 协议与 App 差在哪里"这个至今没有事实依据的问题。

## 1. 为什么需要这个方案

上一轮逆向与实测得到三条结论，它们共同指向同一件事：**我们从未见过 App 的真实请求**。

| 事实 | 来源 |
| --- | --- |
| 网页端 HAR 完整（muse.ai 96 条、muse3/4 各 246/275 条，89~207 条带明文） | 本轮复核 |
| **App 端 HAR 只有 1 条 CONNECT**（`beacons4.gvt2.com`），零明文 | `outputs/muse-registration-compare-2026-12-02/mumu-185616-original.har` |
| `muse5.ai.har` 是已登录会话（`/api/falco`、`/api/session`、`/api/auth/check`），**没有注册 POST** | 本轮复核 |
| 14 号文档的 App 端点全部来自 APK 静态反汇编，不是抓包 | 14 号 |

因此"Python 比 App 少了什么"这个问题，目前只有静态推断，**没有一份 App 真实请求样本**。本方案就是补这份样本。

## 2. 已验证的环境事实

| 项 | 值 |
| --- | --- |
| MuMu Android | 15（API 35），`ro.build.type=user` |
| ABI | `x86_64, arm64-v8a, x86` |
| root 方案 | **KernelSU**（`/data/adb/ksu/` 存在），`adb root` 后 `uid=0` |
| 模块系统 | `/data/adb/modules/` **为空**，没有 KernelSU 管理器 App |
| Zygisk | **未安装** |
| 已装 Meta 系 App | **只有 `com.facebook.aura`** |
| App 进程内存 | 1543 个 rw 段，堆规模过大 |

## 3. 四条取证路径与判断

| 路径 | 做法 | 需要安装 | 成本 | 成功率判断 |
| --- | --- | --- | --- | --- |
| **A 内存扫描** | root dump `/proc/<pid>/mem` 搜 `X-FB-Device-ID` | 无 | 低 | **已评估为不可行**：1543 个 rw 段，堆上百 MB，逐段 dump 收益不确定 |
| **B 证书绕过抓包** | 系统 CA + 禁用 pinning，再用 Reqable 抓 | KSU 管理器、ZygiskNext、LSPosed、TrustMe 类模块、CA 证书、抓包 App | 中 | 中——取决于 App 是否走标准 TLS；若走 Noise 则无效 |
| **C LSPosed 自定义 hook** | hook `DeviceIdentifiersHelper.getHeaderValues()` 直接打印返回值 | 同 B（去掉抓包 App），另需自写模块 | 高 | **高**——不依赖传输层，绕过 TLS 问题 |
| D Frida | 注入 arm64 进程 | frida-server | 中 | 低——MuMu 是 x86_64 + arm64 bridge，注入风险高 |

**推荐顺序：先 B（验证是否标准 TLS），再 C（无论 B 成败，C 都能拿到事实）。**

理由：B 只用一个现成模块就能判断"能不能抓"，成本低于 C；而 C 是唯一能确定拿到头的手段。

## 4. 安装清单

### 阶段 B1：root 管理面（必须先做）

| # | 组件 | 来源 | 作用 | 是否可逆 |
| --- | --- | --- | --- | --- |
| 1 | **KernelSU 管理器 APK** | github.com/tiann/KernelSU/releases（匹配当前内核版本） | 管理模块、授权 root | 是，卸载即可 |

没有管理器就无法安装后续模块，所以这是第一步。安装后需确认：模块页能打开、当前内核版本与 App 匹配。

### 阶段 B2：模块运行环境

| # | 组件 | 来源 | 作用 | 风险 |
| --- | --- | --- | --- | --- |
| 2 | **ZygiskNext**（模块 zip） | github.com/Dr-TSNG/ZygiskNext/releases | 为 KernelSU 提供 Zygisk 环境，LSPosed 的前置 | 内核不支持时模块无效，可能导致 zygote 重启 |
| 3 | **LSPosed（Zygisk 版）** | github.com/LSPosed/LSPosed/releases | Xposed 框架，用于加载 hook 模块 | 装错版本会导致系统起不来 |
| 4 | **TrustMeAlready / JustTrustMe** | 开源 Xposed 模块 | 禁用 App 的证书校验 | 仅对走标准 TLS 的请求有效 |

### 阶段 B3：抓包侧

| # | 组件 | 来源 | 作用 |
| --- | --- | --- | --- |
| 5 | **Reqable 或 HttpCanary**（Android 端） | 各自官网 | 抓 App 流量 |
| 6 | **系统 CA 证书** | 抓包 App 导出 | 让系统信任抓包工具的证书 |
| 7 | CA 证书装到系统区 | `adb root` 后写入 `/system/etc/security/cacerts/` | Android 7+ 用户证书对 App 无效，必须装系统区 |

### 阶段 C：自定义 hook 模块（B 完成后按结果决定）

| # | 组件 | 来源 | 作用 |
| --- | --- | --- | --- |
| 8 | **Xposed API jar** | LSPosed 提供的 api-82.jar | 编译模块 |
| 9 | **自写 hook 模块** | 本地编译（build-tools 35 已在隔离运行时内） | hook `DeviceIdentifiersHelper.getHeaderValues()`，把六个头打到 logcat |

hook 点已从 APK 定位：

```
com.facebook.aura.auth.deviceid.tigon.DeviceIdentifiersHelper.getHeaderValues()
com.facebook.aura.auth.deviceid.tigon.DeviceIdentifiersNativeProvider
```

## 5. 风险与回滚

| 风险 | 处置 |
| --- | --- |
| 装模块后系统起不来 | `adb root` 后 `rm -rf /data/adb/modules/<模块名>`，重启 |
| ZygiskNext 与内核不兼容 | 移除模块即可，不残留 |
| 抓包工具影响 App 联网 | 只在上网时启用，验证完关闭 |
| 影响现有 Muse 账号 | 全程不清理 App 数据、不退出账号；模块层改动不影响 App 数据 |
| `adb root` 改变设备状态 | `adb unroot` 可恢复普通 shell |

**回滚总原则**：所有改动都在 `/data/adb/modules/` 和系统证书目录，删掉即可恢复；App 数据目录不动。

## 6. 验收标准

| 阶段 | 通过条件 |
| --- | --- |
| B1 | KernelSU 管理器能打开、模块页可用、显示当前内核版本 |
| B2 | LSPosed 状态显示"已激活"，能作用域勾选 `com.facebook.aura` |
| B（抓包） | 用 Reqable 抓到 `hatch-api` 或 `muse.ai` 的**明文请求头**；若仍只有 CONNECT，记录为"非标准 TLS" |
| C（hook） | logcat 里出现 `X-FB-Device-ID` / `X-ANDROID-ID` / `X-Meta-USDID` 及其值 |
| 最终 | 形成 App 真实请求头清单，与 Python 协议请求逐项对比，给出"差在哪"的事实结论 |

## 7. 与既有结论的关系

本方案不改变 16 号的运行方案，也不改变"Android App 操作模式可用"这一结论。它只服务于一个问题：**解释 403**。

需要注意的反向证据：App 在 MuMu 里（只有 Muse、USDID 跨应用链断裂）连续 10 次注册成功 7 次。若服务端把"缺 USDID"当硬拒绝条件，这 7 次不可能成功。因此本方案的预期结论可能是「**403 与设备头无关**」——这同样是有价值的结果，能直接关掉"补头救协议"这条路。

## 8. 不做什么

- 不修改 App 的签名、不重打包 APK
- 不伪造设备身份写入系统（只读取，不注入假值）
- 不清理 MuMu 或现有账号数据
- 不在有在途注册时切换模块状态
