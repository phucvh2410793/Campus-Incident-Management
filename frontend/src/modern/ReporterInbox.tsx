import { useEffect, useState } from 'react'
import { Bell, CheckCheck, ChevronRight, Database, Inbox, RefreshCw } from 'lucide-react'
import { demoClient } from '../api/demo-client.ts'
import {
  reporterExperienceAdapter,
  type ExperienceAdapterMode,
  type InboxNotificationItem,
} from '../api/reporter-experience-adapter.ts'
import { CursorPager } from './CursorPager.tsx'
import { ErrorState, Loading } from './ReporterWorkspace.tsx'
import { errorText, formatDate } from './ui-helpers.ts'

const INBOX_PAGE_SIZE = 20

export function ReporterInbox({
  onOpenIncident,
  onUnreadChanged,
}: {
  onOpenIncident: (incidentId: string, deepLink: string) => void
  onUnreadChanged?: (count: number) => void
}) {
  const [items, setItems] = useState<InboxNotificationItem[]>([])
  const [unreadCount, setUnreadCount] = useState(0)
  const [unreadOnly, setUnreadOnly] = useState(false)
  const [cursors, setCursors] = useState<Array<string | undefined>>([undefined])
  const [nextCursor, setNextCursor] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [actionError, setActionError] = useState('')
  const [busy, setBusy] = useState(false)
  const [revision, setRevision] = useState(0)
  const [adapterMode, setAdapterMode] = useState<ExperienceAdapterMode>(() =>
    reporterExperienceAdapter.getMode()
  )
  const cursor = cursors.at(-1)

  const refresh = () => {
    setLoading(true)
    setError('')
    setActionError('')
    setCursors([undefined])
    setRevision((v) => v + 1)
  }

  const toggleAdapterMode = () => {
    const next: ExperienceAdapterMode = adapterMode === 'real' ? 'mock' : 'real'
    demoClient.setReporterAdapterMode(next)
    setAdapterMode(next)
    refresh()
  }

  useEffect(() => {
    let active = true
    demoClient
      .getPersonalInbox({ unread_only: unreadOnly, limit: INBOX_PAGE_SIZE, cursor })
      .then((res) => {
        if (!active) return
        setItems(res.items)
        setNextCursor(res.next_cursor)
        setUnreadCount(res.unread_count)
        onUnreadChanged?.(res.unread_count)
        setError('')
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
  }, [revision, unreadOnly, adapterMode, cursor, onUnreadChanged])

  const markAllRead = async () => {
    if (busy || unreadCount === 0) return
    setBusy(true)
    setActionError('')
    try {
      await demoClient.markAllInboxRead()
      refresh()
    } catch (err) {
      setActionError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  const openNotification = async (item: InboxNotificationItem) => {
    if (busy) return
    setBusy(true)
    setActionError('')
    try {
      const link = await demoClient.openInboxDeepLink(item.id)
      if (!item.is_read) {
        await demoClient.markInboxRead(item.id).catch(() => {})
      }
      onOpenIncident(link.incident_id, link.deep_link)
    } catch (err) {
      setActionError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <section className="m-page-heading">
        <div>
          <span className="m-eyebrow">HỘP THƯ CÁ NHÂN</span>
          <h1>Thông báo của bạn</h1>
          <p>Theo dõi yêu cầu bổ sung, cập nhật tiến độ và mở thẳng hồ sơ sự cố liên quan.</p>
        </div>
        <div style={{ display: 'flex', gap: '10px', alignItems: 'center', flexWrap: 'wrap' }}>
          {import.meta.env.DEV && (
            <button
              type="button"
              className={`m-adapter-toggle ${adapterMode === 'real' ? 'real' : 'mock'}`}
              onClick={toggleAdapterMode}
              aria-label={`Chế độ kết nối inbox: ${adapterMode === 'real' ? 'API Thật' : 'Mock Adapter'}`}
            >
              <Database size={15} />
              <span>Nguồn: {adapterMode === 'real' ? 'API Thật (DB)' : 'Mock Adapter'}</span>
            </button>
          )}
          <button
            type="button"
            className="m-button secondary"
            disabled={busy || unreadCount === 0}
            onClick={markAllRead}
          >
            <CheckCheck size={16} /> Đánh dấu tất cả đã đọc ({unreadCount})
          </button>
          <button type="button" className="m-button secondary" onClick={refresh}>
            <RefreshCw size={16} /> Làm mới
          </button>
        </div>
      </section>

      {actionError && (
        <div className="m-alert-box forbidden" role="alert">
          <strong>Không thể mở thông báo:</strong>
          <p style={{ margin: '4px 0 0' }}>{actionError}</p>
        </div>
      )}

      <section className="m-section">
        <div className="m-section-heading">
          <div>
            <h2>Danh sách thông báo</h2>
            <p>{unreadCount > 0 ? `${unreadCount} thông báo chưa đọc` : 'Bạn đã đọc hết thông báo'}</p>
          </div>
          <div style={{ display: 'flex', gap: '8px' }} role="tablist" aria-label="Bộ lọc hộp thư">
            <button
              type="button"
              role="tab"
              aria-selected={!unreadOnly}
              className={`m-button ${!unreadOnly ? 'primary' : 'secondary'}`}
              onClick={() => {
                setLoading(true)
                setCursors([undefined])
                setUnreadOnly(false)
              }}
            >
              Tất cả
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={unreadOnly}
              className={`m-button ${unreadOnly ? 'primary' : 'secondary'}`}
              onClick={() => {
                setLoading(true)
                setCursors([undefined])
                setUnreadOnly(true)
              }}
            >
              Chưa đọc ({unreadCount})
            </button>
          </div>
        </div>

        {loading ? (
          <Loading />
        ) : error ? (
          <ErrorState message={error} retry={refresh} />
        ) : items.length ? (
          <div className="m-inbox-list">
            {items.map((item) => (
              <div
                key={item.id}
                role="button"
                tabIndex={0}
                className={`m-inbox-row ${item.is_read ? 'read' : 'unread'}`}
                onClick={() => openNotification(item)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault()
                    openNotification(item)
                  }
                }}
              >
                <span className={`m-inbox-dot ${item.is_read ? '' : 'active'}`} aria-hidden="true">
                  <Bell size={16} />
                </span>
                <div className="m-inbox-body">
                  <strong>
                    {item.title}
                    {!item.is_read && <span className="m-unread-pill">Mới</span>}
                  </strong>
                  <p>{item.summary}</p>
                  <small>
                    Hồ sơ #{item.incident_id.slice(0, 8)} · {formatDate(item.occurred_at)}
                  </small>
                </div>
                <ChevronRight size={18} className="m-row-chevron" aria-hidden="true" />
              </div>
            ))}
          </div>
        ) : (
          <div className="m-empty">
            <Inbox size={31} />
            <h3>{unreadOnly ? 'Không có thông báo chưa đọc' : 'Hộp thư thông báo đang trống'}</h3>
            <p>
              {unreadOnly
                ? 'Bạn đã xem hết các thông báo mới.'
                : 'Khi nhân viên yêu cầu bổ sung hoặc cập nhật tiến độ báo cáo, thông báo sẽ hiện tại đây.'}
            </p>
          </div>
        )}
        {!loading && !error && (
          <CursorPager
            page={cursors.length}
            hasNext={Boolean(nextCursor)}
            onPrevious={() => {
              setLoading(true)
              setCursors((prev) => prev.slice(0, -1))
            }}
            onNext={() => {
              if (nextCursor) {
                setLoading(true)
                setCursors((prev) => [...prev, nextCursor])
              }
            }}
          />
        )}
      </section>
    </>
  )
}
