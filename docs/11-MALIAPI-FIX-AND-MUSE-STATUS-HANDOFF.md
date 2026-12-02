# 公共邮箱修复与 Muse 注册状态交接（供 Grok 审核）

日期：2026-12-02，时间均为北京时间。项目：`D:\Axiangmu\Snow Auto Register`。

## 1. 结论与本次范围

本次更新完成公共 MaliAPI 邮箱客户端的代理环境隔离、网络异常分类和重复申请保护，已部署统一8000实例。**没有修复或证明解决 Muse 的 `registrationBlocked`、开户后年龄核验要求。** 后续现场记录已经再次出现403，因此“直接拒绝问题已解决”的旧判断应撤回。

GPT和Muse继续共用邮箱、代理服务；本次没有增加Muse专用邮箱实现，没有变更安装ID，没有自动重跑注册。下面22:35、22:38两轮来自用户随后发起的任务。

当前在线接口实查：`GET http://127.0.0.1:8000/api/muse/status`。

```json
{"build":"muse-app-v2-20261202-r5","mailbox_network_revision":"maliapi-20261202-1"}
```

## 2. 起因与定位依据

任务 `task_1796221671633` 于22:28:18报错：

```text
HTTPSConnectionPool(host='maliapi.215.im', port=443): Read timed out. (read timeout=15)
```

该任务尚无“[MaliAPI] 生成邮箱”日志，也无Muse尝试记录。结合引擎执行顺序：申请邮箱成功后才创建AppJournal并进入Muse流程，定位为 `POST /accounts` 申请邮箱阶段，未到Muse发码或最终开户。

只读 `GET /domains` 对照结果：独立Session直连200/1.10秒；继承系统环境路径出现SSLError；当前保存的Shifter连接200/3.00秒。**当前保存连接不等于失败任务当时的代理快照；系统代理证书问题不能直接解释该次ReadTimeout。**

## 3. 实际代码更新

| 文件 | 改动 |
| --- | --- |
| `core/base_mailbox.py` | MaliAPI从`requests.request`改为每次请求使用短生命周期`requests.Session()`，关闭`trust_env`，显式传入任务代理，保持`verify=True`、`timeout=15`，禁用重定向；Session退出时释放资源 |
| 同上 | 新增`MaliAPICreateError(NonRetryableRegisterError)`；申请邮箱发生requests网络异常时，提示创建结果未知、未自动重试、尚未进入目标平台注册；不输出原始异常中的密钥/代理凭据 |
| 同上 | 收件请求继续转换为`MaliAPIReadError`，保留严格基线读取行为；其他网络异常只输出异常类型；3xx作为异常处理，不跟随或自动重试 |
| `api/muse.py` | 状态接口增加`mailbox_network_revision`，用于验证在线进程加载了本次更新 |
| `tests/test_maliapi_network_isolation.py` | 新增10个参数化用例，覆盖环境代理/CA隔离、显式代理、零传输重试、创建失败不重试、Session释放、错误脱敏、收件基线和重定向 |
| `docs/05-AUTO2-PLAN-CHECKLIST.md` | 增加本次实施与未执行项目，作为权威验收清单 |

未增加超时，没有切换邮箱供应商或改变公共代理选择策略。创建邮箱属于写请求：读取超时无法确认供应商是否已经创建，因此阻止自动重开申请。

## 4. 测试、部署与回退

- 相关回归96项通过，报告：`outputs/maliapi-regression.xml`。
- 状态接口增量后相关回归75项通过，报告：`outputs/maliapi-postdeploy.xml`。两批存在重叠，不能称为171个不同测试。
- 新增网络测试使用模拟Session请求，验证配置与错误契约；不能称为真实代理/TLS端到端测试。
- 修复后的客户端通过当前保存代理执行`GET /domains`成功，3.43秒。没有创建邮箱或发码；该请求成功不能证明`POST /accounts`不再偶发超时。
- 部署前确认没有pending/running任务，仅重启已核对身份的本项目8000服务；在线接口确认新修订标记已加载。
- 发布时账号4、任务21、日志20、配置117、尝试7、安装1及密钥校验保持一致。此为发布时快照，后续用户任务会正常增加数据。
- 备份目录：`.secrets/maliapi-timeout-20261202-223145`，包含本次改动前的`base_mailbox.py`、`muse.py`、SQLite在线备份和密钥备份。该目录含敏感数据，不应直接提供给外部审核者。
- 备份索引：`outputs/maliapi-timeout-backup-path.txt`；核对记录：`outputs/maliapi-deployment-check.json`。回退仅恢复本次源码，不能用旧数据库覆盖后续新增数据。

## 5. 更新后的两次现场结果

以下由已保存的任务和尝试摘要复核，未重放注册或凭证。

| 项目 | 22:35轮 | 22:38轮 |
| --- | --- | --- |
| task_id | `task_1796222132322` | `task_1796222288848` |
| 本轮出口 | `123.1.88.100 / JP` | `14.13.170.160 / JP` |
| 邮箱申请与收码 | 正常 | 正常 |
| 最终开户 | HTTP201，`registration=created` | HTTP403，`registration=rejected` |
| result_code | `created_age_verification_required` | `registrationBlocked` |
| 凭证/保存 | `stored / saved` | `not_received / not_applicable` |
| 年龄 | 本轮提交25岁，发送值与任务快照一致 | 本轮提交25岁，发送值与任务快照一致 |
| 后续状态 | 年龄required、候补joined、激活incomplete、条款not_accepted | 年龄/候补等为unknown，不能推断为无需核验 |
| 出口前后观测 | 相同 | 相同 |

两轮使用同一持久安装ID，各自使用不同流程ID。**这只能证明共享安装上下文，不能证明它导致403。** 本次未修改ID。

`exit_consistency=same_at_observed_times`仅表示注册前后两个观测点相同，不证明所有中间请求全程出口一致，也不等于服务端直接报告其看到的IP。

任务公共`status=done`表示执行结束，并非注册成功；最新失败任务公共摘要中`registered=1`与尝试`registration=rejected`并存，审核时应检查计数语义，不能把该计数当作成功开户证据。

## 6. 关于日志中三个IP

22:38任务日志对应：

1. `218.40.104.231`：任务启动时，用已保存Shifter连接做前置检测。
2. `185.220.239.149`：不使用该显式代理的直连对照。
3. `14.13.170.160`：注册前派生独立会话后探测的本轮出口；注册配置随后使用此代理快照。

前一条回复曾将第一个IP误写为`218.104.231.7`，以本节日志核对值为准。这三项不代表注册途中切换了三次IP。现有代码仍在注册前派生会话，同轮固定配置；没有实现跨任务稳定代理会话。

## 7. r5既有范围（与本次邮箱修复分开审核）

r5此前已实现标准HTTP/2适配、真实产品UA、生日校验及发送一致性核对、部分交互类型识别、开户前系统年龄收集与开户后年龄核验分开分类、尾部出口观测等。详见`docs/10-MUSE-GROK-SEVEN-POINT-IMPLEMENTATION-PLAN.md`及`docs/evidence/muse-r5-seven-point-code-release-2026-12-02.json`。

现有客户端仍是Python协议实现，并非完整Android App：没有原生Tigon，没有Android设备证明集成；账号选择/NTP/恢复/双因素的完整继续流程和认证进程重启恢复未完成。不能以“支持HTTP/2”声称已复现原生Tigon或完整APK行为，也不能把服务端要求年龄核验直接归因于生日填写错误。

## 8. 请Grok重点审核

1. 公共邮箱Session隔离是否正确保留显式代理，是否影响既有自定义CA使用场景。
2. `MaliAPICreateError`是否被任务层真正识别为不重试；当前新增用例验证了异常继承和单次调用，但没有专门覆盖该异常穿过所有平台注册任务的端到端调度路径。
3. 创建超时结果未知的提示是否准确；15秒预算与任务TTL、停止控制是否协调，避免单纯延长超时。
4. 收件网络异常仍应保持严格基线及既有轮询行为，不能吞掉异常后将旧邮件误认作本轮验证码。
5. 本次未全面整理HTTP错误正文和异常成功响应：部分既有分支仍可能将供应商原文或返回对象拼入异常，值得另行审核脱敏；不能声称所有异常路径已脱敏。
6. 用户成功/失败页面、公共计数、尝试摘要和账号保存是否一致，尤其应区分“开户成功但需核验”与“开户被拒绝”。
7. 对服务端年龄核验和403保持原因未知，依据合法可观测证据检查协议契约和状态机，不用更换身份标识或伪造设备证明来规避服务端限制。

审核时保留当前大量既有未提交修改；不要直接reset/restore整个工作区。先给出文件、具体问题、证据和影响，再做必要且独立的修复。不要外发API key、完整代理URL、邮箱验证码、账号凭证、私有HAR或备份目录内容。
