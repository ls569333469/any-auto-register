import { useEffect, useState, type Key } from 'react'
import { Alert, Card, Table, Button, Input, Tag, Space, Popconfirm, message, Modal, Segmented } from 'antd'
import {
  PlusOutlined,
  DeleteOutlined,
  ReloadOutlined,
  CheckCircleOutlined,
  CloseCircleOutlined,
  SwapRightOutlined,
  SwapLeftOutlined,
} from '@ant-design/icons'
import { apiFetch } from '@/lib/utils'
import ShifterProxyPanel, { type ShifterSnapshot } from '@/components/ShifterProxyPanel'

type ProxyProvider = 'manual' | 'shifter'

const EMPTY_SHIFTER: ShifterSnapshot = {
  provider_type: '动态代理',
  api_token_configured: false,
  connection_configured: false,
  connection_redacted: '',
  usage: null,
  check: null,
}

export default function Proxies() {
  const [provider, setProvider] = useState<ProxyProvider>('manual')
  const [taskExit, setTaskExit] = useState<ProxyProvider>('manual')
  const [savingTaskExit, setSavingTaskExit] = useState(false)
  const [shifter, setShifter] = useState<ShifterSnapshot>(EMPTY_SHIFTER)
  const [proxies, setProxies] = useState<any[]>([])
  const [newProxy, setNewProxy] = useState('')
  const [region, setRegion] = useState('')
  const [checking, setChecking] = useState(false)
  const [loading, setLoading] = useState(false)
  const [selectedRowKeys, setSelectedRowKeys] = useState<Key[]>([])

  const load = async () => {
    setLoading(true)
    try {
      const data = await apiFetch('/proxies')
      setProxies(data)
    } finally {
      setLoading(false)
    }
  }

  const loadManagement = async () => {
    const data = await apiFetch('/proxies/management') as {
      provider?: string
      task_exit?: string
      shifter?: ShifterSnapshot
    }
    setProvider(data.provider === 'shifter' ? 'shifter' : 'manual')
    setTaskExit(data.task_exit === 'shifter' ? 'shifter' : 'manual')
    setShifter(data.shifter || EMPTY_SHIFTER)
  }

  useEffect(() => {
    load()
    loadManagement().catch((error: any) => {
      message.error(`加载代理服务商状态失败: ${error.message || '未知错误'}`)
    })
  }, [])

  const changeProvider = async (value: string | number) => {
    const next = value === 'shifter' ? 'shifter' : 'manual'
    const previous = provider
    setProvider(next)
    try {
      const data = await apiFetch('/proxies/management/provider', {
        method: 'PUT',
        body: JSON.stringify({ provider: next }),
      }) as { provider?: string; task_exit?: string; shifter?: ShifterSnapshot }
      setProvider(data.provider === 'shifter' ? 'shifter' : 'manual')
      if (data.task_exit === 'shifter' || data.task_exit === 'manual') {
        setTaskExit(data.task_exit)
      }
      if (data.shifter) setShifter(data.shifter)
    } catch (error: any) {
      setProvider(previous)
      message.error(`切换服务商失败: ${error.message || '未知错误'}`)
    }
  }

  const setCurrentAsTaskExit = async () => {
    setSavingTaskExit(true)
    try {
      const data = await apiFetch('/proxies/task-exit', {
        method: 'PUT',
        body: JSON.stringify({ provider }),
      }) as { provider?: string; task_exit?: string; shifter?: ShifterSnapshot }
      setTaskExit(data.task_exit === 'shifter' ? 'shifter' : 'manual')
      if (data.shifter) setShifter(data.shifter)
      message.success(
        data.task_exit === 'shifter'
          ? '已将任务出口设为 Shifter 动态代理。之后从注册入口提交的任务（含 ChatGPT 与 Muse 真实注册）将按该出口执行。'
          : '已将任务出口设为手动代理。之后的注册任务将继续走现有启用代理池。',
      )
    } catch (error: any) {
      message.error(`设置任务出口失败: ${error.message || '未知错误'}`)
    } finally {
      setSavingTaskExit(false)
    }
  }

  const add = async () => {
    if (!newProxy.trim()) return
    const lines = newProxy.trim().split('\n').map((l) => l.trim()).filter(Boolean)
    try {
      if (lines.length > 1) {
        await apiFetch('/proxies/bulk', {
          method: 'POST',
          body: JSON.stringify({ proxies: lines, region }),
        })
      } else {
        await apiFetch('/proxies', {
          method: 'POST',
          body: JSON.stringify({ url: lines[0], region }),
        })
      }
      message.success('添加成功')
      setNewProxy('')
      setRegion('')
      load()
    } catch (e: any) {
      message.error(`添加失败: ${e.message}`)
    }
  }

  const del = async (id: number) => {
    try {
      await apiFetch(`/proxies/${id}`, { method: 'DELETE' })
      message.success('删除成功')
      setSelectedRowKeys((prev) => prev.filter((key) => key !== id))
      load()
    } catch (e: any) {
      message.error(`删除失败: ${e.message || '未知错误'}`)
    }
  }

  const batchDel = async () => {
    if (selectedRowKeys.length === 0) return
    const ids = selectedRowKeys.map((key) => Number(key)).filter((v) => Number.isFinite(v))
    try {
      const result = await apiFetch('/proxies/batch-delete', {
        method: 'POST',
        body: JSON.stringify({ ids }),
      }) as { deleted: number; not_found?: number[]; total_requested?: number }
      setSelectedRowKeys([])
      load()

      const notFound = (result.not_found || []) as number[]
      Modal.success({
        title: '批量删除结果',
        okText: '知道了',
        content: (
          <div>
            <div>请求删除：{result.total_requested ?? ids.length} 条</div>
            <div>成功删除：{result.deleted ?? 0} 条</div>
            <div>未找到：{notFound.length} 条</div>
            {notFound.length > 0 && (
              <div style={{ marginTop: 8, maxHeight: 120, overflow: 'auto', fontFamily: 'monospace' }}>
                {notFound.join(', ')}
              </div>
            )}
          </div>
        ),
      })
    } catch (e: any) {
      message.error(`批量删除失败: ${e.message || '未知错误'}`)
    }
  }

  const toggle = async (id: number) => {
    await apiFetch(`/proxies/${id}/toggle`, { method: 'PATCH' })
    load()
  }

  const check = async () => {
    setChecking(true)
    await apiFetch('/proxies/check', { method: 'POST' })
    setTimeout(() => {
      load()
      setChecking(false)
    }, 3000)
  }

  const columns: any[] = [
    {
      title: '代理地址',
      dataIndex: 'url',
      key: 'url',
      render: (text: string) => <span style={{ fontFamily: 'monospace', fontSize: 12 }}>{text}</span>,
    },
    {
      title: '地区',
      dataIndex: 'region',
      key: 'region',
      render: (text: string) => text || '-',
    },
    {
      title: '成功/失败',
      key: 'stats',
      render: (_: any, record: any) => (
        <Space>
          <Tag color="success">{record.success_count}</Tag>
          <span>/</span>
          <Tag color="error">{record.fail_count}</Tag>
        </Space>
      ),
    },
    {
      title: '状态',
      dataIndex: 'is_active',
      key: 'is_active',
      render: (active: boolean) => (
        <Tag color={active ? 'success' : 'error'} icon={active ? <CheckCircleOutlined /> : <CloseCircleOutlined />}>
          {active ? '活跃' : '禁用'}
        </Tag>
      ),
    },
    {
      title: '操作',
      key: 'action',
      render: (_: any, record: any) => (
        <Space>
          <Button
            type="text"
            size="small"
            icon={record.is_active ? <SwapLeftOutlined /> : <SwapRightOutlined />}
            onClick={() => toggle(record.id)}
          />
          <Popconfirm
            title="确认删除该代理吗？"
            onConfirm={() => del(record.id)}
            okText="删除"
            cancelText="取消"
            okButtonProps={{ danger: true }}
          >
            <Button type="text" size="small" danger icon={<DeleteOutlined />} />
          </Popconfirm>
        </Space>
      ),
    },
  ]

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <div>
          <h1 style={{ fontSize: 24, fontWeight: 'bold', margin: 0 }}>代理管理</h1>
          <p style={{ color: 'var(--text-muted)', marginTop: 4 }}>
            {provider === 'shifter' ? '当前管理来源：Shifter 动态代理' : `共 ${proxies.length} 个代理`}
          </p>
        </div>
        <Space>
          <Segmented
            value={provider}
            onChange={changeProvider}
            options={[
              { label: '手动代理', value: 'manual' },
              { label: 'Shifter 动态代理', value: 'shifter' },
            ]}
          />
          {provider === 'manual' && (
            <Button icon={<ReloadOutlined spin={checking} />} onClick={check} loading={checking}>
              检测全部
            </Button>
          )}
        </Space>
      </div>

      <Alert
        type="info"
        showIcon
        message={`当前任务出口：${taskExit === 'shifter' ? 'Shifter 动态代理' : '手动代理'}`}
        description="上方切换只用于查看配置和检测，不会改变任务出口。须点击「设为任务出口」后，从注册入口提交的任务（含 ChatGPT 与 Muse 真实注册）才会按已保存的出口执行。"
        action={
          <Button
            type="primary"
            loading={savingTaskExit}
            disabled={provider === taskExit}
            onClick={setCurrentAsTaskExit}
          >
            将当前选择设为任务出口
          </Button>
        }
      />

      {provider === 'shifter' ? (
        <ShifterProxyPanel snapshot={shifter} onChanged={loadManagement} />
      ) : (
        <>
          <Card title="添加代理（每行一个）">
            <Space direction="vertical" style={{ width: '100%' }}>
              <Input.TextArea
                value={newProxy}
                onChange={(e) => setNewProxy(e.target.value)}
                placeholder="http://user:pass@host:port"
                rows={3}
                style={{ fontFamily: 'monospace' }}
              />
              <Space>
                <Input
                  value={region}
                  onChange={(e) => setRegion(e.target.value)}
                  placeholder="地区标签 (如 US, SG)"
                  style={{ width: 200 }}
                />
                <Button type="primary" icon={<PlusOutlined />} onClick={add}>
                  添加
                </Button>
              </Space>
            </Space>
          </Card>

          <Card>
            <div style={{ marginBottom: 12, display: 'flex', justifyContent: 'space-between' }}>
              <div style={{ color: 'var(--text-muted)' }}>
                已选中 {selectedRowKeys.length} 条
              </div>
              <Popconfirm
                title={`确认删除选中的 ${selectedRowKeys.length} 条代理？`}
                onConfirm={batchDel}
                okText="删除"
                cancelText="取消"
                okButtonProps={{ danger: true }}
                disabled={selectedRowKeys.length === 0}
              >
                <Button danger icon={<DeleteOutlined />} disabled={selectedRowKeys.length === 0}>
                  批量删除
                </Button>
              </Popconfirm>
            </div>
            <Table
              rowKey="id"
              columns={columns}
              dataSource={proxies}
              loading={loading}
              rowSelection={{
                selectedRowKeys,
                onChange: (keys) => setSelectedRowKeys(keys),
              }}
              pagination={false}
            />
          </Card>
        </>
      )}
    </div>
  )
}
