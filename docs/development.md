# Thiết lập môi trường phát triển

[English](development.en.md) · **Tiếng Việt**

## Công cụ

- Docker Desktop với Linux containers và Docker Compose để chạy toàn bộ stack.
- Node.js 24 + npm cho frontend chạy trực tiếp.
- Python 3.14 cho backend chạy trực tiếp và kiểm thử.
- Git để quản lý source.

Frontend dùng `package-lock.json`; backend dùng `requirements.txt` và `requirements-dev.txt`. Sau khi đổi dependency, chạy lại lint, build và test.

## Chạy toàn bộ bằng Docker

Tại thư mục gốc, mở Docker Desktop và đợi engine sẵn sàng:

```powershell
docker version
powershell -ExecutionPolicy Bypass -File scripts/init-env.ps1
docker compose config --quiet
docker compose up --build -d --wait
```

`init-env.ps1` tạo `.env` bằng giá trị ngẫu nhiên và không ghi đè file cũ. Không đưa `.env` lên Git. Trên macOS/Linux, sao chép `.env.example` thành `.env` rồi tạo hai giá trị riêng bằng `openssl rand -hex 32`.

Compose chạy PostgreSQL, migration, backend rồi frontend; n8n chạy riêng. Nếu migration lỗi, xem log của `migrate`.

| Dịch vụ | Địa chỉ trên máy phát triển |
| --- | --- |
| Frontend | http://localhost:5173 |
| API docs | http://localhost:8000/docs |
| API liveness | http://localhost:8000/api/v1/health/live |
| API database readiness | http://localhost:8000/api/v1/health/ready |
| n8n | http://localhost:5678 |
| PostgreSQL | localhost:15432 |

Cổng PostgreSQL trên máy là `15432`, trong Docker là `5432`. Nếu đổi `POSTGRES_PORT` trong `.env`, cập nhật cả `backend/.env` khi chạy backend trực tiếp.

Frontend chạy bằng Vite dev server. n8n yêu cầu tạo owner account ở lần truy cập đầu tiên. Tài khoản demo chỉ được tạo khi chạy lệnh seed riêng bên dưới.

## Seed tài khoản demo N1

Migration `154cfddf3634` đã tạo bảng `user_sessions`. Sau khi migrate, chạy seed riêng:

```powershell
docker compose --profile demo run --build --rm seed-demo
```

`scripts/init-env.ps1` tạo năm mật khẩu ngẫu nhiên trong `.env` (file này bị Git bỏ qua). Nếu `.env` đã tồn tại từ trước, thêm năm biến `CIM_DEMO_*_PASSWORD` theo `.env.example` và đặt **năm mật khẩu khác nhau**, mỗi mật khẩu tối thiểu 12 ký tự. Trên macOS/Linux, điền các biến này vào `.env` bằng giá trị từ `openssl rand -hex 32`. Không dùng chuỗi placeholder trong `.env.example` và không commit `.env`.

Seed tạo bốn bộ phận và năm tài khoản giả với ID khớp `docs/fixtures/principals.json`:

| Email đăng nhập | Vai trò | Bộ phận | Biến mật khẩu |
| --- | --- | --- | --- |
| `reporter@demo.invalid` | Reporter | — | `CIM_DEMO_REPORTER_PASSWORD` |
| `handler@demo.invalid` | Handler | Cơ sở vật chất | `CIM_DEMO_HANDLER_PASSWORD` |
| `manager@demo.invalid` | Department Manager | Điện và an toàn | `CIM_DEMO_MANAGER_PASSWORD` |
| `admin@demo.invalid` | Administrator | — | `CIM_DEMO_ADMIN_PASSWORD` |
| `triage.manager@demo.invalid` | Department Manager | Hàng đợi phân loại thủ công | `CIM_DEMO_TRIAGE_MANAGER_PASSWORD` |

Chạy seed lần hai sẽ báo `0 departments and 0 users created`. ID và hash mật khẩu giữ nguyên. Seed dừng và rollback nếu ID/email hoặc mật khẩu cấu hình không khớp dữ liệu đã có; việc đổi mật khẩu tài khoản thuộc quy trình quản trị sau này. Lệnh này chỉ dành cho database demo; không chạy trên database thật.

## Frontend chạy trực tiếp

```powershell
cd frontend
npm ci
npm run dev
```

Vite proxy `/api` đến `http://127.0.0.1:8000`. Nếu backend chạy ở địa chỉ khác, đổi `API_PROXY_TARGET` trong `frontend/.env`. Không đưa secrets vào biến `VITE_*`; chúng được bundle vào frontend.

## Backend chạy trực tiếp

Khởi động PostgreSQL qua Compose trước; không chạy đồng thời hai backend trên cổng 8000:

```powershell
# Từ thư mục gốc sau khi tạo .env
docker compose up -d postgres
cd backend
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements-dev.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
# Sửa DATABASE_URL trong backend/.env để khớp user/password/database ở root .env.
.venv/Scripts/alembic.exe upgrade head
.venv/Scripts/python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Lệnh sao chép env chỉ thực hiện khi file chưa có; giữ cấu hình đã sửa trong lần chạy sau. Linux/macOS dùng `python3 -m venv .venv`, `.venv/bin/python`, `.venv/bin/alembic` và `.venv/bin/ruff`.

Liveness không cần PostgreSQL. Readiness trả 503 khi mất kết nối DB và không lộ password.

## Kiểm tra

Trước khi chạy toàn bộ pytest, tạo PostgreSQL database riêng tên
`campus_incident_test`, chạy `alembic upgrade head` trên database đó và đặt
`TEST_DATABASE_URL` trỏ vào nó. Các test auth API không dùng database ứng dụng.

```powershell
# Từ frontend/
npm run lint
npm test
npm run build

# Từ backend/
.venv/Scripts/ruff.exe check .
.venv/Scripts/ruff.exe format --check .
.venv/Scripts/python.exe -m pytest -q
.venv/Scripts/alembic.exe upgrade head --sql
```

`--sql` chỉ in SQL. Để kiểm tra database đang chạy:

```powershell
.venv/Scripts/alembic.exe upgrade head
.venv/Scripts/alembic.exe current
```

`alembic check` so sánh model với database sau khi đã chạy migration N2-W2.
Để seed 30 incident giả cho thử phân trang, tạo reporter demo trước rồi xem
[hướng dẫn seed N2](incident-data-model.md#migration-và-seed-w2).

Chỉ chạy kiểm tra downgrade trên database thử nghiệm riêng; không chạy trên dữ liệu nhóm đang dùng.

## Smoke check HTTP không cần Docker

Từ thư mục gốc, sau khi cài dependencies frontend và backend:

```powershell
backend/.venv/Scripts/python.exe scripts/smoke-check.py
```

Script dùng cổng 18100/15173 để kiểm tra HTML và proxy `/api`, rồi dừng hai process. Kiểm tra này không render UI trong trình duyệt.

## Log, dừng và troubleshooting

```powershell
# Từ thư mục gốc
docker compose logs --tail 100 backend migrate postgres
docker compose logs --tail 100 n8n
docker compose down
```

`down` giữ các named volume. Không dùng `down -v` nếu cần giữ dữ liệu. Backup/restore production chưa được triển khai; các mảng N1 (PostgreSQL), N2 (evidence) và N5 (n8n) phải thử khôi phục ở W11 theo [kế hoạch](KE_HOACH_CONG_VIEC.md) trước khi sử dụng dữ liệu thật.

File bằng chứng nằm trong volume Docker `evidence_data` tại `/app/private_evidence`, tách khỏi `postgres_data`. Khi backup hoặc chuyển máy cần giữ cả hai volume cùng thời điểm; chỉ backup PostgreSQL sẽ thiếu file. `docker compose down` giữ volume, còn `down -v` xóa cả dữ liệu và file.

| Vấn đề | Kiểm tra |
| --- | --- |
| Không kết nối Docker engine | Mở Docker Desktop, chọn Linux containers, chạy lại `docker version` |
| Compose yêu cầu biến môi trường | Chạy script tạo `.env`; kiểm tra đúng thư mục gốc |
| Cổng đã bị chiếm | Kiểm tra ứng dụng trên 5173/8000/15432/5678; dừng instance trùng hoặc cập nhật port/proxy đồng bộ |
| Readiness trả 503 | Kiểm tra PostgreSQL, credentials và URL host/container |
| Đổi password trong .env nhưng DB vẫn dùng password cũ | Volume PostgreSQL đã được khởi tạo; đổi password trong DB và config đồng bộ, không xóa volume tùy tiện |
| Frontend báo API offline | Kiểm tra backend liveness và Vite proxy; nếu build preview thì không có proxy dev server |
| Workflow không gọi được backend | Bên trong Compose dùng `http://backend:8000`, không dùng localhost |

`npm run preview` chỉ xem build tĩnh; `/api` chưa có proxy production. Để thử luồng frontend/API hiện tại, dùng `npm run dev` hoặc Compose.
