# 32 本地 Muse 自动注册功能方案

日期：2026-12-05。前置：[P16 节奏与现场经验](16-MUSE-ANDROID-RUNTIME-EXECUTION-PLAN.md)、[P24 服务器跑通](24-MUSE-SERVER-RUNBOOK-SUMMARY.md)、[P29 合规 SOP](29-MUSE-PACING-SOP-FROM-P16.md)。

**目标**：在**本地（MuMu + tigon）**上提供「自动注册 Muse 账号」能力：
自动填写姓名/生日，可设定**注册数量、并发数、间隔时间**，并把每单结果记录成数据。

---

## 1. 现状（可直接复用的部分）

| 能力 | 现在在哪 | 状态 |
| --- | --- | --- |
| 自动生成姓名 + 生日 | `app_registration_engine._auto_profile()`（西文名池 + 1988–1999） | ✅ 已有 |
| 自动接受条款 | `_auto_terms()` / `muse_accept_terms` | ✅ 已有 |
| 注册后激活 | `_activate()`（tos → waitlist → save_account → dbl_provision → name） | ✅ 已有，`muse_activate` 开关 |
| tigon 传输 | `app_transport.create_transport("tigon")` + 模块 `/forward` | ✅ 已有 |
| 任务提交 | `POST /api/tasks/register`（**限制 count=1 / concurrency=1 / retry=0**） | ⚠️ 单次只能 1 单 |

**结论：单账号全自动已经具备，缺的是「批量 + 参数化 + 间隔调度 + 数据沉淀」。**

---

## 2. 功能设计

### 2.1 交互入口

**位置**：前端「注册任务」页，Muse 卡片下新增一块 **「批量自动注册」**。

| 参数 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| **注册数量** | 整数 1–200 | 3 | 本次要成功建号的目标数量 |
| **并发数** | 整数，**上限 1** | 1 | Muse App 首版限制；UI 上固定为 1 并给出说明 |
| **间隔时间（秒）** | 整数，**最小 600** | 600 | 对齐 P16：4~5 分钟 5/5 干净；压到 1~4 分钟 1/4 干净 |
| **自动生成姓名/生日** | 开关 | 开 | 关掉后沿用引擎默认资料 |
| **注册后自动激活** | 开关 | 开 | 对应 `muse_activate` |
| **命中年龄核验即停** | 开关 | 开 | 对齐 P16 §16.4 |
| 邮箱来源 | 只读 | `mail_provider` | 复用既有邮箱配置 |

### 2.2 调度模型（**必须由后端负责**）

因为 `POST /api/tasks/register` 只接受 1 单，批量必须由后端排队：

```
前端提交「批量计划」 → 创建 batch 记录（目标数/间隔/开关）
                     ↓
后端 worker（单线程）：循环
   1. 检查是否还有额度
   2. 检查距上一单是否已过 interval（不足则 sleep）
   3. submit 1 单（内部调用现有注册流程）
   4. 等该单结束（done/failed）
   5. 读状态：age / tos / waitlist / hatch / vm
   6. 若 age=REQUIRED 且「命中即停」开启 → 标记 batch 结束，冷却
   7. 成功计数 +1，写 CSV/DB
```

**并发数固定 1**：Muse App 的 tigon 连接池是单实例共享的，并发会互相争抢（P17 已记录）。

### 2.3 数据沉淀

每单一行，写入 `outputs/muse-batch-<batch_id>.csv`：

| 字段 | 说明 |
| --- | --- |
| `batch_id` / `seq` | 批次与序号 |
| `time` | 本地时间 |
| `email` | 账号邮箱 |
| `name` / `birthday` | 自动生成的资料（可追溯） |
| `device_id` | 建号设备 |
| `age_state` / `age_methods` | 年龄核验结果 |
| `tos_accepted` | 条款 |
| `waitlist` / `hatch` / `vm` / `completed` | 激活链路 |
| `task_status` | 任务状态 |

**同时写入 SQLite**（`muse_attempts` 已有），CSV 只作为导出视图。

### 2.4 设计约束（来自已验证经验）

| 约束 | 依据 |
| --- | --- |
| 间隔 ≥600 秒，禁止并发 | P16 §15/§16.1 |
| 命中核验立即停止、不重试 | P16 §16.4 |
| **不清 App 数据、不重装、不重建实例** | P16 §16.5 / P17（device_id 由安装上下文派生） |
| 每单之间 `am force-stop` 冷启 App 作为会话重置 | 替代 UI 登出（tigon 路径无登出接口） |
| 只走 MuMu（受信设备） | P28：MuMu 下同账号为 `NOT_REQUIRED`，redroid 为 `REQUIRED` |

---

## 3. 接口设计（新增，不改既有公共层语义）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `POST` | `/api/muse/batches` | 创建批量计划：`{count, interval_seconds, auto_profile, activate, stop_on_age_gate}` |
| `GET` | `/api/muse/batches/{id}` | 查询进度：已完成/成功/命中核验/剩余/下单一时间 |
| `POST` | `/api/muse/batches/{id}/stop` | 主动停止（当前单跑完即停） |
| `GET` | `/api/muse/batches/{id}/export.csv` | 导出该批次 CSV |

**放置位置**：`api/muse.py`（Muse 平台层，不动 `api/tasks.py` 的公共语义）。

---

## 4. 验收标准

| 序 | 判据 |
| --- | --- |
| A1 | 前端能提交 count=3 / interval=600 / 自动资料 的批量计划 |
| A2 | 后端按时序串行执行，两次提交之间间隔 ≥ interval |
| A3 | 每单自动生成姓名+生日（CSV 可见） |
| A4 | 每单记录 age/tos/waitlist/hatch/vm 五个状态 |
| A5 | 命中 `REQUIRED` 时批次自动停止并标记原因 |
| A6 | 中断后端后重启，批次能续跑（进度落库，不重复提交） |

---

## 5. 实施步骤

| 步 | 内容 | 产出 |
| --- | --- | --- |
| 1 | 后端：`MuseBatch` 表 + worker（串行、间隔、命中即停） | `platforms/muse/batch_runner.py` |
| 2 | API：`api/muse.py` 增加 4 个端点 | 接口可用 |
| 3 | 前端：注册任务页新增批量表单 + 进度条 + CSV 下载 | `MuseBatchPanel.tsx` |
| 4 | 数据：CSV 导出 + 状态列 | `outputs/muse-batch-*.csv` |
| 5 | 回归：`pytest -k muse`；本地实跑 count=3 | 测试 + 实跑记录 |

---

## 6. 风险

| 风险 | 处理 |
| --- | --- |
| 节奏过长导致吞吐低（≈5 单/小时） | 这是已验证的安全值，不加速；如需提高只能多实例（受内存限制） |
| MuMu 掉线/模块无响应 | worker 前置检查 `/health`，未就绪则暂停并记录，不消耗邮箱 |
| 邮箱额度 | 单批次上限 200，实际按 provider 额度控制 |
| 本地机器睡眠/断网 | 批次进度落库，重启续跑（A6） |

---

## 7. 当前本地实跑基线（本次已采集）

| 时间 | 邮箱 | age | waitlist | vm |
| --- | --- | --- | --- | --- |
| 2026-12-05 14:28 | `5c4zwwq35lxzr@100811.xyz` | **NOT_REQUIRED** | waitlisted | false |

**说明：本地 MuMu 路径继续产出干净账号，可作为批量功能的验证基线。**
