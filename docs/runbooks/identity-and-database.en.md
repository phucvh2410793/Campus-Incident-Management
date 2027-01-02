# Accounts and PostgreSQL

**English** · [Tiếng Việt](identity-and-database.md)

Run the PowerShell commands from the repository root. Rehearse restores in a separate database. Keep passwords out of Git and documentation.

## Seed demo accounts

Create `.env` using the [development setup guide](../development.en.md), then run:

```powershell
docker compose up -d postgres
docker compose run --rm migrate
docker compose --profile demo run --rm seed-demo
```

The seed creates a reporter, handler, department manager, triage manager and administrator. It reads passwords from `CIM_DEMO_*_PASSWORD` and can be rerun without duplicating accounts.

To add dynamic categories, sample locations and handlers for each department:

```powershell
cd backend
.venv\Scripts\python.exe -m app.auth.seed_extension
cd ..
```

The command reads `CIM_EXTENSION_HANDLER_PASSWORD` or `CIM_DEMO_HANDLER_PASSWORD`. For a larger permission-test dataset, set `CIM_LARGE_SEED_PASSWORD` and point `DATABASE_URL` to a test database:

```powershell
cd backend
.venv\Scripts\python.exe -c "import os; from app.db import SessionLocal; from app.auth.seed_large import seed_large_dataset; db=SessionLocal(); seed_large_dataset(db, os.environ['CIM_LARGE_SEED_PASSWORD']); db.commit(); db.close()"
cd ..
```

## Back up

Set `DATABASE_URL` to the source database and save the archive outside the repository. Stop the backend and worker first when you need a database snapshot consistent with the evidence files.

```powershell
cd backend
.venv\Scripts\python.exe scripts\backup_db.py --out "D:\cim-backup\database.sql.gz"
cd ..
```

The script needs `pg_dump` on PATH. Back up the separate evidence volume as well. See [evidence operations](../n2-operations.md).

## Restore to a clean database

Create a new database, point `DATABASE_URL` to it, then run:

```powershell
cd backend
.venv\Scripts\python.exe scripts\restore_db.py --input "D:\cim-backup\database.sql.gz"
.venv\Scripts\python.exe scripts\verify_restore.py
cd ..
```

The verification script counts departments and users, checks four roles, verifies the large seed password when configured and checks the category and location tables if their migration was applied. With demo accounts, sign in as each role through `POST /api/v1/auth/login`. Verify the evidence inventory before bringing the backend back online.
