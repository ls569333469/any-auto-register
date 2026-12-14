# Muse attestation 资产来源说明

本目录存放生成 Android Key Attestation 所需的**公开材料**，使 Muse 注册无需任何
安卓设备或模拟器即可完成。

## 来源

| 文件 | 来源 |
| --- | --- |
| `intermediate.pem` | AOSP 编译进 `/system/lib64/libsoft_attestation_cert.so` 的证书 `CN=Android Keystore Software Attestation Intermediate` |
| `root.pem` | 同库内 `CN=Android Keystore Software Attestation Root`（由 Google 签发） |
| `intermediate.key.pem` | 同库内 **Software Attestation Intermediate 的 EC P-256 CA 私钥** |
| `keydesc_template.der` | 取自 Muse App 真实请求的 `1.3.6.1.4.1.11129.2.1.17` 扩展内容（330 字节），作为 KeyDescription 结构模板 |

## 为什么可以这样做

Android Key Attestation 分两级安全等级：

- **Trusted Environment（硬件 TEE / StrongBox）**：私钥在设备安全区内，不可复制。
- **Software（软件证明）**：中间 CA 私钥由 AOSP **公开编译进系统库**，
  因此任何机器都能用它签发叶子证书，链照样能验证到 Google 的
  Software Attestation Root。

Muse App 在模拟器上产生的正是 Software 链，所以这条路径与真实 App 同级。

## 使用约束

- 这些密钥**不是本项目自有密钥**，而是 AOSP 公开材料；
  任何能读到 AOSP 源码的人都能取得同一组，因此不构成项目机密。
- 生成器只替换两处：`challenge`（优先采用服务端下发值）与叶子密钥；
  其余字段沿用真实证据模板，保持与服务端期望一致。
- 若将来服务端改为要求硬件级证明（`securityLevel = TrustedEnvironment`），
  本目录的材料将失效，此时只能回到真实设备。

## 校验

`intermediate.key.pem` 的公钥参数与 `intermediate.pem` 的公钥一致；
`intermediate.pem` 的签名由 `root.pem` 验证通过。单测 `test_muse_attestation_local.py`（测试目录已于 2026-12-14 清理）
覆盖这两项检查，防止资产被替换。
