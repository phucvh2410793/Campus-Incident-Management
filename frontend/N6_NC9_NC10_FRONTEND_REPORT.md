# N6 (NC9–NC10): Báo cáo Frontend & Hướng dẫn Nghiệm thu UX Sinh viên

- **Phụ trách:** Đỗ Tuấn Kiệt (`N6` — Trải nghiệm báo cáo của sinh viên FE)
- **Phạm vi:** 100% trong thư mục `frontend/` (không chỉnh sửa backend và không sửa Staff UI).
- **Hệ thiết kế:** Đồng bộ hoàn toàn theo `evondevKit` (`ui-ux` flat modern UI, WAI-ARIA keyboard, mobile $\le 768$px, touch target $\ge 44$px).

---

## 1. Tổng hợp 4 hạng mục đã hoàn thành

| Mã task | Tuần | Nội dung chính | Kết quả kiểm thử |
| --- | --- | --- | --- |
| **N6-NC9-01** | W9 | Form chung có đường **"Vấn đề khác / Chưa rõ"** (`other_unknown`), **không tự chọn mặc định rò nước**, hỗ trợ mất thẻ (`student_service`), vệ sinh (`sanitation`), góp ý (`other_unknown`), lưu nháp local theo `userId` có thời hạn **TTL 24 giờ**, khôi phục sau refresh, xóa khi gửi / logout | **PASS** (`test:n6:nc9`) |
| **N6-NC9-02** | W9 | Ghép danh mục active (`/api/v1/catalog/categories`), tòa/khu vực/phòng (`/api/v1/catalog/locations`) hỗ trợ **không rõ / không áp dụng** (`unknown` / `not_applicable`), tạo/xem/list category mới giữ nguyên 3 loại cũ, giữ dữ liệu form khi lỗi validation (`422`) / session (`401`) / idempotency (`409`) | **PASS** (`test:n6:nc9`) |
| **N6-NC10-01** | W10 | Nối draft server N2 (`/api/v1/incidents/drafts/current`) kèm lần lưu gần nhất & xử lý xung đột `409 draft_conflict`, hiển thị & trả lời yêu cầu bổ sung N4, xác nhận / chưa đồng ý kết quả xử lý, Personal Inbox N5 (`/api/v1/inbox*`) với unread count, deep link `/incidents/:id` và trạng thái loading / empty / error + retry | **PASS** (`test:n6:nc10`) |
| **N6-NC10-02** | W10 | Nghiệm thu UX sinh viên cho luồng mở rộng: sinh viên biết rõ **Bộ phận phụ trách**, **Người đang xử lý** và có banner cảnh báo **khi nào cần bổ sung thông tin** ngay trên chi tiết hồ sơ; đảm bảo không mất nháp, không lộ dữ liệu chéo tài khoản | **PASS** (`test:n6:nc9` + `test:n6:nc10`) |

---

## 2. Chính sách Lưu nháp Local (TTL) & Đồng bộ Nháp Server

1. **Tự động lưu cục bộ (`local-draft-storage.ts`):**
   - Khóa lưu trữ tách biệt hoàn toàn theo `userId`: `cim_reporter_local_draft:<userId>`.
   - Thời hạn mặc định (**TTL**): **24 giờ** (`DEFAULT_LOCAL_DRAFT_TTL_MS`). Bản nháp hết hạn tự động bị xóa khi tải trang.
   - Không lưu tệp đính kèm nhị phân trong `localStorage` để đảm bảo bảo mật và giới hạn bộ nhớ.
   - **Khôi phục sau refresh (`F5`):** Nếu chưa có bản nháp trên server, form tự khôi phục toàn bộ nội dung từ bản nháp cục bộ của đúng người dùng đang đăng nhập.
   - **Tự động xóa:** Xóa ngay khi gửi báo cáo thành công (`submit`) hoặc khi đăng xuất (`demoClient.logout()`).
2. **Lưu nháp máy chủ (N2 Draft API):**
   - Bấm **Lưu nháp** để đồng bộ lên máy chủ (có mốc *"Lần lưu nháp máy chủ gần nhất · vN"*).
   - Nếu có thay đổi đồng thời từ phiên khác, server trả `409 draft_conflict` → giao diện hiện banner cảnh báo và nút **Tải bản nháp mới nhất**.

---

## 3. Luồng trải nghiệm sinh viên (3 bước + Hộp thư + Theo dõi)

1. **Bước 1 — Chọn nhóm phản ánh:** Không chọn sẵn bất kỳ mục nào (tránh gửi nhầm `water_leak`). Hiển thị đầy đủ các danh mục đang hoạt động từ API N1, gồm 3 nhóm cũ + các nhóm mở rộng (*Hư hỏng CSVC*, *Vệ sinh môi trường*, *Mất đồ*, *Dịch vụ sinh viên / Mất thẻ*, *Vấn đề khác / Chưa rõ*).
2. **Bước 2 — Vị trí & Câu hỏi chuyên biệt:** Hỗ trợ chọn từ danh mục vị trí (`known`), hoặc đánh dấu **Không rõ vị trí** (`unknown`) / **Không áp dụng** (`not_applicable`). Nếu gửi thất bại do lỗi `422`, `401` hoặc `409`, toàn bộ dữ liệu đang nhập vẫn được giữ nguyên.
3. **Bước 3 — Xem lại, đính kèm bằng chứng & gửi:** Đính kèm ảnh PNG/JPEG hoặc PDF ($\le 10$MB), tự động dùng `Idempotency-Key` chống gửi lặp.
4. **Theo dõi hồ sơ & Phản hồi (`ReporterDetail`):**
   - Hiển thị rõ **Bộ phận phụ trách** và **Người đang xử lý**.
   - Khi có yêu cầu bổ sung từ nhân viên, hiện banner cảnh báo nổi bật kèm nút **Trả lời yêu cầu bổ sung** chuyển thẳng sang tab cập nhật.
   - Khi sự cố ở trạng thái `resolved`, sinh viên chọn **Xác nhận đã khắc phục** hoặc **Chưa đồng ý kết quả** (bắt buộc nhập lý do $\ge 5$ ký tự).
5. **Hộp thư thông báo (`ReporterInbox`):** Hiển thị số chưa đọc trên thanh điều hướng, lọc *Tất cả / Chưa đọc*, đánh dấu đã đọc và bấm thông báo mở thẳng deep link `/incidents/:id`.

---

## 4. Kết quả kiểm thử tự động & đóng băng giao diện

Trên Chrome mobile, người báo lưu nháp, tải lại trang và tiếp tục nhập bằng bàn phím. Gửi nháp kèm ảnh qua API thật, rồi gửi lại đúng request, trả về cùng ID báo cáo. Nháp đã gửi biến mất khỏi máy chủ. Người báo mở yêu cầu bổ sung từ inbox, trả lời và xác nhận kết quả sau khi nhân viên xử lý.
- `npm --prefix frontend run test:n6:nc9`: **100% PASS**
- `npm --prefix frontend run test:n6:nc10`: **100% PASS**
- `npm --prefix frontend test`: **100% PASS**
- `npm --prefix frontend run lint`: **0 errors**
- `npm --prefix frontend run build`: **PASS**
