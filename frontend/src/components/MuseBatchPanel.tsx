import { useEffect, useMemo, useState } from 'react'
import { Alert, Button, Card, Input, InputNumber, Progress, Space, Switch, Table, Tag, Typography, message } from 'antd'
import { apiFetch } from '@/lib/utils'

type FieldMeta = {
  key: string
  group: string
  label: string
  type: 'int' | 'bool' | 'str' | 'enum'
  min?: number
  max?: number
  options?: string[]
  help?: string
  default: unknown
}

type BatchSummary = {
  id: number
  state: string
  params: Record<string, unknown>
  submitted: number
  completed: number
  success: number
  gated: number
  failed: number
  remaining: number
  last_error?: string
  csv_path?: string
  stage_stats?: {
    linked_tasks: number; observed_tasks: number; unobserved_tasks: number
    created: number; rejected: number; registration_unknown: number; age_required: number
    manual_required: number; usability_available: number; usability_observed: number; coverage: string
  }
}

const GROUP_ORDER = ['批次', '设备', '节奏', '策略', '网络', '引擎', '资料', '激活']

export default function MuseBatchPanel() {
  const [schema, setSchema] = useState<FieldMeta[]>([])
  const [presets, setPresets] = useState<{ key: string; label: string; values: Record<string, unknown> }[]>([])
  const [values, setValues] = useState<Record<string, unknown>>({})
  const [batches, setBatches] = useState<BatchSummary[]>([])
  const [activeId, setActiveId] = useState<number | null>(null)
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    apiFetch('/muse/batches/schema')
      .then((data: any) => {
        setSchema(data.schema as FieldMeta[])
        setPresets((data.presets || []) as any)
        setValues(data.defaults as Record<string, unknown>)
      })
      .catch(() => message.error('参数清单加载失败'))
  }, [])

  const applyPreset = (presetValues: Record<string, unknown>) => {
    setValues((prev) => ({ ...prev, ...presetValues }))
    message.success('已套用预设参数（仍可单独修改）')
  }

  const refreshBatches = () => {
    apiFetch('/muse/batches?limit=10')
      .then((data: any) => {
        const items = (data.items || []) as BatchSummary[]
        setBatches(items)
        setActiveId((prev) => prev ?? (items[0]?.id ?? null))
      })
      .catch(() => undefined)
  }

  useEffect(() => {
    refreshBatches()
    const timer = setInterval(refreshBatches, 8000)
    return () => clearInterval(timer)
  }, [])

  const grouped = useMemo(() => {
    const map = new Map<string, FieldMeta[]>()
    schema.forEach((field) => {
      const list = map.get(field.group) || []
      list.push(field)
      map.set(field.group, list)
    })
    return GROUP_ORDER.filter((group) => map.has(group))
      .map((group) => ({ group, fields: map.get(group)! }))
  }, [schema])

  const setValue = (key: string, value: unknown) =>
    setValues((prev) => ({ ...prev, [key]: value }))

  const submit = async () => {
    setLoading(true)
    try {
      const created: any = await apiFetch('/muse/batches', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ params: values, autostart: true }),
      })
      message.success(`批次 #${created.id} 已启动`)
      setActiveId(created.id)
      refreshBatches()
    } catch (err: any) {
      message.error(err?.message || '批次创建失败')
    } finally {
      setLoading(false)
    }
  }

  const stop = async (id: number) => {
    await apiFetch(`/muse/batches/${id}/stop`, { method: 'POST' }).catch(() => undefined)
    message.info(`已请求停止批次 #${id}`)
    refreshBatches()
  }

  const active = batches.find((batch) => batch.id === activeId)
  const target = Number(active?.params?.count ?? 0)
  const percent = target ? Math.min(100, Math.round((active!.success / target) * 100)) : 0

  const columns = [
    { title: '批次', dataIndex: 'id', width: 70 },
    {
      title: '状态', dataIndex: 'state', width: 90,
      render: (value: string) => (
        <Tag color={value === 'running' ? 'blue' : value === 'finished' ? 'green' : 'orange'}>{value}</Tag>
      ),
    },
    {
      title: '交付/目标', width: 100,
      render: (_: unknown, row: BatchSummary) => `${row.success}/${row.params?.count ?? '-'}`,
    },
    { title: '待处理', dataIndex: 'gated', width: 90 },
    { title: '失败', dataIndex: 'failed', width: 70 },
    {
      title: '间隔(秒)', width: 90,
      render: (_: unknown, row: BatchSummary) => String(row.params?.interval_seconds ?? '-'),
    },
    {
      title: '操作', width: 150,
      render: (_: unknown, row: BatchSummary) => (
        <Space>
          <Button size="small" onClick={() => setActiveId(row.id)}>查看</Button>
          <Button size="small" danger disabled={row.state !== 'running'} onClick={() => stop(row.id)}>停止</Button>
          <a href={`/api/muse/batches/${row.id}/csv`} target="_blank" rel="noreferrer">CSV</a>
        </Space>
      ),
    },
  ]

  return (
    <Card title="批量自动注册（参数全可自定义）" style={{ marginBottom: 16 }}>
      <Alert type="info" showIcon style={{ marginBottom: 12 }}
        message="先选运行预设，再按需改单项"
        description="此面板独立创建批次，下方单次注册配置不会带入批次。各预设间隔下限均为 60 秒，属于产品设置。目标为 VM/准入交付数，不是发起次数上限，也不代表聊天可用。" />

      {presets.length > 0 && (
        <Space wrap style={{ marginBottom: 12 }}>
          {presets.map((preset) => (
            <Button key={preset.key} onClick={() => applyPreset(preset.values)}>
              {preset.label}
            </Button>
          ))}
        </Space>
      )}

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 440px), 1fr))', gap: '20px 24px', marginBottom: 16 }}>
      {grouped.map(({ group, fields }) => (
        <div key={group} style={{ minWidth: 0 }}>
          <Typography.Text strong>{group}</Typography.Text>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 210px), 1fr))', gap: '8px 12px', marginTop: 6 }}>
            {fields.map((field) => (
              <div key={field.key} style={{ minWidth: 0 }}>
                <div style={{ marginBottom: 4 }}>
                  <Typography.Text>{field.label}</Typography.Text>
                  {field.help && (
                    <Typography.Text type="secondary" style={{ marginLeft: 6, fontSize: 12 }}>
                      {field.help}
                    </Typography.Text>
                  )}
                </div>
                {field.type === 'bool' && (
                  <Switch checked={Boolean(values[field.key])} onChange={(value) => setValue(field.key, value)} />
                )}
                {field.type === 'int' && (
                  <InputNumber style={{ width: '100%' }} min={field.min} max={field.max}
                    disabled={field.min !== undefined && field.min === field.max}
                    value={values[field.key] as number}
                    onChange={(value) => setValue(field.key, value)} />
                )}
                {(field.type === 'str' || field.type === 'enum') && (
                  <Input value={(values[field.key] as string) || ''}
                    placeholder={(field.options || []).join(' / ')}
                    onChange={(event) => setValue(field.key, event.target.value)} />
                )}
              </div>
            ))}
          </div>
        </div>
      ))}
      </div>

      <Space wrap style={{ marginBottom: 12 }}>
        <Button type="primary" loading={loading} onClick={submit}>创建并启动批次</Button>
        <Button onClick={refreshBatches}>刷新</Button>
      </Space>

      {active && (
        <Card type="inner" title={`批次 #${active.id} 进度`} style={{ marginBottom: 12 }}>
          <Progress percent={percent} status={active.state === 'running' ? 'active' : 'normal'} />
          <Space wrap split={<span>·</span>}>
            <span>状态：{active.state}</span>
            <span>交付 {active.success}/{target}</span>
            <span>已提交 {active.submitted}</span>
            <span>待处理 {active.gated}</span>
            <span>失败 {active.failed}</span>
            <span>剩余 {active.remaining}</span>
          </Space>
          {active.stage_stats && (
            <div style={{ marginTop: 8 }}>
              <Space wrap split={<span>·</span>}>
                <span>已开户 {active.stage_stats.created}</span>
                <span>开户被拒 {active.stage_stats.rejected}</span>
                <span>开户结果未知 {active.stage_stats.registration_unknown}</span>
                <span>需年龄核验 {active.stage_stats.age_required}</span>
                <span>待人工 {active.stage_stats.manual_required}</span>
                <span>有使用证据 {active.stage_stats.usability_available}/{active.stage_stats.usability_observed}</span>
              </Space>
              <div><Typography.Text type="secondary">
                阶段可重叠；按已保存记录统计，非本次实时查询。关联 {active.stage_stats.linked_tasks} 个任务，
                已读取 {active.stage_stats.observed_tasks} 个，未覆盖 {active.stage_stats.unobserved_tasks} 个。
                {active.stage_stats.coverage === 'unlinked' && '旧批次无明确关联，阶段统计未确认。'}
              </Typography.Text></div>
            </div>
          )}
          {active.last_error && (
            <Alert style={{ marginTop: 8 }} type="warning" showIcon message={active.last_error} />
          )}
          <div style={{ marginTop: 8 }}>
            <a href={`/api/muse/batches/${active.id}/csv`} target="_blank" rel="noreferrer">下载明细 CSV</a>
          </div>
        </Card>
      )}

      <Table size="small" rowKey="id" columns={columns as any} dataSource={batches} pagination={false} scroll={{ x: 760 }} />
    </Card>
  )
}
