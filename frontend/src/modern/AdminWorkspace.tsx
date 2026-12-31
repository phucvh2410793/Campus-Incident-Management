import { useEffect, useState, type FormEvent, type KeyboardEvent } from 'react'
import {
  AlertCircle,
  Building2,
  CheckCircle2,
  Database,
  FolderKanban,
  MapPin,
  Plus,
  RefreshCw,
  Save,
  Search,
  ShieldAlert,
  Users,
} from 'lucide-react'
import type { Role, UserSummary } from '../types/auth.ts'
import { demoClient } from '../api/demo-client.ts'
import {
  adminCatalogAdapter,
  type AdminAuditLogItem,
  type AdminRuleVersion,
  type CatalogAdapterMode,
  type CatalogCategory,
  type CatalogDepartment,
  type CatalogLocation,
  type LocationType,
} from '../api/admin-catalog-adapter.ts'
import { CursorPager } from './CursorPager.tsx'
import { Loading, Metric } from './ReporterWorkspace.tsx'
import { errorText, formatDate } from './ui-helpers.ts'

type AdminTab = 'categories' | 'departments' | 'locations' | 'users' | 'rules' | 'audit'
const ADMIN_TABS: AdminTab[] = ['categories', 'departments', 'locations', 'users', 'rules', 'audit']

const ROLE_LABELS: Record<Role, string> = {
  reporter: 'Người báo cáo',
  handler: 'Nhân viên xử lý',
  department_manager: 'Trưởng bộ phận',
  administrator: 'Quản trị viên',
}

const LOCATION_TYPE_LABELS: Record<LocationType, string> = {
  building: 'Tòa nhà',
  area: 'Khu vực',
  room: 'Phòng',
}

export function AdminWorkspace({ user }: { user: UserSummary }) {
  const [tab, setTab] = useState<AdminTab>('categories')
  const [adapterMode, setAdapterMode] = useState<CatalogAdapterMode>(() =>
    adminCatalogAdapter.getMode()
  )
  const [revision, setRevision] = useState(0)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)

  const [categories, setCategories] = useState<CatalogCategory[]>([])
  const [departments, setDepartments] = useState<CatalogDepartment[]>([])
  const [locations, setLocations] = useState<CatalogLocation[]>([])
  const [users, setUsers] = useState<UserSummary[]>([])
  const [userSearch, setUserSearch] = useState('')
  const [userCursors, setUserCursors] = useState<Array<string | undefined>>([undefined])
  const [userNextCursor, setUserNextCursor] = useState<string | null>(null)
  const [rules, setRules] = useState<AdminRuleVersion[]>([])
  const [auditLogs, setAuditLogs] = useState<AdminAuditLogItem[]>([])
  const [auditFilter, setAuditFilter] = useState('')

  const [errorNotice, setErrorNotice] = useState<{ kind: 'forbidden' | 'conflict' | 'error'; text: string } | null>(null)
  const [successNotice, setSuccessNotice] = useState('')

  // Form: Category
  const [catCode, setCatCode] = useState('')
  const [catName, setCatName] = useState('')
  const [catDesc, setCatDesc] = useState('')
  const [catDeptId, setCatDeptId] = useState('')
  const [catOrder, setCatOrder] = useState('90')
  const [editingCatId, setEditingCatId] = useState<string | null>(null)

  // Form: Department
  const [deptName, setDeptName] = useState('')
  const [editingDeptId, setEditingDeptId] = useState<string | null>(null)

  // Form: Location
  const [locCode, setLocCode] = useState('')
  const [locName, setLocName] = useState('')
  const [locType, setLocType] = useState<LocationType>('room')
  const [locParentId, setLocParentId] = useState('')
  const [editingLocId, setEditingLocId] = useState<string | null>(null)

  // Form: User
  const [userEmail, setUserEmail] = useState('')
  const [userName, setUserName] = useState('')
  const [userRole, setUserRole] = useState<Role>('handler')
  const [userDeptId, setUserDeptId] = useState('')
  const [userPassword, setUserPassword] = useState('')
  const [editingUserId, setEditingUserId] = useState<string | null>(null)

  const userCursor = userCursors.at(-1)

  const refresh = () => {
    setLoading(true)
    setRevision((v) => v + 1)
  }

  const toggleAdapterMode = () => {
    const next: CatalogAdapterMode = adapterMode === 'real' ? 'mock' : 'real'
    demoClient.setAdapterMode(next)
    setAdapterMode(next)
    setErrorNotice(null)
    setSuccessNotice('')
    setUserCursors([undefined])
    setLoading(true)
    setRevision((v) => v + 1)
  }

  const handleApiError = (err: unknown) => {
    const errObj = err as { error?: { code?: string; message?: string; status?: number }; message?: string }
    const code = errObj?.error?.code || ''
    const status = errObj?.error?.status
    const text = errorText(err)
    if (code === 'forbidden' || status === 403) {
      setErrorNotice({ kind: 'forbidden', text })
    } else if (
      status === 409 ||
      code.includes('conflict') ||
      code === 'dependency_in_use' ||
      code === 'in_use' ||
      code === 'cannot_demote_self'
    ) {
      setErrorNotice({ kind: 'conflict', text })
    } else {
      setErrorNotice({ kind: 'error', text })
    }
  }

  useEffect(() => {
    let active = true
    Promise.all([
      demoClient.listAdminCategories(),
      demoClient.listAdminDepartments(),
      demoClient.listAdminLocations(),
      demoClient.listAdminRules().catch(() => [] as AdminRuleVersion[]),
      demoClient.listAdminAuditLogs(auditFilter || undefined).catch(() => [] as AdminAuditLogItem[]),
    ])
      .then(([cats, depts, locs, ruleList, logs]) => {
        if (!active) return
        setCategories(cats)
        setDepartments(depts)
        setLocations(locs)
        setRules(ruleList)
        setAuditLogs(logs)
        setErrorNotice(null)
      })
      .catch((err) => {
        if (active) handleApiError(err)
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [revision, user.id, adapterMode, auditFilter])

  useEffect(() => {
    let active = true
    demoClient
      .listAdminUsersPage({
        limit: 20,
        cursor: userCursor,
        q: userSearch.trim() || undefined,
      })
      .then((page) => {
        if (!active) return
        setUsers(page.items)
        setUserNextCursor(page.next_cursor)
      })
      .catch((err) => {
        if (active) handleApiError(err)
      })
    return () => {
      active = false
    }
  }, [revision, user.id, adapterMode, userCursor, userSearch])

  const handleTabKeyDown = (e: KeyboardEvent<HTMLButtonElement>, current: AdminTab) => {
    const idx = ADMIN_TABS.indexOf(current)
    if (e.key === 'ArrowRight') {
      setTab(ADMIN_TABS[(idx + 1) % ADMIN_TABS.length])
    } else if (e.key === 'ArrowLeft') {
      setTab(ADMIN_TABS[(idx - 1 + ADMIN_TABS.length) % ADMIN_TABS.length])
    }
  }

  const runMutation = async (work: () => Promise<string>) => {
    if (busy) return
    setBusy(true)
    setErrorNotice(null)
    setSuccessNotice('')
    try {
      const msg = await work()
      setSuccessNotice(msg)
      refresh()
    } catch (err) {
      handleApiError(err)
    } finally {
      setBusy(false)
    }
  }

  // ---- Category handlers ----
  const submitCategory = (e: FormEvent) => {
    e.preventDefault()
    runMutation(async () => {
      if (editingCatId) {
        const updated = await demoClient.updateAdminCategory(editingCatId, {
          name: catName,
          description: catDesc || null,
          default_department_id: catDeptId || null,
          sort_order: Number(catOrder) || 0,
        })
        setEditingCatId(null)
        setCatCode('')
        setCatName('')
        setCatDesc('')
        setCatDeptId('')
        return `Đã cập nhật danh mục "${updated.name}".`
      }
      const created = await demoClient.createAdminCategory({
        code: catCode,
        name: catName,
        description: catDesc || null,
        default_department_id: catDeptId || null,
        sort_order: Number(catOrder) || 90,
      })
      setCatCode('')
      setCatName('')
      setCatDesc('')
      setCatDeptId('')
      return `Đã thêm danh mục "${created.name}" (${created.code}). Người báo cáo có thể chọn ngay trên form tạo báo cáo.`
    })
  }

  const toggleCategory = (cat: CatalogCategory) => {
    runMutation(async () => {
      const updated = await demoClient.updateAdminCategory(cat.id, { is_active: !cat.is_active })
      return updated.is_active
        ? `Đã kích hoạt lại danh mục "${updated.name}".`
        : `Đã vô hiệu hóa danh mục "${updated.name}". Hồ sơ sự cố cũ vẫn đọc được bình thường; form tạo mới sẽ không hiển thị nhóm này.`
    })
  }

  // ---- Department handlers ----
  const submitDepartment = (e: FormEvent) => {
    e.preventDefault()
    runMutation(async () => {
      if (editingDeptId) {
        const updated = await demoClient.updateAdminDepartment(editingDeptId, { name: deptName })
        setEditingDeptId(null)
        setDeptName('')
        return `Đã cập nhật tên bộ phận thành "${updated.name}".`
      }
      const created = await demoClient.createAdminDepartment({ name: deptName })
      setDeptName('')
      return `Đã thêm bộ phận "${created.name}".`
    })
  }

  const toggleDepartment = (dept: CatalogDepartment) => {
    runMutation(async () => {
      const updated = await demoClient.updateAdminDepartment(dept.id, { is_active: !dept.is_active })
      return updated.is_active
        ? `Đã kích hoạt lại bộ phận "${updated.name}".`
        : `Đã vô hiệu hóa bộ phận "${updated.name}". Dữ liệu lịch sử cũ vẫn được giữ nguyên.`
    })
  }

  // ---- Location handlers ----
  const submitLocation = (e: FormEvent) => {
    e.preventDefault()
    runMutation(async () => {
      if (editingLocId) {
        const updated = await demoClient.updateAdminLocation(editingLocId, {
          name: locName,
          parent_id: locParentId || null,
        })
        setEditingLocId(null)
        setLocCode('')
        setLocName('')
        setLocParentId('')
        return `Đã cập nhật vị trí "${updated.name}".`
      }
      const created = await demoClient.createAdminLocation({
        code: locCode,
        name: locName,
        location_type: locType,
        parent_id: locParentId || null,
      })
      setLocCode('')
      setLocName('')
      setLocParentId('')
      return `Đã thêm vị trí "${created.name}" (${created.code}).`
    })
  }

  const toggleLocation = (loc: CatalogLocation) => {
    runMutation(async () => {
      const updated = await demoClient.updateAdminLocation(loc.id, { is_active: !loc.is_active })
      return updated.is_active
        ? `Đã kích hoạt lại vị trí "${updated.name}".`
        : `Đã vô hiệu hóa vị trí "${updated.name}". Các hồ sơ cũ tham chiếu vị trí này vẫn xem được bình thường.`
    })
  }

  // ---- User handlers ----
  const submitUser = (e: FormEvent) => {
    e.preventDefault()
    runMutation(async () => {
      const deptVal = userRole === 'handler' || userRole === 'department_manager' ? userDeptId || null : null
      if (editingUserId) {
        const trimmedPass = userPassword.trim()
        const updated = await demoClient.updateAdminUser(editingUserId, {
          display_name: userName,
          role: userRole,
          department_id: deptVal,
          ...(trimmedPass ? { password: trimmedPass } : {}),
        })
        setEditingUserId(null)
        setUserEmail('')
        setUserName('')
        setUserPassword('')
        setUserDeptId('')
        return trimmedPass
          ? `Đã cập nhật tài khoản "${updated.display_name}" và đặt lại mật khẩu mới (các phiên cũ đã bị thu hồi).`
          : `Đã cập nhật tài khoản "${updated.display_name}" (${ROLE_LABELS[updated.role]}).`
      }
      const created = await demoClient.createAdminUser({
        email: userEmail,
        display_name: userName,
        role: userRole,
        department_id: deptVal,
        password: userPassword,
      })
      setUserEmail('')
      setUserName('')
      setUserPassword('')
      setUserDeptId('')
      return `Đã tạo tài khoản "${created.display_name}" (${created.email}).`
    })
  }

  const toggleUser = (target: UserSummary) => {
    runMutation(async () => {
      const updated = await demoClient.updateAdminUser(target.id, { is_active: !target.is_active })
      return updated.is_active
        ? `Đã mở khóa tài khoản "${updated.display_name}".`
        : `Đã vô hiệu hóa tài khoản "${updated.display_name}" và thu hồi phiên đăng nhập đang hoạt động.`
    })
  }

  const activateRule = (ruleVersion: AdminRuleVersion) => {
    runMutation(async () => {
      const activated = await demoClient.activateAdminRuleVersion(ruleVersion.id)
      return `Đã kích hoạt bộ quy tắc "${activated.version}". Mọi báo cáo mới sẽ đánh giá theo phiên bản này.`
    })
  }

  const deptLabel = (id: string | null) =>
    id ? departments.find((d) => d.id === id)?.name || id : 'Chưa gán'
  const locLabel = (id: string | null) =>
    id ? locations.find((l) => l.id === id)?.name || id : 'Cấp gốc'

  if (user.role !== 'administrator') {
    return (
      <section className="m-section">
        <div className="m-alert-box forbidden" role="alert">
          <ShieldAlert size={18} style={{ float: 'left', marginRight: '8px' }} />
          <strong>Từ chối truy cập (403 Forbidden):</strong>
          <p style={{ margin: '4px 0 0' }}>
            Chỉ Quản trị viên (Administrator) mới có quyền quản trị danh mục, bộ phận, vị trí và tài khoản.
          </p>
        </div>
      </section>
    )
  }

  return (
    <>
      <section className="m-page-heading">
        <div>
          <span className="m-eyebrow">QUẢN TRỊ HỆ THỐNG · {user.display_name}</span>
          <h1>Quản trị danh mục, người dùng & quy tắc</h1>
          <p>Quản lý danh mục sự cố, bộ phận, vị trí khuôn viên, tài khoản, quy tắc phân loại và nhật ký kiểm toán.</p>
        </div>
        <div style={{ display: 'flex', gap: '10px', alignItems: 'center', flexWrap: 'wrap' }}>
          {import.meta.env.DEV && (
            <button
              type="button"
              className={`m-adapter-toggle ${adapterMode === 'real' ? 'real' : 'mock'}`}
              onClick={toggleAdapterMode}
              aria-label={`Chế độ kết nối hiện tại: ${adapterMode === 'real' ? 'API Thật' : 'Mock Adapter'}`}
            >
              <Database size={15} />
              <span>Nguồn: {adapterMode === 'real' ? 'API Thật (DB)' : 'Mock Adapter'}</span>
            </button>
          )}
          <button className="m-button secondary" onClick={refresh}>
            <RefreshCw size={17} /> Làm mới
          </button>
        </div>
      </section>

      <section className="m-metrics four">
        <Metric
          label="Danh mục hoạt động"
          value={categories.filter((c) => c.is_active).length}
          note={`Tổng ${categories.length} nhóm sự cố`}
          icon={FolderKanban}
        />
        <Metric
          label="Bộ phận xử lý"
          value={departments.filter((d) => d.is_active).length}
          note={`Tổng ${departments.length} bộ phận`}
          icon={Building2}
        />
        <Metric
          label="Vị trí khuôn viên"
          value={locations.filter((l) => l.is_active).length}
          note={`Tổng ${locations.length} tòa nhà / phòng`}
          icon={MapPin}
        />
        <Metric
          label="Tài khoản (trang này)"
          value={users.filter((u) => u.is_active).length}
          note={`Hiển thị ${users.length} tài khoản`}
          icon={Users}
        />
      </section>

      {errorNotice && (
        <div
          className={`m-alert-box ${errorNotice.kind === 'conflict' ? 'conflict' : 'forbidden'}`}
          role="alert"
        >
          {errorNotice.kind === 'conflict' ? (
            <AlertCircle size={18} style={{ float: 'left', marginRight: '8px' }} />
          ) : (
            <ShieldAlert size={18} style={{ float: 'left', marginRight: '8px' }} />
          )}
          <strong>
            {errorNotice.kind === 'forbidden'
              ? 'Lỗi quyền truy cập (403):'
              : errorNotice.kind === 'conflict'
                ? 'Xung đột / Ràng buộc phụ thuộc (409):'
                : 'Không thể hoàn tất thao tác:'}
          </strong>
          <p style={{ margin: '4px 0 0' }}>{errorNotice.text}</p>
        </div>
      )}

      {successNotice && (
        <div className="m-alert-box success" role="status">
          <CheckCircle2 size={18} style={{ float: 'left', marginRight: '8px' }} />
          <strong>Thao tác thành công:</strong>
          <p style={{ margin: '4px 0 0' }}>{successNotice}</p>
        </div>
      )}

      <section className="m-section">
        <div className="m-panel-tabs" role="tablist" aria-label="Danh mục quản trị">
          <button
            role="tab"
            aria-selected={tab === 'categories'}
            tabIndex={tab === 'categories' ? 0 : -1}
            className={tab === 'categories' ? 'active' : ''}
            onClick={() => setTab('categories')}
            onKeyDown={(e) => handleTabKeyDown(e, 'categories')}
          >
            Danh mục ({categories.length})
          </button>
          <button
            role="tab"
            aria-selected={tab === 'departments'}
            tabIndex={tab === 'departments' ? 0 : -1}
            className={tab === 'departments' ? 'active' : ''}
            onClick={() => setTab('departments')}
            onKeyDown={(e) => handleTabKeyDown(e, 'departments')}
          >
            Bộ phận ({departments.length})
          </button>
          <button
            role="tab"
            aria-selected={tab === 'locations'}
            tabIndex={tab === 'locations' ? 0 : -1}
            className={tab === 'locations' ? 'active' : ''}
            onClick={() => setTab('locations')}
            onKeyDown={(e) => handleTabKeyDown(e, 'locations')}
          >
            Vị trí ({locations.length})
          </button>
          <button
            role="tab"
            aria-selected={tab === 'users'}
            tabIndex={tab === 'users' ? 0 : -1}
            className={tab === 'users' ? 'active' : ''}
            onClick={() => setTab('users')}
            onKeyDown={(e) => handleTabKeyDown(e, 'users')}
          >
            Người dùng
          </button>
          <button
            role="tab"
            aria-selected={tab === 'rules'}
            tabIndex={tab === 'rules' ? 0 : -1}
            className={tab === 'rules' ? 'active' : ''}
            onClick={() => setTab('rules')}
            onKeyDown={(e) => handleTabKeyDown(e, 'rules')}
          >
            Quy tắc ({rules.length})
          </button>
          <button
            role="tab"
            aria-selected={tab === 'audit'}
            tabIndex={tab === 'audit' ? 0 : -1}
            className={tab === 'audit' ? 'active' : ''}
            onClick={() => setTab('audit')}
            onKeyDown={(e) => handleTabKeyDown(e, 'audit')}
          >
            Nhật ký kiểm toán
          </button>
        </div>

        {loading ? (
          <Loading />
        ) : tab === 'categories' ? (
          <div className="m-admin-body">
            <form className="m-admin-form" onSubmit={submitCategory}>
              <h3>{editingCatId ? 'Chỉnh sửa danh mục sự cố' : 'Thêm danh mục sự cố mới'}</h3>
              <div className="m-form-grid">
                <label className="m-field">
                  <span>Mã danh mục (code) <b>*</b></span>
                  <input
                    value={catCode}
                    onChange={(e) => setCatCode(e.target.value)}
                    disabled={!!editingCatId}
                    placeholder="Ví dụ: parking_issue"
                    required={!editingCatId}
                  />
                </label>
                <label className="m-field">
                  <span>Tên hiển thị <b>*</b></span>
                  <input
                    value={catName}
                    onChange={(e) => setCatName(e.target.value)}
                    placeholder="Ví dụ: Sự cố nhà xe"
                    required
                  />
                </label>
                <label className="m-field">
                  Bộ phận mặc định
                  <select value={catDeptId} onChange={(e) => setCatDeptId(e.target.value)}>
                    <option value="">Hàng đợi chung / Chưa gán</option>
                    {departments
                      .filter((d) => d.is_active)
                      .map((d) => (
                        <option key={d.id} value={d.id}>
                          {d.name}
                        </option>
                      ))}
                  </select>
                </label>
                <label className="m-field">
                  Thứ tự hiển thị
                  <input
                    type="number"
                    min={0}
                    max={10000}
                    value={catOrder}
                    onChange={(e) => setCatOrder(e.target.value)}
                  />
                </label>
                <label className="m-field full">
                  Mô tả ngắn
                  <input
                    value={catDesc}
                    onChange={(e) => setCatDesc(e.target.value)}
                    placeholder="Mô tả để người báo cáo chọn đúng nhóm sự cố"
                  />
                </label>
              </div>
              <div className="m-admin-form-actions">
                {editingCatId && (
                  <button
                    type="button"
                    className="m-button secondary"
                    onClick={() => {
                      setEditingCatId(null)
                      setCatCode('')
                      setCatName('')
                      setCatDesc('')
                      setCatDeptId('')
                    }}
                  >
                    Hủy sửa
                  </button>
                )}
                <button className="m-button primary" disabled={busy}>
                  {editingCatId ? <Save size={16} /> : <Plus size={16} />} {editingCatId ? 'Lưu thay đổi' : 'Thêm danh mục'}
                </button>
              </div>
            </form>

            <div className="m-admin-list">
              {categories.map((cat) => (
                <div className="m-admin-row" key={cat.id}>
                  <div className="m-admin-row-main">
                    <strong>
                      {cat.name} <code>{cat.code}</code>
                    </strong>
                    <small>
                      Bộ phận: {deptLabel(cat.default_department_id)} · Thứ tự: {cat.sort_order}
                      {cat.description ? ` · ${cat.description}` : ''}
                    </small>
                  </div>
                  <div className="m-admin-row-actions">
                    <span className={`m-status ${cat.is_active ? 'resolved' : 'closed'}`}>
                      <i />
                      {cat.is_active ? 'Đang dùng' : 'Đã vô hiệu hóa'}
                    </span>
                    <button
                      type="button"
                      className="m-button secondary"
                      onClick={() => {
                        setEditingCatId(cat.id)
                        setCatCode(cat.code)
                        setCatName(cat.name)
                        setCatDesc(cat.description || '')
                        setCatDeptId(cat.default_department_id || '')
                        setCatOrder(String(cat.sort_order))
                      }}
                    >
                      Sửa
                    </button>
                    <button
                      type="button"
                      className="m-button secondary"
                      disabled={busy}
                      onClick={() => toggleCategory(cat)}
                    >
                      {cat.is_active ? 'Vô hiệu hóa' : 'Kích hoạt'}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        ) : tab === 'departments' ? (
          <div className="m-admin-body">
            <form className="m-admin-form" onSubmit={submitDepartment}>
              <h3>{editingDeptId ? 'Chỉnh sửa bộ phận' : 'Thêm bộ phận mới'}</h3>
              <div className="m-form-grid">
                <label className="m-field full">
                  <span>Tên bộ phận <b>*</b></span>
                  <input
                    value={deptName}
                    onChange={(e) => setDeptName(e.target.value)}
                    placeholder="Ví dụ: An ninh khuôn viên"
                    required
                  />
                </label>
              </div>
              <div className="m-admin-form-actions">
                {editingDeptId && (
                  <button
                    type="button"
                    className="m-button secondary"
                    onClick={() => {
                      setEditingDeptId(null)
                      setDeptName('')
                    }}
                  >
                    Hủy sửa
                  </button>
                )}
                <button className="m-button primary" disabled={busy}>
                  {editingDeptId ? <Save size={16} /> : <Plus size={16} />} {editingDeptId ? 'Lưu bộ phận' : 'Thêm bộ phận'}
                </button>
              </div>
            </form>

            <div className="m-admin-list">
              {departments.map((dept) => (
                <div className="m-admin-row" key={dept.id}>
                  <div className="m-admin-row-main">
                    <strong>{dept.name}</strong>
                    <small>ID: #{dept.id.slice(-8)}</small>
                  </div>
                  <div className="m-admin-row-actions">
                    <span className={`m-status ${dept.is_active ? 'resolved' : 'closed'}`}>
                      <i />
                      {dept.is_active ? 'Hoạt động' : 'Đã vô hiệu hóa'}
                    </span>
                    <button
                      type="button"
                      className="m-button secondary"
                      onClick={() => {
                        setEditingDeptId(dept.id)
                        setDeptName(dept.name)
                      }}
                    >
                      Sửa
                    </button>
                    <button
                      type="button"
                      className="m-button secondary"
                      disabled={busy}
                      onClick={() => toggleDepartment(dept)}
                    >
                      {dept.is_active ? 'Vô hiệu hóa' : 'Kích hoạt'}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        ) : tab === 'locations' ? (
          <div className="m-admin-body">
            <form className="m-admin-form" onSubmit={submitLocation}>
              <h3>{editingLocId ? 'Chỉnh sửa vị trí' : 'Thêm vị trí khuôn viên'}</h3>
              <div className="m-form-grid">
                <label className="m-field">
                  <span>Mã vị trí <b>*</b></span>
                  <input
                    value={locCode}
                    onChange={(e) => setLocCode(e.target.value)}
                    disabled={!!editingLocId}
                    placeholder="Ví dụ: B1-302"
                    required={!editingLocId}
                  />
                </label>
                <label className="m-field">
                  <span>Tên vị trí <b>*</b></span>
                  <input
                    value={locName}
                    onChange={(e) => setLocName(e.target.value)}
                    placeholder="Ví dụ: Phòng học B1-302"
                    required
                  />
                </label>
                <label className="m-field">
                  Loại vị trí
                  <select
                    value={locType}
                    disabled={!!editingLocId}
                    onChange={(e) => setLocType(e.target.value as LocationType)}
                  >
                    <option value="building">Tòa nhà</option>
                    <option value="area">Khu vực</option>
                    <option value="room">Phòng</option>
                  </select>
                </label>
                <label className="m-field">
                  Trực thuộc (vị trí cha)
                  <select value={locParentId} onChange={(e) => setLocParentId(e.target.value)}>
                    <option value="">Cấp gốc (không có)</option>
                    {locations
                      .filter((l) => l.is_active && l.id !== editingLocId)
                      .map((l) => (
                        <option key={l.id} value={l.id}>
                          {l.name} ({l.code})
                        </option>
                      ))}
                  </select>
                </label>
              </div>
              <div className="m-admin-form-actions">
                {editingLocId && (
                  <button
                    type="button"
                    className="m-button secondary"
                    onClick={() => {
                      setEditingLocId(null)
                      setLocCode('')
                      setLocName('')
                      setLocParentId('')
                    }}
                  >
                    Hủy sửa
                  </button>
                )}
                <button className="m-button primary" disabled={busy}>
                  {editingLocId ? <Save size={16} /> : <Plus size={16} />} {editingLocId ? 'Lưu vị trí' : 'Thêm vị trí'}
                </button>
              </div>
            </form>

            <div className="m-admin-list">
              {locations.map((loc) => (
                <div className="m-admin-row" key={loc.id}>
                  <div className="m-admin-row-main">
                    <strong>
                      {loc.name} <code>{loc.code}</code>
                    </strong>
                    <small>
                      {LOCATION_TYPE_LABELS[loc.location_type]} · Trực thuộc: {locLabel(loc.parent_id)}
                    </small>
                  </div>
                  <div className="m-admin-row-actions">
                    <span className={`m-status ${loc.is_active ? 'resolved' : 'closed'}`}>
                      <i />
                      {loc.is_active ? 'Hoạt động' : 'Đã vô hiệu hóa'}
                    </span>
                    <button
                      type="button"
                      className="m-button secondary"
                      onClick={() => {
                        setEditingLocId(loc.id)
                        setLocCode(loc.code)
                        setLocName(loc.name)
                        setLocType(loc.location_type)
                        setLocParentId(loc.parent_id || '')
                      }}
                    >
                      Sửa
                    </button>
                    <button
                      type="button"
                      className="m-button secondary"
                      disabled={busy}
                      onClick={() => toggleLocation(loc)}
                    >
                      {loc.is_active ? 'Vô hiệu hóa' : 'Kích hoạt'}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        ) : tab === 'users' ? (
          <div className="m-admin-body">
            <form className="m-admin-form" onSubmit={submitUser}>
              <h3>{editingUserId ? 'Chỉnh sửa / Đặt lại mật khẩu tài khoản' : 'Tạo tài khoản mới'}</h3>
              <div className="m-form-grid">
                <label className="m-field">
                  <span>Email <b>*</b></span>
                  <input
                    type="email"
                    value={userEmail}
                    onChange={(e) => setUserEmail(e.target.value)}
                    disabled={!!editingUserId}
                    placeholder="user@usth.edu.vn"
                    required={!editingUserId}
                  />
                </label>
                <label className="m-field">
                  <span>Tên hiển thị <b>*</b></span>
                  <input
                    value={userName}
                    onChange={(e) => setUserName(e.target.value)}
                    placeholder="Nguyễn Văn A"
                    required
                  />
                </label>
                <label className="m-field">
                  Vai trò
                  <select value={userRole} onChange={(e) => setUserRole(e.target.value as Role)}>
                    <option value="reporter">Người báo cáo</option>
                    <option value="handler">Nhân viên xử lý</option>
                    <option value="department_manager">Trưởng bộ phận</option>
                    <option value="administrator">Quản trị viên</option>
                  </select>
                </label>
                <label className="m-field">
                  <span>Bộ phận {(userRole === 'handler' || userRole === 'department_manager') && <b>*</b>}</span>
                  <select
                    value={userDeptId}
                    onChange={(e) => setUserDeptId(e.target.value)}
                    disabled={userRole === 'reporter' || userRole === 'administrator'}
                  >
                    <option value="">Không thuộc bộ phận</option>
                    {departments
                      .filter((d) => d.is_active)
                      .map((d) => (
                        <option key={d.id} value={d.id}>
                          {d.name}
                        </option>
                      ))}
                  </select>
                </label>
                <label className="m-field full">
                  <span>
                    {editingUserId
                      ? 'Đặt lại mật khẩu mới (để trống nếu giữ nguyên, tối thiểu 12 ký tự)'
                      : <>Mật khẩu khởi tạo (tối thiểu 12 ký tự) <b>*</b></>}
                  </span>
                  <input
                    type="password"
                    value={userPassword}
                    onChange={(e) => setUserPassword(e.target.value)}
                    minLength={userPassword ? 12 : undefined}
                    placeholder={
                      editingUserId
                        ? 'Nhập mật khẩu mới nếu cần reset cho người dùng'
                        : 'Nhập mật khẩu tối thiểu 12 ký tự'
                    }
                    required={!editingUserId}
                  />
                </label>
              </div>
              <div className="m-admin-form-actions">
                {editingUserId && (
                  <button
                    type="button"
                    className="m-button secondary"
                    onClick={() => {
                      setEditingUserId(null)
                      setUserEmail('')
                      setUserName('')
                      setUserPassword('')
                      setUserDeptId('')
                    }}
                  >
                    Hủy sửa
                  </button>
                )}
                <button className="m-button primary" disabled={busy}>
                  {editingUserId ? <Save size={16} /> : <Plus size={16} />} {editingUserId ? 'Lưu tài khoản' : 'Tạo tài khoản'}
                </button>
              </div>
            </form>

            <div className="m-toolbar m-admin-toolbar">
              <label className="m-search">
                <Search size={18} />
                <input
                  value={userSearch}
                  maxLength={120}
                  onChange={(e) => {
                    setUserCursors([undefined])
                    setUserSearch(e.target.value)
                  }}
                  placeholder="Tìm người dùng theo tên hoặc email"
                />
              </label>
            </div>

            <div className="m-admin-list">
              {users.map((u) => (
                <div className="m-admin-row" key={u.id}>
                  <div className="m-admin-row-main">
                    <strong>
                      {u.display_name} <code>{ROLE_LABELS[u.role]}</code>
                    </strong>
                    <small>
                      {u.email} · Bộ phận: {deptLabel(u.department_id)}
                    </small>
                  </div>
                  <div className="m-admin-row-actions">
                    <span className={`m-status ${u.is_active ? 'resolved' : 'closed'}`}>
                      <i />
                      {u.is_active ? 'Đang hoạt động' : 'Đã khóa'}
                    </span>
                    <button
                      type="button"
                      className="m-button secondary"
                      onClick={() => {
                        setEditingUserId(u.id)
                        setUserEmail(u.email)
                        setUserName(u.display_name)
                        setUserRole(u.role)
                        setUserDeptId(u.department_id || '')
                        setUserPassword('')
                      }}
                    >
                      Sửa / Reset MK
                    </button>
                    <button
                      type="button"
                      className="m-button secondary"
                      disabled={busy}
                      onClick={() => toggleUser(u)}
                    >
                      {u.is_active ? 'Vô hiệu hóa' : 'Mở khóa'}
                    </button>
                  </div>
                </div>
              ))}
            </div>

            <CursorPager
              page={userCursors.length}
              hasNext={Boolean(userNextCursor)}
              onPrevious={() => setUserCursors((prev) => prev.slice(0, -1))}
              onNext={() => {
                if (userNextCursor) setUserCursors((prev) => [...prev, userNextCursor])
              }}
            />
          </div>
        ) : tab === 'rules' ? (
          <div className="m-admin-body">
            <h3>Phiên bản bộ quy tắc phân loại ({rules.length})</h3>
            <p className="m-muted">
              Mọi báo cáo mới sẽ được phân loại theo phiên bản đang kích hoạt. Báo cáo cũ chỉ đổi phân loại khi quản trị viên đánh giá lại thủ công.
            </p>
            <div className="m-admin-list">
              {rules.map((rv) => (
                <div className="m-admin-row" key={rv.id}>
                  <div className="m-admin-row-main">
                    <strong>
                      {rv.version} <code>{rv.rules.length} quy tắc</code>
                    </strong>
                    <small>Tạo lúc: {formatDate(rv.created_at)}</small>
                  </div>
                  <div className="m-admin-row-actions">
                    <span className={`m-status ${rv.is_active ? 'resolved' : 'closed'}`}>
                      <i />
                      {rv.is_active ? 'Đang kích hoạt' : 'Chưa kích hoạt'}
                    </span>
                    {!rv.is_active && (
                      <button
                        type="button"
                        className="m-button primary"
                        disabled={busy}
                        onClick={() => activateRule(rv)}
                      >
                        Kích hoạt
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        ) : (
          <div className="m-admin-body">
            <div className="m-toolbar m-admin-toolbar">
              <select
                aria-label="Lọc loại đối tượng kiểm toán"
                value={auditFilter}
                onChange={(e) => setAuditFilter(e.target.value)}
              >
                <option value="">Tất cả đối tượng</option>
                <option value="user">Người dùng</option>
                <option value="department">Bộ phận</option>
                <option value="category">Danh mục</option>
                <option value="location">Vị trí</option>
                <option value="rule_version">Phiên bản quy tắc</option>
                <option value="outbox_event">Sự kiện Automation</option>
              </select>
            </div>
            <div className="m-admin-list">
              {auditLogs.length === 0 ? (
                <p className="m-muted m-admin-empty">Chưa có bản ghi nhật ký quản trị phù hợp.</p>
              ) : (
                auditLogs.map((log) => (
                  <div className="m-admin-row" key={log.id}>
                    <div className="m-admin-row-main">
                      <strong>
                        {log.action} <code>{log.target_type}</code>
                      </strong>
                      <small>
                        Đối tượng: #{log.target_id.slice(0, 8)} · Mã yêu cầu: #{log.request_id.slice(0, 8)} ·{' '}
                        {formatDate(log.created_at)}
                      </small>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        )}
      </section>
    </>
  )
}
