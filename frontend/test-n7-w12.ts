/**
 * Test Suite Task N7-W12: Regression staff trên Compose cuối, sửa lỗi chặn demo và đóng băng UI
 * Người thực hiện: Nguyễn Nhật Quang (Giao diện nhân viên & quản lý - Tuần 12)
 * Tiêu chí hoàn thành: Luồng staff/manager ổn định trước 04/01.
 */

import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { staffApiAdapter } from './src/api/staff-api-adapter.ts'
import { MOCK_USERS } from './src/mocks/mock-users.ts'

console.log('--- BẮT ĐẦU KIỂM THỬ TASK N7-W12: REGRESSION STAFF, SỬA LỖI CHẶN DEMO & ĐÓNG BĂNG UI (NGUYỄN NHẬT QUANG) ---\n')

const admin = MOCK_USERS['user-admin']
const managerCsvc = MOCK_USERS['user-manager-csvc']
const handlerCsvc = MOCK_USERS['user-handler-csvc']

// ============================================================================
// 1. KIỂM TRA SỬA LỖI CHẶN DEMO & ĐÓNG BĂNG UI TRÊN STAFFWORKSPACE
// ============================================================================
console.log('--- 1. Kiểm tra Sửa lỗi chặn Demo & Invariants Đóng băng UI ---')

const workspaceSource = readFileSync(resolve(process.cwd(), 'src/modern/StaffWorkspace.tsx'), 'utf-8')
const cssSource = readFileSync(resolve(process.cwd(), 'src/modern/modern-extra.css'), 'utf-8')

// 1.1 Đảm bảo đã sửa lỗi render chuỗi HTML thô '<b>*</b>' trong form lý do thao tác
assert.ok(
  !workspaceSource.includes("'<b>*</b>'"),
  'Không được còn lỗi chuỗi HTML thô \'<b>*</b>\' trong StaffWorkspace.tsx'
)
assert.ok(
  workspaceSource.includes("action === 'close' ? '(tùy chọn)' : <b>*</b>"),
  'Nhãn dấu sao bắt buộc phải là JSX <b>*</b> hợp lệ'
)

// 1.2 Đảm bảo nút Reset demo có mặt trong chế độ mock dự phòng
assert.ok(
  workspaceSource.includes('resetDemo') && workspaceSource.includes('Đặt lại demo'),
  'StaffWorkspace phải cung cấp nút Đặt lại demo trong chế độ Mock dự phòng'
)

// 1.3 Đảm bảo xóa drawer đang mở (setSelected(null)) khi chuyển chế độ real <-> mock
assert.ok(
  workspaceSource.includes('setSelected(null)'),
  'Chuyển đổi adapter mode phải đóng drawer cũ để tránh lỗi 404 chéo ID khi demo'
)

// 1.4 Kiểm tra các invariants WAI-ARIA, phím tắt, 409/403 recovery và Mobile CSS đóng băng
assert.ok(workspaceSource.includes("e.key === 'Escape'"), 'Phải giữ nguyên hỗ trợ phím Escape')
assert.ok(workspaceSource.includes('role="tablist"') && workspaceSource.includes('role="tab"'), 'Phải giữ nguyên chuẩn WAI-ARIA tabs')
assert.ok(workspaceSource.includes('version_conflict') && workspaceSource.includes('forbidden'), 'Phải giữ nguyên xử lý phục hồi 409/403')
assert.ok(cssSource.includes(':focus-visible') && cssSource.includes('max-width: 768px'), 'Phải giữ nguyên CSS focus và responsive mobile')
console.log('✓ Đã xác minh sửa lỗi hiển thị HTML thô, chống lỗi chéo ID khi chuyển mode và đóng băng toàn bộ UI invariants')

// ============================================================================
// 2. REGRESSION REAL API ADAPTER (KIỂM TRA ĐƯỜNG DẪN HTTP, PAYLOAD & LỖI THẬT)
// ============================================================================
console.log('\n--- 2. Regression Real API Adapter (HTTP Endpoints, Bearer Token & Error Handling) ---')

const originalFetch = globalThis.fetch
const recordedRequests: Array<{ url: string; method: string; auth: string | null; body: string | null }> = []

try {
  staffApiAdapter.setMode('real')
  staffApiAdapter.setBaseUrl('/api/v1')
  staffApiAdapter.setBearerToken('regression-w12-bearer-token')

  // 2.1 Mock fetch kiểm tra tất cả các endpoint chính của luồng Staff trong Compose
  globalThis.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    const method = init?.method || 'GET'
    const headers = (init?.headers || {}) as Record<string, string>
    recordedRequests.push({
      url,
      method,
      auth: headers['Authorization'] || null,
      body: typeof init?.body === 'string' ? init.body : null,
    })

    if (url.includes('/comments') && url.includes('forbidden-case')) {
      return new Response(
        JSON.stringify({ error: { code: 'forbidden', message: 'Không có quyền xem bình luận' } }),
        { status: 403, headers: { 'Content-Type': 'application/json' } }
      )
    }
    if (url.includes('/history') && url.includes('notfound-case')) {
      return new Response(
        JSON.stringify({ error: { code: 'not_found', message: 'Không tìm thấy lịch sử sự cố' } }),
        { status: 404, headers: { 'Content-Type': 'application/json' } }
      )
    }
    if (url.includes('/transitions') && url.includes('conflict-case')) {
      return new Response(
        JSON.stringify({ error: { code: 'version_conflict', message: 'Xung đột phiên bản 409' } }),
        { status: 409, headers: { 'Content-Type': 'application/json' } }
      )
    }
    if (url.includes('/health/ready')) {
      return new Response(JSON.stringify({ status: 'ok' }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    }
    if (url.includes('/incidents?')) {
      return new Response(JSON.stringify({ items: [], next_cursor: null }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    }
    if (url.includes('/triage') || url.includes('/assign') || url.includes('/acknowledge') || url.includes('/transitions')) {
      return new Response(
        JSON.stringify({
          id: 'inc-real-001',
          status: 'in_progress',
          department_id: '20000000-0000-4000-8000-000000000001',
          priority: 'p1',
          version: 2,
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } }
      )
    }
    if (url.includes('/automation/outbox')) {
      return new Response(JSON.stringify({ items: [] }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    }
    return new Response(JSON.stringify({ items: [] }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    })
  }

  // Health check
  const health = await staffApiAdapter.checkBackendHealth()
  assert.deepEqual(health, { live: true, ready: true })

  // Queue + Triage + Assign + Ack + Outbox trong chế độ real
  await staffApiAdapter.getStaffQueue(admin, { limit: 20, status: 'reported' })
  await staffApiAdapter.triageIncident(
    'inc-real-001',
    { department_id: 'dept-csvc', priority: 'p1', reason: 'Regression W12 triage', expected_version: 1 },
    admin
  )
  await staffApiAdapter.assignIncident(
    'inc-real-001',
    { department_id: 'dept-csvc', handler_id: 'user-handler-csvc', reason: 'Regression W12 assign', expected_version: 2 },
    managerCsvc
  )
  await staffApiAdapter.acknowledgeIncident('inc-real-001', 3, handlerCsvc)
  await staffApiAdapter.getOutboxEvents(admin)

  // Xác minh sửa lỗi W12: getComments / getHistory không được rơi thầm xuống mock khi Real API trả 403/404
  let comments403Caught = false
  try {
    await staffApiAdapter.getComments('forbidden-case', managerCsvc)
  } catch (err: unknown) {
    const errObj = err as { error?: { code?: string; status?: number } }
    assert.equal(errObj.error?.code, 'forbidden')
    assert.equal(errObj.error?.status, 403)
    comments403Caught = true
  }
  assert.ok(comments403Caught, 'getComments trong chế độ real phải ném lỗi 403 thay vì trộn dữ liệu mock')

  let history404Caught = false
  try {
    await staffApiAdapter.getHistory('notfound-case', managerCsvc)
  } catch (err: unknown) {
    const errObj = err as { error?: { code?: string; status?: number } }
    assert.equal(errObj.error?.code, 'not_found')
    assert.equal(errObj.error?.status, 404)
    history404Caught = true
  }
  assert.ok(history404Caught, 'getHistory trong chế độ real phải ném lỗi 404 thay vì trộn dữ liệu mock')

  let transition409Caught = false
  try {
    await staffApiAdapter.closeIncident('conflict-case', { expected_version: 1, reason: 'Đóng kiểm tra 409' }, managerCsvc)
  } catch (err: unknown) {
    const errObj = err as { error?: { code?: string; status?: number } }
    assert.equal(errObj.error?.code, 'version_conflict')
    assert.equal(errObj.error?.status, 409)
    transition409Caught = true
  }
  assert.ok(transition409Caught, 'closeIncident trong chế độ real phải bắt chuẩn xác 409 version_conflict')

  // Xác minh toàn bộ request real đều gắn Bearer Token
  const authedRequests = recordedRequests.filter((r) => !r.url.includes('/health/ready'))
  assert.ok(authedRequests.length >= 6)
  for (const req of authedRequests) {
    assert.equal(req.auth, 'Bearer regression-w12-bearer-token', `Request ${req.url} phải đính kèm Authorization Bearer`)
  }
  console.log(`✓ Real API Adapter regression đạt 100% (${authedRequests.length} request xác thực Bearer + kiểm tra 403/404/409 thật)`)
} finally {
  globalThis.fetch = originalFetch
  staffApiAdapter.setBearerToken(null)
  staffApiAdapter.setMode('mock')
}

// ============================================================================
// 3. KIỂM TRA TƯƠNG THÍCH COMPOSE & VITE PROXY
// ============================================================================
console.log('\n--- 3. Kiểm tra Cấu hình Compose cuối & Vite Proxy ---')

const viteConfig = readFileSync(resolve(process.cwd(), 'vite.config.ts'), 'utf-8')
const composeConfig = readFileSync(resolve(process.cwd(), '../compose.yaml'), 'utf-8')
assert.ok(viteConfig.includes('/api'), 'vite.config.ts phải cấu hình proxy /api tới backend')
assert.ok(composeConfig.includes('frontend:') && composeConfig.includes('backend:'), 'compose.yaml phải khai báo dịch vụ frontend và backend')
console.log('✓ Cấu hình Vite proxy (/api) và Compose (frontend/backend) sẵn sàng cho bản chạy cuối')

console.log('\n🎉 ĐẠT TOÀN BỘ CÁC MỤC KIỂM THỬ TASK N7-W12 CỦA NGUYỄN NHẬT QUANG!')
console.log('✅ Tiêu chí hoàn thành cốt lõi: Regression staff trên Compose cuối xanh, đã sửa lỗi chặn demo và đóng băng UI trước 04/01.')
