# N7: Tài liệu Demo Staff/Manager, Reset Dữ liệu & Bàn giao (W10–W12)

- **Phụ trách:** Nguyễn Nhật Quang (`N7` — Giao diện nhân viên & quản lý)
- **Phạm vi:** 100% Frontend (`frontend/src/modern/StaffWorkspace.tsx`, `frontend/src/api/staff-api-adapter.ts`, `frontend/src/api/demo-client.ts`, bộ kiểm thử `test-n7-w10.ts` → `test-n7-w12.ts`). Không chỉnh sửa backend.
- **Chuẩn giao diện:** Giữ nguyên kiến trúc modern UI (`evondevKit` / `ui-ux`), hỗ trợ bàn phím WAI-ARIA, nhãn Priority kèm SLA và responsive mobile ($\le 768$px).

---

## 1. Kết quả N7-W10: E2E Staff/Manager, T16 & Lỗi Quyền/Automation

Bộ test tự động: `npm --prefix frontend run test:n7:w10`

| Hạng mục kiểm thử | Kịch bản chính | Kết quả |
| --- | --- | --- |
| Vòng đời Staff/Manager | Hàng đợi → Triage → Assign → Acknowledge → Comment (public/internal) → Resolve → Close → Reopen | Đạt |
| Đồng bộ UI / DB / Timeline | Trạng thái và `version` trên Queue, Detail và sự kiện mới nhất của Timeline trùng khớp 100% | Đạt |
| Ca **T16** (Xung đột đồng thời) | 2 staff cùng chuyển trạng thái trên cùng `expected_version`; người thứ 2 nhận `409 version_conflict`, dữ liệu form được bảo lưu và tải lại đúng bản mới nhất | Đạt |
| Lỗi quyền (**T07 / T08 / T09**) | Reporter bị `403` vào hàng đợi/outbox; Handler bị `403` khi tự đóng sự cố; Manager khác bộ phận bị `403` | Đạt |
| Lỗi Automation (**T14 / T15**) | Chặn quyền/validation sai khi retry sự kiện Outbox lỗi (`failed`), Admin/Manager retry kèm lý do chuyển về `pending` và `attempt_count = 0` | Đạt |

---

## 2. Kịch bản Demo Trọn Luồng N6 + N7 (N7-W11)

Bộ test tự động: `npm --prefix frontend run test:n7:w11`

### 2.1 Tài khoản sử dụng khi demo
- **Reporter (N6):** `reporter@demo.invalid` (hoặc `tuan.lm@usth.edu.vn` ở chế độ Mock)
- **Trưởng bộ phận CSVC (N7):** `duc.h@usth.edu.vn` (Manager)
- **Kỹ thuật viên CSVC (N7):** `nam.pv@usth.edu.vn` (Handler)
- **Trưởng nhóm Triage (N7):** `triage@usth.edu.vn`
- **Quản trị viên (N7):** `admin@usth.edu.vn`

### 2.2 Thứ tự trình diễn (5 phút)
1. **N6 (Người báo):** Đăng nhập Reporter → Tạo sự cố *Rò nước gần thiết bị điện* → Đính kèm ảnh PNG/PDF → Xem danh sách báo cáo của tôi & timeline công khai.
2. **N7 (Tổng quan & Hàng đợi):** Đăng nhập Manager/Admin → Kiểm tra 4 thẻ số liệu Dashboard (*Tổng sự cố*, *Cần chú ý*, *Đang xử lý*, *Hoàn tất*) khớp số bản ghi trong hàng đợi.
3. **N7 (Phân loại & Phân công):** Mở sự cố chờ Triage → Phân loại bộ phận & ấn định Priority (`P1 - Khẩn cấp (SLA: 15 phút)`) → Phân công cho kỹ thuật viên.
4. **N7 (Tiếp nhận & Xử lý):** Đăng nhập Handler → Bấm *Xác nhận tiếp nhận xử lý* (`assigned → in_progress`, dừng đồng hồ SLA) → Gửi 1 trao đổi công khai + 1 ghi chú nội bộ → Hoàn tất xử lý kèm mô tả kết quả (`resolved`).
5. **N7 (Nghiệm thu, Đóng & Mở lại):** Đăng nhập Manager → Nghiệm thu và *Đóng hồ sơ* (`closed`) → Trình diễn *Mở lại sự cố* (`reopen`) có lý do audit.
6. **Xác nhận bảo mật (N6 kiểm tra lại):** Reporter chỉ thấy trao đổi công khai, tuyệt đối không thấy ghi chú nội bộ.

### 2.3 Quy trình Reset dữ liệu trước mỗi lượt demo
- **Chế độ Mock Adapter (dự phòng trên UI):** Bấm nút **Đặt lại demo** trên thanh tiêu đề của `StaffWorkspace` (hoặc gọi `demoClient.resetDemoData()`). Toàn bộ incidents, history, comments và automation outbox quay về đúng số liệu baseline ban đầu.
- **Chế độ API Thật (Docker Compose + PostgreSQL):**
  ```powershell
  docker compose down -v
  docker compose up --build -d --wait
  powershell -ExecutionPolicy Bypass -File scripts/verify-docker.ps1
  ```

---

## 3. Câu hỏi kiến trúc dự kiến khi bảo vệ

1. **Tại sao xử lý xung đột bằng `expected_version` (OCC 409) thay vì khóa bi quan (pessimistic lock)?**
   - Người dùng web có thể mở màn hình chi tiết hàng phút. Optimistic Concurrency Control giúp không giữ lock DB lâu, backend kiểm tra `expected_version`, nếu lệch trả HTTP `409 version_conflict`. Frontend tự động tải lại phiên bản mới nhất nhưng **bảo lưu 100% nội dung form đang nhập** để nhân viên chỉ cần xác nhận lại.
2. **Ẩn nút trên giao diện có đủ để bảo mật phân quyền không?**
   - Không. UI chỉ ẩn/hiện nút để tối ưu UX; mọi endpoint backend đều kiểm tra RBAC và phạm vi bộ phận độc lập. Nếu client gửi request trái phép sẽ nhận `403 Forbidden`, và giao diện đã có banner xử lý rõ ràng.
3. **Tại sao tách `StaffApiAdapter` hỗ trợ 2 chế độ `real` và `mock`?**
   - Adapter Pattern tách biệt hoàn toàn UI (`StaffWorkspace`) khỏi nguồn dữ liệu, giúp frontend phát triển song song với backend N1–N5 từ tuần đầu và có ngay chế độ dự phòng khi mạng/Docker gặp sự cố lúc trình diễn.
4. **Đồng hồ SLA tiếp nhận được tính như thế nào?**
   - Bắt đầu từ `reported_at` và chỉ dừng tại `acknowledged_at` (khi nhân viên xác nhận tiếp nhận), không dừng ở `assigned_at`. Nhãn ưu tiên hiển thị đầy đủ chữ + thời gian SLA (`P1: 15 phút`, `P2: 2 giờ`, `P3: 8 giờ`) và `aria-label`, không chỉ dựa vào màu sắc.
5. **Nếu n8n hoặc email lỗi giữa chừng thì giao diện Staff xử lý ra sao?**
   - Sự cố vẫn được lưu an toàn trong PostgreSQL cùng bản ghi Outbox (Transactional Outbox). Admin/Manager thấy sự kiện lỗi ở trạng thái `failed` và có thể thao tác Retry thủ công kèm lý do kiểm toán (audit reason).

---

## 4. Kịch bản dự phòng khi Demo (Fallback Playbook)

| Sự cố phát sinh khi demo | Cách xử lý nhanh trong 5 giây |
| --- | --- |
| Backend/Docker chưa khởi động kịp hoặc mất kết nối | Bấm nút **Nguồn: API Thật (DB)** trên góc phải màn hình để chuyển sang **Nguồn: Mock Adapter**, sau đó bấm **Đặt lại demo** để chạy trọn luồng bình thường. |
| Dữ liệu bị thay đổi lộn xộn sau lần chạy thử | Bấm **Đặt lại demo** (ở chế độ Mock) hoặc chạy reset volume Compose (ở chế độ Real). |
| Xảy ra lỗi `409 Conflict` khi 2 tab cùng thao tác | Trình diễn luôn đây là tính năng chống ghi đè **T16**: bản ghi tự làm mới version, nội dung đang gõ vẫn còn nguyên, bấm xác nhận lại là thành công. |
| Trình diễn trên màn hình nhỏ / máy chiếu hẹp | Giao diện đã tối ưu responsive $\le 768$px, drawer mở full `100vw`, thao tác hoàn toàn được bằng bàn phím (`Tab`, `Enter`, `Escape`, phím mũi tên chuyển tab). |

---

## 5. Kết quả N7-W12: Regression & Đóng băng UI (Trước 04/01/2027)

Bộ test tự động: `npm --prefix frontend run test:n7:w12`

### Các lỗi chặn demo đã phát hiện & khắc phục trước đóng băng UI:
1. **Lỗi hiển thị HTML thô `'<b>*</b>'`** tại nhãn *"Lý do thao tác"* trong `StaffWorkspace.tsx` → Đã sửa thành JSX `<b>*</b>`.
2. **Lỗi rơi thầm sang dữ liệu mock khi Real API trả lỗi 403/404** ở `getComments`, `getHistory`, `getAttachments` trong `staff-api-adapter.ts` → Đã sửa gọi `handleFetchError(res)` chuẩn xác và dọn sạch 5 cảnh báo `no-useless-catch`.
3. **Lỗi giữ drawer cũ (stale ID) khi chuyển đổi chế độ `real` ↔ `mock`** trong `StaffWorkspace.tsx` → Đã tự động đóng drawer (`setSelected(null)`) khi đổi nguồn dữ liệu và sửa cảnh báo `setState` đồng bộ trong `useEffect`.

### Xác nhận đóng băng UI (UI Freeze):
- `npm --prefix frontend run build` (`tsc -b && vite build`): **PASS**
- `npm --prefix frontend run lint` (`oxlint`): **0 errors**
- `npm --prefix frontend run test:n7:w8` → `test:n7:w12`: **100% PASS**
