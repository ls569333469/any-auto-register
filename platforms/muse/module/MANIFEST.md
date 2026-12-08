# Muse 注入模块（唯一权威版本）

- `classes.dex` sha256：`fb3fc980caef067274d312dce1931ee228307c3a1de2a893c4d06f9f065a38aa`
- 来源：设备 `/data/data/com.facebook.aura/cache/lspatch/com.dsh.musetest/3459146845.apk`
- 取回方式：`adb shell su -c 'cp ... /data/local/tmp/m.apk'` 后 `adb pull`（二进制安全）
- 取回时间：2026-12-08

## 为什么只有这一份

此前存在三个互不相等的 `classes.dex`：

| 版本 | sha256 前缀 | 状态 |
| --- | --- | --- |
| 设备现役 | `fb3fc980` | **本目录保留的唯一版本** |
| 本地加固构建 | `a2255b22` | 已删除（从未在设备运行） |
| 本地基线构建 | `d3ff552c` | 已删除（从未在设备运行） |

留三份只会让「设备上跑的到底是哪份源码」永远说不清。现在以设备现役 DEX 为唯一基线，
任何改动都必须基于本目录重建，并在 `MANIFEST.md` 更新哈希。
