from contextlib import asynccontextmanager
import os

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from app.auth import get_escalation_runner
from app.config import settings
from app.crud import init_admin, init_departments
from app.database import get_db, init_db
from app.models import User
from app.routes import admin_extra, complaints, notifications, staff, users
from app.services.escalation_service import run_escalation


@asynccontextmanager
async def lifespan(app: FastAPI):
    db_dep = app.dependency_overrides.get(get_db)
    if db_dep is None:
        init_db()
        db_dep = get_db
    db_gen = db_dep()
    db = next(db_gen)
    try:
        init_admin(db, settings.ADMIN_USERNAME, settings.ADMIN_PASSWORD)
        init_departments(db)
        run_escalation(db)
    finally:
        db_gen.close()

    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="AI-Powered University Grievance Management System",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

if os.path.exists(settings.UPLOAD_DIR):
    app.mount("/uploads", StaticFiles(directory=settings.UPLOAD_DIR), name="uploads")

app.include_router(users.router)
app.include_router(complaints.router)
app.include_router(staff.router)
app.include_router(notifications.router)
app.include_router(admin_extra.router)


@app.post("/api/admin/run-escalation")
def run_escalation_now(
    current_user: User = Depends(get_escalation_runner),
    db: Session = Depends(get_db),
):
    return run_escalation(db)


@app.get("/")
def root():
    return {
        "message": f"Welcome to {settings.APP_NAME} API",
        "version": settings.APP_VERSION,
        "docs": "/docs",
        "health": "/api/users/health",
    }


@app.get("/api/health")
def health():
    return {"status": "healthy", "service": settings.APP_NAME, "version": settings.APP_VERSION}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=settings.DEBUG)
