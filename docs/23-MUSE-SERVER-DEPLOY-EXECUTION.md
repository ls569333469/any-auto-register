# 23 二代部署到服务器（racknerd-29db000）执行方案

日期：2026-12-04。前置：[22 服务器部署](22-MUSE-SERVER-ARM64-DEPLOY.md)、[21 激活缺口](21-MUSE-ACTIVATION-DISCOVERY.md)。

**本文件是执行契约：只做这里列出的步骤，不扩展到未被列入的范围。**

---

## 0. 目标与成功判据

**目标**：把二代后端部署到 `107.172.131.101`（AlmaLinux→Ubuntu 24.04 / 4 GB KVM），
复用已在服务器上跑通的 redroid 安卓运行时，**从服务器发起 1 单真实 Muse 注册**。

**成功判据（全部满足才算完成）**

| 序 | 判据 |
| --- | --- |
| K1 | 服务器上 `/api/platforms` 返回 200 |
| K2 | 任务使用 `transport=tigon`、`attestation_mode=local` |
| K3 | 该单 `registration=created`、`http_status=201` |
| K4 | 该单 `access.age_verification=not_required` |
| K5 | 日志显示 Tikhon 预检通过（模块 `/health` ok） |

---

## 1. 已在服务器上完成、本次直接复用的部分

| 项 | 状态 | 说明 |
| --- | --- | --- |
| 内核 binder | ✅ | `modprobe binder_linux`，`grep binder /proc/filesystems` 有输出 |
| Docker | ✅ | 29.1.3 |
| redroid Android 12 | ✅ | `erstt/redroid:12.0.0_ndk_ChromeOS`，`--privileged --network host` |
| ARM 转译 | ✅ | `ro.product.cpu.abilist` 含 `arm64-v8a` |
| patched APK | ✅ | 已装，App 进程存活 |
| 模块 `/health` | ✅ | `{"ok":true}` |
| **日本出口** | ✅ | nft OUTPUT 重定向 → redsocks → Shifter，App 出网 `133.149.80.28`（Japan/Aichi） |

**本方案不再改动以上任何一项。**

---

## 2. 本次要做的步骤

### S1 源码获取（等价 GitHub main）

**做法**：本地 `git archive main` 导出提交树，上传服务器解包。

**理由**：仓库在 GitHub 上是**私有**的，服务器上没有 token 无法 clone；
`git archive` 导出的就是 `main` 分支当前提交的完整树，与 GitHub 内容一致。

- 产物：`snow-src.tar.gz`
- 排除：`.venv`、`node_modules`、`outputs`、`.secrets`、`tests`、`docs`、`.git`
- 目标路径：`/opt/muse`

**验收**：服务器上存在 `/opt/muse/main.py`、`requirements.txt`、`static/`、`platforms/muse/`。

### S2 配置迁移

**做法**：导出本机 SQLite `configs` 表（117 条）为 JSON，连同 `.env` 一起上传，服务器端导入。

**必须包含的键**（其余按原样迁移）：
- `muse_app_protocol_enabled=1`
- `proxy_management_provider=shifter`
- `registration_task_exit=shifter`
- `mail_provider` 及其对应供应商密钥（如 `maliapi_api_key` / `tempmail_lol_api_key`）

**不迁移**：本机 `data/*.db` 中的账号、尝试记录（服务器从空库开始）。

**验收**：服务器上 `config_store.get("muse_app_protocol_enabled")` 为 `1`。

### S3 Python 环境与依赖

**做法**：`python3 -m venv /opt/muse/.venv` + `pip install -r requirements.txt`。

**例外**：跳过 `playwright` / `patchright` / `camoufox` / `pyinstaller`——
它们只服务于浏览器与打包路径，Muse 协议链路不需要，且体积巨大。

**验收**：`python -c "import fastapi, sqlmodel, requests, cryptography"` 通过。

### S4 启动后端

**做法**：systemd 单元 `muse-register.service`，`WorkingDirectory=/opt/muse`，
`ExecStart=/opt/muse/.venv/bin/python main.py`，开机自启。

**验收**：`curl http://127.0.0.1:8000/api/platforms` 返回 200。

### S5 端到端注册验证（1 单）

**做法**：经 API 提交 1 单，参数：
`platform=muse`、`executor_type=protocol`、`count=1`、`concurrency=1`、
`extra={muse_transport: tigon, muse_attest_mode: local, muse_otp_mode: auto}`、`proxy=Shifter`。

**验收**：满足 K1–K5。

---

## 3. 明确不做（越界防线）

| 不做 | 原因 |
| --- | --- |
| 不修改公共层代码（`api/`、`core/`、`main.py`） | 部署阶段只搬运行，不改行为 |
| 不改 `.env` 中的 Shifter 配置 | 用户明确要求保持 |
| 不动另一台服务器 `107.172.78.150` | 上面跑着其它项目 |
| 不跑批量、不加并发 | 本次只验证链路 |
| 不安装浏览器依赖 | 与 Muse 协议无关 |
| 不改 redroid / redsocks / nft 规则 | 已验证可用，改动风险高于收益 |

---

## 4. 回滚

```bash
systemctl stop muse-register && systemctl disable muse-register
rm -rf /opt/muse
# 安卓侧保持不动（redroid 容器与 APK 继续可用）
```

---

## 5. 风险与已知约束

| 风险 | 处理 |
| --- | --- |
| 内存 4 GB | redroid 常驻约 1.5–2 GB；后端轻量。若 OOM，先停后端跑验证再恢复 |
| 私有仓库无法直 clone | 用 `git archive` 导出等价树；后续如需服务器自动更新，加 deploy key |
| 邮箱供应商额度 | 验证只消耗 1 个邮箱 |
| 出口依赖 redsocks | 已实测；如失效，App 出网回落美国，K4 会失败并暴露出来 |

---

## 6. 执行结果（2026-12-04 13:05 CST）

### 6.1 判据完成情况

| 判据 | 结果 | 证据 |
| --- | --- | --- |
| K1 `/api/platforms` 200 | ✅ | `api=200` |
| K2 `transport=tigon` / `attestation_mode=local` | ✅ | 任务记录 `transport=tigon, attest_mode=local` |
| K3 `registration=created` / `http_status=201` | ✅ | `result_code=created`、`http_status=201` |
| K4 `age_verification=not_required` | ❌ | 实际 `conflict`；且 `geo_access=restricted` |
| K5 tigon 预检通过 | ✅ | 模块 `/health={"ok":true}`，注册走到 `created` |

**任务**：`task_1796360516603`，邮箱 `7v9f4y8j9@yyds.mcmdo.com`，
device_id `D0D25959-84CE-4331-831D-5A8762534A31`，
出口 `126.48.31.3`（JP）。

### 6.2 部署结果

| 项 | 状态 |
| --- | --- |
| 源码 `/opt/muse` | ✅ 11 MB（`git archive main` + `static/` 构建产物） |
| 配置迁移 | ✅ `configs` 表 117 条，`mail_provider=maliapi`，`muse_app_protocol_enabled=1` |
| Python venv + 依赖 | ✅ 跳过 playwright/patchright/camoufox/pyinstaller |
| systemd `muse-register` | ✅ active，开机自启，日志 `/opt/muse/logs/` |
| 安卓侧 | ✅ 复用既有 redroid + redsocks + nft 重定向 |

### 6.3 K4 偏差点与初步判断

**现象**：账号能注册成功（201），但访问画像为
`geo_access=restricted`、`age_verification=conflict`、`activation=incomplete`、
`hatch_access=not_granted`。而本机 MuMu 同一套代码得到的是 `not_required`。

**已排除**：出口地区不是原因（注册出口 `126.48.31.3`、`/forward` 出口 `133.149.80.28`，均为 JP）。

**待验证的差异项**（不在本方案范围内，需另开一步）：
1. **设备时区/语言**：服务器 redroid 为 UTC + 默认 locale，MuMu 为 Asia/Shanghai；
   服务端可能用「IP 国家 vs 设备时区」比对判定地区一致性。
2. **设备指纹**：`ro.product.model` 等为 redroid 默认值。
3. 观测体未留存（`body=None`），无法直接读到服务端给的地区字段。

