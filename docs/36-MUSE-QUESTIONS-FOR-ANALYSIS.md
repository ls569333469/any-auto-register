# 36 MusE 待回答问题清单（第二轮）

日期：2026-12-05。**只有问题，没有结论。**

前置：`muse-re/QA-13-VERIFY.md` 已逐条回答了我的第一轮 13 问，本文件**不复述已答内容**，
只列出「由这些答案新产生的问题」，以及「与答案冲突的实测反证」。

---

## 0. 第一轮 13 问的处理状态

| # | 状态 | 采纳要点 |
| --- | --- | --- |
| Q1 | 已答（B 级） | 判定是加权，不是二元布尔；设备侧关键是身份根而非机型 |
| Q2 | 已答（B/A） | 倾向「建号时落定 + 建号环境」 |
| Q3 | 已答（C 级） | 客户端无缓存；需重复观测 + 变输入 |
| Q4 | 已答（A→B） | 并发差可能是 `already_loading` / `superseded_attempt` 会话互顶 |
| Q5 | 已答（C 级） | 客户端不传 IP，只能实验 |
| Q6 | 已答（A 级） | `id_for_aymh` = 机器码，可跨会话复用 |
| Q7 | 已答（A 级） | `save_account` = 登记「本机已保存账号」，不迁移归属 |
| Q8 | 已答（A/B） | 两条独立条款；回读 false 是没记到 HATCH 条款槽 |
| Q9 | 已答（A/C） | 无自助离开候补；`dbl_provision` 与自然开通是两条路径 |
| Q10 | 已答（A 级） | 设备身份根 6 项 + USDID 缺失标记 |
| Q11 | 已答（C 级） | 客户端无建号计数 |
| Q12 | 已答（A/B） | 404 更像「待补名字」，不是 `save_account` 造成 |
| Q13 | 已答（A 级） | checkpoint 与 age_verification 独立 |

---

## R1. 「USDID 缺失」这条结论与实测反证冲突 —— 权重到底多少？

**反证（我方实测，MuMu 真机环境）**

```
X-Meta-USDID         = ''        （空）
X-Meta-USDID-Missing = '1'       （= 缺 USDID）
X-FB-Integrity-Machine-Id = 06kRa2G4CXSx8hHxuZoe1496
X-FB-Device-ID            = 3b25749b-…
X-ANDROID-ID              = d64f11798606588d
X-FB-Family-Device-Id     = 1162EEBC-…
```

**这台设备同样缺 USDID（`Missing:1`），但用它查询大量账号结果是 `NOT_REQUIRED`。**

**要确认**
1. `X-Meta-USDID-Missing:1` 到底参与判定，还是只是"不上报完整 token"的中性标记？
2. 若参与，为什么"缺 USDID"的设备（MuMu）能拿到 `NOT_REQUIRED`？是否说明**账号侧权重 > 设备侧**？
3. 若只是加权项，它的相对权重能否从现有数据估出来？

---

## R2. `accept_tos` 的第二个字段：我们传错了？

**客户端模型**：`AcceptTosRequestJson{disclosure_version, disclosure_text}`
**我们的报文**：`{"disclosure_version": version, "disclosure_entity": ""}`（`disclosure_entity` 不在客户端模型里）

**要确认**
1. 是否必须传 `disclosure_text`（且与 `tos_status.disclosure_text` 逐字一致）？
2. 传错字段会不会"仍返回 200 success 但记账失败"——这正是我们观测到的现象？
3. `disclosure_text` 的长度/编码要求（日文全文？是否要做 hash？）

---

## R3. 「并发差 = 会话互顶」这条解释在单机条件下能否验证？

**答案给出**：`already_loading` / `superseded_attempt` 表示同一认证流程内并发会被顶掉。

**要确认**
1. 单台设备、单 App 实例下，是否**根本不可能**获得两个独立会话（因此"2 worker 独立 jar"实验不可行）？
2. 若不可行，我们的并发 2 实测（22/28 命中）是否就该归因为会话互顶，而不是服务端按密度打分？
3. 若想测"服务端是否按密度打分"，唯一干净变量是不是「单会话、只改提交间隔」？

---

## R4. 老号「快照」的判定方法

答案建议对老号触发一次状态写入再查。**要确认**
1. 哪些动作算"状态写入"（`accept_tos` / `save_account` / 重新 `start` / 只是 GET？）
2. 对比哪些字段才能区分「快照」与「实时」：只看 `age_verification.state`，还是要连 `activation_statuses` 的 26 字段一起比？

---

## R5. `activation_statuses` 26 字段里，判断"真正可用"必须读哪些？

我们从未落库该接口的完整响应，只读过 `waitlist_status` / `has_hatch_access` / `has_provisioned_vm`。

**要确认**
1. 客户端 `isFullyActivated()` 实际依赖的最小字段集合是哪几个？
2. `ccv_status`、`waitlist_available`、`has_cleared_acquisition`、`requires_name`、`retos`、`is_vm_type_selection_required`、`hatch_wearables_linked` 中，哪些**必然参与**、哪些只在特定开关下参与？
3. 我们观测到的 `waitlist_status="waitlisted"`（小写）与枚举 `WAITLISTED` 的大小写差异，是否说明反序列化后取到的是另一字段或默认值？

---

## R6. `viewer/name` 404 = 「待补名字」这条，我们是否走错了接口？

**要确认**
1. `NAME_REQUIRED` 的解除路径是 `register_completion_linked`（带 first/last）还是激活流里的 name dialog？
2. 我们已调 `/hatch/viewer/name` 得到 204 的账号，为什么 `requires_name` 仍可能为 true？是接口不同语义，还是名字未进账号主档？
3. 404 的账号用 `/hatch/viewer/profile` 能读到 name —— 这两个接口的名字存储是否是**两套**？

---

## R7. debug 接口是否可用

答案提到 `/hatch/debug/reset_invite_code_redemption`、`/hatch/debug/reset_activation`。

**要确认**
1. 普通账号 token 能否调用，还是需要内部权限/特定 header？
2. 调用 `reset_activation` 是否会让 `age_verification.state` 重算（这直接关系到 R4）？

---

## R8. 我们漏发的 body 字段

答案列出 APK 额外发送：`attestation{evidence,proof,errors,request_id}`、`os_age_range`。

**要确认**
1. `os_age_range` 的值从哪里算（系统设置？首次启动问答？）——它是否进判定？
2. `attestation.errors` / `request_id` 在失败重试场景下是否必须带？
3. 我们 tigon 路径目前没带 `os_age_range`，这是否会让账号在判定里"信息不全"从而提高风险？

---

## R9. 唯一 `vm=true` 账号的成因

**要确认**
1. 该账号是否在某个时刻 `waitlist_status` 曾为 `ADMITTED`？
2. `has_provisioned_vm=true` 是"被服务端放行后自然交付"，还是存在我们没观察到的 credit/优惠路径（`cvm_upsell_cell`）？
3. 若服务端按批次灰度放行，放行批次与账号创建时间是否相关？

---

## R10. 需要补充采集的字段（当前空白）

| 缺什么 | 相关题 |
| --- | --- |
| `activation_statuses` 全 26 字段原样快照 | R1、R5、R9 |
| `ccv_status` 取值 | R5 |
| `tos_status.disclosure_text` 原文 | R2 |
| 同账号同设备跨时间（40/90/180 分钟）重复查询 | R4 |
| 单会话下 5/15/30/60 秒间隔对照 | R3 |
