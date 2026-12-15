/**
 * Test Suite Task N7-NC9-02: UI quản trị danh mục và bộ lọc API thật (W9)
 * Người thực hiện: Nguyễn Nhật Quang (N7 - Quản trị và điều phối trên web FE)
 * Tiêu chí hoàn thành:
 * 1. Nối thêm/sửa/disable category, department, location và user theo API N1.
 * 2. Nối hàng đợi chung, category mới và bộ lọc với API N2/N3.
 * 3. Hiển thị lỗi quyền, dependency đang được dùng và kết quả disable rõ ràng.
 * 4. Admin thêm nhóm mới và dùng ngay trên reporter; hồ sơ cũ còn đọc được; staff lọc đúng scope; thao tác sai quyền bị chặn.
 */

import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { adminCatalogAdapter } from './src/api/admin-catalog-adapter.ts'
import { demoClient } from './src/api/demo-client.ts'
import { staffApiAdapter } from './src/api/staff-api-adapter.ts'
import { MOCK_USERS } from './src/mocks/mock-users.ts'

console.log('--- BẮT ĐẦU KIỂM THỬ TASK N7-NC9-02: UI QUẢN TRỊ DANH MỤC & BỘ LỌC API THẬT (NGUYỄN NHẬT QUANG) ---\n')

const admin = MOCK_USERS['user-admin']
const managerCsvc = MOCK_USERS['user-manager-csvc']
const handlerCsvc = MOCK_USERS['user-handler-csvc']
const reporter = MOCK_USERS['user-reporter']

demoClient.setAdapterMode('mock')
demoClient.setReporterAdapterMode('mock')
demoClient.resetDemoData()

// ============================================================================
// 1. ADMIN THÊM NHÓM MỚI -> DÙNG NGAY TRÊN REPORTER -> DISABLE -> HỒ SƠ CŨ CÒN ĐỌC ĐƯỢC
// ============================================================================
console.log('--- 1. Luồng Admin thêm danh mục mới → Reporter dùng ngay → Disable → Hồ sơ cũ vẫn đọc được ---')

await demoClient.login(admin.email)
const newCat = await demoClient.createAdminCategory({
  code: 'parking_issue',
  name: 'Sự cố nhà xe',
  description: 'Mất thẻ xe, tắc lối ra vào hoặc hư hỏng rào chắn bãi xe.',
  default_department_id: '20000000-0000-4000-8000-000000000001',
  sort_order: 95,
})
assert.equal(newCat.code, 'parking_issue')
assert.equal(newCat.is_active, true)

// Reporter thấy ngay danh mục mới trong catalog active và tạo được báo cáo
const activeForReporter = await demoClient.getActiveCategories()
assert.ok(activeForReporter.some((c) => c.code === 'parking_issue'), 'Reporter phải thấy ngay danh mục mới thêm')

await demoClient.login(reporter.email)
const createdReport = await demoClient.createIncident(
  {
    category: 'parking_issue',
    title: 'Barie nhà xe B1 bị kẹt không mở được',
    description: 'Cổng ra nhà xe tầng hầm B1 bị kẹt thanh chắn, sinh viên xếp hàng dài không ra được.',
    building: 'Tòa nhà B1',
    location_detail: 'Cổng ra bãi xe hầm B1',
    answers: { additional_note: 'Cần kỹ thuật kiểm tra cảm biến barie' },
  },
  '99990001-0000-4000-8000-000000000001'
)
assert.equal(createdReport.status, 201)
assert.equal(createdReport.data.category, 'parking_issue')
const oldIncidentId = createdReport.data.id

// Admin sửa tên rồi vô hiệu hóa (disable) danh mục mới
await demoClient.login(admin.email)
const renamedCat = await demoClient.updateAdminCategory(newCat.id, { name: 'Sự cố bãi gửi xe' })
assert.equal(renamedCat.name, 'Sự cố bãi gửi xe')

const disabledCat = await demoClient.updateAdminCategory(newCat.id, { is_active: false })
assert.equal(disabledCat.is_active, false)

// Danh mục đã disable biến mất khỏi danh sách tạo mới của Reporter
const activeAfterDisable = await demoClient.getActiveCategories()
assert.ok(!activeAfterDisable.some((c) => c.code === 'parking_issue'), 'Danh mục đã disable không được hiện ở form tạo mới')

// Hồ sơ cũ với danh mục đã disable VẪN đọc được bình thường trên Reporter
await demoClient.login(reporter.email)
const readableOldRecord = await demoClient.getReporterIncidentDetail(oldIncidentId)
assert.equal(readableOldRecord.id, oldIncidentId)
assert.equal(readableOldRecord.category, 'parking_issue')
console.log('✓ Admin thêm nhóm mới → Reporter tạo báo cáo thành công → Disable ẩn khỏi tạo mới → Hồ sơ cũ vẫn đọc bình thường')

// ============================================================================
// 2. ADMIN CRUD + DISABLE DEPARTMENT, LOCATION, USER & LỖI DEPENDENCY ĐANG DÙNG
// ============================================================================
console.log('\n--- 2. Kiểm thử CRUD/Disable Department, Location, User & Ràng buộc Dependency (409) ---')

await demoClient.login(admin.email)

// 2.1 Department: Tạo mới -> Sửa -> Disable thành công; thử disable bộ phận đang có nhân sự/danh mục -> bị chặn 409
const newDept = await demoClient.createAdminDepartment({ name: 'An ninh khuôn viên' })
assert.equal(newDept.is_active, true)
const editedDept = await demoClient.updateAdminDepartment(newDept.id, { name: 'An ninh & Trật tự' })
assert.equal(editedDept.name, 'An ninh & Trật tự')
const disabledNewDept = await demoClient.updateAdminDepartment(newDept.id, { is_active: false })
assert.equal(disabledNewDept.is_active, false)

let deptDependencyBlocked = false
try {
  await demoClient.updateAdminDepartment('20000000-0000-4000-8000-000000000001', { is_active: false })
} catch (err: unknown) {
  const errObj = err as { error?: { code?: string; status?: number } }
  assert.equal(errObj.error?.code, 'dependency_in_use')
  assert.equal(errObj.error?.status, 409)
  deptDependencyBlocked = true
}
assert.ok(deptDependencyBlocked, 'Disable bộ phận đang có nhân sự/danh mục hoạt động phải báo lỗi dependency_in_use (409)')

// 2.2 Location: Tạo mới -> Sửa -> Disable thành công; thử disable tòa nhà đang có phòng con -> bị chặn 409
const newLoc = await demoClient.createAdminLocation({
  code: 'B1-305',
  name: 'Phòng học B1-305',
  location_type: 'room',
  parent_id: '40000000-0000-4000-8000-000000000003',
})
assert.equal(newLoc.code, 'B1-305')
const disabledLoc = await demoClient.updateAdminLocation(newLoc.id, { is_active: false })
assert.equal(disabledLoc.is_active, false)

let locDependencyBlocked = false
try {
  await demoClient.updateAdminLocation('40000000-0000-4000-8000-000000000001', { is_active: false })
} catch (err: unknown) {
  const errObj = err as { error?: { code?: string; status?: number } }
  assert.equal(errObj.error?.code, 'dependency_in_use')
  locDependencyBlocked = true
}
assert.ok(locDependencyBlocked, 'Disable tòa nhà đang có phòng con hoạt động phải báo lỗi dependency_in_use (409)')

// 2.3 User: Tạo mới -> Sửa -> Khóa (disable); chặn Admin tự khóa chính mình (cannot_demote_self)
const newUser = await demoClient.createAdminUser({
  email: 'ktv.moi@usth.edu.vn',
  display_name: 'Trần Văn Kỹ Thuật',
  role: 'handler',
  department_id: '20000000-0000-4000-8000-000000000001',
  password: 'StrongDemoPassword!2026',
})
assert.equal(newUser.is_active, true)
const lockedUser = await demoClient.updateAdminUser(newUser.id, { is_active: false })
assert.equal(lockedUser.is_active, false)

let selfDemoteBlocked = false
try {
  await demoClient.updateAdminUser(admin.id, { is_active: false })
} catch (err: unknown) {
  const errObj = err as { error?: { code?: string; status?: number } }
  assert.equal(errObj.error?.code, 'cannot_demote_self')
  selfDemoteBlocked = true
}
assert.ok(selfDemoteBlocked, 'Admin không được tự vô hiệu hóa chính mình')
console.log('✓ CRUD + Disable cho Department, Location, User & cảnh báo dependency_in_use / cannot_demote_self đạt 100%')

// ============================================================================
// 3. LỖI PHÂN QUYỀN (403 FORBIDDEN) & STAFF LỌC ĐÚNG SCOPE + HÀNG ĐỢI CHUNG
// ============================================================================
console.log('\n--- 3. Kiểm thử Chặn sai quyền (403) & Staff lọc đúng Scope / Hàng đợi chung ---')

for (const nonAdmin of [reporter, handlerCsvc, managerCsvc]) {
  await demoClient.login(nonAdmin.email)
  let blocked = false
  try {
    await demoClient.createAdminCategory({ code: `unauth_${nonAdmin.role}`, name: 'Trái phép' })
  } catch (err: unknown) {
    const errObj = err as { error?: { code?: string; status?: number } }
    assert.equal(errObj.error?.code, 'forbidden')
    assert.equal(errObj.error?.status, 403)
    blocked = true
  }
  assert.ok(blocked, `Vai trò ${nonAdmin.role} phải bị chặn 403 khi thao tác quản trị`)
}

// Staff lọc đúng scope: Manager CSVC chỉ thấy sự cố thuộc dept-csvc
await demoClient.login(managerCsvc.email)
const csvcWater = await demoClient.staffIncidents({ category: 'water_leak' })
assert.ok(csvcWater.length > 0)
assert.ok(csvcWater.every((i) => i.department_id === 'dept-csvc' && i.category === 'water_leak'))

// Admin lọc được hàng đợi chung (triage_required=true)
await demoClient.login(admin.email)
const triageQueue = await demoClient.staffIncidents({ triage_required: true })
assert.ok(triageQueue.length > 0 && triageQueue.every((i) => i.triage_required))
console.log('✓ Chặn 403 cho Reporter/Handler/Manager và lọc Staff đúng phạm vi bộ phận + hàng đợi chung (triage_required)')

// ============================================================================
// 4. KIỂM TRA REAL HTTP ADAPTER N1/N2/N3 (MOCK FETCH CONTRACT)
// ============================================================================
console.log('\n--- 4. Kiểm thử Real API Adapter N1 (/api/v1/admin/*, /api/v1/catalog/*) & N2/N3 (/api/v1/incidents) ---')

const originalFetch = globalThis.fetch
const seenUrls: string[] = []
try {
  adminCatalogAdapter.setMode('real')
  adminCatalogAdapter.setBaseUrl('/api/v1')
  adminCatalogAdapter.setBearerToken('nc9-real-admin-token')
  staffApiAdapter.setMode('real')
  staffApiAdapter.setBaseUrl('/api/v1')
  staffApiAdapter.setBearerToken('nc9-real-admin-token')

  globalThis.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    seenUrls.push(`${init?.method || 'GET'} ${url}`)
    if (url.includes('/admin/categories') && init?.method === 'POST') {
      return new Response(
        JSON.stringify({
          id: '30000000-0000-4000-8000-000000000099',
          code: 'library_noise',
          name: 'Tiếng ồn thư viện',
          description: null,
          default_department_id: null,
          is_active: true,
          sort_order: 90,
        }),
        { status: 201, headers: { 'Content-Type': 'application/json' } }
      )
    }
    if (url.includes('/admin/departments/in-use-id')) {
      return new Response(
        JSON.stringify({ error: { code: 'dependency_in_use', message: 'Bộ phận đang được sử dụng.' } }),
        { status: 409, headers: { 'Content-Type': 'application/json' } }
      )
    }
    if (url.includes('/catalog/categories')) {
      return new Response(JSON.stringify([{ id: '1', code: 'library_noise', name: 'Tiếng ồn thư viện', description: null, default_department_id: null, is_active: true, sort_order: 90 }]), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    }
    return new Response(JSON.stringify({ items: [], next_cursor: null }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    })
  }

  const realCat = await adminCatalogAdapter.createCategory({ code: 'library_noise', name: 'Tiếng ồn thư viện' }, admin)
  assert.equal(realCat.code, 'library_noise')
  const realCatalog = await adminCatalogAdapter.getActiveCategories()
  assert.equal(realCatalog[0].code, 'library_noise')
  await staffApiAdapter.getStaffQueue(admin, { category: 'library_noise', triage_required: true, limit: 20 })

  let real409 = false
  try {
    await adminCatalogAdapter.updateDepartment('in-use-id', { is_active: false }, admin)
  } catch (err: unknown) {
    assert.equal((err as { error?: { status?: number; code?: string } }).error?.status, 409)
    real409 = true
  }
  assert.ok(real409)
  assert.ok(seenUrls.some((u) => u.includes('POST /api/v1/admin/categories')))
  assert.ok(seenUrls.some((u) => u.includes('GET /api/v1/catalog/categories')))
  assert.ok(seenUrls.some((u) => u.includes('category_id=library_noise') && u.includes('triage_required=true')))
  console.log('✓ Real HTTP Adapter gọi đúng endpoint N1/N2/N3 và bắt chuẩn lỗi 409 dependency')
} finally {
  globalThis.fetch = originalFetch
  adminCatalogAdapter.setBearerToken(null)
  adminCatalogAdapter.setMode('mock')
  staffApiAdapter.setBearerToken(null)
  staffApiAdapter.setMode('mock')
}

// ============================================================================
// 5. KIỂM TRA ĐỒNG BỘ GIAO DIỆN EVONDEVKIT TRÊN ADMIN / STAFF / REPORTER
// ============================================================================
console.log('\n--- 5. Kiểm tra Đồng bộ Giao diện evondevKit ---')
const adminUi = readFileSync(resolve(process.cwd(), 'src/modern/AdminWorkspace.tsx'), 'utf-8')
const staffUi = readFileSync(resolve(process.cwd(), 'src/modern/StaffWorkspace.tsx'), 'utf-8')
const appUi = readFileSync(resolve(process.cwd(), 'src/App.tsx'), 'utf-8')

assert.ok(adminUi.includes('role="tablist"') && adminUi.includes('m-adapter-toggle') && adminUi.includes('m-alert-box'))
assert.ok(staffUi.includes('Lọc theo danh mục') && staffUi.includes('Hàng đợi chung (Chờ phân loại)'))
assert.ok(appUi.includes('AdminWorkspace') && appUi.includes("admin: '/admin'"))
console.log('✓ AdminWorkspace, StaffWorkspace và App.tsx đồng bộ hoàn toàn theo form evondevKit')

await demoClient.logout()
demoClient.resetDemoData()

console.log('\n🎉 ĐẠT TOÀN BỘ CÁC MỤC KIỂM THỬ TASK N7-NC9-02 CỦA NGUYỄN NHẬT QUANG!')
console.log('✅ Tiêu chí hoàn thành: Quản trị category/department/location/user theo API N1; nối hàng đợi chung & bộ lọc N2/N3; hiển thị rõ lỗi quyền/dependency/disable.')
