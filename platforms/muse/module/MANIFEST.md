# Muse 注入模块（唯一权威版本）

- `classes.dex` sha256：`0f81b1ecff6d7ef5f7863055a336da961f573946143ed59bf7478da6dec3cccd`
- 文件：`musetest-0f81b1ec.apk`（22213 字节）
- 加载路径：`/data/data/com.facebook.aura/cache/lspatch/com.dsh.musetest/3459146845.apk`
- 取回方式：`adb shell su -c 'cp ... /data/local/tmp/m.apk'` 后 `adb pull`（二进制安全）
- 构建脚本：`tools/build_module_capture.py`；反编译源码修正：`tools/fix_decompiled.py`

## 为什么只有这一份

此前存在多个互不相等的 `classes.dex`，导致「设备上跑的到底是哪份源码」说不清。
现在以设备现役 DEX 为唯一基线，任何改动都必须基于本目录重建，并在此更新哈希。

| 时期 | dex sha256 前缀 | 状态 |
| --- | --- | --- |
| 原始现役 | `fb3fc980` | 已被本版取代（仅存于 git 历史） |
| **当前现役** | **`0f81b1ec`** | **本目录唯一版本** |

## 本版改动（2026-12-08 23:20）

目的：抓取原先只能看到对象引用的两类内容。

1. **Multipart 请求体**：新增 `reflectFields()` 通用反射 dump。
   原先 `HatchRequestBody$Multipart` 只输出 `Multipart@ad72379`，现在输出每个 part 的
   `name` / `bytes` / `contentType` / `filename`。
   首个实测样本：`thrift_protocol=compact`、`cmethod=gzip`、第三个 part 是 gzip 压缩的 thrift 批次。
2. **响应体**：`afterHookedMethod` 增加 `RESP_BODY[...]`，输出 `HatchHttpResponse` 全字段。
3. **去掉 `bytesToText` 的 4096 字节上限**：否则 multipart 永远只抓到前 4 KB。

## 编译要点（踩过的坑）

- **Xposed API 桩不能编进 dex**：LSPosed 检测到模块 APK 内含
  `de.robv.android.xposed.*` 会直接拒绝加载，报
  `The Xposed API classes are compiled into the module's APK`。
  正确做法：桩先编成 jar，只作为 `javac -classpath` 依赖。
- **改 dex 后必须重签名**：否则模块加载失败（日志无任何输出、18081 端口不通）。
- **d8 需要 Java 11+**：本机 PATH 是 Java 8，需用
  `D:\systemCache\muse-appium-runtime\jdk`（OpenJDK 17）并设置 `JAVA_HOME`。
- 反编译源码本身有几处无法直编：不可达语句、原始类型集合、try/catch 双赋值的 `final` 局部变量，
  全部由 `tools/fix_decompiled.py` 修正。

## 实测产物

- `outputs/mitm/nmod2.log`：采集原始日志
- `outputs/mitm/analytics-full.bin`：解压后的 thrift 批次
- 提取与归类脚本原为 `tools/parse_analytics.py` / `tools/parse_analytics_events.py`，
  2026-12-14 清理时删除（一次性分析脚本，可从 git 历史取回）；
  采集本身由模块的 `dumpBody`/`dumpResponse` 完成，不依赖它们
