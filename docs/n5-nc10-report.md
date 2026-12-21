# Báo Cáo Nghiệm Thu N5-NC10: Thông Báo Đầu-Cuối và Bàn Giao Vận Hành

- **Mã đầu việc**: `N5-NC10` (Tuần W10 — Thông báo trong web và automation, BE + Automation)
- **Ngày nghiệm thu**: `2026-12-16`
- **Tài liệu vận hành liên quan**: [docs/n5-runbook.md](n5-runbook.md), [docs/n5-event-contract.md](n5-event-contract.md)
- **Công cụ tái lập tự động**: `scripts/verify-n5-nc10-e2e.py`, `scripts/setup-n5-n8n.ps1`, `scripts/verify-n5-handover.py`, `backend/tests/test_automation_nc10_e2e.py`

---

## 1. Tóm tắt hạng mục đã hoàn thành

1. **Worker có giám sát, publish workflow và cấu hình credential ngoài Git**:
   - Bổ sung chế độ giám sát `--supervised` và kiểm tra sức khỏe `--healthcheck` vào `backend/app/automation/run_worker.py` + `backend/app/automation/worker.py` (tự động restart với bounded exponential backoff, tự động thu hồi lease hết hạn định kỳ và ghi file heartbeat JSON atomic).
   - Cung cấp script `scripts/setup-n5-n8n.ps1` tự động nạp credential `CIM Internal Service Bearer` từ môi trường/file `.env` ngoài Git (xóa ngay file tạm sau khi import), import 4 workflow chuẩn và publish 3 workflow nghiệp vụ (`CIMEventProcessor001`, `CIMNotificationProcessor001`, `CIMSlaScheduleCheck001`).
   - Toàn bộ file trong `workflows/*.json` giữ nguyên `"active": false` và vượt qua kiểm toán `scripts/verify-n5-handover.py` (0 secrets/credentials thật bị lộ trong Git).

2. **Gửi email thật qua mailbox test (SMTP RFC-5321) cho các event mới**:
   - Bổ sung bộ định dạng email an toàn và cơ chế dispatch tự động trong `backend/app/automation/notifications.py` và `backend/app/automation/router.py` cho toàn bộ các event hoạt động mới:
     - `incident.information_requested`
     - `incident.information_replied`
     - `incident.resolution_feedback`
     - `incident.commented` (phân tách công khai/nội bộ)
     - `incident.supplemented`
     - `incident.state_changed` (đã có từ W9, kiểm chứng lại đầu-cuối)
   - Xác thực qua kết nối TCP SMTP thật (`smtplib.SMTP` -> local RFC-5321 SMTP capture mailbox) thông qua `CIM_SMTP_HOST` / `CIM_SMTP_PORT`.

3. **Kiểm thử Inbox/Link/Quyền & Khả năng chống chịu lỗi**:
   - Kiểm chứng phân quyền inbox cá nhân, deep link theo vai trò (`/incidents/{id}` vs `/staff/incidents/{id}`), chặn truy cập chéo (`404`), thu hồi quyền động qua `IncidentPolicy.can_view()`, tách biệt trạng thái đọc inbox với email.
   - Kiểm chứng toàn bộ kịch bản lỗi: `n8n down` -> `restart` -> `retry` hồi phục, `dead-letter` + Admin retry bắt buộc `--reason`, và `uncertain` qua ngắt kết nối SMTP thật giữa `DATA` -> **0 retry mù**.

---

## 2. Bằng chứng truy vết đầu-cuối (Event + Execution + Notification + Mailbox)

Lần nghiệm thu bản tích hợp chạy trên n8n 2.42.4, PostgreSQL và SMTP capture cục bộ. Script cài đặt import một credential thử nghiệm, import bốn workflow, publish ba workflow và khởi động lại n8n thành công. Tạo yêu cầu bổ sung qua API phát sinh một outbox event. Execution `2` trên n8n xử lý event, gửi một email có `Message-ID` khớp bản ghi `sent` và giữ một mục inbox. Phát lại cùng event không tạo email hoặc mục inbox thứ hai.

Các dòng bên dưới là kết quả của bộ kiểm chứng SMTP với webhook mô phỏng. `n8n-exec-*` là mã do bộ kiểm chứng tạo để kiểm tra luồng lỗi và retry.

Kết quả ghi nhận trực tiếp từ lần chạy `backend/.venv/Scripts/python.exe scripts/verify-n5-nc10-e2e.py` lúc `2026-12-16T12:38:53Z` với SMTP test mailbox thật tại `127.0.0.1:17691` (Incident ID: `e0133072-3c96-4104-93ee-af07f2991645`):

| Event Type | Event ID (Outbox = `done`) | Execution (`run_id`) | Notification ID (`status`) | Mailbox Captured (`To` / `Message-ID`) | Inbox Deep Link |
| :--- | :--- | :---: | :--- | :--- | :--- |
| `incident.information_requested` | `68a80380-94f1-44b0-a9c6-6423f137ee5f` | `n8n-exec-1` | `92621801-...` (`sent`) | `reporter@demo.invalid` / `<179742473332.13620.4418765930779869279@demo.invalid>` | `/incidents/e0133072-...` |
| `incident.information_replied` | `18513df5-a834-4fa0-8100-c33e2e220766` | `n8n-exec-2` | `e1d104a4-...` (`sent`) | `handler@demo.invalid` / `<179742473473.13620.13785773744720322573@demo.invalid>` | `/staff/incidents/e0133072-...` |
| `incident.resolution_feedback` | `b36774fb-04fd-4ddc-adbc-7c696031ed37` | `n8n-exec-3` | `874e4a70-...` (`sent`) | `handler@demo.invalid` / `<179742473570.13620.4156652353332876712@demo.invalid>` | `/staff/incidents/e0133072-...` |
| `incident.commented` (`public`) | `53ac3ac4-dbfe-4bc2-9b0d-e312d71ba09e` | `n8n-exec-4` | `1b1d3600-...` (`sent`) | `reporter@demo.invalid` / `<179742473665.13620.13174468027876793044@demo.invalid>` | `/incidents/e0133072-...` |
| `incident.supplemented` | `83921ebf-3a57-40b0-adc1-c75276ea6b75` | `n8n-exec-5` | `810140bc-...` (`sent`) | `handler@demo.invalid` / `<179742473759.13620.5564117902159634354@demo.invalid>` | `/staff/incidents/e0133072-...` |
| `incident.state_changed` (`in_progress`) | `2857a674-34e1-4a80-b07c-6b666893db85` | `n8n-exec-6` | `8db90e27-...` (`sent`) | `reporter@demo.invalid` / `<179742473854.13620.15972255429667249527@demo.invalid>` | `/incidents/e0133072-...` |
| `incident.commented` (`internal`) | `b5822a56-54ac-4102-8675-4d7f1ca8e66e` | `n8n-exec-7` | `null` *(không gửi email)* | `null` *(chặn rò rỉ ghi chú nội bộ)* | `/staff/incidents/e0133072-...` |

> **Xác nhận khớp 100%**: `provider_message_id` trong bảng `notifications` khớp từng ký tự với header `Message-ID` thu được trên SMTP test mailbox. Không có mô tả riêng tư, tệp đính kèm, mật khẩu hay ghi chú nội bộ nào lọt vào nội dung email hoặc inbox.

---

## 3. Kết quả kiểm thử chống trùng, phân quyền & chống chịu lỗi

| Hạng mục kiểm thử | Kịch bản thực thi | Kết quả thực tế | Đánh giá |
| :--- | :--- | :--- | :---: |
| **Supervised Worker & Heartbeat** | Chạy worker ghi heartbeat JSON, kiểm tra `check_worker_heartbeat()` khi đang chạy & tự động restart khi gặp crash đột ngột | `healthy_while_running=true`, tự động restart `restarts=1`, dừng sạch ghi `status="stopped"` | **PASS** |
| **Chống nhân đôi theo chính sách** | Replay lại đúng signed event `68a80380-...` sau khi đã `done` | Execution trả `duplicate=true`; tổng số email trên mailbox giữ nguyên `6 -> 6` (0 thư trùng) | **PASS** |
| **Bảo vệ ghi chú nội bộ** | Phát event `incident.commented` với `visibility="internal"` | 0 email phát ra, chỉ tạo inbox nội bộ cho staff (`/staff/incidents/...`) | **PASS** |
| **Inbox / Deep Link / Quyền** | Reporter mở link nhận `/incidents/{id}` (`200`); user khác/phòng ban khác truy cập nhận `404`; thu hồi quyền động khi chuyển phòng ban | `reporter_open_status=200`, `outsider_open_status=404`, revoked handler bị chặn `404` | **PASS** |
| **n8n Down -> Restart -> Recovery** | Dừng webhook server khi tạo event mới -> worker backoff (`failed=1`, `pending`) -> bật lại webhook -> worker gửi lại | Hồi phục tự động `up_processed=1`, email về mailbox đúng 1 lần | **PASS** |
| **Dead-Letter & Admin Retry** | Ép lỗi 422 không thể hồi phục -> event rơi vào DLQ (`dead_lettered=1`) -> retry thiếu `reason` bị chặn (`422`) -> Admin retry kèm `reason` (`202`) | Event về `pending` và xử lý thành công (`recovered_processed=1`) | **PASS** |
| **Bất biến `uncertain` (không retry mù)** | SMTP test server ngắt kết nối TCP giữa lệnh `DATA` -> ghi `status="uncertain"` (`7b67ed2a-...`) -> khôi phục SMTP và chạy replay tự động | `automatic_replay_resent=false`, `smtp_connections_unchanged=true` (0 lần gửi lại tự động); chỉ cho phép Admin retry thủ công kèm `reason` | **PASS** |

---

## 4. Kết quả bộ kiểm thử tự động & kiểm toán bàn giao

- `backend/.venv/Scripts/python.exe -m pytest -v backend/tests/test_automation_nc10_e2e.py`: **7 passed** (100%).
- Toàn bộ bộ test hồi quy N5 (`test_automation_*.py` + `test_outbox_repository.py`, loại trừ bài test yêu cầu `TEST_DATABASE_URL` riêng): **186 passed, 1 skipped** (0 failures).
- `backend/.venv/Scripts/python.exe scripts/verify-n5-handover.py`: **PASS** (5/5 workflow exports hợp lệ, 0 credentials thật bị lộ).
- `backend/.venv/Scripts/ruff.exe check` trên toàn bộ mã nguồn N5 mới/sửa: **0 errors**.
- Kiểm tra phạm vi file (`git status`): **100% file thay đổi thuộc phạm vi N5** (`backend/app/automation/*`, `backend/tests/test_automation_nc10_e2e.py`, `docs/n5-runbook.md`, `docs/n5-nc10-report.md`, `scripts/verify-n5-nc10-e2e.py`, `scripts/setup-n5-n8n.ps1`), không sửa bất kỳ file nào của thành viên khác.
