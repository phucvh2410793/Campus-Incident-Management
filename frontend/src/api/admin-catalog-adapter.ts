/**
 * Task N7-NC9-02: Admin & Catalog API Adapter (N1 /api/v1/admin/* & /api/v1/catalog/*)
 * - Hỗ trợ song song chế độ API Thật (Real N1 Backend) và Mock Adapter (Offline/Demo).
 * - Quản trị CRUD + Disable: category, department, location, user.
 * - Phản hồi rõ ràng lỗi quyền (403), trùng lặp (409), tự khóa (cannot_demote_self),
 *   và ràng buộc phụ thuộc đang được sử dụng (dependency_in_use).
 */

import type { Role, UserSummary } from '../types/auth.ts'
import { MOCK_USERS } from '../mocks/mock-users.ts'

export type CatalogAdapterMode = 'real' | 'mock'
export type LocationType = 'building' | 'area' | 'room'

export interface CatalogCategory {
  id: string
  code: string
  name: string
  description: string | null
  default_department_id: string | null
  is_active: boolean
  sort_order: number
}

export interface CatalogDepartment {
  id: string
  name: string
  is_active: boolean
}

export interface CatalogLocation {
  id: string
  code: string
  name: string
  location_type: LocationType
  parent_id: string | null
  is_active: boolean
}

export interface CategoryCreateInput {
  code: string
  name: string
  description?: string | null
  default_department_id?: string | null
  sort_order?: number
}

export interface CategoryPatchInput {
  name?: string
  description?: string | null
  default_department_id?: string | null
  is_active?: boolean
  sort_order?: number
}

export interface DepartmentCreateInput {
  name: string
}

export interface DepartmentPatchInput {
  name?: string
  is_active?: boolean
}

export interface LocationCreateInput {
  code: string
  name: string
  location_type: LocationType
  parent_id?: string | null
}

export interface LocationPatchInput {
  name?: string
  parent_id?: string | null
  is_active?: boolean
}

export interface AdminUserCreateInput {
  email: string
  display_name: string
  role: Role
  department_id?: string | null
  password: string
}

export interface AdminUserPatchInput {
  display_name?: string
  role?: Role
  department_id?: string | null
  is_active?: boolean
  password?: string
}

export interface AdminUserPage {
  items: UserSummary[]
  next_cursor: string | null
}

export interface AdminRuleVersion {
  id: string
  version: string
  rules: Array<{
    rule_id: string
    category: string
    condition: Record<string, string>
    severity: string
    priority: string
    department: string
    reason: string
  }>
  is_active: boolean
  created_at: string
}

export interface AdminAuditLogItem {
  id: string
  actor_id: string
  action: string
  target_type: string
  target_id: string
  request_id: string
  before: Record<string, unknown>
  after: Record<string, unknown>
  created_at: string
}

export interface AdminApiError {
  error: {
    code: string
    message: string
    status?: number
    details?: Array<{ field: string; reason: string }>
  }
}

const INITIAL_DEPARTMENTS: CatalogDepartment[] = [
  { id: '20000000-0000-4000-8000-000000000001', name: 'Cơ sở vật chất', is_active: true },
  { id: '20000000-0000-4000-8000-000000000002', name: 'Điện và an toàn', is_active: true },
  { id: '20000000-0000-4000-8000-000000000003', name: 'IT/Security', is_active: true },
  { id: '20000000-0000-4000-8000-000000000004', name: 'Hàng đợi phân loại thủ công', is_active: true },
]

const INITIAL_CATEGORIES: CatalogCategory[] = [
  {
    id: '30000000-0000-4000-8000-000000000001',
    code: 'water_leak',
    name: 'Rò nước / Ống nước',
    description: 'Đường ống, ngập nước, khu vực trơn trượt.',
    default_department_id: '20000000-0000-4000-8000-000000000001',
    is_active: true,
    sort_order: 10,
  },
  {
    id: '30000000-0000-4000-8000-000000000002',
    code: 'electrical_hazard',
    name: 'Nguy hiểm điện',
    description: 'Dây điện hở, ổ cắm, khói hoặc tia lửa.',
    default_department_id: '20000000-0000-4000-8000-000000000002',
    is_active: true,
    sort_order: 20,
  },
  {
    id: '30000000-0000-4000-8000-000000000003',
    code: 'phishing',
    name: 'Lừa đảo trực tuyến',
    description: 'Email giả mạo, liên kết đáng ngờ hoặc nghi lộ tài khoản.',
    default_department_id: '20000000-0000-4000-8000-000000000003',
    is_active: true,
    sort_order: 30,
  },
  {
    id: '30000000-0000-4000-8000-000000000004',
    code: 'facility_damage',
    name: 'Hư hỏng cơ sở vật chất',
    description: 'Bàn ghế, cửa, khóa, điều hòa hoặc thiết bị phòng học bị hỏng.',
    default_department_id: '20000000-0000-4000-8000-000000000001',
    is_active: true,
    sort_order: 40,
  },
  {
    id: '30000000-0000-4000-8000-000000000005',
    code: 'sanitation',
    name: 'Vệ sinh môi trường',
    description: 'Khu vực mất vệ sinh, rác thải, mùi hôi hoặc cần dọn dẹp khẩn.',
    default_department_id: '20000000-0000-4000-8000-000000000001',
    is_active: true,
    sort_order: 50,
  },
  {
    id: '30000000-0000-4000-8000-000000000006',
    code: 'lost_found',
    name: 'Mất đồ / Nhặt được đồ',
    description: 'Báo mất tài sản cá nhân hoặc bàn giao đồ nhặt được.',
    default_department_id: '20000000-0000-4000-8000-000000000004',
    is_active: true,
    sort_order: 60,
  },
  {
    id: '30000000-0000-4000-8000-000000000007',
    code: 'student_service',
    name: 'Dịch vụ sinh viên',
    description: 'Hỗ trợ thẻ sinh viên, phòng tự học, wifi hoặc tiện ích khuôn viên.',
    default_department_id: '20000000-0000-4000-8000-000000000003',
    is_active: true,
    sort_order: 70,
  },
  {
    id: '30000000-0000-4000-8000-000000000008',
    code: 'other_unknown',
    name: 'Vấn đề khác / Chưa rõ',
    description: 'Sự cố chưa xác định rõ nhóm; chuyển hàng đợi tiếp nhận chung.',
    default_department_id: '20000000-0000-4000-8000-000000000004',
    is_active: true,
    sort_order: 80,
  },
]

const INITIAL_LOCATIONS: CatalogLocation[] = [
  { id: '40000000-0000-4000-8000-000000000001', code: 'A2', name: 'Tòa nhà A2', location_type: 'building', parent_id: null, is_active: true },
  { id: '40000000-0000-4000-8000-000000000002', code: 'A3', name: 'Tòa nhà A3', location_type: 'building', parent_id: null, is_active: true },
  { id: '40000000-0000-4000-8000-000000000003', code: 'B1', name: 'Tòa nhà B1', location_type: 'building', parent_id: null, is_active: true },
  { id: '40000000-0000-4000-8000-000000000011', code: 'A2-SANH', name: 'Sảnh tầng 1 - A2', location_type: 'area', parent_id: '40000000-0000-4000-8000-000000000001', is_active: true },
  { id: '40000000-0000-4000-8000-000000000021', code: 'A2-101', name: 'Phòng A2-101', location_type: 'room', parent_id: '40000000-0000-4000-8000-000000000001', is_active: true },
  { id: '40000000-0000-4000-8000-000000000023', code: 'A3-LAB1', name: 'Phòng Lab A3-1', location_type: 'room', parent_id: '40000000-0000-4000-8000-000000000002', is_active: true },
]

const DEPT_ALIAS_TO_UUID: Record<string, string> = {
  'dept-csvc': '20000000-0000-4000-8000-000000000001',
  'dept-dien': '20000000-0000-4000-8000-000000000002',
  'dept-it': '20000000-0000-4000-8000-000000000003',
  'dept-triage': '20000000-0000-4000-8000-000000000004',
}

const normalizeDeptId = (id: string | null | undefined): string | null =>
  id ? DEPT_ALIAS_TO_UUID[id] || id : null

const makeInitialUsers = (): UserSummary[] =>
  Object.values(MOCK_USERS).map((u) => ({
    ...u,
    department_id: normalizeDeptId(u.department_id),
  }))

export function formatAdminErrorMessage(code: string, status?: number, fallback?: string): string {
  switch (code) {
    case 'forbidden':
      return 'Từ chối truy cập (403): Chỉ Quản trị viên (Administrator) mới có quyền thực hiện thao tác quản trị này.'
    case 'unauthenticated':
      return 'Phiên đăng nhập đã hết hạn (401). Vui lòng đăng nhập lại.'
    case 'not_found':
      return 'Không tìm thấy bản ghi danh mục hoặc người dùng yêu cầu (404).'
    case 'category_conflict':
      return 'Trùng mã danh mục (409): Mã hoặc tên danh mục này đã tồn tại.'
    case 'department_conflict':
      return 'Trùng tên bộ phận (409): Tên bộ phận này đã tồn tại trong hệ thống.'
    case 'location_conflict':
      return 'Trùng mã vị trí (409): Mã vị trí này đã tồn tại.'
    case 'email_conflict':
      return 'Trùng email (409): Địa chỉ email này đã được đăng ký cho tài khoản khác.'
    case 'cannot_demote_self':
      return 'Không thể tự khóa hoặc hạ quyền tài khoản Quản trị viên đang đăng nhập (409).'
    case 'dependency_in_use':
    case 'in_use':
    case 'conflict':
      return fallback || 'Không thể vô hiệu hóa (409): Mục này đang được sử dụng bởi dữ liệu phụ thuộc đang hoạt động.'
    case 'invalid_department':
      return 'Bộ phận không hợp lệ (422): Nhân viên/Trưởng bộ phận bắt buộc thuộc một bộ phận đang hoạt động.'
    case 'invalid_parent_location':
      return 'Vị trí cha không hợp lệ (422): Không thể chọn chính nó hoặc vị trí không tồn tại làm vị trí cha.'
    case 'validation_error':
      return fallback || 'Dữ liệu nhập chưa hợp lệ (422). Vui lòng kiểm tra lại các trường bắt buộc.'
    default:
      return fallback || `Lỗi hệ thống (${status || 500}). Vui lòng thử lại.`
  }
}

class AdminCatalogAdapter {
  private mode: CatalogAdapterMode = 'real'
  private token: string | null = null
  private baseUrl = '/api/v1'

  private departments: CatalogDepartment[] = structuredClone(INITIAL_DEPARTMENTS)
  private categories: CatalogCategory[] = structuredClone(INITIAL_CATEGORIES)
  private locations: CatalogLocation[] = structuredClone(INITIAL_LOCATIONS)
  private users: UserSummary[] = makeInitialUsers()

  constructor() {
    if (import.meta.env?.PROD) return
    if (typeof window !== 'undefined') {
      const savedMode = window.localStorage?.getItem('cim_adapter_mode') as CatalogAdapterMode | null
      if (savedMode === 'real' || savedMode === 'mock') {
        this.mode = savedMode
      }
    }
  }

  getMode(): CatalogAdapterMode {
    return this.mode
  }

  setMode(mode: CatalogAdapterMode): void {
    if (import.meta.env?.PROD) return
    this.mode = mode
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

  resetData(): void {
    this.departments = structuredClone(INITIAL_DEPARTMENTS)
    this.categories = structuredClone(INITIAL_CATEGORIES)
    this.locations = structuredClone(INITIAL_LOCATIONS)
    this.users = makeInitialUsers()
  }

  /** Đồng bộ nhanh từ bộ nhớ mock để các module mock (N6/N7) tra cứu danh mục mới thêm */
  getMockCategoryByCode(code: string): CatalogCategory | undefined {
    return this.categories.find((c) => c.code === code)
  }

  getMockDepartmentById(id: string | null): CatalogDepartment | undefined {
    if (!id) return undefined
    const norm = normalizeDeptId(id)
    return this.departments.find((d) => d.id === norm || d.id === id)
  }

  private authHeaders(): HeadersInit {
    const headers: Record<string, string> = { 'Content-Type': 'application/json' }
    if (this.token) headers['Authorization'] = `Bearer ${this.token}`
    return headers
  }

  private assertAdmin(actor: UserSummary | null | undefined): void {
    if (!actor) {
      throw {
        error: {
          code: 'unauthenticated',
          message: formatAdminErrorMessage('unauthenticated', 401),
          status: 401,
        },
      } satisfies AdminApiError
    }
    if (actor.role !== 'administrator') {
      throw {
        error: {
          code: 'forbidden',
          message: formatAdminErrorMessage('forbidden', 403),
          status: 403,
        },
      } satisfies AdminApiError
    }
  }

  private async handleFetchError(res: Response): Promise<never> {
    let body: { error?: { code?: string; message?: string; details?: Array<{ field: string; reason: string }> } } = {}
    try {
      body = await res.json()
    } catch {
      // non-JSON response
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
        ? 'conflict'
        : res.status === 422
        ? 'validation_error'
        : 'server_error')

    throw {
      error: {
        code,
        message: formatAdminErrorMessage(code, res.status, body.error?.message),
        status: res.status,
        details: body.error?.details || [],
      },
    } satisfies AdminApiError
  }

  // ============================================================================
  // PUBLIC ACTIVE CATALOG (/api/v1/catalog/*) — Dùng cho Reporter form & Staff filters
  // ============================================================================

  async getActiveCategories(): Promise<CatalogCategory[]> {
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/catalog/categories`, {
        method: 'GET',
        headers: this.authHeaders(),
      })
      if (!res.ok) await this.handleFetchError(res)
      const data = await res.json()
      return Array.isArray(data) ? data : data.items || []
    }
    return this.categories
      .filter((c) => c.is_active)
      .sort((a, b) => a.sort_order - b.sort_order || a.name.localeCompare(b.name))
      .map((c) => ({ ...c }))
  }

  async getActiveDepartments(): Promise<CatalogDepartment[]> {
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/catalog/departments`, {
        method: 'GET',
        headers: this.authHeaders(),
      })
      if (!res.ok) await this.handleFetchError(res)
      const data = await res.json()
      return Array.isArray(data) ? data : data.items || []
    }
    return this.departments
      .filter((d) => d.is_active)
      .sort((a, b) => a.name.localeCompare(b.name))
      .map((d) => ({ ...d }))
  }

  async getActiveLocations(params?: {
    location_type?: LocationType
    parent_id?: string
  }): Promise<CatalogLocation[]> {
    if (this.mode === 'real') {
      const query = new URLSearchParams()
      if (params?.location_type) query.set('location_type', params.location_type)
      if (params?.parent_id) query.set('parent_id', params.parent_id)
      const qs = query.toString()
      const res = await fetch(`${this.baseUrl}/catalog/locations${qs ? `?${qs}` : ''}`, {
        method: 'GET',
        headers: this.authHeaders(),
      })
      if (!res.ok) await this.handleFetchError(res)
      const data = await res.json()
      return Array.isArray(data) ? data : data.items || []
    }
    return this.locations
      .filter((l) => l.is_active)
      .filter((l) => !params?.location_type || l.location_type === params.location_type)
      .filter((l) => !params?.parent_id || l.parent_id === params.parent_id)
      .map((l) => ({ ...l }))
  }

  // ============================================================================
  // ADMIN CATEGORIES (/api/v1/admin/categories)
  // ============================================================================

  async listAdminCategories(actor: UserSummary | null): Promise<CatalogCategory[]> {
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/admin/categories`, {
        method: 'GET',
        headers: this.authHeaders(),
      })
      if (!res.ok) await this.handleFetchError(res)
      const data = await res.json()
      return Array.isArray(data) ? data : data.items || []
    }
    this.assertAdmin(actor)
    return this.categories
      .slice()
      .sort((a, b) => a.sort_order - b.sort_order || a.name.localeCompare(b.name))
      .map((c) => ({ ...c }))
  }

  async createCategory(input: CategoryCreateInput, actor: UserSummary | null): Promise<CatalogCategory> {
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/admin/categories`, {
        method: 'POST',
        headers: this.authHeaders(),
        body: JSON.stringify({
          code: input.code.trim().toLowerCase(),
          name: input.name.trim(),
          description: input.description?.trim() || null,
          default_department_id: normalizeDeptId(input.default_department_id),
          sort_order: input.sort_order ?? 100,
        }),
      })
      if (!res.ok) await this.handleFetchError(res)
      return await res.json()
    }
    this.assertAdmin(actor)
    const code = input.code.trim().toLowerCase()
    const name = input.name.trim()
    if (!/^[a-z0-9][a-z0-9_-]*$/.test(code) || !name) {
      throw {
        error: {
          code: 'validation_error',
          message: 'Mã danh mục chỉ dùng chữ thường, số, gạch ngang/dưới và tên không được để trống.',
          status: 422,
        },
      }
    }
    if (this.categories.some((c) => c.code === code)) {
      throw {
        error: { code: 'category_conflict', message: formatAdminErrorMessage('category_conflict', 409), status: 409 },
      }
    }
    const deptId = normalizeDeptId(input.default_department_id)
    if (deptId && !this.departments.some((d) => d.id === deptId && d.is_active)) {
      throw {
        error: { code: 'invalid_department', message: formatAdminErrorMessage('invalid_department', 422), status: 422 },
      }
    }
    const created: CatalogCategory = {
      id: `30000000-0000-4000-8000-${String(Date.now()).slice(-12).padStart(12, '0')}`,
      code,
      name,
      description: input.description?.trim() || null,
      default_department_id: deptId,
      is_active: true,
      sort_order: input.sort_order ?? 100,
    }
    this.categories.push(created)
    return { ...created }
  }

  async updateCategory(
    id: string,
    patch: CategoryPatchInput,
    actor: UserSummary | null
  ): Promise<CatalogCategory> {
    if (this.mode === 'real') {
      const payload: Record<string, unknown> = {}
      if (patch.name !== undefined) payload.name = patch.name.trim()
      if (patch.description !== undefined) payload.description = patch.description?.trim() || null
      if (patch.default_department_id !== undefined) {
        payload.default_department_id = normalizeDeptId(patch.default_department_id)
      }
      if (patch.is_active !== undefined) payload.is_active = patch.is_active
      if (patch.sort_order !== undefined) payload.sort_order = patch.sort_order
      const res = await fetch(`${this.baseUrl}/admin/categories/${id}`, {
        method: 'PATCH',
        headers: this.authHeaders(),
        body: JSON.stringify(payload),
      })
      if (!res.ok) await this.handleFetchError(res)
      return await res.json()
    }
    this.assertAdmin(actor)
    const target = this.categories.find((c) => c.id === id)
    if (!target) {
      throw { error: { code: 'not_found', message: formatAdminErrorMessage('not_found', 404), status: 404 } }
    }
    if (patch.default_department_id !== undefined) {
      const deptId = normalizeDeptId(patch.default_department_id)
      if (deptId && !this.departments.some((d) => d.id === deptId)) {
        throw {
          error: { code: 'invalid_department', message: formatAdminErrorMessage('invalid_department', 422), status: 422 },
        }
      }
      target.default_department_id = deptId
    }
    if (patch.name !== undefined) target.name = patch.name.trim()
    if (patch.description !== undefined) target.description = patch.description?.trim() || null
    if (patch.sort_order !== undefined) target.sort_order = patch.sort_order
    if (patch.is_active !== undefined) target.is_active = patch.is_active
    return { ...target }
  }

  // ============================================================================
  // ADMIN DEPARTMENTS (/api/v1/admin/departments)
  // ============================================================================

  async listAdminDepartments(actor: UserSummary | null): Promise<CatalogDepartment[]> {
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/admin/departments`, {
        method: 'GET',
        headers: this.authHeaders(),
      })
      if (!res.ok) await this.handleFetchError(res)
      const data = await res.json()
      return Array.isArray(data) ? data : data.items || []
    }
    this.assertAdmin(actor)
    return this.departments.slice().sort((a, b) => a.name.localeCompare(b.name)).map((d) => ({ ...d }))
  }

  async createDepartment(input: DepartmentCreateInput, actor: UserSummary | null): Promise<CatalogDepartment> {
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/admin/departments`, {
        method: 'POST',
        headers: this.authHeaders(),
        body: JSON.stringify({ name: input.name.trim() }),
      })
      if (!res.ok) await this.handleFetchError(res)
      return await res.json()
    }
    this.assertAdmin(actor)
    const name = input.name.trim()
    if (!name) {
      throw { error: { code: 'validation_error', message: 'Tên bộ phận không được để trống.', status: 422 } }
    }
    if (this.departments.some((d) => d.name.toLowerCase() === name.toLowerCase())) {
      throw {
        error: { code: 'department_conflict', message: formatAdminErrorMessage('department_conflict', 409), status: 409 },
      }
    }
    const created: CatalogDepartment = {
      id: `20000000-0000-4000-8000-${String(Date.now()).slice(-12).padStart(12, '0')}`,
      name,
      is_active: true,
    }
    this.departments.push(created)
    return { ...created }
  }

  async updateDepartment(
    id: string,
    patch: DepartmentPatchInput,
    actor: UserSummary | null
  ): Promise<CatalogDepartment> {
    if (this.mode === 'real') {
      const payload: Record<string, unknown> = {}
      if (patch.name !== undefined) payload.name = patch.name.trim()
      if (patch.is_active !== undefined) payload.is_active = patch.is_active
      const res = await fetch(`${this.baseUrl}/admin/departments/${id}`, {
        method: 'PATCH',
        headers: this.authHeaders(),
        body: JSON.stringify(payload),
      })
      if (!res.ok) await this.handleFetchError(res)
      return await res.json()
    }
    this.assertAdmin(actor)
    const target = this.departments.find((d) => d.id === id)
    if (!target) {
      throw { error: { code: 'not_found', message: formatAdminErrorMessage('not_found', 404), status: 404 } }
    }
    if (patch.name !== undefined) {
      const trimmed = patch.name.trim()
      if (this.departments.some((d) => d.id !== id && d.name.toLowerCase() === trimmed.toLowerCase())) {
        throw {
          error: { code: 'department_conflict', message: formatAdminErrorMessage('department_conflict', 409), status: 409 },
        }
      }
      target.name = trimmed
    }
    if (patch.is_active === false) {
      const activeStaff = this.users.filter((u) => u.is_active && u.department_id === id)
      const activeCats = this.categories.filter((c) => c.is_active && c.default_department_id === id)
      if (activeStaff.length > 0 || activeCats.length > 0) {
        throw {
          error: {
            code: 'dependency_in_use',
            message: `Không thể vô hiệu hóa bộ phận "${target.name}": đang có ${activeStaff.length} nhân sự hoạt động và ${activeCats.length} danh mục đang gán mặc định.`,
            status: 409,
          },
        }
      }
      target.is_active = false
    } else if (patch.is_active === true) {
      target.is_active = true
    }
    return { ...target }
  }

  // ============================================================================
  // ADMIN LOCATIONS (/api/v1/admin/locations)
  // ============================================================================

  async listAdminLocations(actor: UserSummary | null): Promise<CatalogLocation[]> {
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/admin/locations`, {
        method: 'GET',
        headers: this.authHeaders(),
      })
      if (!res.ok) await this.handleFetchError(res)
      const data = await res.json()
      return Array.isArray(data) ? data : data.items || []
    }
    this.assertAdmin(actor)
    return this.locations.map((l) => ({ ...l }))
  }

  async createLocation(input: LocationCreateInput, actor: UserSummary | null): Promise<CatalogLocation> {
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/admin/locations`, {
        method: 'POST',
        headers: this.authHeaders(),
        body: JSON.stringify({
          code: input.code.trim(),
          name: input.name.trim(),
          location_type: input.location_type,
          parent_id: input.parent_id || null,
        }),
      })
      if (!res.ok) await this.handleFetchError(res)
      return await res.json()
    }
    this.assertAdmin(actor)
    const code = input.code.trim()
    const name = input.name.trim()
    if (!/^[A-Za-z0-9][A-Za-z0-9_-]*$/.test(code) || !name) {
      throw { error: { code: 'validation_error', message: 'Mã và tên vị trí không hợp lệ.', status: 422 } }
    }
    if (this.locations.some((l) => l.code.toLowerCase() === code.toLowerCase())) {
      throw {
        error: { code: 'location_conflict', message: formatAdminErrorMessage('location_conflict', 409), status: 409 },
      }
    }
    if (input.parent_id && !this.locations.some((l) => l.id === input.parent_id && l.is_active)) {
      throw {
        error: { code: 'invalid_parent_location', message: formatAdminErrorMessage('invalid_parent_location', 422), status: 422 },
      }
    }
    const created: CatalogLocation = {
      id: `40000000-0000-4000-8000-${String(Date.now()).slice(-12).padStart(12, '0')}`,
      code,
      name,
      location_type: input.location_type,
      parent_id: input.parent_id || null,
      is_active: true,
    }
    this.locations.push(created)
    return { ...created }
  }

  async updateLocation(
    id: string,
    patch: LocationPatchInput,
    actor: UserSummary | null
  ): Promise<CatalogLocation> {
    if (this.mode === 'real') {
      const payload: Record<string, unknown> = {}
      if (patch.name !== undefined) payload.name = patch.name.trim()
      if (patch.parent_id !== undefined) payload.parent_id = patch.parent_id || null
      if (patch.is_active !== undefined) payload.is_active = patch.is_active
      const res = await fetch(`${this.baseUrl}/admin/locations/${id}`, {
        method: 'PATCH',
        headers: this.authHeaders(),
        body: JSON.stringify(payload),
      })
      if (!res.ok) await this.handleFetchError(res)
      return await res.json()
    }
    this.assertAdmin(actor)
    const target = this.locations.find((l) => l.id === id)
    if (!target) {
      throw { error: { code: 'not_found', message: formatAdminErrorMessage('not_found', 404), status: 404 } }
    }
    if (patch.parent_id === id) {
      throw {
        error: { code: 'invalid_parent_location', message: formatAdminErrorMessage('invalid_parent_location', 422), status: 422 },
      }
    }
    if (patch.is_active === false) {
      const activeChildren = this.locations.filter((l) => l.is_active && l.parent_id === id)
      if (activeChildren.length > 0) {
        throw {
          error: {
            code: 'dependency_in_use',
            message: `Không thể vô hiệu hóa vị trí "${target.name}": đang có ${activeChildren.length} khu vực/phòng con đang hoạt động.`,
            status: 409,
          },
        }
      }
      target.is_active = false
    } else if (patch.is_active === true) {
      target.is_active = true
    }
    if (patch.name !== undefined) target.name = patch.name.trim()
    if (patch.parent_id !== undefined) target.parent_id = patch.parent_id || null
    return { ...target }
  }

  // ============================================================================
  // ADMIN USERS (/api/v1/admin/users)
  // ============================================================================

  async listAdminUsersPage(
    actor: UserSummary | null,
    filters?: {
      role?: Role
      department_id?: string
      is_active?: boolean
      q?: string
      cursor?: string
      limit?: number
    }
  ): Promise<AdminUserPage> {
    const limit = filters?.limit || 20
    if (this.mode === 'real') {
      const query = new URLSearchParams()
      query.set('limit', String(limit))
      if (filters?.cursor) query.set('cursor', filters.cursor)
      if (filters?.role) query.set('role', filters.role)
      if (filters?.department_id) query.set('department_id', normalizeDeptId(filters.department_id) || '')
      if (filters?.is_active !== undefined) query.set('is_active', String(filters.is_active))
      if (filters?.q && filters.q.trim()) query.set('q', filters.q.trim())
      const res = await fetch(`${this.baseUrl}/admin/users?${query.toString()}`, {
        method: 'GET',
        headers: this.authHeaders(),
      })
      if (!res.ok) await this.handleFetchError(res)
      const data = await res.json()
      return {
        items: Array.isArray(data) ? data : data.items || [],
        next_cursor: data.next_cursor || null,
      }
    }
    this.assertAdmin(actor)
    const normDept = normalizeDeptId(filters?.department_id)
    const term = filters?.q?.trim().toLowerCase() || ''
    const filtered = this.users
      .filter((u) => !filters?.role || u.role === filters.role)
      .filter((u) => !normDept || u.department_id === normDept)
      .filter((u) => filters?.is_active === undefined || u.is_active === filters.is_active)
      .filter((u) => !term || u.email.toLowerCase().includes(term) || u.display_name.toLowerCase().includes(term))
    const startIdx = filters?.cursor ? filtered.findIndex((u) => u.id === filters.cursor) + 1 : 0
    const slice = filtered.slice(Math.max(0, startIdx), Math.max(0, startIdx) + limit)
    const hasMore = Math.max(0, startIdx) + limit < filtered.length
    return {
      items: slice.map((u) => ({ ...u })),
      next_cursor: hasMore && slice.length ? slice[slice.length - 1].id : null,
    }
  }

  async listAdminRules(actor: UserSummary | null): Promise<AdminRuleVersion[]> {
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/admin/rules`, {
        method: 'GET',
        headers: this.authHeaders(),
      })
      if (!res.ok) await this.handleFetchError(res)
      return await res.json()
    }
    this.assertAdmin(actor)
    return [
      {
        id: '50000000-0000-4000-8000-000000000001',
        version: 'demo-v1',
        rules: [
          {
            rule_id: 'R01',
            category: 'electrical_hazard',
            condition: { smoke_or_sparks: 'yes' },
            severity: 'critical',
            priority: 'p1',
            department: 'Điện và an toàn',
            reason: 'Dấu hiệu nguy hiểm tức thời',
          },
        ],
        is_active: true,
        created_at: new Date().toISOString(),
      },
    ]
  }

  async activateAdminRuleVersion(id: string, actor: UserSummary | null): Promise<AdminRuleVersion> {
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/admin/rules/versions/${id}/activate`, {
        method: 'POST',
        headers: this.authHeaders(),
      })
      if (!res.ok) await this.handleFetchError(res)
      return await res.json()
    }
    this.assertAdmin(actor)
    const list = await this.listAdminRules(actor)
    const found = list.find((r) => r.id === id)
    if (!found) {
      throw { error: { code: 'not_found', message: formatAdminErrorMessage('not_found', 404), status: 404 } }
    }
    return { ...found, is_active: true }
  }

  async listAdminAuditLogs(
    actor: UserSummary | null,
    targetType?: string
  ): Promise<AdminAuditLogItem[]> {
    if (this.mode === 'real') {
      const qs = targetType ? `?target_type=${encodeURIComponent(targetType)}&limit=50` : '?limit=50'
      const res = await fetch(`${this.baseUrl}/admin/audit-logs${qs}`, {
        method: 'GET',
        headers: this.authHeaders(),
      })
      if (!res.ok) await this.handleFetchError(res)
      return await res.json()
    }
    this.assertAdmin(actor)
    return []
  }

  async listAdminUsers(
    actor: UserSummary | null,
    filters?: { role?: Role; department_id?: string; is_active?: boolean; limit?: number }
  ): Promise<UserSummary[]> {
    if (this.mode === 'real') {
      const query = new URLSearchParams()
      query.set('limit', String(filters?.limit || 100))
      if (filters?.role) query.set('role', filters.role)
      if (filters?.department_id) query.set('department_id', normalizeDeptId(filters.department_id) || '')
      if (filters?.is_active !== undefined) query.set('is_active', String(filters.is_active))
      const res = await fetch(`${this.baseUrl}/admin/users?${query.toString()}`, {
        method: 'GET',
        headers: this.authHeaders(),
      })
      if (!res.ok) await this.handleFetchError(res)
      const data = await res.json()
      return Array.isArray(data) ? data : data.items || []
    }
    this.assertAdmin(actor)
    const normDept = normalizeDeptId(filters?.department_id)
    return this.users
      .filter((u) => !filters?.role || u.role === filters.role)
      .filter((u) => !normDept || u.department_id === normDept)
      .filter((u) => filters?.is_active === undefined || u.is_active === filters.is_active)
      .map((u) => ({ ...u }))
  }

  async createUser(input: AdminUserCreateInput, actor: UserSummary | null): Promise<UserSummary> {
    if (this.mode === 'real') {
      const res = await fetch(`${this.baseUrl}/admin/users`, {
        method: 'POST',
        headers: this.authHeaders(),
        body: JSON.stringify({
          email: input.email.trim().toLowerCase(),
          display_name: input.display_name.trim(),
          role: input.role,
          department_id: normalizeDeptId(input.department_id),
          password: input.password,
        }),
      })
      if (!res.ok) await this.handleFetchError(res)
      return await res.json()
    }
    this.assertAdmin(actor)
    const email = input.email.trim().toLowerCase()
    const deptId = normalizeDeptId(input.department_id)
    if (!email || !input.display_name.trim() || input.password.length < 12) {
      throw {
        error: {
          code: 'validation_error',
          message: 'Email, tên hiển thị bắt buộc và mật khẩu phải có tối thiểu 12 ký tự.',
          status: 422,
        },
      }
    }
    if ((input.role === 'handler' || input.role === 'department_manager') && !deptId) {
      throw {
        error: { code: 'invalid_department', message: formatAdminErrorMessage('invalid_department', 422), status: 422 },
      }
    }
    if (this.users.some((u) => u.email.toLowerCase() === email)) {
      throw {
        error: { code: 'email_conflict', message: formatAdminErrorMessage('email_conflict', 409), status: 409 },
      }
    }
    const created: UserSummary = {
      id: `10000000-0000-4000-8000-${String(Date.now()).slice(-12).padStart(12, '0')}`,
      email,
      display_name: input.display_name.trim(),
      role: input.role,
      department_id: deptId,
      is_active: true,
    }
    this.users.push(created)
    return { ...created }
  }

  async updateUser(
    id: string,
    patch: AdminUserPatchInput,
    actor: UserSummary | null
  ): Promise<UserSummary> {
    if (this.mode === 'real') {
      const payload: Record<string, unknown> = {}
      if (patch.display_name !== undefined) payload.display_name = patch.display_name.trim()
      if (patch.role !== undefined) payload.role = patch.role
      if (patch.department_id !== undefined) payload.department_id = normalizeDeptId(patch.department_id)
      if (patch.is_active !== undefined) payload.is_active = patch.is_active
      if (patch.password !== undefined) payload.password = patch.password
      const res = await fetch(`${this.baseUrl}/admin/users/${id}`, {
        method: 'PATCH',
        headers: this.authHeaders(),
        body: JSON.stringify(payload),
      })
      if (!res.ok) await this.handleFetchError(res)
      return await res.json()
    }
    this.assertAdmin(actor)
    const target = this.users.find((u) => u.id === id)
    if (!target) {
      throw { error: { code: 'not_found', message: formatAdminErrorMessage('not_found', 404), status: 404 } }
    }
    const nextRole = patch.role ?? target.role
    const nextDept = patch.department_id !== undefined ? normalizeDeptId(patch.department_id) : target.department_id
    if (actor && target.id === actor.id && (patch.is_active === false || nextRole !== 'administrator')) {
      throw {
        error: { code: 'cannot_demote_self', message: formatAdminErrorMessage('cannot_demote_self', 409), status: 409 },
      }
    }
    if ((nextRole === 'handler' || nextRole === 'department_manager') && !nextDept) {
      throw {
        error: { code: 'invalid_department', message: formatAdminErrorMessage('invalid_department', 422), status: 422 },
      }
    }
    if (patch.display_name !== undefined) target.display_name = patch.display_name.trim()
    target.role = nextRole
    target.department_id = nextDept
    if (patch.is_active !== undefined) target.is_active = patch.is_active
    return { ...target }
  }
}

export const adminCatalogAdapter = new AdminCatalogAdapter()
