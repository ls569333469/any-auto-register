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
  // 默认 tigon：请求由设备内 App 用其原生栈发出，与真实 App 同栈。
  // 实测只有这条路径不会触发服务端的 CCV/年龄核验；native（纯 Python）会触发。
  return <Alert showIcon type="warning" style={{ marginBottom: 16 }}
    message="连接模式：Tigon 设备原生（默认，与 App 同栈）"
    description="请求由设备内 App 发出，服务端不会判定为异常客户端。需保证 adb forward tcp:18081 已建立、App 已冷启动、/health 返回 ok。该模式出口由设备网络决定，不使用本任务代理。纯 Python 的 native 模式仅作服务器部署备选，会触发 CCV/年龄核验。" />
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
