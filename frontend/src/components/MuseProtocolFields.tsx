import { Alert, Descriptions, Form, Select, Typography } from 'antd'
import { museBirthdateSummary, type MuseProtocolStatus } from '@/lib/muse'

export function MuseBirthdatePreview() {
  const birthdate = Form.useWatch('muse_birthdate')
  const summary = museBirthdateSummary(birthdate)
  if (!birthdate) return null
  return <Alert showIcon type={summary ? 'info' : 'error'} style={{ marginBottom: 16 }}
    message={summary ? `本轮出生日期：${summary.date}，当前 ${summary.age} 岁` : '请填写早于今天的有效出生日期'}
    description="请核对真实年份、月份和日期；系统按此日期提交，不自动替换为成年日期。" />
}

export function MuseTransportField() {
  return <Alert showIcon type="warning" style={{ marginBottom: 16 }}
    message="连接模式：设备内模块转发（固定）"
    description="需要已运行的 Muse 和已核对的节点绑定。绑定或模块不可用时停止；当前不会自动启动模拟器或重建连接。开户结果以服务端响应为准。" />
}

export function MuseCapabilitySummary({ status }: { status: MuseProtocolStatus | null }) {
  const caps = status?.capabilities
  const known = caps?.schema_version === 1 && caps.source === 'code_configuration'
  const available = (value?: boolean) => !known || value === undefined ? '未确认' : value ? '已支持' : '未接入'
  return <Descriptions title="Muse 执行能力" size="small" column={2} style={{ marginBottom: 16 }} items={[
    { key: 'mode', label: '执行方式', children: known && caps.execution_mode === 'module_forwarded' ? '设备内模块转发' : '未确认' },
    { key: 'device', label: '设备现场', children: known && caps.device_checked === false ? '本摘要未检查设备' : '未确认' },
    { key: 'proof', label: '官方证明', children: available(caps?.official_attestation) },
    { key: 'wake', label: 'VM 唤醒', children: available(caps?.vm_wake) },
    { key: 'resume', label: '重启续接认证', children: available(caps?.restart_auth_resume) },
    { key: 'takeover', label: '人工接管控制', children: available(caps?.manual_takeover) },
    { key: 'proxy', label: 'Muse 出口', children: known && caps.windows_proxy_controls_muse === false ? '由 Android 网络环境控制；公共代理配置不等于 App 出口' : '未确认' },
  ]} />
}

export function MuseProtocolFields() {
  return <>
    <Typography.Paragraph>App 协议每次仅提交一个账号任务，目前尚不能保证底层请求零重试。开户、年龄核验和候补分别显示；验证码校验后需确认当前条款。</Typography.Paragraph>
    <Form.Item name="muse_otp_mode" label="接码方式">
      <Select options={[{ value: 'auto', label: '使用全局邮箱服务自动收码' }, { value: 'manual', label: '人工输入验证码（填写指定邮箱）' }]} />
    </Form.Item>
    <MuseTransportField />
    <Typography.Paragraph type="secondary">发码默认省略 region；只有任务明确开启并提供地区提示时才发送。最终开户请求省略 region，地区提示不改变实际网络出口。</Typography.Paragraph>
  </>
}
