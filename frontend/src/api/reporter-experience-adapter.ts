/**
 * Task N6-NC10-01: Adapter Nối Draft Server (N2), Phản hồi / Xác nhận (N4) và Personal Inbox (N5)
 * - Hỗ trợ song song chế độ API Thật (Real Backend) và Mock Adapter (Demo/Offline).
 * - Đảm bảo cô lập tuyệt đối theo tài khoản (per-user isolation): nháp và inbox không lẫn giữa các user.
 * - Xử lý chuẩn xác xung đột nháp (409 draft_conflict), lỗi quyền (403/404) và validation (422).
 */

import type { UserSummary } from '../types/auth.ts'
import type { Category } from '../types/incident.ts'
import { MOCK_USERS } from '../mocks/mock-users.ts'

export type ExperienceAdapterMode = 'real' | 'mock'

export interface DraftPayload {
  category: Category
  title: string
  building: string
  location_status?: 'known' | 'unknown' | 'not_applicable'
  location_detail: string
  description: string
  observed_at: string
  answers: Record<string, unknown>
}

export interface ServerDraft {
  id: string
  owner_id: string
  version: number
  updated_at: string
  payload: DraftPayload
}

export interface InfoRequestItem {
  id: string
  incident_id: string
  prompt: string
  requested_by: string
  requested_by_name?: string | null
  requested_at: string
  status: 'open' | 'answered'
  reply_text: string | null
  replied_at: string | null
}

export interface ResolutionConfirmation {
  status: 'pending' | 'confirmed' | 'disagreed'
  note: string | null
  updated_at: string | null
}

export interface ReporterFeedbackState {
  incident_id: string
  info_requests: InfoRequestItem[]
  resolution_confirmation: ResolutionConfirmation
}

export interface InboxNotificationItem {
  id: string
  event_id: string
  event_type: string
  kind: string
  incident_id: string
  recipient_user_id: string
  title: string
  summary: string
  deep_link: string
  is_read: boolean
  read_at: string | null
  occurred_at: string
  created_at: string
}

export interface InboxListResult {
  items: InboxNotificationItem[]
  next_cursor: string | null
  unread_count: number
}

export interface InboxOpenLinkResult {
  notification_id: string
  incident_id: string
  deep_link: string
  can_access: boolean
}

const DEFAULT_REPORTER_ID = MOCK_USERS['user-reporter'].id

const makeInitialFeedback = (): Record<string, ReporterFeedbackState> => ({
  '2ee24992-34d3-4955-9e5c-f7446fd42393': {
    incident_id: '2ee24992-34d3-4955-9e5c-f7446fd42393',
    info_requests: [
      {
        id: 'req-info-001',
        incident_id: '2ee24992-34d3-4955-9e5c-f7446fd42393',
        prompt: 'Vui lòng cho biết nước có đang chảy vào bên trong tủ điện hay chỉ ướt mặt ngoài hành lang?',
        requested_by: 'Phạm Văn Nam (KTV Cơ sở vật chất)',
        requested_at: '2026-10-15T08:12:00Z',
        status: 'open',
        reply_text: null,
        replied_at: null,
      },
    ],
    resolution_confirmation: {
      status: 'pending',
      note: null,
      updated_at: null,
    },
  },
  '65e81233-34d3-4955-9e5c-f7446fd42397': {
    incident_id: '65e81233-34d3-4955-9e5c-f7446fd42397',
    info_requests: [],
    resolution_confirmation: {
      status: 'pending',
      note: null,
      updated_at: null,
    },
  },
})

const makeInitialInbox = (): InboxNotificationItem[] => [
  {
    id: '90000000-0000-4000-8000-000000000001',
    event_id: '91000000-0000-4000-8000-000000000001',
    event_type: 'incident.info_requested',
    kind: 'info_request',
    incident_id: '2ee24992-34d3-4955-9e5c-f7446fd42393',
    recipient_user_id: DEFAULT_REPORTER_ID,
    title: 'Nhân viên yêu cầu bổ sung thông tin',
    summary: 'KTV Cơ sở vật chất cần bạn xác nhận thêm về tình trạng rò nước gần tủ điện phòng thí nghiệm.',
    deep_link: '/incidents/2ee24992-34d3-4955-9e5c-f7446fd42393',
    is_read: false,
    read_at: null,
    occurred_at: '2026-10-15T08:12:00Z',
    created_at: '2026-10-15T08:12:05Z',
  },
  {
    id: '90000000-0000-4000-8000-000000000002',
    event_id: '91000000-0000-4000-8000-000000000002',
    event_type: 'incident.status_changed',
    kind: 'resolution_ready',
    incident_id: '65e81233-34d3-4955-9e5c-f7446fd42397',
    recipient_user_id: DEFAULT_REPORTER_ID,
    title: 'Sự cố đã được xử lý · Chờ bạn xác nhận',
    summary: 'Báo cáo "Bóng đèn hành lang tầng 3 nhấp nháy" đã chuyển sang Đã giải quyết. Mời bạn xác nhận kết quả.',
    deep_link: '/incidents/65e81233-34d3-4955-9e5c-f7446fd42397',
    is_read: false,
    read_at: null,
    occurred_at: '2026-10-14T16:30:00Z',
    created_at: '2026-10-14T16:30:05Z',
  },
  {
    id: '90000000-0000-4000-8000-000000000003',
    event_id: '91000000-0000-4000-8000-000000000003',
    event_type: 'incident.assigned',
    kind: 'status_update',
    incident_id: '4ab12100-34d3-4955-9e5c-f7446fd42394',
    recipient_user_id: DEFAULT_REPORTER_ID,
    title: 'Báo cáo đã được tiếp nhận xử lý',
    summary: 'Đội Điện và an toàn đã tiếp nhận sự cố ổ cắm điện phát ra tiếng lách tách.',
    deep_link: '/incidents/4ab12100-34d3-4955-9e5c-f7446fd42394',
    is_read: true,
    read_at: '2026-10-15T08:40:00Z',
    occurred_at: '2026-10-15T08:37:00Z',
    created_at: '2026-10-15T08:37:02Z',
  },
  {
    id: '90000000-0000-4000-8000-000000000099',
    event_id: '91000000-0000-4000-8000-000000000099',
    event_type: 'incident.status_changed',
    kind: 'status_update',
    incident_id: '99999999-34d3-4955-9e5c-f7446fd42399',
    recipient_user_id: 'user-other-reporter-isolated',
    title: 'Thông báo riêng của tài khoản khác',
    summary: 'Bản ghi kiểm thử cô lập tài khoản — không được hiển thị cho tài khoản khác.',
    deep_link: '/incidents/99999999-34d3-4955-9e5c-f7446fd42399',
    is_read: false,
    read_at: null,
    occurred_at: '2026-10-15T09:00:00Z',
    created_at: '2026-10-15T09:00:05Z',
  },
  {
    id: '90000000-0000-4000-8000-000000000101',
    event_id: '91000000-0000-4000-8000-000000000101',
    event_type: 'incident.escalated',
    kind: 'sla_escalation',
    incident_id: '2ee24992-34d3-4955-9e5c-f7446fd42393',
    recipient_user_id: MOCK_USERS['user-manager-csvc'].id,
    title: 'Cảnh báo quá hạn SLA · Rò nước gần tủ điện',
    summary: 'Sự cố P1 thuộc Cơ sở vật chất đã vượt mốc tiếp nhận 15 phút, cần phân công xử lý ngay.',
    deep_link: '/staff/incidents/2ee24992-34d3-4955-9e5c-f7446fd42393',
    is_read: false,
    read_at: null,
    occurred_at: '2026-10-15T08:21:00Z',
    created_at: '2026-10-15T08:21:05Z',
  },
  {
    id: '90000000-0000-4000-8000-000000000102',
    event_id: '91000000-0000-4000-8000-000000000102',
    event_type: 'incident.reported',
    kind: 'triage_required',
    incident_id: '6bc34211-34d3-4955-9e5c-f7446fd42395',
    recipient_user_id: MOCK_USERS['user-admin'].id,
    title: 'Hồ sơ mới chờ phân loại thủ công (Triage)',
    summary: 'Sự cố "Có vũng nước đọng ở sảnh không rõ nguyên nhân" đang chờ phân loại bộ phận phụ trách.',
    deep_link: '/staff/incidents/6bc34211-34d3-4955-9e5c-f7446fd42395',
    is_read: false,
    read_at: null,
    occurred_at: '2026-10-15T09:05:00Z',
    created_at: '2026-10-15T09:05:02Z',
  },
]

class ReporterExperienceAdapter {
  private mode: ExperienceAdapterMode = 'real'
  private token: string | null = null
  private baseUrl = '/api/v1'

  private draftsByUser = new Map<string, ServerDraft>()
  private feedbackByIncident: Record<string, ReporterFeedbackState> = makeInitialFeedback()
  private inboxItems: InboxNotificationItem[] = makeInitialInbox()

  constructor() {
    if (import.meta.env?.PROD) return
    if (typeof window !== 'undefined') {
      const saved = window.localStorage?.getItem('cim_reporter_adapter_mode') as ExperienceAdapterMode | null
      if (saved === 'real' || saved === 'mock') {
        this.mode = saved
      }
    }
  }

  getMode(): ExperienceAdapterMode {
    return this.mode
  }

  setMode(mode: ExperienceAdapterMode): void {
    if (import.meta.env?.PROD) return
    this.mode = mode
  }

  setBaseUrl(url: string): void {
    this.baseUrl = url.replace(/\/$/, '')
  }

  setBearerToken(token: string | null): void {
    this.token = token
  }

  reset(): void {
    this.draftsByUser.clear()
    this.feedbackByIncident = makeInitialFeedback()
    this.inboxItems = makeInitialInbox()
  }

  /** Helper cho chế độ mock N7-NC10-01: nhân viên tạo yêu cầu bổ sung thông tin */
  addMockInfoRequest(incidentId: string, prompt: string, requestedBy: string): InfoRequestItem {
    if (!this.feedbackByIncident[incidentId]) {
      this.feedbackByIncident[incidentId] = {
        incident_id: incidentId,
        info_requests: [],
        resolution_confirmation: { status: 'pending', note: null, updated_at: null },
      }
    }
    const created: InfoRequestItem = {
      id: `req-info-${Date.now()}`,
      incident_id: incidentId,
      prompt,
      requested_by: requestedBy,
      requested_at: new Date().toISOString(),
      status: 'open',
      reply_text: null,
      replied_at: null,
    }
    this.feedbackByIncident[incidentId].info_requests.push(created)
    return { ...created }
  }

  hasOpenMockInfoRequest(incidentId: string): boolean {
    return Boolean(this.feedbackByIncident[incidentId]?.info_requests.some((r) => r.status === 'open'))
  }

  private authHeaders(): HeadersInit {
    const headers: Record<string, string> = { 'Content-Type': 'application/json' }
    if (this.token) headers['Authorization'] = `Bearer ${this.token}`
    return headers
  }

  private assertAuthenticated(actor: UserSummary | null | undefined): UserSummary {
    if (!actor) {
      throw {
        error: {
          code: 'unauthenticated',
          message: 'Phiên đăng nhập đã hết hạn (401). Vui lòng đăng nhập lại.',
          status: 401,
        },
      }
    }
    return actor
  }

  private async handleFetchError(res: Response): Promise<never> {
    let body: {
      error?: { code?: string; message?: string; latest_draft?: ServerDraft }
      latest_draft?: ServerDraft
    } = {}
    try {
      body = await res.json()
    } catch {
      // non-JSON
    }
    const code =
      body.error?.code ||
      (res.status === 401
        ? 'unauthenticated'
        : res.status === 403
        ? 'forbidden'
        : res.status === 404
        ? 'not_found'
        : res.status === 409
        ? 'draft_conflict'
        : res.status === 422
        ? 'validation_error'
        : 'server_error')
    throw {
      error: {
        code,
        message:
          body.error?.message ||
          (res.status === 409
            ? 'Xung đột phiên bản (409): Dữ liệu đã thay đổi ở phiên khác. Vui lòng tải lại bản mới nhất.'
            : res.status === 403
            ? 'Từ chối truy cập (403): Bạn không có quyền thực hiện thao tác này.'
            : res.status === 404
            ? 'Không tìm thấy dữ liệu yêu cầu (404).'
            : `Lỗi máy chủ (${res.status}).`),
        status: res.status,
        latest_draft: body.error?.latest_draft || body.latest_draft,
      },
    }
  }

  // ============================================================================
  // 1. DRAFT SERVER API (N2 /api/v1/incidents/drafts/current)
  // ============================================================================

  async getDraft(actor: UserSummary | null): Promise<ServerDraft | null> {
    const user = this.assertAuthenticated(actor)
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/incidents/drafts/current`, {
        method: 'GET',
        headers: this.authHeaders(),
      })
      if (res.status === 404 || res.status === 204) return null
      if (!res.ok) await this.handleFetchError(res)
      return await res.json()
    }
    const found = this.draftsByUser.get(user.id)
    return found ? structuredClone(found) : null
  }

  async saveDraft(
    payload: DraftPayload,
    expectedVersion: number | null,
    actor: UserSummary | null,
    expectedId?: string
  ): Promise<ServerDraft> {
    const user = this.assertAuthenticated(actor)
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/incidents/drafts/current`, {
        method: 'PUT',
        headers: this.authHeaders(),
        body: JSON.stringify({
          expected_version: expectedVersion,
          expected_id: expectedId,
          payload,
        }),
      })
      if (!res.ok) await this.handleFetchError(res)
      return await res.json()
    }
    const existing = this.draftsByUser.get(user.id)
    if ((existing?.version ?? null) !== expectedVersion || (expectedId && existing?.id !== expectedId)) {
      throw {
        error: {
          code: 'draft_conflict',
          message: `Xung đột bản nháp (409): Bản nháp trên máy chủ đã là v${existing?.version ?? 0} (bạn đang gửi v${expectedVersion}). Vui lòng tải bản nháp mới nhất.`,
          status: 409,
          latest_draft: structuredClone(existing),
        },
      }
    }
    const next: ServerDraft = {
      id: existing?.id || crypto.randomUUID(),
      owner_id: user.id,
      version: (existing?.version || 0) + 1,
      updated_at: new Date().toISOString(),
      payload: structuredClone(payload),
    }
    this.draftsByUser.set(user.id, next)
    return structuredClone(next)
  }

  async deleteDraft(actor: UserSummary | null, expectedVersion?: number, expectedId?: string): Promise<void> {
    const user = this.assertAuthenticated(actor)
    if (this.mode === 'real') {
      if (expectedVersion === undefined) return
      const query = new URLSearchParams({ expected_version: String(expectedVersion) })
      if (expectedId) query.set('expected_id', expectedId)
      const res = await fetch(`${this.baseUrl}/incidents/drafts/current?${query}`, {
        method: 'DELETE',
        headers: this.authHeaders(),
      })
      if (res.status === 404 || res.status === 204 || res.ok) return
      await this.handleFetchError(res)
    }
    const current = this.draftsByUser.get(user.id)
    if (current && ((expectedVersion !== undefined && current.version !== expectedVersion) || (expectedId && current.id !== expectedId))) {
      throw { error: { code: 'draft_conflict', status: 409, message: 'Bản nháp đã thay đổi.' } }
    }
    this.draftsByUser.delete(user.id)
  }

  // ============================================================================
  // 2. YÊU CẦU BỔ SUNG & XÁC NHẬN KẾT QUẢ (N4)
  // ============================================================================

  async requestInformation(incidentId: string, text: string, version: number, actor: UserSummary | null): Promise<InfoRequestItem> {
    const user = this.assertAuthenticated(actor)
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/incidents/${incidentId}/info-requests`, {
        method: 'POST', headers: this.authHeaders(),
        body: JSON.stringify({ text, expected_version: version }),
      })
      if (!res.ok) await this.handleFetchError(res)
      return await res.json()
    }
    const state = await this.getFeedback(incidentId, user)
    const request: InfoRequestItem = {
      id: crypto.randomUUID(), incident_id: incidentId, prompt: text,
      requested_by: user.display_name, requested_at: new Date().toISOString(),
      status: 'open', reply_text: null, replied_at: null,
    }
    state.info_requests.push(request)
    this.feedbackByIncident[incidentId] = state
    return request
  }

  async getFeedback(incidentId: string, actor: UserSummary | null): Promise<ReporterFeedbackState> {
    this.assertAuthenticated(actor)
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/incidents/${incidentId}/feedback`, {
        method: 'GET',
        headers: this.authHeaders(),
      })
      if (res.status === 404) {
        return {
          incident_id: incidentId,
          info_requests: [],
          resolution_confirmation: { status: 'pending', note: null, updated_at: null },
        }
      }
      if (!res.ok) await this.handleFetchError(res)
      return await res.json()
    }
    const found = this.feedbackByIncident[incidentId]
    if (!found) {
      return {
        incident_id: incidentId,
        info_requests: [],
        resolution_confirmation: { status: 'pending', note: null, updated_at: null },
      }
    }
    return structuredClone(found)
  }

  async replyInfoRequest(
    incidentId: string,
    requestId: string,
    replyText: string,
    expectedVersion: number,
    actor: UserSummary | null
  ): Promise<InfoRequestItem> {
    this.assertAuthenticated(actor)
    if (!replyText.trim() || replyText.trim().length < 3) {
      throw {
        error: {
          code: 'validation_error',
          message: 'Nội dung trả lời yêu cầu bổ sung phải có ít nhất 3 ký tự.',
          status: 422,
        },
      }
    }
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/incidents/${incidentId}/info-requests/${requestId}/reply`, {
        method: 'POST',
        headers: this.authHeaders(),
        body: JSON.stringify({ text: replyText.trim(), expected_version: expectedVersion }),
      })
      if (!res.ok) await this.handleFetchError(res)
      return await res.json()
    }
    const state = this.feedbackByIncident[incidentId]
    const req = state?.info_requests.find((r) => r.id === requestId)
    if (!req) {
      throw { error: { code: 'not_found', message: 'Không tìm thấy yêu cầu bổ sung tương ứng.', status: 404 } }
    }
    req.status = 'answered'
    req.reply_text = replyText.trim()
    req.replied_at = new Date().toISOString()
    return { ...req }
  }

  async confirmResolution(
    incidentId: string,
    decision: 'confirmed' | 'disagreed',
    note: string,
    expectedVersion: number,
    actor: UserSummary | null
  ): Promise<ResolutionConfirmation> {
    this.assertAuthenticated(actor)
    if (decision === 'disagreed' && note.trim().length < 5) {
      throw {
        error: {
          code: 'validation_error',
          message: 'Khi chưa đồng ý kết quả xử lý, vui lòng ghi rõ lý do (tối thiểu 5 ký tự).',
          status: 422,
        },
      }
    }
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/incidents/${incidentId}/resolution-confirmation`, {
        method: 'POST',
        headers: this.authHeaders(),
        body: JSON.stringify({
          decision,
          note: note.trim() || null,
          expected_version: expectedVersion,
        }),
      })
      if (!res.ok) await this.handleFetchError(res)
      return await res.json()
    }
    if (!this.feedbackByIncident[incidentId]) {
      this.feedbackByIncident[incidentId] = {
        incident_id: incidentId,
        info_requests: [],
        resolution_confirmation: { status: 'pending', note: null, updated_at: null },
      }
    }
    const updated: ResolutionConfirmation = {
      status: decision,
      note: note.trim() || null,
      updated_at: new Date().toISOString(),
    }
    this.feedbackByIncident[incidentId].resolution_confirmation = updated
    return { ...updated }
  }

  // ============================================================================
  // 3. PERSONAL WEB INBOX (N5 /api/v1/inbox/*)
  // ============================================================================

  async getInbox(
    actor: UserSummary | null,
    params?: { unread_only?: boolean; limit?: number; cursor?: string }
  ): Promise<InboxListResult> {
    const user = this.assertAuthenticated(actor)
    if (this.mode === 'real') {
      const query = new URLSearchParams()
      if (params?.unread_only) query.set('unread_only', 'true')
      if (params?.limit) query.set('limit', String(params.limit))
      if (params?.cursor) query.set('cursor', params.cursor)
      const qs = query.toString()
      const res = await fetch(`${this.baseUrl}/inbox${qs ? `?${qs}` : ''}`, {
        method: 'GET',
        headers: this.authHeaders(),
      })
      if (!res.ok) await this.handleFetchError(res)
      return await res.json()
    }
    const mine = this.inboxItems.filter((n) => n.recipient_user_id === user.id)
    const unread_count = mine.filter((n) => !n.is_read).length
    const filtered = params?.unread_only ? mine.filter((n) => !n.is_read) : mine
    return {
      items: filtered.map((n) => ({ ...n })),
      next_cursor: null,
      unread_count,
    }
  }

  async getUnreadCount(actor: UserSummary | null): Promise<number> {
    const user = this.assertAuthenticated(actor)
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/inbox/unread-count`, {
        method: 'GET',
        headers: this.authHeaders(),
      })
      if (!res.ok) await this.handleFetchError(res)
      const data = await res.json()
      return Number(data.unread_count || 0)
    }
    return this.inboxItems.filter((n) => n.recipient_user_id === user.id && !n.is_read).length
  }

  async markInboxRead(notificationId: string, actor: UserSummary | null): Promise<{ id: string; is_read: boolean; read_at: string }> {
    const user = this.assertAuthenticated(actor)
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/inbox/${notificationId}/read`, {
        method: 'POST',
        headers: this.authHeaders(),
      })
      if (!res.ok) await this.handleFetchError(res)
      return await res.json()
    }
    const item = this.inboxItems.find((n) => n.id === notificationId && n.recipient_user_id === user.id)
    if (!item) {
      throw { error: { code: 'not_found', message: 'Không tìm thấy thông báo thuộc tài khoản của bạn.', status: 404 } }
    }
    item.is_read = true
    item.read_at = new Date().toISOString()
    return { id: item.id, is_read: true, read_at: item.read_at }
  }

  async markAllInboxRead(actor: UserSummary | null): Promise<{ updated_count: number; unread_count: number }> {
    const user = this.assertAuthenticated(actor)
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/inbox/read-all`, {
        method: 'POST',
        headers: this.authHeaders(),
      })
      if (!res.ok) await this.handleFetchError(res)
      return await res.json()
    }
    let updated_count = 0
    const now = new Date().toISOString()
    for (const item of this.inboxItems) {
      if (item.recipient_user_id === user.id && !item.is_read) {
        item.is_read = true
        item.read_at = now
        updated_count++
      }
    }
    return { updated_count, unread_count: 0 }
  }

  async openInboxDeepLink(notificationId: string, actor: UserSummary | null): Promise<InboxOpenLinkResult> {
    const user = this.assertAuthenticated(actor)
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/inbox/${notificationId}/open`, {
        method: 'GET',
        headers: this.authHeaders(),
      })
      if (!res.ok) await this.handleFetchError(res)
      return await res.json()
    }
    const item = this.inboxItems.find((n) => n.id === notificationId && n.recipient_user_id === user.id)
    if (!item) {
      throw {
        error: {
          code: 'not_found',
          message: 'Thông báo không tồn tại hoặc không thuộc tài khoản của bạn.',
          status: 404,
        },
      }
    }
    return {
      notification_id: item.id,
      incident_id: item.incident_id,
      deep_link: item.deep_link,
      can_access: true,
    }
  }
}

export const reporterExperienceAdapter = new ReporterExperienceAdapter()
