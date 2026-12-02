import { Navigate } from 'react-router-dom'

export default function MusePlatformPage() {
  // 保留旧链接兼容，注册统一使用公共账号页的注册弹窗。
  return <Navigate to="/accounts/muse" replace />
}
