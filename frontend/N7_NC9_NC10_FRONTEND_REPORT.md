# N7 (NC9–NC10): Báo cáo Quản trị, Điều phối, Dashboard & Nghiệm thu Frontend

- **Phụ trách:** Nguyễn Nhật Quang (`N7` — Quản trị và điều phối trên web FE)
- **Phạm vi:** 100% trong thư mục `frontend/` (không chỉnh sửa backend và không sửa form reporter N6).
- **Hệ thiết kế:** Đồng bộ hoàn toàn theo `evondevKit` (`ui-ux` flat modern UI, WAI-ARIA keyboard, responsive mobile $\le 768$px).

---

## 1. Tổng hợp 4 hạng mục đã hoàn thành

| Mã task | Tuần | Nội dung chính | Kết quả kiểm thử |
| --- | --- | --- | --- |
| **N7-NC9-01** | W9 | Khung điều hướng quản trị `user`/`department`/`category`/`location` theo quyền; hàng chờ **chưa phân loại**, **cần bổ sung**, **quá hạn**, **chưa được giao**; bộ lọc `category`/`department`/`handler`/`priority`/`date` kèm loading/empty/error và thao tác bàn phím | **PASS** (`test:n7:nc10`) |
| **N7-NC9-02** | W9 | Nối thêm/sửa/disable `category`, `department`, `location`, `user` theo API N1; nối hàng đợi chung & bộ lọc API N2/N3; hiển thị rõ lỗi quyền `403`, ràng buộc phụ thuộc `409 dependency_in_use` và kết quả disable | **PASS** (`test:n7:nc9`) |
| **N7-NC10-01** | W10 | Nối **yêu cầu bổ sung** (`/info-requests`), **phản hồi**, **đính chính vị trí** (`/location-correction`), **xác nhận/reopen** theo N4; hiển thị **người đang chờ hành động**, **lý do phân loại / triage** và **hạn SLA tiếp nhận** theo N3; thêm **Hộp thư Staff N5** (`/staff/inbox` + deep link `/staff/incidents/:id`); Dashboard đếm đúng theo scope và ghi rõ kỳ dữ liệu (không dùng số giả khi chọn API thật) | **PASS** (`test:n7:nc10`) |
| **N7-NC10-02** | W10 | Nghiệm thu toàn luồng quản trị → tiếp nhận → bổ sung → đính chính vị trí → xử lý → đóng/mở lại; kiểm thử desktop/mobile, lọc, deep link và quyền sau chuyển bộ phận | **PASS** (`test:n7:nc9` + `test:n7:nc10`) |

---

## 2. Hướng dẫn Quản trị, Điều phối & Dashboard (`evondevKit`)

### 2.1 Quản trị danh mục & người dùng (`/admin`, chỉ `administrator`)
- Quản trị 4 tab chuẩn WAI-ARIA: **Danh mục sự cố**, **Bộ phận**, **Vị trí**, **Người dùng**.
- Thêm nhóm sự cố mới (ví dụ *Sự cố nhà xe*) hiển thị ngay trên form reporter mà không cần sửa code; khi vô hiệu hóa (`disable`), hồ sơ cũ vẫn đọc và tra cứu bình thường.
- Mọi thao tác sai quyền trả `403 Forbidden`; vô hiệu hóa bộ phận còn nhân sự/danh mục hoặc vị trí cha còn phòng con trả `409 dependency_in_use`; Admin không thể tự khóa chính mình (`409 cannot_demote_self`).

### 2.2 Hàng đợi điều phối & Bộ lọc (`/staff`)
- Hỗ trợ đủ 4 hàng chờ nghiệp vụ: **Hàng đợi chung (Chờ phân loại)** (`triage_required`), **Chờ người báo bổ sung** (`awaiting_information`), **Quá hạn tiếp nhận** (`overdue`), **Chưa giao nhân viên** (`unassigned`).
- Bộ lọc đầy đủ theo contract: **Danh mục** (bao gồm *"Vấn đề khác / Chưa rõ"*), **Trạng thái**, **Mức ưu tiên**, **Bộ phận** (chỉ Admin xem xuyên bộ phận; Manager/Handler lọc đúng scope), **Người xử lý**, **Từ ngày / Đến ngày (UTC)**.

### 2.3 Xử lý hồ sơ, Đính chính vị trí & Hộp thư Staff (`/staff/inbox`, `/staff/incidents/:id`)
- Trong `StaffDetail`, nhân viên/quản lý thấy ngay: **Người đang chờ hành động**, **Hạn SLA tiếp nhận**, **Lý do phân loại / Triage**, phản hồi bổ sung và trạng thái xác nhận của người báo.
- Hỗ trợ đầy đủ thao tác N4: **Yêu cầu bổ sung thông tin**, **Đính chính vị trí sự cố**, **Triage**, **Phân công / Chuyển giao**, **Tiếp nhận**, **Giải quyết**, **Đóng / Mở lại** và **Disposition** — bảo lưu 100% dữ liệu form khi gặp lỗi `409` hoặc `403`.
- **Hộp thư Staff (`/staff/inbox`)** hiển thị số thông báo chưa đọc trên sidebar, bấm thông báo mở thẳng deep link `/staff/incidents/:id` đúng hồ sơ trong phạm vi quyền.

### 2.4 Dashboard Tổng quan (`/staff/dashboard`)
- Ghi rõ **Kỳ dữ liệu: Toàn bộ hồ sơ đang mở trong phạm vi quyền hạn** và nguồn dữ liệu (**API Thật (DB)** hoặc **Mock Adapter**).
- Bốn chỉ số theo phạm vi quyền gồm **Chưa tiếp nhận**, **Chờ bổ sung**, **Quá hạn SLA** và **Đang xử lý / Hoàn tất**. Số chờ bổ sung lấy từ hàng đợi `awaiting_information`, gồm cả hồ sơ đã phân công còn yêu cầu mở.

---

## 3. Kiểm thử trên Chrome

Trên bản ghép dùng PostgreSQL, administrator lọc báo cáo mất thẻ, yêu cầu bổ sung và đính chính sang A2 bằng mã danh mục. Dashboard tăng số chờ bổ sung khi có yêu cầu mở và giảm sau khi reporter trả lời từ liên kết trong inbox. Ca nghiệm thu tiếp tục qua API triage và phân công, handler mở deep link trên Chrome mobile để tiếp nhận và xử lý, reporter xác nhận kết quả, rồi administrator đóng và mở lại qua API. Bộ test adapter kiểm thêm trường hợp hồ sơ `assigned`, xung đột `409` và quyền sau chuyển bộ phận.

---

## 4. Kết quả kiểm thử & build
- `npm --prefix frontend run test:n7:nc9`: **100% PASS**
- `npm --prefix frontend run test:n7:nc10`: **100% PASS**
- `npm --prefix frontend test`: **100% PASS**
- `npm --prefix frontend run lint`: **0 errors**
- `npm --prefix frontend run build`: **PASS**
