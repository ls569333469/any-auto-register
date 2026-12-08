import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Alert, Button, Card, Checkbox, Col, Descriptions, Drawer, Form, Input, Modal, Row, Select, Space, Statistic, Table, Tabs, Tag, Tooltip, Typography, message } from 'antd'
import { PlusOutlined, ReloadOutlined, DownloadOutlined } from '@ant-design/icons'
import { apiFetch } from '@/lib/utils'
import { formatMuseTimestamp } from '@/lib/museTime'
import { museBirthdateSummary, museLabel, museRegisterRequest, parseMuseExtra, type MuseProfile, type MuseResult, type MuseTaskMetadata, type MuseProtocolStatus } from '@/lib/muse'
import { MuseBirthdatePreview, MuseTransportField, MuseCapabilitySummary } from '@/components/MuseProtocolFields'
import { MuseResultPanel } from '@/components/MuseResultPanel'
import { MuseNodeControlPanel } from '@/components/MuseNodeControlPanel'
import { TaskLogPanel } from '@/components/TaskLogPanel'

interface AccountRow { id: number; email: string; created_at: string; extra_json: string; platform: string }
interface TaskRow { id: string; platform: string; status: string; created_at: number; meta?: MuseTaskMetadata }
interface Stats { total: number; recoverable?: number; muse_dimensions?: Record<string, Record<string, number>> }
  const initialProfile = { mailbox_mode: 'auto' as const, muse_accept_terms: false, muse_transport: 'tigon' as const }
const textCopy = (value?: string) => value ? <Typography.Text copyable style={{ fontFamily: 'monospace', fontSize: 11, overflowWrap: 'anywhere' }}>{value}</Typography.Text> : <Typography.Text type="secondary">未记录</Typography.Text>
const resultOf = (row: AccountRow) => parseMuseExtra(row.extra_json).muse_result
const STATE_COLORS: Record<string, string> = {
  FULLY_ACTIVATED: 'success',
  VM_PROVISIONING: 'cyan',
  CONFIDENTIAL_VM_SETUP: 'cyan',
  ALREADY_WAITLISTED: 'orange',
  LIMITED_WAITLIST: 'orange',
  REQUEST_WAITLIST: 'warning',
  AGE_VERIFICATION: 'warning',
  DISCLOSURE_ToS: 'warning',
  WEARABLES_LINKING: 'warning',
  NAME_REQUIRED: 'warning',
  BLOCKED: 'error',
  NO_ACCESS: 'error',
  GEO_BLOCKED: 'error',
}
function statusTags(result?: MuseResult) {
  if (!result) return <Tag>未记录</Tag>
  const label = result.access?.activation_label
  const state = result.access?.activation_state
  return <Space size={4} wrap>
    <Tag color={result.registration === 'created' ? 'success' : result.registration === 'rejected' ? 'error' : 'warning'}>{museLabel(result.registration)}</Tag>
    {label
      ? <Tooltip title={[result.access?.pending_reason, result.access?.checked_at ? `检查时间 ${String(result.access.checked_at).replace('T', ' ').slice(0, 19)} UTC` : ''].filter(Boolean).join(' ｜ ')}>
        <Tag color={STATE_COLORS[state || ''] || 'default'}>{label}</Tag>
      </Tooltip>
      : <>{result.access?.waitlist === 'joined' && <Tag color="processing">候补中</Tag>}
        {result.access?.age_verification === 'required' && <Tag color="warning">需要年龄核验</Tag>}
        {result.access?.age_verification === 'not_required' && <Tag>当前无需额外核验</Tag>}</>}
  </Space>
}

export default function MuseAccounts() {
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const view = params.get('view') === 'tasks' ? 'tasks' : 'accounts'
  const [form] = Form.useForm<MuseProfile>()
  const mode = Form.useWatch('mailbox_mode', form)
  const [accounts, setAccounts] = useState<AccountRow[]>([])
  const [tasks, setTasks] = useState<TaskRow[]>([])
  const [recovery, setRecovery] = useState<MuseResult[]>([])
  const [stats, setStats] = useState<Stats>({ total: 0 })
  const [protocol, setProtocol] = useState<MuseProtocolStatus | null>(null)
  const [query, setQuery] = useState('')
  const [stateFilter, setStateFilter] = useState('')
  const [taskFilter, setTaskFilter] = useState('')
  const [list, setList] = useState('saved')
  const [page, setPage] = useState(1)
  const [createdOrder, setCreatedOrder] = useState<'ascend' | 'descend'>('descend')
  const [total, setTotal] = useState(0)
  const [selected, setSelected] = useState<React.Key[]>([])
  const [refreshing, setRefreshing] = useState(false)
  const [refreshProgress, setRefreshProgress] = useState('')
  const [refreshErrors, setRefreshErrors] = useState<string[]>([])
  const refreshLock = useRef(false)
  const stopRefresh = useRef(false)
  const [loading, setLoading] = useState(false)
  const [registerOpen, setRegisterOpen] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [taskId, setTaskId] = useState<string | null>(null)
  const [detail, setDetail] = useState<MuseResult | null>(null)
  const [detailProvider, setDetailProvider] = useState('')
  const [detailAccountId, setDetailAccountId] = useState<number | null>(null)
  const [repairPreview, setRepairPreview] = useState<{ accountId: number; email: string; result: { before?: string; after?: string; planned_actions?: string[]; preflight?: { ok?: boolean; error?: string }; error?: string; outcome?: string; ok?: boolean; steps?: { ok?: boolean; error?: string }[] } } | null>(null)
  const [repairWorking, setRepairWorking] = useState(false)
  const [error, setError] = useState('')
  const generation = useRef(0)
  const mounted = useRef(true)
  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false; generation.current++; stopRefresh.current = true }
  }, [])
  const load = useCallback(async () => {
    const version = ++generation.current
    setLoading(true)
    try {
      const search = new URLSearchParams({ platform: 'muse', query, muse_state: stateFilter })
      const [rows, nextStats, attempts, nextTasks, capabilities] = await Promise.all([
        apiFetch(`/accounts?${search}&page=${page}&page_size=20&sort_by=created_at&sort_order=${createdOrder === 'ascend' ? 'asc' : 'desc'}`), apiFetch(`/accounts/stats?${search}`),
        apiFetch(`/muse/attempts?recoverable=true&query=${encodeURIComponent(query)}`),
        apiFetch('/tasks?platform=muse'), apiFetch('/muse/status'),
      ])
      if (!mounted.current || version !== generation.current) return
      setAccounts(rows.items.filter((row: AccountRow) => row.platform === 'muse'))
      setTotal(rows.total); setStats(nextStats); setRecovery(attempts.items)
      setTasks(nextTasks.filter((task: TaskRow) => task.platform === 'muse')); setProtocol(capabilities); setError('')
    } catch (e) {
      if (mounted.current && version === generation.current) setError(e instanceof Error ? e.message : '加载失败')
    } finally {
      if (mounted.current && version === generation.current) setLoading(false)
    }
  }, [page, query, stateFilter, createdOrder])
  useEffect(() => { const timer = setTimeout(() => void load(), 180); return () => clearTimeout(timer) }, [load])
  useEffect(() => { setPage(1); setSelected([]) }, [query, stateFilter, list])
  useEffect(() => {
    if (view !== 'tasks' || !tasks.some(t => ['pending', 'running'].includes(t.status))) return
    const timer = setInterval(() => void load(), 3000)
    return () => clearInterval(timer)
  }, [tasks, view, load])
  const recover = async (result: MuseResult) => {
    try {
      const response = await apiFetch(`/muse/attempts/${result.attempt_id}/recover`, { method: 'POST' })
      setDetail(previous => previous?.attempt_id === result.attempt_id ? response.result : previous)
      message.success('原账号已补存'); await load()
    } catch (e) { message.error(e instanceof Error ? e.message : '补存失败') }
  }
  const refreshSelected = async () => {
    if (refreshLock.current || !selected.length) return
    const ids = [...new Set(selected.map(Number))]
    if (ids.length > 200) { message.error('每次最多刷新 200 个账号'); return }
    refreshLock.current = true; stopRefresh.current = false
    setRefreshing(true); setRefreshErrors([])
    let completed = 0, updated = 0, failed = 0, skipped = 0
    let progressTimer: ReturnType<typeof setInterval> | undefined
    try {
      for (const id of ids) {
        if (stopRefresh.current || !mounted.current) break
        const started = Date.now()
        const updateProgress = () => {
          if (mounted.current) setRefreshProgress(`${stopRefresh.current ? '正在停止：当前查询结束后停止后续查询；' : ''}正在查询 ${completed + 1}/${ids.length}：${accounts.find(row => row.id === id)?.email || `账号 #${id}`}，已等待 ${Math.floor((Date.now() - started) / 1000)} 秒；端点结果将在返回后显示`)
        }
        updateProgress()
        progressTimer = setInterval(updateProgress, 1000)
        try {
          const result = await apiFetch('/muse/accounts/refresh', { method: 'POST', body: JSON.stringify({ account_ids: [id] }) })
          updated += result.updated; failed += result.failed; skipped += result.skipped
          if (mounted.current) setRefreshErrors(previous => [...previous, ...result.details
            .filter((item: { outcome: string }) => item.outcome !== 'updated')
            .map((item: { account_id: number; error?: string; duration_ms?: number }) => `账号 #${item.account_id}：${item.error || '查询未完成'}${typeof item.duration_ms === 'number' ? `（耗时 ${(item.duration_ms / 1000).toFixed(1)} 秒）` : ''}`)])
        } catch (e) {
          failed++
          if (mounted.current) setRefreshErrors(previous => [...previous, `账号 #${id}：${e instanceof Error ? e.message : '查询失败'}`])
        }
        clearInterval(progressTimer); progressTimer = undefined
        completed++
        if (mounted.current) await load()
      }
    } finally {
      clearInterval(progressTimer)
      refreshLock.current = false
      if (mounted.current) {
        setRefreshing(false)
        setRefreshProgress(`${stopRefresh.current ? '已停止后续查询' : '刷新完成'}：已处理 ${completed}/${ids.length}，更新 ${updated}，失败 ${failed}，跳过 ${skipped}`)
      }
    }
  }
  const showAccount = async (row: AccountRow) => {
    try {
      const account = await apiFetch(`/accounts/${row.id}?platform=muse`)
      if (account.platform !== 'muse') throw new Error('账号不属于Muse')
      setDetail(resultOf(account) || { schema_version: 1, email: account.email, task_id: '', attempt_id: '', registration: 'unknown' })
      setDetailProvider(String(parseMuseExtra(account.extra_json).mail_provider || ''))
      setDetailAccountId(account.id)
    } catch (e) { message.error(e instanceof Error ? e.message : '读取失败') }
  }
  const previewRepair = async (row: AccountRow) => {
    if (repairWorking || refreshing) return
    setRepairWorking(true)
    try {
      const result = await apiFetch(`/muse/accounts/${row.id}/repair`, { method: 'POST', body: JSON.stringify({ dry_run: true }) })
      setRepairPreview({ accountId: row.id, email: row.email, result })
    } catch (e) { message.error(e instanceof Error ? e.message : '修复预演失败') }
    finally { setRepairWorking(false) }
  }
  const executeRepair = async () => {
    if (!repairPreview || repairWorking) return
    setRepairWorking(true)
    try {
      const result = await apiFetch(`/muse/accounts/${repairPreview.accountId}/repair`, { method: 'POST', body: JSON.stringify({
        dry_run: false, confirmed_account_id: repairPreview.accountId, actions: ['refresh_token'],
      }) })
      setRepairPreview(previous => previous ? { ...previous, result } : previous)
      await load()
    } catch (e) { message.error(e instanceof Error ? e.message : '凭据修复失败，请先核对执行记录，勿重复提交') }
    finally { setRepairWorking(false) }
  }
  const exportRecords = async () => {
    try {
      const output = await apiFetch('/accounts/export-text', { method: 'POST', body: JSON.stringify({
        platform: 'muse', format: 'muse_result_json', account_ids: selected,
        query, muse_state: stateFilter,
      }) })
      const url = URL.createObjectURL(new Blob([output.content], { type: 'application/json' }))
      const a = document.createElement('a'); a.href = url; a.download = output.filename; a.click()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (e) { message.error(e instanceof Error ? e.message : '导出失败') }
  }
  const exportTasks = () => {
    const content = filteredTasks.map(task => ({ task_id: task.id, platform: 'muse', execution: task.status,
      created_at: task.created_at, attempts: task.meta?.muse_attempts || [] }))
    const url = URL.createObjectURL(new Blob([JSON.stringify(content, null, 2)], { type: 'application/json' }))
    const a = document.createElement('a'); a.href = url; a.download = 'muse-task-results.json'; a.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }
  const register = async () => {
    let values: MuseProfile
    try { values = await form.validateFields() } catch { return }
    setSubmitting(true)
    try {
      const response = await apiFetch('/tasks/register', { method: 'POST', body: JSON.stringify(museRegisterRequest(values)) })
      setRegisterOpen(false); setTaskId(response.task_id); await load()
    } catch (e) { message.error(e instanceof Error ? e.message : '任务创建失败') }
    finally { setSubmitting(false) }
  }
  const switchView = (key: string) => { setParams(key === 'tasks' ? { view: 'tasks' } : {}); setSelected([]); setQuery(''); setStateFilter(''); setPage(1) }
  const ready = protocol?.app_protocol_enabled && protocol?.result_schema_version === 2
  // 序号贯穿分页：账号列表一页 20 条，跨页后序号仍连续。
  const seqColumn = (pageNo: number, pageSize: number) => ({
    title: '序号', width: 64, align: 'center' as const,
    render: (_: unknown, __: unknown, index: number) => (pageNo - 1) * pageSize + index + 1,
  })
  const accountColumns = [
    seqColumn(page, 20),
    { title: '邮箱', dataIndex: 'email', width: 235, render: (value: string) => textCopy(value) },
    { title: '设备与流程标识', width: 370, render: (_: unknown, row: AccountRow) => <Space direction="vertical" size={0}>
      <span><Typography.Text type="secondary">device_id　</Typography.Text>{textCopy(resultOf(row)?.device_id)}</span>
      <span><Typography.Text type="secondary">waterfall　</Typography.Text>{textCopy(resultOf(row)?.waterfall_id)}</span>
    </Space> },
    { title: '邮箱服务', width: 140, render: (_: unknown, row: AccountRow) => { const provider = parseMuseExtra(row.extra_json).mail_provider; return provider === 'microsoft_reader' ? 'Microsoft Reader' : String(provider || '未记录') } },
    { title: '账号状态', width: 220, render: (_: unknown, row: AccountRow) => statusTags(resultOf(row)) },
    { title: '注册出口', width: 150, render: (_: unknown, row: AccountRow) => <Space direction="vertical" size={0}>
      <span>{resultOf(row)?.registration_exit?.country || '未记录'}</span>{textCopy(resultOf(row)?.registration_exit?.ip)}</Space> },
    { title: '创建时间（UTC+8）', dataIndex: 'created_at', width: 210, sorter: true, sortOrder: createdOrder,
      render: (time: string) => formatMuseTimestamp(time) },
    { title: '操作', width: 165, render: (_: unknown, row: AccountRow) => <Space><Button type="link" onClick={() => void showAccount(row)}>详情</Button>
      <Button type="link" disabled={repairWorking || refreshing} onClick={() => void previewRepair(row)}>修复预演</Button></Space> },
  ]
  const filteredTasks = tasks.filter(task => {
    const result = task.meta?.muse_attempts?.[0]
    return (!query || `${task.id} ${result?.email || ''}`.toLowerCase().includes(query.toLowerCase())) && (!taskFilter || result?.registration === taskFilter)
  })
  return <div>
    <Space style={{ width: '100%', justifyContent: 'space-between', marginBottom: 24 }} wrap>
      <div><Typography.Title level={3} style={{ margin: 0 }}>Muse {view === 'tasks' ? '注册任务' : '账号管理'}</Typography.Title>
        <Typography.Text type="secondary">{view === 'tasks' ? '查看执行过程、开户结果和保存状态' : '管理账号、注册记录与准入状态'}</Typography.Text></div>
      <Space><Button icon={<ReloadOutlined />} onClick={() => void load()}>刷新</Button>
        <Button loading={refreshing} disabled={!selected.length || view !== 'accounts' || list !== 'saved'} onClick={() => void refreshSelected()}>刷新真实状态{selected.length ? `（${selected.length}）` : ''}</Button>
        {refreshing && <Button onClick={() => { stopRefresh.current = true; setRefreshProgress('正在停止：当前账号查询结束后停止后续查询') }}>停止后续查询</Button>}
        {view === 'accounts' && list === 'saved' && <Button icon={<DownloadOutlined />} onClick={() => void exportRecords()}>导出</Button>}
        {view === 'tasks' && <Button icon={<DownloadOutlined />} onClick={exportTasks}>导出任务记录</Button>}
        <Button type="primary" icon={<PlusOutlined />} disabled={!ready} onClick={() => { form.resetFields(); setRegisterOpen(true) }}>注册账号</Button>
        <Button onClick={() => navigate('/register?platform=muse')}>批量自动注册</Button></Space>
    </Space>
    {error && <Alert type="error" showIcon message={error} style={{ marginBottom: 16 }} />}
    {refreshProgress && <Alert type={refreshing ? 'info' : refreshErrors.length ? 'warning' : 'success'} showIcon message={refreshProgress}
      description={refreshErrors.length ? <div style={{ maxHeight: 180, overflow: 'auto' }}>{refreshErrors.map((item, index) => <div key={index}>{item}</div>)}</div> : undefined} style={{ marginBottom: 16 }} />}
    {protocol && !ready && <Alert type="warning" showIcon message="Muse App协议当前不可用，请核对后端版本与功能开关" style={{ marginBottom: 16 }} />}
    <MuseCapabilitySummary status={protocol} />
    <Tabs activeKey={view} onChange={switchView} items={[{ key: 'accounts', label: '账号管理' }, { key: 'tasks', label: '注册任务' }]} />
    {view === 'accounts' ? <>
      <Row gutter={[16, 16]} style={{ marginBottom: 24 }}>
        {[['已保存账号', stats.total], ['候补中', stats.muse_dimensions?.waitlist?.joined || 0],
          ['需要年龄核验', stats.muse_dimensions?.age_verification?.required || 0], ['待补存账号', stats.recoverable || 0]].map(([label, value]) =>
          <Col xs={12} lg={6} key={label}><Card><Statistic title={label} value={value} /></Card></Col>)}
      </Row>
      <Card>
        <Tabs activeKey={list} onChange={setList} items={[{ key: 'saved', label: '账号列表' }, { key: 'recovery', label: `待补存 (${stats.recoverable || 0})` }]} />
        <Space wrap style={{ marginBottom: 18 }}><Input.Search aria-label="搜索Muse账号" placeholder="邮箱、设备ID或流程ID" value={query} onChange={e => setQuery(e.target.value)} style={{ width: 290 }} allowClear />
          {list === 'saved' && <Select aria-label="Muse账号状态" value={stateFilter} onChange={setStateFilter} style={{ width: 170 }} options={[{ value: '', label: '全部状态' }, { value: 'age', label: '需要年龄核验' }, { value: 'waitlist', label: '候补中' }]} />}
          {!!selected.length && <Typography.Text type="secondary">已选择 {selected.length} 个账号</Typography.Text>}</Space>
        {list === 'saved' ? <Table rowKey="id" loading={loading} dataSource={accounts} columns={accountColumns} scroll={{ x: 1210 }} sortDirections={['descend', 'ascend']}
          onChange={(_, __, sorter, extra) => {
            if (extra.action !== 'sort') return
            const order = Array.isArray(sorter) ? sorter[0]?.order : sorter.order
            setCreatedOrder(order === 'ascend' ? 'ascend' : 'descend'); setPage(1)
          }}
          rowSelection={{ selectedRowKeys: selected, onChange: setSelected, preserveSelectedRowKeys: true, getCheckboxProps: () => ({ disabled: refreshing }) }} pagination={{ current: page, total, pageSize: 20, showSizeChanger: false, onChange: setPage }} /> :
          <Table rowKey="attempt_id" loading={loading} dataSource={recovery} scroll={{ x: 960 }} columns={[
            { title: '序号', width: 64, align: 'center' as const,
              render: (_: unknown, __: unknown, index: number) => index + 1 },
            { title: '邮箱', dataIndex: 'email' }, { title: '设备ID', dataIndex: 'device_id', render: textCopy },
            { title: '流程ID', dataIndex: 'waterfall_id', render: textCopy }, { title: '开户结果', render: () => <Tag color="success">已开户 · 待补存</Tag> },
            { title: '时间', width: 170, render: (_: unknown, r: MuseResult) =>
              formatMuseTimestamp(r.created_at) },
            { title: '操作', render: (_: unknown, r: MuseResult) => <Space><Button type="link" onClick={() => { setDetailAccountId(null); setDetailProvider(''); setDetail(r) }}>详情</Button><Button type="link" onClick={() => void recover(r)}>补存</Button></Space> },
          ]} />}
      </Card>
    </> : <Card><Space wrap style={{ marginBottom: 18 }}>
      <Input.Search aria-label="搜索Muse任务" placeholder="搜索邮箱或任务ID" value={query} onChange={e => setQuery(e.target.value)} allowClear />
      <Select value={taskFilter} onChange={setTaskFilter} style={{ width: 160 }} options={[{ value: '', label: '全部结果' }, { value: 'created', label: '已开户' }, { value: 'rejected', label: '开户被拒绝' }, { value: 'unknown', label: '结果未知' }]} />
    </Space><Table rowKey="id" loading={loading} dataSource={filteredTasks} scroll={{ x: 1080 }} columns={[
      { title: '序号', width: 64, align: 'center' as const,
        render: (_: unknown, __: unknown, index: number) => index + 1 },
      { title: '任务 / 邮箱', render: (_: unknown, t: TaskRow) => <Space direction="vertical" size={0}>{textCopy(t.meta?.muse_attempts?.[0]?.email)}{textCopy(t.id)}</Space> },
      { title: '时间', width: 170, render: (_: unknown, t: TaskRow) =>
        formatMuseTimestamp(t.created_at, 'epochSeconds') },
      { title: '执行状态', render: (_: unknown, t: TaskRow) => museLabel(t.meta?.muse_attempts?.[0]?.execution || ({ done: 'completed', pending: 'queued' }[t.status] || t.status)) },
      { title: '开户结果', render: (_: unknown, t: TaskRow) => statusTags(t.meta?.muse_attempts?.[0]) },
      { title: '本地保存', render: (_: unknown, t: TaskRow) => museLabel(t.meta?.muse_attempts?.[0]?.persistence) },
      { title: '提交结果', render: (_: unknown, t: TaskRow) => t.meta?.muse_attempts?.[0]?.http_status || t.meta?.muse_attempts?.[0]?.result_code || '未记录' },
      { title: '操作', render: (_: unknown, t: TaskRow) => <Button type="link" onClick={() => setTaskId(t.id)}>查看记录</Button> },
    ]} /></Card>}
    <Space style={{ marginTop: 18 }}><Button type="link" onClick={() => navigate('/settings')}>公共邮箱服务</Button><Button type="link" onClick={() => navigate('/proxies')}>公共代理服务</Button></Space>
    <Modal title="账号凭据修复" open={!!repairPreview} onCancel={() => { if (!repairWorking) setRepairPreview(null) }}
      footer={<Space><Button disabled={repairWorking} onClick={() => setRepairPreview(null)}>关闭</Button>
        <Button type="primary" loading={repairWorking} disabled={!repairPreview?.result.planned_actions?.includes('refresh_token') || !repairPreview.result.preflight?.ok}
          onClick={() => void executeRepair()}>确认刷新本账号凭据</Button></Space>}>
      {repairPreview && <Space direction="vertical" style={{ width: '100%' }}>
        <Typography.Text>{repairPreview.email}（账号 #{repairPreview.accountId}）</Typography.Text>
        <Typography.Text>当前状态：{museLabel(repairPreview.result.after || repairPreview.result.before || 'unknown')}</Typography.Text>
        <Alert showIcon type={repairPreview.result.planned_actions ? 'info' : repairPreview.result.ok ? 'success' : 'warning'}
          message={repairPreview.result.planned_actions?.includes('refresh_token') ? '预演：使用已有 refresh_token 刷新凭据，不发送验证码。' : repairPreview.result.steps?.length ? '执行已结束，已重新查询账号状态。' : '当前没有可执行的凭据刷新动作。'}
          description={repairPreview.result.error || repairPreview.result.preflight?.error || repairPreview.result.steps?.find(step => step.error)?.error || '凭据刷新不代表年龄核验、准入或激活完成。'} />
      </Space>}
    </Modal>
    <Modal title="注册 Muse 账号" open={registerOpen} onCancel={() => setRegisterOpen(false)} onOk={() => void register()} confirmLoading={submitting} okText="创建注册任务" width={660} destroyOnHidden>
      <Form form={form} layout="vertical" initialValues={initialProfile} preserve={false}>
        <Form.Item label="注册方式"><Input value="Muse App 协议" readOnly /></Form.Item>
        <Row gutter={16}><Col span={12}><Form.Item name="muse_first_name" label="名" rules={[{ required: true, whitespace: true }]}><Input /></Form.Item></Col>
          <Col span={12}><Form.Item name="muse_last_name" label="姓" rules={[{ required: true, whitespace: true }]}><Input /></Form.Item></Col></Row>
        <Row gutter={16}><Col span={12}><Form.Item name="muse_birthdate" label="出生日期" rules={[{ required: true }, { validator: (_, value) => !value || museBirthdateSummary(value) ? Promise.resolve() : Promise.reject(new Error('请填写早于今天的有效出生日期')) }]}><Input type="date" /></Form.Item></Col>
          <Col span={12}><Form.Item name="mailbox_mode" label="邮箱方式"><Select options={[{ value: 'auto', label: '全局邮箱 · 自动获取及收码' }, { value: 'fixed', label: '指定邮箱 · 自动收码' }, { value: 'manual', label: '指定邮箱 · 手动输入验证码' }]} /></Form.Item></Col></Row>
        {mode !== 'auto' && <Form.Item name="email" label="邮箱地址" rules={[{ required: true }, { type: 'email' }]}><Input /></Form.Item>}
        <MuseBirthdatePreview />
        <MuseTransportField />
        <Descriptions column={1} size="small" bordered items={[{ key: 'mail', label: '邮箱服务', children: '跟随公共邮箱配置' }, { key: 'proxy', label: '代理服务', children: '跟随公共代理配置' }, { key: 'region', label: '注册地区', children: '依据本轮实际出口自动确定' }]} />
        <Row gutter={16} style={{ marginTop: 18 }}>{[['注册数量', 1], ['并发数', 1], ['自动重试', 0]].map(([label, value]) => <Col span={8} key={label}><Form.Item label={label}><Input value={value} readOnly /></Form.Item></Col>)}</Row>
        <Form.Item name="muse_accept_terms" valuePropName="checked" rules={[{ validator: (_, value) => value === true ? Promise.resolve() : Promise.reject(new Error('请确认资料和创建账户授权')) }]}>
          <Checkbox>我确认以上资料并同意创建Muse账号；如需接受当前条款，将显示具体版本供我确认。</Checkbox>
        </Form.Item>
      </Form>
    </Modal>
    <Drawer title="Muse 账号详情" open={!!detail} onClose={() => { setDetail(null); setDetailAccountId(null) }} width={600}>
      <Descriptions column={1} size="small" items={[{ key: 'mail_provider', label: '邮箱服务', children: detailProvider === 'microsoft_reader' ? 'Microsoft Reader' : detailProvider || '未记录' }]} />
      <MuseResultPanel result={detail || undefined} />
      {detail && detailAccountId !== null && <MuseNodeControlPanel key={detailAccountId} accountId={detailAccountId} />}
      {detail?.recoverable && <Button style={{ marginTop: 16 }} onClick={() => void recover(detail)}>补存原账号</Button>}
    </Drawer>
    <Modal title="Muse 注册任务" open={!!taskId} onCancel={() => { setTaskId(null); void load() }} footer={null} width={760} destroyOnHidden>
      {taskId && <TaskLogPanel key={taskId} taskId={taskId} kind="register" onDone={() => void load()} />}
    </Modal>
  </div>
}
