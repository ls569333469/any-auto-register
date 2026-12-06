import { useState } from 'react'
import { Alert, Button, Card, Descriptions, Input, Space, Table, Tag, Typography, message } from 'antd'
import { apiFetch } from '@/lib/utils'

type Domain = { domain: string; pro_only: boolean; is_active: boolean }

export default function MailTdPage() {
  const [token, setToken] = useState('')
  const [domains, setDomains] = useState<Domain[]>([])
  const [user, setUser] = useState<any>(null)
  const [mailbox, setMailbox] = useState<{ address: string; password: string; account_id: string } | null>(null)
  const [local, setLocal] = useState('')
  const [domain, setDomain] = useState('')
  const [accountId, setAccountId] = useState('')
  const [messages, setMessages] = useState<any[]>([])
  const [detail, setDetail] = useState<any>(null)
  const [busy, setBusy] = useState(false)

  const call = async (path: string, init?: RequestInit) => {
    const resp = await apiFetch(path, init)
    if (!resp.ok) throw new Error((await resp.json().catch(() => ({}))).detail || `HTTP ${resp.status}`)
    return resp.json()
  }

  const testConnection = async () => {
    setBusy(true)
    try {
      const data = await call(`/mailtd/status${token ? `?token=${encodeURIComponent(token)}` : ''}`)
      setDomains(data.domains || [])
      setUser(data.user || null)
      message.success(`连接成功：${(data.domains || []).length} 个域名`)
    } catch (error: any) { message.error(String(error.message || error)) } finally { setBusy(false) }
  }

  const saveToken = async () => {
    setBusy(true)
    try {
      await call('/config', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ mailtd_api_token: token }) })
      message.success('token 已保存到全局配置')
    } catch (error: any) { message.error(String(error.message || error)) } finally { setBusy(false) }
  }

  const createMailbox = async () => {
    setBusy(true)
    try {
      const data = await call('/mailtd/accounts', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ local, domain, token }) })
      setMailbox(data)
      setAccountId(data.account_id || data.address)
      message.success(`已创建：${data.address}`)
    } catch (error: any) { message.error(String(error.message || error)) } finally { setBusy(false) }
  }

  const loadMessages = async (id = accountId) => {
    if (!id) { message.warning('先填 account_id'); return }
    setBusy(true)
    try {
      const data = await call(`/mailtd/accounts/${encodeURIComponent(id)}/messages${token ? `?token=${encodeURIComponent(token)}` : ''}`)
      setMessages(data.messages || [])
    } catch (error: any) { message.error(String(error.message || error)) } finally { setBusy(false) }
  }

  const openMessage = async (messageId: string) => {
    setBusy(true)
    try {
      const data = await call(`/mailtd/accounts/${encodeURIComponent(accountId)}/messages/${messageId}${token ? `?token=${encodeURIComponent(token)}` : ''}`)
      setDetail(data)
    } catch (error: any) { message.error(String(error.message || error)) } finally { setBusy(false) }
  }

  return <Space direction="vertical" size="middle" style={{ width: '100%' }}>
    <Card title="mail.td 连接">
      <Space wrap>
        <Input.Password style={{ width: 380 }} placeholder="td_ 开头的 API Token（在 mail.td 控制台创建）"
          value={token} onChange={(e) => setToken(e.target.value)} />
        <Button onClick={saveToken} loading={busy} disabled={!token}>保存到配置</Button>
        <Button type="primary" onClick={testConnection} loading={busy}>测试连接</Button>
      </Space>
      {user && <Descriptions size="small" column={3} style={{ marginTop: 12 }}
        items={[
          { key: 'plan', label: '套餐', children: String(user.plan || '-') },
          { key: 'used', label: '本月用量', children: String(user.ops_used ?? user.usage ?? '-') },
          { key: 'limit', label: '额度', children: String(user.ops_limit ?? user.limit ?? '-') },
        ]} />}
      {domains.length > 0 && <div style={{ marginTop: 12 }}>
        <Typography.Text type="secondary">可用域名：</Typography.Text>
        <Space wrap style={{ marginTop: 6 }}>
          {domains.map((d) => <Tag key={d.domain} color={d.pro_only ? 'gold' : 'green'}>{d.domain}{d.pro_only ? '（Pro）' : ''}</Tag>)}
        </Space>
      </div>}
    </Card>

    <Card title="创建邮箱">
      <Space wrap>
        <Input style={{ width: 200 }} placeholder="本地名（留空随机）" value={local} onChange={(e) => setLocal(e.target.value)} />
        <Input style={{ width: 200 }} placeholder="域名（留空自动选）" value={domain} onChange={(e) => setDomain(e.target.value)} />
        <Button type="primary" onClick={createMailbox} loading={busy}>创建</Button>
      </Space>
      {mailbox && <Alert style={{ marginTop: 12 }} type="success" showIcon message={`邮箱：${mailbox.address}`}
        description={<span>密码：<Typography.Text copyable>{mailbox.password}</Typography.Text> ｜ account_id：<Typography.Text copyable>{mailbox.account_id}</Typography.Text></span>} />}
    </Card>

    <Card title="收件箱">
      <Space wrap style={{ marginBottom: 12 }}>
        <Input style={{ width: 360 }} placeholder="account_id 或完整邮箱地址" value={accountId} onChange={(e) => setAccountId(e.target.value)} />
        <Button onClick={() => loadMessages()} loading={busy}>拉取邮件</Button>
      </Space>
      <Table size="small" rowKey="id" dataSource={messages} pagination={false}
        columns={[
          { title: '时间', dataIndex: 'created_at', width: 180 },
          { title: '发件人', dataIndex: 'from', ellipsis: true },
          { title: '主题', dataIndex: 'subject', ellipsis: true },
          { title: '操作', width: 90, render: (_: any, row: any) => <Button size="small" onClick={() => openMessage(row.id)}>查看</Button> },
        ]} />
      {detail && <Card size="small" style={{ marginTop: 12 }} title={detail.message?.subject || '邮件详情'}>
        {detail.codes?.length > 0 && <Alert type="warning" showIcon message={`识别到验证码：${detail.codes.join(' / ')}`} style={{ marginBottom: 8 }} />}
        <Typography.Paragraph copyable={{ text: detail.message?.text_body || '' }} style={{ whiteSpace: 'pre-wrap', maxHeight: 320, overflow: 'auto' }}>
          {detail.message?.text_body || detail.message?.html_body || '(无正文)'}
        </Typography.Paragraph>
      </Card>}
    </Card>
  </Space>
}
