import { Backpack, Droplets, FileText, GraduationCap, ShieldCheck, Sparkles, Wrench, Zap } from 'lucide-react'
import type { Status } from '../types/incident.ts'

export function errorText(error: unknown): string {
  const value = error as { error?: { message?: string }; message?: string }
  return value?.error?.message || value?.message || 'Không thể hoàn tất thao tác. Vui lòng thử lại.'
}

const HTML_ENTITY_MAP: Record<string, string> = {
  '&amp;': '&',
  '&lt;': '<',
  '&gt;': '>',
  '&quot;': '"',
  '&#x27;': "'",
  '&#39;': "'",
}

/** Decode server-escaped HTML entities safely before React renders them as plain text nodes. */
export function decodeHtmlEntities(value: string): string {
  return value.replace(/&(?:amp|lt|gt|quot|#x27|#39);/g, (entity) => HTML_ENTITY_MAP[entity] ?? entity)
}

const HISTORY_ACTION_LABELS: Record<string, string> = {
  'incident.created': 'Tạo báo cáo sự cố',
  'incident.reported': 'Tiếp nhận báo cáo',
  'incident.escalated': 'Cảnh báo quá hạn',
  'sla.escalated': 'Cảnh báo quá hạn',
  'incident.assigned': 'Phân công xử lý',
  'incident.status_changed': 'Cập nhật trạng thái',
  'incident.commented': 'Trao đổi / Ghi chú',
  'incident.supplemented': 'Bổ sung thông tin',
  'incident.information_requested': 'Yêu cầu bổ sung thông tin',
  'incident.information_replied': 'Người báo đã trả lời yêu cầu',
  'incident.resolution_confirmed': 'Người báo xác nhận đã khắc phục',
  'incident.resolution_disagreed': 'Người báo chưa đồng ý kết quả',
  'incident.location_corrected': 'Đính chính vị trí sự cố',
  'incident.manual_triage': 'Phân loại thủ công (Triage)',
  'incident.priority_changed': 'Điều chỉnh mức ưu tiên',
  'incident.disposition': 'Kết thúc hồ sơ (Trùng / Không hợp lệ)',
  'incident.attachment_uploaded': 'Tải lên tệp bằng chứng',
}

export function formatHistoryAction(action: string): string {
  const normalized = action.replace(/^incident_/, 'incident.')
  return HISTORY_ACTION_LABELS[normalized] || normalized.replace(/^incident\./, '').replace(/_/g, ' ')
}

export function displayInitials(name = ''): string {
  const words = name.replace(/\([^)]*\)/g, ' ').trim().split(/\s+/).filter(Boolean)
  return words.slice(-2).map(word => Array.from(word)[0]).join('').toLocaleUpperCase('vi-VN') || '?'
}

/** Format a local Date for `<input type="datetime-local">` max attribute without UTC offset bug. */
export function formatLocalDateTimeInput(date: Date = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

export function formatObservedInput(value: string): string {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  const [day, time] = formatLocalDateTimeInput(date).split('T')
  return `${day.split('-').reverse().join('/')} ${time}`
}

export function parseObservedInput(value: string): string | null {
  const parts = /^(\d{2})\/(\d{2})\/(\d{4})\s+(\d{2}):(\d{2})$/.exec(value.trim())
  if (!parts) return null
  const [, day, month, year, hour, minute] = parts
  const local = `${year}-${month}-${day}T${hour}:${minute}`
  const date = new Date(local)
  return Number.isNaN(date.getTime()) || formatLocalDateTimeInput(date) !== local || date > new Date()
    ? null
    : local
}

export const categoryInfo: Record<string, { label: string; icon: typeof Droplets; description: string }> = {
  water_leak: { label: 'Rò rỉ nước', icon: Droplets, description: 'Đường ống, ngập nước, khu vực trơn trượt' },
  electrical_hazard: { label: 'Nguy hiểm điện', icon: Zap, description: 'Dây điện, ổ cắm, khói hoặc tia lửa' },
  phishing: { label: 'Lừa đảo trực tuyến', icon: ShieldCheck, description: 'Email, tin nhắn hoặc đường dẫn giả mạo' },
  facility_damage: { label: 'Hư hỏng cơ sở vật chất', icon: Wrench, description: 'Thiết bị, phòng học và cơ sở vật chất' },
  sanitation: { label: 'Vệ sinh', icon: Sparkles, description: 'Khu vực cần vệ sinh' },
  lost_found: { label: 'Mất đồ / Nhặt được đồ', icon: Backpack, description: 'Đồ thất lạc trong khuôn viên' },
  student_service: { label: 'Dịch vụ sinh viên', icon: GraduationCap, description: 'Vấn đề với dịch vụ hỗ trợ sinh viên' },
  other_unknown: { label: 'Vấn đề khác / Chưa rõ', icon: FileText, description: 'Phản ánh khác, góp ý hoặc sự cố chưa xác định rõ nhóm' },
}

export const statusInfo: Record<Status, string> = {
  reported: 'Mới tiếp nhận',
  assigned: 'Đã phân công',
  in_progress: 'Đang xử lý',
  resolved: 'Đã giải quyết',
  closed: 'Đã đóng',
}

export const priorityLabels: Record<'p1' | 'p2' | 'p3', { text: string; sla: string }> = {
  p1: { text: 'P1 - Khẩn cấp', sla: '15 phút' },
  p2: { text: 'P2 - Cao', sla: '2 giờ' },
  p3: { text: 'P3 - Tiêu chuẩn', sla: '8 giờ' },
}

export const formatDate = (value: string | null | undefined) =>
  value
    ? new Intl.DateTimeFormat('vi-VN', {
        day: '2-digit',
        month: '2-digit',
        year: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
      }).format(new Date(value))
    : '—'

const severityLabels: Record<string, string> = { low: 'Thấp', medium: 'Trung bình', high: 'Cao', critical: 'Nghiêm trọng' }
export function formatSeverity(value: string | null | undefined): string {
  return value ? severityLabels[value] ?? 'Chưa đánh giá' : 'Chưa đánh giá'
}

const answerLabels: Record<string, string> = {
  yes: 'Có', no: 'Không', true: 'Có', false: 'Không', unknown: 'Chưa rõ',
  small: 'Nhỏ', medium: 'Trung bình', large: 'Lớn', none: 'Không có',
  email: 'Email', sms: 'Tin nhắn SMS', social: 'Mạng xã hội', other: 'Khác',
  clicked_link: 'Đã bấm liên kết', entered_credentials: 'Đã nhập thông tin đăng nhập',
}
export function formatIncidentAnswer(value: unknown): string {
  if (value == null || value === '') return '—'
  const text = String(value)
  return answerLabels[text] ?? text
}
