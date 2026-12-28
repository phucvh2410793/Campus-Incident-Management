# Triển khai Campus Incident Management

Cấu hình này dành cho một máy chủ Docker Compose. Caddy phục vụ frontend đã build và chuyển `/api/v1/` đến backend cùng origin. Chỉ cổng web được công khai. PostgreSQL và backend nằm trong mạng Compose. Giao diện n8n chỉ mở ở loopback để quản trị qua SSH. Giữ một đầu mối vận hành và kênh báo sự cố dự phòng trong lúc triển khai.

## Dựng hệ thống

1. Dùng máy chủ với Compose 2.24.4 trở lên. Trỏ DNS của trường về máy chủ, mở cổng TCP 80/443 và cấp quyền Docker cho nhóm vận hành. Caddy dùng DNS đã cấu hình để xin và gia hạn chứng chỉ HTTPS. Kiểm tra dải `172.30.95.0/24` không trùng mạng đang dùng. Nếu cần đổi, thiết lập đồng thời `CIM_EDGE_SUBNET` và `CIM_PROXY_IP` thuộc dải mới.
2. Tạo `.env` riêng cho máy chủ. Sinh giá trị ngẫu nhiên, khác nhau cho `POSTGRES_PASSWORD`, `N8N_ENCRYPTION_KEY`, `CIM_INTERNAL_SERVICE_BEARER_TOKENS` và `CIM_WEBHOOK_HMAC_SECRET`. Dùng `CIM_PUBLIC_HOST` là tên miền thực, không kèm giao thức hoặc đường dẫn. Không dùng dữ liệu, tài khoản hoặc khóa demo trên máy chủ chính thức.
3. Cấu hình `CIM_SMTP_HOST`, `CIM_SMTP_PORT`, `CIM_SMTP_FROM` theo relay của trường. `CIM_SMTP_TLS=starttls` dùng TLS nâng cấp, `implicit` dùng TLS ngay khi kết nối. Nếu relay yêu cầu đăng nhập, đặt cả `CIM_SMTP_USER` và `CIM_SMTP_PASSWORD`. Chỉ dùng `none` với relay tin cậy trong mạng riêng. Kiểm tra bằng một hộp thư nghiệm thu trước khi nối người dùng thật.
4. Từ thư mục gốc, chọn cấu hình production. Ví dụ PowerShell bên dưới. Trên Linux dùng `export COMPOSE_FILE=compose.yaml:compose.production.yaml` và chuyển các lệnh thiết lập n8n sang PowerShell 7 với cùng biến môi trường.

```powershell
$env:COMPOSE_FILE = 'compose.yaml;compose.production.yaml'
docker compose config --quiet
docker compose up -d --build --wait backend frontend n8n
docker compose exec backend python -m app.auth.bootstrap --email 'operator@your-campus.example' --name 'Quản trị vận hành'
```

Lệnh bootstrap hỏi mật khẩu tương tác, tạo quản trị viên đầu tiên và các bộ phận cần cho việc định tuyến. Trên cơ sở dữ liệu đã có quản trị viên, tiếp tục dùng giao diện quản trị. Từ đó cấp tài khoản thực cho người báo, người xử lý, quản lý bộ phận và quản lý hàng đợi triage. Kiểm tra từng nhóm đăng nhập và chỉ xem được hồ sơ, tệp và hộp thư thuộc quyền.

Publish workflow trước khi khởi động worker. Kiểm tra cấu hình `COMPOSE_FILE`/`COMPOSE_PROJECT_NAME` để thao tác đúng stack.

```powershell
.\scripts\setup-n5-n8n.ps1
docker compose --profile automation up -d --build --wait worker
docker compose --profile automation ps
docker compose exec worker python -m app.automation.run_worker --healthcheck
```

Truy cập n8n qua SSH port forwarding đến cổng 5678 loopback trên máy chủ, tạo tài khoản owner riêng và giới hạn quyền quản trị. Kiểm tra từ máy khách rằng HTTPS được tin cậy, HTTP chuyển sang HTTPS, đăng nhập trả cookie `Secure`, và `/internal/` không truy cập được qua tên miền công khai. Lấy một hồ sơ từ môi trường nghiệm thu để đối chiếu `event_id` ở worker với execution n8n, thông báo trong app và email thực nhận.

## Vận hành và cảnh báo

- Theo dõi HTTPS, `/api/v1/health/ready`, trạng thái worker và cảnh báo nếu hàng đợi không tiến triển hoặc xuất hiện bản ghi lỗi. Worker `healthy` chỉ xác nhận tiến trình còn hoạt động. Theo dõi thêm event lâu ở `pending`/`processing`, event `failed` và thông báo `failed`/`uncertain`/`pending` kéo dài.
- Dùng dashboard hoặc lệnh `docker compose exec worker python -m app.automation.run_worker --list-failed` và `--list-notifications` để xem trạng thái. Khi SMTP đã nhận thư mà ứng dụng mất kết nối hoặc khởi động lại, đối chiếu hộp thư và log relay trước khi quyết định gửi lại. Giữ Caddy, PostgreSQL, n8n và thư viện ứng dụng được cập nhật.
- Thử rollback phiên bản ở staging, chốt thời gian lưu dữ liệu và thời gian khôi phục với đơn vị vận hành. Giữ ảnh container hoặc tag đã nghiệm thu để có thể dựng lại đúng phiên bản.

## Backup và restore

Đặt `CIM_BACKUP_DIR` vào thư mục chỉ nhóm vận hành đọc được. Snapshot chứa PostgreSQL, tệp đính kèm, dữ liệu n8n và dữ liệu chứng chỉ Caddy. Mỗi bản có `SHA256SUMS` và chỉ xuất hiện dưới tên chính thức khi đã ghi xong. Lưu khóa mã hóa n8n, cấu hình SMTP và các secret triển khai riêng trong kho bí mật. Mã hóa bản sao khi lưu/chuyển ra ngoài máy chủ. Chỉ restore từ bản sao tin cậy của chính hệ thống.

Lên lịch một khoảng bảo trì ngắn. Dừng ghi vào bốn dịch vụ trước khi chụp để cơ sở dữ liệu, tệp đính kèm và SQLite của n8n nhất quán.

```powershell
docker compose stop frontend worker backend n8n
docker compose --profile maintenance run --rm maintenance backup campus-20261222
docker compose --profile automation up -d --wait frontend backend n8n worker
```

Kiểm tra kết quả backup và sao chép bản đã hoàn tất ra vị trí lưu riêng. Với restore, dùng máy chủ cách ly và project Compose khác, database/volume rỗng, DNS và SMTP nghiệm thu. Đặt đúng khóa `N8N_ENCRYPTION_KEY` ban đầu để n8n đọc được credential. Chưa khởi động toàn stack trước khi restore.

```powershell
docker compose -p campus-restore up -d --wait postgres
docker compose -p campus-restore --profile maintenance run --rm maintenance restore campus-20261222
docker compose -p campus-restore up -d --wait backend frontend n8n
```

Restore thu hồi phiên đăng nhập trong snapshot. Đăng nhập lại, đối chiếu số hồ sơ và phiên bản schema. Tải lại tệp đính kèm mẫu và đối chiếu nội dung, kiểm tra nhóm khác vẫn bị từ chối. Xác nhận n8n đọc credential và workflow từ volume đã phục hồi. Giữ worker tắt đến khi đối chiếu outbox của snapshot với lần gửi thực tế sau mốc sao lưu, sau đó chạy worker và xác minh hàng đợi. Sau khi phục hồi vào production, thực hiện lại kiểm thử các vai trò, thông báo và lập biên bản thời gian mất dữ liệu, thời gian phục hồi.
