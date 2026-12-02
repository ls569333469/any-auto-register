# Grok 五项修正：Codex 二次复核

日期：2026-12-01，Asia/Shanghai。结论：**88 项原测试通过，仍有两项 P1，不批准部署收口。** 本次未修改产品代码、未重启服务、未注册或发码。原有服务保留。

## 通过的验证

解释器：`D:\Axiangmu\Snow Auto Register\.venv\Scripts\python.exe`。

复跑 Grok 记录的九文件组合：test_muse_review_fixes、test_muse_predeploy_fixes、test_muse_registration、test_register_task_controls、test_shifter_attempt_sid、test_shifter_registration_task_exit、test_shifter_proxy_management、test_icloud_plugin、test_chatgpt_plugin。

结果：88 passed，退出码 0，耗时 2.13 秒；一条已有 Starlette 弃用警告。conftest 在导入 core.db 前创建临时数据库；另为本次进程设置临时加密密钥文件，未读取真实 Key。测试未访问官网。原测试数量和通过声明属实，覆盖范围不足以证明下列边界。

✔ 请求发出时关联 action_id、已有 HTTP 响应的归因和延迟旧响应处理：隔离通过。

✔ 单账号保存失败后加密保留、从数据库重新读取并只做本地恢复：隔离通过。

✔ 停止/跳过时未提交邮箱回收、已提交状态保留：隔离通过。

✔ 诊断 URL 去查询参数及字符串 Request.failure 记录：隔离通过。

## P1：TTL 未计入第一次代理探测耗时

位置：api/tasks.py:919–935；core/shifter.py:494。

任务先调用 prepare_attempt_exit(probe=True)，该函数已经调用 check_connectivity 使用新 sid，返回后才调用 _deadline_from_ttl。当前 helper 没有拿到首次探测时刻。

无网络复现：真实 prepare_attempt_exit，只替换 check_connectivity，用虚拟时钟模拟探测耗时 30 秒；TTL 180 秒。首次代理使用 t=0，返回时 t=30，当前计算 deadline=210，随后 t=190 的 _ensure_round_deadline 仍允许继续。按首次使用前的保守期限应为 t=180。

最小修改：在被选择 sid 的首次探测前记录单调起点并计算期限，随准备结果返回；任务复用该期限。若准备阶段换 sid，分别记录每个 sid，返回最终使用者的期限。补探测耗时和准备返回已过期的测试。还需避免阻塞操作跨过期限后继续提交；本项隔离复现不能证明真实供应商固定同 IP。

## P1：完成请求断线后的结果未知仍触发重开

位置：platforms/muse/registration_engine.py:200、311–318；api/tasks.py:1175。

HTTP 429/5xx 已有不可重试处理，但没有 HTTP 响应的路径未覆盖：request_failed 只写诊断，wait_for 超时抛 TimeoutError，公共任务将其视为可重试。

无官网复现：临时库 FastAPI TestClient 提交真实 /api/tasks/register；替换平台执行边界，在真实引擎 wait_for 前记录 register-completion 请求及 ERR_CONNECTION_RESET；timeout=0 压缩等待，无响应、无候补文案。请求数量 1、重试 2，实际 register() 被调用 3 次，最终 success=0、status=done。done 是批次结束语义，不是成功；问题在于结果未知时重新走注册。

最小修改：在 completion 请求发出时标记最终提交已发出、结果待确认；此后超时、断线、点击期间已发请求再抛错均须转成不可重试的未知结果，保留实际邮箱和阶段。尚未发出请求的页面操作异常另行处理。补上述三类边界用例，不通过关闭所有注册重试掩盖问题。

## 测试断言质量

tests/test_muse_review_fixes.py:288 的 `assert row.status in {"waitlisted", "registered"} or True` 永远成功。应断言 Muse 恢复结果准确为 waitlisted；不能允许 registered 混过候补验收。此问题不否认其他断言已验证密文恢复，但该行没有验证状态正确性。

## 后续与边界

先修两项 P1 和无效断言，再只回归相关用例；定向取证、YYDS 自动收码、TTL 首尾出口、真实页面任务与刷新、部署仍未验收。03/05 原历史意见和 Grok 实施记录保留，最新结论置于文首。产品代码、.env、运行库和已有服务均未被本次复核修改。
