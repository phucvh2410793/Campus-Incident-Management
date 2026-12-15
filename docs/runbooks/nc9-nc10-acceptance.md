# Kiểm thử bản nâng cấp Campus Incident Management

## Chuẩn bị

Chạy migration từ bản `main` trước khi ghép các nhánh nâng cấp. Chuỗi mới kết thúc ở `nc10_reporter_experience`. Nếu đã chạy migration của một nhánh thử nghiệm riêng, dùng database thử nghiệm mới để nghiệm thu bản ghép.

1. Chạy `alembic upgrade head` trong thư mục `backend`.
2. Seed tài khoản demo theo [hướng dẫn phát triển](../development.md), rồi chạy `python -m app.auth.seed_extension` để có nhân viên cho từng bộ phận demo. Lấy mật khẩu từ cấu hình môi trường.
3. Chạy backend và frontend bằng cấu hình API thật. Dùng PostgreSQL test riêng cho pytest.

## Luồng nghiệm thu

| Phần | Thao tác và kết quả |
| --- | --- |
| N1, N2, N7 | Administrator thêm danh mục và địa điểm từ trang quản trị. Reporter chọn được danh mục mới, gửi báo cáo với địa điểm đã biết hoặc chưa rõ. Nhân viên tìm thấy báo cáo theo danh mục và phạm vi được phép. Khi tắt danh mục, hồ sơ đã lưu vẫn giữ tên và lịch sử. |
| N4 | Dùng [runbook vòng đời](workflow-lifecycle.md) để đi từ phân công đến xử lý, đóng và mở lại. Dùng báo cáo khác để thử xung đột version và kiểm tra lịch sử. |
| N5 | Nhân viên gửi yêu cầu bổ sung. Reporter nhận một thông báo, mở đúng hồ sơ rồi đánh dấu đã đọc. Người báo trả lời, nhân viên nhận thông báo. Phần xem trước chỉ hiển thị lời nhắc và mã hồ sơ. |
| N6 | Trên màn hình điện thoại, chọn danh mục bằng bàn phím, lưu nháp, tải lại trang, kiểm tra dữ liệu khôi phục rồi gửi kèm ảnh. Thử trả lời yêu cầu bổ sung và xác nhận hoặc góp ý sau khi hồ sơ ở trạng thái đã giải quyết. |
| N1, N6 | Thử khôi phục phiên khi tải lại, đăng xuất, hết phiên và chuyển sang tài khoản khác. Nháp và inbox chỉ thuộc tài khoản tương ứng. |

## Lệnh kiểm tra

```text
backend:  alembic heads
backend:  python -m pytest -q
frontend: npm test
frontend: npm run test:n6:nc10
frontend: npm run test:n7:nc9
frontend: npm run build
```
