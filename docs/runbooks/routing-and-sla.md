# Phân tuyến và SLA

Bộ quy tắc `demo-v1` tiếp tục phân tuyến tự động ba biểu mẫu rò nước, nguy cơ điện và phishing. Báo cáo chung chưa khớp rule vào hàng đợi phân loại thủ công. Nhân viên triage chọn bộ phận và priority, ghi lý do trong lịch sử rule evaluation.

```mermaid
flowchart TD
  Report[Báo cáo mới] --> Rules{Khớp quy tắc?}
  Rules -->|Có| Ack[Bộ phận và hạn tiếp nhận]
  Rules -->|Chưa| Review[Hàng đợi và hạn review theo danh mục]
  Review --> Triage[Nhân viên triage chọn bộ phận và priority]
  Triage --> Ack
  Ack --> Receive[Nhân viên tiếp nhận]
```

| Hạn | Nhóm | Tính từ lúc gửi |
|---|---|---:|
| Review thủ công | `facility_damage`, `sanitation` | 30 phút |
| Review thủ công | `student_service` | 1 giờ |
| Review thủ công | `lost_found` | 2 giờ |
| Review thủ công | Danh mục còn lại và danh mục mới | 15 phút |
| Tiếp nhận | `p1` / `p2` / `p3` | 15 phút / 2 giờ / 8 giờ |

Backend tính theo UTC. Khi yêu cầu người báo bổ sung, đồng hồ tiếp tục chạy. Khi đã có priority, job kiểm hạn tiếp nhận. Khi chưa có priority và còn chờ triage, job kiểm hạn review. Job khóa hồ sơ lúc cập nhật và dùng giới hạn một escalation cấp 1 mỗi hồ sơ để tránh gửi trùng. Hồ sơ đã tiếp nhận, giải quyết hoặc đóng rời khỏi tập cần kiểm tra.

**Demo**. Gửi báo cáo mất thẻ và kiểm tra hồ sơ vào hàng đợi thủ công với hạn review hai giờ. Triage sang bộ phận tiếp nhận ở `p2` rồi kiểm tra hạn tiếp nhận và lịch sử đổi bộ phận. Gửi lại cùng idempotency key và chạy lại job để kiểm tra số bản ghi không tăng.

**Kiểm thử**. Chạy `test_n3_nc10_sla_policy.py`, `test_n3_w8_w9_api.py`, `test_n3_storage.py` và `test_workflow_concurrency_pg.py` trên PostgreSQL đã migrate. Các bài test đối chiếu route cho từng danh mục mới và ba danh mục cũ, replay, đổi bộ phận/priority, biên UTC, yêu cầu bổ sung và thao tác tiếp nhận đồng thời.
