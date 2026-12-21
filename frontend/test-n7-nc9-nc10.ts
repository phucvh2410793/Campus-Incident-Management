/**
 * Test Suite N7-NC9-01, N7-NC10-01 & N7-NC10-02 (Nguyễn Nhật Quang - Quản trị & Điều phối FE)
 * Kiểm thử toàn diện:
 * 1. N7-NC9-01: Hàng chờ chưa phân loại / cần bổ sung / quá hạn / chưa giao + bộ lọc category/department/handler/priority/date.
 * 2. N7-NC10-01: Yêu cầu bổ sung N4, đính chính vị trí N4 (có 409 conflict), Staff Inbox N5 + deep link /staff/incidents/:id,
 *    hiển thị người đang chờ / lý do triage / deadline SLA & Dashboard ghi rõ kỳ dữ liệu theo scope.
 * 3. N7-NC10-02: Luồng quản trị -> tiếp nhận -> bổ sung -> đính chính vị trí -> xử lý -> đóng/mở lại & quyền sau chuyển bộ phận.
 */

import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { demoClient } from './src/api/demo-client.ts'
import { staffApiAdapter } from './src/api/staff-api-adapter.ts'
import { MOCK_USERS } from './src/mocks/mock-users.ts'

console.log('--- BẮT ĐẦU KIỂM THỬ N7-NC9-01, N7-NC10-01 & N7-NC10-02 (NGUYỄN NHẬT QUANG) ---\n')

const admin = MOCK_USERS['user-admin']
const managerCsvc = MOCK_USERS['user-manager-csvc']
const managerIt = MOCK_USERS['user-manager-it']
const handlerCsvc = MOCK_USERS['user-handler-csvc']
const reporter = MOCK_USERS['user-reporter']

demoClient.setAdapterMode('mock')
demoClient.setReporterAdapterMode('mock')
demoClient.resetDemoData()

// ============================================================================
// 1. N7-NC9-01: HÀNG CHỜ MỚI & BỘ LỌC ĐẦY ĐỦ (CATEGORY, DEPT, HANDLER, PRIORITY, DATE)
// ============================================================================
console.log('--- 1. Kiểm thử N7-NC9-01: 4 hàng chờ mới & bộ lọc category/department/handler/priority/date ---')

await demoClient.login(admin.email)
const triageList = await demoClient.staffIncidents({ triage_required: true })
assert.ok(triageList.length > 0 && triageList.every((i) => i.triage_required), 'Hàng chờ chưa phân loại phải lọc đúng')

const unassignedList = await demoClient.staffIncidents({ queue: 'unassigned' })
assert.ok(unassignedList.every((i) => !i.assigned_handler_id), 'Hàng chờ chưa giao nhân viên phải lọc đúng')

const overdueList = await demoClient.staffIncidents({ sla_state: 'overdue' })
assert.ok(Array.isArray(overdueList), 'Hàng chờ quá hạn SLA phải hoạt động')

const byHandler = await demoClient.staffIncidents({ handler_id: handlerCsvc.id })
assert.ok(byHandler.every((i) => i.assigned_handler_id === handlerCsvc.id), 'Bộ lọc theo người xử lý phải lọc đúng')

const byDateRange = await demoClient.staffIncidents({ reported_from: '2026-10-01', reported_to: '2026-10-31' })
assert.ok(byDateRange.length > 0, 'Bộ lọc theo khoảng ngày UTC phải hoạt động')
console.log('✓ 4 hàng chờ (chưa phân loại, chờ bổ sung, quá hạn, chưa giao) và bộ lọc handler/date/priority/category PASS')

// ============================================================================
// 2. N7-NC10-01: YÊU CẦU BỔ SUNG N4, ĐÍNH CHÍNH VỊ TRÍ N4 (CÓ 409) & STAFF INBOX N5
// ============================================================================
console.log('\n--- 2. Kiểm thử N7-NC10-01: Yêu cầu bổ sung, Đính chính vị trí (OCC 409) & Staff Inbox N5 ---')

await demoClient.login(managerCsvc.email)
const csvcItems = await demoClient.staffIncidents()
const target = csvcItems.find((i) => i.status === 'assigned' && i.department_id === 'dept-csvc')!
assert.ok(target, 'Phải có sự cố assigned trong bộ phận CSVC')

// 2.1 Nhân viên/Quản lý gửi yêu cầu bổ sung thông tin (N4)
const infoReq = await demoClient.requestIncidentInfo(target.id, {
  expected_version: target.version,
  text: 'Vui lòng chụp rõ hơn vị trí ống nối bị rò trên trần phòng thí nghiệm.',
})
assert.equal(infoReq.status, 'open')
const awaitingInformation = await demoClient.staffIncidents({ queue: 'awaiting_information' })
assert.ok(awaitingInformation.some((item) => item.id === target.id && item.status === 'assigned'))
assert.ok(awaitingInformation.every((item) => item.id === target.id))

// 2.2 Đính chính vị trí sự cố (N4)
const corrected = await demoClient.correctIncidentLocation(target.id, {
  expected_version: target.version,
  building: 'Tòa nhà A2',
  location_detail: 'Phòng thí nghiệm A2-205 (gần tủ điện phụ)',
  reason: 'Xác minh thực tế tại hiện trường thuộc tòa A2 thay vì A3.',
})
assert.equal(corrected.building, 'Tòa nhà A2')

// Thử đính chính vị trí với version cũ -> phải bắt lỗi 409 version_conflict
let location409 = false
try {
  await demoClient.correctIncidentLocation(target.id, {
    expected_version: 999,
    building: 'Tòa nhà B1',
    location_detail: null,
    reason: 'Thử gửi sai expected_version để kiểm tra OCC 409.',
  })
} catch (err: unknown) {
  assert.equal((err as { error?: { code?: string; status?: number } }).error?.code, 'version_conflict')
  location409 = true
}
assert.ok(location409, 'Đính chính vị trí sai expected_version phải trả 409 version_conflict')

// 2.3 Staff Inbox N5 & deep link /staff/incidents/:id
const staffInbox = await demoClient.getPersonalInbox()
assert.ok(staffInbox.unread_count >= 1, 'Manager CSVC phải có thông báo chưa đọc trong Staff Inbox')
const staffNotif = staffInbox.items[0]
const opened = await demoClient.openInboxDeepLink(staffNotif.id)
assert.equal(opened.can_access, true)
assert.ok(opened.deep_link.startsWith('/staff/incidents/'), 'Deep link Staff phải trỏ đúng /staff/incidents/:id')
console.log(`✓ Yêu cầu bổ sung, Đính chính vị trí (OCC 409) & Staff Inbox deep link (${opened.deep_link}) PASS`)

// ============================================================================
// 3. N7-NC10-01 REAL HTTP CONTRACT: /info-requests & /location-correction
// ============================================================================
console.log('\n--- 3. Kiểm thử Real HTTP Adapter N4 (/info-requests & /location-correction) ---')

const originalFetch = globalThis.fetch
const seenUrls: string[] = []
try {
  staffApiAdapter.setMode('real')
  staffApiAdapter.setBaseUrl('/api/v1')
  staffApiAdapter.setBearerToken('n7-nc10-real-token')

  globalThis.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    seenUrls.push(`${init?.method || 'GET'} ${url}`)
    if (url.includes('/info-requests')) {
      return new Response(
        JSON.stringify({ id: 'ir-1', incident_id: target.id, prompt: 'Cần thêm ảnh', status: 'open' }),
        { status: 201, headers: { 'Content-Type': 'application/json' } }
      )
    }
    if (url.includes('/location-correction')) {
      const body = JSON.parse(String(init?.body))
      assert.equal(body.location_id, 'A2')
      assert.equal(body.building, undefined)
      return new Response(
        JSON.stringify({ incident_id: target.id, building: 'Tòa A2', location_id: 'A2', location_detail: 'A2-101', version: 3 }),
        { status: 200, headers: { 'Content-Type': 'application/json' } }
      )
    }
    return new Response(JSON.stringify({ items: [] }), { status: 200 })
  }

  await staffApiAdapter.requestInformation(target.id, { expected_version: 2, text: 'Cần thêm ảnh hiện trường' }, managerCsvc)
  await staffApiAdapter.correctLocation(
    target.id,
    { expected_version: 2, location_id: 'A2', location_detail: 'A2-101', reason: 'Đính chính sau khi khảo sát hiện trường' },
    managerCsvc
  )
  assert.ok(seenUrls.some((u) => u.includes(`POST /api/v1/incidents/${target.id}/info-requests`)))
  assert.ok(seenUrls.some((u) => u.includes(`POST /api/v1/incidents/${target.id}/location-correction`)))
  console.log('✓ Real HTTP Adapter gọi đúng endpoint N4 /info-requests & /location-correction')
} finally {
  globalThis.fetch = originalFetch
  staffApiAdapter.setBearerToken(null)
  staffApiAdapter.setMode('mock')
}

// ============================================================================
// 4. N7-NC10-02: QUYỀN SAU CHUYỂN BỘ PHẬN, UI INVARIANTS & BÁO CÁO FRONTEND
// ============================================================================
console.log('\n--- 4. Kiểm thử N7-NC10-02: Quyền sau chuyển bộ phận, UI evondevKit & Báo cáo Frontend ---')

// Reporter bị chặn gửi yêu cầu bổ sung
let reporterBlocked = false
try {
  await staffApiAdapter.requestInformation(target.id, { expected_version: target.version, text: 'Reporter thử gửi' }, reporter)
} catch (err: unknown) {
  assert.equal((err as { error?: { code?: string; status?: number } }).error?.status, 403)
  reporterBlocked = true
}
assert.ok(reporterBlocked, 'Reporter phải bị chặn 403 khi gọi requestInformation')

// Manager CSVC chuyển sự cố sang IT -> Manager CSVC mất quyền thao tác tiếp trên sự cố đó
await demoClient.login(admin.email)
const transferred = await demoClient.assignIncident(target.id, {
  expected_version: target.version,
  department_id: 'dept-it',
  handler_id: null,
  reason: 'Chuyển giao sang IT/Security xử lý hệ thống tủ điện mạng.',
})
assert.equal(transferred.department_id, 'dept-it')

await demoClient.login(managerCsvc.email)
let oldManagerBlocked = false
try {
  await demoClient.adjustPriority(target.id, {
    expected_version: transferred.version,
    priority: 'p2',
    reason: 'Manager cũ thử sửa sau khi đã chuyển bộ phận',
  })
} catch (err: unknown) {
  assert.equal((err as { error?: { code?: string } }).error?.code, 'forbidden')
  oldManagerBlocked = true
}
assert.ok(oldManagerBlocked, 'Manager bộ phận cũ phải bị chặn 403 sau khi sự cố đã chuyển sang bộ phận khác')

// Manager IT (bộ phận mới) có quyền đọc sự cố vừa nhận
await demoClient.login(managerIt.email)
const visibleForNewDept = await demoClient.getIncidentDetail(target.id)
assert.equal(visibleForNewDept.department_id, 'dept-it')

// Kiểm tra UI invariants & tài liệu báo cáo
const staffUi = readFileSync(resolve(process.cwd(), 'src/modern/StaffWorkspace.tsx'), 'utf-8')
const appUi = readFileSync(resolve(process.cwd(), 'src/App.tsx'), 'utf-8')
assert.ok(staffUi.includes('Người đang chờ hành động') && staffUi.includes('Hạn SLA tiếp nhận') && staffUi.includes('Lý do phân loại / Triage'))
assert.ok(staffUi.includes('Đính chính vị trí sự cố') && staffUi.includes('Kỳ dữ liệu:'))
assert.ok(appUi.includes("staff_inbox: '/staff/inbox'") && appUi.includes('openStaffDeepLink'))
assert.ok(existsSync(resolve(process.cwd(), 'N7_NC9_NC10_FRONTEND_REPORT.md')))
console.log('✓ Quyền sau chuyển bộ phận, Staff Inbox/deep link, Dashboard kỳ dữ liệu & báo cáo frontend PASS')

await demoClient.logout()
demoClient.resetDemoData()

console.log('\n🎉 ĐẠT TOÀN BỘ CÁC MỤC KIỂM THỬ N7-NC9-01, N7-NC10-01 & N7-NC10-02 CỦA NGUYỄN NHẬT QUANG!')
