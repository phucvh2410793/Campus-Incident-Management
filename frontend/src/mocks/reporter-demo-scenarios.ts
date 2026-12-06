/**
 * Task N6-W11: Dữ liệu mẫu & Reset cho 3 tình huống MVP phía Người báo cáo (Đỗ Tuấn Kiệt)
 * 1. Rò nước gần thiết bị điện (water_leak)
 * 2. Nguy hiểm điện có khói/tia lửa (electrical_hazard)
 * 3. Email nghi phishing đã nhập mật khẩu (phishing)
 */

import type { CreateIncidentInput, MockAttachmentInput } from './n6-contract-mock-api.ts'
import { reporterApiAdapter } from '../api/reporter-api-adapter.ts'

export interface ReporterDemoScenario {
  id: 'scenario-water' | 'scenario-electric' | 'scenario-phishing'
  label: string
  idempotencyKey: string
  payload: CreateIncidentInput
  attachment: MockAttachmentInput
  supplementText: string
}

const PNG_MAGIC = [137, 80, 78, 71, 13, 10, 26, 10]
const JPEG_MAGIC = [255, 216, 255]
const PDF_MAGIC = [37, 80, 68, 70, 45] // %PDF-

const minutesAgoIso = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString()

export const REPORTER_THREE_DEMO_SCENARIOS: ReporterDemoScenario[] = [
  {
    id: 'scenario-water',
    label: 'Tình huống 1 · Rò nước gần thiết bị điện (Water Leak)',
    idempotencyKey: '66660001-0000-4000-8000-000000000001',
    payload: {
      category: 'water_leak',
      title: 'Rò nước từ đường ống trần sát tủ điện hành lang B2',
      description: 'Nước chảy thành dòng từ trần thạch cao xuống gần tủ điện tầng 2 tòa B, sàn rất trơn.',
      building: 'Tòa nhà B',
      location_detail: 'Hành lang tầng 2, sát phòng B204',
      observed_at: minutesAgoIso(45),
      answers: {
        leak_amount: 'large',
        near_electricity: 'yes',
        slip_risk: true,
      },
    },
    attachment: {
      filename: 'ro-nuoc-hanh-lang-b2.png',
      mimeType: 'image/png',
      sizeBytes: 185400,
      signature: PNG_MAGIC,
    },
    supplementText: 'Đã đặt biển cảnh báo tạm thời, nước vẫn tiếp tục nhỏ giọt xuống mép tủ điện.',
  },
  {
    id: 'scenario-electric',
    label: 'Tình huống 2 · Nguy hiểm điện có khói/tia lửa (Electrical Hazard)',
    idempotencyKey: '66660002-0000-4000-8000-000000000002',
    payload: {
      category: 'electrical_hazard',
      title: 'Ổ cắm phòng thí nghiệm A302 phát tia lửa và mùi khét',
      description: 'Khi cắm máy chiếu thì ổ cắm âm tường phát ra tiếng lách tách kèm tia lửa nhỏ và mùi nhựa cháy.',
      building: 'Tòa nhà A',
      location_detail: 'Phòng thí nghiệm A302, bàn giáo viên',
      observed_at: minutesAgoIso(30),
      answers: {
        exposed_wire: 'yes',
        smoke_or_sparks: 'yes',
        equipment: 'Ổ cắm âm tường khu vực bàn giảng viên',
      },
    },
    attachment: {
      filename: 'o-cam-chay-khet-a302.jpg',
      mimeType: 'image/jpeg',
      sizeBytes: 240120,
      signature: JPEG_MAGIC,
    },
    supplementText: 'Đã ngắt cầu dao nhánh phòng A302 và thông báo bảo vệ trực tầng 3.',
  },
  {
    id: 'scenario-phishing',
    label: 'Tình huống 3 · Email phishing đã tương tác (Phishing)',
    idempotencyKey: '66660003-0000-4000-8000-000000000003',
    payload: {
      category: 'phishing',
      title: 'Email giả mạo Phòng Đào tạo yêu cầu xác minh tài khoản USTH',
      description: 'Nhận email từ địa chỉ lạ mạo danh phòng Đào tạo kèm liên kết đăng nhập giả, người dùng đã lỡ nhập thông tin trên trang đó.',
      building: 'Trực tuyến / Hệ thống Email USTH',
      location_detail: 'Hộp thư sinh viên @usth.edu.vn',
      observed_at: minutesAgoIso(15),
      answers: {
        interaction: 'entered_information',
        channel: 'email',
        sender_text: 'dao-tao-verify@usth-portal-fake.example',
      },
    },
    attachment: {
      filename: 'bang-chung-email-phishing.pdf',
      mimeType: 'application/pdf',
      sizeBytes: 98400,
      signature: PDF_MAGIC,
    },
    supplementText: 'Đã đổi mật khẩu tài khoản chính thức và bật lại xác thực 2 lớp theo hướng dẫn IT.',
  },
]

/**
 * Reset toàn bộ dữ liệu người báo cáo về trạng thái sạch ban đầu
 */
export function resetReporterDemoState(): void {
  reporterApiAdapter.reset()
}
