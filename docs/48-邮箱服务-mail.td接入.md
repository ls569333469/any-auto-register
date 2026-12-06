# 48 mail.td 邮箱服务商接入说明

日期：2026-12-06。编号顺接 47。对应实现：`core/base_mailbox.py`（`MailTdMailbox`）+ `api/config.py` + 前端设置页。

---

## 1. 二代架构里的邮箱层（接入位置）

```
core/base_mailbox.py
├── MailboxAccount(email, account_id, extra)        # 统一账号模型
├── BaseMailbox (ABC)                               # 统一接口
│   ├── get_email()                                 # 生成/申请一个邮箱
│   ├── get_current_ids() / get_registration_message_ids()  # 收件基线
│   ├── wait_for_code(account, keyword, timeout, before_ids, code_pattern, **kw)
│   └── resolve_existing_address(email)
├── create_mailbox(provider, extra, proxy)          # 工厂：按 mail_provider 分发
└── 具体实现：MaliAPIMailbox / GPTMailMailbox / ... / MailTdMailbox（本次新增）
```

**接入只需三件事**：新增 provider 类 → 工厂加分支 → 配置键 + 前端选项。
业务侧（注册引擎）通过 `config_store["mail_provider"]` 自动使用，无需改注册逻辑。

---

## 2. mail.td 的官方 API（依据 https://mail.td/api）

Base：`https://api.mail.td`

| 用途 | 请求 | 说明 |
| --- | --- | --- |
| 可用域名 | `GET /api/domains`（**公开**） | 返回 `domains:[{id,domain,is_active,pro_only}]` |
| 建邮箱 | `POST /api/accounts`（Bearer `td_`） | body `{address, password}` → `201 {id, address, token}` |
| 列邮件 | `GET /api/accounts/{id}/messages?page=1` | 每页 30 条，最新在前 |
| 邮件详情 | `GET /api/accounts/{id}/messages/{mid}` | 含 `subject / text_body / html_body` |
| 用户信息 | `GET /api/user/me` | 套餐、额度、用量 |

**免费计划限制**：100 ops/月、1 req/s、邮件保留 **1 小时**、每个邮箱 40MB、邮箱**受密码保护**。

**匿名建邮箱会被拒**：`400 {"error":"proof of work required"}`。
（前端用 Worker 做 PoW：`pow:{t,n,d}` + 重试时带 `token`；文档未给出算法细节，本次未实现 PoW。）

---

## 3. 实现细节（`MailTdMailbox`）

| 能力 | 实现 |
| --- | --- |
| `get_email()` | 取域名（`mailtd_domain` 为空则从 `/api/domains` 选第一个非 pro 且 active）→ 随机 10 位本地名 → `POST /api/accounts` → 返回 `MailboxAccount(extra={account_id, token, password, domain})` |
| 无 Token 时 | 直接报错：`mail.td 需要 API Token（td_ 开头…）`（不会静默失败） |
| `get_current_ids()` | 列第 1 页消息 id 集合，用于收件基线 |
| `wait_for_code()` | 轮询列表 → 拉详情 → 在 `subject/text_body/html_body` 上做正则（默认 `\b([0-9]{6})\b`），支持 `keyword` / `exclude_codes` / `code_pattern` |
| `resolve_existing_address()` | 明确不支持（邮箱受密码保护，仅凭地址无法恢复） |
| 代理 | 复用 `build_requests_proxy_config(proxy)` |

**关键约束**：mail.td 的邮箱密码不可恢复（服务端只存派生密钥），所以密码随 `MailboxAccount.extra` 一起保存。

---

## 4. 配置项（已接入设置页）

| 键 | 含义 | 默认 |
| --- | --- | --- |
| `mail_provider` | 服务商选择，新增选项 `mailtd` | — |
| `mailtd_base_url` | API 地址 | `https://api.mail.td` |
| `mailtd_api_token` | `td_` 令牌（**必填**） | 空 |
| `mailtd_domain` | 收件域名（留空自动选） | 空 |
| `mailtd_password` | 邮箱密码（留空自动生成） | 空 |

前端改动：`Settings.tsx`（服务商下拉 + 4 个字段）、`RegisterTaskPage.tsx`（服务商选项 + 传参）、`Accounts.tsx`（配置透传）。

---

## 5. 实测记录

| 项 | 结果 |
| --- | --- |
| `GET /api/domains`（匿名） | `200`，可用免费域名如 `nqmo.com`、`end.tw`、`uuf.me` |
| `POST /api/accounts`（匿名） | `400 {"error":"proof of work required"}` |
| 无 token 调 `get_email()` | 抛明确错误提示需要 `td_` Token |
| `create_mailbox("mailtd", ...)` | 返回 `MailTdMailbox` 实例，`_pick_domain()` 得到 `nqmo.com` |
| 前端构建 | ✅ 通过（`✓ built`） |
| 邮箱相关测试 | ✅ 187 passed |

---

## 6. 使用方式

1. 登录 https://mail.td → 控制台创建 **API Token**（`td_` 开头）。
2. 设置页 → 邮箱服务商选 `mail.td（需 API Token）` → 填入 `mailtd_api_token` → 保存。
3. 注册任务照常跑（`mail_provider=mailtd` 自动生效）。

**注意额度**：免费 100 ops/月。一次注册大致消耗：建箱 1 + 轮询 3~10 + 详情 1 ≈ 5~12 ops。
即免费额度约够 **8~20 个账号/月**；要量产需要 Pro。

---

## 7. 待办（如需摆脱 Token / PoW）

| 事项 | 说明 |
| --- | --- |
| 实现 PoW | 前端 Worker 计算 `pow:{t,n,d}`，重试时服务端给 `required_difficulty`+`token`；算法未在文档公开，需从 worker 脚本逆向（本次未取到 worker 实际文件） |
| 400 时的提示 | 已把 `proof of work required` 转成"需要 API Token"的中文提示 |
| 邮件 1 小时保留 | 注册后需在 1 小时内取码，超时则码丢失（与 MaliAPI 的 1~3 天不同） |

---

## 8. 前后端「邮箱服务」页面（本次新增）

### 8.1 后端接口（`api/mailtd.py`，已注册到 `/api`）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/mailtd/status` | 连接状态：`token_set`、可用域名、`/api/user/me` 套餐用量 |
| GET | `/api/mailtd/accounts` | 列出我已创建的邮箱（透传 mail.td `/api/user/accounts`） |
| POST | `/api/mailtd/accounts` | 创建邮箱：`{local?, domain?, password?, token?}` → 返回地址/密码/account_id |
| GET | `/api/mailtd/accounts/{id}/messages` | 邮件列表 |
| GET | `/api/mailtd/accounts/{id}/messages/{mid}` | 邮件详情 + **自动提取验证码**（`codes`） |

说明：
- Token 优先取请求参数 `token`，否则用全局配置 `mailtd_api_token`。
- 未配置 Token 时，创建/列信接口返回 `400 未配置 mailtd_api_token`，`/status` 仍可用（域名列表是公开接口）。

### 8.2 前端位置（**已按用户要求修正**）

> 初版误把 mail.td 做成了侧边栏一级菜单「邮箱服务」（`/tools/mailtd`）+ 独立页面。
> 现已撤销：**mail.td 只作为「全局配置 → 邮箱服务」里的一个独立区块**，
> 与 YYDS / Laoudo / Freemail / MoeMail 等并列，不再新增任何侧边栏入口。

配置区块字段（`frontend/src/pages/Settings.tsx`，section title = `mail.td`）：

| 键 | 标签 |
| --- | --- |
| `mailtd_base_url` | API 地址（默认 `https://api.mail.td`） |
| `mailtd_api_token` | API Token（`td_`） |
| `mailtd_domain` | 收件域名（留空自动选） |
| `mailtd_password` | 邮箱密码（留空自动生成） |

后端 `api/mailtd.py` 的接口保留（供后续脚本或自建页面使用，不影响配置流程）。


- 路由：`/tools/mailtd`
- 侧边菜单：**「邮箱服务」**
- 功能：
  1. 输入 `td_` Token → 「保存到配置」写入全局配置；「测试连接」显示域名与套餐用量
  2. 填写本地名/域名 → 「创建」→ 展示地址、密码（可复制）、account_id
  3. 输入 account_id 或完整地址 → 「拉取邮件」→ 列表（时间/发件人/主题）
  4. 点「查看」→ 显示正文，并**高亮识别到的 6 位验证码**

### 8.3 实测

| 接口 | 结果 |
| --- | --- |
| `GET /api/mailtd/status` | `200`，返回域名列表（`nqmo.com`、`end.tw`、`uuf.me` …），`token_set=false` |
| `GET /api/mailtd/accounts` | `400 {"detail":"未配置 mailtd_api_token"}` |
| 前端构建 | ✅ `✓ built` |
| 菜单/路由 | ✅ 已加入（`/tools/mailtd`） |

### 8.4 使用顺序

1. 打开面板 → 侧边栏 **「邮箱服务」**
2. 粘贴 mail.td 控制台生成的 `td_` Token → **保存到配置**
3. 点 **测试连接**（能看到域名和套餐用量即成功）
4. 创建邮箱 → 复制地址/密码备用
5. 注册任务里把 `mail_provider` 选成 `mail.td（需 API Token）`
