# 36 MusE 待回答问题清单

日期：2026-12-05。**本文只有问题，没有结论、没有做法。**

已用 `muse-re/ACCOUNT-STATE-MAP.md` 与 `muse-re/AUTOREG-FIXMAP.md` 核对：凡已被这两份文件回答的，不再重复。
下列问题按「层次」分组，每条只写：现象一行 + 要确认的点。

---

## A. 年龄层（② `age_verification`）与 CCV 层（③ `ccv_status`）的关系

**Q1.** 我们 16 个账号从来没记录过 `activation_statuses.ccv_status` 的取值。
- 要确认：若 `ccv_status=NOT_REQUIRED`，而 `age_verification/status.state=REQUIRED`，这两个结论是否矛盾？
- 要确认：`ActivationState` 判定（第 7–8 步）只看 `ccv_status`，那么 `AgeVerificationState.REQUIRED` 是否**不阻塞**可用性、只是 UI 提示？

**Q2.** `activation_statuses.age_verification_methods` 与 `age_verification/status.methods` 是否可能不一致？
- 要确认：哪一个是客户端真正决定「走自拍 / 走证件 / 走卡验」的依据。

**Q3.** `age_verification/status.state=REQUIRED` 是纯服务端字段。
- 要确认：客户端代码里有没有**本地也会置 REQUIRED**的分支（地区、年龄估计、风控、开关）。
- 背景：同一账号同一 token，换查询用的设备身份，结论从 `REQUIRED` 变 `NOT_REQUIRED`；若是纯服务端字段，判定输入只可能是设备/IP/账号信号。

---

## B. 条款层（`tos_status` / `accept_tos`）

**Q4.** 我们调 `POST /hatch/accept_tos` 返回 `{"success":true}`，随后回读 `has_accepted_tos` 仍为 `false`。
- 要确认：`AcceptTosRequestJson` 的两个 String 字段各自语义。
- 要确认：`disclosure_entity` 的正确取值来源（我们是从 `tos_status` 原样回传的）。
- 要确认：`success:true` 是否只代表"请求被受理"，真正的置位另有条件。

**Q5.** `has_accepted_meta_ai_tos` 我们读到 `true`，`has_accepted_tos` 为 `false`。
- 要确认：这两个是**两条独立条款**还是同一条的两种字段。

---

## C. 激活层（④ `activation_statuses`）

**Q6.** 我们从未读取 `has_cleared_acquisition`。
- 要确认：它代表什么、由谁置位；它是否正是 `ALREADY_WAITLISTED` 与 `REQUEST_WAITLIST` 的分界。

**Q7.** 我们收到的 `waitlist_status` 是**小写** `"waitlisted"`，而客户端枚举是 `WAITLISTED/LIMITED/ADMITTED/ACTIVATED`。
- 要确认：反序列化是否大小写不敏感；我们看到的字符串是否可能来自另一个同名字段。

**Q8.** 除被动等待外，客户端是否存在把账号从 `WAITLISTED` 推进到 `ADMITTED` 的动作？
- 要确认：`ADMITTED` 是否只能由服务端异步置位。

**Q9.** 我们没读过 `retos` 字段。
- 要确认：我们这批账号的 `retos` 是否为 `null`；若非 null，判定会在第 1 步就返回 `RETOS`，后续全部被短路。

**Q10.** `requires_name` 与 `POST /hatch/viewer/name`（我们调成 204）的关系。
- 要确认：调用成功后 `requires_name` 是否变 `false`；若否，`NAME_REQUIRED` 状态靠什么解除。

**Q11.** `hatch_wearables_linked` 我们读到的是 `false/null`。
- 要确认：客户端开关 `isWearableConsentEnabled` 的默认值；若默认开，状态会停在 `WEARABLES_LINKING` 而永远到不了 `FULLY_ACTIVATED`。

**Q12.** 唯一 `has_provisioned_vm=true` 的账号是"自然获得"的，我们没走过 `dbl_provision`。
- 要确认：`/hatch/cvm-chip-selection`、`/hatch/lease_vm` 的入参形态；`is_vm_type_selection_required` 为 true 时是否必须先选机型。

**Q13.** `vm_lease_attestation_requested` 与我们做的软件 attestation。
- 要确认：VM 租约是否要求硬件级 attestation；若是，软件链是否必然失败。

---

## D. 认证层（① `/hatch/auth/*`、`checkpoint`）

**Q14.** 网页侧 `send-otp` 响应带 `has_muse_account` 用于重复预判。
- 要确认：App 的 `POST /hatch/auth/send_otp` 响应里是否也有等价字段（我们没见）。

**Q15.** App 的 `GET /hatch/checkpoint/status`（`checkpoint_required`）与网页 403 `checkpointRequired`。
- 要确认：是否同一套风控后端；两者结论是否会不一致。

**Q16.** `is_in_geoblocked_region`（服务端字段）与 `is_pass_geogating`（客户端本地 key）。
- 要确认：本地 key 的初值来自哪里（首次启动探测？profile 响应？本地配置？）。
- 要确认：两者是否可能一真一假。

---

## E. 设备 / 出口 / 速率（我们自己的数据未解）

**Q17.** 同账号同 token，换查询设备身份，结论不同。
- 要确认：服务端判定用到的**设备字段清单**是哪些（我们已改机型、品牌、GMS 有无、系统版本，均无效）。

**Q18.** 并发 2 → 28 单 22 命中；串行 1 → 10 单 2 命中（同为 5 秒间隔）。
- 要确认：服务端能否感知"并发"；还是只按请求时间密度打分。
- 要确认：阈值的量级（秒级还是分钟级）。

**Q19.** 出口 IP 是否有独立权重。
- 要确认：有无同设备、同节奏、仅换 IP 的对照结论。

**Q20.** `id_for_aymh` 能否跨会话复用。
- 要确认：客户端是否持久化它、持久化的键是什么；若不是一次性令牌，为什么传机器码会 `saveFailed`。

---

## F. 跨端一致性

**Q21.** 网页注册（phone + password + `#PWD_BROWSER:5:`）与 App 注册（email OTP + AYMH）产出的账号是否同一池。
- 要确认：网页注册的账号在 App 里能否直接使用；`has_hatch_access` 是否互认。

**Q22.** 网页链路完全不传 AYMH。
- 要确认：这是否说明 AYMH 只是 App 端的"设备记忆"绑定，与账号可用性无关。

---

## G. 需要补充采集才能回答的（当前数据缺）

| 缺什么 | 影响的题 |
| --- | --- |
| `activation_statuses` 全字段快照（26 字段原样落库） | Q1、Q6、Q9、Q11、Q12、Q13、Q16 |
| `ccv_status` 取值 | Q1 |
| `disclosure_entity` 的真实取值来源 | Q4 |
| 同设备跨时间重复查询（≥2 次） | Q3 |
| 同节奏仅换 IP 的对照 | Q19 |
