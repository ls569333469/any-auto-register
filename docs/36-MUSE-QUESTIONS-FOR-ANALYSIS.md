# 36 待分析确认的问题清单

日期：2026-12-05。**本文只列问题与依据，供他人分析确认。**每条格式为：现象 → 疑问 → 候选解释 → 什么证据能区分。

---

## Q1. `REQUIRED` 的判定输入是否真的是「账号 × 设备」二元函数？

**现象**

同一账号、同一 token，仅更换查询所用的设备身份：

| 账号 | 服务器设备身份 | 另一台设备身份 |
| --- | --- | --- |
| A | `REQUIRED` | `NOT_REQUIRED` |
| B | `REQUIRED` | `NOT_REQUIRED` |
| C（另一实例建的） | `REQUIRED` | `REQUIRED` |

**疑问**
1. 是不是 (账号, 设备) 的二元函数？
2. 若是，设备一侧参与判定的字段有哪些？
3. 为什么 C 在两端都是 `REQUIRED`（账号侧已满足什么条件才会被永久拦）？

**候选解释**
- a) 设备风险分 + 账号风险分加权
- b) 只看设备；C 的建号实例本身已被标记
- c) 只看账号；A/B 被标记、C 未被标记（与设备无关）

**能区分 a/b/c 的证据**
同一账号在第三台"干净设备"上的查询结果；以及把 A 用一个全新设备身份再查一次。

---

## Q2. 为什么早先建立的账号，用当前（被判 REQUIRED 的）设备身份查询仍是放行？

**现象**

| 账号 | 建号时间（UTC） | 用当前服务器设备身份查询 |
| --- | --- | --- |
| D | 12-04 05:02 | `NOT_REQUIRED` |
| E | 12-04 05:22 | `NOT_REQUIRED` |
| F | 12-04 05:56 之后 | `REQUIRED` |

**疑问**
1. 是否存在"建号时刻的判定被冻结"的机制？
2. 还是说存在一个时间点（12-04 05:32–05:56 之间）服务端策略变了？
3. 为什么同一设备身份，对老账号放行、对新账号拦截？

**候选解释**
- a) 判定在建号时落定并持久化
- b) 判定实时计算，但老账号已积累"良好记录"
- c) 12-04 05:32 之后服务端放量策略收紧

**能区分 a/b/c 的证据**
对 D/E 触发一次新的状态写入（例如重新登录），观察是否仍放行。

---

## Q3. `REQUIRED` 是实时重算还是建号快照？

**疑问**：同一账号隔 40 分钟再查，结论是否稳定？若稳定，可能是快照；若翻转，是实时。

**已有数据不足**：只做了单次快照对比，未做同设备跨时间的重复观测。

---

## Q4. 速率与并发为什么会影响判定？

**现象（量化）**

| 间隔 | 并发 | 提交 | `NOT_REQUIRED` | `REQUIRED` |
| --- | --- | --- | --- | --- |
| 5 秒 | 2 | 28 | 4 | 22 |
| 5 秒 | 1 | 10 | 8 | 2 |
| ≥60 秒 | 1 | 6 | 6 | 0 |

**疑问**
1. 服务端如何感知"并发"？是同一 IP 的同时连接数，还是请求时间戳过于密集？
2. 为什么并发 2 比串行差这么多（79% vs 20%）？
3. 阈值在哪（30 秒？60 秒？）

**候选解释**
- a) 服务端按同一设备/IP 的请求密度打分
- b) 我们两个 worker 共享同一 App 会话导致请求特征异常
- c) 邮箱侧取码与提交的时间耦合

**能区分 a/b/c 的证据**
串行但把间隔压到 5 秒（已做：2/10 命中，倾向 a 不成立或阈值更低）；
或串行 + 独立出口 IP 对照。

---

## Q5. 出口 IP 在判定中的权重是多少？

**疑问**
1. 同一设备、同一节奏、只换出口 IP，命中率是否变化？
2. 用户侧的一次旁证：手动切换 IP 后，同一台设备注册顺利。

**现有数据不足**：出口长期落在同一国家/同一代理池，未做地区内 IP 对照。

---

## Q6. `id_for_aymh` 能否跨会话复用？

**现象**
`POST /hatch/auth/save_account` 需要 `frl_access_token` + `aymh_device_id`。
传建号时 `start` 下发的 `id_for_aymh` → `200`（返回 `saved_account_id`）。
传 `device_id` 或 `X-FB-Integrity-Machine-Id` → **`500 saveFailed`**。

**疑问**
1. `id_for_aymh` 是否与「那一次 start」强绑定（一次性）？
2. 若与设备机器码同源，为什么传机器码反而不通过？
3. 老账号未持久化该值，是否永久无法激活？

**候选解释**
- a) 一次性令牌，仅当次会话有效
- b) 服务端侧存在映射表，键是 "机器码 + 时间窗"
- c) 与会话 token 同时校验

---

## Q7. `save_account` 的语义是什么？

**现象**
调用 `save_account` 成功后，部分账号的 `GET /hatch/viewer/name` 返回 `404 accountNotFound`，
而同账号 `GET /hatch/viewer/profile` 仍 `200`。

**疑问**
1. `save_account` 是否把账号迁移到新的 `saved_account_id` 名下？
2. 迁移后原 `abra_access_token` 是否失效/降权？
3. `accountNotFound` 是否就是这个迁移造成的？

**能区分证据**
对比迁移前后同一 token 能访问的接口集合。

---

## Q8. `has_accepted_tos` 的作用域是什么？

**现象**
`POST /hatch/accept_tos`（`{"disclosure_version":"HATCH_ROW_v0","disclosure_entity":...}`）→ `200 {"success":true}`。
随后 `GET /hatch/tos_status` → `has_accepted_tos:false`（`has_accepted_meta_ai_tos:true`）。
例外：唯一 `admitted` 的账号回读为 `true`。

**疑问**
1. 接受记录写在会话/设备作用域还是账号作用域？
2. 为什么 `admitted` 后才回读为 true？
3. `has_accepted_tos` 与 `has_accepted_meta_ai_tos` 是不是两个不同条款？

---

## Q9. `admitted` 与 `vm provision` 由什么触发？

**现象**
`waitlist/join` → `200 {"status":"waitlisted"}`。
`has_provisioned_vm` 仅在那 1 个 `admitted` 账号上为 `true`，且该账号**没有**走过 `dbl_provision`。
`has_completed_activation` 恒为 `null/false`。

**疑问**
1. 是否存在「离开候补 / 被放行」的客户端接口？
2. `has_completed_activation` 由哪个事件置位？
3. `dbl_provision` 与「自然开通」是两条路径吗？

---

## Q10. 客户端到底上报了哪些设备字段？

**已知（UA 与请求头中可见）**
```
FBDV / FBMF / FBBD / FBCR / FBDM / FBLC / FBSV / FBCA
X-FB-Device-ID / X-ANDROID-ID / X-FB-Integrity-Machine-Id / X-FB-Family-Device-Id
X-Meta-USDID / X-Meta-USDID-Missing
```

**疑问**：除以上之外，是否还有**不体现在 UA/头里**的设备字段（例如埋点参数、请求体字段、独立的完整性证明）？

**已做的改造实验（均未改变判定）**：机型字符串、品牌、Google 服务的有无、系统版本。

---

## Q11. 是否存在「单设备建号数量」上限？

**疑问**：同一设备短时间内建号数量增加时，命中率是否上升？是否有硬上限（例如 N 个之后一律 `REQUIRED`）？

**现有数据不足**：建号密度与命中的关系被并发/间隔混淆，未做单变量对照。

---

## Q12. `viewer/name` 的 404 是否可逆？

**疑问**：404 的账号重新走 `save_account` 或重新登录后，是否恢复正常？

---

## Q13. `checkpoint` 与 `REQUIRED` 的关系

**现象**：`GET /hatch/checkpoint/status` → `{"checkpoint_required":false,"next_check_after_s":300}`。

**疑问**：`checkpoint_required` 与 `age_verification.REQUIRED` 是否为独立的风控层？

---

## 附：需要与「另一台设备」对照时的字段快照

| 维度 | 设备甲 | 设备乙 |
| --- | --- | --- |
| 机型 | `NTH-AN00` | `redroid12_x86_64` |
| 厂商/品牌 | `HONOR` | `redroid` |
| 运营商 | `CHINA+MOBILE` | 空 |
| 屏幕 | `3.0 / 1080×1920` | `2.0 / 720×1184` |
| 语言 | `zh_CN` | `ja_JP` |
| Google 服务 | 有 | 无 |
| 判定 | `NOT_REQUIRED`（多数） | `REQUIRED`（多数） |
