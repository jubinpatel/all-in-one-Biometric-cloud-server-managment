from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select

from server.config import settings
from server.db import Base, SessionLocal, engine
from server.models import AdminUser
from server.routers import auth, devices, operations, punches
from server.security import hash_password
from server.services.workers import start_background_workers, stop_background_workers

STATIC_DIR = Path(__file__).parent / "static"


def bootstrap_database() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        existing_admin = db.execute(select(AdminUser).limit(1)).scalar_one_or_none()
        if not existing_admin:
            db.add(
                AdminUser(
                    username=settings.DEFAULT_ADMIN_USER,
                    password_hash=hash_password(settings.DEFAULT_ADMIN_PASSWORD),
                    full_name="Default Super Administrator",
                    role="superadmin",
                    is_active=True,
                )
            )
            db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_: FastAPI):
    bootstrap_database()
    start_background_workers()
    try:
        yield
    finally:
        stop_background_workers()


app = FastAPI(
    title=settings.APP_NAME,
    version="2.0.0",
    description="Multi-Device Cloud Admin Panel, Operations Console & MSSQL Sync Engine for Dahua Biometrics",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(devices.router)
app.include_router(operations.router)
app.include_router(punches.router)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/health")
def health_check():
    return {"status": "healthy", "db_engine": settings.DB_ENGINE}


@app.get("/")
def serve_admin_ui():
    return FileResponse(str(STATIC_DIR / "index.html"))
