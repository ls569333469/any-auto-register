import { Alert, Form, Select, Typography } from 'antd'
import { museBirthdateSummary } from '@/lib/muse'

export function MuseBirthdatePreview() {
  const birthdate = Form.useWatch('muse_birthdate')
  const summary = museBirthdateSummary(birthdate)
  if (!birthdate) return null
  return <Alert showIcon type={summary ? 'info' : 'error'} style={{ marginBottom: 16 }}
    message={summary ? `本轮出生日期：${summary.date}，当前 ${summary.age} 岁` : '请填写早于今天的有效出生日期'}
    description="请核对真实年份、月份和日期；系统按此日期提交，不自动替换为成年日期。" />
}

export function MuseTransportField() {
  // 旧的 requests / httpx_h2 传输已删除。默认 native：本机发请求并注入设备身份，
  // attestation 由服务端代码本地生成，无需任何安卓设备。tigon 仅作排障回退。
  return <Alert showIcon type="info" style={{ marginBottom: 16 }}
    message="连接模式：原生 HTTPS（默认，零安卓依赖）"
    description="请求由本机发出并注入 Muse App 的设备身份；attestation 在本地用公开的 Software Attestation 密钥链生成。该模式必须配置出口代理。设备内转发（tigon）仅作排障回退，需要 MuMu 模块在线。" />
}

export function MuseProtocolFields() {
  return <>
    <Typography.Paragraph>App 协议每次仅处理一个账号，不自动重试。开户、年龄核验和候补分别显示；验证码校验后需确认当前条款。</Typography.Paragraph>
    <Form.Item name="muse_otp_mode" label="接码方式" initialValue="auto">
      <Select options={[{ value: 'auto', label: '使用全局邮箱服务自动收码' }, { value: 'manual', label: '人工输入验证码（填写指定邮箱）' }]} />
    </Form.Item>
    <MuseTransportField />
    <Typography.Paragraph type="secondary">发码地区依据本轮代理出口实际探测结果确定；探测不到国家时停止，最终开户请求省略 region。</Typography.Paragraph>
  </>
}
