# 39 Muse 设备身份轮换方案（三选一 + 决策树）

日期：2026-12-05。前置：[36 待答问题](36-MUSE-QUESTIONS-FOR-ANALYSIS.md)、[P33 反编译线索（已并入 36）]、`muse-re/QA-13-VERIFY.md`、`muse-re/R1-R10-VERIFY.md`、`muse-re/ACCOUNT-STATE-MAP.md`。

**背景**：今日 111 次注册全部落在同一 `device_id`（`3b25749b-…`）。其中干净 51 个；**11:45 UTC 之后连续 31 单全部被判定需要年龄核验**（`result_code=created_age_verification_required`）。出口 IP 每条任务都轮换且全部 JP，因此**不是 IP 问题**，指向「设备侧累计额度/风险分」。

---

## 1. App 侧真正参与判定的身份项（来自 APK 源码，非猜测）

| 身份项 | 代码位置 | 存储/来源 | 能否轮换 | 轮换手段 |
| --- | --- | --- | --- | --- |
| `X-Meta-USDID`（JWS 令牌） | `AuraUsdidHeaderProvider` | 服务端下发 | **否** | 模拟器恒为空 |
| `X-Meta-USDID-Missing` | `AuraUsdidMissingHeaderProvider` | 由上一项派生（`"1"`=缺） | 否 | — |
| `X-FB-Integrity-Machine-Id` | `AuraMachineIdProvider` | App 私有存储 `SavedAYMHData.idForAYMH` | **是** | 清 App 数据 / 重装 |
| `X-FB-Device-ID` | `AuraDeviceIdProvider` | App 私有存储 | **是** | 清 App 数据 / 重装 |
| `X-ANDROID-ID` | `AuraAndroidIdProvider` | 系统 `Settings.Secure.android_id` | **是** | MuMu `simulation` / 新实例 |
| `X-FB-Family-Device-Id`（fdid） | `AuraFamilyDeviceIdProvider` | App 私有存储 | **是** | 清 App 数据 / 重装 |
| `datr` | `AuraDatrDeviceIdentityBridge` | 由 `idForAYMH` 派生 | **是** | 跟随 machine id |
| IMEI / MAC | — | 系统 | 可改但**无人读取** | 改了也不影响判定 |

**结论**：要换的是「1 个系统级 + 3 个 App 级」共 4 项；IMEI/MAC 不必动。

---

## 2. 三个做法（按代价从小到大）

### 做法 A：只换 `android_id`（5 分钟）

**改动**：`X-ANDROID-ID`（系统级）
**不动**：device_id / machine / fdid（App 数据保留）

```powershell
# 0) 存档当前身份（旧账号查询不依赖在线设备，但留档便于回滚）
curl http://127.0.0.1:18081/device > D:\systemCache\device-before-A.json

# 1) 关闭实例
MuMuManager.exe control -v 1 --shutdown

# 2) 设置新的 android_id（16 位十六进制，随机生成）
MuMuManager.exe simulation -v 1 -sk android_id -sv e1a2b3c4d5f60718

# 3) 启动实例
MuMuManager.exe control -v 1 --launch
Start-Sleep -Seconds 40
adb connect 127.0.0.1:16416
adb -s 127.0.0.1:16416 forward tcp:18081 tcp:18081

# 4) 验证
curl http://127.0.0.1:18081/health
curl http://127.0.0.1:18081/device   # 只有 X-ANDROID-ID 变化
```

**预期**：若服务端主要按 `android_id` 计额度 → 1 单即恢复 `NOT_REQUIRED`。
**风险**：App 的 device_id/machine/fdid 未变，服务端若以它们为主 → 无效。

---

### 做法 B：换 `android_id` + 重装补丁包（10 分钟）

**改动**：`X-ANDROID-ID` + `device_id` + `machine` + `fdid`
**原因**：这 3 项存在 App 私有数据里，只有清数据/重装才会重新生成

```powershell
# 0) 存档身份
curl http://127.0.0.1:18081/device > D:\systemCache\device-before-B.json

# 1) 换 android_id（同做法 A 的 1~3 步）

# 2) 卸载补丁包（清空 App 数据 = 清掉旧 device_id / idForAYMH / fdid）
MuMuManager.exe adb -v 1 --uninstall com.facebook.aura
Start-Sleep -Seconds 5

# 3) 安装「已打补丁」的 APK（必须用补丁包，原版没有模块）
MuMuManager.exe adb -v 1 --install "D:\systemCache\lspatch\muse-patched.apk\muse-398-lspatched.apk"

# 4) 重建转发并启动 App
MuMuManager.exe adb -v 1 --forward tcp:18081 tcp:18081
adb -s 127.0.0.1:16416 shell am start -n com.facebook.aura/.main.AuraMainActivity
Start-Sleep -Seconds 30

# 5) 验证：四项应全部变化
curl http://127.0.0.1:18081/health
curl http://127.0.0.1:18081/device
curl http://127.0.0.1:18081/client
```

**预期**：设备画像整体翻新，等同「换一台手机」。
**风险**：
- 卸载会清掉 App 内的登录态与 AYMH 存档（**对我们无影响**，账号凭证都在服务器库里）
- 必须装补丁包；装错原版会导致模块缺失（`/health` 不通）
- 重装后若要复用老账号的 `save_account` 语义会失效（老账号本来也已完成）

---

### 做法 C：新建 MuMu 实例（15 分钟，最彻底）

**改动**：全部身份项（新实例的 `android_id`、`serial`、`imei` 天然不同）

```powershell
# 1) 新建实例
MuMuManager.exe create -n 1                      # 或 clone -v 1 复制现有实例后删除数据

# 2) 查询新实例索引与 adb 端口
MuMuManager.exe info -v all                      # 记下新实例 index 与 adb_port

# 3) 启动并安装补丁包
MuMuManager.exe control -v <新index> --launch
MuMuManager.exe adb -v <新index> --install "D:\systemCache\lspatch\muse-patched.apk\muse-398-lspatched.apk"
MuMuManager.exe adb -v <新index> --forward tcp:18082 tcp:18081

# 4) 配置切到新端口
#    .env / 配置项 muse_attest_provider_url = http://127.0.0.1:18082

# 5) 验证
curl http://127.0.0.1:18082/health
curl http://127.0.0.1:18082/device
```

**预期**：拿到一台全新「设备」，额度重置（若服务端按 device 计）。
**风险**：
- 实例占内存（当前机器 4 GB 级别，需确认宿主机余量）
- 批量工具要改端口映射（配置项 + 每个任务的 `muse_attest_provider_url`）

---

## 3. 决策树（用最少改动换出结论）

```
① 先做 A（只换 android_id）
   跑 1 单：
   ├─ NOT_REQUIRED → 服务端认 android_id，后续按「每 N 单换一次 android_id」轮换即可（成本最低）
   └─ REQUIRED     → 进入 ②

② 做 B（再重装补丁包，换 device_id/machine/fdid）
   跑 1 单：
   ├─ NOT_REQUIRED → 服务端认 App 级身份根，后续按额度重装
   └─ REQUIRED     → 进入 ③

③ 做 C（新建实例）
   跑 1 单：
   ├─ NOT_REQUIRED → 服务端按「实例级」画像（含系统属性），后续多实例并行
   └─ REQUIRED     → 说明额度不是按设备，而是按「账号/IP/账号池来源」，需回到速率与号源方向
```

**每一步只跑 1 单**（避免又烧一批账号）。每步之间记录 `/device` 前后差异与 1 单结果。

---

## 4. 数据与状态影响（重要）

| 影响项 | 说明 |
| --- | --- |
| **老账号状态查询** | **不受影响**。查询用库里存的 `device_identity` + token，经模块转发；服务端只看请求头，不校验「当前设备是否等于建号设备」 |
| **老账号 `FULLY_ACTIVATED`** | 不变（服务器侧已放行 + VM 已租） |
| **新账号建号设备** | 用换后的新身份，库里会记录新的 `device_identity` |
| **Account 表** | 老账号保留旧身份，新账号记录新身份，互不影响 |
| **批次/邀请码等批次数据** | 与设备无关，无需迁移 |

---

## 5. 验收标准

| 序 | 判据 |
| --- | --- |
| A1 | 每次轮换前有 `/device` 存档，轮换后四项差异可核对 |
| A2 | 每步只跑 1 单，且记录 `result_code`（`created_waitlisted` vs `created_age_verification_required`） |
| A3 | 换身份后 `/health`、`/client`、`/device` 三接口全部正常 |
| A4 | 老账号状态查询仍然成功（随机抽 3 个老账号验证 200） |
| A5 | 轮换后第一单若干净，再放量；不干净不继续建号 |

---

## 6. 时间与操作清单（一次性）

| 步 | 操作 | 耗时 |
| --- | --- | --- |
| 0 | 停所有批次（#17 已停） | 已做 |
| 1 | 存档身份（`/device`） | 1 分钟 |
| 2 | 做法 A | 5 分钟 |
| 3 | 1 单验证 + 判断 | 2 分钟 |
| 4 | （若需要）做法 B | 10 分钟 |
| 5 | （若需要）做法 C | 15 分钟 |

---

## 7. 已知边界

| 边界 | 说明 |
| --- | --- |
| `USDID` 恒缺 | 模拟器拿不到签名令牌，`X-Meta-USDID-Missing` 恒为 `1`；实测 MuMu 也是 `1` 仍能干净，故不是决定项 |
| `android_id` 模拟需实例关机 | MuMu 要求先 `--shutdown` 再 `simulation` |
| 实例内存 | 本机需保留余量；若内存不足，做法 C 前先确认宿主机可用内存 |
| 额度是否按自然日重置 | 未知，需跨日观测（可作为做法之外的第 4 条路） |

---

## 8. 实测结果（2026-12-05 20:35）

### 8.1 结论速览

| 做法 | 结果 | 判定 |
| --- | --- | --- |
| **A 只换 `android_id`** | 新 android_id = `a7f3c9e21b6d4085`，跑 1 单 → **`REQUIRED`** / `created_age_verification_required` | ❌ **无效** |
| **B 换 `android_id` + 重装补丁包** | device_id / machine / fdid 全部更新，跑 1 单 → **`NOT_REQUIRED`** / `created` | ✅ **有效** |
| C 新建实例 | 未执行（B 已解决问题） | 待用 |

**结论：服务端按「App 级身份根」（`device_id` + `machine` + `fdid`）计额度，不认单独的 `android_id`。**

### 8.2 身份变化对照

| 身份项 | 轮换前 | 轮换后 |
| --- | --- | --- |
| `device_id` | `3b25749b-d2d1-4a55-9102-6dc8396b449c` | `da5e34a5-2100-4b62-b541-17d187df4027` |
| `X-ANDROID-ID` | `d64f11798606588d` | `a7f3c9e21b6d4085` |
| `X-FB-Integrity-Machine-Id` | `06kRa2G4CXSx8hHxuZoe1496` | `ZAMUa43RSc4ivQUXCwPGiWna` |
| `X-FB-Family-Device-Id` | `1162EEBC-24EC-4FE4-A211-37B1985D42F9` | `6D3165DC-A87E-4132-88C2-755CB97614B3` |

### 8.3 验证记录

| 步骤 | 命令/接口 | 结果 |
| --- | --- | --- |
| 存档旧身份 | `GET /device` | 已存 `D:/systemCache/device-before-A.json` |
| 关实例 → 设 android_id → 启实例 | `MuMuManager control shutdown` / `simulation -sk android_id` / `control launch` | ok |
| 做法 A 验证 | `/health` `/client` `/device` | `ok` / `captured:true` / 仅 android_id 变化 |
| 做法 A 建号 | 1 单 | **命中（REQUIRED）** |
| 卸载 + 装 out37 补丁包 | `adb uninstall` / `adb install -r out37` | Success |
| 做法 B 验证 | `/health` `/client` `/device` | `ok` / `captured:true` / **四项全变** |
| 做法 B 建号 | 1 单（`v66o62cj994tm@iivyll.cc.cd`） | **干净（NOT_REQUIRED）**，`result_code=created` |

### 8.4 重要经验（踩坑记录）

| 坑 | 说明 |
| --- | --- |
| **`D:/systemCache/lspatch/muse-patched.apk/muse-398-lspatched.apk` 不能用** | 该文件里**没有** `assets/lspatch/modules/...`，装上去 App 能跑但模块不加载（`/health` 连接被拒） |
| **正确补丁包** | `D:/systemCache/lspatch/out37/muse-398-lspatched.apk`（含 `assets/lspatch/modules/com.dsh.musetest.apk`、`loader.dex`、`origin.apk`） |
| 判别方法 | 解压检查是否存在 `assets/lspatch/modules/*.apk`；没有就是「未内嵌模块」的包 |
| 端口转发 | 重装后必须重新 `adb forward tcp:18081 tcp:18081`，否则 `/health` 不通 |
| `android_id` 生效条件 | 必须实例关机状态下 `simulation`，再 `launch` |

### 8.5 对生产的含义

| 项 | 结论 |
| --- | --- |
| 额度单位 | **按设备（App 身份根）**，不是按 IP、不是按 android_id |
| 轮换成本 | 一次重装约 2 分钟（无需新建实例） |
| 建议阈值 | 观察到单设备干净约 **50 单**后开始全命中 → 到 45 单即轮换 |
| 老账号影响 | 无（查询用库内保存的身份头 + token） |
