# N6 — Reporter: hướng dẫn demo và bàn giao W10–W12

## Đăng nhập

- **Đường chính — API thật:** mở `/login`, giữ **API thật**, dùng `reporter@demo.invalid` và mật khẩu
  `CIM_DEMO_REPORTER_PASSWORD` từ `.env`. Chạy seed tài khoản trước theo `docs/development.md`.
- **Đường dự phòng:** ở Vite/Compose dev, chọn **Demo offline (dữ liệu giả)** và tài
  khoản reporter trong danh sách. Không cần mật khẩu; dữ liệu không được ghi vào DB.
  Bản production build không có mục đăng nhập demo này.
- Sau khi tải lại toàn bộ trang cần đăng nhập lại vì bearer token chỉ giữ trong memory.

## Thao tác reporter

1. Chọn **Tạo báo cáo**, chọn rò nước, nguy hiểm điện hoặc phishing.
2. Điền tiêu đề, vị trí, mô tả và các câu trả lời. Với điện, làm theo cảnh báo an toàn;
   với phishing, không nhập mật khẩu/OTP hay thông tin bí mật.
3. Kiểm tra trước khi gửi. Chọn tối đa 5 PDF/PNG/JPEG, mỗi file tối đa 10 MiB.
4. Gửi một lần; hệ thống tạo incident rồi upload từng file theo version mới nhất.
   Nếu một file lỗi, incident vẫn được giữ và UI chỉ rõ file lỗi. Mở lại báo cáo để bổ sung file.
5. Mở dòng báo cáo bằng chuột hoặc Enter/Space. Tab **Cập nhật & Lịch sử** hiển thị
   nội dung public; reporter không thấy ghi chú internal. Có thể bổ sung khi trạng thái cho phép.
6. Với lỗi 409, nội dung đã nhập được giữ. Bấm **Tải lại phiên bản mới nhất**, kiểm
   tra và gửi lại. Với 401, đăng xuất rồi đăng nhập lại; không chuyển sang mock để giả vờ lưu thật.

## Reset dữ liệu và ba tình huống

- Tình huống 1: rò nước gần thiết bị điện.
- Tình huống 2: nguy hiểm điện có khói/tia lửa.
- Tình huống 3: phishing yêu cầu cung cấp thông tin.

Trong **Demo offline**, bấm **Đặt lại demo** để trở về baseline, đóng drawer và xóa bộ
lọc. Thao tác này không reset DB thật. Ba tình huống, payload và bằng chứng giả nằm
trong `src/mocks/reporter-demo-scenarios.ts`; chạy `npm run test:n6:w11` để kiểm
tra tạo → upload → bổ sung cho cả ba tình huống và reset lại baseline.

Khi cần dựng DB demo sạch, dùng Compose project riêng `cim-ui-demo` trên máy không
có stack khác chiếm cổng. Tạo `.env` bằng script init-env, rồi:

```powershell
docker compose -p cim-ui-demo up --build -d --wait
docker compose -p cim-ui-demo --profile demo run --rm seed-demo
```

Chỉ để reset project demo bỏ đi này, dùng `docker compose -p cim-ui-demo down -v`,
rồi chạy lại hai lệnh trên. Lệnh có `-v` xóa dữ liệu project demo; không dùng với project chính.

## Minh họa Luồng Màn hình

Đăng nhập → chọn loại → nhập thông tin → kiểm tra/tệp → gửi → danh sách → chi tiết
→ bổ sung → tải lại version/history. Nhánh file lỗi giữ incident và cho phép bổ sung.

## Nghiệm thu ngày 06/12/2026

- N6-W10: cả ba form đã gửi qua trình duyệt tới FastAPI/PostgreSQL thật.
- Rò nước đi xuyên N6 → triage/assignment/handler ở N7 → resolved/closed/reopen.
- Upload PDF hợp lệ và PDF sai chữ ký trong cùng báo cáo: UI báo thành công một phần,
  incident tồn tại, một evidence được lưu.
- Bổ sung thông tin và history public đã kiểm tra trên DB thật. Nội dung bổ sung,
  kết quả xử lý và comment public hiển thị bằng React text, không chèn HTML.
- Hai người cập nhật cùng hồ sơ: reporter nhận 409, giữ text, tải lại rồi gửi lại thành công.
- Thu hồi session trong DB: UI hiển thị lỗi phiên hết hạn. Offline login/reset đã thử riêng.
- Viewport 390px: không tràn ngang; Enter mở drawer. Kiểm tra desktop và mobile
  dùng dữ liệu giả nghiệm thu, không có tài khoản/mật khẩu trong ảnh.
- N6-W11: hướng dẫn, reset ba tình huống, ảnh và đường dự phòng có trong bản bàn giao.
- N6-W12: tất cả script test frontend, build và lint được chạy lại. Lint còn warning
  React đã có từ nền chung; không có lỗi build. Test adapter chạy mock/fetch giả lập;
  kết quả trình duyệt/DB thật ở trên được nghiệm thu riêng, không gọi test mock là E2E thật.

![Reporter với lịch sử công khai](../docs/images/n6-reporter-acceptance.jpg)
![Báo cáo thành công nhưng một file lỗi](../docs/images/n6-partial-upload.jpg)
![Reporter ở màn hình 390px](../docs/images/n6-mobile-acceptance.jpg)


Kiểm tra Compose cuối: project tách biệt `cim-ui-n6` dựng sạch, migration/seed và
health check đạt. Qua proxy frontend đã kiểm tra cả ba category: tạo 201, replay
cùng key trả 200, upload PDF, supplement và đọc lại version 3. Project kiểm thử đã
được dọn; dữ liệu chính không được dùng trong nghiệm thu.
