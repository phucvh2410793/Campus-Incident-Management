import { HistoryDetails } from './HistoryDetails.tsx'
import { AttachmentList } from './AttachmentList.tsx'
import { CursorPager, INCIDENT_PAGE_SIZE } from './CursorPager.tsx'
import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  Check,
  CheckCircle2,
  ChevronRight,
  Clock3,
  Database,
  FileText,
  Inbox,
  MapPin,
  Plus,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  UploadCloud,
  X,
} from 'lucide-react'
import { demoClient } from '../api/demo-client.ts'
import { reporterApiAdapter, type ReporterAdapterMode } from '../api/reporter-api-adapter.ts'
import type { CatalogCategory, CatalogLocation } from '../api/admin-catalog-adapter.ts'
import type {
  DraftPayload,
  ReporterFeedbackState,
  ServerDraft,
} from '../api/reporter-experience-adapter.ts'
import {
  clearLocalDraft,
  chooseDraft,
  draftFingerprint,
  loadLocalDraft,
  saveLocalDraft,
} from '../api/local-draft-storage.ts'
import { ReporterInbox } from './ReporterInbox.tsx'
import type {
  Category,
  FormAnswers,
  IncidentResponse,
  IncidentSummary,
  Status,
  HistoryItem,
  AttachmentSummary,
} from '../types/incident.ts'
import {
  categoryInfo,
  errorText,
  formatDate,
  formatHistoryAction,
  formatSeverity,
  formatObservedInput,
  parseObservedInput,
  priorityLabels,
  statusInfo,
} from './ui-helpers.ts'

export function CategoryIcon({ category }: { category: Category }) {
  const Icon = categoryInfo[category]?.icon || FileText
  return (
    <span className={`m-category-icon ${category}`}>
      <Icon size={21} strokeWidth={1.8} />
    </span>
  )
}

export function StatusPill({ status }: { status: Status }) {
  return (
    <span className={`m-status ${status}`}>
      <i />
      {statusInfo[status] || status}
    </span>
  )
}

export function PriorityPill({
  priority,
  triage,
  showSla = true,
}: {
  priority: IncidentSummary['priority']
  triage: boolean
  showSla?: boolean
}) {
  if (triage) {
    return (
      <span className="m-priority triage" aria-label="Cần phân loại thủ công trong 15 phút">
        Cần phân loại{showSla && <small> · 15 phút</small>}
      </span>
    )
  }
  if (!priority) {
    return <span className="m-priority none">Chưa xác định</span>
  }
  const meta = priorityLabels[priority] || { text: priority.toUpperCase(), sla: '' }
  return (
    <span
      className={`m-priority ${priority}`}
      aria-label={`${meta.text} (SLA tiếp nhận: ${meta.sla})`}
    >
      {meta.text}
      {showSla && meta.sla && <small> · {meta.sla}</small>}
    </span>
  )
}

export function IncidentRow({
  item,
  onClick,
}: {
  item: IncidentSummary | IncidentResponse
  onClick: () => void
}) {
  return (
    <button
      className="m-incident-row"
      onClick={onClick}
      tabIndex={0}
      role="row"
      aria-label={`Sự cố ${item.title}, mã ${item.id.slice(0, 8)}`}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault()
          onClick()
        }
      }}
    >
      <CategoryIcon category={item.category} />
      <span className="m-incident-body">
        <strong>{item.title}</strong>
        <small>
          #{item.id.slice(0, 8)} <span>·</span> {formatDate(item.reported_at)}
        </small>
      </span>
      <span className="m-incident-tags">
        <PriorityPill priority={item.priority} triage={item.triage_required} />
        <StatusPill status={item.status} />
      </span>
      <ChevronRight className="m-row-chevron" size={19} />
    </button>
  )
}

export function Metric({
  label,
  value,
  note,
  icon: Icon,
}: {
  label: string
  value: number | string
  note: string
  icon: typeof FileText
}) {
  return (
    <div className="m-metric">
      <span className="m-metric-icon">
        <Icon size={20} />
      </span>
      <b>{value}</b>
      <strong>{label}</strong>
      <small>{note}</small>
    </div>
  )
}

export function Loading() {
  return (
    <div className="m-loading" role="status">
      <span />
      <span />
      <span />
      Đang tải dữ liệu…
    </div>
  )
}

export function ErrorState({ message, retry }: { message: string; retry: () => void }) {
  return (
    <div className="m-empty">
      <AlertCircle size={31} />
      <h3>Chưa tải được dữ liệu</h3>
      <p>{message}</p>
      <button className="m-button secondary" onClick={retry}>
        <RefreshCw size={17} /> Thử lại
      </button>
    </div>
  )
}

export function ReporterWorkspace({
  page,
  initialIncidentId,
  onClearDeepLink,
  onOpenIncident,
  onUnreadChanged,
  onCreate,
  onBack,
}: {
  page: 'reports' | 'create' | 'inbox'
  initialIncidentId?: string | null
  onClearDeepLink?: () => void
  onOpenIncident?: (incidentId: string, deepLink: string) => void
  onUnreadChanged?: (count: number) => void
  onCreate: () => void
  onBack: () => void
}) {
  const [selected, setSelected] = useState<IncidentSummary | null>(null)
  const [revision, setRevision] = useState(0)
  const [failedDeepLink, setFailedDeepLink] = useState<string | null>(null)

  useEffect(() => {
    if (!initialIncidentId || page !== 'reports') return
    let active = true
    demoClient
      .getReporterIncidentDetail(initialIncidentId)
      .then((detail) => {
        if (!active) return
        setFailedDeepLink(null)
        setSelected({
          id: detail.id,
          version: detail.version,
          category: detail.category,
          title: detail.title,
          status: detail.status,
          priority: detail.priority,
          triage_required: detail.triage_required,
          department_id: detail.department_id,
          department_name: detail.department_name,
          reported_at: detail.reported_at,
          acknowledgment_deadline_at: detail.acknowledgment_deadline_at,
          overdue: false,
        })
      })
      .catch(() => {
        if (active) setFailedDeepLink(initialIncidentId)
      })
    return () => {
      active = false
    }
  }, [initialIncidentId, page])

  return page === 'create' ? (
    <CreateReport
      onCancel={onBack}
      onDone={() => {
        setRevision((value) => value + 1)
        onBack()
      }}
    />
  ) : page === 'inbox' ? (
    <ReporterInbox
      onOpenIncident={(incidentId, deepLink) => {
        onOpenIncident?.(incidentId, deepLink)
      }}
      onUnreadChanged={onUnreadChanged}
    />
  ) : (
    <>
      {initialIncidentId && failedDeepLink === initialIncidentId && (
        <p className="m-error" role="alert">
          Không thể mở hồ sơ từ liên kết này. Hồ sơ có thể đã bị xóa hoặc nằm ngoài phạm vi truy cập.
        </p>
      )}
      <ReporterHome
        revision={revision}
        onRefresh={() => setRevision((value) => value + 1)}
        onClearSelection={() => {
          setSelected(null)
          onClearDeepLink?.()
        }}
        onCreate={onCreate}
        onSelect={setSelected}
      />
      {selected && (
        <ReporterDetail
          item={selected}
          onClose={() => {
            setSelected(null)
            onClearDeepLink?.()
          }}
          onUpdated={() => setRevision((value) => value + 1)}
        />
      )}
    </>
  )
}

function ReporterHome({
  revision,
  onRefresh,
  onClearSelection,
  onCreate,
  onSelect,
}: {
  revision: number
  onRefresh: () => void
  onClearSelection: () => void
  onCreate: () => void
  onSelect: (item: IncidentSummary) => void
}) {
  const [items, setItems] = useState<IncidentSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState<Status | 'all'>('all')
  const [cursors, setCursors] = useState<Array<string | undefined>>([undefined])
  const [nextCursor, setNextCursor] = useState<string | null>(null)
  const [counts, setCounts] = useState<{ total: number; active: number } | null>(null)
  const [adapterMode, setAdapterMode] = useState<ReporterAdapterMode>(() =>
    reporterApiAdapter.getMode()
  )
  const cursor = cursors.at(-1)
  const resetPage = () => {
    setCursors([undefined])
  }

  const toggleAdapterMode = () => {
    const nextMode: ReporterAdapterMode = adapterMode === 'real' ? 'mock' : 'real'
    reporterApiAdapter.setMode(nextMode)
    onClearSelection()
    setAdapterMode(nextMode)
    resetPage()
    setLoading(true)
    onRefresh()
  }

  const resetDemo = () => {
    demoClient.resetReporterDemoData()
    onClearSelection()
    setSearch('')
    setStatus('all')
    resetPage()
    setLoading(true)
    onRefresh()
  }

  useEffect(() => {
    let active = true
    demoClient
      .getMyIncidents({
        limit: INCIDENT_PAGE_SIZE,
        cursor,
        status: status === 'all' ? undefined : status,
        search: search.trim() || undefined,
      })
      .then((result) => {
        if (active) {
          setItems(result.items)
          setNextCursor(result.next_cursor)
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
  }, [revision, adapterMode, cursor, status, search])

  useEffect(() => {
    let active = true
    demoClient.getMyIncidentCounts()
      .then((result) => { if (active) setCounts(result) })
      .catch(() => { if (active) setCounts(null) })
    return () => { active = false }
  }, [revision, adapterMode])

  const filtered = Boolean(search.trim()) || status !== 'all'

  return (
    <>
      <section className="m-page-heading">
        <div>
          <span className="m-eyebrow">DÀNH CHO NGƯỜI BÁO CÁO</span>
          <h1>Theo dõi sự cố của bạn</h1>
          <p>Mọi báo cáo, tiến độ xử lý và cập nhật được tập trung tại đây.</p>
        </div>
        <div className="m-heading-actions">
          {import.meta.env.DEV && <button
            type="button"
            className={`m-adapter-toggle ${adapterMode === 'real' ? 'real' : 'mock'}`}
            onClick={toggleAdapterMode}
            title="Bấm để chuyển đổi giữa kết nối API Thật và Mock Adapter"
            aria-label={`Chế độ kết nối: ${adapterMode === 'real' ? 'API Thật' : 'Mock Adapter'}`}
          >
            <Database size={15} />
            <span>Nguồn: {adapterMode === 'real' ? 'API Thật (DB)' : 'Mock Adapter'}</span>
          </button>}
          {import.meta.env.DEV && adapterMode === 'mock' && (
            <button
              type="button"
              className="m-button secondary"
              onClick={resetDemo}
              title="Đặt lại dữ liệu mẫu người báo cáo về trạng thái ban đầu"
            >
              Đặt lại demo
            </button>
          )}
          <button className="m-button primary" onClick={onCreate}>
            <Plus size={18} /> Báo cáo sự cố
          </button>
        </div>
      </section>

      <section className="m-hero">
        <div>
          <span>GIỮ KHUÔN VIÊN AN TOÀN</span>
          <h2>
            Nhìn thấy sự cố?
            <br />
            Hãy cho chúng tôi biết.
          </h2>
          <p>
            Mô tả vị trí và tình huống. Bộ phận phụ trách sẽ theo dõi và xử lý báo cáo của bạn.
          </p>
          <button className="m-button light" onClick={onCreate}>
            Tạo báo cáo mới <ArrowRight size={18} />
          </button>
        </div>
        <div className="m-hero-art" aria-hidden="true">
          <span />
          <span />
          <span />
        </div>
      </section>

      <section className="m-metrics three">
        <Metric label="Tổng báo cáo" value={counts?.total ?? '—'} icon={FileText} note="Đã ghi nhận" />
        <Metric label="Đang theo dõi" value={counts?.active ?? '—'} icon={Clock3} note="Chưa hoàn tất" />
        <Metric
          label="Đã hoàn tất"
          value={counts ? counts.total - counts.active : '—'}
          icon={CheckCircle2}
          note="Đã giải quyết hoặc đóng"
        />
      </section>

      <section className="m-section">
        <div className="m-section-heading">
          <div>
            <h2>Danh sách báo cáo</h2>
            <p>Chọn một báo cáo để xem tiến độ, lịch sử và cập nhật.</p>
          </div>
          <button
            className="m-icon-button"
            aria-label="Làm mới danh sách báo cáo"
            onClick={() => { resetPage(); onRefresh() }}
          >
            <RefreshCw size={18} />
          </button>
        </div>

        <div className="m-toolbar">
          <label className="m-search">
            <Search size={18} />
            <input
              value={search}
              maxLength={160}
              onChange={(event) => { setLoading(true); resetPage(); setSearch(event.target.value) }}
              placeholder="Tìm theo tên hoặc mã báo cáo"
            />
          </label>
          <select
            aria-label="Lọc trạng thái"
            value={status}
            onChange={(event) => { setLoading(true); resetPage(); setStatus(event.target.value as Status | 'all') }}
          >
            <option value="all">Tất cả trạng thái</option>
            {Object.entries(statusInfo).map(([key, label]) => (
              <option value={key} key={key}>
                {label}
              </option>
            ))}
          </select>
        </div>

        {loading ? (
          <Loading />
        ) : error ? (
          <ErrorState message={error} retry={onRefresh} />
        ) : items.length ? (
          <div className="m-incident-list">
            {items.map((item) => (
              <IncidentRow item={item} key={item.id} onClick={() => onSelect(item)} />
            ))}
          </div>
        ) : (
          <div className="m-empty">
            <Inbox size={31} />
            <h3>{filtered || cursors.length > 1 ? 'Không tìm thấy báo cáo phù hợp' : 'Bạn chưa có báo cáo nào'}</h3>
            <p>
              {filtered || cursors.length > 1
                ? 'Thử đổi từ khóa hoặc bộ lọc.'
                : 'Gửi báo cáo đầu tiên khi bạn phát hiện sự cố trong khuôn viên.'}
            </p>
            {!filtered && cursors.length === 1 && (
              <button className="m-button primary" onClick={onCreate}>
                Tạo báo cáo
              </button>
            )}
          </div>
        )}
        {!loading && !error && (
          <CursorPager page={cursors.length} hasNext={Boolean(nextCursor)}
            onPrevious={() => { setLoading(true); setCursors(cursors.slice(0, -1)) }}
            onNext={() => { if (nextCursor) { setLoading(true); setCursors([...cursors, nextCursor]) } }} />
        )}
      </section>
    </>
  )
}

function CreateReport({ onCancel, onDone }: { onCancel: () => void; onDone: () => void }) {
  const [step, setStep] = useState(1)
  const [catalogCategories, setCatalogCategories] = useState<CatalogCategory[]>([])
  const [category, setCategory] = useState<Category>('' as Category)
  const [catalogLocations, setCatalogLocations] = useState<CatalogLocation[]>([])
  const [locationStatus, setLocationStatus] = useState<'known' | 'unknown' | 'not_applicable'>('unknown')
  const createKey = useRef<{ payload: string; key: string } | null>(null)
  const legacy = ['water_leak', 'electrical_hazard', 'phishing'].includes(category)
  const general = Boolean(category) && !legacy
  const [title, setTitle] = useState('')
  const [building, setBuilding] = useState('')
  const [location, setLocation] = useState('')
  const [description, setDescription] = useState('')
  const [observed, setObserved] = useState('')
  const [observedText, setObservedText] = useState('')
  const [leakAmount, setLeakAmount] = useState<'small' | 'large' | 'unknown'>('unknown')
  const [nearElectricity, setNearElectricity] = useState<'yes' | 'no' | 'unknown'>('unknown')
  const [slipRisk, setSlipRisk] = useState(false)
  const [wire, setWire] = useState<'yes' | 'no' | 'unknown'>('unknown')
  const [smoke, setSmoke] = useState<'yes' | 'no' | 'unknown'>('unknown')
  const [equipment, setEquipment] = useState('')
  const [interaction, setInteraction] = useState<
    'none' | 'clicked_link' | 'entered_information' | 'unknown'
  >('unknown')
  const [channel, setChannel] = useState<'email' | 'message' | 'other'>('email')
  const [sender, setSender] = useState('')
  const [extraNote, setExtraNote] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const [saving, setSaving] = useState(false)
  const [created, setCreated] = useState(false)
  const [error, setError] = useState('')
  const [draftVersion, setDraftVersion] = useState<number | null>(null)
  const [draftId, setDraftId] = useState<string | null>(null)
  const [draftUpdatedAt, setDraftUpdatedAt] = useState<string | null>(null)
  const [draftBusy, setDraftBusy] = useState(false)
  const [draftReady, setDraftReady] = useState(false)
  const [draftNotice, setDraftNotice] = useState('')
  const [draftConflict, setDraftConflict] = useState<string | null>(null)

  const currentUserId = demoClient.currentSession()?.user.id || null
  const [localDraftSavedAt, setLocalDraftSavedAt] = useState<string | null>(null)
  const lastDraftFingerprint = useRef<string | null>(null)

  const applyDraftPayload = useCallback((p: DraftPayload) => {
    lastDraftFingerprint.current = draftFingerprint(p)
    setCategory(p.category || '')
    setLocationStatus(p.location_status ?? 'unknown')
    const fields = p.answers || {}
    setLeakAmount(fields.leak_amount === 'small' || fields.leak_amount === 'large' ? fields.leak_amount : 'unknown')
    setNearElectricity(fields.near_electricity === 'yes' || fields.near_electricity === 'no' ? fields.near_electricity : 'unknown')
    setSlipRisk(fields.slip_risk === true)
    setWire(fields.exposed_wire === 'yes' || fields.exposed_wire === 'no' ? fields.exposed_wire : 'unknown')
    setSmoke(fields.smoke_or_sparks === 'yes' || fields.smoke_or_sparks === 'no' ? fields.smoke_or_sparks : 'unknown')
    setEquipment(typeof fields.equipment === 'string' ? fields.equipment : '')
    setInteraction(fields.interaction === 'none' || fields.interaction === 'clicked_link' || fields.interaction === 'entered_information' ? fields.interaction : 'unknown')
    setChannel(fields.channel === 'message' || fields.channel === 'other' ? fields.channel : 'email')
    setSender(typeof fields.sender_text === 'string' ? fields.sender_text : '')
    setExtraNote(typeof fields.additional_note === 'string' ? fields.additional_note : '')
    setTitle(p.title || '')
    setBuilding(p.building || '')
    setLocation(p.location_detail || '')
    setDescription(p.description || '')
    setObserved(p.observed_at || '')
    setObservedText(formatObservedInput(p.observed_at || ''))
  }, [])

  const syncDraftVersion = useCallback((draft: ServerDraft | null) => {
    setDraftVersion(draft?.version ?? null)
    setDraftId(draft?.id ?? null)
    setDraftUpdatedAt(draft?.updated_at ?? null)
  }, [])

  useEffect(() => {
    let active = true
    const local = currentUserId ? loadLocalDraft(currentUserId) : null
    const restoreLocal = () => {
      if (!local) return
      applyDraftPayload(local.payload)
      setDraftVersion(local.base?.version ?? null)
      setDraftId(local.base?.id ?? null)
      setLocalDraftSavedAt(local.saved_at)
    }
    demoClient
      .getReporterDraft()
      .then((draft) => {
        if (!active) return
        const choice = chooseDraft(local, draft)
        if (choice === 'server') {
          syncDraftVersion(draft)
          if (draft) applyDraftPayload(draft.payload)
        } else {
          restoreLocal()
          if (choice === 'local') {
            syncDraftVersion(draft)
            setDraftNotice('Đã khôi phục phần đang soạn trên thiết bị này.')
          } else {
            setDraftConflict('Bản trên thiết bị khác bản trên máy chủ. Chọn bản muốn tiếp tục trước khi lưu hoặc gửi.')
          }
        }
      })
      .catch(() => {
        if (!active) return
        restoreLocal()
        setDraftConflict('Chưa kiểm tra được bản nháp trên máy chủ. Kiểm tra lại kết nối trước khi lưu hoặc gửi.')
      })
      .finally(() => { if (active) setDraftReady(true) })
    return () => {
      active = false
    }
  }, [currentUserId, applyDraftPayload, syncDraftVersion])

  useEffect(() => {
    let active = true
    demoClient.getActiveLocations().then(items => { if (active) setCatalogLocations(items) })
      .catch(err => { if (active) setError(errorText(err)) })
    return () => { active = false }
  }, [])

  const saveDraftNow = async () => {
    if (draftBusy || saving || draftConflict) return
    setDraftBusy(true)
    setDraftNotice('')
    const submitted = draftFingerprint(draftPayload)
    try {
      const saved = await demoClient.saveReporterDraft(draftPayload, draftVersion, draftId ?? undefined)
      lastDraftFingerprint.current = submitted
      const local = currentUserId ? loadLocalDraft(currentUserId) : null
      if (local && draftFingerprint(local.payload) === submitted) {
        clearLocalDraft(currentUserId)
        setLocalDraftSavedAt(null)
      }
      syncDraftVersion(saved)
      setDraftNotice(`Đã lưu bản nháp v${saved.version} lên máy chủ.`)
    } catch (err: unknown) {
      const errObj = err as { error?: { code?: string; status?: number; message?: string } }
      if (errObj?.error?.code === 'draft_conflict' || errObj?.error?.status === 409) {
        setDraftConflict('Bản nháp đã thay đổi ở phiên khác. Chọn bản muốn tiếp tục.')
      } else {
        setError(errorText(err))
      }
    } finally {
      setDraftBusy(false)
    }
  }

  const emptyDraft: DraftPayload = {
    category: '', title: '', building: '', location_detail: '', description: '', observed_at: '', answers: {},
  }

  const resolveDraftConflict = async (keepLocal: boolean) => {
    if (draftBusy || saving) return
    setDraftBusy(true)
    setError('')
    try {
      const latest = await demoClient.getReporterDraft()
      syncDraftVersion(latest)
      if (keepLocal && currentUserId) {
        const base = latest ? { id: latest.id, version: latest.version } : null
        const local = saveLocalDraft(currentUserId, draftPayload, { base })
        lastDraftFingerprint.current = draftFingerprint(draftPayload)
        setLocalDraftSavedAt(local.saved_at)
      } else {
        applyDraftPayload(latest?.payload ?? emptyDraft)
        clearLocalDraft(currentUserId)
        setLocalDraftSavedAt(null)
      }
      setDraftConflict(null)
      setDraftNotice(keepLocal ? 'Đã giữ phần đang soạn trên thiết bị.' : 'Đã chọn bản trên máy chủ.')
    } catch (err) {
      setError(errorText(err))
    } finally {
      setDraftBusy(false)
    }
  }

  const clearDraft = async () => {
    if (draftBusy || saving || draftConflict) return
    setDraftBusy(true)
    try {
      if (draftId && draftVersion !== null) await demoClient.deleteReporterDraft(draftVersion, draftId)
      clearLocalDraft(currentUserId)
      syncDraftVersion(null)
      applyDraftPayload(emptyDraft)
      setFiles([])
      setStep(1)
      setLocalDraftSavedAt(null)
      setDraftConflict(null)
      setDraftNotice('Đã xóa bản nháp trên máy chủ và bộ nhớ cục bộ.')
    } catch (err) {
      setError(errorText(err))
    } finally {
      setDraftBusy(false)
    }
  }

  useEffect(() => {
    let active = true
    demoClient
      .getActiveCategories()
      .then((cats) => {
        if (!active || !cats.length) return
        setCatalogCategories(cats)
      })
      .catch(() => {
        // Giữ danh mục mặc định khi không tải được catalog
      })
    return () => {
      active = false
    }
  }, [])

  const categoryChoices: Array<{ code: Category; label: string; description: string }> =
    catalogCategories.length
      ? catalogCategories.map((c) => ({
          code: c.code,
          label: c.name,
          description:
            c.description ||
            categoryInfo[c.code]?.description ||
            categoryInfo.other_unknown.description,
        }))
      : Object.entries(categoryInfo).map(([code, info]) => ({
          code,
          label: info.label,
          description: info.description,
        }))

  const selectedCategoryLabel =
    categoryChoices.find((c) => c.code === category)?.label || categoryInfo[category]?.label || category

  const valid =
    Boolean(category) && title.trim().length >= 5 && (!general || locationStatus === 'known' ? building.trim().length > 0 : true) && description.trim().length >= 20 && (!observedText.trim() || !!observed)

  const answers: FormAnswers = useMemo(() =>
    category === 'water_leak'
      ? { leak_amount: leakAmount, near_electricity: nearElectricity, slip_risk: slipRisk }
      : category === 'electrical_hazard'
      ? { exposed_wire: wire, smoke_or_sparks: smoke, equipment: equipment.trim() }
      : category === 'phishing'
      ? { interaction, channel, sender_text: sender.trim() }
      : extraNote.trim()
      ? { additional_note: extraNote.trim() }
      : {}, [category, leakAmount, nearElectricity, slipRisk, wire, smoke, equipment, interaction, channel, sender, extraNote])

  const draftPayload: DraftPayload = {
    category,
    title,
    building,
    location_status: locationStatus,
    location_detail: location,
    description,
    observed_at: observed,
    answers: answers as unknown as Record<string, unknown>,
  }

  useEffect(() => {
    if (!draftReady || !currentUserId || created || saving) return
    const payload: DraftPayload = {
      category,
      title,
      building,
      location_status: locationStatus,
      location_detail: location,
      description,
      observed_at: observed,
      answers: answers as unknown as Record<string, unknown>,
    }
    const fingerprint = draftFingerprint(payload)
    if (lastDraftFingerprint.current === fingerprint) return
    if (!category && !title.trim() && !description.trim() && !building.trim() && !draftId) return
    lastDraftFingerprint.current = fingerprint
    const base = draftId && draftVersion !== null ? { id: draftId, version: draftVersion } : null
    const saved = saveLocalDraft(currentUserId, payload, { base })
    const timer = window.setTimeout(() => setLocalDraftSavedAt(saved.saved_at), 0)
    return () => window.clearTimeout(timer)
  }, [draftReady, currentUserId, created, saving, category, title, building, locationStatus, location, description, observed, answers, draftId, draftVersion])

  const submit = async () => {
    if (!valid || saving || created || draftBusy || draftConflict) return
    setSaving(true)
    setError('')
    try {
      const input = {
        category,
        title: title.trim(),
        building: building.trim(),
        location_detail: location.trim() || null,
        location_status: general ? locationStatus : undefined,
        description: description.trim(),
        observed_at: observed ? new Date(observed).toISOString() : null,
        answers,
      }
      const fingerprint = JSON.stringify(input)
      if (createKey.current?.payload !== fingerprint) {
        createKey.current = { payload: fingerprint, key: crypto.randomUUID() }
      }
      const result = await demoClient.createIncident(
        input, draftId ?? createKey.current.key, draftVersion ?? undefined
      )
      if (draftVersion !== null && reporterApiAdapter.getMode() === 'mock') {
        await demoClient.deleteReporterDraft(draftVersion, draftId ?? undefined)
      }
      clearLocalDraft(currentUserId)
      setLocalDraftSavedAt(null)

      let version = result.data.version
      const failed: string[] = []
      for (const file of files) {
        try {
          const signature = Array.from(new Uint8Array(await file.slice(0, 8).arrayBuffer()))
          await demoClient.uploadAttachment(
            result.data.id,
            { filename: file.name, sizeBytes: file.size, mimeType: file.type, signature, file },
            version
          )
          version++
        } catch {
          failed.push(file.name)
        }
      }

      if (failed.length) {
        setError(
          `Báo cáo đã được tạo, nhưng chưa tải được: ${failed.join(
            ', '
          )}. Hãy mở báo cáo để bổ sung tệp.`
        )
        setCreated(true)
      } else {
        onDone()
      }
    } catch (err: unknown) {
      const errObj = err as { error?: { code?: string; status?: number; details?: Array<{ field: string; reason: string }> } }
      if (errObj?.error?.code === 'unauthenticated' || errObj?.error?.status === 401) {
        setError('Phiên đăng nhập đã hết hạn (401). Dữ liệu form và bản nháp cục bộ của bạn vẫn được giữ nguyên — hãy đăng nhập lại để gửi.')
      } else if (errObj?.error?.code === 'draft_conflict') {
        setDraftConflict('Bản nháp đã thay đổi ở phiên khác. Chọn bản muốn tiếp tục.')
      } else if (errObj?.error?.code === 'idempotency_conflict' || errObj?.error?.status === 409) {
        setError('Xung đột mã gửi chống lặp (409 Idempotency). Dữ liệu form vẫn được giữ nguyên — hãy kiểm tra và bấm gửi lại.')
      } else if (errObj?.error?.code === 'validation_error' || errObj?.error?.status === 422) {
        const detailText = errObj.error.details?.map((d) => `${d.field}: ${d.reason}`).join('; ')
        setError(`Dữ liệu chưa hợp lệ (422)${detailText ? `: ${detailText}` : ''}. Nội dung bạn nhập vẫn được giữ nguyên.`)
      } else {
        setError(`${errorText(err)} (Dữ liệu form vẫn được giữ nguyên.)`)
      }
    } finally {
      setSaving(false)
    }
  }

  if (!draftReady) return <Loading />

  return (
    <>
      <div className="m-create-top">
        <button className="m-text-button" onClick={onCancel}>
          <ArrowLeft size={17} /> Quay lại báo cáo
        </button>
      </div>

      <div className="m-create-heading">
        <span className="m-eyebrow">BÁO CÁO SỰ CỐ</span>
        <h1>Gửi báo cáo mới</h1>
        <p>Thông tin rõ ràng giúp bộ phận phụ trách xác định vị trí và xử lý nhanh hơn.</p>
      </div>

      <div className="m-draft-bar">
        <span>
          {draftUpdatedAt
            ? `Lần lưu nháp gần nhất: ${formatDate(draftUpdatedAt)} (v${draftVersion})`
            : localDraftSavedAt
            ? `Đã tự lưu nháp cục bộ (hiệu lực 24 giờ) lúc ${formatDate(localDraftSavedAt)}`
            : 'Nháp cục bộ tự lưu khi nhập (hiệu lực 24 giờ) · bấm Lưu nháp để đồng bộ máy chủ.'}
        </span>
        <div className="m-draft-actions">
          <button type="button" className="m-button secondary" disabled={draftBusy || saving || !!draftConflict} onClick={saveDraftNow}>
            {draftBusy ? 'Đang lưu nháp…' : 'Lưu nháp'}
          </button>
          {(draftVersion !== null || localDraftSavedAt) && (
            <button type="button" className="m-button secondary" disabled={draftBusy || saving || !!draftConflict} onClick={clearDraft}>
              Xóa nháp
            </button>
          )}
        </div>
      </div>

      {draftNotice && (
        <div className="m-alert-box success" role="status">
          <strong>Bản nháp:</strong> {draftNotice}
        </div>
      )}

      {draftConflict && (
        <div className="m-alert-box conflict" role="alert">
          <AlertCircle size={18} style={{ float: 'left', marginRight: '8px' }} />
          <strong>Kiểm tra bản nháp</strong>
          <p style={{ margin: '4px 0 8px' }}>{draftConflict}</p>
          <button type="button" className="m-button secondary" disabled={draftBusy} onClick={() => resolveDraftConflict(false)}>
            <RefreshCw size={14} /> Tải bản nháp mới nhất
          </button>
          <button type="button" className="m-button secondary" disabled={draftBusy} onClick={() => resolveDraftConflict(true)}>
            Giữ phần đang soạn
          </button>
        </div>
      )}
      {step < 3 && error && <p className="m-error" role="alert">{error}</p>}

      <div className="m-stepper" role="navigation" aria-label="Các bước tạo báo cáo">
        <div className={step >= 1 ? 'active' : ''}>
          <span>1</span> Chọn loại sự cố
        </div>
        <div className={step >= 2 ? 'active' : ''}>
          <span>2</span> Mô tả tình huống
        </div>
        <div className={step >= 3 ? 'active' : ''}>
          <span>3</span> Kiểm tra & gửi
        </div>
      </div>

      <div className="m-create-layout">
        <div className="m-create-card">
          {step === 1 ? (
            <>
              <span className="m-eyebrow">BƯỚC 01 / 03</span>
              <h2>Bạn muốn báo cáo điều gì?</h2>
              <p className="m-card-intro">Chọn loại gần nhất với tình huống bạn gặp.</p>
              <div className="m-category-grid" role="radiogroup" aria-label="Loại sự cố">
                {categoryChoices.map((choice) => (
                  <button
                    key={choice.code}
                    type="button"
                    role="radio"
                    aria-checked={category === choice.code}
                    tabIndex={0}
                    className={`m-category-choice ${category === choice.code ? 'selected' : ''}`}
                    onClick={() => { if (category !== choice.code) { setBuilding(''); setLocation('') }; setCategory(choice.code) }}
                  >
                    <CategoryIcon category={choice.code} />
                    <strong>{choice.label}</strong>
                    <small>{choice.description}</small>
                    <span className="m-choice-check">
                      {category === choice.code && <Check size={14} />}
                    </span>
                  </button>
                ))}
              </div>
              <div className="m-form-actions">
                <button className="m-button primary" disabled={!category} onClick={() => setStep(2)}>
                  Tiếp tục <ArrowRight size={18} />
                </button>
              </div>
            </>
          ) : step === 2 ? (
            <>
              <span className="m-eyebrow">BƯỚC 02 / 03</span>
              <h2>Mô tả sự cố</h2>
              <p className="m-card-intro">Cho biết chuyện gì đã xảy ra và vị trí cụ thể.</p>
              <div className="m-form-grid">
                <label className="m-field full">
                  <span>Tiêu đề sự cố <b>*</b></span>
                  <input
                    value={title}
                    onChange={(event) => setTitle(event.target.value)}
                    maxLength={120}
                    placeholder="Ví dụ: Nước rò tại hành lang tầng 2"
                  />
                  <small>Ít nhất 5 ký tự</small>
                </label>

                {general && (
                  <label className="m-field">Địa điểm
                    <select value={locationStatus} onChange={(event) => {
                      const value = event.target.value as typeof locationStatus
                      setLocationStatus(value)
                      if (value !== 'known') { setBuilding(''); setLocation('') }
                    }}>
                      <option value="unknown">Chưa rõ</option>
                      <option value="known">Biết địa điểm</option>
                      <option value="not_applicable">Không áp dụng</option>
                    </select>
                  </label>
                )}
                {general && locationStatus === 'known' && (
                  <label className="m-field"><span>Tòa nhà / khu vực <b>*</b></span>
                    <select required value={building} onChange={event => setBuilding(event.target.value)}>
                      <option value="">Chọn địa điểm</option>
                      {catalogLocations.map(item => <option key={item.id} value={item.code}>{item.name}</option>)}
                    </select>
                  </label>
                )}
                {!general && (
                <label className="m-field">
                  <span>Tòa nhà / khu vực <b>*</b></span>
                  <input
                    value={building}
                    onChange={(event) => setBuilding(event.target.value)}
                    maxLength={120}
                    placeholder="Ví dụ: Tòa A"
                  />
                </label>

                )}
                {(!general || locationStatus === 'known') && (
                <label className="m-field">
                  Vị trí cụ thể
                  <input
                    value={location}
                    onChange={(event) => setLocation(event.target.value)}
                    maxLength={200}
                    placeholder="Tầng, phòng, khu vực…"
                  />
                </label>

                )}

                <label className="m-field full">
                  <span>Mô tả chi tiết <b>*</b></span>
                  <textarea
                    value={description}
                    onChange={(event) => setDescription(event.target.value)}
                    rows={5}
                    maxLength={2000}
                    placeholder="Mô tả dấu hiệu, mức độ ảnh hưởng và điều bạn đã quan sát được…"
                  />
                  <small>Ít nhất 20 ký tự</small>
                </label>

                <label className="m-field full">
                  Thời điểm quan sát
                  <input
                    type="text"
                    placeholder="DD/MM/YYYY HH:mm"
                    value={observedText}
                    aria-describedby="observed-format"
                    aria-invalid={!!observedText.trim() && !observed}
                    onChange={(event) => {
                      const value = event.target.value
                      setObservedText(value)
                      setObserved(parseObservedInput(value) ?? '')
                    }}
                  />
                  <small id="observed-format">
                    {observedText.trim() && !observed
                      ? 'Nhập đúng ngày/tháng/năm và giờ, không chọn thời điểm trong tương lai.'
                      : 'Giờ địa phương. Ví dụ 20/12/2026 14:30.'}
                  </small>
                </label>
              </div>

              <div className="m-subform">
                <h3>Thông tin bổ sung · {selectedCategoryLabel}</h3>
                {category === 'water_leak' ? (
                  <div className="m-form-grid">
                    <label className="m-field">
                      Mức độ rò rỉ
                      <select
                        value={leakAmount}
                        onChange={(event) =>
                          setLeakAmount(event.target.value as typeof leakAmount)
                        }
                      >
                        <option value="unknown">Chưa rõ</option>
                        <option value="small">Ít / nhỏ giọt</option>
                        <option value="large">Nhiều / chảy mạnh</option>
                      </select>
                    </label>

                    <label className="m-field">
                      Có gần nguồn điện?
                      <select
                        value={nearElectricity}
                        onChange={(event) =>
                          setNearElectricity(event.target.value as typeof nearElectricity)
                        }
                      >
                        <option value="unknown">Chưa rõ</option>
                        <option value="yes">Có</option>
                        <option value="no">Không</option>
                      </select>
                    </label>

                    <label className="m-check">
                      <input
                        type="checkbox"
                        checked={slipRisk}
                        onChange={(event) => setSlipRisk(event.target.checked)}
                      />{' '}
                      Khu vực có nguy cơ trơn trượt
                    </label>
                  </div>
                ) : category === 'electrical_hazard' ? (
                  <div className="m-form-grid">
                    <label className="m-field">
                      Có dây điện hở?
                      <select
                        value={wire}
                        onChange={(event) => setWire(event.target.value as typeof wire)}
                      >
                        <option value="unknown">Chưa rõ</option>
                        <option value="yes">Có</option>
                        <option value="no">Không</option>
                      </select>
                    </label>

                    <label className="m-field">
                      Có khói hoặc tia lửa?
                      <select
                        value={smoke}
                        onChange={(event) => setSmoke(event.target.value as typeof smoke)}
                      >
                        <option value="unknown">Chưa rõ</option>
                        <option value="yes">Có</option>
                        <option value="no">Không</option>
                      </select>
                    </label>

                    <label className="m-field full">
                      Thiết bị liên quan
                      <input
                        value={equipment}
                        onChange={(event) => setEquipment(event.target.value)}
                        maxLength={200}
                        placeholder="Nếu bạn biết tên thiết bị"
                      />
                    </label>
                  </div>
                ) : category === 'phishing' ? (
                  <div className="m-form-grid">
                    <label className="m-field">
                      Bạn đã tương tác thế nào?
                      <select
                        value={interaction}
                        onChange={(event) =>
                          setInteraction(event.target.value as typeof interaction)
                        }
                      >
                        <option value="unknown">Chưa rõ</option>
                        <option value="none">Chưa tương tác</option>
                        <option value="clicked_link">Đã bấm liên kết</option>
                        <option value="entered_information">Đã nhập thông tin</option>
                      </select>
                    </label>

                    <label className="m-field">
                      Kênh nhận
                      <select
                        value={channel}
                        onChange={(event) => setChannel(event.target.value as typeof channel)}
                      >
                        <option value="email">Email</option>
                        <option value="message">Tin nhắn</option>
                        <option value="other">Khác</option>
                      </select>
                    </label>

                    <label className="m-field full">
                      Tên người gửi hiển thị
                      <input
                        value={sender}
                        onChange={(event) => setSender(event.target.value)}
                        maxLength={254}
                        placeholder="Chỉ nhập tên hoặc địa chỉ hiển thị"
                      />
                    </label>
                  </div>
                ) : (
                  <div className="m-form-grid">
                    <label className="m-field full">
                      Ghi chú bổ sung cho nhóm {selectedCategoryLabel}
                      <input
                        value={extraNote}
                        onChange={(event) => setExtraNote(event.target.value)}
                        maxLength={200}
                        placeholder="Thông tin chi tiết giúp bộ phận phụ trách tiếp nhận nhanh hơn (tùy chọn)"
                      />
                    </label>
                  </div>
                )}
              </div>

              {(!general || category === 'facility_damage') && <div className="m-safety">
                <AlertCircle size={19} />
                <span>
                  {category === 'phishing'
                    ? 'Không nhập mật khẩu, mã OTP hoặc thông tin bí mật. Nếu đã nhập trên trang nghi giả mạo, hãy liên hệ IT/Security qua kênh chính thức.'
                    : 'Nếu có nguy hiểm tức thời, hãy rời khỏi khu vực và liên hệ đầu mối khẩn cấp của trường theo hướng dẫn chính thức. Báo cáo này không thay thế cuộc gọi ứng cứu.'}
                </span>
              </div>

              }
              <div className="m-form-actions between">
                <button className="m-button secondary" onClick={() => setStep(1)}>
                  <ArrowLeft size={17} /> Quay lại
                </button>
                <button className="m-button primary" disabled={!valid} onClick={() => setStep(3)}>
                  Tiếp tục <ArrowRight size={18} />
                </button>
              </div>
            </>
          ) : (
            <>
              <span className="m-eyebrow">BƯỚC 03 / 03</span>
              <h2>Kiểm tra trước khi gửi</h2>
              <p className="m-card-intro">Bạn có thể đính kèm tối đa 5 ảnh hoặc tệp PDF.</p>
              <div className="m-review">
                <div>
                  <span>Loại sự cố</span>
                  <strong>{selectedCategoryLabel}</strong>
                </div>
                <div>
                  <span>Tiêu đề</span>
                  <strong>{title}</strong>
                </div>
                <div>
                  <span>Vị trí</span>
                  <strong>
                    {general && locationStatus === 'unknown' ? 'Chưa rõ'
                      : general && locationStatus === 'not_applicable' ? 'Không áp dụng'
                      : (general ? catalogLocations.find(item => item.code === building)?.name || building : building)}
                    {location && ` · ${location}`}
                  </strong>
                </div>
                <div>
                  <span>Mô tả</span>
                  <strong>{description}</strong>
                </div>
              </div>

              <label className="m-upload">
                <UploadCloud size={26} />
                <strong>Chọn ảnh hoặc tài liệu</strong>
                <span>PNG, JPG, WebP, PDF · tối đa 10 MB mỗi tệp (tối đa 5 tệp)</span>
                <input
                  type="file"
                  accept=".png,.jpg,.jpeg,.webp,.pdf"
                  multiple
                  onChange={(event) => {
                    const selected = Array.from(event.target.files || [])
                    const oversized = selected.filter((file) => file.size > 10 * 1024 * 1024)
                    const validIncoming = selected.filter((file) => file.size <= 10 * 1024 * 1024)
                    const errors: string[] = []
                    if (oversized.length > 0) {
                      errors.push(
                        `Tệp vượt quá 10 MB nên không được chọn: ${oversized.map((f) => f.name).join(', ')}.`
                      )
                    }
                    if (files.length + validIncoming.length > 5) {
                      errors.push('Chỉ được đính kèm tối đa 5 tệp cho mỗi báo cáo.')
                    }
                    setError(errors.join(' '))
                    setFiles((previous) => [...previous, ...validIncoming].slice(0, 5))
                    event.target.value = ''
                  }}
                />
              </label>

              {files.length > 0 && (
                <div className="m-files">
                  {files.map((file, index) => (
                    <div key={`${file.name}-${index}`}>
                      <FileText size={17} />
                      <span>{file.name}</span>
                      <button
                        type="button"
                        aria-label={`Bỏ ${file.name}`}
                        onClick={() => setFiles(files.filter((_, i) => i !== index))}
                      >
                        <X size={16} />
                      </button>
                    </div>
                  ))}
                </div>
              )}

              {error && (
                <p className="m-error" role="alert">
                  {error}
                </p>
              )}

              <div className="m-form-actions between">
                <button className="m-button secondary" onClick={() => setStep(2)}>
                  <ArrowLeft size={17} /> Chỉnh sửa
                </button>
                <button
                  className="m-button primary"
                  disabled={saving || (!created && (draftBusy || !!draftConflict))}
                  onClick={created ? onDone : submit}
                >
                  {created ? 'Xem báo cáo' : saving ? 'Đang gửi…' : 'Gửi báo cáo'}{' '}
                  <ArrowRight size={18} />
                </button>
              </div>
            </>
          )}
        </div>

        <aside className="m-create-aside">
          <span className="m-aside-icon">
            <ShieldCheck size={23} />
          </span>
          <h3>Điều gì xảy ra tiếp theo?</h3>
          <ol>
            <li>Báo cáo được ghi nhận vào hệ thống</li>
            <li>Bộ phận phù hợp tiếp nhận và phân công</li>
            <li>Bạn theo dõi tiến độ và trao đổi tại trang báo cáo</li>
          </ol>
          <p>Mọi thông tin gửi lên đều được bảo mật và theo dõi theo định mức thời gian SLA.</p>
        </aside>
      </div>
    </>
  )
}

function ReporterDetail({
  item,
  onClose,
  onUpdated,
}: {
  item: IncidentSummary
  onClose: () => void
  onUpdated: () => void
}) {
  const [detail, setDetail] = useState<IncidentResponse | null>(null)
  const [history, setHistory] = useState<HistoryItem[]>([])
  const [files, setFiles] = useState<AttachmentSummary[]>([])
  const [feedback, setFeedback] = useState<ReporterFeedbackState | null>(null)
  const [replyDrafts, setReplyDrafts] = useState<Record<string, string>>({})
  const [confirmNote, setConfirmNote] = useState('')
  const [feedbackNotice, setFeedbackNotice] = useState('')
  const [newFile, setNewFile] = useState<File | null>(null)
  const [text, setText] = useState('')
  const [locEditOpen, setLocEditOpen] = useState(false)
  const [locBuilding, setLocBuilding] = useState('')
  const [locCode, setLocCode] = useState('')
  const [locDetail, setLocDetail] = useState('')
  const [locReason, setLocReason] = useState('')
  const [locCatalog, setLocCatalog] = useState<CatalogLocation[]>([])
  const [error, setError] = useState('')
  const [conflictNotice, setConflictNotice] = useState('')
  const [forbiddenNotice, setForbiddenNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [tab, setTab] = useState<'info' | 'updates'>('info')
  const [revision, setRevision] = useState(0)

  // Bàn phím: Escape key listener để đóng drawer
  useEffect(() => {
    const handleKeyDown = (e: globalThis.KeyboardEvent) => {
      if (e.key === 'Escape') {
        onClose()
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [onClose])

  // Chuyển tab bằng phím mũi tên WAI-ARIA
  const tabs = ['info', 'updates'] as const
  const handleTabKeyDown = (
    e: KeyboardEvent<HTMLButtonElement>,
    currentTab: 'info' | 'updates'
  ) => {
    const idx = tabs.indexOf(currentTab)
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') {
      setTab(tabs[(idx + 1) % tabs.length])
    } else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') {
      setTab(tabs[(idx - 1 + tabs.length) % tabs.length])
    }
  }

  useEffect(() => {
    let active = true
    Promise.all([
      demoClient.getReporterIncidentDetail(item.id),
      demoClient.getPublicHistory(item.id),
      demoClient.getReporterAttachments(item.id),
      demoClient.getReporterFeedback(item.id).catch(() => null),
    ])
      .then(([d, h, f, fb]) => {
        if (active) {
          setDetail(d)
          setHistory(h)
          setFiles(f)
          setFeedback(fb)
          setError('')
          setConflictNotice('')
          setForbiddenNotice('')
        }
      })
      .catch((err) => {
        if (active) {
          const errObj = err as { error?: { code?: string; status?: number } }
          if (errObj.error?.code === 'forbidden' || errObj.error?.status === 403) {
            setForbiddenNotice('Quyền truy cập bị từ chối: Bạn không có quyền xem báo cáo này.')
          } else if (errObj.error?.code === 'not_found' || errObj.error?.status === 404) {
            setError('Không tìm thấy sự cố được yêu cầu.')
          } else {
            setError(errorText(err))
          }
        }
      })
    return () => {
      active = false
    }
  }, [item.id, revision])

  const reloadLatest = () => {
    setRevision((v) => v + 1)
  }

  const openLocationEdit = () => {
    if (!detail) return
    setLocBuilding(detail.building || '')
    setLocCode(detail.location_id || '')
    setLocDetail(detail.location_detail || '')
    setLocReason('')
    setLocEditOpen(true)
    if (detail.location_status != null && locCatalog.length === 0) {
      demoClient
        .getActiveLocations()
        .then((locs) => setLocCatalog(locs))
        .catch(() => {})
    }
  }

  const submitLocationCorrection = async () => {
    if (!detail || busy) return
    setBusy(true)
    setError('')
    setConflictNotice('')
    setFeedbackNotice('')
    try {
      const usesCatalog = detail.location_status != null
      await demoClient.correctIncidentLocation(detail.id, {
        expected_version: detail.version,
        ...(usesCatalog ? { location_id: locCode } : { building: locBuilding.trim() }),
        location_detail: locDetail.trim() || null,
        reason: locReason.trim(),
      })
      setLocEditOpen(false)
      setLocReason('')
      setFeedbackNotice('Đã đính chính vị trí sự cố.')
      setRevision((v) => v + 1)
      onUpdated()
    } catch (err: unknown) {
      const errObj = err as { error?: { code?: string; status?: number } }
      if (errObj.error?.code === 'version_conflict' || errObj.error?.status === 409) {
        setConflictNotice(
          'Xung đột phiên bản: Báo cáo đã được cập nhật bởi người khác. Vui lòng bấm Tải lại rồi thử lại.'
        )
      } else {
        setError(errorText(err))
      }
    } finally {
      setBusy(false)
    }
  }

  const sendInfoReply = async (requestId: string) => {
    if (!detail || busy) return
    const replyText = (replyDrafts[requestId] || '').trim()
    if (!replyText) return
    setBusy(true)
    setError('')
    setFeedbackNotice('')
    try {
      await demoClient.replyInfoRequest(detail.id, requestId, replyText, detail.version)
      setReplyDrafts((prev) => ({ ...prev, [requestId]: '' }))
      setFeedbackNotice('Đã gửi phản hồi yêu cầu bổ sung trong báo cáo.')
      setRevision((v) => v + 1)
      onUpdated()
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  const sendResolutionDecision = async (decision: 'confirmed' | 'disagreed') => {
    if (!detail || busy) return
    setBusy(true)
    setError('')
    setFeedbackNotice('')
    try {
      await demoClient.confirmResolution(detail.id, decision, confirmNote, detail.version)
      setConfirmNote('')
      setFeedbackNotice(
        decision === 'confirmed'
          ? 'Bạn đã xác nhận sự cố được khắc phục đạt yêu cầu.'
          : 'Đã gửi phản hồi chưa đồng ý kết quả để bộ phận xử lý kiểm tra lại.'
      )
      setRevision((v) => v + 1)
      onUpdated()
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  const supplement = async () => {
    if (!detail || !text.trim()) return
    setBusy(true)
    setError('')
    setConflictNotice('')
    try {
      await demoClient.supplementIncident(detail.id, {
        expected_version: detail.version,
        text: text.trim(),
      })
      setText('')
      setRevision((value) => value + 1)
      onUpdated()
    } catch (err: unknown) {
      const errObj = err as { error?: { code?: string; status?: number } }
      if (errObj.error?.code === 'version_conflict' || errObj.error?.status === 409) {
        setConflictNotice(
          'Xung đột phiên bản: Báo cáo đã được cập nhật bởi một người khác. Nội dung bạn vừa nhập được bảo lưu. Vui lòng bấm Tải lại để lấy thông tin mới nhất.'
        )
      } else if (errObj.error?.code === 'forbidden' || errObj.error?.status === 403) {
        setForbiddenNotice('Quyền truy cập bị từ chối: Báo cáo đã kết thúc hoặc bạn không có quyền sửa đổi.')
      } else {
        setError(errorText(err))
      }
    } finally {
      setBusy(false)
    }
  }

  const upload = async () => {
    if (!detail || !newFile) return
    setBusy(true)
    setError('')
    setConflictNotice('')
    try {
      const signature = Array.from(new Uint8Array(await newFile.slice(0, 8).arrayBuffer()))
      await demoClient.uploadAttachment(
        detail.id,
        {
          filename: newFile.name,
          sizeBytes: newFile.size,
          mimeType: newFile.type,
          signature,
          file: newFile,
        },
        detail.version
      )
      setNewFile(null)
      setRevision((value) => value + 1)
      onUpdated()
    } catch (err: unknown) {
      const errObj = err as { error?: { code?: string; status?: number } }
      if (errObj.error?.code === 'version_conflict' || errObj.error?.status === 409) {
        setConflictNotice(
          'Xung đột phiên bản: Báo cáo đã được cập nhật. Tệp đính kèm chưa thể lưu. Vui lòng bấm Tải lại để thử lại.'
        )
      } else {
        setError(errorText(err))
      }
    } finally {
      setBusy(false)
    }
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
        aria-label={`Chi tiết báo cáo #${item.id.slice(0, 8)}`}
      >
        <div className="m-panel-top">
          <span>
            CHI TIẾT BÁO CÁO · #{item.id.slice(0, 8)}{' '}
            {detail ? `(v${detail.version})` : ''}
          </span>
          <button onClick={onClose} aria-label="Đóng bảng chi tiết" className="m-close-btn">
            <X size={21} />
          </button>
        </div>

        <div className="m-panel-heading">
          <CategoryIcon category={item.category} />
          <h2>{item.title}</h2>
          <div>
            <StatusPill status={item.status} />
            <PriorityPill priority={item.priority} triage={item.triage_required} />
          </div>
        </div>

        <div className="m-panel-tabs" role="tablist" aria-label="Thông tin báo cáo">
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
            Cập nhật & Lịch sử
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
              <strong>Xung đột phiên bản (409 Conflict):</strong>
              <p style={{ margin: '4px 0 8px' }}>{conflictNotice}</p>
              <button
                type="button"
                className="m-button secondary"
                style={{ minHeight: '34px', padding: '0 12px' }}
                onClick={reloadLatest}
              >
                <RefreshCw size={14} /> Tải lại phiên bản mới nhất
              </button>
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
              {feedback && feedback.info_requests.some((r) => r.status === 'open') && (
                <div className="m-alert-box conflict" role="alert">
                  <AlertCircle size={18} style={{ float: 'left', marginRight: '8px' }} />
                  <strong>Nhân viên đang cần bạn bổ sung thông tin:</strong>
                  <p style={{ margin: '4px 0 8px' }}>
                    Có {feedback.info_requests.filter((r) => r.status === 'open').length} yêu cầu bổ sung đang chờ bạn phản hồi trong báo cáo này.
                  </p>
                  <button
                    type="button"
                    className="m-button secondary"
                    style={{ minHeight: '34px', padding: '0 12px' }}
                    onClick={() => setTab('updates')}
                  >
                    Trả lời yêu cầu bổ sung
                  </button>
                </div>
              )}

              <div className="m-detail-grid">
                <div>
                  <span>Bộ phận phụ trách</span>
                  <strong>{detail.department_name || 'Hàng đợi tiếp nhận chung'}</strong>
                </div>
                <div>
                  <span>Người đang xử lý</span>
                  <strong>
                    {detail.assigned_handler_name ||
                      (detail.status === 'reported'
                        ? 'Đang chờ phân công'
                        : detail.status === 'assigned'
                          ? 'Đã chuyển bộ phận phụ trách'
                          : detail.status === 'in_progress'
                            ? 'Đang có nhân viên xử lý'
                            : 'Đã hoàn tất xử lý')}
                  </strong>
                </div>
                <div>
                  <span>Vị trí sự cố</span>
                  <strong>
                    <MapPin size={16} /> {detail.location_status === 'unknown' ? 'Chưa rõ'
                      : detail.location_status === 'not_applicable' ? 'Không áp dụng'
                      : detail.building}
                    {detail.location_detail && ` · ${detail.location_detail}`}
                  </strong>
                  {!['resolved', 'closed'].includes(detail.status) && !locEditOpen && (
                    <button type="button" className="m-text-button" onClick={openLocationEdit}>
                      <MapPin size={16} /> Đính chính vị trí
                    </button>
                  )}
                </div>
                <div>
                  <span>Ngày báo cáo</span>
                  <strong>{formatDate(detail.reported_at)}</strong>
                </div>
                <div>
                  <span>Mức ưu tiên & SLA</span>
                  <strong>
                    {detail.priority === 'p1'
                      ? 'P1 - Khẩn cấp (SLA 15 phút)'
                      : detail.priority === 'p2'
                      ? 'P2 - Cao (SLA 2 giờ)'
                      : detail.priority === 'p3'
                      ? 'P3 - Tiêu chuẩn (SLA 8 giờ)'
                      : 'Chờ phân loại SLA'}
                  </strong>
                </div>
                <div><span>Mức độ nghiêm trọng</span><strong>{formatSeverity(detail.severity)}</strong></div>
                <div><span>Thời điểm quan sát</span><strong>{formatDate(detail.observed_at)}</strong></div>
                <div>
                  <span>Phiên bản hồ sơ</span>
                  <strong>Bản cập nhật v{detail.version}</strong>
                </div>
              </div>

              {locEditOpen && !['resolved', 'closed'].includes(detail.status) && (
                    <div className="m-action-form">
                      <div className="m-action-title">
                        <strong>Đính chính vị trí sự cố</strong>
                        <button type="button" onClick={() => setLocEditOpen(false)} aria-label="Đóng đính chính vị trí">
                          <X size={17} />
                        </button>
                      </div>
                      <label className="m-field">
                        <span>Tòa nhà / khu vực mới <b>*</b></span>
                        {detail.location_status != null ? (
                          <select value={locCode} onChange={(e) => setLocCode(e.target.value)}>
                            <option value="">Chọn địa điểm</option>
                            {locCatalog.map((loc) => (
                              <option key={loc.code} value={loc.code}>
                                {loc.name}
                              </option>
                            ))}
                          </select>
                        ) : (
                          <input value={locBuilding} onChange={(e) => setLocBuilding(e.target.value)} />
                        )}
                      </label>
                      <label className="m-field">
                        Vị trí chi tiết mới
                        <input
                          value={locDetail}
                          onChange={(e) => setLocDetail(e.target.value)}
                          placeholder="Ví dụ: Phòng A2-205"
                        />
                      </label>
                      <label className="m-field">
                        <span>Lý do đính chính (tối thiểu 5 ký tự) <b>*</b></span>
                        <textarea
                          rows={2}
                          value={locReason}
                          onChange={(e) => setLocReason(e.target.value)}
                          placeholder="Mô tả lý do cập nhật vị trí…"
                        />
                      </label>
                      <button
                        type="button"
                        className="m-button primary wide"
                        disabled={
                          busy ||
                          locReason.trim().length < 5 ||
                          (detail.location_status != null ? !locCode : !locBuilding.trim())
                        }
                        onClick={submitLocationCorrection}
                      >
                        {busy ? 'Đang lưu…' : 'Lưu đính chính vị trí'}
                      </button>
                    </div>
              )}

              <h3>Mô tả chi tiết</h3>
              <p className="m-detail-text">{detail.description}</p>

              <h3>Tệp đính kèm ({files.length})</h3>
              {files.length ? (
                <AttachmentList incidentId={detail.id} files={files} />
              ) : (
                <p className="m-muted">Chưa có tệp đính kèm nào được tải lên.</p>
              )}

              {!['resolved', 'closed'].includes(detail.status) && files.length < 5 && (
                <div className="m-add-file">
                  <label className="m-button secondary">
                    <UploadCloud size={16} /> {newFile ? newFile.name : 'Chọn tệp bổ sung'}
                    <input
                      type="file"
                      accept=".png,.jpg,.jpeg,.webp,.pdf"
                      onChange={(event) => {
                        const file = event.target.files?.[0] || null
                        if (file && file.size > 10 * 1024 * 1024) {
                          setError(`Tệp "${file.name}" vượt quá giới hạn 10 MB.`)
                          setNewFile(null)
                          return
                        }
                        setError('')
                        setNewFile(file)
                      }}
                    />
                  </label>
                  <small className="m-muted">PNG, JPG, WebP, PDF · tối đa 10 MB mỗi tệp, 5 tệp mỗi hồ sơ</small>
                  {newFile && (
                    <button className="m-button primary" disabled={busy} onClick={upload}>
                      Tải lên
                    </button>
                  )}
                </div>
              )}
            </>
          ) : (
            <>
              {feedbackNotice && (
                <div className="m-alert-box success" role="status">
                  <strong>Phản hồi:</strong> {feedbackNotice}
                </div>
              )}

              {feedback && feedback.info_requests.length > 0 && (
                <>
                  <h3>Yêu cầu bổ sung từ nhân viên ({feedback.info_requests.length})</h3>
                  {feedback.info_requests.map((req) => (
                    <div className="m-feedback-card" key={req.id}>
                      <h4>
                        {req.requested_by_name || 'Nhân viên xử lý'}{' '}
                        <span className={`m-status ${req.status === 'answered' ? 'resolved' : 'assigned'}`}>
                          <i />
                          {req.status === 'answered' ? 'Đã trả lời' : 'Cần bổ sung'}
                        </span>
                      </h4>
                      <p>{req.prompt}</p>
                      {req.status === 'answered' ? (
                        <p>
                          <strong>Phản hồi của bạn:</strong> {req.reply_text}
                        </p>
                      ) : (
                        <>
                          <textarea
                            rows={2}
                            aria-label="Câu trả lời yêu cầu bổ sung"
                            value={replyDrafts[req.id] || ''}
                            onChange={(e) =>
                              setReplyDrafts((prev) => ({ ...prev, [req.id]: e.target.value }))
                            }
                            placeholder="Nhập câu trả lời trực tiếp cho yêu cầu bổ sung này…"
                          />
                          <button
                            type="button"
                            className="m-button primary"
                            disabled={busy || !(replyDrafts[req.id] || '').trim()}
                            onClick={() => sendInfoReply(req.id)}
                          >
                            Trả lời yêu cầu
                          </button>
                        </>
                      )}
                    </div>
                  ))}
                </>
              )}

              {detail.status === 'resolved' && feedback && (
                <div className="m-feedback-card">
                  <h4>Xác nhận kết quả xử lý</h4>
                  {feedback.resolution_confirmation.status === 'confirmed' ? (
                    <p>
                      <strong>Đã xác nhận đạt yêu cầu</strong>
                      {feedback.resolution_confirmation.note ? `: ${feedback.resolution_confirmation.note}` : '.'}
                    </p>
                  ) : feedback.resolution_confirmation.status === 'disagreed' ? (
                    <p>
                      <strong>Chưa đồng ý kết quả:</strong> {feedback.resolution_confirmation.note}
                    </p>
                  ) : (
                    <>
                      <p>Sự cố đã được đánh dấu giải quyết. Bạn có đồng ý với kết quả xử lý không?</p>
                      <textarea
                        rows={2}
                        aria-label="Ghi chú xác nhận kết quả"
                        value={confirmNote}
                        onChange={(e) => setConfirmNote(e.target.value)}
                        placeholder="Ghi chú xác nhận (bắt buộc tối thiểu 5 ký tự nếu chưa đồng ý)…"
                      />
                      <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                        <button
                          type="button"
                          className="m-button primary"
                          disabled={busy}
                          onClick={() => sendResolutionDecision('confirmed')}
                        >
                          Xác nhận đã khắc phục
                        </button>
                        <button
                          type="button"
                          className="m-button secondary"
                          disabled={busy || confirmNote.trim().length < 5}
                          onClick={() => sendResolutionDecision('disagreed')}
                        >
                          Chưa đồng ý kết quả
                        </button>
                      </div>
                    </>
                  )}
                </div>
              )}

              <h3>Lịch sử cập nhật công khai</h3>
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
                <p className="m-muted">Chưa có cập nhật nào được ghi nhận.</p>
              )}

              {!['resolved', 'closed'].includes(detail.status) && (
                <div className="m-comment">
                  <label className="m-field">
                    Bổ sung thông tin cho báo cáo
                    <textarea
                      rows={3}
                      value={text}
                      onChange={(event) => setText(event.target.value)}
                      placeholder="Nhập thông tin bổ sung về hiện trường hoặc tình huống…"
                    />
                  </label>
                  <button
                    className="m-button primary"
                    disabled={busy || !text.trim()}
                    onClick={supplement}
                  >
                    Gửi cập nhật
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
