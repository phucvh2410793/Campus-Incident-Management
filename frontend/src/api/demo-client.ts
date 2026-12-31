import { mockApi } from '../mocks/mock-api-service.ts'
import {
  type AddCommentInput,
  type TriageInput,
  type AssignInput,
  type PriorityInput,
  type DispositionInput,
} from '../mocks/n7-role-mock-api.ts'
import { staffApiAdapter, type AdapterMode, type LocationCorrectionInput, type StaffQueueParams } from './staff-api-adapter.ts'
import { reporterApiAdapter, type ReporterAdapterMode, type ReporterIncidentParams } from './reporter-api-adapter.ts'
import {
  adminCatalogAdapter,
  type AdminUserCreateInput,
  type AdminUserPatchInput,
  type CategoryCreateInput,
  type CategoryPatchInput,
  type DepartmentCreateInput,
  type DepartmentPatchInput,
  type LocationCreateInput,
  type LocationPatchInput,
  type LocationType,
} from './admin-catalog-adapter.ts'
import {
  reporterExperienceAdapter,
  type DraftPayload,
} from './reporter-experience-adapter.ts'
import { clearLocalDraft } from './local-draft-storage.ts'
import {
  type CreateIncidentInput,
  type MockAttachmentInput,
  type PaginatedResult,
  type SupplementIncidentInput,
} from '../mocks/n6-contract-mock-api.ts'
import type { UserSummary } from '../types/auth.ts'
import type {
  AttachmentSummary,
  Comment,
  HistoryItem,
  IncidentResponse,
  IncidentSummary,
} from '../types/incident.ts'

export interface DemoSession {
  user: UserSummary
  accessToken: string
}

let session: DemoSession | null = null
let restorePromise: Promise<DemoSession | null> | null = null

export interface AccountSession {
  id: string
  created_at: string
  expires_at: string
  is_current: boolean
}

export const demoClient = {
  // N6-W11: Đặt lại dữ liệu demo người báo cáo về trạng thái gốc
  resetReporterDemoData(): void {
    reporterApiAdapter.reset()
    reporterExperienceAdapter.reset()
  },

  currentSession: () => session,

  getAdapterMode: (): AdapterMode => staffApiAdapter.getMode(),
  setAdapterMode: (mode: AdapterMode) => {
    staffApiAdapter.setMode(mode)
    adminCatalogAdapter.setMode(mode)
    reporterExperienceAdapter.setMode(mode)
  },
  getReporterAdapterMode: (): ReporterAdapterMode => reporterApiAdapter.getMode(),
  setReporterAdapterMode: (mode: ReporterAdapterMode) => {
    reporterApiAdapter.setMode(mode)
    adminCatalogAdapter.setMode(mode)
    reporterExperienceAdapter.setMode(mode)
  },
  checkBackendHealth: () => staffApiAdapter.checkBackendHealth(),

  async login(email: string, password?: string): Promise<DemoSession> {
    if (staffApiAdapter.getMode() === 'real' || (reporterApiAdapter.getMode() === 'real' && password)) {
      if (!password) throw new Error('Vui lòng nhập mật khẩu.')
      const resp = await fetch('/api/v1/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({ email, password }),
      })
      if (!resp.ok) {
        const body = await resp.json().catch(() => ({}))
        throw new Error(body?.error?.message || (resp.status === 429
          ? 'Quá nhiều lần đăng nhập sai. Hãy thử lại sau.'
          : 'Email hoặc mật khẩu không đúng.'))
      }
      const data = await resp.json()
      session = { user: data.user, accessToken: data.access_token }
      staffApiAdapter.setBearerToken(data.access_token)
      reporterApiAdapter.setBearerToken(data.access_token)
      adminCatalogAdapter.setBearerToken(data.access_token)
      reporterExperienceAdapter.setBearerToken(data.access_token)
      return session
    }

    const result = await mockApi.login({ email })
    session = { user: result.user, accessToken: result.access_token }
    staffApiAdapter.setBearerToken(result.access_token)
    reporterApiAdapter.setBearerToken(result.access_token)
    adminCatalogAdapter.setBearerToken(result.access_token)
    reporterExperienceAdapter.setBearerToken(result.access_token)
    return session
  },

  async restoreSession(): Promise<DemoSession | null> {
    if (staffApiAdapter.getMode() !== 'real' || typeof fetch === 'undefined') {
      return session
    }
    if (session) return session
    if (restorePromise) return restorePromise
    restorePromise = (async () => {
      try {
        const resp = await fetch('/api/v1/auth/refresh', {
          method: 'POST',
          credentials: 'include',
        })
        if (resp.ok) {
          const data = await resp.json()
          session = { user: data.user, accessToken: data.access_token }
          staffApiAdapter.setBearerToken(data.access_token)
          reporterApiAdapter.setBearerToken(data.access_token)
          adminCatalogAdapter.setBearerToken(data.access_token)
          reporterExperienceAdapter.setBearerToken(data.access_token)
          return session
        }
        if (resp.status === 401) {
          session = null
          staffApiAdapter.setBearerToken(null)
          reporterApiAdapter.setBearerToken(null)
          adminCatalogAdapter.setBearerToken(null)
          reporterExperienceAdapter.setBearerToken(null)
          return null
        }
      } catch {
        // Network error during restore
      }
      return null
    })().finally(() => {
      restorePromise = null
    })
    return restorePromise
  },

  async getMe(): Promise<UserSummary | null> {
    if (!session?.accessToken) return null
    try {
      const resp = await fetch('/api/v1/auth/me', {
        headers: { 'Authorization': `Bearer ${session.accessToken}` },
        credentials: 'include',
      })
      if (resp.ok) {
        const user = await resp.json()
        session.user = user
        return user
      }
      if (resp.status === 401) {
        await this.logout()
        return null
      }
    } catch {
      // Offline fallback
    }
    return session.user
  },

  async logout(): Promise<void> {
    const token = session?.accessToken
    const previousUserId = session?.user.id
    session = null
    clearLocalDraft(previousUserId)
    staffApiAdapter.setBearerToken(null)
    reporterApiAdapter.setBearerToken(null)
    adminCatalogAdapter.setBearerToken(null)
    reporterExperienceAdapter.setBearerToken(null)

    if (!token?.startsWith('mock-bearer-') && typeof fetch !== 'undefined') {
      try {
        await fetch('/api/v1/auth/logout', {
          method: 'POST',
          credentials: 'include',
          headers: token ? { 'Authorization': `Bearer ${token}` } : {},
        })
      } catch {
        // Best effort
      }
    }
  },

  async changePassword(currentPassword: string, newPassword: string): Promise<DemoSession> {
    if (!session) throw new Error('Vui lòng đăng nhập trước khi đổi mật khẩu.')
    if (staffApiAdapter.getMode() !== 'real') {
      if (newPassword.length < 12) throw new Error('Mật khẩu mới phải có tối thiểu 12 ký tự.')
      return session
    }
    const resp = await fetch('/api/v1/auth/change-password', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${session.accessToken}`,
      },
      credentials: 'include',
      body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
    })
    if (!resp.ok) {
      const body = await resp.json().catch(() => ({}))
      throw new Error(body?.error?.message || 'Không thể đổi mật khẩu. Vui lòng kiểm tra lại.')
    }
    const data = await resp.json()
    session = { user: data.user, accessToken: data.access_token }
    staffApiAdapter.setBearerToken(data.access_token)
    reporterApiAdapter.setBearerToken(data.access_token)
    adminCatalogAdapter.setBearerToken(data.access_token)
    reporterExperienceAdapter.setBearerToken(data.access_token)
    return session
  },

  async listSessions(): Promise<AccountSession[]> {
    if (!session) throw new Error('Vui lòng đăng nhập.')
    const response = await fetch('/api/v1/auth/sessions', {
      headers: { Authorization: `Bearer ${session.accessToken}` },
      credentials: 'include',
    })
    if (!response.ok) throw new Error('Không thể tải danh sách phiên đăng nhập.')
    return response.json()
  },

  async revokeSession(id: string): Promise<void> {
    if (!session) throw new Error('Vui lòng đăng nhập.')
    const response = await fetch(`/api/v1/auth/sessions/${encodeURIComponent(id)}`, {
      method: 'DELETE',
      headers: { Authorization: `Bearer ${session.accessToken}` },
      credentials: 'include',
    })
    if (!response.ok && response.status !== 404) {
      throw new Error('Không thể thu hồi phiên đăng nhập.')
    }
  },

  async reporterIncidents(): Promise<IncidentSummary[]> {
    if (!session) {
      throw new Error('Bạn cần đăng nhập để xem báo cáo của mình.')
    }
    return (await reporterApiAdapter.getMyIncidents(session.user.id, { limit: 100 })).items
  },
  async staffDashboardSummary() {
    if (!session || session.user.role === 'reporter') {
      throw new Error('Tài khoản không có quyền xem bảng tổng quan nhân viên.')
    }
    return staffApiAdapter.getDashboardSummary(session.user)
  },
  async staffIncidents(
    filters: StaffQueueParams = {}
  ): Promise<IncidentResponse[]> {
    if (!session || session.user.role === 'reporter') {
      throw new Error('Tài khoản không có quyền xem hàng đợi xử lý.')
    }
    return staffApiAdapter.getAllStaffIncidents(session.user, filters)
  },
  async staffIncidentPage(filters: StaffQueueParams) {
    if (!session || session.user.role === 'reporter') {
      throw new Error('Tài khoản không có quyền xem hàng đợi xử lý.')
    }
    return staffApiAdapter.getStaffQueue(session.user, filters)
  },

  // N6-W06 / N6-W08: Tạo sự cố kèm Idempotency-Key chống gửi lặp qua Reporter Adapter
  async createIncident(
    input: CreateIncidentInput,
    idempotencyKey: string,
    draftVersion?: number
  ): Promise<{ status: 200 | 201; data: IncidentResponse }> {
    if (!session) {
      throw new Error('Bạn cần đăng nhập trước khi gửi báo cáo sự cố.')
    }
    const res = await reporterApiAdapter.createIncident(input, idempotencyKey, session.user.id, draftVersion)
    return res
  },
  // N6-W06 / N6-W08: Tải lên từng tệp bằng chứng với expected_version qua Reporter Adapter
  async uploadAttachment(
    incidentId: string,
    file: MockAttachmentInput,
    expectedVersion: number
  ): Promise<AttachmentSummary> {
    if (!session) {
      throw new Error('Bạn cần đăng nhập trước khi tải tệp đính kèm.')
    }
    const att = await reporterApiAdapter.uploadAttachment(incidentId, file, expectedVersion, session.user.id)
    return att
  },
  // N6-W07 / N6-W08: Danh sách sự cố người báo cáo với cursor, bộ lọc, overdue qua Reporter Adapter
  async getMyIncidents(
    params?: ReporterIncidentParams
  ): Promise<PaginatedResult<IncidentSummary>> {
    if (!session) {
      throw new Error('Bạn cần đăng nhập để xem danh sách báo cáo của bạn.')
    }
    return reporterApiAdapter.getMyIncidents(session.user.id, params)
  },
  async getMyIncidentCounts() {
    if (!session) {
      throw new Error('Bạn cần đăng nhập để xem thống kê báo cáo của bạn.')
    }
    return reporterApiAdapter.getMyIncidentCounts(session.user.id)
  },
  // N6-W07 / N6-W08: Chi tiết sự cố của người báo cáo (Scope isolation) qua Reporter Adapter
  async getReporterIncidentDetail(id: string): Promise<IncidentResponse> {
    if (!session) throw new Error('Yêu cầu đăng nhập trước khi xem chi tiết.')
    return reporterApiAdapter.getIncidentDetail(id, session.user.id)
  },
  // N6-W07 / N6-W08: Timeline công khai qua Reporter Adapter
  async getPublicHistory(id: string): Promise<HistoryItem[]> {
    if (!session) throw new Error('Yêu cầu đăng nhập trước khi xem lịch sử.')
    return reporterApiAdapter.getPublicHistory(id, session.user.id)
  },
  // N6-W07 / N6-W08: Bổ sung thông tin cho sự cố qua Reporter Adapter
  async supplementIncident(
    id: string,
    input: SupplementIncidentInput
  ): Promise<{ id: string; created_at: string; incident_version: number }> {
    if (!session) {
      throw new Error('Bạn cần đăng nhập để bổ sung thông tin.')
    }
    return reporterApiAdapter.supplementIncident(id, input, session.user.id)
  },
  // N6-W07 / N6-W08: Lấy danh sách tệp đính kèm của sự cố qua Reporter Adapter
  async getReporterAttachments(id: string): Promise<AttachmentSummary[]> {
    if (!session) throw new Error('Yêu cầu đăng nhập trước khi xem tệp đính kèm.')
    return reporterApiAdapter.getAttachments(id, session.user.id)
  },
  // N7-W04: Chi tiết, Timeline, File, Comments & Quyền (Staff)
  async getIncidentDetail(id: string): Promise<IncidentResponse> {
    if (!session) throw new Error('Yêu cầu đăng nhập trước khi xem chi tiết.')
    return staffApiAdapter.getIncidentDetail(id, session.user)
  },

  async getIncidentHistory(id: string): Promise<HistoryItem[]> {
    if (!session) throw new Error('Yêu cầu đăng nhập trước khi xem lịch sử.')
    return staffApiAdapter.getHistory(id, session.user)
  },

  async getIncidentComments(id: string): Promise<Comment[]> {
    if (!session) throw new Error('Yêu cầu đăng nhập trước khi xem trao đổi.')
    return staffApiAdapter.getComments(id, session.user)
  },

  async addComment(id: string, input: AddCommentInput): Promise<Comment> {
    if (!session) throw new Error('Yêu cầu đăng nhập trước khi gửi trao đổi.')
    return staffApiAdapter.addComment(id, input, session.user)
  },

  async getIncidentAttachments(id: string): Promise<AttachmentSummary[]> {
    if (!session) throw new Error('Yêu cầu đăng nhập trước khi xem tệp đính kèm.')
    return staffApiAdapter.getAttachments(id, session.user)
  },

  // N7-W05 / N7-W08: Triage, Phân công/chuyển bộ phận, Đổi priority kèm reason
  async triageIncident(id: string, input: TriageInput): Promise<IncidentResponse> {
    if (!session) throw new Error('Yêu cầu đăng nhập trước khi phân loại Triage.')
    return staffApiAdapter.triageIncident(id, input, session.user)
  },

  async assignIncident(id: string, input: AssignInput): Promise<IncidentResponse> {
    if (!session) throw new Error('Yêu cầu đăng nhập trước khi phân công sự cố.')
    return staffApiAdapter.assignIncident(id, input, session.user)
  },

  async adjustPriority(id: string, input: PriorityInput): Promise<IncidentResponse> {
    if (!session) throw new Error('Yêu cầu đăng nhập trước khi điều chỉnh độ ưu tiên.')
    return staffApiAdapter.adjustPriority(id, input, session.user)
  },

  // N7-W08: Chu trình hoàn chỉnh: Acknowledge -> Resolve -> Close -> Reopen
  async acknowledgeIncident(id: string, expectedVersion: number): Promise<IncidentResponse> {
    if (!session) throw new Error('Yêu cầu đăng nhập trước khi tiếp nhận sự cố.')
    return staffApiAdapter.acknowledgeIncident(id, expectedVersion, session.user)
  },

  async resolveIncident(
    id: string,
    input: { expected_version: number; resolution: string; reason?: string }
  ): Promise<IncidentResponse> {
    if (!session) throw new Error('Yêu cầu đăng nhập trước khi hoàn tất giải quyết sự cố.')
    return staffApiAdapter.resolveIncident(id, input, session.user)
  },

  async closeIncident(
    id: string,
    input: { expected_version: number; reason?: string }
  ): Promise<IncidentResponse> {
    if (!session) throw new Error('Yêu cầu đăng nhập trước khi đóng sự cố.')
    return staffApiAdapter.closeIncident(id, input, session.user)
  },

  async reopenIncident(
    id: string,
    input: { expected_version: number; reason: string }
  ): Promise<IncidentResponse> {
    if (!session) throw new Error('Yêu cầu đăng nhập trước khi mở lại sự cố.')
    return staffApiAdapter.reopenIncident(id, input, session.user)
  },

  async dispositionIncident(
    id: string,
    input: DispositionInput
  ): Promise<IncidentResponse> {
    if (!session) throw new Error('Yêu cầu đăng nhập trước khi xử lý kết thúc hồ sơ (Disposition).')
    return staffApiAdapter.dispositionIncident(id, input, session.user)
  },

  // N7-NC10-01: Yêu cầu bổ sung thông tin & Đính chính vị trí (N4)
  async requestIncidentInfo(id: string, input: { expected_version: number; text: string }) {
    if (!session) throw new Error('Yêu cầu đăng nhập trước khi gửi yêu cầu bổ sung.')
    return staffApiAdapter.requestInformation(id, input, session.user)
  },

  async correctIncidentLocation(id: string, input: LocationCorrectionInput) {
    if (!session) throw new Error('Yêu cầu đăng nhập trước khi đính chính vị trí.')
    return staffApiAdapter.correctLocation(id, input, session.user)
  },

  // N7-W10 / N7-W11: Automation Outbox & Reset dữ liệu demo
  async getOutboxEvents() {
    if (!session) throw new Error('Yêu cầu đăng nhập trước khi xem sự kiện Automation.')
    return staffApiAdapter.getOutboxEvents(session.user)
  },

  async getNotifications() {
    if (!session) throw new Error('Yêu cầu đăng nhập trước khi xem thông báo.')
    return staffApiAdapter.getNotifications(session.user)
  },

  async retryOutboxEvent(eventId: string, reason: string) {
    if (!session) throw new Error('Yêu cầu đăng nhập trước khi thử lại sự kiện Automation.')
    return staffApiAdapter.retryOutboxEvent(eventId, reason, session.user)
  },

  // N7-NC9-02: Catalog & Admin Management API (N1 /api/v1/catalog/* & /api/v1/admin/*)
  async getActiveCategories() {
    return adminCatalogAdapter.getActiveCategories()
  },

  async getActiveDepartments() {
    return adminCatalogAdapter.getActiveDepartments()
  },

  async getActiveLocations(params?: { location_type?: LocationType; parent_id?: string }) {
    return adminCatalogAdapter.getActiveLocations(params)
  },

  async listAdminCategories() {
    return adminCatalogAdapter.listAdminCategories(session?.user || null)
  },

  async createAdminCategory(input: CategoryCreateInput) {
    return adminCatalogAdapter.createCategory(input, session?.user || null)
  },

  async updateAdminCategory(id: string, patch: CategoryPatchInput) {
    return adminCatalogAdapter.updateCategory(id, patch, session?.user || null)
  },

  async listAdminDepartments() {
    return adminCatalogAdapter.listAdminDepartments(session?.user || null)
  },

  async createAdminDepartment(input: DepartmentCreateInput) {
    return adminCatalogAdapter.createDepartment(input, session?.user || null)
  },

  async updateAdminDepartment(id: string, patch: DepartmentPatchInput) {
    return adminCatalogAdapter.updateDepartment(id, patch, session?.user || null)
  },

  async listAdminLocations() {
    return adminCatalogAdapter.listAdminLocations(session?.user || null)
  },

  async createAdminLocation(input: LocationCreateInput) {
    return adminCatalogAdapter.createLocation(input, session?.user || null)
  },

  async updateAdminLocation(id: string, patch: LocationPatchInput) {
    return adminCatalogAdapter.updateLocation(id, patch, session?.user || null)
  },

  async listAdminUsers(filters?: { role?: UserSummary['role']; department_id?: string; is_active?: boolean }) {
    return adminCatalogAdapter.listAdminUsers(session?.user || null, filters)
  },

  async listAdminUsersPage(filters?: {
    role?: UserSummary['role']
    department_id?: string
    is_active?: boolean
    q?: string
    cursor?: string
    limit?: number
  }) {
    return adminCatalogAdapter.listAdminUsersPage(session?.user || null, filters)
  },

  async listAdminRules() {
    return adminCatalogAdapter.listAdminRules(session?.user || null)
  },

  async activateAdminRuleVersion(id: string) {
    return adminCatalogAdapter.activateAdminRuleVersion(id, session?.user || null)
  },

  async listAdminAuditLogs(targetType?: string) {
    return adminCatalogAdapter.listAdminAuditLogs(session?.user || null, targetType)
  },

  async createAdminUser(input: AdminUserCreateInput) {
    return adminCatalogAdapter.createUser(input, session?.user || null)
  },

  async updateAdminUser(id: string, patch: AdminUserPatchInput) {
    return adminCatalogAdapter.updateUser(id, patch, session?.user || null)
  },

  // N6-NC10-01: Draft Server (N2), Phản hồi / Xác nhận (N4), Personal Inbox (N5)
  async requestIncidentInformation(id: string, text: string, version: number) {
    return reporterExperienceAdapter.requestInformation(id, text, version, session?.user || null)
  },

  async getReporterDraft() {
    return reporterExperienceAdapter.getDraft(session?.user || null)
  },

  async saveReporterDraft(payload: DraftPayload, expectedVersion: number | null, expectedId?: string) {
    return reporterExperienceAdapter.saveDraft(payload, expectedVersion, session?.user || null, expectedId)
  },

  async deleteReporterDraft(expectedVersion?: number, expectedId?: string) {
    return reporterExperienceAdapter.deleteDraft(session?.user || null, expectedVersion, expectedId)
  },

  async getReporterFeedback(incidentId: string) {
    return reporterExperienceAdapter.getFeedback(incidentId, session?.user || null)
  },

  async replyInfoRequest(incidentId: string, requestId: string, replyText: string, expectedVersion: number) {
    return reporterExperienceAdapter.replyInfoRequest(incidentId, requestId, replyText, expectedVersion, session?.user || null)
  },

  async confirmResolution(
    incidentId: string,
    decision: 'confirmed' | 'disagreed',
    note: string,
    expectedVersion: number
  ) {
    return reporterExperienceAdapter.confirmResolution(incidentId, decision, note, expectedVersion, session?.user || null)
  },

  async getPersonalInbox(params?: { unread_only?: boolean; limit?: number; cursor?: string }) {
    return reporterExperienceAdapter.getInbox(session?.user || null, params)
  },

  async getInboxUnreadCount() {
    return reporterExperienceAdapter.getUnreadCount(session?.user || null)
  },

  async markInboxRead(notificationId: string) {
    return reporterExperienceAdapter.markInboxRead(notificationId, session?.user || null)
  },

  async markAllInboxRead() {
    return reporterExperienceAdapter.markAllInboxRead(session?.user || null)
  },

  async openInboxDeepLink(notificationId: string) {
    return reporterExperienceAdapter.openInboxDeepLink(notificationId, session?.user || null)
  },

  resetDemoData(): void {
    staffApiAdapter.resetData()
    reporterApiAdapter.reset()
    adminCatalogAdapter.resetData()
    reporterExperienceAdapter.reset()
  },
}
