import { useEffect, useState } from 'react'
import { Alert, Button, Descriptions, Input, Space, Typography, message } from 'antd'
import { apiFetch } from '@/lib/utils'
import { museErrorMessage, museLabel, type MuseResult, type MusePending, type MuseTaskMetadata } from '@/lib/muse'
import { MuseTermsConsent } from './MuseTermsConsent'
export { parseMuseExtra } from '@/lib/muse'

const labels: Record<string, string> = {
  created: '已开户', not_created: '未确认开户', unknown: '未知', conflict: '观察结果冲突',
  received: '已收到', not_received: '未收到', required: '需要核验', not_required: '无需核验',
  confirmed: '已核验', pending: '处理中', blocked: '受限', joined: '已加入候补',
  accepted: '已接受', not_accepted: '未接受', completed: '已完成', incomplete: '未完成',
  granted: '已获得', not_granted: '未获得', provisioned: '已分配', not_provisioned: '未分配',
  restricted: '地区受限', not_geo_gated: '未受地区限制',
  failed_retryable: '核验失败，可按官方流程重试', failed_final: '核验失败，已终止', not_supported: '当前不支持该核验',
}

export function MuseResultPanel({ result }: { result?: MuseResult }) {
  if (!result) return <Typography.Text type="secondary">Muse 协议记录：未记录</Typography.Text>
  const finalExit = result.exit_observations?.find(observation => observation.phase === 'after_registration')
  const exitConsistency = { same_at_observed_times: '首尾观测一致', changed: '首尾观测不同', unknown: '未确认' }
  const rows = [
    ['账号', result.email], ['安装 device_id', result.device_id], ['注册 waterfall_id', result.waterfall_id],
    ['Abra 用户ID', result.abra_user_id], ['FRL 账号ID', result.frl_account_id],
    ['服务端账号ID', result.server_account_id], ['任务ID', result.task_id], ['尝试ID', result.attempt_id],
    ['开户', museLabel(result.registration)], ['凭证', museLabel(result.credentials)],
    ['处理阶段', result.stage], ['结果码', result.result_code], ['HTTP', result.http_status],
    ['待处理交互', result.required_interactions?.map(kind => ({
      os_age_collection: '系统年龄信息收集', attestation_request: '设备证明',
      account_selection_required: '账号选择', reactivation_required: '账号恢复',
      requires_consent: '同意确认', tos_consent_screen: '条款确认页面', tos_consent_items: '逐项条款',
      ntp_upsell: '账号关联提示', ntp_upsell_choice: '账号关联选择', ntp_upsell_pending: '账号关联待处理',
      checkpoint_required: '服务端检查', two_factor_required: '双因素验证',
      show_muse_transparency: '账号关联披露', two_factor_decline: '双因素拒绝分支',
      two_factor_linking: '双因素关联', two_factor_meta_account: 'Meta账号双因素验证',
      login_challenge_context: '登录挑战',
    }[kind] || kind)).join('、')],
    ['执行状态', museLabel(result.execution)], ['本地保存', museLabel(result.persistence)],
    ['本地账号ID', result.account_id], ['证据保全', museLabel(result.evidence_storage)],
    ['开户前条款确认', result.terms_confirmation ? `${result.terms_confirmation.status === 'accepted' ? '已确认' : '已拒绝'}${result.terms_confirmation.item_count ? `；逐项选择 ${result.terms_confirmation.accepted_count}/${result.terms_confirmation.item_count}` : ''}` : undefined],
    ['错误阶段', result.error?.stage], ['服务端错误类型', result.error?.server_type], ['错误说明', museErrorMessage(result)],
    ['提交时年龄', result.profile_validation?.age_years === undefined ? undefined : `${result.profile_validation.age_years} 岁`],
    ['实际发送资料核对', result.profile_validation?.submitted_matches_snapshot === true ? '与本轮资料快照一致' : result.profile_validation?.submitted_matches_snapshot === false ? '不一致' : '未确认'],
    ['连接模式', result.client_context?.transport === 'tigon' ? 'Tigon 设备原生（App 进程内发送）' : result.client_context?.transport === 'native' ? '原生 HTTPS（本机发送，注入设备身份）' : undefined],
    ['attestation', result.client_context?.attestation_mode === 'local' ? '本地生成（零安卓依赖）' : result.client_context?.attestation_mode === 'module' ? '设备内模块生成' : undefined],
    ['客户端标识', result.client_context?.user_agent],
    ['开户前处理要求', result.interaction_requirements?.map(item => ({
      android_os_age_integration_unavailable: '缺少 Android 系统年龄集成',
      device_attestation_unavailable: '缺少真实设备证明机制',
      interaction_not_implemented: '该认证交互尚未实现',
    }[item.reason] || '待核对的认证分支')).join('；')],
    ['本轮探测出口IP', result.registration_exit?.ip], ['发码地区（出口探测）', result.send_otp_region],
    ['出口探测时间', result.registration_exit?.checked_at], ['出口探测来源', result.registration_exit?.source],
    ['结束出口IP', finalExit?.ip], ['结束出口国家', finalExit?.country], ['结束观测时间', finalExit?.checked_at],
    ['结束出口观测', finalExit ? ({ observed: '已观测', failed: '探测失败', not_executed: '未执行' }[finalExit.outcome] || finalExit.outcome) : undefined],
    ['结束观测说明', finalExit?.reason ? ({
      observer_unavailable: '未配置观测入口', insufficient_proxy_lifetime: '代理剩余期限不足',
      task_interrupted_or_proxy_expired: '任务中断或代理已到期', probe_failed: '出口探测失败',
      invalid_probe_result: '探测未返回有效 IP 和国家',
    }[finalExit.reason] || finalExit.reason) : undefined],
    ['出口一致性', exitConsistency[result.exit_consistency || 'unknown']],
    ...Object.entries({ age_verification: '年龄核验', waitlist: '候补', geo_access: '地区',
      terms: '条款', activation: '激活', hatch_access: '准入', vm: 'VM', chat: '聊天' })
      .map(([key, label]) => [label, labels[result.access?.[key] || 'unknown'] || result.access?.[key] || '未知']),
  ]
  return <Space direction="vertical" style={{ width: '100%' }}><Descriptions size="small" column={1} bordered items={rows.map(([label, value]) => ({
    key: String(label), label,
    children: value === undefined || value === null || value === '' ? '未记录' :
      <Typography.Text copyable style={{ overflowWrap: 'anywhere' }}>{String(value)}</Typography.Text>,
  }))} />
    {result.required_interactions?.includes('os_age_collection') && <Alert type="warning" showIcon message="开户前需要系统年龄信息"
      description="当前 Python 客户端没有 Android 系统年龄集成，已停止提交；这与开户后的年龄核验要求不同。" />}
    {result.access?.age_verification === 'required' && <Alert type="warning" showIcon message={result.registration === 'created' ? '账号已开户，仍需年龄核验' : '服务端要求年龄核验'}
      description="请通过官方账号页面完成核验；本地保存凭证不代表已完成核验或获得准入。" />}
    {result.exit_observations?.length ? <Typography.Text type="secondary">首尾观测仅代表两个探测时点，不能证明全程出口或 Muse 服务端所见 IP。</Typography.Text> : null}
    {(result.access_observations || []).map((observation, index) => <Descriptions key={index} title={`准入观察 ${index + 1}`} size="small" column={1} bordered items={[
      { key: 'source', label: '来源', children: observation.path || '未记录' },
      { key: 'time', label: '观察时间', children: observation.time_utc || '未记录' },
      { key: 'context', label: '查询范围', children: observation.query_context === 'installation' ? '当前安装与账号会话' : observation.query_context === 'session' ? '当前账号会话' : '未记录' },
      { key: 'http', label: 'HTTP / 查询结果', children: `${observation.http_status ?? '未记录'} / ${observation.outcome || '未知'}` },
      { key: 'snapshot', label: '当次状态', children: <pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', margin: 0 }}>{JSON.stringify(observation.snapshot || {}, null, 2)}</pre> },
    ]} />)}
  </Space>
}

export function MuseTaskResult({ taskId, metadata, onMetadataChanged }: { taskId: string; metadata?: MuseTaskMetadata; onMetadataChanged?: (metadata: MuseTaskMetadata) => void }) {
  const [submitted, setSubmitted] = useState<string[]>([])
  const data = { attempts: metadata?.muse_attempts || [], pending: metadata?.muse_pending || [] }
  const [code, setCode] = useState('')
  const [sending, setSending] = useState(false)
  const slotKey = (slot: MusePending) => `${slot.attempt_id}:${slot.kind}:${slot.confirmation_id || slot.version || ''}`
  useEffect(() => {
    setCode(''); setSubmitted([])
  }, [taskId])
  const submit = async (slot: MusePending, value: string) => {
    setSending(true)
    try {
      await apiFetch(`/muse/tasks/${taskId}/input`, { method: 'POST',
        body: JSON.stringify({ attempt_id: slot.attempt_id, kind: slot.kind, value }) })
      setCode('')
      setSubmitted(previous => [...previous, slotKey(slot)])
      message.success('已提交当前流程')
    } catch (error) { message.error(error instanceof Error ? error.message : '提交失败') }
    finally { setSending(false) }
  }
  if (!data.attempts?.length && !data.pending?.length) return null
  return <Space direction="vertical" style={{ width: '100%', marginBottom: 12 }}>
    {(data.pending || []).filter(slot => !submitted.includes(slotKey(slot))).map(slot => <Alert key={slotKey(slot)} type="info" message={slot.kind === 'otp' ? `请输入 ${slot.email} 本轮验证码` : `请审阅并确认条款版本 ${slot.version}`} description={
      slot.kind === 'otp' ? <Space><Input.OTP length={6} value={code} onChange={setCode} />
        <Button loading={sending} disabled={!/^\d{6}$/.test(code)} onClick={() => submit(slot, code)}>提交验证码</Button></Space> :
        <MuseTermsConsent key={slotKey(slot)} slot={slot} sending={sending} onSubmit={submit} />
    } />)}
    {(data.attempts || []).map(result => <div key={result.attempt_id}>
      <MuseResultPanel result={result} />
      {result.recoverable && !['queued', 'running', 'waiting_input'].includes(result.execution || '') && <Button onClick={async () => {
        try {
          await apiFetch(`/muse/attempts/${result.attempt_id}/recover`, { method: 'POST' })
          const snapshot = await apiFetch(`/tasks/${taskId}`)
          onMetadataChanged?.(snapshot.meta || {})
          message.success('原账号已保存，可刷新账号列表')
        }
        catch (error) { message.error(error instanceof Error ? error.message : '恢复失败') }
      }}>恢复／重新保存原账号</Button>}
    </div>)}
  </Space>
}
