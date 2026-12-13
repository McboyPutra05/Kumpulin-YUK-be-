from datetime import datetime, timezone
from typing import Optional
from motor.motor_asyncio import AsyncIOMotorDatabase
from bson import ObjectId

from app.models.user import UserCreate


def _utc_now() -> datetime:
    """Mengembalikan UTC datetime naive agar konsisten dengan storage PyMongo."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class UserRepository:
    def __init__(self, db: AsyncIOMotorDatabase):
        self.collection = db["users"]

    async def get_by_email(self, email: str) -> Optional[dict]:
        """Ambil user berdasarkan email (exact match lowercase, aman dari ReDoS)."""
        normalized_email = email.strip().lower()
        return await self.collection.find_one({"email": normalized_email})

    async def get_by_id(self, user_id: str) -> Optional[dict]:
        """Ambil user berdasarkan ID."""
        if not ObjectId.is_valid(user_id):
            return None
        return await self.collection.find_one({"_id": ObjectId(user_id)})

    async def create(
        self,
        user_in: UserCreate,
        hashed_password: str,
        verification_code: str,
        code_expires_at: datetime,
    ) -> str:
        """Simpan user baru dengan status belum terverifikasi."""
        user_doc = {
            "name": user_in.name.strip(),
            "email": user_in.email.strip().lower(),
            "hashed_password": hashed_password,
            "is_verified": False,
            "verification_code": verification_code,
            "verification_code_expires_at": code_expires_at,
            "failed_verification_attempts": 0,
            "created_at": _utc_now(),
        }
        result = await self.collection.insert_one(user_doc)
        return str(result.inserted_id)

    async def mark_verified(self, user_id: str) -> bool:
        """Tandai user sudah terverifikasi dan hapus kode OTP."""
        if not ObjectId.is_valid(user_id):
            return False
        result = await self.collection.update_one(
            {"_id": ObjectId(user_id)},
            {
                "$set": {"is_verified": True},
                "$unset": {
                    "verification_code": "",
                    "verification_code_expires_at": "",
                    "failed_verification_attempts": "",
                },
            },
        )
        return result.modified_count > 0

    async def update_verification_code(
        self, user_id: str, new_code: str, code_expires_at: datetime
    ) -> bool:
        """Update kode OTP baru dan reset counter percobaan gagal."""
        if not ObjectId.is_valid(user_id):
            return False
        result = await self.collection.update_one(
            {"_id": ObjectId(user_id)},
            {
                "$set": {
                    "verification_code": new_code,
                    "verification_code_expires_at": code_expires_at,
                    "failed_verification_attempts": 0,
                }
            },
        )
        return result.modified_count > 0

    async def increment_verification_attempts(self, user_id: str) -> int:
        """Tambah counter gagal verifikasi OTP dan return total percobaan."""
        if not ObjectId.is_valid(user_id):
            return 0
        updated = await self.collection.find_one_and_update(
            {"_id": ObjectId(user_id)},
            {"$inc": {"failed_verification_attempts": 1}},
            return_document=True,
        )
        return int(updated.get("failed_verification_attempts", 1)) if updated else 1

    async def clear_verification_code(self, user_id: str) -> None:
        """Hapus kode OTP jika melebihi batas percobaan (anti brute-force)."""
        if not ObjectId.is_valid(user_id):
            return
        await self.collection.update_one(
            {"_id": ObjectId(user_id)},
            {
                "$unset": {
                    "verification_code": "",
                    "verification_code_expires_at": "",
                }
            },
        )

    async def setup_indexes(self):
        """Buat index unique untuk email."""
        await self.collection.create_index("email", unique=True)
        print("[OK] MongoDB indexes created for 'users' collection.")
