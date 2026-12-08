import { useEffect, useRef, useState } from 'react'
import { Alert, Button, Card, Checkbox, Space, Typography } from 'antd'
import { apiFetch } from '@/lib/utils'
import type { MuseNodeControl } from '@/lib/muse'

type Pending = { token: string; action: 'takeover' | 'handback' }
const phases = { automatic: '系统可执行', takeover_requested: '等待在途操作结束', manual: '人工接管中', handback_check: '交还复查未完成' }
const reasons: Record<string, string> = {
  waiting_for_inflight_operations: '仍有在途操作，请等待后使用原控制凭证核对。',
  previous_result_unknown: '该节点有结果未知的提交，需要先核对记录，暂不恢复自动操作。',
  status_check_failed: '账号状态读取未全部确认，暂不恢复自动操作。',
  page_unavailable: '未读取到当前页面，请保持 Muse 在前台。',
  page_not_muse: '当前页面不属于 Muse，请保持 Muse 在前台。',
  // 以下来自 runtime_binding.BindingError 与 node_guard.NodeControlBlocked：
  // api/muse.py 对这两类用 raise HTTPException(409, exc.state)，detail 是纯错误码，
  // 不映射就会把英文 code 直接显示给用户。
  // （ControlError 那类走 str(exc)，detail 已是中文，无需映射。）
  legacy_unbound: '该账号尚未关联 Android 节点，未执行远端操作。',
  identity_changed: '设备安装身份已变化，未执行远端操作。',
  configuration_conflict: '节点配置冲突，未执行远端操作。',
  not_found: '账号或尝试记录不存在。',
  unavailable: '设备或模块暂不可用，未执行远端操作。',
  // NodeControlBlocked 的两种状态（表述与 live_state.binding_errors 保持一致）
  node_control_unavailable: '设备控制记录不可读取，自动查询已停止。',
  manual_control: '该设备正在申请或处于人工接管，自动查询已停止。',
}

// 接口错误码 → 中文；未收录的原样返回，避免掩盖未知原因。
function reasonText(code: string) {
  return reasons[code] || code
}

export function MuseNodeControlPanel({ accountId }: { accountId: number }) {
  const [status, setStatus] = useState<MuseNodeControl | null>(null)
  const [pending, setPending] = useState<Pending | null>(null)
  const [busy, setBusy] = useState(false)
  const [finished, setFinished] = useState(false)
  const [error, setError] = useState('')
  const [credentialError, setCredentialError] = useState(false)
  const active = useRef(true)
  const working = useRef(false)
  const storageKey = `muse-node-control-v1:${accountId}`
  const validate = (data: MuseNodeControl) => {
    if (data.schema_version !== 1 || data.account_id !== accountId || !(data.phase in phases) ||
      typeof data.manual_allowed !== 'boolean' || typeof data.owned_by_account !== 'boolean') throw new Error('节点控制响应无法识别，请核对服务版本。')
    return data
  }
  useEffect(() => {
    active.current = true
    try {
      const raw = sessionStorage.getItem(storageKey)
      if (raw) {
        const saved = JSON.parse(raw) as Pending
        if (!/^[A-Za-z0-9_-]{32,128}$/.test(saved.token) || !['takeover', 'handback'].includes(saved.action)) throw new Error('控制凭证记录无效，请保留当前节点状态并联系维护。')
        setPending(saved)
      }
    } catch (e) { setCredentialError(true); setError(e instanceof Error ? e.message : '控制凭证无法读取') }
    void apiFetch(`/muse/accounts/${accountId}/control`).then(data => {
      if (active.current) setStatus(validate(data))
    }).catch(e => {
      if (active.current) {
        setError(reasonText(e instanceof Error ? e.message : '控制状态读取失败'))
      }
    })
    return () => { active.current = false }
  }, [accountId]) // Parent keys this component by saved account id.

  const send = async (action: Pending['action']) => {
    if (working.current || credentialError || !status || (action === 'handback' && !finished)) return
    working.current = true; setBusy(true); setError('')
    try {
      const operation: Pending = { token: pending?.token || crypto.randomUUID().replaceAll('-', '') + crypto.randomUUID().replaceAll('-', ''), action }
      // Persist before POST. A lost reply must never produce a new takeover token.
      sessionStorage.setItem(storageKey, JSON.stringify(operation))
      setPending(operation)
      const data = validate(await apiFetch(`/muse/accounts/${accountId}/control`, { method: 'POST', body: JSON.stringify({
        action, confirmed_account_id: accountId, control_token: operation.token, manual_finished: action === 'handback' && finished,
      }) }))
      if (action === 'handback' && data.phase === 'automatic') sessionStorage.removeItem(storageKey)
      if (!active.current) return
      setStatus(data)
      if (data.error) setError(reasonText(data.error))
      if (action === 'handback' && data.phase === 'automatic') { setPending(null); setFinished(false) }
    } catch (e) {
      if (active.current) {
        setStatus(previous => previous ? { ...previous, manual_allowed: false } : previous)
        setError(`${e instanceof Error ? e.message : '请求未确认'}。请保留原控制凭证，核对执行结果。`)
      }
    } finally { working.current = false; if (active.current) setBusy(false) }
  }
  const handbackPending = pending?.action === 'handback'
  const mayTakeover = status && (!pending ? status.phase === 'automatic' : !handbackPending && status.phase !== 'handback_check') &&
    (status.phase === 'automatic' || status.owned_by_account)
  const mayHandback = status && pending && (handbackPending || ['manual', 'handback_check'].includes(status.phase)) &&
    (status.phase === 'automatic' || status.owned_by_account)
  return <Card title="本节点人工接管" size="small" style={{ marginTop: 16 }}>
    <Space direction="vertical" style={{ width: '100%' }}>
      <Typography.Text>节点状态：{status ? phases[status.phase] : '未确认'}</Typography.Text>
      {status?.manual_allowed && !busy && !error && <Alert type="success" showIcon message="在途操作已结束，可以在 MuMu 中人工操作。" />}
      {status?.phase === 'takeover_requested' && <Alert type="warning" showIcon message="尚未允许人工操作，请等待在途操作结束后核对接管结果。" />}
      {status?.phase === 'automatic' && !pending && <Typography.Text type="secondary">可接收后续任务；不会自动重启已停止任务或重放提交。</Typography.Text>}
      {error && <Alert type="error" showIcon message={error} />}
      <Typography.Text type="secondary">接管会阻止本系统对该节点的新自动操作。它不控制其他 ADB 工具、人工点击或 App 后台联网。</Typography.Text>
      <Button disabled={!mayTakeover || busy || !status || credentialError} loading={busy && !handbackPending} onClick={() => void send('takeover')}>
        {pending ? '核对接管结果' : '申请人工接管'}
      </Button>
      {mayHandback && <>
        <Checkbox checked={finished} disabled={busy} onChange={e => setFinished(e.target.checked)}>我已停止人工操作，并保持 Muse 在前台</Checkbox>
        <Button disabled={!finished || busy || credentialError} loading={busy && handbackPending} onClick={() => void send('handback')}>
          {handbackPending ? '重新核对交还' : '交还系统并复查'}
        </Button>
      </>}
    </Space>
  </Card>
}
