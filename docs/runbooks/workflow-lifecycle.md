# Runbook: Vòng đời xử lý incident (N4)

Hướng dẫn thao tác phân công, xử lý, mở lại và đọc lịch sử/audit của incident trong hệ thống Campus Incident Management. Tài liệu này đáp ứng mục W11 của mảng N4: người khác làm theo được và giải thích được lịch sử của một incident.

Phạm vi: các thao tác vòng đời (assign, acknowledge, transitions, disposition, comment, xem lịch sử) cùng yêu cầu bổ sung thông tin, phản hồi kết quả và đính chính vị trí. Việc tạo incident thuộc về N2, phân loại/triage thuộc về N3, tài khoản và seed thuộc về N1 (xem [Tài khoản và PostgreSQL: seed, backup, restore](identity-and-database.md)).

---

## 1. Sơ đồ trạng thái

Incident có 5 trạng thái: `reported`, `assigned`, `in_progress`, `resolved`, `closed`. Mọi thay đổi trạng thái đều đi qua các endpoint dưới đây, không có đường tắt nào khác.

```mermaid
stateDiagram-v2
    [*] --> reported

    reported --> assigned: POST /assign
    assigned --> in_progress: POST /acknowledge
    in_progress --> resolved: POST /transitions
    resolved --> closed: POST /transitions
    resolved --> in_progress: POST /transitions - return
    closed --> in_progress: POST /transitions - reopen

    reported --> closed: POST /incidents/{id}/disposition
    assigned --> closed: POST /incidents/{id}/disposition
    in_progress --> closed: POST /incidents/{id}/disposition
    resolved --> closed: POST /incidents/{id}/disposition
```

Sơ đồ chỉ vẽ các cạnh hợp lệ. Bất kỳ chuyển đổi nào không có trong sơ đồ đều bị từ chối với 409 `invalid_transition`.

Yêu cầu bổ sung thông tin, trả lời bổ sung, xác nhận kết quả và đính chính vị trí (mục 13) không làm đổi trạng thái nên không xuất hiện trong sơ đồ. Các thao tác này vẫn tăng version, ghi audit và gửi thông báo inbox cho bên còn lại trong cùng transaction. Việc đang chờ reporter trả lời được suy ra từ yêu cầu bổ sung đang mở, không phải một trạng thái thứ sáu.

---

## 2. Chuẩn bị

- Backend chạy ở `http://localhost:8000` (xem [development.md](../development.md) để khởi động stack: PostgreSQL qua Compose, backend bằng uvicorn). Kiểm tra nhanh: `GET http://localhost:8000/api/v1/health/live` phải trả 200.
- Tài khoản demo được tạo bằng seed (reporter, handler, department manager, triage manager, administrator); mật khẩu lấy từ các biến `CIM_DEMO_*_PASSWORD` trong `.env`. Xem [Tài khoản và PostgreSQL: seed, backup, restore](identity-and-database.md).
- Đăng nhập để lấy bearer token (token hết hạn sau 8 giờ, không có refresh endpoint; hết hạn thì đăng nhập lại):

```powershell
$base = "http://localhost:8000/api/v1"
$login = Invoke-RestMethod -Method Post -Uri "$base/auth/login" -ContentType "application/json" -Body '{"email": "manager@demo.invalid", "password": "<mat-khau-demo>"}'
$token = $login.access_token
```

- Mọi thao tác dưới đây cần ID của incident và `expected_version` hiện tại của nó. Lấy cả hai bằng:

```powershell
Invoke-RestMethod -Uri "$base/incidents/<incident-id>" -Headers @{ Authorization = "Bearer $token" }
```

- Mọi lệnh ghi đều gửi kèm header `Authorization: Bearer <token>` và `Content-Type: application/json`.

---

## 3. Quy tắc chung

- Mọi lệnh ghi đều bắt buộc `expected_version` là số nguyên ≥ 1, bằng version hiện tại của incident. Ghi với version cũ → 409 `version_conflict`; lấy lại version mới bằng `GET` incident rồi thử lại.
- Ngoài phạm vi xem → 404 `not_found` (hệ thống cố tình giấu incident thay vì báo 403, để không lộ sự tồn tại của nó).
- Sai vai trò nhưng vẫn trong phạm vi → 403 `forbidden`.
- Cạnh chuyển đổi không hợp lệ → 409 `invalid_transition`.
- Thiếu `resolution`/`reason` ở bước bắt buộc, hoặc body sai định dạng → 422 `validation_error`.
- `resolved_at`/`closed_at` được ghi khi resolve/close và không bao giờ bị xóa khi return/reopen. Reopen không tạo deadline acknowledgment mới.
- Chỉ lệnh assign tạo event outbox (`incident.assigned`). Acknowledge, transitions và disposition không tạo event nào. Các thao tác ở mục 13 tạo thông báo inbox (`information_requested`, `information_replied`, `resolution_feedback`, `location_corrected`) trong cùng transaction với audit và version.
- Mỗi lệnh ghi đều viết một bản ghi AuditLog (trạng thái và version trước/sau). Lệnh assign trả về `history_id` là ID của bản ghi assignment, không phải ID của status history.

---

## 4. Phân công (assign)

- Ai làm được: manager của phòng ban hiện tại, hoặc administrator (toàn hệ thống).
- Từ trạng thái nào: `reported` (phân công lần đầu) hoặc bất kỳ trạng thái nào chưa đóng khi chuyển lại cho phòng ban/handler khác. Phân công lại giữ nguyên trạng thái, không tạo status history mới cho cùng một trạng thái.
- `handler_id` có thể là null (chỉ giao cho phòng ban, chưa giao cho cá nhân). Handler được giao phải thuộc phòng ban đích.

```powershell
Invoke-RestMethod -Method Post -Uri "$base/incidents/<incident-id>/assign" -Headers @{ Authorization = "Bearer $token" } -ContentType "application/json" -Body '{"department_id": "<department-id>", "handler_id": "<handler-id>", "reason": "Giao cho đội điện kiểm tra", "expected_version": 1}'
```

- Thành công: 200, incident sang `assigned`, version tăng 1.
- Lỗi thường gặp: manager của phòng ban khác → 404 (ngoài phạm vi); reporter gọi → 403; `reason` rỗng → 422; version cũ → 409.

---

## 5. Xác nhận tiếp nhận (acknowledge)

- Ai làm được: handler đã được phân công, manager cùng phòng ban, hoặc administrator.
- Từ trạng thái nào: chỉ `assigned` → `in_progress`. Chỉ gửi `expected_version`, không có trường nào khác.
- `acknowledged_at` được ghi một lần duy nhất (giờ UTC) và giữ nguyên trong các thao tác sau; SLA của N3 dừng tính từ mốc này.

```powershell
Invoke-RestMethod -Method Post -Uri "$base/incidents/<incident-id>/acknowledge" -Headers @{ Authorization = "Bearer $token" } -ContentType "application/json" -Body '{"expected_version": 2}'
```

- Thành công: 200, incident sang `in_progress`, version tăng 1.
- Lỗi thường gặp: gọi lại với version cũ → 409 `version_conflict`; gọi với version hiện tại khi đã rời khỏi `assigned` → 409 `invalid_transition`; handler chưa được giao → 404.

---

## 6. Xử lý xong (resolve)

- Ai làm được: handler đã được phân công, manager cùng phòng ban, hoặc administrator.
- Từ trạng thái nào: chỉ `in_progress` → `resolved`. Bắt buộc phải có `resolution` (mô tả đã làm gì, không được rỗng). `resolved_at` được ghi lúc này.

```powershell
Invoke-RestMethod -Method Post -Uri "$base/incidents/<incident-id>/transitions" -Headers @{ Authorization = "Bearer $token" } -ContentType "application/json" -Body '{"target_status": "resolved", "resolution": "Đã thay aptomat, kiểm tra lại an toàn", "expected_version": 3}'
```

- Lỗi thường gặp: thiếu `resolution` → 422; handler của phòng ban khác → 404; reporter → 403; resolve từ `reported`/`assigned` → 409.

---

## 7. Đóng incident (close)

- Ai làm được: manager cùng phòng ban hoặc administrator. Handler không được đóng.
- Từ trạng thái nào: chỉ `resolved` → `closed`. `reason` không bắt buộc (có thể gửi kèm để ghi chú, hoặc bỏ qua). `closed_at` được ghi lúc này.

```powershell
Invoke-RestMethod -Method Post -Uri "$base/incidents/<incident-id>/transitions" -Headers @{ Authorization = "Bearer $token" } -ContentType "application/json" -Body '{"target_status": "closed", "reason": "Đã xác nhận với người báo", "expected_version": 4}'
```

---

## 8. Trả lại để làm tiếp (return)

- Ai làm được: manager cùng phòng ban hoặc administrator.
- Từ trạng thái nào: `resolved` → `in_progress`. Bắt buộc phải có `reason` (nói rõ kết quả xử lý chưa đạt ở đâu). `resolved_at` cũ được giữ nguyên.

```powershell
Invoke-RestMethod -Method Post -Uri "$base/incidents/<incident-id>/transitions" -Headers @{ Authorization = "Bearer $token" } -ContentType "application/json" -Body '{"target_status": "in_progress", "reason": "Aptomát vẫn nhảy sau khi thay, cần kiểm tra đường dây", "expected_version": 4}'
```

- Lỗi thường gặp: thiếu `reason` → 422; handler tự trả lại → 403.

---

## 9. Mở lại incident đã đóng (reopen)

- Ai làm được: manager cùng phòng ban hoặc administrator.
- Từ trạng thái nào: `closed` → `in_progress`. Bắt buộc phải có `reason`. Các mốc thời gian (`resolved_at`, `closed_at`) và lịch sử cũ được giữ nguyên, không tạo deadline acknowledgment mới.

```powershell
Invoke-RestMethod -Method Post -Uri "$base/incidents/<incident-id>/transitions" -Headers @{ Authorization = "Bearer $token" } -ContentType "application/json" -Body '{"target_status": "in_progress", "reason": "Người báo phản hồi sự cố tái diễn", "expected_version": 5}'
```

---

## 10. Xử lý trùng lặp / không hợp lệ (disposition)

- Ai làm được: manager cùng phòng ban hoặc administrator. Handler không được disposition.
- Từ trạng thái nào: mọi trạng thái chưa đóng (`reported`, `assigned`, `in_progress`, `resolved`) → `closed`. Incident đã `closed` thì disposition tiếp sẽ bị 409.
- `kind` là `duplicate` hoặc `invalid`; `reason` luôn bắt buộc. Khi `kind` là `duplicate`, bắt buộc phải có `duplicate_of_id` trỏ tới một incident khác còn tồn tại (không được trỏ chính nó). Disposition chỉ đóng incident, không bao giờ xóa incident.

```powershell
Invoke-RestMethod -Method Post -Uri "$base/incidents/<incident-id>/disposition" -Headers @{ Authorization = "Bearer $token" } -ContentType "application/json" -Body '{"kind": "duplicate", "reason": "Trùng với incident đã báo trước", "duplicate_of_id": "<id-incident-goc>", "expected_version": 2}'
```

- Lỗi thường gặp: `duplicate_of_id` trỏ chính nó hoặc tới incident không tồn tại → 422; disposition incident đã đóng → 409.

---

## 11. Comment công khai và nội bộ

- Comment `public`: reporter (chủ incident), handler được giao, manager phòng ban hoặc administrator đều đọc/viết được.
- Comment `internal`: chỉ handler được giao, manager phòng ban hoặc administrator đọc/viết được. Reporter không đọc được comment nội bộ và không nhận được email chứa nội dung đó. Nội dung comment hiển thị dạng plain text, không render HTML.

```powershell
Invoke-RestMethod -Method Post -Uri "$base/incidents/<incident-id>/comments" -Headers @{ Authorization = "Bearer $token" } -ContentType "application/json" -Body '{"body": "Đã liên hệ đội điện, dự kiến xử lý trong hôm nay", "visibility": "internal", "expected_version": 3}'
```

- `body` dài 1–2000 ký tự. Comment không làm đổi trạng thái nhưng vẫn tăng version của incident.

---

## 12. Đọc lịch sử và audit

```powershell
Invoke-RestMethod -Uri "$base/incidents/<incident-id>/history" -Headers @{ Authorization = "Bearer $token" }
```

- Nhân viên (handler/manager/admin trong phạm vi) thấy toàn bộ: mọi thay đổi trạng thái kèm `reason`/`resolution`, comment cả nội bộ lẫn công khai, chi tiết phân công (`department_id`, `handler_id`).
- Reporter chỉ thấy các mục công khai: comment nội bộ, lý do chuyển phòng ban và `handler_id` đều bị ẩn; các event phân công hiện với chi tiết rỗng. Reporter vẫn xem được file đính kèm của chính incident của mình.
- `resolution` chỉ lưu trong StatusHistory, không lưu trên bảng incident — muốn xem nội dung xử lý thì đọc lịch sử, không đọc trực tiếp incident.
- Lịch sử luôn có một event `incident.created` ở đầu, cho mọi người đọc có quyền xem incident.
- AuditLog ghi lại trạng thái và version trước/sau của từng lệnh; xem trực tiếp trong database khi cần đối chiếu (bảng `audit_logs`). Đính chính vị trí ghi vị trí gốc trong `before` và vị trí mới kèm lý do trong `after`.
- Yêu cầu bổ sung, câu trả lời và xác nhận kết quả đọc qua `GET /incidents/<incident-id>/feedback`. Timeline lịch sử hiện chưa hiện các event này; chúng nằm trong feedback view và AuditLog.

---

## 13. Bổ sung thông tin, phản hồi kết quả và đính chính vị trí

Ba thao tác này không đổi trạng thái incident. Mỗi thao tác bắt buộc `expected_version`, tăng version lên 1, ghi AuditLog và gửi thông báo inbox cho bên còn lại trong cùng transaction.

### Yêu cầu bổ sung và trả lời hai chiều

- Nhân viên có quyền xử lý gửi yêu cầu khi incident còn mở (chưa `resolved`/`closed`); reporter nhận thông báo inbox và incident xuất hiện trong hàng chờ `queue=awaiting_information` của nhân viên.

```powershell
Invoke-RestMethod -Method Post -Uri "$base/incidents/<incident-id>/info-requests" -Headers @{ Authorization = "Bearer $token" } -ContentType "application/json" -Body '{"text": "Bạn cho biết thêm vị trí chính xác của vết rò nhé", "expected_version": 3}'
```

- Chỉ reporter chủ incident trả lời được, vào đúng `request_id` của yêu cầu; nhân viên tự trả lời yêu cầu của mình bị 403. Trả lời xong yêu cầu chuyển sang `answered` và nhân viên xử lý nhận thông báo inbox.

```powershell
Invoke-RestMethod -Method Post -Uri "$base/incidents/<incident-id>/info-requests/<request-id>/reply" -Headers @{ Authorization = "Bearer $token" } -ContentType "application/json" -Body '{"text": "Vết rò ở trần hành lang tầng 2, gần phòng 205", "expected_version": 4}'
```

### Xác nhận kết quả xử lý

- Khi incident ở `resolved`, reporter xác nhận `confirmed` nếu đã ổn, hoặc `disagreed` kèm lý do ít nhất 5 ký tự nếu chưa ổn. Mỗi lần resolve chỉ xác nhận được một lần; nhân viên xử lý nhận thông báo inbox `resolution_feedback`.

```powershell
Invoke-RestMethod -Method Post -Uri "$base/incidents/<incident-id>/resolution-confirmation" -Headers @{ Authorization = "Bearer $token" } -ContentType "application/json" -Body '{"decision": "disagreed", "note": "Trần vẫn còn rò nước sau khi xử lý", "expected_version": 6}'
```

- Reporter không tự mở lại incident. Khi reporter chưa đồng ý, manager cùng phòng ban hoặc administrator dùng return (mục 8) hoặc reopen (mục 9) kèm `reason` để đưa incident về `in_progress`. Handler và reporter gọi các thao tác này đều bị 403.

### Đính chính vị trí

- Reporter chủ hồ sơ hoặc nhân viên có quyền xử lý có thể đính chính khi hồ sơ còn mở. Báo cáo chung dùng `location_id` của vị trí đang hoạt động, báo cáo cũ dùng `building`. Audit giữ cả vị trí gốc, vị trí đã sửa và lý do. Bên còn lại nhận thông báo inbox `location_corrected`.

```powershell
Invoke-RestMethod -Method Post -Uri "$base/incidents/<incident-id>/location-correction" -Headers @{ Authorization = "Bearer $token" } -ContentType "application/json" -Body '{"building": "Tòa B", "location_detail": "Tầng 3, gần phòng 305", "reason": "Báo nhầm tòa nhà trong báo cáo gốc", "expected_version": 3}'
```

- Lỗi thường gặp: đính chính khi đã `resolved`/`closed` → 409 `invalid_transition`; người ngoài phạm vi → 404; `building` rỗng hoặc `reason` quá ngắn → 422; version cũ → 409 `version_conflict` và vị trí giữ nguyên.

---

## 14. Kiểm thử nghiệm thu mẫu

Trên bản tích hợp, Chrome đã đi qua luồng gửi báo cáo mất thẻ, yêu cầu và trả lời bổ sung, đính chính vị trí, triage, phân công, tiếp nhận, xử lý và xác nhận kết quả. API ghi nhận đóng rồi mở lại. PostgreSQL kiểm thêm quyền chéo, version cũ, vị trí ngoài danh mục và trường hợp xác định vị trí cho báo cáo ban đầu chưa rõ. Khi gửi yêu cầu bổ sung, inbox và outbox dùng cùng event ID để worker gửi email mà không tạo lặp thông báo.

Diễn tập sau chứng minh một người mới làm theo runbook được. Chuẩn bị một incident ở trạng thái `reported` (tạo theo hướng dẫn của N2), rồi đi hết luồng sau, kiểm tra version tăng 1 sau mỗi bước:

1. Manager phân công cho handler (mục 4) → `assigned`, version 2.
2. Handler xác nhận (mục 5) → `in_progress`, version 3.
3. Handler thêm một comment `internal` và một comment `public` (mục 11) → version 4, 5.
4. Handler resolve kèm `resolution` (mục 6) → `resolved`, version 6.
5. Manager close không kèm `reason` (mục 7) → `closed`, version 7.
6. Manager reopen kèm `reason` (mục 9) → `in_progress`, version 8; kiểm tra `resolved_at`/`closed_at` vẫn còn.
7. Handler resolve lại (mục 6) → `resolved`, version 9; manager close (mục 7) → `closed`, version 10.
8. Reporter đọc lịch sử (mục 12): chỉ thấy các mục công khai, không thấy comment nội bộ ở bước 3; manager đọc lịch sử thấy đủ cả hai comment và mọi `reason`/`resolution`.
9. Thử các ca lỗi: resolve không kèm `resolution` → 422; đóng bằng tài khoản reporter → 403; đọc incident bằng handler phòng ban khác → 404; ghi với version cũ → 409.

---

## 15. Khắc phục sự cố thường gặp

| Triệu chứng | Nguyên nhân thường gặp | Cách xử lý |
| --- | --- | --- |
| 409 `version_conflict` | `expected_version` cũ hơn version hiện tại | `GET` lại incident để lấy version mới rồi thử lại |
| 409 `invalid_transition` | Chuyển đổi không có trong sơ đồ (ví dụ resolve từ `reported`) | Đối chiếu sơ đồ trạng thái ở mục 1; nếu cần đóng từ trạng thái đó thì dùng disposition (mục 10) |
| 404 `not_found` | Ngoài phạm vi: handler/manager phòng ban khác, hoặc handler chưa được giao | Kiểm tra incident thuộc phòng ban nào và ai đang được giao; manager đúng phòng ban hoặc admin mới thao tác được |
| 403 `forbidden` | Đúng phạm vi nhưng sai vai trò (ví dụ handler đóng incident, reporter phân công) | Đổi sang tài khoản có vai trò phù hợp |
| 422 `validation_error` | Thiếu `resolution` khi resolve, thiếu `reason` khi return/reopen/disposition, hoặc `duplicate_of_id` sai | Bổ sung trường còn thiếu theo đúng mục tương ứng |
| 401 khi gọi API | Token hết hạn (8 giờ) hoặc đã logout | Đăng nhập lại để lấy token mới |
| Không thấy comment nội bộ trong lịch sử | Đang đọc bằng tài khoản reporter | Đọc bằng tài khoản handler/manager/admin trong phạm vi |
