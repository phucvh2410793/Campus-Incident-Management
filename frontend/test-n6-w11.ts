/**
 * Test Suite Task N6-W11: Hướng dẫn thao tác reporter & chuẩn bị dữ liệu reset ba tình huống
 * Người thực hiện: Đỗ Tuấn Kiệt (Giao diện người báo - Tuần 11)
 * Tiêu chí hoàn thành: Demo reporter có đường chính/dự phòng và ảnh/sơ đồ minh họa đúng bản chạy.
 */

import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { demoClient } from './src/api/demo-client.ts'
import {
  REPORTER_THREE_DEMO_SCENARIOS,
  resetReporterDemoState,
} from './src/mocks/reporter-demo-scenarios.ts'
import { MOCK_USERS } from './src/mocks/mock-users.ts'

console.log('--- BẮT ĐẦU KIỂM THỬ TASK N6-W11: HƯỚNG DẪN REPORTER & DỮ LIỆU RESET 3 TÌNH HUỐNG (ĐỖ TUẤN KIỆT) ---\n')

const reporter = MOCK_USERS['user-reporter']

demoClient.setAdapterMode('mock')
demoClient.setReporterAdapterMode('mock')
resetReporterDemoState()

// ============================================================================
// 1. KIỂM TRA BASELINE & CHẠY TRỌN 3 TÌNH HUỐNG DEMO MVP
// ============================================================================
console.log('--- 1. Kiểm thử Chạy trọn 3 Tình huống Demo MVP (Rò nước, Nguy hiểm điện, Phishing) ---')

await demoClient.login(reporter.email)
const baseline = await demoClient.getMyIncidents({ limit: 100 })
const baselineCount = baseline.items.length
assert.ok(baselineCount >= 1, 'Dữ liệu mẫu reporter phải có sẵn bản ghi baseline')
assert.equal(REPORTER_THREE_DEMO_SCENARIOS.length, 3, 'Phải chuẩn bị đủ đúng 3 tình huống MVP')

for (const scenario of REPORTER_THREE_DEMO_SCENARIOS) {
  const created = await demoClient.createIncident(scenario.payload, scenario.idempotencyKey)
  assert.equal(created.status, 201, `[${scenario.id}] phải tạo thành công (201)`)
  assert.equal(created.data.category, scenario.payload.category)

  const uploaded = await demoClient.uploadAttachment(
    created.data.id,
    scenario.attachment,
    created.data.version
  )
  assert.equal(uploaded.original_name, scenario.attachment.filename)
  assert.equal(uploaded.incident_version, 2)

  const supplemented = await demoClient.supplementIncident(created.data.id, {
    expected_version: uploaded.incident_version,
    text: scenario.supplementText,
  })
  assert.equal(supplemented.incident_version, 3)

  console.log(
    `✓ [${scenario.label}] Tạo (#${created.data.id.slice(0, 8)}) → Upload (${uploaded.original_name}) → Bổ sung (v3) PASS`
  )
}

const afterThreeScenarios = await demoClient.getMyIncidents({ limit: 100 })
assert.equal(
  afterThreeScenarios.items.length,
  baselineCount + 3,
  'Sau khi chạy 3 tình huống, danh sách reporter phải tăng đúng +3 sự cố'
)

// ============================================================================
// 2. KIỂM TRA RESET DỮ LIỆU DEMO VỀ NGUYÊN TRẠNG
// ============================================================================
console.log('\n--- 2. Kiểm tra Reset Dữ liệu Reporter về trạng thái ban đầu ---')

demoClient.resetReporterDemoData()
const afterReset = await demoClient.getMyIncidents({ limit: 100 })
assert.equal(
  afterReset.items.length,
  baselineCount,
  `Sau reset, tổng số báo cáo phải quay về đúng baseline (${baselineCount})`
)
console.log(`✓ Reset dữ liệu reporter thành công: ${afterThreeScenarios.items.length} → ${afterReset.items.length} bản ghi gốc`)

// ============================================================================
// 3. KIỂM TRA TÀI LIỆU HƯỚNG DẪN THAO TÁC, ĐƯỜNG CHÍNH/DỰ PHÒNG & MINH HỌA
// ============================================================================
console.log('\n--- 3. Kiểm tra Tài liệu Hướng dẫn N6_REPORTER_DEMO_GUIDE.md ---')

const guidePath = resolve(process.cwd(), 'N6_REPORTER_DEMO_GUIDE.md')
assert.ok(existsSync(guidePath), 'Phải có tài liệu frontend/N6_REPORTER_DEMO_GUIDE.md')
const guide = readFileSync(guidePath, 'utf-8')
assert.ok(guide.includes('N6-W10') && guide.includes('N6-W11') && guide.includes('N6-W12'))
assert.ok(guide.includes('Tình huống 1') && guide.includes('Tình huống 2') && guide.includes('Tình huống 3'))
assert.ok(guide.includes('Đường chính') && guide.includes('Đường dự phòng'), 'Tài liệu phải có đủ đường chính và đường dự phòng')
assert.ok(guide.includes('Minh họa Luồng Màn hình'), 'Tài liệu phải có phần minh họa đúng bản chạy')
console.log('✓ Tài liệu frontend/N6_REPORTER_DEMO_GUIDE.md đầy đủ hướng dẫn, reset 3 tình huống, đường chính/dự phòng và sơ đồ minh họa')

await demoClient.logout()

console.log('\n🎉 ĐẠT TOÀN BỘ CÁC MỤC KIỂM THỬ TASK N6-W11 CỦA ĐỖ TUẤN KIỆT!')
console.log('✅ Tiêu chí hoàn thành cốt lõi: Hướng dẫn thao tác reporter, dữ liệu reset 3 tình huống, có đường chính/dự phòng và minh họa đúng bản chạy.')
