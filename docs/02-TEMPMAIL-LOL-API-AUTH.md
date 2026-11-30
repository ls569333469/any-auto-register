# 02 TempMail.lol API 认证修复

2026-11-29

TempMail.lol 从 11 月 26 日起要求免费账户也使用 API Key 创建收件箱。二代仍匿名调用建箱接口，并把认证错误显示为「返回空邮箱」。

按 [官方 API 文档](https://tempmail.lol/api)，保留 `POST https://api.tempmail.lol/v2/inbox/create`，从全局设置读取 API Key，在建箱请求中发送 `Authorization: Bearer <API Key>`。缺少 Key 时给出配置提示。服务端拒绝时显示 HTTP 状态或认证提示，避免输出请求头或响应正文。读信仍使用建箱返回的收件箱 token。

- [x] 使用模拟服务端验证建箱认证、收件箱 token 和失败提示。
- [x] 构建前端，确认全局设置包含密码样式的 API Key 字段。
- [x] 部署到本机 8000，确认首页和新版配置接口可用。
- [ ] 部署后使用有效 Key 验证真实建箱和读信。

部署后，在「设置 → 邮箱 → TempMail.lol」保存账号页面生成的 API Key。真实建箱和读信需要使用已保存的有效 Key 单独验收。
