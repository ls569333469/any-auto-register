# Muse 已有材料保全索引（脱敏）

- 保全时间：2026-12-01 11:43:49 Asia/Shanghai
- 采集目录：`D:\systemCache\muse-capture-20261201-1143-6a753ae4`
- 原则：只复制已有原件，不移动、不覆盖 Downloads 与 muse-shifter-capture 源文件；不启动旧 Playwright 配置目录；不重开已不在桌面的候补窗口；不开始新注册。
- 本索引只保留主机/路径/HTTP 状态、条目数、时间跨度和哈希。不含 query、正文、Cookie、Authorization、邮箱、Token、验证码或完整代理 URL。Downloads 源路径中的用户目录已替换为 `<user>`。

## 窗口缺口

2026-12-01 约 11:40 Asia/Shanghai 现场核对：可见窗口中没有 Muse / 等候名单 / DevTools / Playwright Chromium；当前可见 Chrome 窗口不是候补页，也没有 9222 等远程调试端口。因此无法从现有候补无痕窗口再导出第四份现场 HAR，也无法核对该窗口的 URL、候补文案或 Network 起点。按方案 A：不重开该窗口，不启动旧 Playwright 配置目录恢复会话。窗口缺失及第四份 HAR 未能导出，记为证据缺口。

## 覆盖范围结论

已保全 Downloads 中三份用户原件（复制后哈希一致），以及 muse-shifter-capture 中的 chrome-netlog-2/3/4/5 及其 snap。这三份 HAR 合计可用于对照既有前置、发码、验码和资料提交 403 记录，但不能称为一次完整新注册全链，也不能构成候补成功的完整契约。session-5 仅有 netlog，对应 HAR 此前未导出。现有候补窗口已不在桌面，第四份窗口现场 HAR 未能导出。本轮保全失败点不得写成已有完整成功契约。

## 从 Downloads 复制的 HAR 原件

| 文件 | 字节 | 源 mtime（Asia/Shanghai） | SHA-256 | 解析 | 条目数 | 时间跨度 |
| --- | ---: | --- | --- | --- | ---: | --- |
| muse.ai.har | 5367566 | 2026-11-29 23:46:11 Asia/Shanghai | `a96db0b7682d52994f4743027a0cc7e43950c29926241627f62925a580fbc653` | JSON/HAR 通过 | 96 | 2026-11-29 23:42:12 Asia/Shanghai ~ 2026-11-29 23:45:31 Asia/Shanghai（199s） |
| muse3.ai.har | 18519504 | 2026-11-30 00:15:43 Asia/Shanghai | `cdc550b80117c36e8388144e2aa1db5538d1b5bedacc17dca355592182e2a837` | JSON/HAR 通过 | 246 | 2026-11-30 00:06:36 Asia/Shanghai ~ 2026-11-30 00:15:33 Asia/Shanghai（536s） |
| muse4.ai.har | 20113810 | 2026-11-30 00:26:56 Asia/Shanghai | `0f7dce8b41e9afbea3d522c6a5736df5c3f9b1e568ca30a7316c431d49a076f2` | JSON/HAR 通过 | 275 | 2026-11-30 00:24:04 Asia/Shanghai ~ 2026-11-30 00:26:48 Asia/Shanghai（164s） |

### muse.ai.har

覆盖 bootstrap、OIDC 回调、年龄验证与鉴权检查一类前置请求，不是一次完整新注册全链，也不含候补成功终点的完整现场导出。

关键 `/api/auth/native/*` 状态计数：

无 `/api/auth/native/*` 请求。

非静态业务/页面路径（已去 query/fragment；静态资源只计次数）：

| 主机/路径 | 状态 | 次数 |
| --- | ---: | ---: |
| `https://muse.ai/api/falco` | 200 | 8 |
| `https://muse.ai/` | 307 | 1 |
| `https://muse.ai/access/verification` | 200 | 1 |
| `https://muse.ai/api/auth/check` | 403 | 1 |
| `https://muse.ai/api/consent/status` | 200 | 1 |
| `https://muse.ai/api/hatch/age-verification/status` | 200 | 1 |
| `https://muse.ai/api/marketing/x-marketing/pixel/context` | 200 | 1 |
| `https://muse.ai/b285ce8087e921d8/script.js` | 200 | 1 |
| `https://muse.ai/b285ce8087e921d8/view` | 200 | 1 |
| `https://muse.ai/i18n/zh_CN.85c0315a.json` | 200 | 1 |

静态或资源类请求次数：77（`/_next/static`、图片、字体等，不逐条列出）。

其他主机仅统计出现次数（不列路径）：

- `auth.meta.com`：2


### muse3.ai.har

覆盖发码、验码与资料提交，可见 register-completion HTTP 403；不能称为候补成功全链，也不能代替第四份窗口 HAR。

关键 `/api/auth/native/*` 状态计数：

- `restart`：HTTP 201 × 2
- `send-otp`：HTTP 201 × 1
- `confirm-otp`：HTTP 200 × 1
- `register-completion`：HTTP 403 × 1

非静态业务/页面路径（已去 query/fragment；静态资源只计次数）：

| 主机/路径 | 状态 | 次数 |
| --- | ---: | ---: |
| `https://muse.ai/api/falco` | 200 | 16 |
| `https://muse.ai/api/auth/caa-events` | 202 | 12 |
| `https://api.muse.ai/patrique/videos/4x5` | 200 | 4 |
| `https://api.muse.ai/patrique/videos/4x5` | 204 | 4 |
| `https://api.muse.ai/patrique/images` | 200 | 2 |
| `https://api.muse.ai/patrique/images` | 204 | 2 |
| `https://auth.muse.ai/aymh/` | 302 | 2 |
| `https://muse.ai/api/auth/native/restart` | 201 | 2 |
| `https://muse.ai/` | 200 | 1 |
| `https://muse.ai/animations/muse-brand-loader-middle-out.json` | 200 | 1 |
| `https://muse.ai/api/auth/native/confirm-otp` | 200 | 1 |
| `https://muse.ai/api/auth/native/register-completion` | 403 | 1 |
| `https://muse.ai/api/auth/native/send-otp` | 201 | 1 |
| `https://muse.ai/api/consent/status` | 200 | 1 |
| `https://muse.ai/api/marketing/x-marketing/pixel/context` | 200 | 1 |
| `https://muse.ai/b285ce8087e921d8/script.js` | 200 | 1 |
| `https://muse.ai/b285ce8087e921d8/view` | 200 | 1 |
| `https://muse.ai/i18n/zh_CN.85c0315a.json` | 200 | 1 |
| `https://muse.ai/videos/avatars/hatch_connecting.mp4` | 206 | 1 |

静态或资源类请求次数：85（`/_next/static`、图片、字体等，不逐条列出）。

其他主机仅统计出现次数（不列路径）：

- `x-marketing.fbthirdpartypixel.com`：21
- `www.google.com`：13
- `analytics.tiktok.com`：11
- `scontent.xx.fbcdn.net`：7
- `www.googletagmanager.com`：5
- `tr.snapchat.com`：5
- `bat.bing.com`：4
- `ad.doubleclick.net`：3
- `analytics.twitter.com`：3
- `googleads.g.doubleclick.net`：3
- `www.google.co.jp`：3
- `adservice.google.com`：3
- `sc-static.net`：2
- `11600452.fls.doubleclick.net`：2
- `px.ads.linkedin.com`：2
- `t.co`：2
- `12919106.fls.doubleclick.net`：2
- `17856703.fls.doubleclick.net`：2
- `www.googleadservices.com`：2
- `pixel.tapad.com`：2
- `www.facebook.com`：1
- `www.instagram.com`：1
- `auth.meta.com`：1
- `www.redditstatic.com`：1
- `snap.licdn.com`：1
- `static.ads-twitter.com`：1
- `pixel-config.reddit.com`：1
- `alb.reddit.com`：1
- `analytics-ipv6.tiktokw.us`：1


### muse4.ai.har

覆盖发码、再次发码、验码与资料提交，可见 register-completion HTTP 403；不能称为候补成功全链，也不能代替第四份窗口 HAR。

关键 `/api/auth/native/*` 状态计数：

- `restart`：HTTP 201 × 2
- `send-otp`：HTTP 201 × 2
- `confirm-otp`：HTTP 200 × 1
- `register-completion`：HTTP 403 × 1

非静态业务/页面路径（已去 query/fragment；静态资源只计次数）：

| 主机/路径 | 状态 | 次数 |
| --- | ---: | ---: |
| `https://muse.ai/api/auth/caa-events` | 202 | 16 |
| `https://muse.ai/api/falco` | 200 | 13 |
| `https://api.muse.ai/patrique/videos/4x5` | 200 | 9 |
| `https://api.muse.ai/patrique/videos/4x5` | 204 | 9 |
| `https://api.muse.ai/patrique/images` | 200 | 3 |
| `https://api.muse.ai/patrique/images` | 204 | 3 |
| `https://auth.muse.ai/aymh/` | 302 | 2 |
| `https://muse.ai/api/auth/native/restart` | 201 | 2 |
| `https://muse.ai/api/auth/native/send-otp` | 201 | 2 |
| `https://muse.ai/videos/avatars/hatch_connecting.mp4` | 206 | 2 |
| `https://muse.ai/` | 200 | 1 |
| `https://muse.ai/animations/muse-brand-loader-middle-out.json` | 200 | 1 |
| `https://muse.ai/api/auth/native/confirm-otp` | 200 | 1 |
| `https://muse.ai/api/auth/native/register-completion` | 403 | 1 |
| `https://muse.ai/api/consent/status` | 200 | 1 |
| `https://muse.ai/api/marketing/x-marketing/pixel/context` | 200 | 1 |
| `https://muse.ai/b285ce8087e921d8/script.js` | 200 | 1 |
| `https://muse.ai/b285ce8087e921d8/view` | 200 | 1 |
| `https://muse.ai/i18n/ja_JP.f5e9d5d6.json` | 200 | 1 |

静态或资源类请求次数：94（`/_next/static`、图片、字体等，不逐条列出）。

其他主机仅统计出现次数（不列路径）：

- `x-marketing.fbthirdpartypixel.com`：21
- `www.google.com`：13
- `scontent.xx.fbcdn.net`：13
- `analytics.tiktok.com`：11
- `www.googletagmanager.com`：5
- `tr.snapchat.com`：5
- `bat.bing.com`：4
- `ad.doubleclick.net`：3
- `googleads.g.doubleclick.net`：3
- `adservice.google.com`：3
- `www.google.co.jp`：3
- `sc-static.net`：2
- `t.co`：2
- `analytics.twitter.com`：2
- `px.ads.linkedin.com`：2
- `11600452.fls.doubleclick.net`：2
- `17856703.fls.doubleclick.net`：2
- `12919106.fls.doubleclick.net`：2
- `www.googleadservices.com`：2
- `pixel.tapad.com`：2
- `www.facebook.com`：1
- `www.instagram.com`：1
- `auth.meta.com`：1
- `static.ads-twitter.com`：1
- `www.redditstatic.com`：1
- `snap.licdn.com`：1
- `pixel-config.reddit.com`：1
- `alb.reddit.com`：1
- `analytics-ipv6.tiktokw.us`：1

## 从 muse-shifter-capture 复制的 netlog / snap

| 文件 | 字节 | 源 mtime（Asia/Shanghai） | SHA-256 | 流式扫描摘要 |
| --- | ---: | --- | --- | --- |
| chrome-netlog-2.json | 31299808 | 2026-11-30 00:06:01 Asia/Shanghai | `97542bcc6c61c43571a4ced506e0fd65146d79b7f50c07fea7b40df9d96d1146` | muse.ai URL 约 5172 次；restart×4, send-otp×4, confirm-otp×4, register-completion×4 |
| chrome-netlog-3.json | 32283830 | 2026-11-30 00:17:07 Asia/Shanghai | `6f5bc0843d7befe7912ec3b562fb9c69c1b7b0d3724962102440bba2293a2371` | muse.ai URL 约 7646 次；restart×16, send-otp×8, confirm-otp×8, register-completion×8 |
| chrome-netlog-3-snap.json | 21832439 | 2026-11-30 00:08:35 Asia/Shanghai | `9b18d5cfe4a4f2ba610f16535722ba026766c2b5ef4c25695b133407b4f8777b` | muse.ai URL 约 4276 次；restart×8, send-otp×4, confirm-otp×4, register-completion×4 |
| chrome-netlog-4.json | 31262041 | 2026-11-30 00:57:29 Asia/Shanghai | `9bc3948b50b6e41e62763937f9181f5bd5e32e29b2d247f8eeff8ea33e8b1e2d` | muse.ai URL 约 5982 次；restart×8, send-otp×8, confirm-otp×4, register-completion×4 |
| chrome-netlog-4-snap.json | 23354213 | 2026-11-30 00:27:11 Asia/Shanghai | `0d930654be4792741eab6add68df8a8aad5feb84fcb7d34bd94481a352f0b608` | muse.ai URL 约 5479 次；restart×8, send-otp×8, confirm-otp×4, register-completion×4 |
| chrome-netlog-5.json | 31450400 | 2026-11-30 23:06:16 Asia/Shanghai | `a19540261b58a5d3dfe8c6f3829df606463fd0427dee8324bd08e4d15bc8041a` | muse.ai URL 约 4330 次；restart×8, send-otp×4, confirm-otp×4, register-completion×4 |
| chrome-netlog-5-snap.json | 26726008 | 2026-11-30 21:58:44 Asia/Shanghai | `4dc68f9841f2ee410376063da7ec874671ead9b369af464c8502677f3e376d73` | muse.ai URL 约 3569 次；restart×8, send-otp×4, confirm-otp×4, register-completion×4 |

netlog 次数是流式字符串扫描，不是 HTTP 状态计数，也不能当作一次完整新注册全链。session-5 仅有 netlog，对应 HAR 此前未导出。

## muse-shifter-capture 源目录清单（只读，未改源文件）

| 名称 | 类型 | 字节 | mtime（Asia/Shanghai） | SHA-256 | 说明 |
| --- | --- | ---: | --- | --- | --- |
| age-verification-2026-11-29 | dir |  | 2026-11-29 23:47:19 Asia/Shanghai | — | 源目录仅做清单，不复制会话配置或资料目录，本轮未启动。 |
| baseline-ip-23-39.json | file | 532 | 2026-11-29 23:39:40 Asia/Shanghai | `289938898f6dd6a9acec8983b215979acb0084c52515a56f0386ea7f94423fed` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| baseline-ip.json | file | 541 | 2026-11-30 00:23:47 Asia/Shanghai | `07b7fb2312f15aaf81db6783dc7834567626f71f9bb01f0f91ec01f48f4b61a0` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| check_netlog4_lang.py | file | 673 | 2026-11-30 00:24:37 Asia/Shanghai | `d61a88c6e8a4e3a11f3289a1a23e72716ac029e4eb7d2c79c794e2c4e61c6f2c` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| chrome-netlog-2.json | file | 31299808 | 2026-11-30 00:06:01 Asia/Shanghai | `97542bcc6c61c43571a4ced506e0fd65146d79b7f50c07fea7b40df9d96d1146` | 已复制到采集目录 netlogs/。 |
| chrome-netlog-3-snap.json | file | 21832439 | 2026-11-30 00:08:35 Asia/Shanghai | `9b18d5cfe4a4f2ba610f16535722ba026766c2b5ef4c25695b133407b4f8777b` | 已复制到采集目录 netlogs/。 |
| chrome-netlog-3.json | file | 32283830 | 2026-11-30 00:17:07 Asia/Shanghai | `6f5bc0843d7befe7912ec3b562fb9c69c1b7b0d3724962102440bba2293a2371` | 已复制到采集目录 netlogs/。 |
| chrome-netlog-4-snap.json | file | 23354213 | 2026-11-30 00:27:11 Asia/Shanghai | `0d930654be4792741eab6add68df8a8aad5feb84fcb7d34bd94481a352f0b608` | 已复制到采集目录 netlogs/。 |
| chrome-netlog-4.json | file | 31262041 | 2026-11-30 00:57:29 Asia/Shanghai | `9bc3948b50b6e41e62763937f9181f5bd5e32e29b2d247f8eeff8ea33e8b1e2d` | 已复制到采集目录 netlogs/。 |
| chrome-netlog-5-snap.json | file | 26726008 | 2026-11-30 21:58:44 Asia/Shanghai | `4dc68f9841f2ee410376063da7ec874671ead9b369af464c8502677f3e376d73` | 已复制到采集目录 netlogs/。 |
| chrome-netlog-5.json | file | 31450400 | 2026-11-30 23:06:16 Asia/Shanghai | `a19540261b58a5d3dfe8c6f3829df606463fd0427dee8324bd08e4d15bc8041a` | 已复制到采集目录 netlogs/。 |
| chrome-profile | dir |  | 2026-11-29 23:39:50 Asia/Shanghai | — | 源目录仅做清单，不复制会话配置或资料目录，本轮未启动。 |
| chrome-profile-2 | dir |  | 2026-11-30 00:06:01 Asia/Shanghai | — | 源目录仅做清单，不复制会话配置或资料目录，本轮未启动。 |
| chrome-profile-3 | dir |  | 2026-11-30 00:17:07 Asia/Shanghai | — | 源目录仅做清单，不复制会话配置或资料目录，本轮未启动。 |
| chrome-profile-4 | dir |  | 2026-11-30 00:57:29 Asia/Shanghai | — | 源目录仅做清单，不复制会话配置或资料目录，本轮未启动。 |
| chrome-profile-5 | dir |  | 2026-11-30 23:06:16 Asia/Shanghai | — | 源目录仅做清单，不复制会话配置或资料目录，本轮未启动。 |
| extract_403.py | file | 1285 | 2026-11-30 00:13:36 Asia/Shanghai | `87840bf580e04e1927ba2e45a0fd56b840bb50e04b7e55b47e58fd04a2f77ca8` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| extract_403_event.py | file | 1018 | 2026-11-30 00:14:15 Asia/Shanghai | `0ad805fb2aedd7df9ec0b6d930d11a5ff49a0404ffc5c8a1261ae2b1db5116a4` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| extract_403_event2.py | file | 855 | 2026-11-30 00:14:34 Asia/Shanghai | `9f78fa5e97af88fc3ee63bbdff39f152a638c61d2425354773301d45bedeef53` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| extract_403_stream.py | file | 1107 | 2026-11-30 00:13:56 Asia/Shanghai | `3e3a9f735db579cd8ff0beea2983397815ccc08109d914b4e2856dbeeece1188` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| extract_netlog3_redacted.py | file | 9157 | 2026-11-30 00:09:16 Asia/Shanghai | `96d80ae56e79b5d4a221b34e8d8c34c30e1f145ea8e8c7f0dbcce2cfbea6b1ef` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| extract_netlog3_targeted.py | file | 2497 | 2026-11-30 00:11:15 Asia/Shanghai | `4f445332e282d353cb6fc19b0c9b5f443568caf0f8234cc976817db87e126368` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| extract_netlog4_auth.py | file | 4053 | 2026-11-30 00:27:12 Asia/Shanghai | `b86401fd97a3e92bdd38168fcec13fe06f76b84d681f03ce188663ab57eddbaf` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| extract_netlog5_api.py | file | 3854 | 2026-11-30 21:58:52 Asia/Shanghai | `d02b4234850759ae162cc160afb0a01e49bf9fe8820f101c29deb9631204f1cb` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| extract_netlog5_auth.py | file | 4210 | 2026-11-30 21:57:45 Asia/Shanghai | `33ee9b71f197c2b2ee307919011099a4807e63f28b90a119c653ec2f07ab22e9` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| extract_netlog5_src.py | file | 2116 | 2026-11-30 21:59:43 Asia/Shanghai | `afd466cf37b8bdf3c952855df1bfb4db3537dbdbd73520a7db48acd4a8332b06` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| extract_netlog5_win.py | file | 2650 | 2026-11-30 21:59:18 Asia/Shanghai | `151aedb62b8dcaf478b7e1ce31ec4d0942ed79d1ba915cf3618e65d5eb28ceae` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| extract_otp_register.py | file | 2819 | 2026-11-30 00:11:53 Asia/Shanghai | `7788f5918f228ffa1303d920a208dadb1f3f99b4833e0fc5d09add3450a2f615` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| extract_secret.py | file | 788 | 2026-11-29 23:37:02 Asia/Shanghai | `cb43ccca56285b4aa63120947ab1a01a4443afbc72d6ceaedd1bc94d63f6ab8b` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| extract_sid2101.py | file | 1191 | 2026-11-30 00:13:18 Asia/Shanghai | `ec473e63a11ca0b136a164af25760181a54c17b2f1d4e9a5c2a20d28cb33a321` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| extract_source_status.py | file | 2422 | 2026-11-30 00:12:43 Asia/Shanghai | `10bc73a11a1c40d6cfa37336af4c18f021d51868c2628270cfde93d111b67af9` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| forwarder-2026-11-29.log | file | 13532 | 2026-11-29 23:56:34 Asia/Shanghai | `d67be7c2ab16813a225af48820d8cf951cfe463b9a9ca3fad84e4432c048d09e` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| forwarder-2026-11-30.log | file | 72867 | 2026-11-30 23:06:17 Asia/Shanghai | `efaa1ed285d3cb4aea65fc810f000d6876ab9685ad6279112315a57db41b869d` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| forwarder-launch-2026-11-30-2149.err.log | file | 0 | 2026-11-30 21:51:10 Asia/Shanghai | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| forwarder-launch-2026-11-30-2149.out.log | file | 0 | 2026-11-30 21:51:10 Asia/Shanghai | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| local_forward_proxy.py | file | 13139 | 2026-11-29 23:37:17 Asia/Shanghai | `ddf10783d17df8b58b4f810a1e74b5da6f211811994413d4b125e6ce0116dd60` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| netlog-3-403-event.md | file | 4014 | 2026-11-30 00:14:34 Asia/Shanghai | `cf76e751f6751a7acec52e8f53c35190bad9104886e898e6b613f5bff13cab28` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| netlog-3-403-stream.md | file | 2108 | 2026-11-30 00:13:56 Asia/Shanghai | `be3512feb19edc178a0e93a56a66c6de78ca9623d451008a00606bcb8c88a4dc` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| netlog-3-403-streamid.md | file | 635 | 2026-11-30 00:14:15 Asia/Shanghai | `2ce5ea2bb52cc2b7b75a4456057687f3fffa7daefbd3618cc8b66812c5554de8` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| netlog-3-403.md | file | 869 | 2026-11-30 00:13:36 Asia/Shanghai | `0c69f029a017d392ca95b964e6bf69699e231e7eac584c44e080fdb6a1557094` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| netlog-3-otp-register.md | file | 21776 | 2026-11-30 00:11:54 Asia/Shanghai | `76a3f1be650a5bae2a9f642118d8aa20761b7e60072297bc040aac25b3c49233` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| netlog-3-redacted-summary.md | file | 18930 | 2026-11-30 00:09:22 Asia/Shanghai | `4b1dad47e24d3713587af39a7f4fce20ddcfdc537f8c32054b37b9b1bda8c6bd` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| netlog-3-sid2101.md | file | 247 | 2026-11-30 00:13:18 Asia/Shanghai | `c39208fb443904701cdad8aa4c5f43417a2022375bf4489b68b84eebf839457e` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| netlog-3-source-status.md | file | 689 | 2026-11-30 00:12:44 Asia/Shanghai | `a994d4c6c21ab8b54c2c186d4a5e88295de6271ac61cfff7f4f06ea60f2b0913` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| netlog-3-targeted.md | file | 2777 | 2026-11-30 00:11:17 Asia/Shanghai | `653df150f453ff9404cc038ac38ea69e23f321e482ec7e4d673b5a64d32d52c9` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| netlog-4-auth-redacted.md | file | 7437 | 2026-11-30 00:27:12 Asia/Shanghai | `191ade015613384e567b84b911442d7f8cf4000a0dbc8127d16f6183fb79f5c4` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| netlog-5-api-redacted.md | file | 1282 | 2026-11-30 21:58:52 Asia/Shanghai | `1496a8822bab59d8c63bc7a3aae28b14844f5e9ea16c2b099843d6a51eea38bf` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| netlog-5-auth-redacted.md | file | 8754 | 2026-11-30 21:57:46 Asia/Shanghai | `b36588133223e986dd8b810b63520eca961e506f3bd7818e99bb00849c033fa8` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| probe_forwarder_ip.py | file | 1610 | 2026-11-29 23:37:34 Asia/Shanghai | `8b83f1dc80064d5aab912f616df73b5ddecfcd6add4fa05fbb89297b767e9f7b` | 仅清单与哈希，不复制（可能含提取脚本或已有摘要）。 |
| shifter_proxy_url | file | 69 | 2026-11-29 23:37:07 Asia/Shanghai | — | 含连接密钥类内容，不复制、不摘录正文，短密钥文件的哈希亦不写入索引。 |

## Playwright 配置目录

目录仍在磁盘：`D:\systemCache\playwright_chromiumdev_profile-8tjNSb`，本轮核对其存在且未启动。目录对象 mtime 观测为 2026-12-01 01:26:20 Asia/Shanghai。父代理此前记录内部文件约在 2026-11-30 22:50–23:06。本轮禁止启动该配置目录，未刷新、未清 Cookie、未用它恢复会话。

## 未做

- 未开始方案 B 新注册，未向官网发码或开户。
- 未部署、未 commit/push、未改产品代码或 .env，未停止 :8000 / :18080。
- 未启动 `playwright_chromiumdev_profile-8tjNSb`，未刷新或清理 Cookie。
- 第四份候补窗口现场 HAR 未能导出，已记为缺口。
