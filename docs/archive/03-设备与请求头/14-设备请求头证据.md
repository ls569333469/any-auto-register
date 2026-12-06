# Muse设备头逐项静态证据

日期：2026-12-02。对应12号四项后续清单的设备信号项。只读取已有APK和字节码，没有读取已登录设备数据或生成设备证明。

样本：`com.facebook.aura` 18.0.0.8.161 / 1062301896。APK SHA256：`076b644e92248b41c77b192422e5c73025642ff3acd2df1008c1f36348e78354`。

## 已核对的公共链路

1. `AuraTigonServiceProvider.<clinit>`（classes7.dex）在0x2e–0x38构造并保存`DeviceIdentifiersInterceptor`；`createNoiseEnabledClient`在0x50读取它，并将包含该拦截器的holder传入ServiceHolder构造器。证据在既有提取目录的`network/tigon/AuraTigonServiceProvider.txt`。
2. 新提取的`DeviceIdentifiersInterceptor.<init>`通过DI项81923取得`DeviceIdentifiersNativeProvider`，随后调用`start()`。`start`在原生库未加载时将disabled置true；否则读取mobile config布尔值，调用`initHybrid(boolean, provider)`。只能确认传到JNI边界，不能把构造即等同为每次启用。
3. `DeviceIdentifiersNativeProvider`通过DI项81922取得`DeviceIdentifiersHelper`，转调其`getHeaderNames/getHeaderValues`。
4. `DeviceIdentifiersHelper.<init>()`通过`Ioa.A03(65536)`取得provider集合；带List的构造器按顺序调用`getHeaderName()`生成名称数组。`getHeaderValues()`按相同顺序检查isEnabled，禁用或值为null时填空字符串，否则取provider返回值。空字符串到了native后究竟省略、发送还是另行过滤，尚未确认。
5. `Ioa.A03 → Ioa.A02 → 3QS.A00`解析集合65536，经EYz.A00取`02y.A06`，其中六个binding ID已逐项解析到下表provider。`FGp`保存ID数组，`FGo.next`读取ID并交给`FGq.get → 3QS.A00`逐项构造。解析时使用packed-switch的真实code-unit目标地址，未按代码展示顺序猜分支。

新增原始指令：[device header review](../outputs/muse-device-header-review/index.json)，含Interceptor、NativeProvider、Helper及集合/工厂依赖；脚本为`outputs/inspect_muse_device_headers.py`。provider原始文件在方案10提取包的`bytecode/app/com/facebook/aura/auth/deviceid/tigon/`，可按下表类名定位。

集合绑定证据：[静态映射及文件哈希](evidence/muse-device-header-static-binding-2026-12-02.json)，复核脚本`outputs/verify_device_header_bindings.py`。

| binding ID（02y.A06顺序） | provider | 构造器工厂及方法内字节偏移 |
| --- | --- | --- |
| 32773 | AuraAndroidIdProvider | 8mm.A00 / 0x66 |
| 65583 | AuraDeviceIdProvider | EYz.A00 / 0x382 |
| 49157 | AuraFamilyDeviceIdProvider | BiA.A00 / 0x64 |
| 32771 | AuraMachineIdProvider | 8mm.A00 / 0x4e |
| 65552 | AuraUsdidHeaderProvider | EYz.A00 / 0x1a2 |
| 65551 | AuraUsdidMissingHeaderProvider | EYz.A00 / 0x196 |

## 逐头证据表

表中isEnabled指provider构造器/方法的静态值；并不代表拦截器native开关、域名过滤和最终请求都已放行。

| 头名 / provider | 真实值来源 | 启用与缺值处理 | 注册绑定、域名与线上证据 |
| --- | --- | --- | --- |
| `X-FB-Device-ID` / `AuraDeviceIdProvider` | 惰性读取AuraDeviceId；永久偏好缺失时生成UUID并保存，返回大写 | provider启用=true；getHeaderValue调用getDeviceId，不自行生成临时请求值 | 静态DI集合绑定已确认；域名规则及本次注册实发未确认 |
| `X-ANDROID-ID` / `AuraAndroidIdProvider` | `Settings.Secure.getString(contentResolver, "android_id")`，缓存非空白值 | isEnabled固定true；读取失败/null/空白返回null；Helper再变为空字符串 | 同上；不能用随机UUID替代Android系统值 |
| `X-FB-Integrity-Machine-Id` / `AuraMachineIdProvider` | `AuraSavedCredentialsStore.getSavedAYMHInfo().idForAYMH`；缓存非空值 | provider启用=true；缺值/空字符串返回null | 同上；不是客户端自行生成的任意machine UUID |
| `X-FB-Family-Device-Id` / `AuraFamilyDeviceIdProvider` | `AuraFamilyDeviceId.get()`后按Locale.ROOT转大写 | provider启用=true；缺值返回null | 同上；HatchAuthApi等待family就绪不直接证明该头发送 |
| `X-Meta-USDID` / `AuraUsdidHeaderProvider` | JWS manager缓存lite token（调用`Fjt.A04`） | provider启用=true；异常返回空字符串；null在Helper中变空字符串 | 同上；平台签名/签发与设备绑定依赖未接入Python |
| `X-Meta-USDID-Missing` / `AuraUsdidMissingHeaderProvider` | 同一个JWS manager的token是否为空 | provider启用=true；空token/异常后返回`"1"`，非空返回`""` | 同上；不能仅因Python没有token就照发`1`冒充原生状态 |

六个provider方法来自既有DEX反汇编。AndroidId、MachineId、FamilyDeviceId的缺值返回路径和USDID异常路径均已逐方法核对；Helper的数组填充值由本轮从原APK新增提取得到。

`AuraUsdidConfig.headerDomainAllowlist`静态为空集合；本次没有查清该配置与DeviceIdentifiersInterceptor native过滤的关联及空集合语义。因此不能推导“所有域名都允许”或“所有域名都禁用”。`HeaderSanitization`的credential allowlist也不能直接当作设备头的发送allowlist。

## 对二代的处理

- 保持本地持久安装ID和每流程waterfall；未新增上述Android头、未复制旧成功身份或签名令牌。
- 公开client_context继续为`native_tigon=false`、`android_device_signals=false`。正文device_id存在不表示具备Android设备信号。
- 逐头静态证据表和六项DI集合映射：通过。native域名和最终头部注入：未确认，尚不能验收为完整设备信号实现。
- 后续取证应连接DI映射、native数据流或官方App正常请求的发送证据；不能根据本表认定403或年龄核验已定位/修复。
