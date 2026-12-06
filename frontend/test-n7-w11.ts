/**
 * Test Suite Task N7-W11: Chuẩn bị demo staff, dữ liệu reset, câu hỏi kiến trúc và kịch bản dự phòng
 * Người thực hiện: Nguyễn Nhật Quang (Giao diện nhân viên & quản lý - Tuần 11)
 * Tiêu chí hoàn thành: Demo trọn luồng cùng N6, số liệu/rubric khớp bản chạy.
 */

import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { demoClient } from './src/api/demo-client.ts'
import { staffApiAdapter } from './src/api/staff-api-adapter.ts'
import { reporterApiAdapter } from './src/api/reporter-api-adapter.ts'
import { MOCK_USERS } from './src/mocks/mock-users.ts'

console.log('--- BẮT ĐẦU KIỂM THỬ TASK N7-W11: DEMO TRỌN LUỒNG N6+N7, DỮ LIỆU RESET & RUBRIC (NGUYỄN NHẬT QUANG) ---\n')

const reporter = MOCK_USERS['user-reporter']
const managerCsvc = MOCK_USERS['user-manager-csvc']
const handlerCsvc = MOCK_USERS['user-handler-csvc']
const admin = MOCK_USERS['user-admin']

// Thiết lập chế độ demo dự phòng (mock) để kiểm thử kịch bản trọn luồng & reset
staffApiAdapter.setMode('mock')
reporterApiAdapter.setMode('mock')

// ============================================================================
// 1. KIỂM TRA CƠ CHẾ RESET DỮ LIỆU DEMO & SỐ LIỆU BASELINE
// ============================================================================
console.log('--- 1. Kiểm tra Dữ liệu Reset & Số liệu Baseline Rubric ---')

demoClient.resetDemoData()
await demoClient.login(admin.email)
const baselineStaffList = await demoClient.staffIncidents()
const baselineOutbox = await demoClient.getOutboxEvents()

const baselineTotal = baselineStaffList.length
const baselineTriageCount = baselineStaffList.filter((i) => i.triage_required).length
const baselineWorkingCount = baselineStaffList.filter((i) => i.status === 'in_progress').length
const baselineDoneCount = baselineStaffList.filter((i) => ['resolved', 'closed'].includes(i.status)).length
const baselineFailedOutbox = baselineOutbox.filter((e) => e.status === 'failed').length

assert.ok(baselineTotal >= 8, `Baseline demo phải có tối thiểu 8 sự cố mẫu (hiện có ${baselineTotal})`)
assert.ok(baselineTriageCount >= 1, 'Baseline demo phải có sự cố chờ Triage')
assert.ok(baselineFailedOutbox >= 1, 'Baseline demo phải có sự kiện Outbox lỗi để demo kịch bản phục hồi')
console.log(
  `✓ Số liệu Baseline Rubric: Tổng=${baselineTotal}, Chờ Triage=${baselineTriageCount}, Đang xử lý=${baselineWorkingCount}, Hoàn tất=${baselineDoneCount}, Outbox lỗi=${baselineFailedOutbox}`
)

// ============================================================================
// 2. DEMO TRỌN LUỒNG CÙNG N6 (REPORTER TẠO BÁO CÁO -> STAFF XỬ LÝ KHÉP KÍN)
// ============================================================================
console.log('\n--- 2. Kiểm thử Demo Trọn Luồng N6 (Reporter) + N7 (Staff/Manager) ---')

// Bước A (N6 - Reporter): Đăng nhập sinh viên, tạo báo cáo rò nước gần điện + upload bằng chứng
await demoClient.login(reporter.email)
const created = await demoClient.createIncident(
  {
    category: 'water_leak',
    title: 'Demo W11: Rò nước trần phòng lab A305 gần ổ điện',
    description: 'Nước chảy từ đường ống điều hòa xuống sát tủ điện tầng 3, cần xử lý gấp.',
    building: 'Tòa nhà A',
    location_detail: 'Phòng thí nghiệm A305',
    answers: {
      leak_amount: 'large',
      near_electricity: 'yes',
      slip_risk: true,
    },
  },
  '11111111-2222-4333-8444-555555555555'
)
assert.equal(created.status, 201, 'N6 Reporter phải tạo sự cố mới thành công (HTTP 201)')

const pngSignature = [137, 80, 78, 71, 13, 10, 26, 10]
const uploaded = await demoClient.uploadAttachment(
  created.data.id,
  {
    filename: 'demo-hien-truong-a305.png',
    mimeType: 'image/png',
    sizeBytes: 204800,
    signature: pngSignature,
  },
  created.data.version
)
assert.equal(uploaded.original_name, 'demo-hien-truong-a305.png')
console.log(`✓ [Phần N6] Reporter tạo sự cố #${created.data.id.slice(0, 8)} và tải lên tệp "${uploaded.original_name}"`)

// Bước B (N7 - Manager & Handler): Tiếp nhận xử lý sự cố mẫu trong phạm vi CSVC
await demoClient.login(managerCsvc.email)
const csvcQueue = await demoClient.staffIncidents()
const targetForDemo = csvcQueue.find((i) => i.status === 'assigned' && i.department_id === 'dept-csvc')
assert.ok(targetForDemo, 'Manager CSVC phải thấy sự cố assigned trong hàng đợi demo')

// Handler tiếp nhận và giải quyết
await demoClient.login(handlerCsvc.email)
const acked = await demoClient.acknowledgeIncident(targetForDemo.id, targetForDemo.version)
assert.equal(acked.status, 'in_progress')

const resolved = await demoClient.resolveIncident(targetForDemo.id, {
  expected_version: acked.version,
  resolution: 'Demo W11: Đã khóa van tổng và khắc phục hoàn toàn điểm rò nước.',
})
assert.equal(resolved.status, 'resolved')

// Manager nghiệm thu và đóng
await demoClient.login(managerCsvc.email)
const closed = await demoClient.closeIncident(targetForDemo.id, {
  expected_version: resolved.version,
  reason: 'Demo W11: Đã kiểm tra và nghiệm thu đạt yêu cầu.',
})
assert.equal(closed.status, 'closed')
console.log(`✓ [Phần N7] Staff/Manager hoàn tất luồng Ack → Resolve → Close cho #${targetForDemo.id.slice(0, 8)} (v${closed.version})`)

// Kiểm tra số liệu tổng quan đã tăng đúng sau khi đóng thêm 1 sự cố
await demoClient.login(admin.email)
const afterDemoList = await demoClient.staffIncidents()
const afterDoneCount = afterDemoList.filter((i) => ['resolved', 'closed'].includes(i.status)).length
assert.equal(afterDoneCount, baselineDoneCount + 1, 'Số liệu Hoàn tất trên Dashboard phải tăng đúng +1 sau demo')
console.log(`✓ Số liệu Dashboard cập nhật chính xác: Hoàn tất ${baselineDoneCount} → ${afterDoneCount}`)

// ============================================================================
// 3. KIỂM TRA RESET DỮ LIỆU DEMO KHÔI PHỤC NGUYÊN TRẠNG
// ============================================================================
console.log('\n--- 3. Kiểm tra Reset Dữ liệu Demo về Trạng thái Ban đầu ---')

demoClient.resetDemoData()
const afterResetList = await demoClient.staffIncidents()
const afterResetDone = afterResetList.filter((i) => ['resolved', 'closed'].includes(i.status)).length
const afterResetOutbox = await demoClient.getOutboxEvents()

assert.equal(afterResetList.length, baselineTotal, 'Sau reset, tổng số sự cố phải khớp baseline')
assert.equal(afterResetDone, baselineDoneCount, 'Sau reset, số sự cố hoàn tất phải khớp baseline')
assert.equal(
  afterResetOutbox.filter((e) => e.status === 'failed').length,
  baselineFailedOutbox,
  'Sau reset, trạng thái Automation Outbox phải quay về baseline'
)
console.log('✓ Reset dữ liệu demo khôi phục 100% số liệu incidents và outbox về nguyên trạng ban đầu')

// ============================================================================
// 4. KIỂM TRA TÀI LIỆU DEMO, CÂU HỎI KIẾN TRÚC & KỊCH BẢN DỰ PHÒNG
// ============================================================================
console.log('\n--- 4. Kiểm tra Tài liệu Bàn giao Demo & Kịch bản Dự phòng ---')

const handoverPath = resolve(process.cwd(), '../docs/n7-demo-handover.md')
assert.ok(existsSync(handoverPath), 'Phải có tài liệu docs/n7-demo-handover.md')
const handoverDoc = readFileSync(handoverPath, 'utf-8')
assert.ok(handoverDoc.includes('N7-W10') && handoverDoc.includes('N7-W11') && handoverDoc.includes('N7-W12'))
assert.ok(handoverDoc.includes('Reset') || handoverDoc.includes('reset'), 'Tài liệu phải có hướng dẫn reset dữ liệu')
assert.ok(handoverDoc.includes('Câu hỏi kiến trúc'), 'Tài liệu phải có phần Câu hỏi kiến trúc')
assert.ok(handoverDoc.includes('Kịch bản dự phòng'), 'Tài liệu phải có phần Kịch bản dự phòng')
console.log('✓ Tài liệu docs/n7-demo-handover.md đầy đủ kịch bản demo N6+N7, reset, Q&A kiến trúc và dự phòng')

await demoClient.logout()

console.log('\n🎉 ĐẠT TOÀN BỘ CÁC MỤC KIỂM THỬ TASK N7-W11 CỦA NGUYỄN NHẬT QUANG!')
console.log('✅ Tiêu chí hoàn thành cốt lõi: Demo trọn luồng cùng N6, reset dữ liệu sạch, số liệu/rubric khớp bản chạy.')
