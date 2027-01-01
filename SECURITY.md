# Chính sách Bảo mật — Campus Incident Management

[English](SECURITY.en.md) · **Tiếng Việt**

Tài liệu này mô tả các biện pháp bảo mật hiện hành của hệ thống Campus Incident Management và quy trình báo cáo lỗ hổng.

## Kiểm soát bảo mật đã triển khai

- **Xác thực & Phiên đăng nhập:** Mật khẩu băm bằng Argon2 (`pwdlib[argon2]`), so sánh hằng thời gian để hạn chế timing oracle. Session token lưu dưới dạng băm SHA-256 trong PostgreSQL, cấp qua Bearer token kết hợp cookie `HttpOnly`, `SameSite=Lax` (và `Secure` ở production). Hỗ trợ đổi mật khẩu tự phục vụ kèm thu hồi các phiên cũ, và quản lý phiên cá nhân.
- **Phân quyền theo vai trò & phạm vi bản ghi (RBAC + Record Scope):** Kiểm tra quyền tập trung tại backend (`IncidentPolicy`, `DraftPolicy`, `InboxPolicy`). Các yêu cầu ngoài phạm vi trả về `404` để tránh rò rỉ sự tồn tại của hồ sơ. Ghi chú nội bộ bị tách biệt hoàn toàn khỏi người báo cáo.
- **Giới hạn tần suất (Rate Limiting):** Chặn brute-force theo cặp `(email, IP)` và password spraying theo IP trên `/api/v1/auth/login`; áp dụng giới hạn tần suất trên làm mới phiên, tạo báo cáo, tải tệp đính kèm, bình luận và bổ sung thông tin.
- **Bảo vệ tệp bằng chứng:** Lưu ngoài web root (`private_evidence`), không cung cấp URL công khai, kiểm tra chữ ký định dạng file (PNG, JPEG, WebP, PDF không chứa script/OpenAction), tự động gỡ bỏ EXIF/GPS metadata trên ảnh JPEG, tải xuống qua API xác thực với `Cache-Control: no-store`, `Content-Security-Policy: sandbox` và `X-Content-Type-Options: nosniff`.
- **Automation & Webhook nội bộ:** Mọi webhook gửi sang n8n được ký HMAC-SHA256 kèm kiểm tra mốc thời gian chống replay (`±5 phút`). Các endpoint `/internal/*` chỉ chấp nhận service bearer token (chặn user token bằng `403`) và bị reverse proxy Caddy chặn `404` từ ngoài Internet.
- **Triển khai & Log:** Reverse proxy production (`frontend/Caddyfile`) bật HTTPS tự động, HSTS, CSP, `X-Frame-Options: DENY`, `Permissions-Policy`, và giới hạn kích thước request body. Middleware log cấu trúc JSON tự động che các header nhạy cảm (`Authorization`, `Cookie`, `Set-Cookie`).

## Quy tắc vận hành bắt buộc

- Không commit `.env`, mật khẩu, token, `N8N_ENCRYPTION_KEY`, hoặc bằng chứng thật của người dùng lên Git.
- Chỉ dùng `compose.yaml` cho localhost; môi trường công khai bắt buộc dùng `compose.yaml` kết hợp `compose.production.yaml` theo [runbook production](docs/runbooks/production.md).
- Giữ giao diện quản trị n8n ở loopback (`127.0.0.1:5678`) và chỉ truy cập qua SSH port forwarding.
- Không yêu cầu người dùng nhập mật khẩu thật hay mã OTP vào nội dung báo cáo sự cố.

## Báo cáo lỗ hổng bảo mật

Nếu phát hiện vấn đề bảo mật, vui lòng báo trực tiếp cho quản trị vận hành / trưởng nhóm phát triển qua kênh nội bộ đã thống nhất. Không đăng tải token, bằng chứng nhạy cảm hoặc mã khai thác lên issue công khai.
