"""
deps.py
-------
FastAPI Dependency Injection — menyediakan instance service yang sudah dikonfigurasi
ke endpoint via parameter fungsi. Pola ini memudahkan testing (bisa di-mock).
"""

from typing import Optional
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.config import settings
from app.db.client import get_database
from app.db.repositories.article_repo import ArticleRepository
from app.db.repositories.user_repo import UserRepository
from app.services.article_service import ArticleService


_bearer_scheme = HTTPBearer(auto_error=False)


def get_article_repo(
    db: AsyncIOMotorDatabase = Depends(get_database),
) -> ArticleRepository:
    """Menyediakan instance ArticleRepository yang sudah terhubung ke database."""
    return ArticleRepository(db)


def get_article_service(
    repo: ArticleRepository = Depends(get_article_repo),
) -> ArticleService:
    """Menyediakan instance ArticleService yang sudah terhubung ke repository."""
    return ArticleService(repo)


def get_user_repo(
    db: AsyncIOMotorDatabase = Depends(get_database),
) -> UserRepository:
    """Menyediakan instance UserRepository yang sudah terhubung ke database."""
    return UserRepository(db)


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
    user_repo: UserRepository = Depends(get_user_repo),
) -> dict:
    """
    Dependency untuk mendapatkan user terverifikasi yang sedang login dari JWT Bearer token.
    Mengembalikan HTTP 401 jika token tidak ada, tidak valid, atau user belum terverifikasi.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise credentials_exception

    token = credentials.credentials
    try:
        payload = jwt.decode(
            token,
            settings.secret_key,
            algorithms=[settings.algorithm],
        )
        email: Optional[str] = payload.get("sub")
        if not email:
            raise credentials_exception
    except JWTError:
        raise credentials_exception

    user = await user_repo.get_by_email(email)
    if user is None or not user.get("is_verified"):
        raise credentials_exception

    return user
