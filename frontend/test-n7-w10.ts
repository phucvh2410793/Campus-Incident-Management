/**
 * Test Suite Task N7-W10: E2E staff/manager từ hàng đợi đến đóng/mở lại, gồm lỗi quyền/automation
 * Người thực hiện: Nguyễn Nhật Quang (Giao diện nhân viên & quản lý - Tuần 10)
 * Tiêu chí hoàn thành: T16 phần staff xanh; UI/DB/timeline cùng trạng thái.
 */

import assert from 'node:assert/strict'
import { staffApiAdapter } from './src/api/staff-api-adapter.ts'
import { demoClient } from './src/api/demo-client.ts'
import { MOCK_USERS } from './src/mocks/mock-users.ts'

console.log('--- BẮT ĐẦU KIỂM THỬ TASK N7-W10: E2E STAFF/MANAGER, T16, QUYỀN & AUTOMATION (NGUYỄN NHẬT QUANG) ---\n')

const reporter = MOCK_USERS['user-reporter']
const admin = MOCK_USERS['user-admin']
const managerTriage = MOCK_USERS['user-manager-triage']
const managerCsvc = MOCK_USERS['user-manager-csvc']
const managerIt = MOCK_USERS['user-manager-it']
const handlerCsvc = MOCK_USERS['user-handler-csvc']
const handlerDien = MOCK_USERS['user-handler-dien']

staffApiAdapter.setMode('mock')
staffApiAdapter.resetData()

// ============================================================================
// 1. LUỒNG E2E STAFF/MANAGER: HÀNG ĐỢI -> TRIAGE -> ASSIGN -> ACK -> COMMENT -> RESOLVE -> CLOSE -> REOPEN
// ============================================================================
console.log('--- 1. Kiểm thử E2E xuyên suốt: Hàng đợi -> Đóng -> Mở lại & Đồng bộ UI/DB/Timeline ---')

const queuePage1 = await staffApiAdapter.getStaffQueue(admin, { limit: 5 })
assert.ok(queuePage1.items.length > 0, 'Hàng đợi staff phải trả về dữ liệu')
const triageQueue = await staffApiAdapter.getStaffQueue(managerTriage, { triage_required: true, limit: 20 })
const candidate = triageQueue.items.find((item) => item.department_id === 'dept-triage' && item.triage_required)
assert.ok(candidate, 'Phải tìm thấy sự cố chờ phân loại thủ công trong hàng đợi triage')

const incidentId = candidate.id
let expectedVersion = candidate.version

// 1.1 Triage: dept-triage -> dept-csvc, priority p1
const triaged = await staffApiAdapter.triageIncident(
  incidentId,
  {
    department_id: 'dept-csvc',
    priority: 'p1',
    reason: 'W10 E2E: Xác minh hiện trường có nguy cơ chập điện gần khu vực nước đọng.',
    expected_version: expectedVersion,
  },
  managerTriage
)
assert.equal(triaged.department_id, 'dept-csvc')
assert.equal(triaged.priority, 'p1')
assert.equal(triaged.triage_required, false)
assert.equal(triaged.version, expectedVersion + 1)
expectedVersion = triaged.version

// 1.2 Assign: managerCsvc giao cho handlerCsvc
const assigned = await staffApiAdapter.assignIncident(
  incidentId,
  {
    department_id: 'dept-csvc',
    handler_id: handlerCsvc.id,
    reason: 'W10 E2E: Phân công trực tiếp cho KTV Cơ sở vật chất xử lý khẩn.',
    expected_version: expectedVersion,
  },
  managerCsvc
)
assert.equal(assigned.status, 'assigned')
assert.equal(assigned.assigned_handler_id, handlerCsvc.id)
assert.equal(assigned.version, expectedVersion + 1)
expectedVersion = assigned.version

// 1.3 Acknowledge: handlerCsvc tiếp nhận (dừng SLA)
const acked = await staffApiAdapter.acknowledgeIncident(incidentId, expectedVersion, handlerCsvc)
assert.equal(acked.status, 'in_progress')
assert.ok(acked.acknowledged_at, 'acknowledged_at phải được ghi nhận')
assert.equal(acked.version, expectedVersion + 1)
expectedVersion = acked.version

// 1.4 Trao đổi: 1 comment public + 1 ghi chú nội bộ (internal)
await staffApiAdapter.addComment(
  incidentId,
  { body: 'Đã cô lập khu vực và bắt đầu sửa chữa đường ống.', visibility: 'public', expected_version: expectedVersion },
  handlerCsvc
)
await staffApiAdapter.addComment(
  incidentId,
  { body: '[Nội bộ] Cần thay thế van khóa DN40 trong kho B2.', visibility: 'internal', expected_version: expectedVersion },
  handlerCsvc
)
const staffComments = await staffApiAdapter.getComments(incidentId, managerCsvc)
assert.ok(staffComments.some((c) => c.visibility === 'internal'), 'Staff phải thấy ghi chú nội bộ')
assert.ok(staffComments.some((c) => c.visibility === 'public'), 'Staff phải thấy trao đổi công khai')

// 1.5 Resolve: handlerCsvc hoàn tất kèm resolution
const resolved = await staffApiAdapter.resolveIncident(
  incidentId,
  {
    expected_version: expectedVersion,
    resolution: 'Đã thay van khóa DN40, lau khô sàn và kiểm tra an toàn điện đạt chuẩn.',
  },
  handlerCsvc
)
assert.equal(resolved.status, 'resolved')
assert.ok(resolved.resolved_at)
assert.equal(resolved.version, expectedVersion + 1)
expectedVersion = resolved.version

// 1.6 Close: managerCsvc nghiệm thu và đóng
const closed = await staffApiAdapter.closeIncident(
  incidentId,
  {
    expected_version: expectedVersion,
    reason: 'W10 E2E: Đã kiểm tra hiện trường và nghiệm thu hoàn tất.',
  },
  managerCsvc
)
assert.equal(closed.status, 'closed')
assert.ok(closed.closed_at)
assert.equal(closed.version, expectedVersion + 1)
expectedVersion = closed.version

// 1.7 Reopen: managerCsvc mở lại kèm lý do bắt buộc
const reopened = await staffApiAdapter.reopenIncident(
  incidentId,
  {
    expected_version: expectedVersion,
    reason: 'W10 E2E: Phát hiện rò rỉ nhẹ trở lại sau khi chạy thử áp lực nước.',
  },
  managerCsvc
)
assert.equal(reopened.status, 'in_progress')
assert.equal(reopened.version, expectedVersion + 1)
expectedVersion = reopened.version

// 1.8 Kiểm tra tính nhất quán UI / DB / Timeline cùng trạng thái
const latestDetail = await staffApiAdapter.getIncidentDetail(incidentId, managerCsvc)
const latestQueue = await staffApiAdapter.getAllStaffIncidents(managerCsvc)
const queueMatch = latestQueue.find((i) => i.id === incidentId)
const timeline = await staffApiAdapter.getHistory(incidentId, managerCsvc)

assert.equal(latestDetail.status, 'in_progress', 'Detail status phải khớp in_progress')
assert.equal(queueMatch?.status, latestDetail.status, 'Queue status phải đồng bộ với Detail/DB')
assert.equal(queueMatch?.version, latestDetail.version, 'Queue version phải đồng bộ với Detail/DB')
assert.ok(timeline.length >= 6, 'Timeline phải ghi nhận đủ chuỗi sự kiện từ triage đến reopen')
const latestTimeline = timeline[timeline.length - 1]
const timelineToStatus = (latestTimeline.details?.to_status as string | undefined) || ''
assert.ok(
  timelineToStatus === latestDetail.status || latestTimeline.action.includes('reopen') || latestTimeline.action.includes('status'),
  `Sự kiện timeline mới nhất (${latestTimeline.action}) phải phản ánh trạng thái hiện tại (${latestDetail.status})`
)
console.log(`✓ E2E Triage → Assign → Ack → Comment → Resolve → Close → Reopen thành công (v${latestDetail.version}, ${timeline.length} sự kiện timeline)`)
console.log('✓ Đồng bộ UI Queue / Detail DB / Timeline: 100% cùng trạng thái & phiên bản')

// ============================================================================
// 2. CA NGHIỆM THU T16: HAI STAFF CÙNG CHUYỂN TRẠNG THÁI (OCC 409 CONFLICT)
// ============================================================================
console.log('\n--- 2. Kiểm thử Ca T16: Hai staff cùng chuyển trạng thái đồng thời ---')

const sharedSnapshot = await staffApiAdapter.getIncidentDetail(incidentId, admin)
const staleVersion = sharedSnapshot.version

// Staff A (handlerCsvc) và Staff B (managerCsvc) cùng đọc cùng 1 version
const staffAResult = await staffApiAdapter.resolveIncident(
  incidentId,
  {
    expected_version: staleVersion,
    resolution: 'T16 Staff A thắng cuộc: Đã siết chặt khớp nối và kiểm tra khô ráo.',
  },
  handlerCsvc
)
assert.equal(staffAResult.status, 'resolved')
assert.equal(staffAResult.version, staleVersion + 1)

// Staff B gửi thao tác với version cũ -> phải bị chặn 409 version_conflict
let t16ConflictCaught = false
try {
  await staffApiAdapter.resolveIncident(
    incidentId,
    {
      expected_version: staleVersion,
      resolution: 'T16 Staff B gửi chậm hơn với version cũ.',
    },
    managerCsvc
  )
} catch (err: unknown) {
  const errObj = err as { error?: { code?: string; message?: string } }
  assert.equal(errObj.error?.code, 'version_conflict', 'Thao tác thua phải nhận mã lỗi version_conflict (409)')
  t16ConflictCaught = true
}
assert.ok(t16ConflictCaught, 'T16 bắt buộc phải phát hiện xung đột 409 khi 2 staff cập nhật đồng thời')

// Staff B tải lại bản mới nhất -> xác nhận UI/DB/Timeline nhất quán với kết quả Staff A
const reloadedForStaffB = await staffApiAdapter.getIncidentDetail(incidentId, managerCsvc)
assert.equal(reloadedForStaffB.status, 'resolved')
assert.equal(reloadedForStaffB.version, staleVersion + 1)
console.log(`✓ [T16 PASS] Staff A thắng (v${staffAResult.version}), Staff B nhận 409 version_conflict rõ ràng và tải lại đúng trạng thái`)

// ============================================================================
// 3. LỖI PHÂN QUYỀN (T07 / T08 / T09): REPORTER / HANDLER / CROSS-DEPT MANAGER
// ============================================================================
console.log('\n--- 3. Kiểm thử Ma trận Lỗi Quyền (403 Forbidden) ---')

// 3.1 Reporter không được xem hàng đợi staff
let reporterQueueBlocked = false
try {
  await staffApiAdapter.getStaffQueue(reporter)
} catch (err: unknown) {
  const errObj = err as { error?: { code?: string } }
  assert.equal(errObj.error?.code, 'forbidden')
  reporterQueueBlocked = true
}
assert.ok(reporterQueueBlocked, 'Reporter phải bị chặn 403 khi vào hàng đợi staff')

// 3.2 Handler không được phép đóng (close) sự cố (T09)
let handlerCloseBlocked = false
try {
  await staffApiAdapter.closeIncident(
    incidentId,
    { expected_version: reloadedForStaffB.version, reason: 'Handler thử đóng trái phép' },
    handlerCsvc
  )
} catch (err: unknown) {
  const errObj = err as { error?: { code?: string } }
  assert.equal(errObj.error?.code, 'forbidden')
  handlerCloseBlocked = true
}
assert.ok(handlerCloseBlocked, 'Handler phải bị chặn 403 khi tự đóng sự cố')

// 3.3 Manager bộ phận khác (IT) không được phép đóng/chỉnh sửa sự cố của CSVC (T08)
let crossDeptBlocked = false
try {
  await staffApiAdapter.closeIncident(
    incidentId,
    { expected_version: reloadedForStaffB.version, reason: 'Manager IT thử đóng sự cố của CSVC' },
    managerIt
  )
} catch (err: unknown) {
  const errObj = err as { error?: { code?: string } }
  assert.equal(errObj.error?.code, 'forbidden')
  crossDeptBlocked = true
}
assert.ok(crossDeptBlocked, 'Manager khác bộ phận phải bị chặn 403')

// 3.4 Handler khác bộ phận không được xem chi tiết sự cố ngoài phạm vi (403 hoặc 404 scope isolation)
let crossHandlerBlocked = false
try {
  await staffApiAdapter.getIncidentDetail(incidentId, handlerDien)
} catch (err: unknown) {
  const errObj = err as { error?: { code?: string } }
  assert.ok(
    errObj.error?.code === 'forbidden' || errObj.error?.code === 'not_found',
    `Handler khác bộ phận phải bị chặn 403/404, thực tế nhận: ${errObj.error?.code}`
  )
  crossHandlerBlocked = true
}
assert.ok(crossHandlerBlocked, 'Handler khác bộ phận phải bị chặn khi đọc chi tiết')
console.log('✓ Ma trận lỗi quyền 403 (Reporter, Handler close, Cross-dept Manager, Cross-dept Handler) hoạt động chuẩn xác')

// ============================================================================
// 4. LỖI AUTOMATION OUTBOX & KHÔI PHỤC THỦ CÔNG (T14 / T15)
// ============================================================================
console.log('\n--- 4. Kiểm thử Lỗi Automation Outbox & Can thiệp Thử lại (Retry) ---')

// 4.1 Reporter bị chặn xem outbox
let reporterOutboxBlocked = false
try {
  await staffApiAdapter.getOutboxEvents(reporter)
} catch (err: unknown) {
  const errObj = err as { error?: { code?: string } }
  assert.equal(errObj.error?.code, 'forbidden')
  reporterOutboxBlocked = true
}
assert.ok(reporterOutboxBlocked, 'Reporter phải bị chặn 403 khi xem automation outbox')

// 4.2 Admin lấy danh sách sự kiện Outbox và tìm thấy sự kiện lỗi (dead-letter)
const outboxEvents = await staffApiAdapter.getOutboxEvents(admin)
const failedEvent = outboxEvents.find((ev) => ev.status === 'failed')
assert.ok(failedEvent, 'Phải có sự kiện Outbox lỗi để kiểm thử kịch bản T15')

// 4.3 Handler bị chặn không được retry sự kiện lỗi
let handlerRetryBlocked = false
try {
  await staffApiAdapter.retryOutboxEvent(failedEvent.id, 'Handler thử retry trái phép', handlerCsvc)
} catch (err: unknown) {
  const errObj = err as { error?: { code?: string } }
  assert.equal(errObj.error?.code, 'forbidden')
  handlerRetryBlocked = true
}
assert.ok(handlerRetryBlocked, 'Handler không được phép retry sự kiện automation')

// 4.4 Lý do quá ngắn bị chặn validation_error
let shortReasonBlocked = false
try {
  await staffApiAdapter.retryOutboxEvent(failedEvent.id, 'ok', admin)
} catch (err: unknown) {
  const errObj = err as { error?: { code?: string } }
  assert.equal(errObj.error?.code, 'validation_error')
  shortReasonBlocked = true
}
assert.ok(shortReasonBlocked, 'Retry sự kiện automation phải bắt buộc lý do >= 5 ký tự')

// 4.5 Admin can thiệp retry thành công -> chuyển về pending, reset attempt_count
await demoClient.login(admin.email)
const retried = await demoClient.retryOutboxEvent(
  failedEvent.id,
  'W10 E2E: Đã khôi phục dịch vụ n8n webhook, đẩy lại sự kiện thông báo.'
)
assert.equal(retried.status, 'pending', 'Sau retry, sự kiện phải quay về trạng thái pending')
assert.equal(retried.attempt_count, 0, 'Số lần thử phải được đặt lại về 0')
console.log(`✓ Automation Outbox #${failedEvent.id}: Đã chặn quyền/validation sai và khôi phục retry thành công (failed → pending)`)

await demoClient.logout()
staffApiAdapter.resetData()

console.log('\n🎉 ĐẠT TOÀN BỘ CÁC MỤC KIỂM THỬ TASK N7-W10 CỦA NGUYỄN NHẬT QUANG!')
console.log('✅ Tiêu chí hoàn thành cốt lõi: E2E staff/manager xanh, T16 phần staff xanh, lỗi quyền/automation chuẩn xác, UI/DB/timeline cùng trạng thái.')
