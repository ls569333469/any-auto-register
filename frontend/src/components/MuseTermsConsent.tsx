import { useState } from 'react'
import { Alert, Button, Checkbox, Space, Typography } from 'antd'
import type { MusePending } from '@/lib/muse'

function readable(value: unknown): string[] {
  if (typeof value === 'string') return value.trim() ? [value] : []
  if (Array.isArray(value)) return value.flatMap(readable)
  if (!value || typeof value !== 'object') return []
  const record = value as Record<string, unknown>
  return ['title', 'text', 'subtitle', 'body', 'runs', 'clause', 'groups', 'sections', 'items']
    .flatMap(key => readable(record[key]))
}

export function MuseTermsConsent({ slot, sending, onSubmit }: {
  slot: MusePending; sending: boolean; onSubmit: (slot: MusePending, value: string) => void
}) {
  const terms = slot.terms
  const items = terms?.consent_items || []
  const [accepted, setAccepted] = useState<boolean[]>(() => items.map(() => false))
  const itemized = terms?.presentation === 'itemized_consent_screen'
  const screen = terms?.consent_screen
  const paragraphs = readable(terms?.clause).concat(readable(terms?.groups))
  const canAccept = itemized ? items.length > 0 && items.every((item, index) => !item.mandatory || accepted[index]) : paragraphs.length > 0
  const send = (action: 'accept' | 'decline') => {
    onSubmit(slot, itemized || action === 'decline' ? JSON.stringify({ action, version: slot.version,
      confirmation_id: slot.confirmation_id, digest: terms?.confirmation_digest,
      accepted_items: itemized ? accepted : [] }) : slot.version || '')
  }
  return <Space direction="vertical" style={{ width: '100%' }}>
    {screen?.title && <Typography.Text strong>{screen.title}</Typography.Text>}
    {screen?.subtitle && <Typography.Paragraph>{screen.subtitle}</Typography.Paragraph>}
    <div style={{ maxHeight: 360, overflow: 'auto', whiteSpace: 'pre-wrap' }}>
      {paragraphs.map((text, index) => <Typography.Paragraph key={index}>{text}</Typography.Paragraph>)}
      {itemized && items.map((item, index) => <div key={index} style={{ marginBottom: 16 }}>
        <Checkbox checked={accepted[index]} disabled={sending} onChange={event => {
          setAccepted(previous => previous.map((value, i) => i === index ? event.target.checked : value))
        }}>{item.title}（{item.mandatory ? '必选' : '可选'}）</Checkbox>
        {item.subtitle_runs.map((run, i) => <Typography.Paragraph key={i} style={{ marginLeft: 24 }}>{run.text}</Typography.Paragraph>)}
      </div>)}
    </div>
    {screen?.footer && <Typography.Paragraph>{screen.footer}</Typography.Paragraph>}
    {!itemized && !paragraphs.length && <Alert type="warning" message="未收到可阅读的条款内容，请停止并核对当前流程。" />}
    <Space>
      <Button type="primary" loading={sending} disabled={!canAccept} onClick={() => send('accept')}>
        {screen?.confirm_label || '接受上述版本并继续提交'}
      </Button>
      <Button disabled={sending} onClick={() => send('decline')}>{screen?.decline_label || '拒绝并停止'}</Button>
    </Space>
  </Space>
}
