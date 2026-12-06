# 36 MusE 待回答问题清单（第二轮·含字段中文备注）

日期：2026-12-05。**只有问题，没有结论。**
说明：文中每个字段**首次出现时都附中文释义**；完整释义表见 [37 字段释义](37-MUSE-FIELD-GLOSSARY-ZH.md)。

前置：`muse-re/QA-13-VERIFY.md` 已回答第一轮 13 问，本文不复述已答内容。

---

## 0. 第一轮 13 问的处理状态（附术语）

| # | 状态 | 采纳要点（括号内为中文释义） |
| --- | --- | --- |
| Q1 | 已答（B 级） | 判定是加权，非二元布尔；设备侧关键在「身份根」而非机型 |
| Q2 | 已答（B/A） | 倾向「建号时落定」+「建号环境」 |
| Q3 | 已答（C 级） | 客户端不缓存 `age_verification/status`（年龄验证状态接口） |
| Q4 | 已答（A→B） | 并发差可能来自 `already_loading`（同一流程已有请求在处理）/ `superseded_attempt`（本次尝试被后续请求顶掉） |
| Q5 | 已答（C 级） | 客户端不传 IP，只能实验 |
| Q6 | 已答（A 级） | `id_for_aymh`（AYMH 设备身份 ID，同时是机器码）可跨会话复用 |
| Q7 | 已答（A 级） | `save_account`（把账号登记为"本机已保存账号"）不迁移归属 |
| Q8 | 已答（A/B） | `has_accepted_tos`（是否接受 HATCH 披露条款）与 `has_accepted_meta_ai_tos`（是否接受 Meta AI 条款）是两条独立条款 |
| Q9 | 已答（A/C） | 无自助离开候补；`dbl_provision`（设备登录态开通）与自然开通是两条路径 |
| Q10 | 已答（A 级） | 设备身份根共 6 项 + USDID 缺失标记 |
| Q11 | 已答（C 级） | 客户端无「单设备建号计数」逻辑 |
| Q12 | 已答（A/B） | 404 更像「待补名字」（`NAME_REQUIRED` 状态），不是 `save_account` 造成 |
| Q13 | 已答（A 级） | `checkpoint/status`（人机/身份复核状态）与 `age_verification`（年龄验证）是独立两层 |

---

## R1. 「USDID 缺失」这条结论与实测冲突 —— 权重到底多少？

**术语先说明**

| 名称 | 中文含义 |
| --- | --- |
| `X-Meta-USDID` | 设备唯一标识的**签名令牌**（JWS 格式，不是随便编的字符串） |
| `X-Meta-USDID-Missing` | 是否**缺少** USDID：值 `"1"` = 缺；空串 = 有 |
| `X-FB-Integrity-Machine-Id` | 设备**机器码**（与 `id_for_aymh` 同源） |
| `X-FB-Device-ID` | App **安装级**设备 UUID（必须与请求体 `device_id` 一致） |
| `X-ANDROID-ID` | 系统 `android_id`（同一次系统安装内稳定） |
| `X-FB-Family-Device-Id` | 家族设备 ID（同一用户多设备归组） |

**反证（我方实测，MuMu 真机环境）**

```
X-Meta-USDID            = ''        （空，没有签名令牌）
X-Meta-USDID-Missing    = '1'       （= 缺 USDID）
X-FB-Integrity-Machine-Id = 06kRa2G4CXSx8hHxuZoe1496
X-FB-Device-ID            = 3b25749b-d2d1-4a55-9102-6dc8396b449c
X-ANDROID-ID              = d64f11798606588d
X-FB-Family-Device-Id     = 1162EEBC-24EC-4FE4-A211-37B1985D42F9
```

**这台设备同样缺 USDID（`Missing:1`），但用它查询大量账号的结果是 `NOT_REQUIRED`（不需要年龄验证）。**

**要确认**
1. `X-Meta-USDID-Missing:1` 到底参与判定，还是只是「不上报完整令牌」的中性标记？
2. 若参与，为什么缺 USDID 的设备能拿到 `NOT_REQUIRED`？是否说明**账号侧权重 > 设备侧**？
3. 若只是加权项，它的相对权重能否从现有数据估出？

---

## R2. `accept_tos` 的第二个字段：我们传错了？

**术语先说明**

| 名称 | 中文含义 |
| --- | --- |
| `accept_tos` | 接受**披露条款**的接口（HATCH disclosure） |
| `disclosure_version` | 条款**版本号**，例如 `HATCH_ROW_v0` |
| `disclosure_text` | 条款**正文**（日文全文） |
| `disclosure_entity` | 条款涉及的**实体**——**客户端模型里没有这个字段** |
| `has_accepted_tos` | 是否已接受 HATCH 条款（账号作用域） |

**客户端模型**：`AcceptTosRequestJson{disclosure_version, disclosure_text}`
**我们的报文**：`{"disclosure_version": version, "disclosure_entity": ""}`

**要确认**
1. 是否必须传 `disclosure_text`，且与 `/hatch/tos_status`（条款状态接口）里的 `disclosure_text` **逐字一致**？
2. 传错字段会不会「仍返回 200 success 但不记账」——这正是我们观测到的现象？
3. `disclosure_text` 的长度/编码要求（日文全文？是否需要 hash？）

---

## R3. 「并发差 = 会话互顶」这条解释在单机条件下能否验证？

**术语先说明**

| 名称 | 中文含义 |
| --- | --- |
| `already_loading` | 同一认证流程已有请求在处理中（第二次会被拒绝） |
| `superseded_attempt` | 本次尝试被后续请求取代 |
| worker | 我们批量工具里的并发单元（每个 worker 提交 1 单） |
| 会话 | 一次 App 登录态（含 token / cookie） |

**要确认**
1. 单台设备、单 App 实例下，是否**根本不可能**得到两个独立会话（所以「2 worker 各自独立 jar」实验不可行）？
2. 若不可行，我们「并发 2 → 28 单里 22 个 `REQUIRED`」是否就该归因为**会话互顶**，而不是服务端按密度打分？
3. 若想测「服务端是否按密度打分」，唯一干净变量是不是「**单会话、只改提交间隔**」？

---

## R4. 老号「快照」的判定方法

**术语先说明**

| 名称 | 中文含义 |
| --- | --- |
| 快照 | 建号那一刻把判定结果写死，之后不再重算 |
| 实时 | 每次查询都按当前信号重新计算 |
| 状态写入 | 任何会改变账号状态的调用（不只是读） |

**要确认**
1. 哪些动作算「状态写入」：`accept_tos` / `save_account` / 重新 `start`（重新发起注册流程）/ 只是 GET？
2. 对比哪些字段才能区分「快照」与「实时」：只看 `age_verification.state`（年龄验证状态），还是要连 `activation_statuses`（激活状态接口）的 26 个字段一起比？

---

## R5. `activation_statuses` 26 字段里，判断「真正可用」必须读哪些？

**术语先说明**

| 字段 | 中文含义 |
| --- | --- |
| `ccv_status` | **信用卡年龄确认**状态（`NOT_REQUIRED`/`CCV_REQUIRED`/`BLOCKED`/未识别） |
| `waitlist_available` | 候补是否对本账号开放 |
| `has_cleared_acquisition` | 是否已「清出获取环节」（越过邀请/候补） |
| `requires_name` | 是否需要补名字 |
| `retos` | 「重新确认条款」的载荷（非空即需重签） |
| `is_vm_type_selection_required` | 是否需要选择虚拟机机型 |
| `hatch_wearables_linked` | 是否已关联穿戴设备 |
| `waitlist_status` | 候补状态（`WAITLISTED` 已进候补 / `LIMITED` 受限 / `ADMITTED` 已放行 / `ACTIVATED` 已激活） |
| `isFullyActivated()` | 客户端的「完全可用」判定函数 |

我们从未把该接口的完整响应（26 字段）落库，只读过 `waitlist_status` / `has_hatch_access`（是否有访问资格）/ `has_provisioned_vm`（是否已分配虚拟机）。

**要确认**
1. `isFullyActivated()` 实际依赖的**最小字段集合**是哪几个？
2. 上表这些字段中，哪些**必然参与**、哪些只在特定客户端开关下参与？
3. 我们观测到的 `waitlist_status="waitlisted"`（**小写**）与枚举 `WAITLISTED`（大写）不一致，是否说明反序列化后**取到的是另一字段或默认值**？

---

## R6. `viewer/name` 404 =「待补名字」这条，我们是否走错了接口？

**术语先说明**

| 名称 | 中文含义 |
| --- | --- |
| `/hatch/viewer/name` | 设置/读取**账号名字**的接口（我们调成 204） |
| `/hatch/viewer/profile` | 账号**资料**接口（能读到 name） |
| `accountNotFound` | 服务端错误类型「账号未找到」（客户端源码里没有这个字符串） |
| `NAME_REQUIRED` | 激活状态之一：需要补名字 |
| `register_completion_linked` | 带名字的注册完成接口（"linked" 版本） |

**要确认**
1. 解除 `NAME_REQUIRED` 的正路是 `register_completion_linked`（带 first/last）还是激活流里的 name dialog（名字弹窗）？
2. 我们已调 `/hatch/viewer/name` 得到 204 的账号，为什么 `requires_name` 仍可能为 true？是接口语义不同，还是名字没进账号主档？
3. 404 的账号用 `profile` 能读到 name —— 这俩接口的名字存储是否是**两套**？

---

## R7. debug 接口是否可用

**术语先说明**

| 名称 | 中文含义 |
| --- | --- |
| `/hatch/debug/reset_activation` | 调试用「重置激活状态」接口 |
| `/hatch/debug/reset_invite_code_redemption` | 调试用「重置邀请码兑换」接口 |
| `age_verification.state` | 年龄验证状态（`REQUIRED` 需验证 / `NOT_REQUIRED` 不需要） |

**要确认**
1. 普通账号 token 能否调用，还是需要内部权限/特定 header？
2. 调用 `reset_activation` 是否会让 `age_verification.state` 重算（直接关系到 R4）？

---

## R8. 我们漏发的 body 字段

**术语先说明**

| 字段 | 中文含义 |
| --- | --- |
| `attestation` | 设备完整性证明：`evidence` 证据、`proof` 证明、`errors` 错误信息、`request_id` 请求号 |
| `os_age_range` | 系统侧推断的**年龄段**（例如 25–34），**我们 tigon 路径没发** |
| tigon | 我们让请求由设备内 App 自己发出的传输方式 |

**要确认**
1. `os_age_range` 的值从哪里算（系统设置？首次启动问答？）——它是否进判定？
2. `attestation.errors` / `request_id` 在失败重试场景下是否必须带？
3. 我们没带 `os_age_range`，是否会让账号在判定里被当成「信息不全」从而提高风险？

---

## R9. 唯一 `vm=true` 账号的成因

**术语先说明**

| 名称 | 中文含义 |
| --- | --- |
| `has_provisioned_vm` | 是否**已分配虚拟机**（我们只有 1 个账号为 true） |
| `ADMITTED` | 候补状态之一：**已被放行** |
| `cvm_upsell_cell` | 条款页里的「虚拟机优惠/引导」卡片 |
| `dbl_provision` | 「设备登录态开通」接口（与自然开通是两条路径） |

**要确认**
1. 该账号是否在某个时刻 `waitlist_status` 曾为 `ADMITTED`？
2. `has_provisioned_vm=true` 是「被放行后自然交付」，还是走了我们没观察到的优惠/引导路径？
3. 若服务端按批次灰度放行，放行批次与账号创建时间是否相关？

---

## R10. 需要补充采集的字段（当前空白）

| 缺什么 | 中文含义 | 相关题 |
| --- | --- | --- |
| `activation_statuses` 全 26 字段快照 | 激活状态接口的完整响应 | R1、R5、R9 |
| `ccv_status` | 信用卡年龄确认状态 | R5 |
| `tos_status.disclosure_text` | 条款正文原文 | R2 |
| 同账号同设备跨时间重复查询 | 40/90/180 分钟各查一次 | R4 |
| 单会话下 5/15/30/60 秒间隔对照 | 只改间隔、不改并发 | R3 |
