import { useEffect, useState } from 'react'
import { Alert, Button, Descriptions, Input, Space, Typography, message } from 'antd'
import { apiFetch } from '@/lib/utils'
import { formatMuseTimestamp } from '@/lib/museTime'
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
  // 与后端 _valid_ip 口径一致：非空但不是 IP 的字符串不能算"已取得"。
  const exitIp = (result.registration_exit?.ip || '').trim()
  const exitIpLooksValid = /^(\d{1,3}\.){3}\d{1,3}$/.test(exitIp) || exitIp.includes(':')
  const exitIpUsable = exitIpLooksValid ? '已取得'
    : exitIp ? '已取得但非法（不视为设备实测）' : '未取得（不视为设备实测）'
  const exitConsistency = { same_at_observed_times: '首尾观测一致', changed: '首尾观测不同', unknown: '未确认' }
  const observationOutcome: Record<string, string> = { received: '已取得响应', authentication_failed: '身份认证失败',
    rate_limited: '服务端限流', transport_failed: '未取得HTTP响应', invalid_response: '响应格式未确认', unconfirmed: '未确认',
    legacy_unbound: '缺少节点关联，未查询', identity_changed: '安装身份已变化，未查询',
    configuration_conflict: '绑定冲突，未查询', unavailable: '绑定不可用，未查询' }
  const rows = [
    ['账号', result.email], ['安装 device_id', result.device_id], ['本地日志ID', result.journal_installation_id], ['注册 waterfall_id', result.waterfall_id],
    ['Abra 用户ID', result.abra_user_id], ['FRL 账号ID', result.frl_account_id],
    ['服务端账号ID', result.server_account_id], ['任务ID', result.task_id], ['尝试ID', result.attempt_id],
    ['开户', museLabel(result.registration)], ['凭证', museLabel(result.credentials)],
    ['执行方式', result.execution_mode === 'module_forwarded' ? '模块转发' : result.execution_mode === 'app_ui' ? 'App界面操作' : undefined],
    ['任务来源', result.execution_origin?.source === 'batch' ? '批次任务（显式元数据）' : result.execution_origin?.source === 'single' ? '单次任务' : undefined],
    ['批次 / 尝试序号', result.execution_origin?.source === 'batch' ? `${result.execution_origin.batch_id} / ${result.execution_origin.attempt_no}` : undefined],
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
    ['最近凭据刷新', result.token_refresh ? `${formatMuseTimestamp(result.token_refresh.finished_at)} · ${result.token_refresh.outcome || '未确认'}` : undefined],
    ['凭据摘要同步', result.token_refresh?.account_sync ? ({ updated: '账号摘要已同步', no_linked_account: '尚无关联账号', association_conflict: '账号关联冲突，未覆盖账号' }[result.token_refresh.account_sync] || result.token_refresh.account_sync) : undefined],
    ['本地账号ID', result.account_id], ['证据保全', museLabel(result.evidence_storage)],
    ['开户前条款确认', result.terms_confirmation ? `${result.terms_confirmation.status === 'accepted' ? '已确认' : '已拒绝'}${result.terms_confirmation.item_count ? `；逐项选择 ${result.terms_confirmation.accepted_count}/${result.terms_confirmation.item_count}` : ''}` : undefined],
    ['错误阶段', result.error?.stage], ['服务端错误类型', result.error?.server_type], ['错误说明', museErrorMessage(result)],
    ['提交时年龄', result.profile_validation?.age_years === undefined ? undefined : `${result.profile_validation.age_years} 岁`],
    ['实际发送资料核对', result.profile_validation?.submitted_matches_snapshot === true ? '与本轮资料快照一致' : result.profile_validation?.submitted_matches_snapshot === false ? '不一致' : '未确认'],
    ['连接模式', result.client_context?.transport === 'tigon' ? '设备内模块转发（最终协议未观测）' : result.client_context?.transport === 'native' ? '历史本机 HTTPS 记录' : undefined],
    ['证明配置来源', result.client_context?.attestation_mode === 'local' ? '本地模板配置' : result.client_context?.attestation_mode === 'module' ? '模块自建KeyStore配置' : undefined],
    ['官方证明能力', result.client_context?.attestation_available === false ? '未接入；要求证明时停止' : '未确认'],
    ['客户端标识来源', result.client_context?.user_agent_source === 'device_snapshot' ? '设备快照，最终发送值未观测' : result.client_context?.user_agent_source === 'client_prepared' ? '客户端准备值，最终发送值未观测' : undefined],
    ['客户端标识', result.client_context?.user_agent],
    ['实际可用性', result.diagnostics?.usability?.state === 'not_tested' ? '未测试' : result.diagnostics?.usability?.state],
    ['开户前证明要求', result.confirm_otp_diagnostic?.attestation_request_present
      ? [
        result.confirm_otp_diagnostic.scalar_type || result.confirm_otp_diagnostic.scalar_kind || '类型未标明',
        result.confirm_otp_diagnostic.scalar_algorithm ? `算法 ${result.confirm_otp_diagnostic.scalar_algorithm}` : '',
        result.confirm_otp_diagnostic.length_nonce != null ? `nonce ${result.confirm_otp_diagnostic.length_nonce} 字节` : '',
        result.confirm_otp_diagnostic.length_certificate_chain != null ? `证书链 ${result.confirm_otp_diagnostic.length_certificate_chain} 条` : '',
        result.confirm_otp_diagnostic.length_key_alias != null ? `keyAlias ${result.confirm_otp_diagnostic.length_key_alias} 字节` : '',
      ].filter(Boolean).join('；') + '（仅形状，不含原值）'
      : undefined],
    ['开户前处理要求', result.interaction_requirements?.map(item => ({
      android_os_age_integration_unavailable: '缺少 Android 系统年龄集成',
      device_attestation_unavailable: '缺少真实设备证明机制',
      interaction_not_implemented: '该认证交互尚未实现',
    }[item.reason] || '待核对的认证分支')).join('；')],
    ['本轮探测出口IP', result.registration_exit?.ip], ['发码地区（出口探测）', result.send_otp_region],
    ['出口探测是否可用', exitIpUsable],
    ['出口探测时间', result.registration_exit?.checked_at], ['出口探测来源', result.registration_exit?.source],
    ['结束出口IP', finalExit?.ip], ['结束出口国家', finalExit?.country], ['结束观测时间', finalExit?.checked_at],
    ['结束出口观测', finalExit ? ({ observed: '已观测', failed: '探测失败', not_executed: '未执行' }[finalExit.outcome] || finalExit.outcome) : undefined],
    ['结束观测说明', finalExit?.reason ? ({
      observer_unavailable: '未配置观测入口', insufficient_proxy_lifetime: '代理剩余期限不足',
      task_interrupted_or_proxy_expired: '任务中断或代理已到期', probe_failed: '出口探测失败',
      invalid_probe_result: '探测未返回有效 IP 和国家',
      incomparable_device_vs_proxy_source: '首尾来源不同（设备模块 vs Windows 代理），未做一致判定',
      incomparable_unknown_source: '首观测来源未知，未做一致判定',
      before_observation_missing: '首观测缺失，未做一致判定',
      before_invalid_ip: '首观测 IP 非法，不视为设备实测',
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
    {!!result.action_intents?.length && <Descriptions title="后续动作记录" size="small" column={1} bordered
      items={result.action_intents.map(item => ({ key: item.id, label: item.action,
        children: `${formatMuseTimestamp(item.submitted_at)} · ${{ submitted: '已保存提交意图，结果未确认', unknown: '结果未知，禁止重放', responded: '已收到响应，需复查状态', failed: '服务端拒绝', runtime_required: '需要官方运行时处理' }[item.outcome] || item.outcome} · HTTP ${item.http_status ?? '未确认'}`,
      }))} />}
    {result.diagnostics?.last_check && <Descriptions title="本次状态检查" size="small" column={1} bordered items={[
      { key: 'time', label: '查询时间', children: formatMuseTimestamp(result.diagnostics.last_check.checked_at) },
      ...(result.diagnostics.last_check.endpoints || []).map((item, index) => ({ key: `endpoint-${index}`,
        label: `${item.path} · ${item.query_context === 'installation' ? '安装上下文' : '账号会话'}`,
        children: `${formatMuseTimestamp(item.checked_at)} · HTTP ${item.http_status ?? '未知'} · ${observationOutcome[item.outcome] || item.outcome}${item.business_code ? ` · ${item.business_code}` : ''}`,
      })),
    ]} />}
    {!!result.diagnostics?.last_valid_snapshot?.some(item => item.stale) && <Descriptions title="历史有效快照（仅供参考）" size="small" column={1} bordered
      items={result.diagnostics.last_valid_snapshot.filter(item => item.stale).map((item, index) => ({
        key: `history-${index}`, label: `${item.path} · ${item.query_context === 'installation' ? '安装上下文' : '账号会话'}`,
        children: <><Typography.Text type="secondary">{formatMuseTimestamp(item.checked_at)} · 本次未确认</Typography.Text>
          <pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', margin: 0 }}>{JSON.stringify(item.snapshot, null, 2)}</pre></>,
      }))} />}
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
  const slotKey = (slot: MusePending) => `${slot.attempt_id}:${slot.kind}:${slot.request_id || slot.confirmation_id || slot.version || ''}`
  const inputKeys = data.pending.map(slotKey).join('|')
  useEffect(() => { setCode('') }, [inputKeys])
  useEffect(() => {
    setCode(''); setSubmitted([])
  }, [taskId])
  const submit = async (slot: MusePending, value: string) => {
    setSending(true)
    try {
      await apiFetch(`/muse/tasks/${taskId}/input`, { method: 'POST',
        body: JSON.stringify({ attempt_id: slot.attempt_id, request_id: slot.request_id, kind: slot.kind, value }) })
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
