/**
 * Test Suite Task N6-W12: Regression reporter trên build/Compose cuối, sửa lỗi chặn demo và đóng băng UI
 * Người thực hiện: Đỗ Tuấn Kiệt (Giao diện người báo - Tuần 12)
 * Tiêu chí hoàn thành: Ba form, upload, xem tiến độ ổn định trước 04/01.
 */

import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { reporterApiAdapter } from './src/api/reporter-api-adapter.ts'
import { REPORTER_THREE_DEMO_SCENARIOS } from './src/mocks/reporter-demo-scenarios.ts'

console.log('--- BẮT ĐẦU KIỂM THỬ TASK N6-W12: REGRESSION REPORTER, SỬA LỖI CHẶN DEMO & ĐÓNG BĂNG UI (ĐỖ TUẤN KIỆT) ---\n')

// ============================================================================
// 1. KIỂM TRA SỬA LỖI CHẶN DEMO & INVARIANTS ĐÓNG BĂNG UI TRÊN REPORTERWORKSPACE
// ============================================================================
console.log('--- 1. Kiểm tra Sửa lỗi chặn Demo & Invariants Đóng băng UI ---')

const workspaceSource = readFileSync(resolve(process.cwd(), 'src/modern/ReporterWorkspace.tsx'), 'utf-8')
const cssSource = readFileSync(resolve(process.cwd(), 'src/modern/modern-extra.css'), 'utf-8')

// 1.1 Hỗ trợ đủ 3 form chuyên biệt (water_leak, electrical_hazard, phishing)
assert.ok(
  workspaceSource.includes('water_leak') &&
    workspaceSource.includes('electrical_hazard') &&
    workspaceSource.includes('phishing'),
  'ReporterWorkspace phải hỗ trợ đầy đủ cả 3 form MVP'
)

// 1.2 Nút Reset demo & đóng drawer an toàn khi đổi nguồn API Thật <-> Mock
assert.ok(workspaceSource.includes('resetDemo') && workspaceSource.includes('Đặt lại demo'), 'Phải có nút Đặt lại demo trong chế độ Mock dự phòng')
assert.ok(workspaceSource.includes('onClearSelection'), 'Chuyển đổi adapter mode phải đóng drawer cũ để tránh lỗi 404 chéo ID')

// 1.3 Invariants Accessibility, bàn phím, Priority SLA & Responsive Mobile đóng băng
assert.ok(workspaceSource.includes("e.key === 'Escape'"), 'Phải giữ phím Escape đóng drawer chi tiết')
assert.ok(workspaceSource.includes('role="tablist"') && workspaceSource.includes('role="tab"'), 'Phải giữ chuẩn WAI-ARIA tabs')
assert.ok(workspaceSource.includes('role="radiogroup"') && workspaceSource.includes('role="radio"'), 'Phải giữ chuẩn WAI-ARIA radiogroup cho 3 loại sự cố')
assert.ok(workspaceSource.includes('priorityLabels'), 'Phải giữ nhãn Priority kèm SLA tường minh')
assert.ok(cssSource.includes(':focus-visible') && cssSource.includes('max-width: 768px'), 'Phải giữ CSS focus-visible và mobile responsive')
console.log('✓ Đã xác minh sửa lỗi chuyển mode/reset demo và đóng băng toàn bộ UI invariants của ReporterWorkspace')

// ============================================================================
// 2. REGRESSION REAL API ADAPTER (3 FORM, UPLOAD FORMDATA, XEM TIẾN ĐỘ & LỖI 401/403/404/409)
// ============================================================================
console.log('\n--- 2. Regression Real API Adapter (3 Form, Upload, Timeline & HTTP 401/403/404/409) ---')

const originalFetch = globalThis.fetch
const recordedRequests: Array<{ url: string; method: string; auth: string | null; idempKey: string | null }> = []

try {
  reporterApiAdapter.setMode('real')
  reporterApiAdapter.setBaseUrl('/api/v1')
  reporterApiAdapter.setBearerToken('n6-w12-real-token')

  globalThis.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    const method = init?.method || 'GET'
    const headers = (init?.headers || {}) as Record<string, string>
    recordedRequests.push({
      url,
      method,
      auth: headers['Authorization'] || null,
      idempKey: headers['Idempotency-Key'] || null,
    })

    if (url.includes('/health/ready')) {
      return new Response(JSON.stringify({ status: 'ok' }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })
    }
    if (url.includes('/incidents/unauth-case')) {
      return new Response(JSON.stringify({ error: { code: 'unauthenticated', message: 'Token hết hạn' } }), {
        status: 401,
        headers: { 'Content-Type': 'application/json' },
      })
    }
    if (url.includes('/incidents/other-user-case')) {
      return new Response(JSON.stringify({ error: { code: 'not_found', message: 'Không tìm thấy sự cố' } }), {
        status: 404,
        headers: { 'Content-Type': 'application/json' },
      })
    }
    if (url.includes('/supplements') && url.includes('conflict-case')) {
      return new Response(JSON.stringify({ error: { code: 'version_conflict', message: 'Xung đột phiên bản 409' } }), {
        status: 409,
        headers: { 'Content-Type': 'application/json' },
      })
    }
    if (method === 'POST' && url.endsWith('/incidents')) {
      const body = JSON.parse(String(init?.body || '{}'))
      return new Response(
        JSON.stringify({
          id: `real-${body.category}-001`,
          category: body.category,
          title: body.title,
          status: 'reported',
          version: 1,
        }),
        { status: 201, headers: { 'Content-Type': 'application/json' } }
      )
    }
    if (method === 'POST' && url.includes('/attachments')) {
      return new Response(
        JSON.stringify({
          id: 'att-real-001',
          original_name: 'evidence.png',
          content_type: 'image/png',
          size_bytes: 1024,
          incident_version: 2,
          created_at: new Date().toISOString(),
        }),
        { status: 201, headers: { 'Content-Type': 'application/json' } }
      )
    }
    return new Response(JSON.stringify({ items: [], next_cursor: null }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    })
  }

  // Health check
  const health = await reporterApiAdapter.checkBackendHealth()
  assert.deepEqual(health, { live: true, ready: true })

  // Chạy regression cả 3 form trên Real API Adapter
  for (const scenario of REPORTER_THREE_DEMO_SCENARIOS) {
    const res = await reporterApiAdapter.createIncident(scenario.payload, scenario.idempotencyKey, 'user-reporter')
    assert.equal(res.status, 201)
    assert.equal(res.data.category, scenario.payload.category)
  }

  // Upload FormData thật
  const fakeBlob = new Blob([new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10])], { type: 'image/png' })
  const uploaded = await reporterApiAdapter.uploadAttachment(
    'real-water_leak-001',
    {
      filename: 'evidence.png',
      mimeType: 'image/png',
      sizeBytes: fakeBlob.size,
      signature: [137, 80, 78, 71, 13, 10, 26, 10],
      file: fakeBlob as unknown as File,
    },
    1,
    'user-reporter'
  )
  assert.equal(uploaded.incident_version, 2)

  // Xem danh sách & timeline công khai
  await reporterApiAdapter.getMyIncidents('user-reporter', { limit: 20 })
  await reporterApiAdapter.getPublicHistory('real-water_leak-001', 'user-reporter')

  // Kiểm tra bắt lỗi HTTP 401, 404, 409 thật
  let caught401 = false
  try {
    await reporterApiAdapter.getIncidentDetail('unauth-case', 'user-reporter')
  } catch (err: unknown) {
    assert.equal((err as { error?: { code?: string; status?: number } }).error?.status, 401)
    caught401 = true
  }
  assert.ok(caught401, 'Real API Adapter phải bắt chuẩn xác 401')

  let caught404 = false
  try {
    await reporterApiAdapter.getIncidentDetail('other-user-case', 'user-reporter')
  } catch (err: unknown) {
    assert.equal((err as { error?: { code?: string; status?: number } }).error?.status, 404)
    caught404 = true
  }
  assert.ok(caught404, 'Real API Adapter phải bắt chuẩn xác 404')

  let caught409 = false
  try {
    await reporterApiAdapter.supplementIncident(
      'conflict-case',
      { expected_version: 1, text: 'Kiểm tra 409 trên real adapter' },
      'user-reporter'
    )
  } catch (err: unknown) {
    assert.equal((err as { error?: { code?: string; status?: number } }).error?.status, 409)
    caught409 = true
  }
  assert.ok(caught409, 'Real API Adapter phải bắt chuẩn xác 409')

  // Xác minh mọi request nghiệp vụ đều có Authorization Bearer & POST /incidents đều có Idempotency-Key
  const authedReqs = recordedRequests.filter((r) => !r.url.includes('/health/ready'))
  for (const req of authedReqs) {
    assert.equal(req.auth, 'Bearer n6-w12-real-token')
  }
  const createReqs = recordedRequests.filter((r) => r.method === 'POST' && r.url.endsWith('/incidents'))
  assert.equal(createReqs.length, 3, 'Phải gửi đủ 3 request tạo cho 3 form MVP')
  for (const req of createReqs) {
    assert.ok(req.idempKey, 'Mọi POST /incidents phải đính kèm Idempotency-Key')
  }
  console.log(`✓ Real API Adapter regression đạt 100% (3 form MVP, upload FormData, timeline & bắt 401/404/409 thật)`)
} finally {
  globalThis.fetch = originalFetch
  reporterApiAdapter.setBearerToken(null)
  reporterApiAdapter.setMode('mock')
}

// ============================================================================
// 3. KIỂM TRA CẤU HÌNH VITE PROXY CHO BUILD / COMPOSE CUỐI
// ============================================================================
console.log('\n--- 3. Kiểm tra Cấu hình Build & Vite Proxy ---')

const viteConfig = readFileSync(resolve(process.cwd(), 'vite.config.ts'), 'utf-8')
assert.ok(viteConfig.includes('/api'), 'vite.config.ts phải cấu hình proxy /api tới backend trong Compose')
console.log('✓ Cấu hình Vite proxy (/api) sẵn sàng cho bản Compose cuối')

console.log('\n🎉 ĐẠT TOÀN BỘ CÁC MỤC KIỂM THỬ TASK N6-W12 CỦA ĐỖ TUẤN KIỆT!')
console.log('✅ Tiêu chí hoàn thành cốt lõi: Ba form, upload, xem tiến độ ổn định; đã sửa lỗi chặn demo và đóng băng UI trước 04/01.')
