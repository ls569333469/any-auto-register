import { useCallback, useEffect, useState } from 'react'
import { Button, Card, Space, Tag, Typography, message } from 'antd'
import { ReloadOutlined } from '@ant-design/icons'
import { getPlatformLabel } from '@/lib/platforms'
import { apiFetch } from '@/lib/utils'

const { Text, Paragraph } = Typography

interface PlatformCatalogItem {
  id?: string
  name?: string
  display_name: string
  version?: string
  status: string
  capabilities?: string[]
  effective_capabilities?: string[]
  diagnostic?: string
}

const STATUS_LABELS: Record<string, { color: string; text: string }> = {
  enabled: { color: 'success', text: '已启用' },
  disabled: { color: 'default', text: '已禁用' },
  placeholder: { color: 'warning', text: '占位' },
}

export default function PlatformPlaceholderPage({ platformId }: { platformId: string }) {
  const [platform, setPlatform] = useState<PlatformCatalogItem | null>(null)
  const [loading, setLoading] = useState(false)
  const title = getPlatformLabel(platformId)

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const items = (await apiFetch('/platforms')) as PlatformCatalogItem[]
      setPlatform((items || []).find((item) => (item.id || item.name) === platformId) || null)
    } catch (error) {
      const detail = error instanceof Error ? error.message : '加载平台状态失败'
      message.error(detail)
    } finally {
      setLoading(false)
    }
  }, [platformId])

  useEffect(() => {
    void load()
  }, [load])

  const status = platform?.status || ''
  const meta = STATUS_LABELS[status] || { color: 'default', text: status || '未知' }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div>
          <h1 style={{ fontSize: 24, fontWeight: 'bold', margin: 0 }}>{title}</h1>
          <p style={{ color: 'var(--text-muted)', marginTop: 4 }}>静态占位页，本轮不可提交任务</p>
        </div>
        <Button icon={<ReloadOutlined spin={loading} />} onClick={load} loading={loading}>
          刷新状态
        </Button>
      </div>

      <Card>
        <Space direction="vertical" size={8}>
          <Space>
            <Tag color={meta.color}>{meta.text}</Tag>
            {platform?.version ? <Text type="secondary">版本 {platform.version}</Text> : null}
          </Space>
          <Text type="secondary">
            有效能力：{(platform?.effective_capabilities || []).join('、') || '无'}
          </Text>
          {platform?.diagnostic ? (
            <Paragraph type="secondary" style={{ margin: 0 }}>
              {platform.diagnostic}
            </Paragraph>
          ) : (
            <Text type="secondary">该平台仅作占位展示，不能创建注册或模拟任务。</Text>
          )}
        </Space>
      </Card>
    </div>
  )
}
