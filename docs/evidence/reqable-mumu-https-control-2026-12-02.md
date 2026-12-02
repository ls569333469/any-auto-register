# MuMu HTTPS 对照诊断

## 当前结论（21:20 更新，覆盖下方历史推断）

- Muse 明文 POST：**受阻**。独立模式与电脑协同均未取得 HTTP 请求头和正文；不能把 CONNECT 当作注册 POST。
- 系统 CA 文件一致性：**通过**。不得继续仅凭用户目录缺少副本认定用户安装错误。
- 独立模式对照：**已执行但未解密**。21:06–21:08 新增 Muse 记录 #14–#17 均为 CONNECT、Aborted、请求头0、请求体0。#17 连接30显示 TLSv1.3、SNI graph.facebook.com、选择ALPN h2、选择算法 TLS_CHACHA20_POLY1305_SHA256，服务端证书 *.facebook.com / DigiCert Global G2 TLS RSA SHA256 2020 CA1。上游已达到 TLS；尚未取得独立模式具体客户端错误，不能仅凭0 B断言是网络不通或固定证书。
- 恢复现场：**通过**。21:19 已恢复192.168.1.219:9000电脑协同、采集运行；配置 androidApps 仅 com.facebook.aura，VPN Uids 实际仅10051、20051。增强模式与SOCKS维持开启。未提交账号登录、注册、验证码或年龄验证。

### 证书安装判断的源码依据

Android15 Conscrypt TrustedCertificateStore.installCertificate 在发现相同系统证书已存在时返回，不再新增用户证书文件。因此“用户区没有91834F0F”不能证明安装失败。

来源：https://android.googlesource.com/platform/external/conscrypt/+/refs/heads/android15-release/platform/src/main/java/org/conscrypt/TrustedCertificateStore.java

21:17 直接解析安卓Reqable自身 files/certificate/reqable-ca.crt：主题91834F0F，SHA256 87721d8b32fb87c41ab94a9d7f2a94de0c45534af5de6a5c9de50eec2872e701，与电脑当前CA一致。独立模式并非当然使用用户区另一张4072CB4C证书。

### APK 静态证据与限制

AuraTigonServiceProvider.createConfig 仅在 GraphQL 或 HTTP sandbox 启用分支设置 trustSandboxCertificates=true；有 Fizz 配置分支及 native Tigon 服务。HucClient 构造中的 SSLSocketFactory、CertificatePinner 参数在所读路径为null，不能据类名认定启用了Java固定证书。

全APK原生库字符串检查命中 libstartup.so 中的证书链、主机名及签名校验错误文字。原始结果：outputs/reqable-doc-review-2026-12-02/native-certificate-strings.json。这些只能证明存在校验代码，不能确定本次运行使用哪条校验路径。

官方FAQ：https://reqable.com/zh-CN/docs/faq/ssl 。本轮没有出现“独立成功、协同失败”，故不满足官方第1条的诊断前提。内置CA库、固定证书等仍需运行时错误或原生调用证据区分；不通过改sandbox或关闭证书校验冒充修复。

后续有效检查应取得 Muse/Tigon 的具体证书校验错误及实际信任来源，或开发方支持的调试日志；当前logcat按Muse PID过滤未取得相关错误。单纯反复安装同一CA、切语言或开启AES不能补齐上述证据。

---

时间：2026-12-02 20:26–20:32（Asia/Shanghai）。未注册、发码、提交登录或年龄验证，未清理 App 数据。

## 验收结果

| 检查 | 状态 | 证据 |
| --- | --- | --- |
| 协同采集 | 通过 | Android VPN Active type 1，NetBare；临时包含 Muse uid10051 和 Chrome uid10062 |
| PC 代理解密 | 通过 | 本轮前段显式连接127.0.0.1:9000，使用当前CA校验example.com，HTTP 200 |
| CA文件一致 | 通过 | PC、Android system、APEX及Chrome/Muse/Reqable进程根目录中的CA SHA256均为87721d8b32fb87c41ab94a9d7f2a94de0c45534af5de6a5c9de50eec2872e701 |
| MuMu普通HTTPS解密 | 失败 | Chrome打开现有reqable.com页面后，新CONNECT 4272于20:28:41.679040终止，Code为空，客户端SSL握手失败；Chrome UA；无解密GET/正文 |
| Chrome证书校验 | 失败 | PID11346日志20:26:54至20:28:41反复出现ssl_client_socket_impl.cc握手失败，net_error -202（ERR_CERT_AUTHORITY_INVALID） |
| 当前Reqable用户CA | 未安装 | /data/misc/user/0/cacerts-added仅有HTTP Toolkit CA与PCAPdroid CA；当前Reqable CA未在其中 |
| Muse原始POST | 受阻 | 现有Meta记录仍为CONNECT/客户端SSL握手失败；不能仅据此确认pinning；本轮只查看现有账号选择页，没有提交登录 |
| 恢复采集范围 | 通过 | 已移出临时Chrome；最终VPN Uids仅10051、20051，保持运行 |

## 重要边界

- Reqable安卓证书管理显示绿色“证书已安装”；当前CA名称为Reqable CA (Dec 2, 2026, 91834F0F)。这是安装检测结果，不证明每个App实际信任。
- 系统/APEX中有证书、甚至各进程可读同一证书，不等于Chrome已采用它。用户CA缺失是已确认的配置差异，是否补装即可解决仍待复测。
- 普通HTTPS同样失败，应先解决这一层，再判断Muse是否存在额外信任限制。未证实Muse pinning是唯一根因。
- example.com唯一查询参数测试因模拟器文字输入未生效，没有发送；本轮安卓对照依据是Chrome现有reqable.com页面同期请求与日志，不把PC测试当成安卓测试。
- Reqable工作台选中设备为vivo V2344A（MuMu设备名称）；192.168.1.219在这里并非足以判断本机流量。原先另有graph.facebook.com、hatch-api.meta.ai域名显示过滤，本轮临时加入reqable.com以观察对照。
- 查看Muse页面后，Meta目标CONNECT由21项增至26项，仍没有解密POST。检查结束已取消reqable.com显示筛选，恢复原有两个Meta域名。

## 下一步

已将当前PC的公开CA复制到MuMu的`/sdcard/Download/reqable-current-ca.crt`，没有安装、信任或更换证书。需要用户在安卓系统中安装为CA证书，完成安全确认后，再将Chrome临时纳入采集，重新测试普通HTTPS能否出现完整GET/HTTP响应。通过后再观察Muse已有会话的请求。

手动步骤：安卓设置中搜索“安装证书”，选择CA证书，从Download选择reqable-current-ca.crt。若已有同名证书、错误或安全提示内容不符，先记录实际提示，不删除其他证书、不重新生成CA。

computer-use技能禁止自动修改安全/隐私设置及处理安全权限请求，因此证书信任确认交给用户操作。未启用增强模式，未绕过浏览器安全警告。

## 20:43 用户安装后的复核

用户反馈已安装。现场只读检查发现用户证书区新增aee70405.0，主题为Reqable CA (Dec 2, 2026, 4072CB4C)，SHA256为36267dbd14d466277dcca0dc4c524d6b5da290d3a6b4cf40c388fb991d81eb74。

重新解析PC当前CA、预先复制的Download/reqable-current-ca.crt、Android APEX证书，三者仍为91834F0F，SHA256为87721d8b32fb87c41ab94a9d7f2a94de0c45534af5de6a5c9de50eec2872e701。当前用户证书区仍未检出该指纹。

结论：已新增Reqable用户证书，但与当前桌面采集CA不匹配。先由用户安装指定文件；本轮不把证书存在当成信任修复成功，没有执行新注册或重放API。

## 20:47 安装后复核及结论修正

系统日志确认用户进入Android设置的InstallCaCertificateWarning及文件选择器，CertInstaller于20:47:22识别1814字节内容为CA（got a CA cert），随后安装器关闭。用户反馈安装完成。用户CA目录未新增91834F0F；但现场再次读取system、APEX及Download/PC-CA-91834F0F.crt，三者指纹均与PC当前CA一致。

修正：此前把“用户目录未新增”直接表述为“未正确安装”证据不足。正确CA已经存在系统信任目录，重复安装可能不产生新的用户CA文件；本次安装最终是否改变信任行为仍需真实HTTPS复测。不能继续仅依据用户目录要求反复安装，也不能保证补装用户CA能解决。下一步转向采集实际生效配置与新HTTPS请求，而非继续重装。
