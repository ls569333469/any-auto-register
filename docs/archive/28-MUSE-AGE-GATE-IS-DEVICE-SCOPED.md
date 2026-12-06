# 28 修正：`REQUIRED` 是「设备作用域」判定，不是账号本身

日期：2026-12-05。**本文修正 [27](27-MUSE-SELFIE-POLICY-CHANGE.md) 中「服务端策略变化」的结论。**

---

## 0. 决定性证据

同一账号（`44wpc0b4uw@fluix.qzz.io`）、同一 token，只换查询所用的设备身份：

| 查询所用设备 | `age_verification/status` |
| --- | --- |
| 服务器 redroid（`FBDFF346-E307-…`） | `{"state":"REQUIRED","methods":["SELFIE"],…}` |
| **本机 MuMu**（`3b25749b-…`） | **`{"state":"NOT_REQUIRED","methods":[]}`** |

**结论：账号本身是干净的；被判要人脸核验的是「服务器这台设备」。**

同时，用户在 MuMu 里手动操作该账号「没什么问题」，与实际查询一致。

---

## 1. 因此 [27] 的时间线解释要改

[27] 观察到「12-04 05:32 之前 `NOT_REQUIRED`、之后全部 `REQUIRED`」，
当时判断为服务端策略灰度。**现在看更可能是设备信誉累积**：

- 05:32 之前的账号建在「刚开始使用」的设备上 → 放行
- 之后设备累计注册量上升 → 该设备被判为高风险 → 其后所有账号在此设备上查询均为 `REQUIRED`

**注意：这只是解释方向，还没有直接证据（下面 §3 是已验证与待验证的区分）。**

---

## 2. 已验证：改机型指纹**不能**规避

实验：把 redroid 的 `build.prop` 改成与 MuMu 一致的华为机型

```ini
ro.product.model=NTH-AN00
ro.product.brand=HUAWEI
ro.product.manufacturer=HUAWEI
ro.build.fingerprint=HUAWEI/NTH-AN00/HWNTN:12/HUAWEINTH-AN00/6c68859.1:user/release-keys
```

模块上报的 UA 随之变为：

```
Dalvik/2.1.0 (Linux; U; Android 12; NTH-AN00 Build/SP1A.210812.016.C2)
[FBAN/AuraForAndroid;FBAV/18.0.0.8.161;FBMF/HUAWEI;FBBD/HUAWEI;…]
```

**随后新注册 1 单（`6xm8f89mrl56d@jiujiu.hexname.com`）→ 仍然 `REQUIRED`。**

**结论：机型字符串不是判定依据。**

---

## 3. 已找到的关键差异：**GMS / Play 商店**

| 设备 | `com.google.android.gms` | `com.android.vending`（Play 商店） |
| --- | --- | --- |
| 服务器 redroid（`erstt/redroid:12.0.0_ndk_ChromeOS`） | **0（无）** | **0（无）** |
| 本机 MuMu | 有（Play 商店可用） | 有 |

**没有 GMS 的设备无法通过 Play Integrity / 设备可信性校验，这与「MuMu 放行、redroid 被判 SELFIE」高度吻合。**

---

## 4. 下一步实验（已启动）

**换带 GApps 的镜像**：

```
erstt/redroid:12.0.0_ndk_litegapps_ChromeOS
```

步骤：
1. 停掉当前容器（等内存释放，**不做 `docker restart`**——已三次因此把宿主打挂）
2. 用新镜像 + 独立数据卷启动
3. 装 patched APK、启动 App、等 `/health`
4. 注册 1 单，用该账号自己的设备身份查询 `age_verification`
5. 判定：若 `NOT_REQUIRED` → GMS 是根因，方案确定

---

## 5. 基础设施警告（今天踩了四次）

| 操作 | 后果 |
| --- | --- |
| `docker restart` / `docker rm -f` + 立刻 `docker run` | **宿主失联（4 次）**，只能面板重启 |
| 多实例并行切换 | 两个 Android 瞬间共存超 4 GB → OOM |
| `pm clear com.facebook.aura` | **破坏 LSPatch 补丁应用**，模块起不来，必须重装 APK |
| Windows 侧写 `.sh` 带 CRLF | 远端报 `set: Illegal option -`，runtime 服务直接失败 |

**已加入 `server_upload.py`：上传 `.sh/.py/.conf/.service` 自动转 LF。**

**恢复动作必须用 [tools/server_recover.sh](../tools/server_recover.sh)（幂等，不重启容器）。**

---

## 6. 当前账号统计（16 个）

| 指标 | 数值 |
| --- | --- |
| 注册成功 | 16 / 16 |
| `has_hatch_access` | **16 / 16** |
| `age=NOT_REQUIRED`（用服务器身份查询） | 3 / 16 |
| `waitlisted` | 7 / 16 |
| `provisioned_vm` | 1 / 16 |

---

## 7. 交叉对照矩阵（决定性）

对同一批账号，分别用「服务器身份」和「MuMu 身份」查询 `age_verification`：

| 账号 | 建号设备 | 服务器身份查询 | **MuMu 身份查询** |
| --- | --- | --- | --- |
| `44wpc0b4uw@fluix.qzz.io` | `FBDFF346`（无 GMS 镜像） | REQUIRED | **NOT_REQUIRED** |
| `6xm8f89mrl56d@jiujiu.hexname.com` | `FBDFF346`（伪装机型后） | REQUIRED | **NOT_REQUIRED** |
| `nkuw63x0wa@iivyll.cc.cd` | `2890F4D0`（litegapps 镜像，**有 GMS**） | REQUIRED | **REQUIRED** |

**结论：**
1. 判定是 **(账号, 查询设备)** 的二元函数，不是账号属性；
2. **同一账号在 MuMu 下可以是 `NOT_REQUIRED`** —— 账号本身没问题；
3. 最新那个在 MuMu 下也是 `REQUIRED` —— 说明**建号时所用的设备**也参与了判定；
4. 机型伪装（§2）与 GMS（§3）都没有改变服务器侧的判定。

---

## 8. 推论与可选路线

| 路线 | 说明 | 状态 |
| --- | --- | --- |
| **A. 注册动作放在 MuMu（受信设备）** | 已验证 MuMu 下多个账号为 `NOT_REQUIRED`，且用户手动操作正常 | 可行，但不是「纯服务器」 |
| B. 在 redroid 上复刻 MuMu 的完整身份 | 需要 device_id / android_id / machine_id / family-device-id 一致；但 tigon 的头由设备自身生成，无法外部注入 | 未成立 |
| C. 继续在 redroid 上换镜像/换参数 | 已试：Android 15、指纹伪装、GMS 变体，均无效；剩下只有「8 GB 内存下多实例并行」未试 | 低优先 |

**当前证据支持 A：账号是否被判人脸，取决于「在哪台设备上注册/查询」，而 MuMu 是受信设备。**

---

## 9. 基础设施结论（今天 5 次失联）

**4 GB 内存不足以在切换容器时保持在线**：每次 `docker stop` + `docker run` 新镜像，宿主都会失联一次，只能面板重启。
要再做大实验，**必须先把内存提到 8 GB 以上**。

