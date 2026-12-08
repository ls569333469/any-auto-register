/** Muse API 时间：任务为 epoch 秒，账号/attempt 为 UTC ISO；生日不经过此函数。 */
export function formatMuseTimestamp(
  value: string | number | null | undefined,
  source: 'iso' | 'epochSeconds' = 'iso',
): string {
  let parsed: Date
  if (source === 'epochSeconds') {
    if (typeof value !== 'number' || !Number.isFinite(value) || value <= 0) return '未记录'
    parsed = new Date(value * 1000)
  } else {
    if (typeof value !== 'string' || !value.trim()) return '未记录'
    const text = value.trim().replace(' ', 'T')
    const parts = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?$/i.exec(text)
    if (!parts) return '未记录'
    const [, year, month, day, hour, minute, second] = parts.map(Number)
    const daysInMonth = new Date(Date.UTC(year, month, 0)).getUTCDate()
    if (month < 1 || month > 12 || day < 1 || day > daysInMonth
      || hour > 23 || minute > 59 || second > 59) return '未记录'
    // SQLite 返回的无时区 datetime 由服务端按 UTC 保存，显式补齐时区。
    const normalized = /(?:Z|[+-]\d{2}:\d{2})$/i.test(text) ? text : `${text}Z`
    parsed = new Date(normalized)
  }
  if (!Number.isFinite(parsed.getTime())) return '未记录'
  return `${new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
  }).format(parsed)} UTC+8`
}
