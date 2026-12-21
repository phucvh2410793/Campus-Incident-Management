/**
 * Test Suite N6-NC9-01, N6-NC9-02 & N6-NC10-02 (Đỗ Tuấn Kiệt - Giao diện người báo)
 * Kiểm thử toàn diện:
 * 1. N6-NC9-01: Đường "Vấn đề khác/chưa rõ", không tự chọn rò nước, gửi mất thẻ/vệ sinh/góp ý,
 *    lưu nháp local theo user có TTL, khôi phục sau refresh, xóa khi gửi/logout, không lộ chéo tài khoản.
 * 2. N6-NC9-02: Ghép danh mục active & vị trí (known / unknown / not_applicable),
 *    tạo báo cáo category mới qua Real API (GeneralReportCreate), giữ dữ liệu khi lỗi 401/409/422.
 * 3. N6-NC10-02: Nghiệm thu UX sinh viên (biết ai đang xử lý, khi nào cần bổ sung, báo cáo frontend).
 */

import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import {
  chooseDraft,
  clearLocalDraft,
  DEFAULT_LOCAL_DRAFT_TTL_MS,
  loadLocalDraft,
  saveLocalDraft,
} from './src/api/local-draft-storage.ts'
import { demoClient } from './src/api/demo-client.ts'
import { reporterApiAdapter } from './src/api/reporter-api-adapter.ts'
import { MOCK_USERS } from './src/mocks/mock-users.ts'

console.log('--- BẮT ĐẦU KIỂM THỬ N6-NC9-01, N6-NC9-02 & N6-NC10-02 (ĐỖ TUẤN KIỆT) ---\n')

const reporterA = MOCK_USERS['user-reporter']
const userB = MOCK_USERS['user-handler-csvc']

demoClient.setAdapterMode('mock')
demoClient.setReporterAdapterMode('mock')
demoClient.resetDemoData()

// ============================================================================
// 1. N6-NC9-01: NHÁP LOCAL THEO USER CÓ TTL, KHÔI PHỤC, HẾT HẠN, XÓA KHI LOGOUT & KHÔNG LỘ CHÉO
// ============================================================================
console.log('--- 1. Kiểm thử N6-NC9-01: Local Draft TTL theo user, khôi phục, hết hạn & xóa khi logout ---')

const now = Date.parse('2026-12-18T08:00:00Z')
const draftPayload = {
  category: 'student_service' as const,
  title: 'Mất thẻ sinh viên tại thư viện tầng 2',
  building: 'A2',
  location_status: 'known' as const,
  location_detail: 'Quầy mượn sách tầng 2',
  description: 'Em làm rơi thẻ sinh viên khi quẹt thẻ ra vào phòng tự học lúc 9h sáng.',
  observed_at: '',
  answers: { additional_note: 'Mã SV: 23BA14328' },
}

const savedLocal = saveLocalDraft(reporterA.id, draftPayload, { nowMs: now })
assert.equal(savedLocal.owner_id, reporterA.id)

const serverDraft = { id: 'draft-a', owner_id: reporterA.id, version: 2, updated_at: new Date(now).toISOString(), payload: draftPayload }
const revised = saveLocalDraft(reporterA.id, { ...draftPayload, title: 'Sửa sau khi đồng bộ' }, {
  nowMs: now,
  base: { id: serverDraft.id, version: serverDraft.version },
})
assert.equal(chooseDraft(revised, serverDraft), 'local')
assert.equal(chooseDraft(revised, { ...serverDraft, version: 3 }), 'conflict')
assert.equal(chooseDraft(revised, { ...serverDraft, id: 'replacement' }), 'conflict')
assert.equal(chooseDraft(revised, null), 'conflict')
assert.equal(chooseDraft(savedLocal, null), 'local')
assert.equal(chooseDraft(savedLocal, serverDraft), 'server')
saveLocalDraft(reporterA.id, draftPayload, { nowMs: now })

// Refresh trình duyệt trong thời hạn TTL -> khôi phục đúng nội dung cho reporterA
const restoredBeforeExpiry = loadLocalDraft(reporterA.id, { nowMs: now + 60_000 })
assert.ok(restoredBeforeExpiry, 'Trong thời hạn TTL phải khôi phục đúng nháp local sau refresh')
assert.equal(restoredBeforeExpiry.payload.title, draftPayload.title)
assert.equal(restoredBeforeExpiry.payload.category, 'student_service')

// Tài khoản khác (userB) KHÔNG được thấy nháp của reporterA
const leakedToUserB = loadLocalDraft(userB.id, { nowMs: now + 60_000 })
assert.equal(leakedToUserB, null, 'Tuyệt đối không lộ nháp local sang tài khoản khác')

// Sau khi quá TTL (24h + 1ms) -> tự động hết hạn và bị xóa
const expired = loadLocalDraft(reporterA.id, { nowMs: now + DEFAULT_LOCAL_DRAFT_TTL_MS + 1 })
assert.equal(expired, null, 'Nháp local quá thời hạn TTL phải tự động hết hạn và bị dọn sạch')

// Lưu lại nháp local rồi đăng xuất qua demoClient.logout() -> phải tự xóa nháp local theo chính sách
await demoClient.login(reporterA.email)
saveLocalDraft(reporterA.id, draftPayload)
assert.ok(loadLocalDraft(reporterA.id), 'Nháp local phải tồn tại trước khi logout')
await demoClient.logout()
assert.equal(loadLocalDraft(reporterA.id), null, 'Đăng xuất bắt buộc phải xóa nháp local của user')
clearLocalDraft(reporterA.id)
console.log('✓ Local Draft TTL (lưu theo user, khôi phục sau refresh, hết hạn 24h, không lộ chéo, xóa khi logout) PASS')

// ============================================================================
// 2. N6-NC9-01 & N6-NC9-02: GỬI MẤT THẺ, VỆ SINH, VẤN ĐỀ KHÁC / CHƯA RÕ + VỊ TRÍ UNKNOWN / N/A
// ============================================================================
console.log('\n--- 2. Kiểm thử N6-NC9-01/02: Thử mất thẻ (student_service), vệ sinh (sanitation) & góp ý (other_unknown) ---')

await demoClient.login(reporterA.email)
const activeCategories = await demoClient.getActiveCategories()
const activeLocations = await demoClient.getActiveLocations()
assert.ok(activeCategories.some((c) => c.code === 'student_service'), 'Catalog phải có nhóm Dịch vụ sinh viên')
assert.ok(activeCategories.some((c) => c.code === 'sanitation'), 'Catalog phải có nhóm Vệ sinh môi trường')
assert.ok(activeCategories.some((c) => c.code === 'other_unknown'), 'Catalog phải có nhóm Vấn đề khác / Chưa rõ')
assert.ok(activeLocations.length >= 3, 'Catalog phải có danh sách tòa nhà/khu vực/phòng')

const expandedCases = [
  {
    key: '88880001-0000-4000-8000-000000000001',
    category: 'student_service',
    title: 'Báo mất thẻ sinh viên tại khu tự học A2',
    building: 'A2',
    location_status: 'known' as const,
    location_detail: 'Phòng tự học tầng 2',
    description: 'Em bị thất lạc thẻ sinh viên sau giờ học sáng nay, nhờ phòng hỗ trợ khóa và cấp lại.',
  },
  {
    key: '88880002-0000-4000-8000-000000000002',
    category: 'sanitation',
    title: 'Khu vực nhà vệ sinh tầng 3 tòa B1 bị tràn rác',
    building: 'B1',
    location_status: 'unknown' as const,
    location_detail: null,
    description: 'Thùng rác ở hành lang nhà vệ sinh tầng 3 đầy tràn và có mùi khó chịu cần dọn gấp.',
  },
  {
    key: '88880003-0000-4000-8000-000000000003',
    category: 'other_unknown',
    title: 'Góp ý bổ sung thêm bàn ghế tự học ở sảnh chính',
    building: 'Không áp dụng',
    location_status: 'not_applicable' as const,
    location_detail: null,
    description: 'Sinh viên đề xuất bổ sung thêm ổ cắm và bàn học nhóm tại khu vực sảnh để thuận tiện ôn thi.',
  },
]

for (const tc of expandedCases) {
  const created = await demoClient.createIncident(
    {
      category: tc.category,
      title: tc.title,
      building: tc.building,
      location_detail: tc.location_detail,
      location_status: tc.location_status,
      description: tc.description,
      observed_at: null,
      answers: { additional_note: 'Kiểm thử luồng mở rộng N6-NC9' },
    },
    tc.key
  )
  assert.equal(created.status, 201)
  assert.equal(created.data.category, tc.category)
  const detail = await demoClient.getReporterIncidentDetail(created.data.id)
  assert.equal(detail.title, tc.title)
}
console.log('✓ Gửi thành công cả 3 tình huống mở rộng (mất thẻ, vệ sinh, góp ý/vấn đề khác) với location known/unknown/not_applicable')

// ============================================================================
// 3. N6-NC9-02: KIỂM TRA REAL API PAYLOAD CHO GENERAL REPORT (category_id, location_status, location_id)
// ============================================================================
console.log('\n--- 3. Kiểm thử Real API Adapter N2 cho GeneralReportCreate (category_id + location_status) ---')

const originalFetch = globalThis.fetch
let capturedBody: Record<string, unknown> | null = null
try {
  reporterApiAdapter.setMode('real')
  reporterApiAdapter.setBaseUrl('/api/v1')
  reporterApiAdapter.setBearerToken('n6-nc9-real-token')

  globalThis.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    if (url.endsWith('/incidents') && init?.method === 'POST') {
      capturedBody = JSON.parse(String(init.body))
      return new Response(
        JSON.stringify({
          id: 'real-gen-001',
          version: 1,
          category: 'other_unknown',
          category_id: 'other_unknown',
          location_status: 'not_applicable',
          title: capturedBody?.title,
          description: capturedBody?.description,
          building: 'N/A',
          status: 'reported',
          triage_required: true,
          priority: null,
        }),
        { status: 201, headers: { 'Content-Type': 'application/json' } }
      )
    }
    return new Response(JSON.stringify({ items: [] }), { status: 200 })
  }

  const res = await reporterApiAdapter.createIncident(
    {
      category: 'other_unknown',
      title: 'Góp ý cải thiện wifi thư viện',
      building: '',
      location_status: 'not_applicable',
      location_detail: null,
      description: 'Tín hiệu wifi ở góc đọc sách phía Tây bị yếu vào giờ cao điểm buổi chiều.',
      observed_at: null,
      answers: { additional_note: 'Đề xuất bổ sung router' },
    },
    '88880009-0000-4000-8000-000000000009',
    reporterA.id
  )
  assert.equal(res.status, 201)
  assert.ok(capturedBody, 'Phải gửi request body sang Real API')
  assert.equal((capturedBody as Record<string, unknown>).category_id, 'other_unknown')
  assert.equal((capturedBody as Record<string, unknown>).location_status, 'not_applicable')
  console.log('✓ Real API Adapter gửi đúng schema GeneralReportCreate (category_id + location_status) cho N2')
} finally {
  globalThis.fetch = originalFetch
  reporterApiAdapter.setBearerToken(null)
  reporterApiAdapter.setMode('mock')
}

// ============================================================================
// 4. N6-NC10-02: KIỂM TRA UX SINH VIÊN (KHÔNG TỰ CHỌN RÒ NƯỚC, BIẾT AI ĐANG XỬ LÝ, KHI NÀO CẦN BỔ SUNG, REPORT)
// ============================================================================
console.log('\n--- 4. Kiểm thử N6-NC10-02: Nghiệm thu UX sinh viên & Báo cáo Frontend ---')

const reporterUi = readFileSync(resolve(process.cwd(), 'src/modern/ReporterWorkspace.tsx'), 'utf-8')
assert.ok(
  reporterUi.includes("useState<Category>('' as Category)"),
  'Form tạo báo cáo KHÔNG được tự chọn sẵn water_leak'
)
assert.ok(reporterUi.includes('other_unknown'), 'Phải có đường Vấn đề khác / Chưa rõ')
assert.ok(reporterUi.includes('saveLocalDraft') && reporterUi.includes('loadLocalDraft') && reporterUi.includes('clearLocalDraft'))
assert.ok(reporterUi.includes('Bộ phận phụ trách') && reporterUi.includes('Người đang xử lý'), 'Chi tiết báo cáo phải cho sinh viên biết ai đang xử lý')
assert.ok(reporterUi.includes('Nhân viên đang cần bạn bổ sung thông tin'), 'Chi tiết báo cáo phải cảnh báo rõ khi nào cần bổ sung')
assert.ok(existsSync(resolve(process.cwd(), 'N6_NC9_NC10_FRONTEND_REPORT.md')), 'Phải có tài liệu báo cáo frontend N6_NC9_NC10_FRONTEND_REPORT.md')
console.log('✓ Đạt toàn bộ tiêu chí UX sinh viên (không tự chọn rò nước, hiển thị người xử lý & cảnh báo cần bổ sung, có báo cáo frontend)')

await demoClient.logout()
demoClient.resetDemoData()

console.log('\n🎉 ĐẠT TOÀN BỘ CÁC MỤC KIỂM THỬ N6-NC9-01, N6-NC9-02 & N6-NC10-02 CỦA ĐỖ TUẤN KIỆT!')
