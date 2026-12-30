/**
 * Task N7-W08: Staff API Adapter kết nối Backend API thật (N1 / N2 / N3 / N4 / N5)
 * Cung cấp cầu nối Adapter chuẩn cho Staff & Management Console:
 * - Hỗ trợ cả 2 chế độ: API Thật (Real Backend qua DB) và Mock Adapter (Dự phòng / Demo).
 * - Hoàn thành chu trình vòng đời sự cố cốt lõi: Triage → assign → ack → resolve → close.
 * - Tuân thủ Optimistic Concurrency Control (expected_version, 409 conflict).
 */

import type { UserSummary } from '../types/auth.ts'
import type {
  IncidentResponse,
  Comment,
  HistoryItem,
  AttachmentSummary,
  Priority,
  Status,
} from '../types/incident.ts'
import {
  mockN7StaffRoleApi,
  type AssignInput,
  type TriageInput,
  type PriorityInput,
  type AddCommentInput,
  type StatusTransitionInput,
  type DispositionInput,
  type PermissionStatus,
} from '../mocks/n7-role-mock-api.ts'
import { DEPARTMENTS, MOCK_USERS } from '../mocks/mock-users.ts'
import { adminCatalogAdapter } from './admin-catalog-adapter.ts'
import { reporterExperienceAdapter } from './reporter-experience-adapter.ts'
import {
  mockAutomationOutboxApi,
  type OutboxEventMock,
  type NotificationMock,
} from '../mocks/automation-outbox-mock.ts'

export type AdapterMode = 'real' | 'mock'

const demoDepartmentIds: Record<string, string> = {
  'dept-csvc': '20000000-0000-4000-8000-000000000001',
  'dept-dien': '20000000-0000-4000-8000-000000000002',
  'dept-it': '20000000-0000-4000-8000-000000000003',
  'dept-triage': '20000000-0000-4000-8000-000000000004',
}
export const realDepartmentId = (id: string) => demoDepartmentIds[id] || id
export const departmentName = (id: string | null) => {
  if (!id) return 'Chưa gán'
  const alias = Object.keys(demoDepartmentIds).find(key => demoDepartmentIds[key] === id) || id
  return DEPARTMENTS[alias]?.name || adminCatalogAdapter.getMockDepartmentById(id)?.name || id
}
const realHandlerId = (id: string | null) => id === 'user-handler-csvc'
  ? '10000000-0000-4000-8000-000000000002' : id
export const handlerName = (id: string | null) => {
  if (!id) return 'Chưa chỉ định'
  if (id === '10000000-0000-4000-8000-000000000002') return 'Demo Handler'
  return Object.values(MOCK_USERS).find(user => user.id === id)?.display_name || `Nhân viên ${id.slice(0, 8)}`
}

export interface StaffQueueParams {
  department_id?: string
  priority?: Priority
  status?: Status
  category?: string
  search?: string
  sla_state?: 'safe' | 'warning' | 'overdue' | 'met' | 'unassigned'
  triage_required?: boolean
  handler_id?: string
  reported_from?: string
  reported_to?: string
  queue?: 'awaiting_information' | 'unassigned'
  tab?: string
  cursor?: string
  limit?: number
}

export interface LocationCorrectionInput {
  expected_version: number
  building?: string
  location_id?: string
  location_detail: string | null
  reason: string
}

export interface LocationCorrectionResult {
  incident_id: string
  building: string
  location_detail: string | null
  version: number
  location_id?: string | null
  location_status?: IncidentResponse['location_status']
}

export interface PaginatedResult<T> {
  items: T[]
  total: number
  current_page: number
  total_pages: number
  next_cursor: string | null
  prev_cursor: string | null
}

export interface DashboardSummary {
  total: number
  active: number
  unacknowledged: number
  awaiting_information: number
  overdue: number
  in_progress: number
  resolved_or_closed: number
  urgent_items: IncidentResponse[]
}

export interface TransitionInput {
  expected_version: number
  target_status: Status
  resolution?: string
  reason?: string | null
}

class StaffApiAdapter {
  private mode: AdapterMode = 'real'
  private token: string | null = null
  private baseUrl = '/api/v1'

  constructor() {
    if (import.meta.env?.PROD) return
    // Tự động kiểm tra nếu có cấu hình môi trường hoặc cờ lưu tạm
    if (typeof window !== 'undefined') {
      const savedMode = window.localStorage?.getItem('cim_adapter_mode') as AdapterMode | null
      if (savedMode === 'real' || savedMode === 'mock') {
        this.mode = savedMode
      }
    }
  }

  getMode(): AdapterMode {
    return this.mode
  }

  setMode(mode: AdapterMode): void {
    if (import.meta.env?.PROD) return
    this.mode = mode
    if (typeof window !== 'undefined') {
      window.localStorage?.setItem('cim_adapter_mode', mode)
    }
  }

  setBaseUrl(url: string): void {
    this.baseUrl = url.replace(/\/$/, '')
  }

  getBaseUrl(): string {
    return this.baseUrl
  }

  setBearerToken(token: string | null): void {
    this.token = token
  }

  getBearerToken(): string | null {
    return this.token
  }

  async getAssignableHandlers(departmentId: string): Promise<Array<{ id: string; display_name: string }>> {
    if (this.mode === 'mock') return Object.values(MOCK_USERS).filter(u => u.role === 'handler' && u.department_id === departmentId)
    const res = await fetch(`${this.baseUrl}/staff/handlers?department_id=${encodeURIComponent(realDepartmentId(departmentId))}`, { headers: this.authHeaders() })
    if (!res.ok) await this.handleFetchError(res)
    return (await res.json()).items
  }

  /**
   * Đăng nhập xác thực và thiết lập Bearer Token (hỗ trợ cả Real API N1 và Mock)
   */
  async login(
    email: string,
    password: string = 'password123'
  ): Promise<{ user: UserSummary; token: string }> {
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password }),
      })
      if (!res.ok) await this.handleFetchError(res)
      const data = await res.json()
      this.setBearerToken(data.access_token)
      const userSummary: UserSummary = {
        id: data.user.id,
        email: data.user.email,
        display_name: data.user.display_name,
        role: data.user.role,
        department_id: data.user.department_id,
        is_active: data.user.is_active,
      }
      return { user: userSummary, token: data.access_token }
    }

    const mockUser = Object.values(MOCK_USERS).find(
      (u) => u.email.toLowerCase() === email.toLowerCase()
    )
    if (!mockUser) {
      throw {
        error: {
          code: 'user_not_found',
          message: 'Không tìm thấy tài khoản người dùng tương ứng.',
          status: 404,
        },
      }
    }
    const token = `mock-bearer-token-${mockUser.id}`
    this.setBearerToken(token)
    return { user: mockUser, token }
  }

  /**
   * Kiểm tra khả năng kết nối đến backend API thật
   */
  async checkBackendHealth(): Promise<{ live: boolean; ready: boolean }> {
    try {
      const res = await fetch(`${this.baseUrl}/health/ready`, { method: 'GET' })
      if (!res.ok) return { live: true, ready: false }
      const data = await res.json()
      return { live: true, ready: data.status === 'ok' }
    } catch {
      return { live: false, ready: false }
    }
  }

  private authHeaders(): HeadersInit {
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
    }
    if (this.token) {
      headers['Authorization'] = `Bearer ${this.token}`
    }
    return headers
  }

  private clone<T>(obj: T): T {
    return JSON.parse(JSON.stringify(obj))
  }

  private async handleFetchError(res: Response): Promise<never> {
    let errorData: {
      error?: { code?: string; message?: string; details?: Array<{ field: string; reason: string }> }
      detail?: unknown
    } = {}
    try {
      errorData = await res.json()
    } catch {
      // Body không phải JSON
    }

    const code =
      errorData.error?.code ||
      (res.status === 409
        ? 'version_conflict'
        : res.status === 403
        ? 'forbidden'
        : res.status === 422
        ? 'validation_error'
        : res.status === 404
        ? 'not_found'
        : res.status === 401
        ? 'unauthenticated'
        : 'server_error')

    const message =
      errorData.error?.message ||
      (typeof errorData.detail === 'string' ? errorData.detail : undefined) ||
      (res.status === 409
        ? 'Xung đột phiên bản: Sự cố đã được cập nhật bởi một người khác.'
        : res.status === 403
        ? 'Quyền truy cập bị từ chối: Bạn không có quyền thực hiện thao tác này.'
        : res.status === 422
        ? 'Dữ liệu yêu cầu không hợp lệ.'
        : `Lỗi máy chủ (${res.status}).`)

    throw {
      error: {
        code,
        message,
        details: errorData.error?.details || [],
        status: res.status,
      },
    }
  }

  /**
   * 1. LẤY HÀNG ĐỢI SỰ CỐ (GET /api/v1/incidents)
   */
  async getStaffQueue(
    actor: UserSummary,
    params: StaffQueueParams = {}
  ): Promise<PaginatedResult<IncidentResponse>> {
    if (this.mode === 'real') {
      const query = new URLSearchParams()
      if (params.limit) query.set('limit', String(params.limit))
      if (params.cursor) query.set('cursor', params.cursor)
      if (params.status) query.set('status', params.status)
      if (params.category) query.set(['water_leak', 'electrical_hazard', 'phishing'].includes(params.category) ? 'category' : 'category_id', params.category)
      if (params.priority) query.set('priority', params.priority)
      if (params.department_id) query.set('department_id', realDepartmentId(params.department_id))
      if (params.triage_required !== undefined) query.set('triage_required', String(params.triage_required))
      if (params.handler_id) query.set('handler_id', params.handler_id)
      if (params.reported_from) query.set('reported_from', params.reported_from)
      if (params.reported_to) query.set('reported_to', params.reported_to)
      if (params.queue) query.set('queue', params.queue)
      if (params.search) query.set('search', params.search)
      if (params.sla_state === 'overdue') query.set('overdue', 'true')

      const res = await fetch(`${this.baseUrl}/incidents?${query.toString()}`, {
        method: 'GET',
        headers: this.authHeaders(),
      })

      if (!res.ok) await this.handleFetchError(res)
      const data = await res.json()
      const items: IncidentResponse[] = (data.items || []).map((summary: Record<string, unknown>) => ({
        ...summary,
        department_name:
          (typeof summary.department_name === 'string' && summary.department_name) ||
          departmentName(summary.department_id as string | null),
      }))

      return {
        items,
        total: items.length,
        current_page: 1,
        total_pages: data.next_cursor ? 2 : 1,
        next_cursor: data.next_cursor || null,
        prev_cursor: null,
      }
    }

    return mockN7StaffRoleApi.getStaffQueueWithCursor(actor, params, async (id) => {
      const feedback = await reporterExperienceAdapter.getFeedback(id, actor)
      return feedback.info_requests.some((request) => request.status === 'open')
    })
  }

  /**
   * Lấy toàn bộ hàng đợi sự cố không phân trang (cho counter và test)
   */
  async getAllStaffIncidents(
    actor: UserSummary,
    filters: StaffQueueParams = {}
  ): Promise<IncidentResponse[]> {
    if (this.mode === 'real') {
      const items: IncidentResponse[] = []
      let cursor: string | undefined
      do {
        const page = await this.getStaffQueue(actor, { ...filters, cursor, limit: 100 })
        items.push(...page.items)
        cursor = page.next_cursor || undefined
      } while (cursor)
      return items
    }
    const items = await mockN7StaffRoleApi.getStaffQueue(actor, filters)
    const matching = items.filter((item) => {
      if (filters.category && item.category !== filters.category) return false
      if (filters.triage_required !== undefined && item.triage_required !== filters.triage_required) {
        return false
      }
      if (filters.handler_id && item.assigned_handler_id !== filters.handler_id) return false
      const day = item.reported_at.slice(0, 10)
      if (filters.reported_from && day < filters.reported_from) return false
      if (filters.reported_to && day > filters.reported_to) return false
      if (filters.queue === 'unassigned' && (item.assigned_handler_id || !['reported', 'assigned'].includes(item.status))) return false
      if (filters.sla_state === 'overdue' && (!item.acknowledgment_deadline_at || item.acknowledged_at || new Date(item.acknowledgment_deadline_at).getTime() >= Date.now())) return false
      return true
    })
    if (filters.queue !== 'awaiting_information') return matching
    const feedback = await Promise.all(matching.map((item) => reporterExperienceAdapter.getFeedback(item.id, actor)))
    return matching.filter((_, index) => feedback[index].info_requests.some((request) => request.status === 'open'))
  }

  /**
   * 1b. TỔNG QUAN DASHBOARD (GET /api/v1/incidents/dashboard/summary)
   * Tránh kéo toàn bộ bảng incidents về trình duyệt.
   */
  async getDashboardSummary(actor: UserSummary): Promise<DashboardSummary> {
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/incidents/dashboard/summary`, {
        method: 'GET',
        headers: this.authHeaders(),
      })
      if (!res.ok) await this.handleFetchError(res)
      const data = await res.json()
      return {
        total: Number(data.total || 0),
        active: Number(data.active || 0),
        unacknowledged: Number(data.unacknowledged || 0),
        awaiting_information: Number(data.awaiting_information || 0),
        overdue: Number(data.overdue || 0),
        in_progress: Number(data.in_progress || 0),
        resolved_or_closed: Number(data.resolved_or_closed || 0),
        urgent_items: (data.urgent_items || []).map((summary: Record<string, unknown>) => ({
          ...summary,
          department_name:
            (typeof summary.department_name === 'string' && summary.department_name) ||
            departmentName(summary.department_id as string | null),
        })),
      }
    }

    const [items, awaiting] = await Promise.all([
      this.getAllStaffIncidents(actor),
      this.getAllStaffIncidents(actor, { queue: 'awaiting_information' }),
    ])
    const active = items.filter((item) => !['resolved', 'closed'].includes(item.status))
    const unacknowledged = active.filter((item) => !item.acknowledged_at)
    const overdueItems = active.filter((item) => mockN7StaffRoleApi.getSlaStatus(item).state === 'overdue')
    const urgent = active.filter(
      (item) =>
        item.priority === 'p1' ||
        item.triage_required ||
        mockN7StaffRoleApi.getSlaStatus(item).state === 'overdue'
    )
    const inProgress = items.filter((item) => item.status === 'in_progress')
    const done = items.filter((item) => ['resolved', 'closed'].includes(item.status))
    return {
      total: items.length,
      active: active.length,
      unacknowledged: unacknowledged.length,
      awaiting_information: awaiting.length,
      overdue: overdueItems.length,
      in_progress: inProgress.length,
      resolved_or_closed: done.length,
      urgent_items: urgent.slice(0, 6),
    }
  }

  /**
   * 2. LẤY CHI TIẾT SỰ CỐ (GET /api/v1/incidents/:id)
   */
  async getIncidentDetail(id: string, actor: UserSummary): Promise<IncidentResponse> {
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/incidents/${id}`, {
        method: 'GET',
        headers: this.authHeaders(),
      })
      if (!res.ok) await this.handleFetchError(res)
      const data = await res.json()
      return {
        ...data,
        department_name: data.department_name || departmentName(data.department_id),
        assigned_handler_name: data.assigned_handler_name || undefined,
      }
    }

    return mockN7StaffRoleApi.getIncidentDetail(id, actor)
  }

  /**
   * 3. PHÂN LOẠI TRIAGE SỰ CỐ
   * Luồng: Chuyển khỏi dept-triage, gán bộ phận hợp lệ và ấn định độ ưu tiên
   */
  async triageIncident(
    id: string,
    input: TriageInput,
    actor: UserSummary
  ): Promise<IncidentResponse> {
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/incidents/${id}/triage`, {
        method: 'POST',
        headers: this.authHeaders(),
        body: JSON.stringify({
          department_id: realDepartmentId(input.department_id),
          priority: input.priority,
          severity:
            input.severity ||
            (input.priority === 'p1' ? 'high' : input.priority === 'p2' ? 'medium' : 'low'),
          reason: input.reason,
          expected_version: input.expected_version,
        }),
      })
      if (!res.ok) await this.handleFetchError(res)
      const data = await res.json()
      const updated: IncidentResponse = data.incident || data
      return {
        ...updated,
        department_name: updated.department_name || DEPARTMENTS[input.department_id]?.name || input.department_id,
      }
    }

    return this.clone(await mockN7StaffRoleApi.triageIncident(id, input, actor))
  }

  /**
   * 4. PHÂN CÔNG / CHUYỂN BỘ PHẬN (POST /api/v1/incidents/:id/assign)
   */
  async assignIncident(
    id: string,
    input: AssignInput,
    actor: UserSummary
  ): Promise<IncidentResponse> {
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/incidents/${id}/assign`, {
        method: 'POST',
        headers: this.authHeaders(),
        body: JSON.stringify({
          department_id: realDepartmentId(input.department_id),
          handler_id: realHandlerId(input.handler_id || null),
          reason: input.reason,
          expected_version: input.expected_version,
        }),
      })
      if (!res.ok) await this.handleFetchError(res)
      const data = await res.json()
      const updated = data.incident || data
      return {
        ...updated,
        department_name: DEPARTMENTS[input.department_id]?.name || input.department_id,
      }
    }

    return this.clone(await mockN7StaffRoleApi.assignIncident(id, input, actor))
  }

  /**
   * 5. TIẾP NHẬN SỰ CỐ (ACKNOWLEDGE) (POST /api/v1/incidents/:id/acknowledge)
   * Kỹ thuật viên nhận việc: assigned -> in_progress, ghi acknowledged_at, DỪNG ĐỒNG HỒ SLA
   */
  async acknowledgeIncident(
    id: string,
    expectedVersion: number,
    actor: UserSummary
  ): Promise<IncidentResponse> {
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/incidents/${id}/acknowledge`, {
        method: 'POST',
        headers: this.authHeaders(),
        body: JSON.stringify({
          expected_version: expectedVersion,
        }),
      })
      if (!res.ok) await this.handleFetchError(res)
      const data = await res.json()
      return data.incident || data
    }

    return this.clone(await mockN7StaffRoleApi.acknowledgeIncident(id, expectedVersion, actor))
  }

  /**
   * 6. GIẢI QUYẾT SỰ CỐ (RESOLVE)
   * Chuyển trạng thái in_progress -> resolved, bắt buộc có resolution note
   */
  async resolveIncident(
    id: string,
    input: { expected_version: number; resolution: string; reason?: string },
    actor: UserSummary
  ): Promise<IncidentResponse> {
    const transitionInput: StatusTransitionInput = {
      expected_version: input.expected_version,
      target_status: 'resolved',
      resolution: input.resolution,
      reason: input.reason || null,
    }

    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/incidents/${id}/transitions`, {
        method: 'POST',
        headers: this.authHeaders(),
        body: JSON.stringify(transitionInput),
      })
      if (!res.ok) await this.handleFetchError(res)
      const data = await res.json()
      return data.incident || data
    }

    return this.clone(await mockN7StaffRoleApi.transitionStatus(id, transitionInput, actor))
  }

  /**
   * 7. NGHIỆM THU & ĐÓNG SỰ CỐ (CLOSE)
   * Chuyển trạng thái resolved -> closed
   */
  async closeIncident(
    id: string,
    input: { expected_version: number; reason?: string },
    actor: UserSummary
  ): Promise<IncidentResponse> {
    const transitionInput: StatusTransitionInput = {
      expected_version: input.expected_version,
      target_status: 'closed',
      reason: input.reason || 'Đã kiểm tra và nghiệm thu xử lý sự cố thành công.',
    }

    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/incidents/${id}/transitions`, {
        method: 'POST',
        headers: this.authHeaders(),
        body: JSON.stringify(transitionInput),
      })
      if (!res.ok) await this.handleFetchError(res)
      const data = await res.json()
      return data.incident || data
    }

    return this.clone(await mockN7StaffRoleApi.transitionStatus(id, transitionInput, actor))
  }

  /**
   * 8. MỞ LẠI SỰ CỐ (REOPEN)
   * Chuyển trạng thái resolved/closed -> in_progress, bắt buộc có reason
   */
  async reopenIncident(
    id: string,
    input: { expected_version: number; reason: string },
    actor: UserSummary
  ): Promise<IncidentResponse> {
    const transitionInput: StatusTransitionInput = {
      expected_version: input.expected_version,
      target_status: 'in_progress',
      reason: input.reason,
    }

    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/incidents/${id}/transitions`, {
        method: 'POST',
        headers: this.authHeaders(),
        body: JSON.stringify(transitionInput),
      })
      if (!res.ok) await this.handleFetchError(res)
      const data = await res.json()
      return data.incident || data
    }

    return this.clone(await mockN7StaffRoleApi.transitionStatus(id, transitionInput, actor))
  }

  /**
   * 9. ĐIỀU CHỈNH ĐỘ ƯU TIÊN (PRIORITY)
   */
  async adjustPriority(
    id: string,
    input: PriorityInput,
    actor: UserSummary
  ): Promise<IncidentResponse> {
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/incidents/${id}/priority`, {
        method: 'POST',
        headers: this.authHeaders(),
        body: JSON.stringify(input),
      })
      if (!res.ok) await this.handleFetchError(res)
      const data = await res.json()
      return data.incident || data
    }

    return this.clone(await mockN7StaffRoleApi.adjustPriority(id, input, actor))
  }

  /**
   * 10. KẾT THÚC HỒ SƠ DO TRÙNG LẶP HOẶC KHÔNG HỢP LỆ (POST /api/v1/incidents/:id/disposition)
   */
  async dispositionIncident(
    id: string,
    input: DispositionInput,
    actor: UserSummary
  ): Promise<IncidentResponse> {
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/incidents/${id}/disposition`, {
        method: 'POST',
        headers: this.authHeaders(),
        body: JSON.stringify(input),
      })
      if (!res.ok) await this.handleFetchError(res)
      const data = await res.json()
      return data.incident || data
    }

    return this.clone(await mockN7StaffRoleApi.dispositionIncident(id, input, actor))
  }

  /**
   * 11. GỬI BÌNH LUẬN / GHI CHÚ NỘI BỘ (POST /api/v1/incidents/:id/comments)
   */
  async addComment(
    id: string,
    input: AddCommentInput,
    actor: UserSummary
  ): Promise<Comment> {
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/incidents/${id}/comments`, {
        method: 'POST',
        headers: this.authHeaders(),
        body: JSON.stringify(input),
      })
      if (!res.ok) await this.handleFetchError(res)
      return await res.json()
    }

    return mockN7StaffRoleApi.addComment(id, input, actor)
  }

  /**
   * 11. LẤY TRAO ĐỔI & GHI CHÚ NỘI BỘ
   */
  async getComments(id: string, actor: UserSummary): Promise<Comment[]> {
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/incidents/${id}/comments`, {
        method: 'GET',
        headers: this.authHeaders(),
      })
      if (!res.ok) await this.handleFetchError(res)
      const data = await res.json()
      return Array.isArray(data) ? data : data.items || []
    }

    return mockN7StaffRoleApi.getIncidentComments(id, actor)
  }

  /**
   * 12. LẤY LỊCH SỬ / TIMELINE
   */
  async getHistory(id: string, actor: UserSummary): Promise<HistoryItem[]> {
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/incidents/${id}/history`, {
        method: 'GET',
        headers: this.authHeaders(),
      })
      if (!res.ok) await this.handleFetchError(res)
      const data = await res.json()
      return data.items || []
    }

    return mockN7StaffRoleApi.getIncidentHistory(id, actor)
  }

  /**
   * 13. LẤY TỆP ĐÍNH KÈM
   */
  async getAttachments(id: string, actor: UserSummary): Promise<AttachmentSummary[]> {
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/incidents/${id}/attachments`, {
        method: 'GET',
        headers: this.authHeaders(),
      })
      if (!res.ok) await this.handleFetchError(res)
      const data = await res.json()
      return data.items || []
    }

    return mockN7StaffRoleApi.getIncidentAttachments(id, actor)
  }

  /**
   * 14. AUTOMATION OUTBOX & NOTIFICATIONS (N5 / N7-W10)
   */
  async getOutboxEvents(actor: UserSummary): Promise<OutboxEventMock[]> {
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/automation/outbox`, {
        method: 'GET',
        headers: this.authHeaders(),
      })
      if (!res.ok) await this.handleFetchError(res)
      const data = await res.json()
      return Array.isArray(data) ? data : data.items || []
    }

    return mockAutomationOutboxApi.getOutboxEvents(actor)
  }

  async getNotifications(actor: UserSummary): Promise<NotificationMock[]> {
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/automation/notifications`, {
        method: 'GET',
        headers: this.authHeaders(),
      })
      if (!res.ok) await this.handleFetchError(res)
      const data = await res.json()
      return Array.isArray(data) ? data : data.items || []
    }

    return mockAutomationOutboxApi.getNotifications(actor)
  }

  async retryOutboxEvent(
    eventId: string,
    reason: string,
    actor: UserSummary
  ): Promise<OutboxEventMock> {
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/automation/outbox/${eventId}/retry`, {
        method: 'POST',
        headers: this.authHeaders(),
        body: JSON.stringify({ reason }),
      })
      if (!res.ok) await this.handleFetchError(res)
      return await res.json()
    }

    return mockAutomationOutboxApi.retryOutboxEvent(eventId, reason, actor)
  }

  /**
   * 15. YÊU CẦU BỔ SUNG THÔNG TIN (N4 POST /api/v1/incidents/:id/info-requests)
   */
  async requestInformation(
    id: string,
    input: { expected_version: number; text: string },
    actor: UserSummary
  ): Promise<{ id: string; incident_id: string; prompt: string; status: 'open' }> {
    if (actor.role === 'reporter') {
      throw {
        error: {
          code: 'forbidden',
          message: 'Chỉ nhân viên hoặc quản lý mới có quyền gửi yêu cầu bổ sung thông tin.',
          status: 403,
        },
      }
    }
    if (!input.text || input.text.trim().length < 3) {
      throw {
        error: {
          code: 'validation_error',
          message: 'Nội dung yêu cầu bổ sung phải có ít nhất 3 ký tự.',
          status: 422,
        },
      }
    }
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/incidents/${id}/info-requests`, {
        method: 'POST',
        headers: this.authHeaders(),
        body: JSON.stringify({
          expected_version: input.expected_version,
          text: input.text.trim(),
        }),
      })
      if (!res.ok) await this.handleFetchError(res)
      return await res.json()
    }

    // Mock mode: kiểm tra quyền & version qua detail
    const current = await mockN7StaffRoleApi.getIncidentDetail(id, actor)
    if (current.version !== input.expected_version) {
      throw {
        error: {
          code: 'version_conflict',
          message: `Xung đột phiên bản (409): Hồ sơ đang ở v${current.version}, không khớp v${input.expected_version}.`,
          status: 409,
        },
      }
    }
    const created = reporterExperienceAdapter.addMockInfoRequest(id, input.text.trim(), actor.display_name)
    return { id: created.id, incident_id: id, prompt: created.prompt, status: 'open' }
  }

  /**
   * 16. ĐÍNH CHÍNH VỊ TRÍ SỰ CỐ (N4 POST /api/v1/incidents/:id/location-correction)
   */
  async correctLocation(
    id: string,
    input: LocationCorrectionInput,
    actor: UserSummary
  ): Promise<LocationCorrectionResult> {
    const building = input.building?.trim()
    const locationId = input.location_id?.trim()
    if ((!building && !locationId) || input.reason.trim().length < 5) {
      throw {
        error: {
          code: 'validation_error',
          message: 'Tòa nhà và lý do đính chính (tối thiểu 5 ký tự) là bắt buộc.',
          status: 422,
        },
      }
    }
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/incidents/${id}/location-correction`, {
        method: 'POST',
        headers: this.authHeaders(),
        body: JSON.stringify({
          expected_version: input.expected_version,
          building,
          location_id: locationId,
          location_detail: input.location_detail?.trim() || null,
          reason: input.reason.trim(),
        }),
      })
      if (!res.ok) await this.handleFetchError(res)
      return await res.json()
    }

    const location = locationId
      ? (await adminCatalogAdapter.getActiveLocations()).find((item) => item.code === locationId)
      : undefined
    if (locationId && !location) {
      throw { error: { code: 'invalid_location', message: 'Vị trí đã chọn không còn khả dụng.', status: 422 } }
    }
    const correctedBuilding = location?.name ?? building ?? ''
    const current = await mockN7StaffRoleApi.correctLocation(id, {
      expected_version: input.expected_version,
      building: correctedBuilding,
      location_id: locationId,
      location_detail: input.location_detail?.trim() || null,
      reason: input.reason.trim(),
    }, actor)
    return {
      incident_id: id,
      building: current.building,
      location_detail: current.location_detail,
      location_id: current.location_id,
      location_status: current.location_status,
      version: current.version,
    }
  }

  /**
   * Tính toán ma trận quyền
   */
  getPermissionMatrix(incident: IncidentResponse, actor: UserSummary): PermissionStatus {
    return mockN7StaffRoleApi.getPermissionMatrix(incident, actor)
  }

  /**
   * Đặt lại dữ liệu mẫu (bao gồm incidents, history, comments và outbox automation)
   */
  resetData(): void {
    mockN7StaffRoleApi.resetData()
    mockAutomationOutboxApi.resetData()
  }
}

export const staffApiAdapter = new StaffApiAdapter()
