import type { AttachmentSummary } from '../types/incident.ts'

export async function fetchAttachmentContent(
  incidentId: string,
  file: Pick<AttachmentSummary, 'id'>,
  token: string,
  signal?: AbortSignal,
): Promise<Blob> {
  if (!token || token.startsWith('mock-bearer-')) {
    throw new Error('Demo offline chỉ có thông tin tệp. Chọn API thật để xem nội dung.')
  }
  const response = await fetch(
    `/api/v1/incidents/${encodeURIComponent(incidentId)}/attachments/${encodeURIComponent(file.id)}/download`,
    { headers: { Authorization: `Bearer ${token}` }, cache: 'no-store', signal },
  )
  if (!response.ok) {
    throw new Error(response.status === 401
      ? 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.'
      : response.status === 403 || response.status === 404
        ? 'Tệp không còn tồn tại hoặc bạn không có quyền xem.'
        : 'Không thể tải nội dung tệp. Vui lòng thử lại.')
  }
  const blob = await response.blob()
  if (!['image/jpeg', 'image/png', 'image/webp', 'application/pdf'].includes(blob.type)) {
    throw new Error('Định dạng tệp không được hỗ trợ để xem trước.')
  }
  return blob
}
