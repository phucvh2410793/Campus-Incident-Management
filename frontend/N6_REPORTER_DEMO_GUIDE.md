# N6: Hướng dẫn thao tác Reporter, Dữ liệu Reset 3 Tình huống & Bàn giao (W10–W12)

- **Phụ trách:** Đỗ Tuấn Kiệt (`N6` — Giao diện người báo cáo)
- **Phạm vi:** 100% Frontend (`frontend/src/modern/ReporterWorkspace.tsx`, `frontend/src/api/reporter-api-adapter.ts`, `frontend/src/mocks/reporter-demo-scenarios.ts`, bộ kiểm thử `test-n6-w10.ts` → `test-n6-w12.ts`). Không chỉnh sửa backend.
- **Chuẩn giao diện:** Đồng bộ hoàn toàn theo hệ thiết kế modern UI (`evondevKit` / `ui-ux`), hỗ trợ bàn phím WAI-ARIA, nhãn Priority kèm SLA và responsive di động ($\le 768$px).

---

## 1. Hướng dẫn thao tác Người báo cáo (Reporter)

### Bước 1 — Đăng nhập & Chọn nguồn dữ liệu
1. Mở trình duyệt tại `http://localhost:5173/login`.
2. Đăng nhập bằng tài khoản người báo cáo:
   - **Đường chính (API Thật / Docker Compose):** `reporter@demo.invalid` (kèm mật khẩu seed của hệ thống).
   - **Đường dự phòng (Mock Adapter):** `tuan.lm@usth.edu.vn` sau khi bấm chuyển nút **Nguồn: Mock Adapter**.
3. Sau khi đăng nhập, hệ thống điều hướng về màn hình **Theo dõi sự cố của bạn** (`/reporter`).

### Bước 2 — Tạo báo cáo mới (3 bước chuẩn `evondevKit`)
1. Bấm nút **Báo cáo sự cố** (`/reporter/new`).
2. **Bước 1 (Chọn loại sự cố):** Chọn 1 trong 3 loại MVP bằng chuột hoặc bàn phím (`Tab` / `Enter` / `Space`):
   - *Rò rỉ nước* (`water_leak`)
   - *Nguy hiểm điện* (`electrical_hazard`) — có khung cảnh báo an toàn khẩn cấp
   - *Nghi ngờ Phishing* (`phishing`) — tự động kiểm tra chặn nhập mật khẩu / OTP thật
3. **Bước 2 (Điền thông tin & câu hỏi chuyên biệt):** Nhập tiêu đề, mô tả, tòa nhà, vị trí chi tiết và trả lời đầy đủ câu hỏi bắt buộc theo loại sự cố.
4. **Bước 3 (Xem lại, đính kèm bằng chứng & gửi):**
   - Kéo thả hoặc chọn tệp hợp lệ (`PNG`, `JPEG`, `PDF`, dung lượng $\le 10$MB).
   - Bấm **Gửi báo cáo**. Hệ thống tự gắn `Idempotency-Key` (UUID) chống gửi lặp và tải lên từng tệp theo đúng `expected_version`. Nếu một tệp lỗi, giao diện báo rõ lý do từng tệp và cho phép thử tải lại riêng tệp đó.

### Bước 3 — Xem tiến độ, Timeline công khai & Bổ sung thông tin
1. Từ danh sách **Báo cáo của tôi**, lọc theo trạng thái hoặc tìm theo tiêu đề/mã sự cố.
2. Nhấn vào dòng sự cố (hoặc `Tab` + `Enter`) để mở drawer chi tiết (`Escape` để đóng, phím mũi tên `←`/`→` để chuyển tab **Thông tin** và **Cập nhật**).
3. Xem nhãn mức độ ưu tiên tường minh kèm SLA (`P1 - Khẩn cấp (SLA: 15 phút)`, `P2 - Cao (SLA: 2 giờ)`, `P3 - Tiêu chuẩn (SLA: 8 giờ)`).
4. Trong tab **Cập nhật**, nhập nội dung bổ sung và bấm gửi. Nếu xảy ra xung đột phiên bản (`409 Version Conflict`), bấm **Tải lại phiên bản mới nhất** để đồng bộ UI với DB.

---

## 2. Dữ liệu Reset 3 Tình huống chuẩn Demo (N6-W11)

Định nghĩa sẵn trong `frontend/src/mocks/reporter-demo-scenarios.ts`:

| Tình huống | Loại sự cố | Dữ liệu mẫu chính | Tệp đính kèm mẫu | Kỳ vọng kiểm tra |
| --- | --- | --- | --- | --- |
| **Tình huống 1** | `water_leak` | Rò nước trần sát tủ điện hành lang B2 (`leak_amount=large`, `near_electricity=yes`, `slip_risk=true`) | `ro-nuoc-hanh-lang-b2.png` (PNG) | Tạo thành công `201`, upload tăng version `v1 → v2`, bổ sung tăng `v2 → v3` |
| **Tình huống 2** | `electrical_hazard` | Ổ cắm phòng A302 phát tia lửa và mùi khét (`exposed_wire=yes`, `smoke_or_sparks=yes`) | `o-cam-chay-khet-a302.jpg` (JPEG) | Hiển thị hướng dẫn an toàn khẩn cấp, upload ảnh JPEG chuẩn magic bytes |
| **Tình huống 3** | `phishing` | Email giả mạo Phòng Đào tạo (`interaction=entered_information`, `channel=email`) | `bang-chung-email-phishing.pdf` (PDF) | Chặn nội dung chứa mật khẩu thật, cho phép đính kèm PDF hợp lệ |

### Quy trình Reset dữ liệu
- **Đường dự phòng (Mock Adapter trên UI):** Bấm nút **Đặt lại demo** ngay cạnh nút **Nguồn: Mock Adapter** trên màn hình **Theo dõi sự cố của bạn** (hoặc chạy `demoClient.resetReporterDemoData()`).
- **Đường chính (Docker Compose + PostgreSQL):**
  ```powershell
  docker compose down -v
  docker compose up --build -d --wait
  powershell -ExecutionPolicy Bypass -File scripts/verify-docker.ps1
  ```

---

## 3. Minh họa Luồng Màn hình Đúng Bản Chạy (`evondevKit`)

```text
[ /login ] ──(Đăng nhập Reporter)──> [ /reporter · Theo dõi sự cố của bạn ]
                                        │  ├─ Thanh công cụ: Nguồn (API Thật / Mock) · Đặt lại demo · Báo cáo sự cố
                                        │  ├─ 3 thẻ KPI: Tổng báo cáo · Đang xử lý · Đã hoàn tất
                                        │  ├─ Bộ lọc trạng thái + Ô tìm kiếm
                                        │  └─ Danh sách báo cáo (nhãn Priority + SLA, hỗ trợ Enter/Space)
                                        │
                  ┌─────────────────────┴──────────────────────┐
                  ▼                                            ▼
 [ /reporter/new · Tạo báo cáo 3 bước ]        [ Drawer Chi tiết sự cố (Escape để đóng) ]
  1. Chọn loại (Water / Electric / Phishing)    ├─ Tab Thông tin: Vị trí, mô tả, câu hỏi, tệp đính kèm
  2. Điền form + Cảnh báo an toàn / Secret      └─ Tab Cập nhật: Timeline công khai + Form bổ sung (OCC 409)
  3. Đính kèm ảnh/PDF + Xác nhận (UUID Key)
```

---

## 4. Đường chính & Kịch bản Dự phòng khi Demo

| Tình huống khi trình diễn | Đường chính (API Thật) | Đường dự phòng (Mock Adapter) |
| --- | --- | --- |
| Tạo báo cáo & upload tệp | Gọi `POST /api/v1/incidents` + `POST /incidents/:id/attachments` | Chuyển nút **Nguồn: Mock Adapter**, tạo & upload ngay trên trình duyệt |
| Xung đột phiên bản (`409`) | Backend trả `409 version_conflict` → hiện banner + nút **Tải lại phiên bản mới nhất** | Giả lập trực tiếp bằng `test-n6-w10.ts` (T16 phần reporter) |
| Lỗi phiên (`401`) / File lỗi (`T17`) | Backend từ chối token hết hạn / file sai MIME hoặc quá 10MB | Mock adapter kiểm tra đầy đủ magic bytes PNG/JPEG/PDF, dung lượng 10MB và phiên 401 |

---

## 5. Kết quả Kiểm thử N6-W10 → N6-W12 & Đóng băng UI
- `npm --prefix frontend run test:n6:w10`: **PASS** (E2E tạo/xem/bổ sung/upload/lỗi phiên 401/lỗi file T17 + T16 phần reporter + đồng bộ UI/DB).
- `npm --prefix frontend run test:n6:w11`: **PASS** (Reset 3 tình huống MVP & xác minh tài liệu hướng dẫn).
- `npm --prefix frontend run test:n6:w12`: **PASS** (Regression 3 form, upload, xem tiến độ, Real API HTTP contract & đóng băng UI trước 04/01).
