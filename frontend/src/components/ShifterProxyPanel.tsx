import { useEffect, useState } from 'react'
import { Alert, Button, Card, Descriptions, Form, Input, Popconfirm, Space, Table, Tag, Typography, message } from 'antd'
import { ReloadOutlined } from '@ant-design/icons'
import { apiFetch } from '@/lib/utils'

interface TrafficTotals {
  metered: boolean | null
  quota_display: string
  used_display: string
  remaining_display: string
  overage_display: string
  used_percent_display: string
}

interface MembershipRow {
  id?: string | null
  plan?: string | null
  service?: string | null
  status?: string | null
  is_trial?: boolean
  metered?: boolean | null
  quota_display: string
  used_display: string
  remaining_display: string
  overage_display: string
  used_percent_display: string
  workspace_name?: string | null
  workspace_role?: string | null
  resets_at?: string | null
  usable_for_dynamic_proxy?: boolean
}

interface UsageResult {
  status: string
  message: string
  totals: TrafficTotals | null
  memberships: MembershipRow[]
  reason?: string | null
  fetched_at?: string | null
  api_token_configured?: boolean
}

interface ExitGeo {
  ip?: string | null
  country?: string | null
  country_name?: string | null
  region?: string | null
  city?: string | null
  elapsed_ms?: number | null
}

interface DirectComparison extends ExitGeo {
  label?: string
  ok: boolean
  same_ip?: boolean | null
  reason?: string | null
}

interface CheckResult extends ExitGeo {
  status: string
  ok: boolean
  message: string
  reason?: string | null
  warning?: string | null
  exit_confirmed?: boolean
  same_ip?: boolean | null
  checked_at?: string | null
  connection_configured?: boolean
  connection_redacted?: string
  direct_comparison?: DirectComparison | null
}

export interface ShifterSnapshot {
  provider_type: string
  api_token_configured: boolean
  connection_configured: boolean
  connection_redacted: string
  usage: UsageResult | null
  check: CheckResult | null
}

function statusColor(status: string) {
  if (status === 'ok') return 'success'
  if (status === 'not_configured' || status === 'no_valid_plan') return 'warning'
  return 'error'
}

function formatShanghai(value?: string | null) {
  if (!value) return '未知'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return `${date.toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' })}（上海时间）`
}

function unknown(value?: string | null) {
  return value && value.trim() ? value : '未知'
}

function formatLocation(row?: { country?: string | null; country_name?: string | null; region?: string | null; city?: string | null } | null) {
  if (!row) return '未知'
  const countryParts = [row.country, row.country_name].filter((value, index, all) => value && all.indexOf(value) === index)
  const parts = [...countryParts, row.region, row.city].filter(Boolean)
  return parts.length ? parts.join(' / ') : '未知'
}

function formatIp(value?: string | null) {
  return value && value.trim() ? value : '未知'
}

export default function ShifterProxyPanel({ snapshot, onChanged }: { snapshot: ShifterSnapshot; onChanged: () => Promise<void> | void }) {
  const [usage, setUsage] = useState<UsageResult | null>(snapshot.usage)
  const [check, setCheck] = useState<CheckResult | null>(snapshot.check)
  const [usageLoading, setUsageLoading] = useState(false)
  const [checkLoading, setCheckLoading] = useState(false)
  const [savingToken, setSavingToken] = useState(false)
  const [savingConnection, setSavingConnection] = useState(false)
  const [apiToken, setApiToken] = useState('')
  const [proxyUrl, setProxyUrl] = useState('')

  useEffect(() => {
    setUsage(snapshot.usage)
    setCheck(snapshot.check)
  }, [snapshot])

  useEffect(() => {
    let cancelled = false
    const loadUsage = async () => {
      setUsageLoading(true)
      try {
        const data = await apiFetch('/proxies/shifter/usage') as UsageResult
        if (!cancelled) setUsage(data)
      } catch (error: any) {
        if (!cancelled) {
          message.error(`用量查询失败: ${error.message || '未知错误'}`)
        }
      } finally {
        if (!cancelled) setUsageLoading(false)
      }
    }
    loadUsage()
    return () => {
      cancelled = true
    }
  }, [])

  const refreshUsage = async () => {
    setUsageLoading(true)
    try {
      const data = await apiFetch('/proxies/shifter/usage') as UsageResult
      setUsage(data)
    } catch (error: any) {
      message.error(`用量查询失败: ${error.message || '未知错误'}`)
    } finally {
      setUsageLoading(false)
    }
  }

  const saveToken = async () => {
    if (!apiToken.trim()) {
      message.warning('请输入账户 API Token')
      return
    }
    setSavingToken(true)
    try {
      await apiFetch('/proxies/shifter/config', {
        method: 'PUT',
        body: JSON.stringify({ api_token: apiToken.trim() }),
      })
      setApiToken('')
      message.success('账户 API Token 已保存')
      await onChanged()
      await refreshUsage()
    } catch (error: any) {
      message.error(`保存失败: ${error.message || '未知错误'}`)
    } finally {
      setSavingToken(false)
    }
  }

  const clearToken = async () => {
    setSavingToken(true)
    try {
      await apiFetch('/proxies/shifter/config', {
        method: 'PUT',
        body: JSON.stringify({ clear_api_token: true }),
      })
      setApiToken('')
      message.success('已清除账户 API Token')
      await onChanged()
      await refreshUsage()
    } catch (error: any) {
      message.error(`清除失败: ${error.message || '未知错误'}`)
    } finally {
      setSavingToken(false)
    }
  }

  const saveConnection = async () => {
    if (!proxyUrl.trim()) {
      message.warning('请输入代理连接地址')
      return
    }
    setSavingConnection(true)
    try {
      await apiFetch('/proxies/shifter/config', {
        method: 'PUT',
        body: JSON.stringify({ proxy_url: proxyUrl.trim() }),
      })
      setProxyUrl('')
      message.success('代理连接已保存')
      await onChanged()
    } catch (error: any) {
      message.error(`保存失败: ${error.message || '未知错误'}`)
    } finally {
      setSavingConnection(false)
    }
  }

  const clearConnection = async () => {
    setSavingConnection(true)
    try {
      await apiFetch('/proxies/shifter/config', {
        method: 'PUT',
        body: JSON.stringify({ clear_proxy_url: true }),
      })
      setProxyUrl('')
      message.success('已清除代理连接')
      await onChanged()
    } catch (error: any) {
      message.error(`清除失败: ${error.message || '未知错误'}`)
    } finally {
      setSavingConnection(false)
    }
  }

  const runCheck = async () => {
    setCheckLoading(true)
    try {
      const data = await apiFetch('/proxies/shifter/check', { method: 'POST' }) as CheckResult
      setCheck(data)
      if (data.ok) {
        message.success(data.message)
      } else {
        message.error(data.message)
      }
      await onChanged()
    } catch (error: any) {
      message.error(`连通性检测失败: ${error.message || '未知错误'}`)
    } finally {
      setCheckLoading(false)
    }
  }

  const columns = [
    {
      title: '套餐',
      dataIndex: 'plan',
      render: (value: string | null, row: MembershipRow) => (
        <Space direction="vertical" size={0}>
          <span>{unknown(value)}</span>
          {row.is_trial && <Tag color="blue">试用</Tag>}
        </Space>
      ),
    },
    { title: '类型', dataIndex: 'service', render: (value: string | null) => unknown(value) },
    {
      title: '状态',
      dataIndex: 'status',
      render: (value: string | null, row: MembershipRow) => (
        <Space>
          <span>{unknown(value)}</span>
          {row.usable_for_dynamic_proxy && <Tag color="success">可用于动态代理</Tag>}
        </Space>
      ),
    },
    {
      title: '工作区',
      key: 'workspace',
      render: (_: unknown, row: MembershipRow) => (
        <span>{unknown(row.workspace_name)}{row.workspace_role ? ` / ${row.workspace_role}` : ''}</span>
      ),
    },
    { title: '配额', dataIndex: 'quota_display' },
    { title: '已用', dataIndex: 'used_display' },
    { title: '剩余', dataIndex: 'remaining_display' },
    { title: '超限', dataIndex: 'overage_display' },
    { title: '使用率', dataIndex: 'used_percent_display' },
    {
      title: '重置时间',
      dataIndex: 'resets_at',
      render: (value: string | null) => formatShanghai(value),
    },
  ]

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <Card title="Shifter 账户">
        <Descriptions column={2} size="small">
          <Descriptions.Item label="供应商类型">{snapshot.provider_type || '动态代理'}</Descriptions.Item>
          <Descriptions.Item label="账户状态">
            <Tag color={snapshot.api_token_configured ? 'success' : 'warning'}>
              {snapshot.api_token_configured ? '已配置密钥' : '未配置密钥'}
            </Tag>
            {usage && <Tag color={statusColor(usage.status)}>{usage.message}</Tag>}
          </Descriptions.Item>
          <Descriptions.Item label="账户 API Token">
            {snapshot.api_token_configured ? '已配置' : '未配置'}
          </Descriptions.Item>
          <Descriptions.Item label="代理连接">
            {snapshot.connection_configured ? `已配置 ${snapshot.connection_redacted || ''}`.trim() : '未配置'}
          </Descriptions.Item>
        </Descriptions>

        <Form layout="vertical" style={{ marginTop: 16 }}>
          <Form.Item label="账户 API Token" extra="仅用于官方用量接口。前端不回显已保存的密钥。">
            <Space.Compact style={{ width: '100%' }}>
              <Input.Password
                value={apiToken}
                onChange={(event) => setApiToken(event.target.value)}
                placeholder={snapshot.api_token_configured ? '已配置，输入新值以替换' : '在本机后端保存，不会出现在页面回显中'}
                autoComplete="off"
              />
              <Button type="primary" loading={savingToken} onClick={saveToken}>保存 Token</Button>
              <Popconfirm title="确认清除已保存的账户 API Token？" onConfirm={clearToken} okText="清除" cancelText="取消">
                <Button disabled={!snapshot.api_token_configured} loading={savingToken}>清除</Button>
              </Popconfirm>
            </Space.Compact>
          </Form.Item>
          <Form.Item label="代理连接地址" extra="不会自动写入手动代理池。仅当用「设为任务出口」保存为 Shifter 后，注册任务才会使用该连接。">
            <Space.Compact style={{ width: '100%' }}>
              <Input
                value={proxyUrl}
                onChange={(event) => setProxyUrl(event.target.value)}
                placeholder={snapshot.connection_configured ? '已配置，输入新地址以替换' : 'http://user:pass@host:port'}
                style={{ fontFamily: 'monospace' }}
                autoComplete="off"
              />
              <Button type="primary" loading={savingConnection} onClick={saveConnection}>保存连接</Button>
              <Popconfirm title="确认清除已保存的代理连接？" onConfirm={clearConnection} okText="清除" cancelText="取消">
                <Button disabled={!snapshot.connection_configured} loading={savingConnection}>清除</Button>
              </Popconfirm>
            </Space.Compact>
          </Form.Item>
        </Form>
      </Card>

      <Card
        title="账户用量"
        extra={
          <Button icon={<ReloadOutlined spin={usageLoading} />} onClick={refreshUsage} loading={usageLoading}>
            刷新用量
          </Button>
        }
      >
        {usage ? (
          <Space direction="vertical" style={{ width: '100%' }} size={16}>
            <Alert
              type={usage.status === 'ok' ? 'success' : usage.status === 'not_configured' || usage.status === 'no_valid_plan' ? 'warning' : 'error'}
              message={usage.message}
              description={usage.reason || (usage.fetched_at ? `最近查询：${formatShanghai(usage.fetched_at)}` : undefined)}
              showIcon
            />
            {usage.totals && (
              <Descriptions column={3} size="small">
                <Descriptions.Item label="配额">{usage.totals.quota_display}</Descriptions.Item>
                <Descriptions.Item label="已用">{usage.totals.used_display}</Descriptions.Item>
                <Descriptions.Item label="剩余">{usage.totals.remaining_display}</Descriptions.Item>
                <Descriptions.Item label="超限">{usage.totals.overage_display}</Descriptions.Item>
                <Descriptions.Item label="使用率">{usage.totals.used_percent_display}</Descriptions.Item>
              </Descriptions>
            )}
            <Table
              rowKey={(row, index) => row.id || String(index)}
              columns={columns}
              dataSource={usage.memberships}
              pagination={false}
              locale={{ emptyText: '暂无套餐数据' }}
              size="small"
            />
          </Space>
        ) : (
          <Typography.Text type="secondary">正在查询用量…</Typography.Text>
        )}
      </Card>

      <Card
        title="连通性检测"
        extra={
          <Button type="primary" onClick={runCheck} loading={checkLoading}>
            测试连通性
          </Button>
        }
      >
        <Typography.Paragraph type="secondary" style={{ marginTop: 0 }}>
          使用已保存的 Shifter 连接访问一次 IP Info，成功后再单独做一次直连对照。结果只代表该次请求，失败时不会回退到直连或手动代理，也不会改动任务代理池。若两边 IP 相同，不能确认为 Shifter 出口。
        </Typography.Paragraph>
        {check ? (
          <Space direction="vertical" style={{ width: '100%' }} size={16}>
            <Alert
              type={check.ok ? (check.exit_confirmed ? 'success' : 'warning') : check.status === 'not_configured' ? 'warning' : 'error'}
              message={check.message}
              description={check.reason || check.warning || undefined}
              showIcon
            />
            {check.ok && check.warning && check.reason && (
              <Alert type="warning" message={check.warning} showIcon />
            )}
            <Descriptions title="Shifter 代理出口" column={2} size="small">
              <Descriptions.Item label="检测状态">{check.ok ? (check.exit_confirmed ? '已确认代理出口' : '成功，待确认') : '失败'}</Descriptions.Item>
              <Descriptions.Item label="耗时">{check.elapsed_ms != null ? `${check.elapsed_ms} ms` : '未知'}</Descriptions.Item>
              <Descriptions.Item label="出口国家/地区">{formatLocation(check)}</Descriptions.Item>
              <Descriptions.Item label="出口 IP">
                <span style={{ fontFamily: 'monospace' }}>{formatIp(check.ip)}</span>
              </Descriptions.Item>
              <Descriptions.Item label="检测时间">{formatShanghai(check.checked_at)}</Descriptions.Item>
            </Descriptions>
            {check.direct_comparison ? (
              <Descriptions title={check.direct_comparison.label || '直连对照'} column={2} size="small">
                <Descriptions.Item label="对照状态">{check.direct_comparison.ok ? '成功' : '失败'}</Descriptions.Item>
                <Descriptions.Item label="耗时">{check.direct_comparison.elapsed_ms != null ? `${check.direct_comparison.elapsed_ms} ms` : '未知'}</Descriptions.Item>
                <Descriptions.Item label="本机出口国家/地区">{formatLocation(check.direct_comparison)}</Descriptions.Item>
                <Descriptions.Item label="本机出口 IP">
                  <span style={{ fontFamily: 'monospace' }}>{formatIp(check.direct_comparison.ip)}</span>
                </Descriptions.Item>
                <Descriptions.Item label="与代理 IP 比较">
                  {check.direct_comparison.same_ip === true ? '相同，可能是本机出口' : check.direct_comparison.same_ip === false ? '不同，可确认为代理出口' : '未知'}
                </Descriptions.Item>
                {check.direct_comparison.reason ? (
                  <Descriptions.Item label="对照说明">{check.direct_comparison.reason}</Descriptions.Item>
                ) : null}
              </Descriptions>
            ) : check.ok ? (
              <Typography.Text type="secondary">本次没有直连对照结果。</Typography.Text>
            ) : null}
          </Space>
        ) : (
          <Typography.Text type="secondary">尚未检测</Typography.Text>
        )}
      </Card>
    </div>
  )
}
