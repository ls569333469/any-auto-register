# 79 · muselib Web 接入方案核对与修正

> 日期：2026-12-14　状态：**只读核对，未写任何实现代码**
> 核对对象：`D:\Axiangmu\muse网页端\方案-muselib接入二代.html`、`D:\Axiangmu\muse网页端\产品需求文档-PRD.html`
> 核对方式：逐条 import / 读源码 / 取签名比对真实契约，并实测一次 `SecretBox` 加解密往返
> 范围口径（用户确认）：**新入口归属 muse，公共服务（邮箱/代理/账号管理/批次/加密）原样复用，muse 账号管理功能同样适用**

---

## 1. 两个注册入口

| 入口 | `executor_type` | 实现 | 驱动方式 | 现状 |
| --- | --- | --- | --- | --- |
| ① App | `protocol` | `app_registration_engine.py`(809) + `app_protocol.py`(802) + `app_transport.py`(189) + 注入模块 | `hatch-api.meta.ai` + 设备完整性证明 | 在用 |
| ② Web | `web`（本次新增） | `web_api_engine.py` + `webflow/`（muselib 移植） | 真 Chrome + `page.evaluate(fetch)` | 待接入 |

两者同属 `platforms/muse/`，共用：邮箱池、代理下发、`Account`/DB/状态机、批次引擎、`secret_box`、`api/muse.py` 的账号管理路由。

**方案的诊断前提**（从 `account_manager.db` 只读查询，703 次尝试）：

| executor | 条数 | 含义 |
| --- | --- | --- |
| `app_protocol` | 700 | 走 App 协议 |
| （无标记） | 3 | 早期残留 |
| `headless` / `web` | **0** | 浏览器路线从未运行过 |

另：355 个账号中实名墙 170（48%）、registered 103（29%）、waitlisted 82（23%）；region 全为 JP ×354；stage 停在 `register_completion` 的 321 条，正是建号被拒那一步。

**结论：接入是补第二条入口，不是替换第一条。**

---

## 2. 方案可成立的部分（契约已核实）

| 依赖 | 核实结果 |
| --- | --- |
| 邮箱池 | `BaseMailbox` 抽象方法 `get_email` / `get_current_ids` / `wait_for_code` 齐备；另有模块级 `resolve_mailbox_account(mailbox, email=None)` |
| 代理下发 | 配置类 **`RegisterConfig`** 含 `proxy`（L40）与 `executor_type`（L38）；`BasePlatform.__init__(config: RegisterConfig = None)` |
| 账号结构 | `Account` 存在；`AccountStatus` 含 `registered` / `waitlisted` / `age_verification_required` 三个映射目标 |
| 证据入库 | `platforms/muse/app_storage.py:71` `append_evidence(attempt_id, record)` |
| 凭据加密 | `core/secret_box.py` 有 `SecretBox`，实测 `encrypt_json` → 密文 → `decrypt_json` 往返成功 |
| 域名策略扩展点 | `core/email_domain_policy.py` 只有 `validate_email_domain_policy` / `_to_bool` / `_required_level_count`，**确实无信誉概念**，与方案描述一致 |
| muse 账号管理 | `api/muse.py` 有 `/accounts`、`/accounts/{id}/repair`、`/accounts/refresh` 等路由 |

---

## 3. 需要修正的 6 处（事实性错误）

| # | 项 | 方案写的 | 实际是 | 后果 |
| --- | --- | --- | --- | --- |
| 1 | 执行器清单 | `["headed","headless","protocol","web_api"]` | 现状 `["protocol"]`；`registration_engine.py` 已删 | 应写 **`["protocol", "web"]`** |
| 2 | 中断机制 | 阶段二「接 `checkpoint()`」 | `BasePlatform` **无 `checkpoint()`**。真实机制：`StopTaskRequested`、`SkipCurrentAttemptRequested`、`TaskInterruption`、`NonRetryableRegisterError`、`check_proxy_deadline(*owners)` | 照抄会 AttributeError |
| 3 | 邮箱地址字段 | `get_email().address` | `MailboxAccount` 字段 = **`email` / `account_id` / `extra`**，无 `address` | 照抄会 AttributeError |
| 4 | 邮箱状态回写 | `mailbox.set_account_status(account, 'used')` | 该方法**只在 `OutlookMailbox`**（class L3763，method L3935），不在 `BaseMailbox` | 桥接需 `getattr` 兜底 |
| 5 | 凭据加密 | `secret_box.encrypt_json(payload)` | `SecretBox` 是**类**，`encrypt_json` 是实例方法 | 必须 `SecretBox().encrypt_json(payload)` |
| 6 | `Account` 字段 | 列了 9 个 | 实际 **10 个**，多一个 `created_at` | 适配器构造需补 |

> 第 2/3/4/5 条直接导致实现失败；第 1 条是 2026-12-14 Muse 收敛造成；第 6 条影响构造。

---

## 4. 主体设计（核对后仍成立）

### 4.1 架构

```
api / 批次引擎（二代原有：并发、间隔、超时、停止、续跑）
   └─ MusePlatform.register()          ← plugin.py 加一个分支
        ├─ executor_type == "protocol" → MuseAppRegistrationEngine   不动
        └─ executor_type == "web"      → MuseWebApiEngine  ★新增
             └─ webflow/（muselib 移植：register / verify / activate）
                  ├─ 二代 BaseMailbox    get_email / get_current_ids / wait_for_code
                  ├─ 二代 代理下发        config.proxy（不自拼 URL、不改网关）
                  └─ 二代 Account + SecretBox + append_evidence
```

**目录落位**：`platforms/muse/web_api_engine.py`（新增，唯一新代码入口）、`platforms/muse/plugin.py`（改）、`webflow/`（新增目录，`__init__` 只暴露 `register_and_activate()`）、`webflow/mailbridge.py`（新增）、`core/email_domain_policy.py`（扩展信誉维）。

### 4.2 单号 8 步数据流

| # | 步骤 | 实现要点 |
| --- | --- | --- |
| 1 | 领邮箱 | `mail.get_email()` → `MailboxAccount`（用二代池，不用 mail.td） |
| 2 | 拍基线 | `mail.get_current_ids(account)`，**必须在发码之前**（顺序错会表现为收码超时，历史踩过 50% 失败率） |
| 3 | 取代理 | `config.proxy` ← 批次下发；一号一 sid，粘性出口 |
| 4 | 起浏览器 | `launch_persistent_context`（独立 profile），真 Chrome，locale/timezone 跟随地区 |
| 5 | 五步注册 | `restart → login-options → send-otp → confirm-otp → register-completion`，全走 `page.evaluate(fetch)`，带 CSRF + waterfall-id |
| 6 | 验证探测 | `ccv-status` + `age-verification/status`；`REQUIRED` 就早退，省约 40 秒 |
| 7 | 激活 | `/access` 点条款 → 等候名单 → 首页触发 `vm/wake`；三条件 `ccv=not_required + admitted + hasProvisionedVm=true` |
| 8 | 落库 | 构造 `Account`（含 `created_at`）→ `append_evidence(attempt_id, record)`；凭据走 `SecretBox().encrypt_json()`，**不写明文 cookie** |

### 4.3 状态映射

| muselib 结果 | 判定条件 | → AccountStatus | 可用 |
| --- | --- | --- | --- |
| `usable` | `ccv=not_required` + `admitted` + `vm=true` | `REGISTERED` | ✅ |
| `waitlisted` | `waitlistStatus=waitlisted` | `WAITLISTED` | ❌ |
| `ccv_required` | `age-verification.state=REQUIRED` | `AGE_VERIFICATION_REQUIRED` | ❌ |
| `register_403` | `type=registrationBlocked` | 不落库，抛 `NonRetryableRegisterError` | ❌ |
| `otp_timeout` | 150 秒无码 | 不落库，可重试 | ❌ |
| `err_*` | 异常 | 不落库，记 attempt 证据 | ❌ |

与二代既有约定一致：`registrationBlocked` 不重试建号。

### 4.4 凭据存储

| 方案 | 做法 | 评价 |
| --- | --- | --- |
| A（推荐） | 全走 `SecretBox` + `append_evidence`，不产出明文文件 | 与二代安全模型一致 |
| B | 主体进 DB + `webflow/runs/` 留加密副本 | 便于调试，多一份需保护的密文 |
| ❌ 不可接受 | 继续写明文 `cookies_*.json` | 与 `secret_box` 设计冲突 |

### 4.5 五阶段实施

| 阶段 | 内容 | 改动范围 | 验收 | 估时 |
| --- | --- | --- | --- | --- |
| 一 | 建 `webflow/`，移植 6 模块（session/register/verify/activate/config/vendor）；`config.py` 指向二代根；写 `mailbridge.py`；命令行跑通一个号 | 零侵入 | 命令行注册出 1 个号，日志见五步状态码 | 1.5 d |
| 二 | 写 `web_api_engine.py`：`run(email=None)->Account`，状态映射 + `NonRetryableRegisterError` + `check_proxy_deadline` | 纯新增 | 三种状态都能命中 | 1 d |
| 三 | 挂进 `plugin.py` | 唯一改老代码 | 前端下拉出现 `web`，UI 建批次能跑通 | 0.5 d |
| 四 | 凭据走 `SecretBox`；`append_evidence` 关联 attempt；批次停止时保留邮箱状态 | 新增文件内 | 5 号批次跑完，DB 有加密证据、无明文 cookie | 1 d |
| 五 | 域名信誉：实测域名表入库 + 403 自动冷却 + 下号自动换 | 改 1 个既有文件 | 日志见「域名 X 被拒，冷却 60 分钟」 | 0.5 d |
| | | | **合计** | **4.5 d** |

### 4.6 风险与对策（方案原文，第 1 条需改写）

| 风险 | 对策 |
| --- | --- |
| 凭据格式不对齐 | 阶段四先用 1 个号验证「存 → 读 → 用它访问」全链路 |
| 官网文案/接口变更 | ~~保留两条腿~~ → **已无兜底线**：web 是唯一网页端入口，阶段一必须先验证通过 |
| 域名继续被烧 | 阶段五信誉表 + 优先用二代真实邮箱池 |
| 实名墙（48%） | 验证探测早退，此类号明确标状态，不混进可用池 |
| `profile` 目录膨胀 | 成功入库后按策略清理，失败的可立即清 |
| 代理网关配置错 | 适配器不自己拼 URL，交给 `config.proxy` |
| Playwright 线程限制 | 沿用已验证的多子进程模型 |

---

## 5. 与现状冲突的两处论证

1. **「保留两条腿总比一条强」** —— `headed/headless` 兜底线已于 2026-12-14 随 Muse 收敛删除（因从未运行过，无损失）。接入后 `web` 是唯一网页端入口，不再是兜底关系。
2. **方案第 2 章「浏览器协议代码还在」** —— 该代码已删，需改为「浏览器路线从未运行，其代码已按无用代码清理」。

---

## 6. 待决策

| # | 问题 | 方案建议 |
| --- | --- | --- |
| ① | 凭据怎么存 | A：全走 `SecretBox` |
| ② | 邮箱用哪边 | A：二代邮箱池（Microsoft Reader / Apple / Luckmail）；mail.td 六个域名已被烧 |
| ③ | 代理网关 | 适配器读 `config.proxy`，不碰 `.env` |

---

## 7. 核对边界

- 本次只做**只读核对**：import 模块、读源码、取函数签名比对、实测一次 `SecretBox` 加解密往返
- **未写任何实现代码**，未修改 `Snow Auto Register` 与 `muse网页端` 任何文件
- 第 3 章的 6 处修正为方案开工前必须订正的项，改完后方案即可按阶段一启动
