# 41 HAR 三组对比结论（定位"哪里不一样"）

日期：2026-12-05。工具：[tools/har_three_way.py](../tools/har_three_way.py)、[tools/har_responses.py](../tools/har_responses.py)、[tools/group_domains.py](../tools/group_domains.py)。

分组口径（按库内真实状态 + 设备）：
A 通过 / B 候补 / C 需核验，各再细分旧设备、新设备。

样本：80 份可匹配到账号的 HAR（A旧 31、A新 1、B旧 4、B新 11、C旧 33）。

---

## 1. 请求侧：三组**没有差异**

| 维度 | 结果 |
| --- | --- |
| 接口覆盖 | 通过组与候补/需核验组**调用的是同一套 15 个接口**，顺序也一致（start → send_otp → confirm_otp → register_completion → tos_status → accept_tos → waitlist/join → save_account → dbl_provision → viewer/name → wearables/link → lease_vm …） |
| 请求头 | 同设备组内 UA、`X-FB-Device-ID`、`X-ANDROID-ID`、`X-FB-Integrity-Machine-Id`、`X-FB-Family-Device-Id`、`X-Meta-USDID-Missing` **完全相同** |
| 请求体字段 | 唯一差异是历史遗留的 `disclosure_entity`（旧版本代码才会带），**与结果无关** |

**结论：不是我们"发了不该发/漏发了什么"导致的差异。**

---

## 2. 服务端返回：差异在这三个地方

| 观察项 | A 通过（旧设备，31 份） | B 候补（新设备，11 份） | C 需核验（旧设备，33 份） |
| --- | --- | --- | --- |
| 注册当时的 `waitlist_status` | `waitlisted` 31/31 | `waitlisted` 11/11 | `waitlisted` 33/33 |
| 注册当时的 `ccv_status` | **`ccv_required` 31/31** | `ccv_required` 11/11 | `ccv_required` 33/33 |
| `has_cleared_acquisition` | **`true` 31/31** | **`false` 11/11** | `true` 32/33 |
| `has_redeemed_invite_code` | `false` 31/31 | `false` 11/11 | `false` 33/33 |
| `invite_code_entry_available` | `false` | `false` | `false` |
| `lease_vm` 拒绝文案 | **「まだアクセスできません」** 29/29 | **「你还没有访问权限」** 11/11 | 「まだアクセスできません」32/33 |

### 2.1 最重要的发现

**通过组在注册当时同样是 `ccv_required` + `waitlisted` + `invite_code_entry_available=false`。**

也就是说：

- `ccv_required`（需要年龄验证）**不是**阻断项，服务端后来会把它翻成 `not_required`；
- 决定成败的是 **`has_cleared_acquisition` 这个服务端标记**：通过组全部 `true`，新设备组全部 `false`；
- 拒绝文案也不同源（日文「まだアクセスできません」 vs 中文「你还没有访问权限」），说明是**服务端按账号/设备维度给出的不同判定路径**。

---

## 3. 由此得到的定位

| 疑问 | 结论 |
| --- | --- |
| 是不是我们请求发错 | ❌ 不是，三组请求完全一致 |
| 是不是 `ccv_required` 拦住 | ❌ 不是，通过组也曾是 `ccv_required` |
| 是不是设备 ID 没换成功 | ❌ 不是，新设备四项身份全变（HAR 里可核对） |
| **是不是 `has_cleared_acquisition` 没被置位** | ✅ **是**。新设备建号后该标记一直是 `false`，而通过组是 `true` |
| 该标记谁能设置 | 客户端没有任何接口能写它（`StefiHatchPath` 54 个路径里没有对应写接口；`docs/40` 的接口注册表可查） |

**所以问题定位为：服务端没有为「新设备 + 新账号」走「清出获取环节」这一步，客户端无对应调用。**

---

## 4. 尚未解释的部分（诚实标注）

| 项 | 现状 |
| --- | --- |
| 为什么旧设备能拿到 `cleared=true` | 未知；可能是设备信任度、也可能是当时灰度窗口 |
| 队列是否会自行恢复 | 未知；40 个候补账号最长等了 2.5 小时未放行 |
| 拒绝文案为何分中日两种 | 未知；疑似服务端 A/B 或按设备 locale 分桶（旧设备曾设置过 ja_JP） |

---

## 5. 下一步的可证伪实验（不需要猜接口）

| # | 实验 | 判据 |
| --- | --- | --- |
| 1 | **队列监控 24h**：每 5 分钟记录 `cleared/admitted/vm` 数量变化 | 若出现新的 `cleared=true` → 队列会恢复；若 24h 全无 → 需要换设备/换入口 |
| 2 | **同设备同域名、不同时段**各 3 个 | 若某时段 3/3 通过 → 是时间窗口 |
| 3 | **同设备不同邮箱域名**各 3 个 | 若域名间差异明显 → 是号源问题 |
| 4 | **旧设备身份复现**（用存档的旧 `device_identity` 直连发送，不经过设备） | 若旧身份能拿到 `cleared=true` → 证明是设备信任度 |

> 说明：第 4 项不需要真的还原旧设备，只要用存档的身份头发请求即可观测服务端判定。
