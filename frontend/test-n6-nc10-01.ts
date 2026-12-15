/**
 * Test Suite Task N6-NC10-01: Nối draft server, phản hồi và inbox reporter (W10)
 * Người thực hiện: Đỗ Tuấn Kiệt (N6 - Trải nghiệm báo cáo của sinh viên FE)
 * Tiêu chí hoàn thành:
 * 1. Nối draft API N2, hiển thị lần lưu gần nhất và xử lý xung đột nháp (409).
 * 2. Hiển thị yêu cầu bổ sung N4, trả lời và xác nhận/chưa đồng ý kết quả.
 * 3. Thêm inbox/unread/deep link theo N5; loading/empty/error và retry rõ.
 * 4. Đăng nhập lại lấy đúng nháp; trả lời trong cùng báo cáo; xem thông báo dẫn đúng hồ sơ; nháp và inbox không lẫn tài khoản.
 */

import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { demoClient } from './src/api/demo-client.ts'
import { reporterExperienceAdapter } from './src/api/reporter-experience-adapter.ts'
import { MOCK_USERS } from './src/mocks/mock-users.ts'

console.log('--- BẮT ĐẦU KIỂM THỬ TASK N6-NC10-01: DRAFT SERVER, PHẢN HỒI N4 & INBOX N5 (ĐỖ TUẤN KIỆT) ---\n')

const reporterA = MOCK_USERS['user-reporter']
const otherUser = MOCK_USERS['user-handler-csvc'] // Tài khoản khác để kiểm tra cô lập nháp & inbox

demoClient.setAdapterMode('mock')
demoClient.setReporterAdapterMode('mock')
demoClient.resetReporterDemoData()

// ============================================================================
// 1. DRAFT SERVER (N2): LƯU NHÁP, ĐĂNG NHẬP LẠI LẤY ĐÚNG NHÁP, CÔ LẬP TÀI KHOẢN & 409 CONFLICT
// ============================================================================
console.log('--- 1. Kiểm thử Draft Server: Lưu nháp → Đăng nhập lại → Cô lập tài khoản → Xung đột 409 ---')

await demoClient.login(reporterA.email)
const initialDraft = await demoClient.getReporterDraft()
assert.equal(initialDraft, null, 'Ban đầu tài khoản chưa có bản nháp')

const savedV1 = await demoClient.saveReporterDraft(
  {
    category: 'water_leak',
    title: 'Nháp: Rò nước phòng tự học tầng 2',
    building: 'Tòa A2',
    location_detail: 'Phòng tự học 204',
    description: 'Nước chảy từ đường ống điều hòa nhỏ xuống bàn học sinh viên.',
    observed_at: '',
    answers: { leak_amount: 'small', near_electricity: 'no', slip_risk: true },
  },
  null
)
assert.equal(savedV1.version, 1)
assert.ok(savedV1.updated_at, 'Phải trả về mốc thời gian lần lưu gần nhất')

// Đăng xuất và đăng nhập bằng tài khoản khác -> KHÔNG được thấy nháp của reporterA
await demoClient.logout()
await demoClient.login(otherUser.email)
const otherDraft = await demoClient.getReporterDraft()
assert.equal(otherDraft, null, 'Tài khoản khác tuyệt đối không được thấy bản nháp của reporterA')

// Đăng nhập lại bằng reporterA -> lấy đúng nháp đã lưu
await demoClient.logout()
await demoClient.login(reporterA.email)
const restored = await demoClient.getReporterDraft()
assert.ok(restored, 'Đăng nhập lại phải lấy đúng bản nháp đã lưu')
assert.equal(restored.version, 1)
assert.equal(restored.payload.title, 'Nháp: Rò nước phòng tự học tầng 2')

// Cập nhật lên v2 rồi thử lưu lại với expected_version = 1 -> phải bắt lỗi 409 draft_conflict
const savedV2 = await demoClient.saveReporterDraft(
  { ...restored.payload, title: 'Nháp v2: Đã bổ sung vị trí chính xác' },
  1
)
assert.equal(savedV2.version, 2)

let draftConflictCaught = false
try {
  await demoClient.saveReporterDraft(
    { ...restored.payload, title: 'Nháp cũ ghi đè sai version' },
    1
  )
} catch (err: unknown) {
  const errObj = err as { error?: { code?: string; status?: number; latest_draft?: { version?: number } } }
  assert.equal(errObj.error?.code, 'draft_conflict')
  assert.equal(errObj.error?.status, 409)
  assert.equal(errObj.error?.latest_draft?.version, 2)
  draftConflictCaught = true
}
assert.ok(draftConflictCaught, 'Lưu nháp với version cũ phải báo lỗi 409 draft_conflict kèm latest_draft')

await demoClient.deleteReporterDraft()
assert.equal(await demoClient.getReporterDraft(), null, 'Xóa nháp phải làm sạch bản nháp trên server')
console.log('✓ Draft Server (lưu, đăng nhập lại lấy đúng nháp, cô lập tài khoản, xung đột 409 & xóa nháp) PASS')

// ============================================================================
// 2. PHẢN HỒI N4: HIỂN THỊ YÊU CẦU BỔ SUNG, TRẢ LỜI TRONG CÙNG BÁO CÁO & XÁC NHẬN KẾT QUẢ
// ============================================================================
console.log('\n--- 2. Kiểm thử Phản hồi N4: Trả lời yêu cầu bổ sung & Xác nhận / Chưa đồng ý kết quả ---')

const incidentWithRequest = '2ee24992-34d3-4955-9e5c-f7446fd42393'
const fbBefore = await demoClient.getReporterFeedback(incidentWithRequest)
assert.equal(fbBefore.info_requests.length, 1)
assert.equal(fbBefore.info_requests[0].status, 'open')

const answered = await demoClient.replyInfoRequest(
  incidentWithRequest,
  fbBefore.info_requests[0].id,
  'Nước đang nhỏ dọc mép ngoài tủ điện, chưa thấm vào cầu dao bên trong.',
  1
)
assert.equal(answered.status, 'answered')
assert.ok(answered.replied_at)

const fbAfterReply = await demoClient.getReporterFeedback(incidentWithRequest)
assert.equal(fbAfterReply.info_requests[0].status, 'answered')

// Xác nhận / Chưa đồng ý kết quả xử lý trên sự cố đã resolved
const resolvedIncidentId = '65e81233-34d3-4955-9e5c-f7446fd42397'

// Chưa đồng ý mà lý do ngắn (<5 ký tự) phải bị chặn 422
let shortDisagreeBlocked = false
try {
  await demoClient.confirmResolution(resolvedIncidentId, 'disagreed', 'no', 1)
} catch (err: unknown) {
  assert.equal((err as { error?: { code?: string; status?: number } }).error?.status, 422)
  shortDisagreeBlocked = true
}
assert.ok(shortDisagreeBlocked, 'Chưa đồng ý kết quả bắt buộc nhập lý do >= 5 ký tự')

const disagreed = await demoClient.confirmResolution(
  resolvedIncidentId,
  'disagreed',
  'Đèn hành lang tầng 3 vẫn còn chớp nhẹ khi bật công tắc.',
  1
)
assert.equal(disagreed.status, 'disagreed')

const confirmed = await demoClient.confirmResolution(
  resolvedIncidentId,
  'confirmed',
  'Đã kiểm tra lại, bóng đèn sáng ổn định.',
  2
)
assert.equal(confirmed.status, 'confirmed')
console.log('✓ Phản hồi N4 (trả lời yêu cầu bổ sung trong cùng báo cáo + xác nhận / chưa đồng ý kết quả) PASS')

// ============================================================================
// 3. PERSONAL INBOX (N5): UNREAD, MARK READ, DEEP LINK & CÔ LẬP TÀI KHOẢN
// ============================================================================
console.log('\n--- 3. Kiểm thử Personal Inbox N5: Unread, Deep Link & Cô lập tài khoản ---')

const inbox = await demoClient.getPersonalInbox()
assert.equal(inbox.unread_count, 2, 'Reporter A phải có đúng 2 thông báo chưa đọc')
assert.ok(
  inbox.items.every((n) => n.recipient_user_id === reporterA.id),
  'Inbox chỉ được trả thông báo của đúng tài khoản đang đăng nhập'
)

// Mở deep link dẫn đúng hồ sơ sự cố
const firstUnread = inbox.items.find((n) => !n.is_read)!
const deepLink = await demoClient.openInboxDeepLink(firstUnread.id)
assert.equal(deepLink.can_access, true)
assert.equal(deepLink.incident_id, firstUnread.incident_id)
assert.equal(deepLink.deep_link, `/incidents/${firstUnread.incident_id}`)

// Đánh dấu đọc từng cái & đọc tất cả
await demoClient.markInboxRead(firstUnread.id)
assert.equal(await demoClient.getInboxUnreadCount(), 1)

const markAll = await demoClient.markAllInboxRead()
assert.equal(markAll.unread_count, 0)
assert.equal(await demoClient.getInboxUnreadCount(), 0)

// Cô lập tài khoản: Reporter A không thể mở thông báo của tài khoản khác
let crossInboxBlocked = false
try {
  await demoClient.openInboxDeepLink('90000000-0000-4000-8000-000000000099')
} catch (err: unknown) {
  assert.equal((err as { error?: { code?: string; status?: number } }).error?.status, 404)
  crossInboxBlocked = true
}
assert.ok(crossInboxBlocked, 'Không được phép mở deep link thông báo thuộc tài khoản khác')
console.log('✓ Personal Inbox N5 (unread count, mark read, deep link đúng hồ sơ & cô lập tài khoản) PASS')

// ============================================================================
// 4. REAL HTTP ADAPTER CONTRACT (N2 / N4 / N5)
// ============================================================================
console.log('\n--- 4. Kiểm thử Real HTTP Adapter cho N2 Draft, N4 Feedback & N5 Inbox ---')

const originalFetch = globalThis.fetch
const seenRequests: string[] = []
try {
  reporterExperienceAdapter.setMode('real')
  reporterExperienceAdapter.setBaseUrl('/api/v1')
  reporterExperienceAdapter.setBearerToken('nc10-real-reporter-token')

  globalThis.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    seenRequests.push(`${init?.method || 'GET'} ${url}`)
    if (url.includes('/incidents/drafts/current') && init?.method === 'PUT') {
      return new Response(
        JSON.stringify({
          id: 'draft-real-1',
          owner_id: reporterA.id,
          version: 1,
          updated_at: '2026-12-14T09:00:00Z',
          payload: JSON.parse(String(init.body)).payload,
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } }
      )
    }
    if (url.includes('/inbox/unread-count')) {
      return new Response(JSON.stringify({ unread_count: 3 }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    }
    if (url.includes('/inbox/notif-1/open')) {
      return new Response(
        JSON.stringify({
          notification_id: 'notif-1',
          incident_id: incidentWithRequest,
          deep_link: `/incidents/${incidentWithRequest}`,
          can_access: true,
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } }
      )
    }
    return new Response(JSON.stringify({ items: [], next_cursor: null, unread_count: 0 }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    })
  }

  const realDraft = await reporterExperienceAdapter.saveDraft(
    {
      category: 'phishing',
      title: 'Real draft test',
      building: 'Online',
      location_detail: '',
      description: 'Mô tả bản nháp thử nghiệm kết nối API N2 thật.',
      observed_at: '',
      answers: {},
    },
    null,
    reporterA
  )
  assert.equal(realDraft.version, 1)
  assert.equal(await reporterExperienceAdapter.getUnreadCount(reporterA), 3)
  const realOpen = await reporterExperienceAdapter.openInboxDeepLink('notif-1', reporterA)
  assert.equal(realOpen.incident_id, incidentWithRequest)
  assert.ok(seenRequests.some((r) => r.includes('PUT /api/v1/incidents/drafts/current')))
  assert.ok(seenRequests.some((r) => r.includes('GET /api/v1/inbox/unread-count')))
  assert.ok(seenRequests.some((r) => r.includes('GET /api/v1/inbox/notif-1/open')))
  console.log('✓ Real HTTP Adapter kết nối đúng endpoint N2 Draft & N5 Inbox')
} finally {
  globalThis.fetch = originalFetch
  reporterExperienceAdapter.setBearerToken(null)
  reporterExperienceAdapter.setMode('mock')
}

// ============================================================================
// 5. KIỂM TRA ĐỒNG BỘ GIAO DIỆN EVONDEVKIT & TRẠNG THÁI LOADING/EMPTY/ERROR/RETRY
// ============================================================================
console.log('\n--- 5. Kiểm tra Đồng bộ Giao diện evondevKit & Trạng thái Loading/Empty/Error/Retry ---')

const inboxUi = readFileSync(resolve(process.cwd(), 'src/modern/ReporterInbox.tsx'), 'utf-8')
const reporterUi = readFileSync(resolve(process.cwd(), 'src/modern/ReporterWorkspace.tsx'), 'utf-8')
const appUi = readFileSync(resolve(process.cwd(), 'src/App.tsx'), 'utf-8')

assert.ok(inboxUi.includes('<Loading />') && inboxUi.includes('<ErrorState') && inboxUi.includes('m-empty'))
assert.ok(reporterUi.includes('Lần lưu nháp gần nhất') && reporterUi.includes('draft_conflict'))
assert.ok(reporterUi.includes('Yêu cầu bổ sung từ nhân viên') && reporterUi.includes('Xác nhận kết quả xử lý'))
assert.ok(appUi.includes("inbox: '/reporter/inbox'") && appUi.includes('incidentIdFromPath'))
console.log('✓ ReporterInbox, ReporterWorkspace và App.tsx đồng bộ hoàn toàn theo form evondevKit')

await demoClient.logout()
demoClient.resetReporterDemoData()

console.log('\n🎉 ĐẠT TOÀN BỘ CÁC MỤC KIỂM THỬ TASK N6-NC10-01 CỦA ĐỖ TUẤN KIỆT!')
console.log('✅ Tiêu chí hoàn thành: Draft server N2, phản hồi/xác nhận N4, inbox/unread/deep link N5 xanh; không lẫn tài khoản.')
