/**
 * Test Suite Task N6-W10: Chạy E2E reporter tạo/xem/bổ sung/upload/lỗi phiên và file
 * Người thực hiện: Đỗ Tuấn Kiệt (Giao diện người báo - Tuần 10)
 * Tiêu chí hoàn thành: T16 phần reporter xanh; UI và DB cùng trạng thái.
 */

import assert from 'node:assert/strict'
import { reporterApiAdapter } from './src/api/reporter-api-adapter.ts'
import { demoClient } from './src/api/demo-client.ts'
import { MOCK_USERS } from './src/mocks/mock-users.ts'

console.log('--- BẮT ĐẦU KIỂM THỬ TASK N6-W10: E2E REPORTER, T16, LỖI PHIÊN & LỖI FILE (ĐỖ TUẤN KIỆT) ---\n')

const reporter = MOCK_USERS['user-reporter']
const otherReporterId = 'user-other-reporter-scope-test'

demoClient.setAdapterMode('mock')
demoClient.setReporterAdapterMode('mock')
reporterApiAdapter.reset()

// ============================================================================
// 1. E2E REPORTER: TẠO -> XEM DANH SÁCH/CHI TIẾT -> UPLOAD -> BỔ SUNG -> TIMELINE
// ============================================================================
console.log('--- 1. Kiểm thử E2E xuyên suốt: Tạo → Upload → Xem → Bổ sung → Đồng bộ UI/DB ---')

await demoClient.login(reporter.email)
const idempKey = 'a1000000-0000-4000-8000-000000000010'

const createPayload = {
  category: 'water_leak' as const,
  title: 'W10 E2E: Rò rỉ nước khu vực cầu thang tầng 2 tòa A',
  description: 'Nước rỉ từ ống thoát nước mưa xuống bậc thang gây trơn trượt nguy hiểm.',
  building: 'Tòa nhà A',
  location_detail: 'Cầu thang bộ tầng 2',
  observed_at: new Date(Date.now() - 1800000).toISOString(),
  answers: {
    leak_amount: 'large',
    near_electricity: 'no',
    slip_risk: true,
  },
}

// 1.1 Tạo sự cố (HTTP 201) + kiểm tra chống gửi lặp Idempotency (HTTP 200)
const created = await demoClient.createIncident(createPayload, idempKey)
assert.equal(created.status, 201, 'Lần tạo đầu tiên phải trả về 201')
assert.equal(created.data.version, 1)

const replayed = await demoClient.createIncident(createPayload, idempKey)
assert.equal(replayed.status, 200, 'Gửi lặp cùng Idempotency-Key & payload phải trả 200 idempotent replay')
assert.equal(replayed.data.id, created.data.id, 'Phải trả về cùng ID sự cố, không tạo trùng')

const incidentId = created.data.id

// 1.2 Upload tệp bằng chứng PNG hợp lệ (v1 -> v2)
const uploaded = await demoClient.uploadAttachment(
  incidentId,
  {
    filename: 'w10-cau-thang-ro-nuoc.png',
    mimeType: 'image/png',
    sizeBytes: 120400,
    signature: [137, 80, 78, 71, 13, 10, 26, 10],
  },
  created.data.version
)
assert.equal(uploaded.incident_version, 2, 'Sau khi upload tệp, version phải tăng lên v2')

// 1.3 Bổ sung thông tin (v2 -> v3)
const supplement = await demoClient.supplementIncident(incidentId, {
  expected_version: 2,
  text: 'Bổ sung W10: Nước đã lan sang hành lang phòng A201, cần xử lý sớm.',
})
assert.equal(supplement.incident_version, 3, 'Sau khi bổ sung thông tin, version phải tăng lên v3')

// 1.4 Xác minh UI (Danh sách + Chi tiết + Attachments + Timeline công khai) cùng trạng thái với DB
const myList = await demoClient.getMyIncidents({ limit: 100 })
const listEntry = myList.items.find((item) => item.id === incidentId)
const detail = await demoClient.getReporterIncidentDetail(incidentId)
const attachments = await demoClient.getReporterAttachments(incidentId)
const publicTimeline = await demoClient.getPublicHistory(incidentId)

assert.ok(listEntry, 'Sự cố mới tạo phải xuất hiện trong danh sách của người báo')
assert.equal(listEntry.status, detail.status, 'Trạng thái trên danh sách UI và chi tiết DB phải khớp 100%')
assert.equal(listEntry.version, detail.version, 'Version trên danh sách UI và chi tiết DB phải khớp 100% (v3)')
assert.equal(detail.version, 3)
assert.equal(attachments.length, 1, 'Phải lưu đúng 1 tệp đính kèm')
assert.ok(publicTimeline.every((ev) => ev.visibility === 'public'), 'Timeline người báo chỉ được chứa sự kiện public')
console.log(`✓ E2E Tạo (idempotent) → Upload → Bổ sung → Xem tiến độ thành công (#${incidentId.slice(0, 8)}, v${detail.version})`)
console.log('✓ UI Danh sách / DB Chi tiết / Timeline công khai: 100% cùng trạng thái & phiên bản')

// ============================================================================
// 2. CA NGHIỆM THU T16 PHẦN REPORTER: XUNG ĐỘT PHIÊN BẢN ĐỒNG THỜI (409)
// ============================================================================
console.log('\n--- 2. Kiểm thử Ca T16 phần Reporter: Hai tab cùng bổ sung trên cùng version ---')

const sharedVersion = detail.version // v3
// Tab 1 gửi bổ sung trước -> thắng cuộc (v3 -> v4)
const tab1Supplement = await demoClient.supplementIncident(incidentId, {
  expected_version: sharedVersion,
  text: 'T16 Tab 1: Bảo vệ đã mang cây lau sàn tới hỗ trợ tạm thời.',
})
assert.equal(tab1Supplement.incident_version, sharedVersion + 1)

// Tab 2 vẫn giữ version cũ (v3) và gửi bổ sung -> phải bị chặn 409 version_conflict
let t16ReporterConflict = false
try {
  await demoClient.supplementIncident(incidentId, {
    expected_version: sharedVersion,
    text: 'T16 Tab 2: Gửi chậm hơn với version cũ.',
  })
} catch (err: unknown) {
  const errObj = err as { error?: { code?: string; message?: string } }
  assert.equal(errObj.error?.code, 'version_conflict', 'Tab thua phải nhận mã lỗi 409 version_conflict')
  t16ReporterConflict = true
}
assert.ok(t16ReporterConflict, 'T16 phần reporter bắt buộc phát hiện xung đột 409')

// Tab 2 tải lại bản mới nhất -> UI & DB đồng bộ ở v4
const reloadedDetail = await demoClient.getReporterIncidentDetail(incidentId)
assert.equal(reloadedDetail.version, sharedVersion + 1, 'Sau khi tải lại, UI phải cập nhật đúng version v4 của DB')
console.log(`✓ [T16 REPORTER PASS] Tab 1 thắng (v${tab1Supplement.incident_version}), Tab 2 nhận 409 version_conflict rõ ràng và tải lại khớp DB`)

// ============================================================================
// 3. KIỂM THỬ LỖI FILE (T17): SAI MIME, QUÁ 10MB, SAI CHỮ KÝ MAGIC BYTES
// ============================================================================
console.log('\n--- 3. Kiểm thử Lỗi File (T17: Sai loại, quá dung lượng, giả mạo chữ ký) ---')

// 3.1 Sai loại file (.exe / text/html)
let badMimeBlocked = false
try {
  await demoClient.uploadAttachment(
    incidentId,
    {
      filename: 'payload.html',
      mimeType: 'text/html',
      sizeBytes: 1024,
      signature: [60, 115, 99, 114],
    },
    reloadedDetail.version
  )
} catch (err: unknown) {
  const errObj = err as { error?: { code?: string } }
  assert.equal(errObj.error?.code, 'unsupported_media_type')
  badMimeBlocked = true
}
assert.ok(badMimeBlocked, 'File sai MIME (text/html) phải bị chặn unsupported_media_type')

// 3.2 File quá dung lượng 10MB
let oversizedBlocked = false
try {
  await demoClient.uploadAttachment(
    incidentId,
    {
      filename: 'anh-qua-lon.png',
      mimeType: 'image/png',
      sizeBytes: 12 * 1024 * 1024,
      signature: [137, 80, 78, 71, 13, 10, 26, 10],
    },
    reloadedDetail.version
  )
} catch (err: unknown) {
  const errObj = err as { error?: { code?: string } }
  assert.equal(errObj.error?.code, 'file_too_large')
  oversizedBlocked = true
}
assert.ok(oversizedBlocked, 'File quá 10MB phải bị chặn file_too_large')

// 3.3 File giả mạo đuôi .png nhưng sai chữ ký bytes (magic bytes mismatch)
let fakeSignatureBlocked = false
try {
  await demoClient.uploadAttachment(
    incidentId,
    {
      filename: 'gia-mao.png',
      mimeType: 'image/png',
      sizeBytes: 4096,
      signature: [0, 0, 0, 0, 0, 0, 0, 0],
    },
    reloadedDetail.version
  )
} catch (err: unknown) {
  const errObj = err as { error?: { code?: string } }
  assert.equal(errObj.error?.code, 'unsupported_media_type')
  fakeSignatureBlocked = true
}
assert.ok(fakeSignatureBlocked, 'File giả mạo chữ ký magic bytes phải bị chặn')
console.log('✓ Lỗi file T17 (sai MIME, quá 10MB, giả mạo magic bytes) đều bị chặn chuẩn xác')

// ============================================================================
// 4. KIỂM THỬ LỖI PHIÊN (401) & CÔ LẬP PHẠM VI (T07 - 404/403)
// ============================================================================
console.log('\n--- 4. Kiểm thử Lỗi Phiên (401) & Cô lập dữ liệu chéo Reporter (T07) ---')

// 4.1 Reporter khác đổi ID để xem báo cáo của người khác -> bị chặn 404 not_found
let crossReporterBlocked = false
try {
  await reporterApiAdapter.getIncidentDetail(incidentId, otherReporterId)
} catch (err: unknown) {
  const errObj = err as { error?: { code?: string } }
  assert.ok(errObj.error?.code === 'not_found' || errObj.error?.code === 'forbidden')
  crossReporterBlocked = true
}
assert.ok(crossReporterBlocked, 'Reporter khác phải bị chặn khi truy cập báo cáo không thuộc sở hữu')

// 4.2 Hết phiên đăng nhập -> demoClient từ chối thao tác
await demoClient.logout()
let sessionExpiredBlocked = false
try {
  await demoClient.getReporterIncidentDetail(incidentId)
} catch (err: unknown) {
  const message = (err as Error).message || ''
  assert.ok(message.includes('đăng nhập'), 'Khi hết phiên phải yêu cầu đăng nhập lại')
  sessionExpiredBlocked = true
}
assert.ok(sessionExpiredBlocked, 'Phải chặn thao tác khi phiên đăng nhập đã hết hạn')
console.log('✓ Cô lập dữ liệu chéo reporter (T07) và kiểm soát lỗi phiên đăng nhập hoạt động chuẩn xác')

reporterApiAdapter.reset()

console.log('\n🎉 ĐẠT TOÀN BỘ CÁC MỤC KIỂM THỬ TASK N6-W10 CỦA ĐỖ TUẤN KIỆT!')
console.log('✅ Tiêu chí hoàn thành cốt lõi: E2E reporter tạo/xem/bổ sung/upload/lỗi phiên & file xanh; T16 phần reporter xanh; UI và DB cùng trạng thái.')
