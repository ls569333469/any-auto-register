import { useEffect, useRef, useState } from 'react'
import { Alert, App, Button, Card, Form, Input, InputNumber, Select, Space, Switch, Typography } from 'antd'
import type { FormInstance } from 'antd'
import { apiFetch } from '@/lib/utils'

export function readerSignature(values: Record<string, unknown>) {
  return JSON.stringify(['microsoft_reader_base_url', 'microsoft_reader_folders', 'microsoft_reader_poll_interval_seconds']
    .map(k => String(values[k] ?? '')))
}

export default function MicrosoftReaderPanel({ form }: { form: FormInstance }) {
  const { message } = App.useApp()
  const values = Form.useWatch([], { form, preserve: true }) || {}
  const [candidates, setCandidates] = useState<{ id: number; email: string }[]>([])
  const [selected, setSelected] = useState<number>()
  const [loading, setLoading] = useState(false)
  const probeGeneration = useRef(0)
  const [result, setResult] = useState<{ ok: boolean; error_code?: string; checked_at: string; folders: {folder: string; ok: boolean; message_count?: number}[] }>()
  const signature = readerSignature(values)
  const dirty = signature !== values.reader_saved_signature || !!values.microsoft_reader_api_key || !!values.microsoft_reader_api_key_clear
  useEffect(() => {
    probeGeneration.current += 1
    setResult(undefined)
    return () => { probeGeneration.current += 1 }
  }, [signature, selected, values.microsoft_reader_config_revision, values.microsoft_reader_api_key, values.microsoft_reader_api_key_clear])
  const loadCandidates = async () => {
    try {
      const data = await apiFetch('/mail-imports/microsoft-reader/candidates') as {items: typeof candidates}
      setCandidates(data.items)
    } catch (error) { message.error(error instanceof Error ? error.message : '读取测试邮箱失败') }
  }
  const probe = async () => {
    const generation = ++probeGeneration.current
    setLoading(true)
    setResult(undefined)
    try {
      const response = await apiFetch('/mail-imports/microsoft-reader/probe', {method: 'POST', body: JSON.stringify({
        pool_account_id: selected, expected_config_revision: values.microsoft_reader_config_revision,
      })}) as NonNullable<typeof result>
      if (generation === probeGeneration.current) setResult(response)
    } catch (error) {
      if (generation === probeGeneration.current) message.error(error instanceof Error ? error.message : '连接测试失败')
    }
    finally { setLoading(false) }
  }
  let folders: string[] = []
  try { folders = JSON.parse(values.microsoft_reader_folders || '[]') } catch { /* invalid stored value remains visible */ }
  return <Card title="Microsoft Reader（第三方收件工具）" style={{marginBottom: 16}}>
    <Alert type="info" showIcon message="读取已导入的 Outlook/Hotmail 邮箱，不会创建新邮箱。邮箱 OAuth 凭据会发送给所配置的 Reader 服务。" style={{marginBottom: 16}} />
    <Form.Item name="microsoft_reader_base_url" label="API 地址"><Input placeholder="https://microsoft-reader.duckdns.org/v1" /></Form.Item>
    <Form.Item name="microsoft_reader_api_key" label={`API Key（${values.microsoft_reader_api_key_configured ? '已配置' : '未配置'}）`}><Input.Password autoComplete="new-password" placeholder="输入新密钥以替换；留空保留" /></Form.Item>
    <Form.Item name="microsoft_reader_api_key_clear" label="清除已保存密钥" valuePropName="checked"><Switch /></Form.Item>
    <Form.Item label="收件文件夹"><Select mode="multiple" value={folders} onChange={v => form.setFieldValue('microsoft_reader_folders', JSON.stringify(v))} options={[{value: 'inbox', label: '收件箱'}, {value: 'junkemail', label: '垃圾邮件'}]} /></Form.Item>
    <Form.Item name="microsoft_reader_poll_interval_seconds" label="轮询间隔（秒）"><InputNumber min={3} max={60} /></Form.Item>
    <Space wrap>
      <Select aria-label="Reader 测试邮箱" placeholder="从已导入邮箱选择（点击加载）" value={selected} onChange={setSelected} onOpenChange={open => { if (open) void loadCandidates() }} style={{minWidth: 300}} options={candidates.map(c => ({value: c.id, label: c.email}))} notFoundContent="请先导入兼容邮箱，或刷新列表" />
      <Button onClick={probe} loading={loading} disabled={dirty || !selected || !values.microsoft_reader_api_key_configured}>测试收件连接</Button>
    </Space>
    <Typography.Paragraph type="secondary" style={{marginTop: 10}}>{dirty ? 'Reader 配置有未保存更改，请先点击保存配置。' : '先保存服务配置，再导入邮箱、选择测试邮箱。测试不消费库存。'}</Typography.Paragraph>
    {result && <Alert type={result.ok ? 'success' : 'error'} showIcon message={`${result.ok ? '测试通过' : '测试失败'} · ${result.checked_at}`} description={result.error_code || result.folders.map(f => `${f.folder}: ${f.ok ? `可读（${f.message_count} 封）` : '失败'}`).join('；')} />}
  </Card>
}
