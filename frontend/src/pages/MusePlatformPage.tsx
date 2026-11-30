import RegisterTaskPage from '@/pages/RegisterTaskPage'
import { Link } from 'react-router-dom'

export default function MusePlatformPage() {
  return <>
    <p><Link to="/accounts/muse">查看 Muse 账号</Link></p>
    <RegisterTaskPage initialPlatform="muse" />
  </>
}
