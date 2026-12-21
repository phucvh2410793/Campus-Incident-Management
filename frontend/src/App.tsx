import { useEffect, useState, type FormEvent } from 'react'
import { Activity, ArrowRight, Bell, CircleHelp, ClipboardList, FolderKanban, Inbox, LayoutDashboard, LogOut, Menu, Plus, ShieldCheck, X } from 'lucide-react'
import { demoClient, type DemoSession } from './api/demo-client.ts'
import { ReporterWorkspace } from './modern/ReporterWorkspace.tsx'
import { StaffWorkspace } from './modern/StaffWorkspace.tsx'
import { AdminWorkspace } from './modern/AdminWorkspace.tsx'
import { MOCK_USERS } from './mocks/mock-users.ts'
import { HealthPage } from './modern/HealthPage.tsx'
import './modern/modern.css'
import './modern/modern-extra.css'

export type Page = 'login' | 'reports' | 'create' | 'inbox' | 'overview' | 'queue' | 'staff_inbox' | 'admin' | 'health'
const paths: Record<Page, string> = { login: '/login', reports: '/reporter', create: '/reporter/new', inbox: '/reporter/inbox', overview: '/staff/dashboard', queue: '/staff', staff_inbox: '/staff/inbox', admin: '/admin', health: '/health' }
const incidentIdFromPath = (): string | null => {
  const m = location.pathname.match(/^\/(?:staff\/)?incidents\/([0-9a-fA-F-]+)$/)
  return m ? m[1] : null
}
const pageFromPath = (): Page => {
  if (/^\/staff\/incidents\/[0-9a-fA-F-]+$/.test(location.pathname)) return 'queue'
  if (/^\/incidents\/[0-9a-fA-F-]+$/.test(location.pathname)) return 'reports'
  return (Object.keys(paths) as Page[]).find(key => paths[key] === location.pathname) || 'login'
}

export function Brand() { return <span className="m-brand-mark" aria-hidden="true">CIM<span /></span> }
export function errorText(error: unknown) { const value = error as { error?: { message?: string }; message?: string }; return value?.error?.message || value?.message || 'Không thể hoàn tất thao tác. Vui lòng thử lại.' }

export default function App() {
  const [session, setSession] = useState<DemoSession | null>(() => demoClient.currentSession())
  const [restoring, setRestoring] = useState<boolean>(() => !demoClient.currentSession())
  const [page, setPage] = useState<Page>(pageFromPath)
  const [deepLinkIncidentId, setDeepLinkIncidentId] = useState<string | null>(incidentIdFromPath)
  const [unreadInbox, setUnreadInbox] = useState(0)
  const [email, setEmail] = useState('reporter@demo.invalid')
  const [password, setPassword] = useState('')
  const [demoMode, setDemoMode] = useState(false)
  const [loginError, setLoginError] = useState('')
  const [loggingIn, setLoggingIn] = useState(false)
  const [menuOpen, setMenuOpen] = useState(false)
  useEffect(() => { const pop = () => { setPage(pageFromPath()); setDeepLinkIncidentId(incidentIdFromPath()) }; addEventListener('popstate', pop); return () => removeEventListener('popstate', pop) }, [])
  useEffect(() => {
    let active = true
    if (session) { setRestoring(false); return }
    demoClient.restoreSession().then(restored => {
      if (!active) return
      if (restored) {
        setSession(restored)
        const current = pageFromPath()
        if (current === 'login') {
          const next: Page = restored.user.role === 'reporter' ? 'reports' : 'overview'
          history.replaceState({}, '', paths[next])
          setPage(next)
        }
      } else {
        const current = pageFromPath()
        if (current !== 'login' && current !== 'health') {
          history.replaceState({}, '', paths.login)
          setPage('login')
        }
      }
      setRestoring(false)
    })
    return () => { active = false }
  }, [])
  useEffect(() => {
    if (!session) return
    let active = true
    demoClient.getInboxUnreadCount().then(count => { if (active) setUnreadInbox(count) }).catch(() => {})
    return () => { active = false }
  }, [session, page])
  const go = (next: Page) => { history.pushState({}, '', paths[next]); setPage(next); setDeepLinkIncidentId(null); setMenuOpen(false); scrollTo(0, 0) }
  const openDeepLink = (incidentId: string, deepLink: string) => { history.pushState({}, '', deepLink || `/incidents/${incidentId}`); setDeepLinkIncidentId(incidentId); setPage('reports'); setMenuOpen(false); scrollTo(0, 0) }
  const openStaffDeepLink = (incidentId: string, deepLink: string) => { history.pushState({}, '', deepLink || `/staff/incidents/${incidentId}`); setDeepLinkIncidentId(incidentId); setPage('queue'); setMenuOpen(false); scrollTo(0, 0) }
  const login = async (event: FormEvent) => { event.preventDefault(); setLoggingIn(true); setLoginError(''); try { demoClient.setAdapterMode(demoMode ? 'mock' : 'real'); demoClient.setReporterAdapterMode(demoMode ? 'mock' : 'real'); const result = await demoClient.login(email, demoMode ? undefined : password); setSession(result); go(result.user.role === 'reporter' ? 'reports' : 'overview') } catch (error) { setLoginError(errorText(error)) } finally { setLoggingIn(false) } }
  const logout = async () => { await demoClient.logout(); setSession(null); setUnreadInbox(0); setDeepLinkIncidentId(null); go('login') }
  const isReporter = session?.user.role === 'reporter'
  const isAdmin = session?.user.role === 'administrator'
  const allowed = page === 'health' || (isReporter ? page === 'reports' || page === 'create' || page === 'inbox' : !!session && (page === 'overview' || page === 'queue' || page === 'staff_inbox' || (page === 'admin' && isAdmin)))
  const nav = isReporter
    ? [{ page: 'reports' as Page, label: 'Báo cáo của tôi', icon: ClipboardList }, { page: 'create' as Page, label: 'Tạo báo cáo', icon: Plus }, { page: 'inbox' as Page, label: unreadInbox > 0 ? `Hộp thư (${unreadInbox})` : 'Hộp thư thông báo', icon: Bell }]
    : [
        { page: 'overview' as Page, label: 'Tổng quan', icon: LayoutDashboard },
        { page: 'queue' as Page, label: 'Hàng đợi sự cố', icon: Inbox },
        { page: 'staff_inbox' as Page, label: unreadInbox > 0 ? `Hộp thư (${unreadInbox})` : 'Hộp thư thông báo', icon: Bell },
        ...(isAdmin ? [{ page: 'admin' as Page, label: 'Quản trị danh mục', icon: FolderKanban }] : []),
      ]

  if (restoring && page !== 'health') return <div className="m-empty"><h2>Đang khôi phục phiên đăng nhập…</h2><p>Vui lòng chờ trong giây lát.</p></div>
  if (page === 'login') return <div className="m-auth"><div className="m-auth-brand"><Brand /><strong>Campus Incident Management</strong></div><div className="m-auth-layout"><div className="m-auth-story"><span className="m-eyebrow">USTH · CAMPUS INCIDENT MANAGEMENT</span><h1>Một khuôn viên<br /><em>an toàn hơn</em><br />bắt đầu từ đây.</h1><p>Báo cáo sự cố, theo dõi tiến độ và phối hợp xử lý trong cùng một không gian rõ ràng.</p><div className="m-auth-flow"><span><b>01</b> Ghi nhận</span><span><b>02</b> Điều phối</span><span><b>03</b> Xử lý</span></div></div><form className="m-auth-card" onSubmit={login}><span className="m-auth-icon"><ShieldCheck size={23} /></span><span className="m-eyebrow">MÔI TRƯỜNG TRẢI NGHIỆM</span><h2>Chào mừng trở lại</h2><p>Đăng nhập bằng tài khoản được cấp để xem không gian làm việc tương ứng.</p>{import.meta.env.DEV && <label className="m-field">Môi trường đăng nhập<select aria-label="Môi trường đăng nhập" value={demoMode ? 'mock' : 'real'} onChange={e => { const mock = e.target.value === 'mock'; setDemoMode(mock); setPassword(''); setEmail(mock ? MOCK_USERS['user-reporter'].email : 'reporter@demo.invalid') }}><option value="real">API thật</option><option value="mock">Demo offline (dữ liệu giả)</option></select></label>}{demoMode && <label className="m-field">Tài khoản demo<select aria-label="Tài khoản demo" value={email} onChange={e => setEmail(e.target.value)}>{Object.values(MOCK_USERS).map(u => <option key={u.id} value={u.email}>{u.display_name} · {u.role}</option>)}</select></label>}<label className="m-field">Email<input type="email" value={email} onChange={event => setEmail(event.target.value)} required autoComplete="username" /></label><label className="m-field">Mật khẩu<input type="password" value={password} onChange={event => setPassword(event.target.value)} required={!demoMode} disabled={demoMode} autoComplete="current-password" /></label>{loginError && <p className="m-error" role="alert">{loginError}</p>}<button className="m-button primary wide" disabled={loggingIn}>{loggingIn ? 'Đang vào hệ thống…' : 'Vào hệ thống'}<ArrowRight size={18} /></button><small>{demoMode ? 'Demo offline dùng dữ liệu giả trong bộ nhớ, không ghi vào database.' : 'Phiên đăng nhập sẽ kết nối với API của hệ thống.'}</small></form></div><footer className="m-auth-footer">Campus Incident Management <span>© USTH</span></footer></div>

  return <div className="m-app"><aside className={`m-sidebar ${menuOpen ? 'open' : ''}`}><button className="m-sidebar-brand" onClick={() => go(isReporter ? 'reports' : 'overview')}><Brand /><span><strong>Campus Incident Management</strong><small>USTH · Quản lý sự cố</small></span></button><div className="m-sidebar-label">KHÔNG GIAN LÀM VIỆC</div><nav aria-label="Điều hướng chính">{nav.map(item => { const Icon = item.icon; return <button key={item.page} className={`m-nav-item ${page === item.page ? 'active' : ''}`} onClick={() => go(item.page)}><Icon size={19} />{item.label}</button> })}</nav><div className="m-sidebar-bottom"><div className="m-help"><CircleHelp size={18} /><span><strong>Cần hỗ trợ?</strong><small>Liên hệ bộ phận phụ trách của trường.</small></span></div><button className={`m-nav-item ${page === 'health' ? 'active' : ''}`} onClick={() => go('health')}><Activity size={19} />Trạng thái hệ thống</button><button className="m-nav-item danger" onClick={logout}><LogOut size={19} />Đăng xuất</button></div></aside><div className="m-content"><header className="m-topbar"><button className="m-menu" aria-label="Mở điều hướng" onClick={() => setMenuOpen(value => !value)}>{menuOpen ? <X size={22} /> : <Menu size={22} />}</button><span>Campus Incident Management <b>/</b> <strong>{page === 'reports' ? 'Báo cáo của tôi' : page === 'create' ? 'Tạo báo cáo' : page === 'inbox' || page === 'staff_inbox' ? 'Hộp thư thông báo' : page === 'overview' ? 'Tổng quan' : page === 'queue' ? 'Hàng đợi sự cố' : page === 'admin' ? 'Quản trị danh mục' : 'Trạng thái hệ thống'}</strong></span><div className="m-topbar-end"><span className="m-demo"><i /> Bản demo</span><span className="m-avatar" title={session?.user.display_name}>{session?.user.display_name.split(' ').slice(-2).map(word => word[0]).join('') || '?'}</span></div></header><main className="m-main">{!allowed ? <div className="m-empty"><h2>Không có quyền truy cập</h2><p>Hãy đăng nhập bằng vai trò phù hợp.</p><button className="m-button primary" onClick={() => go('login')}>Đến đăng nhập</button></div> : page === 'health' ? <HealthPage /> : isReporter ? <ReporterWorkspace page={page === 'create' ? 'create' : page === 'inbox' ? 'inbox' : 'reports'} initialIncidentId={deepLinkIncidentId} onClearDeepLink={() => setDeepLinkIncidentId(null)} onOpenIncident={openDeepLink} onUnreadChanged={setUnreadInbox} onCreate={() => go('create')} onBack={() => go('reports')} /> : page === 'admin' ? session && <AdminWorkspace user={session.user} /> : session && <StaffWorkspace page={page === 'queue' ? 'queue' : page === 'staff_inbox' ? 'inbox' : 'overview'} user={session.user} initialIncidentId={deepLinkIncidentId} onClearDeepLink={() => setDeepLinkIncidentId(null)} onOpenIncident={openStaffDeepLink} onUnreadChanged={setUnreadInbox} onQueue={() => go('queue')} />}</main><footer className="m-footer"><span>Campus Incident Management · USTH</span><span>Tiếp nhận rõ ràng. Xử lý kịp thời.</span></footer></div></div>
}
