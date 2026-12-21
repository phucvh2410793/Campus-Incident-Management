# Incident data model

Model N2 hỗ trợ ba loại báo cáo MVP và báo cáo chung theo danh mục. SQLAlchemy model có trong `backend/app/incidents` và `backend/app/evidence`. Xem [API contract](api-contract.md) và dữ liệu mẫu [MVP](fixtures/incidents.json), [N2-NC9](fixtures/n2-nc9-reports.json).

Đo hiệu năng, kiểm tra khi automation tắt và cách backup/restore incident cùng evidence: [hướng dẫn vận hành N2](n2-operations.md).

## Bảng dữ liệu

### `incidents`

Mỗi báo cáo là một dòng trong `incidents`. `answers` là JSONB vì câu hỏi khác nhau theo `category`; API cũng trả về một object.

| Field | Type | Quy tắc |
| --- | --- | --- |
| `id` | UUID | Server tạo; request không được gửi ID. |
| `reporter_id` | UUID | FK đến `users.id`, lấy từ session đăng nhập. |
| `category` | string, FK | Mã `incident_categories.code`. API báo cáo chung dùng tên `category_id`. |
| `category_label` | string, nullable | Nhãn tại thời điểm tạo báo cáo. Migration điền nhãn cho báo cáo cũ. |
| `location_status`, `location_id` | string, nullable | Trạng thái và mã địa điểm của báo cáo chung. Báo cáo cũ vẫn dùng `building` và `location_detail`. |
| `title`, `description`, `building` | string | Giới hạn lần lượt 5–120, 20–2000 và 1–120 ký tự. |
| `location_detail` | string hoặc null | Tối đa 200 ký tự. |
| `observed_at` | timestamptz hoặc null | Thời điểm người báo quan sát, theo UTC; không nhận thời gian tương lai. |
| `answers` | JSONB object | Câu trả lời theo `category`; từ chối field lạ. |
| `status`, `version` | string, integer | Ban đầu là `reported`, version `1`. Mỗi lần cập nhật thành công tăng version một lần; version cũ trả 409. N4 xử lý chuyển trạng thái. |
| `triage_required`, `severity`, `priority`, `department_id`, `assigned_handler_id`, `rule_evaluation`, `acknowledgment_deadline_at`, `escalation_level` | mixed | Có thể null trước khi phân loại. N3 xử lý rule/SLA, N4 xử lý phân công và vòng đời. |
| `reported_at`, `updated_at`, `assigned_at`, `acknowledged_at`, `resolved_at`, `closed_at` | timestamptz | Server ghi theo UTC và trả ISO 8601. |

API kiểm tra `answers` theo schema của từng loại. Request tạo incident không được tự đặt reporter, actor, status, priority, severity hoặc department.

### Danh mục và địa điểm

Migration N1 tạo `incident_categories` và `locations`. Migration N2 thêm dữ liệu gốc và khóa ngoại từ incident đến mã trong hai bảng này. Các mã được giữ ổn định. Khi ngừng dùng một mục, đặt `is_active=false` để giữ liên kết với báo cáo đã lưu. `accepts_general_reports` phân biệt danh mục dùng schema chung với ba danh mục có schema riêng.

Chạy `alembic upgrade head` để cập nhật database. Downgrade về schema cũ sẽ bị chặn nếu database đã có báo cáo thuộc danh mục mới, vì schema cũ chỉ nhận ba loại MVP.

### `incident_attachments`

Bảng này chỉ lưu metadata; file nằm trong private storage với `storage_key` ngẫu nhiên. Không trả key hoặc public URL. Các field gồm `id`, `incident_id`, `uploaded_by`, `storage_key`, `original_name`, `content_type`, `size_bytes`, `created_at`. Upload sau khi tạo incident, chỉ nhận PDF/PNG/JPEG, tối đa 10 MiB/file và năm file/incident.

API kiểm tra nội dung file và MIME khai báo, tăng `version` khi upload thành công. File lỗi hoặc transaction DB thất bại được xóa ngay; download chỉ qua API sau khi kiểm quyền. Docker lưu file trong volume `evidence_data`, tách khỏi PostgreSQL và không public qua static route.

### `incident_drafts`

Mỗi người dùng có tối đa một nháp hiện tại. `owner_id` là khóa chính, `id` xác định từng lần tạo nháp, `version` tăng khi cập nhật, `updated_at` lưu UTC. `payload` chứa nội dung đang soạn, giới hạn 16 KiB. Tệp minh chứng chỉ được upload khi incident đã tồn tại.

Khi gửi từ nháp, client dùng ID nháp làm idempotency key và gửi thêm version. Backend khóa đúng nháp và ghi incident, kết quả rule, idempotency record, outbox cùng thao tác xóa nháp trong một transaction. Khi transaction lỗi, nháp vẫn được giữ. Retry cùng payload trong cửa sổ idempotency 24 giờ trả về cùng incident. Xung đột ID hoặc version trả 409 và không tác động đến nháp mới.

### `incident_supplements`

Migration `n2w6_supplements` thêm bảng này để lưu thông tin reporter bổ sung mà không sửa câu trả lời gốc. Mỗi bản ghi có `incident_id`, `actor_id`, `text`, `incident_version`, `created_at`. Nội dung, version và audit được ghi trong cùng transaction. Timeline ghép bản ghi bổ sung với sự kiện tạo báo cáo, phân công, chuyển trạng thái và comment; reporter chỉ thấy mục public.

### `idempotency_records`

Khóa chính là `(user_id, key)`; `key` lấy từ header `Idempotency-Key`. Bảng lưu SHA-256 `request_fingerprint`, `incident_id`, `created_at` và `expires_at` (sau 24 giờ). Cùng user/key/body thì trả incident cũ; đổi body với cùng key thì trả 409. Ghi idempotency record, incident và event `incident.reported` trong cùng transaction. Có thể xóa record hết hạn.

## Quy ước fixture

- `fixture_id` là tên mẫu, không phải database ID. UUID cố định chỉ dùng trong mock và test; production ID do server tạo.
- Mỗi request mẫu có một UUID `Idempotency-Key`. Chỉ dùng lại key khi body không đổi.
- Thời gian mẫu là ISO 8601 UTC (`Z`). `observed_at` không được ở tương lai; `reported_at` production do server tạo.
- Fixture không chứa người thật, credentials, secrets hay file. Evidence được upload riêng.
- `expected_evaluation` là kết quả rule để đối chiếu, không thuộc request của reporter.

## Migration và seed W2

Chạy `alembic upgrade head` trên database sạch sau migration identity/session. Revision N2 tạo `incidents` (gồm `answers` JSONB), `incident_attachments` (chỉ metadata) và `idempotency_records`. Chỉ mục `(reported_at, id)` phục vụ thứ tự danh sách; các chỉ mục có thêm `reporter_id`, `department_id` hoặc `assigned_handler_id` phục vụ phạm vi người xem. Hàng đợi triage có chỉ mục riêng cho bản ghi `triage_required=true`.

Seed chỉ tạo 30 incident giả ở trạng thái `reported`, chưa phân loại và không tạo file hoặc idempotency record. Cần có một reporter giả từ seed N1 trước khi chạy; truyền UUID của tài khoản đó để seed không sửa bảng user:

```powershell
# Từ backend/ với DATABASE_URL trỏ đến DB cần seed
.venv/Scripts/python.exe -m app.incidents.seed --reporter-id <UUID-reporter>
```

Seed dùng UUID xác định từ reporter và số thứ tự. Chạy lại cùng reporter không thêm bản ghi; dùng hơn 20 incident để thử trang thứ hai với `reported_at DESC, id DESC`. Chỉ chạy trên database demo/test, không chạy trên dữ liệu thật.
