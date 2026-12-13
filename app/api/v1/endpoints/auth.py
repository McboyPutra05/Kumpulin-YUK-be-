import asyncio
import secrets
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_current_user, get_user_repo
from app.db.repositories.user_repo import UserRepository
from app.models.user import (
    UserCreate,
    UserLogin,
    UserResponse,
    Token,
    VerifyCodeRequest,
    ResendCodeRequest,
)
from app.services.auth_service import AuthService

router = APIRouter()

MAX_VERIFICATION_ATTEMPTS = 5


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


@router.post("/register", status_code=status.HTTP_201_CREATED)
async def register_user(
    user_in: UserCreate,
    user_repo: UserRepository = Depends(get_user_repo),
):
    """Register user baru dan kirim kode verifikasi ke email."""
    existing_user = await user_repo.get_by_email(user_in.email)
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email sudah terdaftar",
        )

    hashed_password = AuthService.get_password_hash(user_in.password)
    code = AuthService.generate_verification_code()
    expires_at = _utc_now_naive() + timedelta(minutes=10)

    await user_repo.create(user_in, hashed_password, code, expires_at)

    # Jalankan SMTP di thread terpisah agar tidak memblokir event loop
    email_sent = await asyncio.to_thread(
        AuthService.send_verification_email, user_in.email, code
    )
    if not email_sent:
        print(f"[WARNING] Gagal mengirim email ke {user_in.email}")

    return {
        "message": "Registrasi berhasil. Silakan cek email Anda untuk kode verifikasi."
    }


@router.post("/verify")
async def verify_email(
    req: VerifyCodeRequest,
    user_repo: UserRepository = Depends(get_user_repo),
):
    """Verifikasi email menggunakan kode OTP yang dikirim."""
    user = await user_repo.get_by_email(req.email)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User tidak ditemukan"
        )

    if user.get("is_verified"):
        return {"message": "Email sudah terverifikasi sebelumnya."}

    stored_code = user.get("verification_code")
    if not stored_code:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Kode verifikasi tidak tersedia atau sudah hangus. Silakan kirim ulang kode.",
        )

    expires_at = user.get("verification_code_expires_at")
    if expires_at:
        if expires_at.tzinfo is not None:
            expires_at = expires_at.astimezone(timezone.utc).replace(tzinfo=None)
        if expires_at < _utc_now_naive():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Kode verifikasi sudah kadaluarsa",
            )

    if not secrets.compare_digest(str(stored_code), req.code.strip()):
        attempts = await user_repo.increment_verification_attempts(str(user["_id"]))
        if attempts >= MAX_VERIFICATION_ATTEMPTS:
            await user_repo.clear_verification_code(str(user["_id"]))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Terlalu banyak percobaan salah. Silakan minta kode verifikasi baru.",
            )
        remaining = MAX_VERIFICATION_ATTEMPTS - attempts
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Kode verifikasi salah ({remaining} percobaan tersisa).",
        )

    await user_repo.mark_verified(str(user["_id"]))
    return {"message": "Email berhasil diverifikasi. Silakan login."}


@router.post("/resend-code")
async def resend_verification_code(
    req: ResendCodeRequest,
    user_repo: UserRepository = Depends(get_user_repo),
):
    """Kirim ulang kode verifikasi ke email."""
    user = await user_repo.get_by_email(req.email)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User tidak ditemukan"
        )

    if user.get("is_verified"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Email sudah terverifikasi"
        )

    new_code = AuthService.generate_verification_code()
    expires_at = _utc_now_naive() + timedelta(minutes=10)

    await user_repo.update_verification_code(str(user["_id"]), new_code, expires_at)
    await asyncio.to_thread(AuthService.send_verification_email, req.email, new_code)

    return {"message": "Kode verifikasi baru telah dikirim ke email Anda."}


@router.post("/login", response_model=Token)
async def login(
    user_in: UserLogin,
    user_repo: UserRepository = Depends(get_user_repo),
):
    """Login untuk mendapatkan JWT Access Token."""
    user = await user_repo.get_by_email(user_in.email)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email atau password salah",
        )

    if not AuthService.verify_password(user_in.password, user.get("hashed_password", "")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email atau password salah",
        )

    if not user.get("is_verified"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Akun belum diverifikasi. Silakan cek email Anda.",
        )

    access_token = AuthService.create_access_token(data={"sub": user["email"]})

    return Token(
        access_token=access_token,
        token_type="bearer",
        user=UserResponse(
            id=str(user["_id"]),
            name=user["name"],
            email=user["email"],
            is_verified=user["is_verified"],
            created_at=user["created_at"],
        ),
    )


@router.get("/me", response_model=UserResponse)
async def get_my_profile(current_user: dict = Depends(get_current_user)):
    """Ambil data profil user yang sedang login."""
    return UserResponse(
        id=str(current_user["_id"]),
        name=current_user["name"],
        email=current_user["email"],
        is_verified=current_user["is_verified"],
        created_at=current_user["created_at"],
    )
