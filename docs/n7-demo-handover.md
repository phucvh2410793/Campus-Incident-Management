# N7 — Staff/manager: demo và bàn giao W10–W12

## Tài khoản và môi trường

API thật dùng các tài khoản seed: `admin@demo.invalid`, `handler@demo.invalid`,
`manager@demo.invalid`, `triage.manager@demo.invalid`. Lấy mật khẩu tương ứng từ
`.env`; seed manager thuộc **Điện và an toàn**, handler thuộc **Cơ sở vật chất**.
Không dùng email mock để đăng nhập API thật.

Kịch bản dự phòng: trên Vite/Compose dev, tại `/login` chọn **Demo offline (dữ liệu giả)**,
chọn vai trò trong danh sách rồi đăng nhập không mật khẩu. Bản production build không
có mục này. Không coi dữ liệu mock là dữ liệu được lưu trong DB thật.

## Demo chung N6 + N7

1. Reporter gửi báo cáo có câu trả lời unknown để vào triage queue, hoặc dùng ba form MVP.
2. Admin/manager đúng phạm vi xem hàng đợi và chi tiết. Admin triage sang CSVC,
   đặt priority có lý do, rồi phân công **Demo Handler** lấy từ danh sách backend.
3. Handler đăng nhập, chỉ thấy việc trong quyền; acknowledge để sang in_progress,
   ghi một comment public và một ghi chú internal.
4. Handler nhập resolution để resolved. Admin/manager nghiệm thu và close; reopen
   cần lý do. Reporter làm mới để xem cùng trạng thái và chỉ history public.
5. Tạo cập nhật đồng thời để kiểm tra 409: form staff giữ resolution/reason,
   tải version mới, cho phép xác nhận lại. Backend quyết định quyền, không chỉ UI.
6. Dashboard **Automation và thông báo** hiển thị event/thông báo trong phạm vi quyền.
   Chỉ admin thấy nút retry cho event failed; lý do tối thiểu 5 ký tự, có audit.
   Notification uncertain cần kiểm tra thủ công; UI này không tự gửi lại.

## API dùng cho trình duyệt

- `GET /api/v1/staff/handlers?department_id=...`: admin/manager; manager chỉ bộ phận mình.
- `GET /api/v1/automation/outbox` và `/notifications`: admin/manager, giới hạn 100 bản
  gần nhất theo quyền. Không trả raw payload, lease token, bearer hoặc email người nhận.
- `POST /api/v1/automation/outbox/{id}/retry`: admin, chỉ failed; 202 khi nhận lại,
  409 nếu trạng thái đã đổi; lưu lý do đã che secrets vào audit.
- `/internal/*` vẫn dành cho service n8n. Không đặt service bearer trong frontend.

## Reset và dựng demo

**Đặt lại demo** chỉ hiện ở nguồn mock; reset incident/history/comments/outbox và bộ lọc.
Hai frontend mock chạy trong memory riêng: để demo xuyên hai frontend, dùng API/DB thật.

Muốn DB demo sạch, tạo `.env` rồi chạy Compose project riêng khi các cổng đang trống:

```powershell
docker compose -p cim-ui-demo up --build -d --wait
docker compose -p cim-ui-demo --profile demo run --rm seed-demo
```

Để reset riêng project demo bỏ đi: `docker compose -p cim-ui-demo down -v`, sau đó
chạy lại các lệnh trên. `-v` xóa volume demo; không thực hiện với project dữ liệu chính.

## Câu hỏi kiến trúc

- **Ai quyết định quyền và version?** Backend kiểm role/department/assignment và OCC;
  UI chỉ ẩn thao tác không phù hợp, hiển thị lỗi và giữ dữ liệu nhập.
- **Vì sao không gọi internal trực tiếp?** Service token không thuộc browser. API
  operator dùng user session và scope, retry ghi audit.
- **Khi n8n tắt?** Incident và outbox vẫn được ghi; UI hiển thị trạng thái chờ/lỗi.
- **Vì sao không tự retry uncertain?** Có thể thư đã đến người nhận; phải xác minh trước.

## Kết quả N7-W10, N7-W11, N7-W12 ngày 06/12/2026

Đã nghiệm thu trên trình duyệt với FastAPI/PostgreSQL thật:
triage → assign → handler acknowledge → public/internal comment → resolve → close →
reopen; queue/detail/history và reporter đọc cùng hồ sơ. Nội dung internal không xuất
hiện trong reporter history. Handler không có nút close/reopen; API vẫn kiểm tra quyền.

Đã tạo xung đột version thật giữa reporter/staff: form resolution được giữ, UI tải bản
mới rồi xác nhận lại thành công. Event failed giả lập trong DB demo được hiển thị trên
dashboard; admin retry có lý do đưa event về pending, attempt_count=0, audit được lưu.
Dashboard sau làm mới khớp ba báo cáo trong DB. Offline login/reset và viewport 390px
không tràn ngang đã kiểm tra riêng.

Các test W10–W12 chạy bằng mock/fetch giả lập; chúng là regression adapter, không thay
thế nghiệm thu trình duyệt/DB thật ở trên. Test backend bổ sung kiểm tra scope,
401/403/409/422, che secrets, audit và danh sách handler thật. Chạy toàn bộ regression
và build/lint trước khi merge. Warning React của nền chung còn được liệt kê bởi lint.

![Staff giữ resolution khi gặp 409 thật](images/n7-conflict-acceptance.jpg)
![Automation sau retry bằng admin thật](images/n7-automation-acceptance.jpg)

Đóng băng UI theo phạm vi W12 sau khi merge cả N6 và N7; chỉ nhận sửa lỗi chặn demo.


Regression cuối: 684 test backend pass (16 warning deprecation), Ruff pass. Cả hai
nhánh có build/lint pass; các script frontend được chạy lại sau sửa lỗi. Kiểm tra
merge-file từ base chung `4999d77` cho các file thay đổi chung không có textual
conflict sau chuẩn hóa LF. Đây không bảo đảm không conflict nếu main tiếp tục thay đổi.


Kiểm tra Compose cuối: project tách biệt `cim-ui-n7` dựng sạch và healthy. Qua
frontend proxy đã đăng nhập thật, tạo/đọc incident, kiểm reporter bị 403 ở automation,
admin xem outbox và truy vấn handler thật. Native browser E2E ở trên và smoke Compose
được ghi nhận riêng. Project kiểm thử đã được dọn, không thay dữ liệu chính.
