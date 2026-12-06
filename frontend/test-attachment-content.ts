import assert from 'node:assert/strict'
import { fetchAttachmentContent } from './src/api/attachment-content.ts'

const originalFetch = globalThis.fetch
try {
  let calls = 0
  globalThis.fetch = async (input, options) => {
    calls++
    assert.equal(input, '/api/v1/incidents/incident-1/attachments/file-1/download')
    assert.equal(new Headers(options?.headers).get('Authorization'), 'Bearer private-test-token')
    assert.equal(options?.cache, 'no-store')
    return new Response(new Uint8Array([137, 80, 78, 71]), { headers: { 'Content-Type': 'image/png' } })
  }
  const blob = await fetchAttachmentContent('incident-1', { id: 'file-1' }, 'private-test-token')
  assert.equal(blob.type, 'image/png')
  assert.equal(blob.size, 4)
  await assert.rejects(fetchAttachmentContent('incident-1', { id: 'file-1' }, 'mock-bearer-demo'), /offline/)
  assert.equal(calls, 1)
  for (const status of [401, 403, 404, 500]) {
    globalThis.fetch = async () => new Response('', { status })
    await assert.rejects(fetchAttachmentContent('incident-1', { id: 'file-1' }, 'private-test-token'))
  }
  globalThis.fetch = async () => new Response('<html>Error</html>', { headers: { 'Content-Type': 'text/html' } })
  await assert.rejects(fetchAttachmentContent('incident-1', { id: 'file-1' }, 'private-test-token'), /Định dạng/)
  console.log('PASS: authenticated attachment content, no-store, mock mode and error handling')
} finally {
  globalThis.fetch = originalFetch
}
