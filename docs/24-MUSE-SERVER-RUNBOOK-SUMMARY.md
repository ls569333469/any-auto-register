# 24 服务器端 Muse 自动注册跑通总结

日期：2026-12-04。前置：[23 服务器部署执行方案](23-MUSE-SERVER-DEPLOY-EXECUTION.md)、[22 服务器部署](22-MUSE-SERVER-ARM64-DEPLOY.md)。

---

## 0. 结论

**服务器端（美国 RackNerd 4 GB KVM）已经跑通 Muse 自动注册，且连续 4 单均未被要求年龄核验。**

| 项 | 结果 |
| --- | --- |
| 后端部署 | ✅ `/opt/muse` + systemd `muse-register` |
| 安卓运行时 | ✅ redroid Android 12（Docker，宿主内核 binder） |
| patched APK + 模块 | ✅ `/health={"ok":true}` |
| 出口 | ✅ 宿主层 nft + redsocks → Shifter 日本出口 |
| 注册结果 | ✅ **连续 4 单 `created` / HTTP 201** |
| 年龄核验 | ✅ **连续 4 单 `not_required`** |

---

## 1. 最终架构

```
[本机 Windows]
   └─ Shifter CONNECT 隧道（SSH 到服务器）

[服务器 racknerd-29db000 / 107.172.131.101 / Ubuntu 24.04]
   ├─ systemd: muse-runtime（开机自恢复）
   │    ├─ modprobe binder_linux / nft_redir / nft_nat
   │    ├─ docker: redroid Android 12（--network host）
   │    ├─ nft OUTPUT 重定向（仅 80/443）→ 127.0.0.1:12345
   │    └─ 安卓时区 Asia/Tokyo / 语言 ja-JP
   ├─ systemd: muse-register（二代后端，:8000）
   ├─ redsocks: http-connect → Shifter JP
   └─ adb forward 18081 → LSPatch 模块
```

**请求路径**：后端 → 模块 `/forward` → 设备内 App → 宿主网络 → redsocks → Shifter JP → Meta

---

## 2. 验证结果矩阵（同一台设备、同一份代码）

| 单号 | 任务 ID | 设备时区 | App 出口 | 开户 | 年龄核验 |
| --- | --- | --- | --- | --- | --- |
| T1 | `task_1796360516603` | UTC（默认） | JP `126.48.31.3` | created | ❌ `conflict`（`geo_access=restricted`） |
| T2 | `task_1796361673159` | **JST** | US `107.172.131.101` | created | ✅ `not_required` |
| T3 | `task_1796361727299` | JST | JP `42.126.148.191` | created | ✅ `not_required` |
| T4 | `task_1796361930649` | JST | JP | created | ✅ `not_required` |
| T5 | `task_1796362347991` | JST | JP | created | ✅ `not_required` |

**T1 → T2 之间只改了一件事：设备时区/语言改成 `Asia/Tokyo` / `ja-JP`。**

**注意**：T2 的出口是美国却仍 `not_required`，说明本样本里**决定年龄核验的是设备时区而非出口 IP**；
但出口仍应保持日本，因为那是产品侧的地区合规要求，不能拿来试。

---

## 3. 踩过的坑（每条都对应一次真实故障）

| 序 | 坑 | 现象 | 正确做法 |
| --- | --- | --- | --- |
| 1 | Android 15 镜像 | `ClassNotFoundException: AuraApplication`，App 秒退 | 必须用 **Android 12** 镜像（`erstt/redroid:12.0.0_ndk_ChromeOS`） |
| 2 | x86_64 缺 ARM 转译 | arm64 APK 装不上/跑不起来 | 选带 **NDK/ARM 转译**的镜像；`abilist` 要含 `arm64-v8a` |
| 3 | 安卓系统代理 | 设了 `http_proxy`，App 出口 IP 纹丝不动 | Tigon 不读系统代理，必须在**宿主层**做重定向 |
| 4 | `nft_redir` 未加载 | `Could not process rule: No such file or directory` | `modprobe nft_redir`，并写入 `/etc/modules-load.d` |
| 5 | **全量 TCP 重定向** | sshd 回包被劫持 → 22 端口失联（Shifter 返回 **504**） | **只重定向 80/443**，放行 22/53/回环/Shifter；出事只能面板重启 |
| 6 | Shifter API 被套娃 | `Shifter usage request failed: RemoteDisconnected` | 放行 `shifter.io` 的 IP（本次 `208.91.111.227:443`） |
| 7 | nft 花括号集合被 shell 吃掉 | `tcp dport { 80, 443 }` 静默失效 | 写**两条独立规则** |
| 8 | 私有仓库无法 clone | 服务器无 token | 本机 `git archive main` 导出等价树再上传 |
| 9 | `python3.12-venv` 缺失 | `venv` 创建失败 | 先 `apt install python3.12-venv` |
| 10 | Shifter 隧道偶发抖动 | `Error reading SSH protocol banner` | 执行器加**4 次重试**；必要时面板重启 |

---

## 4. 运维手册（重启后如何恢复）

```bash
# 一键恢复（幂等）
systemctl start muse-runtime

# 或手动
sh /root/setup_runtime.sh

# 检查
systemctl is-active muse-runtime muse-register
curl -s http://127.0.0.1:18081/health        # {"ok":true}
curl -s https://api.ipify.org                # 应为日本 IP
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/api/platforms   # 200
```

**已注册的开机自启：**

| 单元 | 作用 |
| --- | --- |
| `muse-runtime.service` | binder 模块 → redroid → nft 重定向 → 日本时区 → 模块健康 |
| `muse-register.service` | 二代后端（:8000） |

---

## 5. 关键配置位置

| 项 | 位置 |
| --- | --- |
| 源码 | `/opt/muse`（`git archive main` + `static/` 构建产物） |
| 依赖清单 | `/opt/muse/req-deploy.txt`（跳过 playwright/patchright/camoufox/pyinstaller） |
| Redis 无关 | 本项目不用 Redis |
| redsocks 配置 | `/etc/redsocks.conf`（http-connect + Shifter 认证） |
| nft 表 | `table ip musenat`（运行时，由 `muse-runtime` 重建） |
| 内核模块 | `/etc/modules-load.d/muse.conf` |
| 后端配置 | `/opt/muse/.env` + SQLite `configs` 表（117 条） |
| 日志 | `/opt/muse/logs/backend.log`、`backend.err.log` |

---

## 6. 尚未解决 / 已知限制

| 项 | 说明 |
| --- | --- |
| **waitlist = unknown** | 账号可注册，但未加入候补名单；`activation=incomplete`、`terms=not_accepted`（引擎默认不自动激活，需开 `muse_activate`） |
| 内存 4 GB | redroid ≈1.5–2 GB + 后端；长期跑建议 8 GB 起 |
| 观测体未留存 | `access_observations` 里 `body=None`，无法回看服务端返回的地区字段，建议后续补 |
| 出口 IP 由 Shifter 池分配 | 每次连接可能不同城市（Tokyo/Osaka/Aichi 均出现过），都属日本，可接受 |
| 设备指纹 | 仍是 redroid 默认 `ro.product.model`，本轮不影响结果，但可作为后续真实度增强项 |
| 服务器 SSH 依赖 Shifter 隧道 | 本机所有 TCP 被 Meta Tunnel 接管，本地 7897 代理是「假转发」，只有 Shifter 的 CONNECT 能到 22 端口 |

---

## 7. 相关工具（均在 `tools/`）

| 文件 | 用途 |
| --- | --- |
| `server_probe.py` | 服务器能力检测（内核/KVM/binder/Docker） |
| `server_exec.py` | 经 Shifter 隧道远程执行命令（含 4 次重试） |
| `server_upload.py` | 经隧道上传文件 |
| `server_setup_runtime.sh` | 运行时一键恢复（幂等） |
| `muse-runtime.service` / `muse-register.service` | 开机自启单元 |
| `panel_servers.py` / `panel_list_all.py` / `panel_do_reboot.py` | 面板登录、服务器清单、重启救急 |
| `export_configs.py` / `import_configs.py` | 配置迁移 |
| `net_check.py` | 区分「代理故障」与「服务器故障」 |
| `server_task_report.py` | 从任务 JSON 提取验收字段 |
