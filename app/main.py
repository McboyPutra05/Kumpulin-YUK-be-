"""
main.py
-------
Entry point untuk aplikasi FastAPI.
Di sini kita mendaftarkan semua router, middleware, dan event handler.
"""

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings, DEFAULT_SECRET_KEY
from app.db.client import connect_to_mongo, close_mongo_connection
from app.api.v1.router import api_v1_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Lifespan context manager untuk mengelola startup dan shutdown aplikasi.
    - Startup: Membuka koneksi ke MongoDB.
    - Shutdown: Menutup koneksi ke MongoDB dengan bersih.
    """
    # --- Startup ---
    print(f"[START] Starting {settings.app_name} v{settings.app_version} ({settings.app_env})...")
    print(f"[CORS] Allowed origins: {settings.cors_origins}")
    if settings.secret_key == DEFAULT_SECRET_KEY:
        print("[WARNING] SECRET_KEY masih default. Set SECRET_KEY di environment production!")

    await connect_to_mongo()

    # Setup Indexes (tidak membuat server crash jika DB belum siap)
    try:
        from app.db.client import get_database
        from app.db.repositories.user_repo import UserRepository
        db = get_database()
        user_repo = UserRepository(db)
        await user_repo.setup_indexes()
    except Exception as e:
        print(f"[WARNING] Gagal membuat index MongoDB: {e}")
    
    yield  # Aplikasi berjalan di sini
    
    # --- Shutdown ---
    print("[STOP] Shutting down application...")
    await close_mongo_connection()
    print("[OK] Database connection closed.")


# Inisialisasi aplikasi FastAPI
app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="API untuk News Aggregator & Summarizer dari portal berita Indonesia.",
    docs_url="/docs",       # Swagger UI tersedia di /docs
    redoc_url="/redoc",     # ReDoc tersedia di /redoc
    lifespan=lifespan,
)

# --- Middleware ---
# Konfigurasi CORS agar frontend (Next.js) bisa mengakses API ini
# Origin dibaca dari env ALLOWED_ORIGINS (fallback "*").
# Auth memakai header Authorization (bukan cookie), sehingga credentials
# hanya diaktifkan jika origin didefinisikan spesifik (bukan wildcard).
_cors_origins = settings.cors_origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials="*" not in _cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Router ---
# Semua endpoint API v1 dikelompokkan di bawah prefix /api/v1
app.include_router(api_v1_router, prefix="/api/v1")


@app.get("/", tags=["Health"])
async def root():
    """Root endpoint — dipakai Azure App Service untuk warm-up / health probe."""
    return {"status": "ok", "app": settings.app_name, "docs": "/docs"}


@app.get("/health", tags=["Health"])
async def health_check():
    """
    Endpoint untuk mengecek status aplikasi.
    Berguna untuk monitoring dan readiness probe.
    """
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": settings.app_version,
        "environment": settings.app_env,
    }
