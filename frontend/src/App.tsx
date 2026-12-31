import { useEffect, useState, type FormEvent } from 'react'
import {
  Activity,
  ArrowRight,
  Bell,
  CircleHelp,
  ClipboardList,
  FolderKanban,
  Inbox,
  KeyRound,
  LayoutDashboard,
  LogOut,
  Menu,
  Plus,
  ShieldCheck,
  X,
} from 'lucide-react'
import { demoClient, type AccountSession, type DemoSession } from './api/demo-client.ts'
import { ReporterWorkspace } from './modern/ReporterWorkspace.tsx'
import { StaffWorkspace } from './modern/StaffWorkspace.tsx'
import { AdminWorkspace } from './modern/AdminWorkspace.tsx'
import { MOCK_USERS } from './mocks/mock-users.ts'
import { HealthPage } from './modern/HealthPage.tsx'
import { displayInitials, errorText } from './modern/ui-helpers.ts'
import './modern/modern.css'
import './modern/modern-extra.css'

export type Page =
  | 'login'
  | 'reports'
  | 'create'
  | 'inbox'
  | 'overview'
  | 'queue'
  | 'staff_inbox'
  | 'admin'
  | 'health'

const paths: Record<Page, string> = {
  login: '/login',
  reports: '/reporter',
  create: '/reporter/new',
  inbox: '/reporter/inbox',
  overview: '/staff/dashboard',
  queue: '/staff',
  staff_inbox: '/staff/inbox',
  admin: '/admin',
  health: '/health',
}

const incidentIdFromPath = (): string | null => {
  const m = location.pathname.match(/^\/(?:staff\/)?incidents\/([0-9a-fA-F-]+)$/)
  return m ? m[1] : null
}

const pageFromPath = (): Page => {
  if (/^\/staff\/incidents\/[0-9a-fA-F-]+$/.test(location.pathname)) return 'queue'
  if (/^\/incidents\/[0-9a-fA-F-]+$/.test(location.pathname)) return 'reports'
  return (Object.keys(paths) as Page[]).find((key) => paths[key] === location.pathname) || 'login'
}

export function Brand() {
  return (
    <span className="m-brand-mark" aria-hidden="true">
      CIM<span />
    </span>
  )
}

export default function App() {
  const [session, setSession] = useState<DemoSession | null>(() => demoClient.currentSession())
  const [restoring, setRestoring] = useState<boolean>(() => !demoClient.currentSession())
  const [page, setPage] = useState<Page>(pageFromPath)
  const [deepLinkIncidentId, setDeepLinkIncidentId] = useState<string | null>(incidentIdFromPath)
  const [unreadInbox, setUnreadInbox] = useState(0)
  const [email, setEmail] = useState(import.meta.env.DEV ? 'reporter@demo.invalid' : '')
  const [password, setPassword] = useState('')
  const [demoMode, setDemoMode] = useState(false)
  const [loginError, setLoginError] = useState('')
  const [loggingIn, setLoggingIn] = useState(false)
  const [menuOpen, setMenuOpen] = useState(false)

  // Password change modal state
  const [passwordModalOpen, setPasswordModalOpen] = useState(false)
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [passwordError, setPasswordError] = useState('')
  const [passwordSuccess, setPasswordSuccess] = useState('')
  const [accountSessions, setAccountSessions] = useState<AccountSession[] | null>(null)
  const [sessionError, setSessionError] = useState('')
  const [revoking, setRevoking] = useState<string | null>(null)
  const [changingPassword, setChangingPassword] = useState(false)

  useEffect(() => {
    const pop = () => {
      setPage(pageFromPath())
      setDeepLinkIncidentId(incidentIdFromPath())
    }
    addEventListener('popstate', pop)
    return () => removeEventListener('popstate', pop)
  }, [])

  useEffect(() => {
    if (!restoring) return
    let active = true
    demoClient.restoreSession().then((restored) => {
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
    return () => {
      active = false
    }
  }, [restoring])

  useEffect(() => {
    if (!session) return
    let active = true
    demoClient
      .getInboxUnreadCount()
      .then((count) => {
        if (active) setUnreadInbox(count)
      })
      .catch(() => {})
    return () => {
      active = false
    }
  }, [session, page])

  const go = (next: Page) => {
    history.pushState({}, '', paths[next])
    setPage(next)
    setDeepLinkIncidentId(null)
    setMenuOpen(false)
    scrollTo(0, 0)
  }

  const openDeepLink = (incidentId: string, deepLink: string) => {
    history.pushState({}, '', deepLink || `/incidents/${incidentId}`)
    setDeepLinkIncidentId(incidentId)
    setPage('reports')
    setMenuOpen(false)
    scrollTo(0, 0)
  }

  const openStaffDeepLink = (incidentId: string, deepLink: string) => {
    history.pushState({}, '', deepLink || `/staff/incidents/${incidentId}`)
    setDeepLinkIncidentId(incidentId)
    setPage('queue')
    setMenuOpen(false)
    scrollTo(0, 0)
  }

  const login = async (event: FormEvent) => {
    event.preventDefault()
    setLoggingIn(true)
    setLoginError('')
    try {
      demoClient.setAdapterMode(demoMode ? 'mock' : 'real')
      demoClient.setReporterAdapterMode(demoMode ? 'mock' : 'real')
      const result = await demoClient.login(email, demoMode ? undefined : password)
      setSession(result)
      setRestoring(false)
      go(result.user.role === 'reporter' ? 'reports' : 'overview')
    } catch (error) {
      setLoginError(errorText(error))
    } finally {
      setLoggingIn(false)
    }
  }

  const logout = async () => {
    await demoClient.logout()
    setSession(null)
    setUnreadInbox(0)
    setDeepLinkIncidentId(null)
    setPasswordModalOpen(false)
    go('login')
  }

  const refreshAccountSessions = async () => {
    setSessionError('')
    try {
      setAccountSessions(await demoClient.listSessions())
    } catch (err) {
      setSessionError(errorText(err))
    }
  }

  const revokeAccountSession = async (id: string) => {
    setSessionError('')
    setRevoking(id)
    try {
      await demoClient.revokeSession(id)
      setAccountSessions((items) => items?.filter((item) => item.id !== id) ?? null)
    } catch (err) {
      setSessionError(errorText(err))
    } finally {
      setRevoking(null)
    }
  }

  const submitChangePassword = async (event: FormEvent) => {
    event.preventDefault()
    setPasswordError('')
    setPasswordSuccess('')
    if (newPassword.length < 12) {
      setPasswordError('Mật khẩu mới phải có tối thiểu 12 ký tự.')
      return
    }
    if (newPassword !== confirmPassword) {
      setPasswordError('Mật khẩu xác nhận không khớp.')
      return
    }
    setChangingPassword(true)
    try {
      const updated = await demoClient.changePassword(currentPassword, newPassword)
      setSession(updated)
      setCurrentPassword('')
      setNewPassword('')
      setConfirmPassword('')
      setPasswordSuccess('Đã đổi mật khẩu thành công và thu hồi các phiên đăng nhập khác.')
      if (demoClient.getAdapterMode() === 'real') await refreshAccountSessions()
    } catch (err) {
      setPasswordError(errorText(err))
    } finally {
      setChangingPassword(false)
    }
  }

  const isReporter = session?.user.role === 'reporter'
  const isAdmin = session?.user.role === 'administrator'
  // All authenticated roles can submit and track their own incident reports (RolePolicy.report_incident)
  const allowed =
    page === 'health' ||
    (!!session &&
      (page === 'reports' ||
        page === 'create' ||
        page === 'inbox' ||
        (!isReporter &&
          (page === 'overview' || page === 'queue' || page === 'staff_inbox' || (page === 'admin' && isAdmin)))))

  const nav = isReporter
    ? [
        { page: 'reports' as Page, label: 'Báo cáo của tôi', icon: ClipboardList },
        { page: 'create' as Page, label: 'Tạo báo cáo', icon: Plus },
        {
          page: 'inbox' as Page,
          label: unreadInbox > 0 ? `Hộp thư thông báo (${unreadInbox})` : 'Hộp thư thông báo',
          icon: Bell,
        },
      ]
    : [
        { page: 'overview' as Page, label: 'Tổng quan', icon: LayoutDashboard },
        { page: 'queue' as Page, label: 'Hàng đợi sự cố', icon: Inbox },
        { page: 'create' as Page, label: 'Tạo báo cáo', icon: Plus },
        { page: 'reports' as Page, label: 'Báo cáo của tôi', icon: ClipboardList },
        {
          page: 'staff_inbox' as Page,
          label: unreadInbox > 0 ? `Hộp thư thông báo (${unreadInbox})` : 'Hộp thư thông báo',
          icon: Bell,
        },
        ...(isAdmin ? [{ page: 'admin' as Page, label: 'Quản trị hệ thống', icon: FolderKanban }] : []),
      ]

  const isReporterPage = page === 'reports' || page === 'create' || page === 'inbox'

  if (restoring && page !== 'health') {
    return (
      <div className="m-empty">
        <h2>Đang khôi phục phiên đăng nhập…</h2>
        <p>Vui lòng chờ trong giây lát.</p>
      </div>
    )
  }

  if (page === 'health' && !session) {
    return <main className="m-public-health">
      <button type="button" className="m-text-button" onClick={() => go('login')}>Về trang đăng nhập</button>
      <HealthPage />
    </main>
  }

  if (page === 'login') {
    return (
      <div className="m-auth">
        <div className="m-auth-brand">
          <Brand />
          <strong>Campus Incident Management</strong>
        </div>
        <div className="m-auth-layout">
          <div className="m-auth-story">
            <span className="m-eyebrow">USTH · CAMPUS INCIDENT MANAGEMENT</span>
            <h1>
              Một khuôn viên
              <br />
              <em>an toàn hơn</em>
              <br />
              bắt đầu từ đây.
            </h1>
            <p>Báo cáo sự cố, theo dõi tiến độ và phối hợp xử lý trong cùng một không gian rõ ràng.</p>
            <div className="m-auth-flow">
              <span>
                <b>01</b> Ghi nhận
              </span>
              <span>
                <b>02</b> Điều phối
              </span>
              <span>
                <b>03</b> Xử lý
              </span>
            </div>
          </div>
          <form className="m-auth-card" onSubmit={login}>
            <span className="m-auth-icon">
              <ShieldCheck size={23} />
            </span>
            <h2>Chào mừng trở lại</h2>
            <p>Đăng nhập bằng tài khoản được cấp để xem không gian làm việc tương ứng.</p>
            {import.meta.env.DEV && (
              <label className="m-field">
                Môi trường đăng nhập
                <select
                  aria-label="Môi trường đăng nhập"
                  value={demoMode ? 'mock' : 'real'}
                  onChange={(e) => {
                    const mock = e.target.value === 'mock'
                    setLoginError('')
                    setDemoMode(mock)
                    setPassword('')
                    setEmail(mock ? MOCK_USERS['user-reporter'].email : 'reporter@demo.invalid')
                  }}
                >
                  <option value="real">API thật</option>
                  <option value="mock">Demo offline (dữ liệu giả)</option>
                </select>
              </label>
            )}
            {demoMode && (
              <label className="m-field">
                Tài khoản demo
                <select
                  aria-label="Tài khoản demo"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                >
                  {Object.values(MOCK_USERS).map((u) => (
                    <option key={u.id} value={u.email}>
                      {u.display_name}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <label className="m-field">
              Email
              <input
                type="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                required
                autoComplete="username"
              />
            </label>
            <label className="m-field">
              Mật khẩu
              <input
                type="password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                required={!demoMode}
                disabled={demoMode}
                autoComplete="current-password"
              />
            </label>
            {loginError && (
              <p className="m-error" role="alert">
                {loginError}
              </p>
            )}
            <button className="m-button primary wide m-login-submit" disabled={loggingIn}>
              {loggingIn ? 'Đang vào hệ thống…' : 'Vào hệ thống'}
              <ArrowRight size={18} />
            </button>
            <small>
              {demoMode
                ? 'Demo offline dùng dữ liệu giả trong bộ nhớ, không ghi vào database.'
                : 'Phiên đăng nhập sẽ kết nối với API của hệ thống.'}
            </small>
          </form>
        </div>
        <footer className="m-auth-footer">
          Campus Incident Management <span>© USTH</span>
        </footer>
      </div>
    )
  }

  return (
    <div className="m-app">
      {menuOpen && <button type="button" className="m-menu-backdrop" aria-label="Đóng điều hướng"
        onClick={() => setMenuOpen(false)} />}
      <aside className={`m-sidebar ${menuOpen ? 'open' : ''}`}>
        <button
          className="m-sidebar-brand"
          onClick={() => go(isReporter ? 'reports' : 'overview')}
        >
          <Brand />
          <span>
            <strong>Campus Incident Management</strong>
            <small>USTH · Quản lý sự cố</small>
          </span>
        </button>
        <div className="m-sidebar-label">KHÔNG GIAN LÀM VIỆC</div>
        <nav aria-label="Điều hướng chính">
          {nav.map((item) => {
            const Icon = item.icon
            return (
              <button
                key={item.page}
                className={`m-nav-item ${page === item.page ? 'active' : ''}`}
                onClick={() => go(item.page)}
              >
                <Icon size={19} />
                {item.label}
              </button>
            )
          })}
        </nav>
        <div className="m-sidebar-bottom">
          <div className="m-help">
            <CircleHelp size={18} />
            <span>
              <strong>Cần hỗ trợ?</strong>
              <small>Liên hệ bộ phận phụ trách của trường.</small>
            </span>
          </div>
          {session && (
            <button
              className="m-nav-item"
              onClick={() => {
                setPasswordError('')
                setPasswordSuccess('')
                setPasswordModalOpen(true)
                setMenuOpen(false)
                setAccountSessions(null)
                if (demoClient.getAdapterMode() === 'real') void refreshAccountSessions()
              }}
            >
              <KeyRound size={19} />
              Bảo mật tài khoản
            </button>
          )}
          <button
            className={`m-nav-item ${page === 'health' ? 'active' : ''}`}
            onClick={() => go('health')}
          >
            <Activity size={19} />
            Trạng thái hệ thống
          </button>
          <button className="m-nav-item danger" onClick={logout}>
            <LogOut size={19} />
            Đăng xuất
          </button>
        </div>
      </aside>
      <div className="m-content">
        <header className="m-topbar">
          <button
            className="m-menu"
            aria-label="Mở điều hướng"
            onClick={() => setMenuOpen((value) => !value)}
          >
            {menuOpen ? <X size={22} /> : <Menu size={22} />}
          </button>
          <span>
            Campus Incident Management <b>/</b>{' '}
            <strong>
              {page === 'reports'
                ? 'Báo cáo của tôi'
                : page === 'create'
                  ? 'Tạo báo cáo'
                  : page === 'inbox' || page === 'staff_inbox'
                    ? 'Hộp thư thông báo'
                    : page === 'overview'
                      ? 'Tổng quan'
                      : page === 'queue'
                        ? 'Hàng đợi sự cố'
                        : page === 'admin'
                          ? 'Quản trị hệ thống'
                          : 'Trạng thái hệ thống'}
            </strong>
          </span>
          <div className="m-topbar-end">
            {import.meta.env.DEV && (
              <span className="m-demo">
                <i /> Bản demo
              </span>
            )}
            <span className="m-avatar" title={session?.user.display_name}>
              {displayInitials(session?.user.display_name)}
            </span>
          </div>
        </header>
        <main className="m-main">
          {!allowed ? (
            <div className="m-empty">
              <h2>Không có quyền truy cập</h2>
              <p>Hãy đăng nhập bằng vai trò phù hợp.</p>
              <button className="m-button primary" onClick={() => go('login')}>
                Đến đăng nhập
              </button>
            </div>
          ) : page === 'health' ? (
            <HealthPage />
          ) : isReporterPage ? (
            <ReporterWorkspace
              page={page === 'create' ? 'create' : page === 'inbox' ? 'inbox' : 'reports'}
              initialIncidentId={deepLinkIncidentId}
              onClearDeepLink={() => setDeepLinkIncidentId(null)}
              onOpenIncident={openDeepLink}
              onUnreadChanged={setUnreadInbox}
              onCreate={() => go('create')}
              onBack={() => go('reports')}
            />
          ) : page === 'admin' ? (
            session && <AdminWorkspace user={session.user} />
          ) : (
            session && (
              <StaffWorkspace
                page={page === 'queue' ? 'queue' : page === 'staff_inbox' ? 'inbox' : 'overview'}
                user={session.user}
                initialIncidentId={deepLinkIncidentId}
                onClearDeepLink={() => setDeepLinkIncidentId(null)}
                onOpenIncident={openStaffDeepLink}
                onUnreadChanged={setUnreadInbox}
                onQueue={() => go('queue')}
              />
            )
          )}
        </main>
        <footer className="m-footer">
          <span>Campus Incident Management · USTH</span>
          <span>Tiếp nhận rõ ràng. Xử lý kịp thời.</span>
        </footer>
      </div>

      {passwordModalOpen && (
        <div
          className="m-overlay"
          onKeyDown={(event) => { if (event.key === 'Escape') setPasswordModalOpen(false) }}
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) setPasswordModalOpen(false)
          }}
        >
          <aside className="m-detail-panel" role="dialog" aria-modal="true" aria-label="Đổi mật khẩu">
            <div className="m-panel-top">
              <span>BẢO MẬT TÀI KHOẢN</span>
              <button
                onClick={() => setPasswordModalOpen(false)}
                autoFocus
                aria-label="Đóng hộp thoại đổi mật khẩu"
                className="m-close-btn"
              >
                <X size={21} />
              </button>
            </div>
            <div className="m-panel-scroll">
              <h2>Đổi mật khẩu</h2>
              <p className="m-muted">
                Mật khẩu mới phải có tối thiểu 12 ký tự. Sau khi đổi, mọi phiên đăng nhập trên thiết bị khác sẽ tự động đăng xuất.
              </p>
              <form className="m-admin-form" onSubmit={submitChangePassword}>
                <label className="m-field">
                  <span>Mật khẩu hiện tại <b>*</b></span>
                  <input
                    type="password"
                    value={currentPassword}
                    onChange={(e) => setCurrentPassword(e.target.value)}
                    required
                    autoComplete="current-password"
                  />
                </label>
                <label className="m-field">
                  <span>Mật khẩu mới (tối thiểu 12 ký tự) <b>*</b></span>
                  <input
                    type="password"
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    minLength={12}
                    required
                    autoComplete="new-password"
                  />
                </label>
                <label className="m-field">
                  <span>Nhập lại mật khẩu mới <b>*</b></span>
                  <input
                    type="password"
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    minLength={12}
                    required
                    autoComplete="new-password"
                  />
                </label>
                {passwordError && (
                  <p className="m-error" role="alert">
                    {passwordError}
                  </p>
                )}
                {passwordSuccess && (
                  <div className="m-alert-box success" role="status">
                    {passwordSuccess}
                  </div>
                )}
                <button className="m-button primary wide" disabled={changingPassword}>
                  {changingPassword ? 'Đang cập nhật…' : 'Cập nhật mật khẩu'}
                </button>
              </form>
              {demoClient.getAdapterMode() === 'real' && (
                <section className="m-account-sessions" aria-labelledby="account-sessions-title">
                  <h3 id="account-sessions-title">Phiên đăng nhập</h3>
                  {sessionError && <p className="m-error" role="alert">{sessionError}</p>}
                  {!accountSessions && !sessionError && <p role="status">Đang tải phiên đăng nhập…</p>}
                  {accountSessions?.length === 0 && <p>Không có phiên đăng nhập đang hoạt động.</p>}
                  {accountSessions?.map((item) => (
                    <div className="m-session-card" key={item.id}>
                      <span>{item.is_current ? 'Phiên hiện tại' : 'Phiên khác'}</span>
                      <small>Đăng nhập lúc {new Date(item.created_at).toLocaleString('vi-VN')}</small>
                      {!item.is_current && (
                        <button type="button" className="m-button secondary" disabled={revoking !== null}
                          onClick={() => void revokeAccountSession(item.id)}>
                          {revoking === item.id ? 'Đang thu hồi…' : 'Thu hồi phiên'}
                        </button>
                      )}
                    </div>
                  ))}
                </section>
              )}
            </div>
          </aside>
        </div>
      )}
    </div>
  )
}
