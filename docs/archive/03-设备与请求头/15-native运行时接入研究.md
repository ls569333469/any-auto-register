# 15 Muse：Tigon与真实Android信号接入研究

日期：2026-12-03。范围：既有APK静态核对、公开SDK资料调查、现有MuMu的只读环境检查。没有新注册、发码、清理App数据、导出签名令牌、修改证书或生产代码。

## 结论

当前没有找到可验证、受支持的“把Muse原生Tigon及其身份上下文直接接入Windows Python”的实现路径。只换网络库、安装一个同名包、加载APK中的so，不能验收为接入完成。

已有官方App在MuMu中的运行环境可继续作为人工操作的正常客户端对照；这条路线需要保留App，不能当作已经满足“脱离App、纯协议执行”的原目标。如果坚持纯协议模式，下一项外部前置是Meta提供适用于该产品的SDK/接口、授权和正常设备证明流程；本轮没有发现这些资源。

研究证据：[公开来源与APK清单](evidence/muse-native-integration-research-2026-12-03.json)，原始调查资料在`outputs/muse-native-integration-research-20261203/`。设备头完整静态绑定见[14](14-MUSE-DEVICE-HEADER-EVIDENCE.md)。

## 已核实的事实

| 项目 | 本轮核对结果 | 实际影响 |
| --- | --- | --- |
| 分析样本 | com.facebook.aura 18.0.0.8.161 / 1062301896；SHA256 076b644e92248b41c77b192422e5c73025642ff3acd2df1008c1f36348e78354 | 与前面方案使用同一样本 |
| APK系统要求 | minSdk=29、targetSdk=37 | 不能按任意桌面动态库理解 |
| 原生ABI | APK内61个so，ABI仅arm64-v8a；抽查ELF为64位AArch64（e_machine=183） | 当前Windows AMD64不能直接加载这些Android二进制 |
| Tigon初始化 | Noise ServiceHolder静态加载tigonhttpclient-jni、mnscertificateverifier、noise-channel-manager-jni；构造器走native initHybrid | 依赖JNI、Android运行时、配置、执行器、证书验证、拦截器和Noise上下文，并非单个Python HTTP适配器 |
| provider链 | Tigon默认服务→DeviceIdentifiersInterceptor→NativeProvider→Helper→六项DI集合 | 已证明静态绑定，不证明当次请求native过滤后真正发送哪些头 |
| Manifest外部入口 | 导出Activity/Service/Provider中没有识别到向外部客户端开放的注册或通用Tigon请求RPC | App可启动、存在deep link，不等于外部程序能调用其内部HatchAuthApi |
| 当前MuMu | 127.0.0.1:16384在线；API35、主要ABI x86_64；abilist含arm64-v8a，native bridge为libnb.so | 已具备运行Android App的环境；不是原生ARM宿主，不能由ABI列表推断每条请求的原生加载和证明状态 |
| 当前已装Muse | versionName=18.0.0.8.161，versionCode=1062301896，minSdk29/targetSdk37 | 已装版本号与分析样本相同；本轮未重新pull已装APK作哈希或签名一致性核验 |

只读设备检查使用MuMu已有ADB：`D:/软件目录/MuMuPlayer/nx_main/adb.exe`。只查询设备列表、系统版本/ABI/native bridge、包安装与版本；未读取Android ID、已登录账号、私钥或运行时令牌。两个ADB序列号不应未经验证就当作两个独立设备。

APK使用逻辑库名加载；这些名称可能由合并库映射解析。不能因ZIP里没有同名独立so，就说APK缺少Tigon；也不能只复制看似相关的合并库就认定依赖完整。

## 路线比较

| 路线 | 能得到什么 | 缺口与本次判断 |
| --- | --- | --- |
| Windows Python继续使用标准HTTP/2 | 当前协议客户端、代理与请求取证 | 仍不是原生Tigon或Muse的Android身份；不能据此声称修复连续注册限制 |
| Proxygen/Fizz自建客户端 | Meta开源的HTTP/TLS相关能力 | 不是Muse完整Tigon SDK，不自动附带App配置、设备provider或平台签发流程；不以模仿指纹作为接入验收 |
| 自研Android辅助App | 自己签名/包名/进程作用域中的真实Android系统值 | 不自动变成Muse官方App的系统身份，也没有获得Meta签发令牌的权限；不能直接补齐Muse的USDID和证明 |
| Meta提供的受支持SDK或集成接口 | 在文档和授权覆盖范围内，由正常运行时执行网络与设备证明 | 技术上可作为正式接入前提，但当前没有找到可用资源；不能先承诺部署成功 |
| 保留官方App作人工正常流程对照 | 让App自身使用原来的Tigon、provider、签名及运行上下文 | 目前已有环境；需要App，不能冒充纯协议方案。仍不保证免年龄核验或服务端拒绝 |
| 拆so/DEX、反射私有入口或复制已有身份 | 无受支持的兼容性及签发保证 | 本研究不将其列为生产接入路径，也未实施 |

## 真实设备信号必须区分来源

1. 本地安装UUID、waterfall只是客户端上下文，不等同于Android运行时或签名证明。
2. Android官方规定：Android 8起ANDROID_ID与应用签名密钥、用户、设备组合相关。另写一个辅助App读取到的值，只能先证明它自己的作用域；不能声称它与Muse官方包得到相同身份。相同包名或相同手机型号也不能单独证明一致。
3. family ID、machine ID、USDID、registration attestation是不同对象。14号已区分系统值、偏好值、服务端信息和平台签名令牌；不能都用随机字符串替代。
4. 本轮查阅Play Integrity仅用于说明Android官方完整性集成的签名/应用识别约束。没有证明Muse的USDID就是Play Integrity，也没有证明本次403由Play Integrity触发。
5. 若服务端返回年龄核验或其他检查，仍须沿官方要求处理。接入Android运行时不能作为服务端一定放行的保证。

## 如果取得受支持SDK，正式接入需要什么

- 厂商提供明确版本、Android ABI/API要求、可分发SDK或服务端接口、初始化文档、允许的包签名和证书要求，以及注册流程的正常签发/校验约定。
- 在兼容Android运行时中初始化SDK，使用该运行时合法产生的系统/应用信号，令牌与密钥留在文档要求的作用域；不是从另一安装复制到Python。
- 二代只在Muse模块新增独立的原生执行适配器，公共邮箱、任务、代理配置及结果保存继续共用。协议执行器与原生执行器的状态和能力必须明确区分。
- Android侧和Windows侧的出口关系需独立设计并观测。桌面HTTP代理快照不会自动变成Android App的VPN出口，不在运行中静默切换代理或回落直连。
- 保留单次提交语义、中断后不自动重提、输入流程绑定、加密保存与独立年龄/激活状态。只将SDK公开允许的诊断和结果带回二代。

以上是受支持资源到位后的架构条件，不是已经存在的私有App RPC，也不是本轮新增的Android执行器。

## 验收门槛与下一步

| 检查 | 完成条件 | 当前状态 |
| --- | --- | --- |
| 文档与样本调查 | APK运行时/ABI、初始化依赖、公开资源核对 | 通过 |
| 现有Android环境可用性 | ADB在线、Android/API/ABI及已装App版本核实 | 通过（只读环境检查） |
| 受支持的纯协议原生接入资源 | 有可用SDK/接口及适用于Muse的正常授权和签发说明 | 受阻（当前未找到） |
| 原生执行器 | SDK初始化成功，运行时及能力来源可核实 | 未执行 |
| 实际Tigon与设备信号 | 官方支持的运行时诊断或正常App发送证据确认，不靠UA字符串或配置标签 | 未执行（完整动态验证） |
| 正常业务结果 | 合法单账号正常流程结束，分别记录开户、核验、激活和实际可用性 | 本轮未执行；此前两轮未通过核心目标 |

下一步有两条明确分支：有厂商受支持资源时继续纯协议原生适配；资源缺失时，官方App只能用于人工正常流程与证据对照。保留“无App”要求时，当前应报告原生接入受阻，不能交付一个改名的HTTP/2适配器充数。

## 公开来源与查询边界

- [Meta Proxygen](https://github.com/facebook/proxygen)：README说明C++ HTTP框架及协议支持；不是完整Muse客户端SDK。
- [Meta Fizz](https://github.com/facebookincubator/fizz)：TLS 1.3实现；不提供Muse设备身份签发流程。
- [Android ANDROID_ID](https://developer.android.com/reference/android/provider/Settings.Secure#ANDROID_ID)：应用签名/用户/设备作用域。
- [Android应用签名](https://developer.android.com/studio/publish/app-signing)：应用签名和身份集成要求。
- [Play Integrity概览](https://developer.android.com/google/play/integrity/overview)：完整性校验的一般依赖；不等同于Muse已被证明使用该机制。
- GitHub公开仓库查询`tigon org:facebook`返回0；Maven Central查询`tigon`返回16条，group为co.cask.tigon或me.chyxion.tigon，均不是本次所需的Meta客户端SDK。该查询范围内未发现，不是证明任何渠道绝不存在。

上述公开URL本轮均取得200响应；原始内容与哈希记录在研究输出目录。结论不以同名开源项目替代Meta SDK，也没有把静态入口存在当作允许外部调用的证明。

## 补充：服务器Android环境选型（2026-12-03）

用户已将方向调整为：Windows/Python管理任务，实际需要由Muse完成的操作留在Android中的原版App执行。此前“完全脱离App”的限制不再适用于这一候选方案；本节只完成选型与主机预检，没有交付App操作适配器。

GitHub API现场查询与README存档：`outputs/android-runtime-github-research-20261203/`。以下Star数是本次查询值，非质量或兼容性保证。

| 项目 | Star | 文档所述定位与前置 | 本项目判断 |
| --- | ---: | --- | --- |
| [budtmo/docker-android](https://github.com/budtmo/docker-android) | 16234 | Docker封装Android模拟器；ADB、Appium和可选远程画面；Linux/KVM | 成熟备选；不能从设备皮肤推断ARM64原生库或真实设备身份兼容 |
| [waydroid/waydroid](https://github.com/waydroid/waydroid) | 12626 | Linux容器Android，主要面向Linux桌面应用集成 | 当前无桌面服务器目标下不优先 |
| [HQarroum/docker-android](https://github.com/HQarroum/docker-android) | 7785 | 精简无界面模拟器服务；KVM；文档积极支持x86/x86_64 | 备选；Muse仅ARM64原生库，仍需实测兼容；须配置持久卷避免默认重启清空 |
| [remote-android/redroid-doc](https://github.com/remote-android/redroid-doc) | 7246 | Android云容器，支持arm64/amd64；依赖Binder等Linux内核功能 | 优先做兼容性验证；ARM64宿主可避免跨架构转换，amd64镜像文档称带native bridge，但不代表Muse必然可运行 |
| [google/android-emulator-container-scripts](https://github.com/google/android-emulator-container-scripts) | 2119 | Google提供的实验性容器脚本；Linux/KVM；Python管理工具 | 官方模拟器路线备选；仍需检查宿主嵌套虚拟化和APK ABI兼容 |
| [DeviceFarmer/stf](https://github.com/DeviceFarmer/stf) | 4705 | Android设备管理平台，含REST API | 它本身不提供Android系统，不作为运行环境安装 |

推荐顺序：先验证redroid的Android 15环境（与现有MuMu API35一致）；可用ARM64 Linux节点时优先原生ARM64，现有x86服务器则单独验收其native bridge兼容性。redroid不依赖同一套模拟器KVM路径，但有Binder、内存共享、DMA-BUF等内核要求，不能说任意Docker服务器都能直接运行。Google服务与应用完整性也不能视为默认齐备。

本地主机预检：Windows存在WSL2 Ubuntu登记，但启动返回`Wsl/Service/CreateInstance/MountDisk/ERROR_PATH_NOT_FOUND`，指向登记位置缺失的`ext4.vhdx`；Windows侧未找到Docker命令。此时不能认为已有可用Linux/Docker。redroid的WSL部署文档另外列出内核功能配置，修好WSL本身也不等于满足redroid条件。未注销发行版、未重建磁盘、未修改WSL内核、未停止MuMu。

安装验收分开记录：Android启动、ADB就绪、原版APK安装、启动后进程与原生库正常、网络可用、重启后数据保留；这些通过仍不等于注册限制问题解决。ADB只走本机或私有隧道，不公开监听到互联网。Python管理接口与App业务执行入口须另外验证，不能把ADB安装/启动能力算作注册接入完成。
