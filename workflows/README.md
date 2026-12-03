# Workflow n8n

> **Tài liệu vận hành chuẩn**: Xem hướng dẫn chi tiết toàn diện về dựng n8n sạch, cấu hình credentials ngoài Git, import 4 workflow, kiểm tra hàng chờ lỗi và phục hồi sự cố tại [N5 Runbook](../docs/n5-runbook.md).

## 1. Workflow kiểm tra kết nối (`health-check.json`)

`health-check.json` là workflow mẫu **inactive**: Manual Trigger → HTTP GET backend liveness. Không có credentials hoặc xử lý incident. Workflow đã được import và chạy thành công trên n8n Docker; HTTP node nhận `status=ok` từ backend. ID mẫu: `CIMHealthCheck001`. Workflow vẫn inactive và chỉ chạy thủ công.

### Import mẫu khi n8n đã chạy

1. Mở `http://localhost:5678`, tạo owner account lần đầu.
2. Tạo workflow và chọn import từ file `health-check.json`.
3. Với n8n trong Compose, URL backend là `http://backend:8000/api/v1/health/live`.
4. Nếu n8n ở ngoài Docker, sửa URL về backend tương ứng.
5. Chạy thủ công, kiểm tra response `status=ok`.

### Import và chạy bằng CLI

```powershell
docker compose cp workflows/health-check.json n8n:/tmp/cim-health-check.json
docker compose exec -T n8n n8n import:workflow --input=/tmp/cim-health-check.json
docker compose exec -T -e N8N_RUNNERS_BROKER_PORT=5680 n8n n8n execute --id=CIMHealthCheck001
```

Cổng broker 5680 chỉ dùng cho process CLI để tránh xung đột broker của n8n server. Chạy lần hai sẽ dùng cùng ID mẫu. Không sử dụng ID này cho workflow nghiệp vụ khác.

Image n8n hiện báo thiếu Python task runner nội bộ. Hai node Manual Trigger/HTTP Request không cần Python nên workflow mẫu vẫn đạt. Nếu sau này cần Python Code node, thiết lập external task runner riêng; Python backend không thay thế runner của n8n.

---

## 2. Workflow giả lập nhận event (`mock-event-receiver.json` — N5 W2)

`mock-event-receiver.json` là workflow giả lập (mock receiver) cho mảng N5 W2:
- **Webhook Receiver**: Nhận POST request tại webhook path `events` (`http://localhost:5678/webhook/events` hoặc `http://localhost:5678/webhook-test/events`).
- **Validate Event Envelope**: Kiểm tra các trường bắt buộc của CIM envelope (`event_id`, `event_type`).
- **Acknowledge Event (200 OK)**: Trả về HTTP 200 kèm JSON confirmation:
  ```json
  {
    "status": "received",
    "event_id": "<event_id>",
    "event_type": "<event_type>",
    "run_id": "mock-run-001",
    "message": "Mock payload accepted"
  }
  ```
- **Reject Invalid Event (422)**: Trả về HTTP 422 nếu payload thiếu trường bắt buộc.
- **Pin Data**: Chứa sẵn fixture event `incident.reported` để chạy thử trực tiếp trong canvas n8n mà không cần backend đang hoạt động.

### Chạy thử webhook giả lập

Khởi động n8n và tạo owner account trên `http://localhost:5678` nếu đây là lần chạy đầu. Sau đó, từ thư mục gốc dự án:

```powershell
docker compose cp workflows/mock-event-receiver.json n8n:/tmp/cim-mock-event-receiver.json
docker compose exec -T -e N8N_RUNNERS_BROKER_PORT=5680 n8n n8n import:workflow --input=/tmp/cim-mock-event-receiver.json
docker compose exec -T -e N8N_RUNNERS_BROKER_PORT=5680 n8n n8n publish:workflow --id=CIMMockEventReceiver001
docker compose restart n8n

$url = 'http://localhost:5678/webhook/events'
$valid = @{ event_id = 'd69996e8-ae76-44d4-a396-41694498feb3'; event_type = 'incident.reported' } | ConvertTo-Json -Compress
$invalid = @{ event_id = 'd69996e8-ae76-44d4-a396-41694498feb3' } | ConvertTo-Json -Compress
(Invoke-WebRequest $url -Method Post -Body $valid -ContentType 'application/json').StatusCode
(Invoke-WebRequest $url -Method Post -Body $invalid -ContentType 'application/json' -SkipHttpErrorCheck).StatusCode
```

Hai dòng cuối phải lần lượt trả `200` và `422`. Workflow chỉ có Webhook Trigger nên gửi HTTP POST để kiểm tra; lệnh `n8n execute` không khởi chạy được workflow này. Nếu import một phiên bản mới, publish và restart lại n8n trước khi gọi URL production.

Workflow nghiệp vụ thực tế (gọi lại backend `/internal/events/{id}/evaluate` và gửi email) sẽ được hoàn thiện theo lộ trình tích hợp W5-W8.

---

## 3. Workflow xử lý event có xác thực (`event-processor.json` — N5 W5)

`event-processor.json` thay thế mock receiver ở các môi trường cần kiểm tra chữ ký thật:

- **Webhook Receiver**: nhận `POST` tại path `events`, bật **Raw Body** để chữ ký HMAC khớp đúng bytes gốc.
- **Verify Signature**: gọi `POST /internal/webhooks/verify` của backend với raw body và các header `X-CIM-Event-ID`, `X-CIM-Timestamp`, `X-CIM-Signature`.
- **Signature Valid?**: chữ ký sai, timestamp quá hạn/tương lai hoặc event ID sai bị trả `401`/`422`, không gọi evaluate.
- **Duplicate Check**: gọi `GET /internal/events/{event_id}`; event đã `done` được trả `200 duplicate` và bỏ qua evaluate.
- **Evaluate Incident**: gọi `POST /internal/events/{event_id}/evaluate` với `run_id` lấy từ execution ID.
- **Complete Event (Done/Failed)**: gọi `/internal/events/{event_id}/complete` để đóng event.
- **Response**: luôn có `run_id`; response thành công có thêm `event_id`, `duplicate` và `evaluation`.

### Cấu hình trước khi publish

1. Trong n8n tạo **Header Auth** credential tên `CIM Internal Service Bearer`:
   - Name: `Authorization`
   - Value: `Bearer <CIM_INTERNAL_SERVICE_BEARER_TOKENS>`
2. URL backend đã hardcode là `http://backend:8000` trong các node HTTP (n8n 2.x chặn
   `$env` trong expression). Nếu n8n chạy ngoài Compose, sửa 5 URL này sang địa chỉ backend thật.
3. Dùng cùng `CIM_WEBHOOK_HMAC_SECRET` với dispatcher backend; secret nằm ngoài Git.
4. Publish workflow. Nếu mock receiver W2 vẫn dùng path `events`, tắt mock trước để tránh trùng webhook.

### Gửi thử

```powershell
backend\.venv\Scripts\python.exe scripts\send-signed-event.py `
  --url http://localhost:5678/webhook/events `
  --secret $env:CIM_WEBHOOK_HMAC_SECRET
```

Lệnh trên trả `status=processed` kèm `run_id`. Thêm `--timestamp-offset -301` để thấy nhánh `401 rejected`; gửi lại cùng `--event-id` sau khi event đã `done` để thấy nhánh `200 duplicate`.

Acceptance test tự động của W5 nằm ở `backend/tests/test_automation_workflow.py` và không cần n8n đang chạy.

---

## 4. Workflow thông báo và email thử nghiệm (`notification-processor.json` — N5 W6 & W7)

`notification-processor.json` tiếp nhận yêu cầu gửi thông báo cho 3 kịch bản: **báo cáo (reported)**, **phân công (assigned)** và **khẩn cấp (P1)**:

- **Webhook Notification Receiver**: nhận POST tại path `notifications` (`http://localhost:5678/webhook/notifications`).
- **Dispatch Safe Email**: gọi `POST /internal/notifications/dispatch`. Backend tự claim bằng khóa `(event_id, kind, recipient_user_id)`, rồi định dạng và gửi email thử nghiệm. Gọi lại cùng khóa trả `status=skipped` và không gửi trùng:
  - Báo cáo: gửi đến người báo kèm link công khai `/incidents/{id}`.
  - Phân công: gửi đến kỹ thuật viên kèm link `/staff/incidents/{id}`.
  - P1: gửi đến quản lý kèm cảnh báo khẩn cấp và deadline SLA.
  - **Chính sách an toàn**: tuyệt đối không gửi kèm file đính kèm, secret/password/token hay ghi chú nội bộ (internal notes).
- **Delivery Sent?**: phân loại kết quả gửi thành `sent`, `failed` hoặc `uncertain`:
  - `sent`: gửi thành công, có `provider_message_id`.
  - `uncertain`: mạng chập chờn hoặc timeout giữa chừng; **quy tắc bất biến: uncertain không bao giờ tự động gửi lại** để tránh spam hộp thư.
  - `failed`: lỗi vĩnh viễn (địa chỉ không tồn tại hoặc lỗi mail server).

### Kiểm thử workflow và xử lý lỗi (W7)

1. Gửi thử yêu cầu gửi thông báo:
```powershell
$body = @{
  event_id = 'd69996e8-ae76-44d4-a396-41694498feb3'
  scenario = 'reported'
  recipient_user_id = '10000000-0000-4000-8000-000000000001'
  recipient_email = 'reporter@demo.invalid'
  incident_id = '2ee24992-34d3-4955-9e5c-f7446fd42393'
} | ConvertTo-Json -Compress
Invoke-RestMethod http://localhost:5678/webhook/notifications -Method Post -Body $body -ContentType 'application/json'
```

2. Kiểm tra hàng chờ lỗi và trạng thái uncertain qua CLI quản trị:
```powershell
# Liệt kê thông báo lỗi hoặc uncertain
backend\.venv\Scripts\python.exe -m app.automation.run_worker --list-notifications --status uncertain

# Admin gửi lại thủ công có ghi chú lý do
backend\.venv\Scripts\python.exe -m app.automation.run_worker --retry-notification <notification_id> --reason "Xác nhận với người nhận chưa có thư"
```

Acceptance test tự động của W6 & W7 nằm tại `backend/tests/test_automation_notifications.py`.

---

## 5. Workflow kiểm tra SLA định kỳ (`sla-check.json` — N5 W8)

`sla-check.json` là workflow n8n chạy theo lịch định kỳ (cron/schedule trigger) để kích hoạt rà soát thời hạn tiếp nhận SLA:

- **Schedule Trigger**: Kích hoạt định kỳ mỗi 1 phút (hoặc theo cấu hình khoảng thời gian).
- **Check Overdue SLA**: Gửi HTTP POST tới `http://backend:8000/internal/sla/check` với Header Auth credential `CIM Internal Service Bearer`.
- **Escalations Created?**: Kiểm tra response `escalations_created > 0`.
- **Log Escalation Summary**: Ghi nhận tóm tắt số lượng sự cố đã kiểm tra và số sự cố được leo thang.
- **Quy tắc bất biến: Báo một lần/mức**: Mỗi sự cố quá hạn chỉ được nâng cấp đúng 1 lần cho mỗi cấp độ (`level=1`). Khi có sự cố leo thang mới, backend tự động sinh event `sla.escalated` vào outbox để kích hoạt thông báo cảnh báo P1 cho quản lý trực ban.

### Chạy thử và kiểm tra SLA
```powershell
# Chạy kiểm tra SLA tức thời qua backend CLI:
backend\.venv\Scripts\python.exe -m app.automation.run_worker --check-sla

# Chạy kiểm thử tự động toàn diện W8:
backend\.venv\Scripts\python.exe -m pytest -q backend/tests/test_automation_w8_integration.py
```

---

## 6. Workflow thông báo cập nhật Public State (`notification-processor.json` — N5 W9)

`notification-processor.json` được cập nhật trong W9 để hỗ trợ kịch bản gửi email thông báo trạng thái công khai (`public_state_updated`) cho người báo sự cố:

- Nhận POST webhook tại `http://localhost:5678/webhook/notifications` với các trường mở rộng:
  - `scenario = "public_state_updated"`
  - `new_state = "assigned" | "in_progress" | "resolved" | "closed" | "reopened"`
  - `resolution_summary = "Mô tả kết quả xử lý công khai (chỉ có khi resolved)"`
- Node `Dispatch Safe Email` chuyển tiếp dữ liệu an toàn tới `POST /internal/notifications/dispatch`.
- **Chính sách an toàn**:
  - Người báo chỉ nhận thông tin và đường dẫn công khai `/incidents/{id}`.
  - Tuyệt đối lọc bỏ mọi ghi chú nội bộ (`internal_notes`, `[internal]`), link staff (`/staff/*`) hoặc bí mật.
  - Áp dụng khóa chống trùng `(event_id, 'public_state_updated', recipient_user_id)`: retry từ n8n không tạo thêm email lặp ngoài chính sách.

---

## 7. Runbook Vận Hành, Dựng n8n Sạch và Xử Lý Sự Cố (N5 W11)

Tài liệu [docs/n5-runbook.md](../docs/n5-runbook.md) cung cấp hướng dẫn vận hành chuẩn (SOP) chi tiết:
- Dựng môi trường n8n sạch từ đầu với Docker Compose và tạo owner account.
- Cấu hình Header Auth credential `CIM Internal Service Bearer` và HMAC secret ngoài Git.
- Quy trình import và kích hoạt cả 4 workflow (`health-check.json`, `event-processor.json`, `notification-processor.json`, `sla-check.json`) qua UI và CLI.
- Kiểm tra hàng chờ lỗi (Dead-Letter Queue) qua API `/internal/events/failed`, `/internal/dead-letter/summary` và Worker CLI `--list-failed`, `--list-notifications`.
- Quy trình phục hồi sau khi worker crash (`--recover`) và retry có lý do bắt buộc (`--retry-event`, `--retry-notification` kèm `--reason`).
- Kịch bản kiểm thử nghiệm thu mẫu: Test email giả lập, gửi signed event giả lập, mô phỏng n8n down và kích hoạt SLA check.

---

## 8. Kiểm tra Xuất Workflow và Secrets Bàn Giao (N5 W12)

Trước khi đóng băng và bàn giao, chạy script kiểm tra tự động để bảo đảm toàn bộ workflow trong `workflows/*.json` không chứa runtime ID, credential thật hay `active: true`:

```powershell
backend\.venv\Scripts\python.exe scripts\verify-n5-handover.py
```

Bộ regression W12 cho T13–T15, email safety, SLA job và vệ sinh secrets nằm tại `backend/tests/test_automation_w12_regression.py`.
