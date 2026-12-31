import { HistoryDetails } from './HistoryDetails.tsx'
import { AttachmentList } from './AttachmentList.tsx'
import { CursorPager, INCIDENT_PAGE_SIZE } from './CursorPager.tsx'
import { useEffect, useState, type KeyboardEvent } from 'react'
import {
  Activity,
  AlertCircle,
  ArrowRight,
  Bell,
  CheckCircle2,
  ChevronRight,
  Clock3,
  Database,
  FileText,
  Inbox,
  MapPin,
  RefreshCw,
  Search,
  ShieldAlert,
  X,
} from 'lucide-react'
import type { UserSummary } from '../types/auth.ts'
import type {
  IncidentResponse,
  HistoryItem,
  Comment,
  AttachmentSummary,
  Status,
} from '../types/incident.ts'
import { demoClient } from '../api/demo-client.ts'
import {
  departmentName,
  handlerName,
  realDepartmentId,
  staffApiAdapter,
  type AdapterMode,
  type DashboardSummary,
  type StaffQueueParams,
} from '../api/staff-api-adapter.ts'
import type { ReporterFeedbackState } from '../api/reporter-experience-adapter.ts'
import type { CatalogCategory, CatalogDepartment, CatalogLocation } from '../api/admin-catalog-adapter.ts'
import { DEPARTMENTS } from '../mocks/mock-users.ts'
import { mockN7StaffRoleApi } from '../mocks/n7-role-mock-api.ts'
import { AutomationPanel } from './AutomationPanel.tsx'
import { ReporterInbox } from './ReporterInbox.tsx'
import {
  CategoryIcon,
  ErrorState,
  IncidentRow,
  Loading,
  Metric,
  PriorityPill,
  StatusPill,
} from './ReporterWorkspace.tsx'
import {
  decodeHtmlEntities,
  errorText,
  formatDate,
  formatHistoryAction,
  formatIncidentAnswer,
  formatSeverity,
  statusInfo,
} from './ui-helpers.ts'

export function StaffWorkspace({
  page,
  user,
  initialIncidentId,
  onClearDeepLink,
  onOpenIncident,
  onUnreadChanged,
  onQueue,
}: {
  page: 'overview' | 'queue' | 'inbox'
  user: UserSummary
  initialIncidentId?: string | null
  onClearDeepLink?: () => void
  onOpenIncident?: (incidentId: string, deepLink: string) => void
  onUnreadChanged?: (count: number) => void
  onQueue: () => void
}) {
  const [items, setItems] = useState<IncidentResponse[]>([])
  const [dashboard, setDashboard] = useState<DashboardSummary | null>(null)
  const [selected, setSelected] = useState<IncidentResponse | null>(null)
  const [revision, setRevision] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  const [cursors, setCursors] = useState<Array<string | undefined>>([undefined])
  const [nextCursor, setNextCursor] = useState<string | null>(null)
  const [status, setStatus] = useState<Status | 'all'>('all')
  const [categoryFilter, setCategoryFilter] = useState<string>('all')
  const [priorityFilter, setPriorityFilter] = useState<'all' | 'p1' | 'p2' | 'p3'>('all')
  const [handlerFilter, setHandlerFilter] = useState('')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [queueHandlers, setQueueHandlers] = useState<Array<{ id: string; display_name: string }>>([])
  const [scopeFilter, setScopeFilter] = useState<string>('all')
  const [catalogCategories, setCatalogCategories] = useState<CatalogCategory[]>([])
  const [catalogDepartments, setCatalogDepartments] = useState<CatalogDepartment[]>([])
  const [adapterMode, setAdapterMode] = useState<AdapterMode>(() => staffApiAdapter.getMode())
  const cursor = cursors.at(-1)
  const resetPage = () => setCursors([undefined])

  useEffect(() => {
    if (!initialIncidentId || page === 'inbox') return
    let active = true
    demoClient
      .getIncidentDetail(initialIncidentId)
      .then((detail) => {
        if (active) setSelected(detail)
      })
      .catch(() => {
        // Không tìm thấy hoặc ngoài phạm vi quyền sau chuyển bộ phận
      })
    return () => {
      active = false
    }
  }, [initialIncidentId, page])

  const refresh = () => {
    resetPage()
    setLoading(true)
    setRevision((value) => value + 1)
  }

  const toggleAdapterMode = () => {
    const nextMode: AdapterMode = adapterMode === 'real' ? 'mock' : 'real'
    demoClient.setAdapterMode(nextMode)
    setSelected(null)
    setAdapterMode(nextMode)
    resetPage()
    setLoading(true)
    setRevision((value) => value + 1)
  }

  const resetDemo = () => {
    demoClient.resetDemoData()
    setSelected(null)
    setSearch('')
    setStatus('all')
    setCategoryFilter('all')
    setPriorityFilter('all')
    setScopeFilter('all')
    setHandlerFilter('')
    setDateFrom('')
    setDateTo('')
    resetPage()
    setLoading(true)
    setRevision((value) => value + 1)
  }

  useEffect(() => {
    let active = true
    Promise.all([demoClient.getActiveCategories(), demoClient.getActiveDepartments()])
      .then(([cats, depts]) => {
        if (!active) return
        setCatalogCategories(cats)
        setCatalogDepartments(depts)
      })
      .catch(() => {
        // Giữ bộ lọc cơ bản nếu catalog chưa sẵn sàng
      })
    return () => {
      active = false
    }
  }, [revision, adapterMode])

  useEffect(() => {
    if (page === 'inbox') return
    let active = true
    const apiFilters: StaffQueueParams = {}
    if (page === 'queue') {
      if (search.trim()) apiFilters.search = search.trim()
      if (handlerFilter) apiFilters.handler_id = handlerFilter
      if (dateFrom) apiFilters.reported_from = dateFrom
      if (dateTo) apiFilters.reported_to = dateTo
      if (status !== 'all') apiFilters.status = status
      if (categoryFilter !== 'all') apiFilters.category = categoryFilter
      if (priorityFilter !== 'all') apiFilters.priority = priorityFilter
      if (scopeFilter === 'triage') {
        apiFilters.triage_required = true
      } else if (scopeFilter === 'overdue') {
        apiFilters.sla_state = 'overdue'
      } else if (scopeFilter === 'unassigned' || scopeFilter === 'awaiting_information') {
        apiFilters.queue = scopeFilter
      } else if (scopeFilter !== 'all' && user.role === 'administrator') {
        apiFilters.department_id = scopeFilter
      }
    }
    const load = async () => {
      if (page === 'queue') {
        const result = await demoClient.staffIncidentPage({ ...apiFilters, limit: INCIDENT_PAGE_SIZE, cursor })
        return { items: result.items, summary: null as DashboardSummary | null, next: result.next_cursor }
      }
      const summary = await demoClient.staffDashboardSummary()
      return { items: summary.urgent_items, summary, next: null }
    }
    load()
      .then((data) => {
        if (active) {
          setItems(data.items)
          setDashboard(data.summary)
          setNextCursor(data.next)
          setError('')
        }
      })
      .catch((err) => {
        if (active) setError(errorText(err))
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [revision, user.id, user.role, adapterMode, page, status, categoryFilter, priorityFilter, scopeFilter, handlerFilter, dateFrom, dateTo, cursor, search])

  useEffect(() => {
    let active = true
    const departmentIds = user.role === 'administrator'
      ? catalogDepartments.map((item) => item.id)
      : user.department_id
        ? [user.department_id]
        : []
    Promise.allSettled(departmentIds.map((id) => staffApiAdapter.getAssignableHandlers(id)))
      .then((results) => {
        if (!active) return
        const collected = results.flatMap((r) => (r.status === 'fulfilled' ? r.value : []))
        setQueueHandlers(collected)
      })
      .catch(() => {
        if (active) setQueueHandlers([])
      })
    return () => {
      active = false
    }
  }, [catalogDepartments, user.role, user.department_id, adapterMode])

  const totalCount = dashboard?.total ?? 0
  const unacknowledgedCount = dashboard?.unacknowledged ?? 0
  const awaitingInfoCount = dashboard?.awaiting_information ?? 0
  const overdueCount = dashboard?.overdue ?? 0
  const workingCount = dashboard?.in_progress ?? 0
  const doneCount = dashboard?.resolved_or_closed ?? 0
  const urgent = dashboard?.urgent_items ?? []

  if (page === 'inbox') {
    return (
      <ReporterInbox
        onOpenIncident={(incidentId, deepLink) => {
          onOpenIncident?.(incidentId, deepLink)
        }}
        onUnreadChanged={onUnreadChanged}
      />
    )
  }

  return (
    <>
      <section className="m-page-heading">
        <div>
          <span className="m-eyebrow">KHÔNG GIAN ĐIỀU PHỐI · {user.display_name}</span>
          <h1>{page === 'overview' ? 'Tổng quan vận hành' : 'Hàng đợi sự cố'}</h1>
          <p>
            {page === 'overview'
              ? 'Kỳ dữ liệu: Toàn bộ hồ sơ đang mở trong phạm vi quyền hạn.'
              : 'Tìm, lọc theo danh mục, bộ phận, người xử lý, ngày và mở từng sự cố để xử lý.'}
          </p>
        </div>
        <div className="m-heading-actions">
          {import.meta.env.DEV && <button
            type="button"
            className={`m-adapter-toggle ${adapterMode === 'real' ? 'real' : 'mock'}`}
            onClick={toggleAdapterMode}
            title="Bấm để chuyển đổi giữa kết nối API Thật và Mock Adapter"
            aria-label={`Chế độ kết nối hiện tại: ${adapterMode === 'real' ? 'API Thật' : 'Mock Adapter'}`}
          >
            <Database size={15} />
            <span>Nguồn: {adapterMode === 'real' ? 'API Thật (DB)' : 'Mock Adapter'}</span>
          </button>}
          {import.meta.env.DEV && adapterMode === 'mock' && (
            <button
              type="button"
              className="m-button secondary"
              onClick={resetDemo}
              title="Đặt lại toàn bộ dữ liệu demo mẫu về trạng thái ban đầu"
            >
              Đặt lại demo
            </button>
          )}
          <button className="m-button secondary" onClick={refresh}>
            <RefreshCw size={17} /> Làm mới
          </button>
        </div>
      </section>


      {loading ? (
        <Loading />
      ) : error ? (
        <ErrorState message={error} retry={refresh} />
      ) : page === 'overview' ? (
        <>
          <section className="m-metrics four">
            <Metric
              label="Chưa tiếp nhận"
              value={unacknowledgedCount}
              note={`Trong tổng ${totalCount} hồ sơ thuộc phạm vi`}
              icon={FileText}
            />
            <Metric
              label="Chờ bổ sung"
              value={awaitingInfoCount}
              note="Đang chờ người báo trả lời"
              icon={AlertCircle}
            />
            <Metric
              label="Quá hạn SLA"
              value={overdueCount}
              note="Đã quá hạn mà chưa tiếp nhận"
              icon={Clock3}
            />
            <Metric
              label="Đang xử lý / Hoàn tất"
              value={workingCount}
              note={`${doneCount} đã giải quyết hoặc đóng`}
              icon={CheckCircle2}
            />
          </section>

          <div className="m-overview-grid">
            <section className="m-section">
              <div className="m-section-heading">
                <div>
                  <span className="m-eyebrow">ƯU TIÊN HÔM NAY</span>
                  <h2>Cần chú ý trước</h2>
                </div>
                <button className="m-text-button" onClick={onQueue}>
                  Xem hàng đợi <ArrowRight size={17} />
                </button>
              </div>
              {urgent.length ? (
                <div className="m-incident-list">
                  {urgent.slice(0, 6).map((item) => (
                    <IncidentRow key={item.id} item={item} onClick={() => setSelected(item)} />
                  ))}
                </div>
              ) : (
                <div className="m-empty compact">
                  <CheckCircle2 size={31} />
                  <h3>Chưa có sự cố khẩn</h3>
                  <p>Các báo cáo trong phạm vi của bạn đang được theo dõi và xử lý đúng tiến độ.</p>
                </div>
              )}
            </section>

            <aside className="m-overview-side">
              <div className="m-side-card">
                <span className="m-side-icon">
                  <Activity size={22} />
                </span>
                <h3>Tiến độ xử lý</h3>
                <p>Phân bổ sự cố theo trạng thái hiện tại.</p>
                <div className="m-progress">
                  <span
                    style={{
                      width: `${totalCount ? (workingCount / totalCount) * 100 : 0}%`,
                    }}
                  />
                </div>
                <div className="m-progress-caption">
                  <span>Đang xử lý</span>
                  <strong>
                    {workingCount} / {totalCount}
                  </strong>
                </div>
              </div>

              <div className="m-side-card muted">
                <span className="m-side-icon">
                  <Bell size={22} />
                </span>
                <h3>Ưu tiên phản hồi & SLA</h3>
                <p>
                  Mở một sự cố để xem hạn tiếp nhận (P1: 15p, P2: 2h, P3: 8h), lịch sử và thao tác được
                  phép theo vai trò.
                </p>
              </div>
            </aside>
          </div>
          {['administrator', 'department_manager'].includes(user.role) && <AutomationPanel key={adapterMode} user={user} revision={revision} />}
        </>
      ) : (
        <section className="m-section">
          <div className="m-section-heading">
            <div>
              <h2>Danh sách sự cố</h2>
              <p>{items.length} kết quả trên trang này</p>
            </div>
          </div>
          <div className="m-toolbar m-staff-filters">
            <label className="m-search">
              <Search size={18} />
              <input
                value={search}
                maxLength={160}
                onChange={(event) => { setLoading(true); resetPage(); setSearch(event.target.value) }}
                placeholder="Tìm tiêu đề, vị trí hoặc mã sự cố"
              />
            </label>
            <select
              aria-label="Lọc theo danh mục"
              value={categoryFilter}
              onChange={(event) => {
                setLoading(true)
                resetPage()
                setCategoryFilter(event.target.value)
              }}
            >
              <option value="all">Tất cả danh mục</option>
              {catalogCategories.map((cat) => (
                <option key={cat.code} value={cat.code}>
                  {cat.name}
                </option>
              ))}
            </select>
            <select
              aria-label="Lọc theo trạng thái"
              value={status}
              onChange={(event) => {
                setLoading(true)
                resetPage()
                setStatus(event.target.value as Status | 'all')
              }}
            >
              <option value="all">Tất cả trạng thái</option>
              {Object.entries(statusInfo).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
            <select
              aria-label="Lọc theo mức ưu tiên"
              value={priorityFilter}
              onChange={(event) => {
                setLoading(true)
                resetPage()
                setPriorityFilter(event.target.value as 'all' | 'p1' | 'p2' | 'p3')
              }}
            >
              <option value="all">Tất cả ưu tiên</option>
              <option value="p1">P1 - Khẩn cấp</option>
              <option value="p2">P2 - Cao</option>
              <option value="p3">P3 - Tiêu chuẩn</option>
            </select>
            <select
              aria-label="Lọc theo hàng đợi và phạm vi bộ phận"
              value={scopeFilter}
              onChange={(event) => {
                setLoading(true)
                resetPage()
                setScopeFilter(event.target.value)
              }}
            >
              <option value="all">
                {user.role === 'administrator' ? 'Tất cả bộ phận' : 'Phạm vi bộ phận của tôi'}
              </option>
              <option value="triage">Hàng đợi chung (Chờ phân loại)</option>
              <option value="awaiting_information">Chờ người báo bổ sung</option>
              <option value="overdue">Quá hạn tiếp nhận</option>
              <option value="unassigned">Chưa giao nhân viên</option>
              {user.role === 'administrator' &&
                catalogDepartments.map((dept) => (
                  <option key={dept.id} value={dept.id}>
                    {dept.name}
                  </option>
                ))}
            </select>
            <select aria-label="Lọc theo người xử lý" value={handlerFilter} onChange={event => { setLoading(true); resetPage(); setHandlerFilter(event.target.value) }}>
              <option value="">Tất cả người xử lý</option>
              {queueHandlers.map(item => <option key={item.id} value={item.id}>{item.display_name}</option>)}
            </select>
            <label className="m-staff-date">Từ ngày (UTC) <input type="date" value={dateFrom} max={dateTo || undefined} onChange={event => { setLoading(true); resetPage(); setDateFrom(event.target.value) }} /></label>
            <label className="m-staff-date">Đến ngày (UTC) <input type="date" value={dateTo} min={dateFrom || undefined} onChange={event => { setLoading(true); resetPage(); setDateTo(event.target.value) }} /></label>
          </div>
          {items.length ? (
            <div className="m-incident-list">
              {items.map((item) => (
                <IncidentRow key={item.id} item={item} onClick={() => setSelected(item)} />
              ))}
            </div>
          ) : (
            <div className="m-empty">
              <Inbox size={31} />
              <h3>Không tìm thấy sự cố</h3>
              <p>Thử thay đổi từ khóa hoặc trạng thái lọc.</p>
            </div>
          )}
          <CursorPager page={cursors.length} hasNext={Boolean(nextCursor)}
            onPrevious={() => { setLoading(true); setCursors(cursors.slice(0, -1)) }}
            onNext={() => { if (nextCursor) { setLoading(true); setCursors([...cursors, nextCursor]) } }} />
        </section>
      )}

      {selected && (
        <StaffDetail
          item={selected}
          user={user}
          catalogDepartments={catalogDepartments}
          knownHandlers={queueHandlers}
          onClose={() => {
            setSelected(null)
            onClearDeepLink?.()
          }}
          onChanged={() => {
            setSelected(null)
            onClearDeepLink?.()
            refresh()
          }}
        />
      )}
    </>
  )
}

type Action =
  | 'assign'
  | 'triage'
  | 'priority'
  | 'resolve'
  | 'close'
  | 'reopen'
  | 'disposition'
  | 'correct_location'

function ActionChoice({ label, onClick }: { label: string; onClick: () => void }) {
  return (
    <button className="m-action-choice" onClick={onClick}>
      <FileText size={19} />
      {label}
      <ChevronRight size={17} />
    </button>
  )
}

function StaffDetail({
  item,
  user,
  catalogDepartments,
  knownHandlers,
  onClose,
  onChanged,
}: {
  item: IncidentResponse
  user: UserSummary
  catalogDepartments: CatalogDepartment[]
  knownHandlers: Array<{ id: string; display_name: string }>
  onClose: () => void
  onChanged: () => void
}) {
  const [feedback, setFeedback] = useState<ReporterFeedbackState | null>(null)
  const [informationPrompt, setInformationPrompt] = useState('')
  const [detail, setDetail] = useState<IncidentResponse | null>(null)
  const [history, setHistory] = useState<HistoryItem[]>([])
  const [comments, setComments] = useState<Comment[]>([])
  const [attachments, setAttachments] = useState<AttachmentSummary[]>([])
  const [tab, setTab] = useState<'info' | 'updates' | 'actions'>('info')
  const [revision, setRevision] = useState(0)
  const [error, setError] = useState('')
  const [conflictNotice, setConflictNotice] = useState('')
  const [forbiddenNotice, setForbiddenNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [action, setAction] = useState<Action | null>(null)

  const assignableDepartments: Array<{ id: string; name: string }> =
    catalogDepartments.length > 0
      ? catalogDepartments
          .filter(
            (d) =>
              d.is_active &&
              d.id !== realDepartmentId('dept-triage') &&
              d.name.toLowerCase() !== 'hàng đợi phân loại thủ công'
          )
          .map((d) => ({ id: d.id, name: d.name }))
      : Object.values(DEPARTMENTS)
          .filter((value) => value.id !== 'dept-triage')
          .map((value) => ({
            id: staffApiAdapter.getMode() === 'real' ? realDepartmentId(value.id) : value.id,
            name: value.name,
          }))

  const defaultDeptId =
    item.department_id &&
    assignableDepartments.some((d) => d.id === item.department_id)
      ? item.department_id
      : assignableDepartments[0]?.id ||
        (staffApiAdapter.getMode() === 'real' ? realDepartmentId('dept-csvc') : 'dept-csvc')

  // Form states - Bảo lưu 100% dữ liệu người dùng khi gặp lỗi 403 / 409
  const [reason, setReason] = useState('')
  const [resolution, setResolution] = useState('')
  const [department, setDepartment] = useState(defaultDeptId)
  const [handler, setHandler] = useState('')
  const [priority, setPriority] = useState<'p1' | 'p2' | 'p3'>(item.priority || 'p2')
  const [severity, setSeverity] = useState<'low' | 'medium' | 'high' | 'critical'>(
    item.severity || 'medium'
  )
  const [disposition, setDisposition] = useState<'invalid' | 'duplicate'>('invalid')
  const [duplicateId, setDuplicateId] = useState('')
  const [correctBuilding, setCorrectBuilding] = useState(item.building || '')
  const [correctLocationId, setCorrectLocationId] = useState(item.location_id ?? '')
  const [correctionLocations, setCorrectionLocations] = useState<CatalogLocation[]>([])
  const [correctLocationDetail, setCorrectLocationDetail] = useState(item.location_detail || '')
  const [comment, setComment] = useState('')
  const [visibility, setVisibility] = useState<'public' | 'internal'>('public')
  const usesLocationCatalog = (detail?.location_status ?? item.location_status) != null

  useEffect(() => {
    if (action !== 'correct_location' || !usesLocationCatalog) return
    let active = true
    demoClient.getActiveLocations()
      .then((locations) => { if (active) setCorrectionLocations(locations) })
      .catch((err) => { if (active) setError(errorText(err)) })
    return () => { active = false }
  }, [action, usesLocationCatalog])

  // Bàn phím: Hỗ trợ phím Escape để đóng drawer nhanh
  useEffect(() => {
    const handleKeyDown = (e: globalThis.KeyboardEvent) => {
      if (e.key === 'Escape') {
        onClose()
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [onClose])

  // Chuyển Tab qua phím mũi tên trái/phải WAI-ARIA
  const tabs = ['info', 'updates', 'actions'] as const
  const handleTabKeyDown = (
    e: KeyboardEvent<HTMLButtonElement>,
    currentTab: 'info' | 'updates' | 'actions'
  ) => {
    const idx = tabs.indexOf(currentTab)
    if (e.key === 'ArrowRight') {
      const nextTab = tabs[(idx + 1) % tabs.length]
      setTab(nextTab)
    } else if (e.key === 'ArrowLeft') {
      const prevTab = tabs[(idx - 1 + tabs.length) % tabs.length]
      setTab(prevTab)
    }
  }

  useEffect(() => {
    let active = true
    Promise.all([
      demoClient.getIncidentDetail(item.id),
      demoClient.getIncidentHistory(item.id),
      demoClient.getIncidentComments(item.id),
      demoClient.getIncidentAttachments(item.id),
      demoClient.getReporterFeedback(item.id),
    ])
      .then(([d, h, c, a, f]) => {
        if (active) {
          setDetail(d)
          setHistory(h)
          setComments(c)
          setAttachments(a)
          setFeedback(f)
          setError('')
        }
      })
      .catch((err) => {
        if (active) setError(errorText(err))
      })
    return () => {
      active = false
    }
  }, [item.id, revision])

  const current = detail || item
  const permissions = detail ? mockN7StaffRoleApi.getPermissionMatrix(detail, user) : null
  const manager = !!permissions && (permissions.isAdmin || permissions.isDepartmentManager)
  const [handlers, setHandlers] = useState<Array<{ id: string; display_name: string }>>([])
  useEffect(() => {
    if (action !== 'assign') return
    let active = true
    staffApiAdapter.getAssignableHandlers(department)
      .then(data => { if (active) setHandlers(data) })
      .catch(err => { if (active) { setHandlers([]); setError(errorText(err)) } })
    return () => { active = false }
  }, [department, action])

  const run = async (work: () => Promise<unknown>) => {
    if (busy) return
    setBusy(true)
    setError('')
    setConflictNotice('')
    setForbiddenNotice('')
    try {
      await work()
      onChanged()
    } catch (err: unknown) {
      const errObj = err as { error?: { code?: string; message?: string }; message?: string }
      const code = errObj.error?.code
      if (code === 'version_conflict') {
        // N7-W09: Bảo lưu dữ liệu nhập và cập nhật version mới nhất
        setConflictNotice(
          'Xung đột phiên bản: Sự cố vừa được người khác cập nhật. Bản mới nhất đã được tải về, nội dung bạn vừa nhập được bảo lưu. Vui lòng bấm xác nhận lại.'
        )
        setRevision((value) => value + 1)
      } else if (code === 'forbidden') {
        // N7-W09: Bắt lỗi 403 Forbidden bảo lưu dữ liệu nhập
        setForbiddenNotice(
          'Quyền truy cập bị từ chối: Tài khoản của bạn không có quyền thực hiện thao tác này đối với sự cố hiện tại.'
        )
      } else {
        setError(errorText(err))
      }
    } finally {
      setBusy(false)
    }
  }

  const perform = () => {
    if (!detail || !action) return
    const version = detail.version
    run(async () => {
      if (action === 'assign') {
        await demoClient.assignIncident(detail.id, {
          expected_version: version,
          department_id: department,
          handler_id: handler || null,
          reason: reason.trim(),
        })
      } else if (action === 'triage') {
        await demoClient.triageIncident(detail.id, {
          expected_version: version,
          department_id: department,
          priority,
          severity,
          reason: reason.trim(),
        })
      } else if (action === 'priority') {
        await demoClient.adjustPriority(detail.id, {
          expected_version: version,
          priority,
          reason: reason.trim(),
        })
      } else if (action === 'resolve') {
        await demoClient.resolveIncident(detail.id, {
          expected_version: version,
          resolution: resolution.trim(),
        })
      } else if (action === 'close') {
        await demoClient.closeIncident(detail.id, {
          expected_version: version,
          reason: reason.trim(),
        })
      } else if (action === 'reopen') {
        await demoClient.reopenIncident(detail.id, {
          expected_version: version,
          reason: reason.trim(),
        })
      } else if (action === 'correct_location') {
        await demoClient.correctIncidentLocation(detail.id, {
          expected_version: version,
          ...(usesLocationCatalog ? { location_id: correctLocationId } : { building: correctBuilding.trim() }),
          location_detail: correctLocationDetail.trim() || null,
          reason: reason.trim(),
        })
      } else {
        await demoClient.dispositionIncident(detail.id, {
          expected_version: version,
          kind: disposition,
          reason: reason.trim(),
          duplicate_of_id: disposition === 'duplicate' ? duplicateId.trim() : null,
        })
      }
    })
  }

  const sendComment = () => {
    if (!detail || !comment.trim()) return
    run(async () => {
      await demoClient.addComment(detail.id, {
        body: comment.trim(),
        visibility,
        expected_version: detail.version,
      })
      setComment('')
    })
  }

  return (
    <div
      className="m-overlay"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <aside
        className="m-detail-panel"
        role="dialog"
        aria-modal="true"
        aria-label={`Chi tiết sự cố #${item.id.slice(0, 8)}`}
      >
        <div className="m-panel-top">
          <span>
            CHI TIẾT SỰ CỐ · #{item.id.slice(0, 8)} (v{current.version})
          </span>
          <button onClick={onClose} aria-label="Đóng bảng chi tiết" className="m-close-btn">
            <X size={21} />
          </button>
        </div>

        <div className="m-panel-heading">
          <CategoryIcon category={item.category} />
          <h2>{current.title}</h2>
          <div>
            <StatusPill status={current.status} />
            <PriorityPill priority={current.priority} triage={current.triage_required} />
          </div>
        </div>

        <div className="m-panel-tabs" role="tablist" aria-label="Các mục thông tin sự cố">
          <button
            role="tab"
            aria-selected={tab === 'info'}
            tabIndex={tab === 'info' ? 0 : -1}
            className={tab === 'info' ? 'active' : ''}
            onClick={() => setTab('info')}
            onKeyDown={(e) => handleTabKeyDown(e, 'info')}
          >
            Thông tin
          </button>
          <button
            role="tab"
            aria-selected={tab === 'updates'}
            tabIndex={tab === 'updates' ? 0 : -1}
            className={tab === 'updates' ? 'active' : ''}
            onClick={() => setTab('updates')}
            onKeyDown={(e) => handleTabKeyDown(e, 'updates')}
          >
            Cập nhật ({history.length + comments.length})
          </button>
          <button
            role="tab"
            aria-selected={tab === 'actions'}
            tabIndex={tab === 'actions' ? 0 : -1}
            className={tab === 'actions' ? 'active' : ''}
            onClick={() => setTab('actions')}
            onKeyDown={(e) => handleTabKeyDown(e, 'actions')}
          >
            Xử lý quy trình
          </button>
        </div>

        <div className="m-panel-scroll">
          {error && (
            <p className="m-error" role="alert">
              {error}
            </p>
          )}

          {conflictNotice && (
            <div className="m-alert-box conflict" role="alert">
              <AlertCircle size={18} style={{ float: 'left', marginRight: '8px' }} />
              <strong>Xung đột phiên bản (OCC 409):</strong>
              <p style={{ margin: '4px 0 0' }}>{conflictNotice}</p>
            </div>
          )}

          {forbiddenNotice && (
            <div className="m-alert-box forbidden" role="alert">
              <ShieldAlert size={18} style={{ float: 'left', marginRight: '8px' }} />
              <strong>Từ chối truy cập (403 Forbidden):</strong>
              <p style={{ margin: '4px 0 0' }}>{forbiddenNotice}</p>
            </div>
          )}

          {!detail ? (
            <Loading />
          ) : tab === 'info' ? (
            <>
              <div className="m-detail-grid">
                <div>
                  <span>Vị trí sự cố</span>
                  <strong>
                    <MapPin size={16} /> {detail.building}
                    {detail.location_detail && ` · ${detail.location_detail}`}
                  </strong>
                </div>
                <div>
                  <span>Ngày báo cáo</span>
                  <strong>{formatDate(detail.reported_at)}</strong>
                </div>
                <div>
                  <span>Bộ phận phụ trách</span>
                  <strong>
                    {detail.department_name ||
                      (detail.department_id
                        ? catalogDepartments.find((d) => d.id === detail.department_id)?.name ||
                          departmentName(detail.department_id)
                        : 'Chưa phân công')}
                  </strong>
                </div>
                <div>
                  <span>Nhân viên xử lý</span>
                  <strong>
                    {detail.assigned_handler_name ||
                      (detail.assigned_handler_id
                        ? knownHandlers.find((h) => h.id === detail.assigned_handler_id)
                            ?.display_name || handlerName(detail.assigned_handler_id)
                        : 'Chưa chỉ định')}
                  </strong>
                </div>
                <div>
                  <span>Định mức SLA</span>
                  <strong>
                    {detail.triage_required
                      ? 'Chờ phân loại thủ công (15 phút)'
                      : detail.priority === 'p1'
                      ? 'Khẩn cấp (15 phút)'
                      : detail.priority === 'p2'
                      ? 'Cao (2 giờ)'
                      : 'Tiêu chuẩn (8 giờ)'}
                  </strong>
                </div>
                <div>
                  <span>Người đang chờ hành động</span>
                  <strong>
                    {feedback?.info_requests.some((r) => r.status === 'open')
                      ? 'Người báo cáo (cần bổ sung thông tin)'
                      : detail.triage_required
                      ? 'Quản lý (phân loại thủ công)'
                      : detail.status === 'assigned'
                      ? 'Nhân viên xử lý (xác nhận tiếp nhận)'
                      : detail.status === 'in_progress'
                      ? 'Nhân viên xử lý (hoàn tất khắc phục)'
                      : detail.status === 'resolved'
                      ? 'Người báo cáo xác nhận / Quản lý đóng hồ sơ'
                      : 'Đã hoàn tất'}
                  </strong>
                </div>
                <div>
                  <span>Hạn SLA tiếp nhận</span>
                  <strong>{formatDate(detail.acknowledgment_deadline_at)}</strong>
                </div>
                <div>
                  <span>Lý do phân loại</span>
                  <strong>
                    {detail.rule_evaluation?.reason ||
                      (detail.triage_required
                        ? 'Chờ đánh giá thủ công'
                        : 'Phân loại theo quy tắc hệ thống')}
                  </strong>
                </div>
                <div><span>Mức độ nghiêm trọng</span><strong>{formatSeverity(detail.severity)}</strong></div>
                <div><span>Thời điểm quan sát</span><strong>{formatDate(detail.observed_at)}</strong></div>
                <div>
                  <span>Phiên bản dữ liệu</span>
                  <strong>Phiên bản #{detail.version}</strong>
                </div>
              </div>

              <h3>Mô tả sự cố</h3>
              <p className="m-detail-text">{detail.description}</p>

              <h3>Thông tin theo loại sự cố</h3>
              <div className="m-answer-list">
                {Object.entries(detail.answers).map(([key, value]) => (
                  <div key={key}>
                    <span>
                      {(
                        {
                          leak_amount: 'Mức rò',
                          near_electricity: 'Gần điện',
                          slip_risk: 'Nguy cơ trơn trượt',
                          exposed_wire: 'Dây điện hở',
                          smoke_or_sparks: 'Khói / tia lửa',
                          equipment: 'Thiết bị',
                          interaction: 'Tương tác',
                          channel: 'Kênh nhận',
                          sender_text: 'Người gửi',
                        } as Record<string, string>
                      )[key] || key}
                    </span>
                    <strong>{formatIncidentAnswer(value)}</strong>
                  </div>
                ))}
              </div>

              <h3>Tệp đính kèm ({attachments.length})</h3>
              {attachments.length ? (
                <AttachmentList incidentId={detail.id} files={attachments} />
              ) : (
                <p className="m-muted">Chưa có tệp đính kèm nào được tải lên.</p>
              )}
            </>
          ) : tab === 'updates' ? (
            <>
              <h3>Lịch sử cập nhật</h3>
              {history.length ? (
                <div className="m-timeline">
                  {history.map((entry) => (
                    <div key={entry.id}>
                      <i />
                      <strong>{formatHistoryAction(entry.action)}</strong><HistoryDetails entry={entry} />
                      <small>
                        {entry.actor_display_name} · {formatDate(entry.created_at)}
                      </small>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="m-muted">Chưa có cập nhật lịch sử.</p>
              )}

              {comments.length > 0 && (
                <>
                  <h3>Trao đổi ({comments.length})</h3>
                  <div className="m-comments">
                    {comments.map((entry) => (
                      <div key={entry.id}>
                        <strong>{entry.author_name}</strong>
                        <small>
                          {formatDate(entry.created_at)} ·{' '}
                          {entry.visibility === 'internal' ? 'Ghi chú nội bộ' : 'Công khai'}
                        </small>
                        <p>{decodeHtmlEntities(entry.body)}</p>
                      </div>
                    ))}
                  </div>
                </>
              )}

              {permissions?.canAddPublicComments && (
                <div className="m-comment">
                  <label className="m-field">
                    Gửi cập nhật trao đổi
                    <textarea
                      value={comment}
                      onChange={(event) => setComment(event.target.value)}
                      rows={3}
                      placeholder="Nhập nội dung trao đổi hoặc cập nhật tiến độ…"
                    />
                  </label>
                  {permissions.canAddInternalNotes && (
                    <select
                      aria-label="Phạm vi hiển thị trao đổi"
                      value={visibility}
                      onChange={(event) =>
                        setVisibility(event.target.value as typeof visibility)
                      }
                    >
                      <option value="public">Người báo cáo có thể xem</option>
                      <option value="internal">Chỉ nhân viên nội bộ</option>
                    </select>
                  )}
                  <button
                    className="m-button primary"
                    disabled={busy || !comment.trim()}
                    onClick={sendComment}
                  >
                    Gửi cập nhật
                  </button>
                </div>
              )}
            </>
          ) : (
            <>
              <h3>Thao tác với sự cố</h3>
              <p className="m-muted">
                Chỉ hiển thị các hành động phù hợp với vai trò của bạn và trạng thái hiện tại của sự
                cố.
              </p>

              {feedback?.info_requests.map(request => (
                <div className="m-feedback-card" key={request.id}>
                  <strong>{request.prompt}</strong>
                  <p>{request.reply_text || 'Đang chờ người báo trả lời'}</p>
                </div>
              ))}
              {feedback && feedback.resolution_confirmation.status !== 'pending' && (
                <div className="m-timeline">
                  <strong>{feedback.resolution_confirmation.status === 'confirmed' ? 'Người báo đã xác nhận' : 'Người báo chưa đồng ý'}</strong>
                  {feedback.resolution_confirmation.note && <p>{feedback.resolution_confirmation.note}</p>}
                </div>
              )}
              {detail && !['resolved', 'closed'].includes(detail.status) &&
                (manager || detail.assigned_handler_id === user.id) && (
                  <div className="m-field">
                    <label htmlFor="information-prompt">Yêu cầu người báo bổ sung thông tin</label>
                    <textarea id="information-prompt" value={informationPrompt} maxLength={1000} onChange={event => setInformationPrompt(event.target.value)} />
                    <button className="m-button secondary" disabled={busy || informationPrompt.trim().length < 3} onClick={() => run(async () => {
                      await demoClient.requestIncidentInformation(detail.id, informationPrompt.trim(), detail.version)
                      setInformationPrompt('')
                      setRevision(value => value + 1)
                    })}>Gửi yêu cầu</button>
                  </div>
                )}
              <div className="m-action-list">
                {permissions?.canAcknowledge && detail.status === 'assigned' && (
                  <ActionChoice
                    label="Xác nhận tiếp nhận xử lý"
                    onClick={() =>
                      run(() => demoClient.acknowledgeIncident(detail.id, detail.version))
                    }
                  />
                )}
                {permissions?.canResolve && detail.status === 'in_progress' && (
                  <ActionChoice label="Hoàn tất xử lý sự cố" onClick={() => setAction('resolve')} />
                )}
                {permissions?.canClose && detail.status === 'resolved' && (
                  <ActionChoice label="Đóng hồ sơ sự cố" onClick={() => setAction('close')} />
                )}
                {manager && ['resolved', 'closed'].includes(detail.status) && (
                  <ActionChoice label="Mở lại sự cố" onClick={() => setAction('reopen')} />
                )}
                {permissions?.canAssign &&
                  ['reported', 'assigned', 'in_progress'].includes(detail.status) && (
                    <ActionChoice label="Phân công nhân viên" onClick={() => setAction('assign')} />
                  )}
                {manager && detail.triage_required && detail.status === 'reported' && (
                  <ActionChoice label="Phân loại thủ công" onClick={() => setAction('triage')} />
                )}
                {permissions?.canAdjustPriority &&
                  ['reported', 'assigned'].includes(detail.status) &&
                  !detail.acknowledged_at &&
                  !detail.triage_required && (
                    <ActionChoice label="Điều chỉnh độ ưu tiên" onClick={() => setAction('priority')} />
                  )}
                {!['resolved', 'closed'].includes(detail.status) &&
                  (manager || detail.assigned_handler_id === user.id) && (
                    <ActionChoice
                      label="Đính chính vị trí sự cố"
                      onClick={() => {
                        setCorrectBuilding(detail.building || '')
                        setCorrectLocationId(detail.location_id ?? '')
                        setCorrectLocationDetail(detail.location_detail || '')
                        setAction('correct_location')
                      }}
                    />
                  )}
                {manager && detail.status !== 'closed' && (
                  <ActionChoice
                    label="Đánh dấu trùng / không hợp lệ"
                    onClick={() => setAction('disposition')}
                  />
                )}
              </div>

              {action && (
                <div className="m-action-form">
                  <div className="m-action-title">
                    <strong>
                      {
                        (
                          {
                            assign: 'Phân công nhân viên',
                            triage: 'Phân loại thủ công',
                            priority: 'Điều chỉnh ưu tiên',
                            resolve: 'Hoàn tất xử lý',
                            close: 'Đóng sự cố',
                            reopen: 'Mở lại sự cố',
                            disposition: 'Kết thúc hồ sơ',
                            correct_location: 'Đính chính vị trí sự cố',
                          } as Record<Action, string>
                        )[action]
                      }
                    </strong>
                    <button onClick={() => setAction(null)} aria-label="Hủy thao tác">
                      <X size={17} />
                    </button>
                  </div>

                  {['assign', 'triage'].includes(action) && (
                    <label className="m-field">
                      Bộ phận phụ trách
                      <select
                        value={department}
                        onChange={(event) => {
                          setDepartment(event.target.value)
                          setHandler('')
                        }}
                      >
                        {assignableDepartments.map((value) => (
                          <option key={value.id} value={value.id}>
                            {value.name}
                          </option>
                        ))}
                      </select>
                    </label>
                  )}

                  {action === 'triage' && (
                    <label className="m-field">
                      Mức độ nghiêm trọng (Severity)
                      <select
                        value={severity}
                        onChange={(event) =>
                          setSeverity(event.target.value as typeof severity)
                        }
                      >
                        <option value="critical">Nghiêm trọng khẩn cấp (Critical)</option>
                        <option value="high">Cao (High)</option>
                        <option value="medium">Trung bình (Medium)</option>
                        <option value="low">Thấp (Low)</option>
                      </select>
                    </label>
                  )}

                  {action === 'assign' && (
                    <label className="m-field">
                      Nhân viên xử lý
                      <select
                        value={handler}
                        onChange={(event) => setHandler(event.target.value)}
                      >
                        <option value="">Chưa chỉ định nhân viên</option>
                        {handlers.map((person) => (
                          <option key={person.id} value={person.id}>
                            {person.display_name}
                          </option>
                        ))}
                      </select>
                    </label>
                  )}

                  {['triage', 'priority'].includes(action) && (
                    <label className="m-field">
                      Mức ưu tiên
                      <select
                        value={priority}
                        onChange={(event) =>
                          setPriority(event.target.value as typeof priority)
                        }
                      >
                        <option value="p1">P1 - Khẩn cấp (SLA tiếp nhận: 15 phút)</option>
                        <option value="p2">P2 - Cao (SLA tiếp nhận: 2 giờ)</option>
                        <option value="p3">P3 - Tiêu chuẩn (SLA tiếp nhận: 8 giờ)</option>
                      </select>
                    </label>
                  )}

                  {action === 'resolve' && (
                    <label className="m-field">
                      <span>Kết quả giải quyết sự cố <b>*</b></span>
                      <textarea
                        rows={3}
                        value={resolution}
                        onChange={(event) => setResolution(event.target.value)}
                        placeholder="Mô tả công việc sửa chữa / khắc phục đã thực hiện…"
                      />
                    </label>
                  )}

                  {action === 'disposition' && (
                    <>
                      <label className="m-field">
                        Loại kết thúc hồ sơ
                        <select
                          value={disposition}
                          onChange={(event) =>
                            setDisposition(event.target.value as typeof disposition)
                          }
                        >
                          <option value="invalid">Không hợp lệ</option>
                          <option value="duplicate">Báo trùng</option>
                        </select>
                      </label>
                      {disposition === 'duplicate' && (
                        <label className="m-field">
                          <span>Mã sự cố gốc <b>*</b></span>
                          <input
                            value={duplicateId}
                            onChange={(event) => setDuplicateId(event.target.value)}
                            placeholder="Nhập mã sự cố gốc bị trùng"
                          />
                        </label>
                      )}
                    </>
                  )}

                  {action === 'correct_location' && (
                    <>
                      <label className="m-field">
                        <span>Tòa nhà / khu vực mới <b>*</b></span>
                        {usesLocationCatalog ? (
                          <select value={correctLocationId} onChange={(event) => setCorrectLocationId(event.target.value)}>
                            <option value="">Chọn vị trí</option>
                            {correctionLocations.map((location) => (
                              <option key={location.code} value={location.code}>{location.name}</option>
                            ))}
                          </select>
                        ) : (
                          <input value={correctBuilding} onChange={(event) => setCorrectBuilding(event.target.value)} />
                        )}
                      </label>
                      <label className="m-field">
                        Vị trí chi tiết mới
                        <input
                          value={correctLocationDetail}
                          onChange={(event) => setCorrectLocationDetail(event.target.value)}
                          placeholder="Ví dụ: Phòng A2-205"
                        />
                      </label>
                    </>
                  )}

                  {action !== 'resolve' && (
                    <label className="m-field">
                      <span>Lý do thao tác {action === 'close' ? '(tùy chọn)' : <b>*</b>}</span>
                      <textarea
                        rows={3}
                        value={reason}
                        onChange={(event) => setReason(event.target.value)}
                        placeholder="Giải thích ngắn gọn lý do để lưu vào lịch sử kiểm toán…"
                      />
                    </label>
                  )}

                  <button
                    className="m-button primary wide"
                    onClick={perform}
                    disabled={
                      busy ||
                      (action === 'resolve'
                        ? resolution.trim().length < 5
                        : action !== 'close' && reason.trim().length < 5) ||
                      (action === 'disposition' &&
                        disposition === 'duplicate' &&
                        !duplicateId.trim())
                    }
                  >
                    {busy ? 'Đang lưu…' : 'Xác nhận thao tác'}
                  </button>
                </div>
              )}
            </>
          )}
        </div>
      </aside>
    </div>
  )
}
