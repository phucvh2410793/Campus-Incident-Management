from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.admin.catalog_router import router as catalog_router
from app.admin.router import router as admin_router
from app.auth.errors import UnauthenticatedError, unauthenticated_response
from app.auth.router import router as auth_router
from app.automation.operator_router import router as automation_operator_router
from app.automation.router import router as internal_router
from app.comments.router import router as comments_router
from app.core.config import get_settings
from app.db import engine
from app.evidence.router import router as evidence_router
from app.incidents.experience import router as reporter_experience_router
from app.incidents.router import router as incidents_router
from app.incidents.updates import router as incident_updates_router
from app.workflow.directory import router as assignment_directory_router
from app.workflow.router import router as workflow_router


def check_database() -> None:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    engine.dispose()


settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    lifespan=lifespan,
)

app.add_exception_handler(UnauthenticatedError, unauthenticated_response)

# Authentication routes: login and other auth endpoints.
app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(catalog_router)

# Internal service routes: n8n automation and callback endpoints (N5 ownership).
app.include_router(internal_router)
app.include_router(automation_operator_router)
app.include_router(assignment_directory_router)
app.include_router(incidents_router)
app.include_router(reporter_experience_router)
app.include_router(comments_router)
app.include_router(incident_updates_router)
app.include_router(evidence_router)

app.add_middleware(
    CORSMiddleware,
    expose_headers=["X-Request-ID"],
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "Idempotency-Key",
        "Draft-Version",
        "X-Request-ID",
    ],
)


@app.get("/api/v1/health/live", tags=["health"])
def liveness():
    return {
        "status": "ok",
        "service": "campus-incident-management-api",
    }


@app.get("/api/v1/health/ready", tags=["health"])
def readiness():
    try:
        check_database()
    except SQLAlchemyError:
        return JSONResponse(
            status_code=503,
            content={"status": "unavailable"},
        )

    return {
        "status": "ok",
        "database": "reachable",
    }


app.include_router(workflow_router)
