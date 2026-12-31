import { useEffect, useState } from 'react'
import { demoClient } from '../api/demo-client.ts'
import type { OutboxEventMock, NotificationMock } from '../mocks/automation-outbox-mock.ts'
import type { UserSummary } from '../types/auth.ts'
import { formatHistoryAction } from './ui-helpers.ts'

const deliveryLabels: Record<string, string> = {
  pending: 'Chờ xử lý', processing: 'Đang xử lý', done: 'Hoàn tất',
  failed: 'Thất bại', sent: 'Đã gửi', uncertain: 'Chưa rõ kết quả',
}

export function AutomationPanel({ user, revision }: { user: UserSummary; revision: number }) {
  const [events, setEvents] = useState<OutboxEventMock[]>([])
  const [notifications, setNotifications] = useState<NotificationMock[]>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [retryId, setRetryId] = useState<string | null>(null)
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [refresh, setRefresh] = useState(0)

  useEffect(() => {
    let active = true
    Promise.all([demoClient.getOutboxEvents(), demoClient.getNotifications()])
      .then(([e, n]) => { if (active) { setEvents(e); setNotifications(n); setError('') } })
      .catch((e: unknown) => { if (active) setError(e instanceof Error ? e.message : 'Không tải được automation') })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [revision, refresh, user.id])

  const retry = async () => {
    if (!retryId || busy || reason.trim().length < 5) return
    setBusy(true)
    try {
      await demoClient.retryOutboxEvent(retryId, reason.trim())
      setRetryId(null); setReason(''); setLoading(true); setRefresh(v => v + 1)
    } catch (e) { setError(e instanceof Error ? e.message : 'Không thể thử lại') }
    finally { setBusy(false) }
  }

  return <section className="m-section m-automation" aria-label="Giám sát automation">
    <h2>Automation và thông báo</h2>
    <p>100 sự kiện gần nhất trong phạm vi quyền. Thông báo chưa rõ kết quả cần kiểm tra thủ công.</p>
    {loading ? <p role="status">Đang tải automation…</p> : error ? <div role="alert">
      <p>{error}</p><button className="m-button secondary" onClick={() => { setLoading(true); setRefresh(v => v + 1) }}>Thử tải lại automation</button>
    </div> : <>
      <p>{events.filter(e => e.status === 'failed').length} sự kiện lỗi · {notifications.filter(n => n.status === 'uncertain').length} thông báo chưa rõ kết quả</p>
      {events.length === 0 ? <p>Chưa có sự kiện automation.</p> : events.map(e => <article key={e.id} className="m-automation-event">
        <strong>{e.incident_title || e.incident_id}</strong><p>{formatHistoryAction(e.event_type)} · {deliveryLabels[e.status] ?? e.status} · lần thử {e.attempt_count}/{e.max_attempts}</p>
        {e.error_message && <p>{e.error_message}</p>}
        {user.role === 'administrator' && e.status === 'failed' && <button className="m-button secondary" onClick={() => { setRetryId(e.id); setReason('') }}>Thử lại sự kiện</button>}
      </article>)}
      {notifications.length > 0 && <h3>Lịch sử gửi thông báo</h3>}
      {notifications.map(n => <article key={n.id} className="m-automation-event">
        <strong>{n.kind === 'email' ? 'Email' : formatHistoryAction(n.kind)}</strong>
        <p>{deliveryLabels[n.status] ?? n.status}{n.error_message && ` · ${n.error_message}`}</p>
      </article>)}
    </>}
    {retryId && <div className="m-automation-retry">
      <label className="m-field">Lý do thử lại automation<textarea value={reason} onChange={e => setReason(e.target.value)} /></label>
      <button className="m-button primary" disabled={busy || reason.trim().length < 5} onClick={retry}>{busy ? 'Đang gửi…' : 'Xác nhận thử lại'}</button>
      <button className="m-button secondary" disabled={busy} onClick={() => setRetryId(null)}>Hủy thử lại</button>
    </div>}
  </section>
}
