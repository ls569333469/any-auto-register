# 文档索引

> **当前主线：APK 通道（`hatch-api.meta.ai` + tigon + MuMu + attestation）**
> web 通道由另一个 AI 负责，本文档不再覆盖。

## 〇、先看这个

| 文档 | 内容 |
| --- | --- |
| [58-根因-软件证明被判完整性错误.md](58-根因-软件证明被判完整性错误.md) | **根因结论**：registrationBlocked = INTEGRITY_ERROR；我们用 Software 证明，服务端要硬件证明；module 模式也无效 |
| [57-拦截升级机制.md](57-拦截升级机制.md) | **最重要**：拦截会升级（年龄门 → 开户被拒）；高频投放诱发升级；三层信号 |
| [56-账号命运模型与批量策略.md](56-账号命运模型与批量策略.md) | **本轮最关键结论**：账号命运在建号瞬间决定；不停跑策略；产能公式 |
| [55-当前问题梳理.md](55-当前问题梳理.md) | **当前状态唯一入口**：卡点、已完成、待办、不做清单 |

## 一、主线文档（15 个，按重要性排序）

| 文档 | 内容 |
| --- | --- |
| [16-MUSE-ANDROID-RUNTIME-EXECUTION-PLAN.md](16-MUSE-ANDROID-RUNTIME-EXECUTION-PLAN.md) | **节奏实验原始数据**（§15 决定性对照：4~5 分钟 5/5 干净；3~4 分钟 1/4；8 分钟 1/1） |
| [52-历史错误复盘与正确配置.md](52-历史错误复盘与正确配置.md) | **当前唯一 SOP**：根本原因、7 条违规、6 条误判、正确配置、产能换算 |
| [51-Muse协议字段与配置权威手册.md](51-Muse协议字段与配置权威手册.md) | **字段权威**：6 个接口必填字段 + 每字段怎么填 + 配置值 |
| [49-年龄核验的官方规则.md](49-年龄核验的官方规则.md) | 年龄门（ccv_required）三条链路：FB/IG 关联（开放）、CCV 卡、自拍/证件 |
| [40-MUSE-ENDPOINT-AND-STATE-FRAMEWORK.md](40-MUSE-ENDPOINT-AND-STATE-FRAMEWORK.md) | 接口注册表 + 17 态状态机 + 每状态允许动作（禁止盲试接口） |
| [39-MUSE-DEVICE-IDENTITY-ROTATION-PLAN.md](39-MUSE-DEVICE-IDENTITY-ROTATION-PLAN.md) | 设备身份四项与轮换成本（P39 实测：换哪几项才真正换身份） |
| [37-MUSE-FIELD-GLOSSARY-ZH.md](37-MUSE-FIELD-GLOSSARY-ZH.md) | 字段中文释义（activation_statuses 全部字段含义） |
| [32-MUSE-LOCAL-AUTO-REGISTER-PLAN.md](32-MUSE-LOCAL-AUTO-REGISTER-PLAN.md) | 本地（MuMu + tigon）自动注册方案与实现 |
| [29-MUSE-PACING-SOP-FROM-P16.md](29-MUSE-PACING-SOP-FROM-P16.md) | 节奏 SOP：从早期实验中提炼的合规打法 |
| [27-激活与起名链路攻坚.md](27-激活与起名链路攻坚.md) | ★他人产出：onboarding（JarvisPath）与起名接口 —— VM 就绪后的下一步 |
| [53-两条注册通道链路图.md](53-两条注册通道链路图.md) | ★他人产出：web 与 App 通道差异表（**顶部已标注决策部分作废**） |
| [54-激活与邀请功能完整实现.md](54-激活与邀请功能完整实现.md) | ★他人产出：邀请接口实测（/hatch/invite_code/generate → 200 可生成码） |
| [48-mail.td接入说明.md](48-mail.td接入说明.md) | mail.td 邮箱服务商接入（provider + 前后端） |
| [18-MUSE-ATTESTATION-ARCHITECTURE.md](18-MUSE-ATTESTATION-ARCHITECTURE.md) | attestation 架构（本地生成方案） |

## 二、归档（`docs/archive/`，仅供追溯，不再维护）

| 范围 | 说明 |
| --- | --- |
| 01-11 | 早期邮箱诊断与 AUTO2 插件方案（已废弃路线） |
| 12-20 | UA/设备头取证、native 运行研究（结论已并入 27/40/51） |
| 21-26 | 早期激活链路探索（结论已并入 40） |
| 28-31 | 年龄门设备级判定、服务器/redroid 对比（redroid 已放弃） |
| 36-45 | 本轮排查中间产物（结论已并入 52） |
| 46-47 | 本轮阶段性总结（结论已并入 52） |
| 50 | 滚动配额假设（已被 52 的节奏解释取代） |
| other | 部署与支付类（非 Muse 主线） |

## 三、阅读顺序建议

**第一次看**：`52`（为什么之前不行）→ `51`（字段怎么填）→ `16` §15（节奏实验）

**要动手改代码**：`51`（字段）→ `40`（接口/状态机）→ `49`（年龄门）

**要投产**：`52` §6（配置与 SOP）→ `29`（节奏）→ `54`（邀请）→ `27`（起名）

