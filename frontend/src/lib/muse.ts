export interface MuseResult {
  schema_version: number
  executor?: string
  email: string
  task_id: string
  attempt_id: string
  account_id?: number | null
  device_id?: string
  waterfall_id?: string
  abra_user_id?: string
  frl_account_id?: string
  server_account_id?: string
  execution?: string
  registration: string
  credentials?: string
  persistence?: string
  stage?: string
  result_code?: string
  http_status?: number | null
  access?: Record<string, string>
  access_observations?: { path?: string; http_status?: number | null; outcome?: string; time_utc?: string; query_context?: 'installation' | 'session'; snapshot?: Record<string, unknown> }[]
  error?: { stage?: string; http_status?: number | null; server_type?: string | null; message?: string } | null
  recoverable?: boolean
  evidence_storage?: string
  send_otp_region?: string
  registration_exit?: { ip?: string; country?: string; checked_at?: string; source?: string }
  exit_observations?: { phase: string; outcome: string; ip?: string; country?: string; checked_at?: string; source?: string; reason?: string }[]
  exit_consistency?: 'same_at_observed_times' | 'changed' | 'unknown'
  required_interactions?: string[]
  interaction_requirements?: { kind: string; phase: string; status: string; reason: string }[]
  profile_validation?: { source?: string; age_years?: number; submitted_matches_snapshot?: boolean | null }
  terms_confirmation?: { status: 'accepted' | 'declined'; presentation: string; item_count: number; accepted_count: number }
  client_context?: { runtime?: string; transport?: string; attestation_mode?: string; identity_injected?: boolean; user_agent?: string; installation_scope?: string; native_tigon?: boolean; android_device_signals?: boolean; supported_interactions?: string[]; proxy_policy?: string }
  created_at?: string
  updated_at?: string
}
export interface MuseTerms {
  content_version?: string; presentation?: string; confirmation_digest?: string
  consent_screen?: { title: string; subtitle: string; footer: string; confirm_label: string; decline_label: string }
  consent_items?: { title: string; mandatory: boolean; subtitle_runs: { text: string }[] }[]
  clause?: unknown; groups?: unknown
}
export interface MusePending { attempt_id: string; kind: 'otp' | 'terms'; email?: string; version?: string; terms?: MuseTerms; confirmation_id?: string }
export interface MuseTaskMetadata { muse_attempts?: MuseResult[]; muse_pending?: MusePending[] }
export interface MuseProfile {
  muse_first_name: string
  muse_last_name: string
  muse_birthdate: string | { format: (format: string) => string }
  muse_accept_terms: boolean
  // native：本机发请求并注入设备身份（默认，零安卓依赖）；tigon：设备内转发（回退）。
  muse_transport?: 'native' | 'tigon'
  // module 模式才需要 attestation 生成端地址；默认 local 由服务端侧代码本地生成。
  muse_attest_mode?: 'local' | 'module'
  muse_attest_provider_url?: string
  mailbox_mode: 'auto' | 'fixed' | 'manual'
  email?: string
}

export function museAttestUrl(configured?: string) {
  const value = configured?.trim()
  return value || 'http://127.0.0.1:18081'
}

export function museRegisterRequest(values: MuseProfile) {
  return {
    platform: 'muse', executor_type: 'protocol',
    email: values.mailbox_mode === 'auto' ? null : values.email?.trim(),
    count: 1, concurrency: 1, register_retry_times: 0, register_delay_seconds: 0,
    extra: {
      muse_first_name: values.muse_first_name.trim(), muse_last_name: values.muse_last_name.trim(),
      muse_birthdate: typeof values.muse_birthdate === 'string' ? values.muse_birthdate : values.muse_birthdate.format('YYYY-MM-DD'),
      muse_accept_terms: values.muse_accept_terms === true,
      muse_otp_mode: values.mailbox_mode === 'manual' ? 'manual' : 'auto',
      muse_transport: 'native',
      muse_attest_mode: 'local',
      muse_attest_provider_url: undefined,
    },
  }
}

export function museBirthdateSummary(value: MuseProfile['muse_birthdate'] | undefined, today = new Date()) {
  const text = typeof value === 'string' ? value : value?.format('YYYY-MM-DD') || ''
  if (!/^\d{4}-\d{2}-\d{2}$/.test(text)) return null
  const [year, month, day] = text.split('-').map(Number)
  const parsed = new Date(0)
  parsed.setFullYear(year, month - 1, day); parsed.setHours(0, 0, 0, 0)
  if (parsed.getFullYear() !== year || parsed.getMonth() !== month - 1 || parsed.getDate() !== day || year < 1 ||
    parsed >= new Date(today.getFullYear(), today.getMonth(), today.getDate())) return null
  const age = today.getFullYear() - year - (today.getMonth() + 1 < month || (today.getMonth() + 1 === month && today.getDate() < day) ? 1 : 0)
  return { date: text, age }
}

export function museErrorMessage(result: MuseResult) {
  const messages: Record<string, string> = {
    underageRegistration: '服务端按未达注册年龄拒绝开户，请核对本轮真实出生日期。',
    registrationBlocked: '服务端拒绝本次开户，具体原因未确认。',
  }
  return messages[result.error?.server_type || ''] || result.error?.message
}

export const museLabels: Record<string, string> = {
  created: '已开户', rejected: '开户被拒绝', unknown: '未知', not_started: '未开始开户', in_progress: '开户流程中',
  not_created: '未确认开户', not_received: '未收到', received: '已收到', stored: '已加密保全', unconfirmed: '未确认',
  queued: '等待中', running: '运行中', waiting_input: '等待输入', completed: '已完成', failed: '处理失败',
  stopped: '已停止', skipped: '已跳过', interrupted: '已中断', pending: '处理中', saved: '已保存',
  recovery_only: '待补存', not_applicable: '不适用', required: '需要核验', not_required: '当前无需额外核验',
  joined: '候补中', accepted: '已接受', not_accepted: '未接受', incomplete: '未完成',
  confirmed: '已核验', conflict: '观察冲突', granted: '已准入', not_granted: '未准入',
  provisioned: '已分配', not_provisioned: '未分配', restricted: '地区受限', not_geo_gated: '未受地区限制',
  failed_retryable: '核验失败，可按官方流程重试', failed_final: '核验失败，已终止', not_supported: '当前不支持该核验',
}
export const museLabel = (value?: string) => museLabels[value || 'unknown'] || value || '未知'

export function parseMuseExtra(value: unknown): Record<string, unknown> & { muse_result?: MuseResult } {
  try {
    const parsed = typeof value === 'string' ? JSON.parse(value) : value
    return parsed && typeof parsed === 'object' ? parsed as Record<string, unknown> & { muse_result?: MuseResult } : {}
  } catch { return {} }
}
