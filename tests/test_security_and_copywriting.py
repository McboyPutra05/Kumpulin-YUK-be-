from datetime import datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from bson import ObjectId
from fastapi.testclient import TestClient

from app.api.deps import get_user_repo
from app.db.client import get_database
from app.main import app
from app.services.auth_service import AuthService


class FakeUserRepo:
    def __init__(self, user_doc):
        self.user_doc = user_doc
        self.attempts = 0
        self.cleared = False

    async def get_by_email(self, email: str):
        if email.strip().lower() == self.user_doc["email"]:
            return self.user_doc
        return None

    async def increment_verification_attempts(self, user_id: str) -> int:
        self.attempts += 1
        return self.attempts

    async def clear_verification_code(self, user_id: str) -> None:
        self.cleared = True


def test_unauthenticated_requests_rejected_401():
    app.dependency_overrides[get_database] = lambda: MagicMock()
    client = TestClient(app, raise_server_exceptions=True)

    try:
        protected_calls = [
            ("GET", "/api/v1/auth/me"),
            ("GET", "/api/v1/articles/"),
            ("POST", "/api/v1/scrape/", {"date": "2026-11-30", "sources": ["kompas"]}),
            ("GET", "/api/v1/copywriting/library"),
            ("POST", "/api/v1/copywriting/generate", {"prompt": "Buat promo diskon"}),
        ]

        for call in protected_calls:
            method = call[0]
            url = call[1]
            json_body = call[2] if len(call) > 2 else None
            resp = client.request(method, url, json=json_body)
            assert resp.status_code == 401, f"Expected 401 for {method} {url}, got {resp.status_code}"
    finally:
        app.dependency_overrides.clear()


def test_auth_me_with_valid_token():
    fake_user = {
        "_id": ObjectId(),
        "name": "Tester",
        "email": "tester@example.com",
        "is_verified": True,
        "created_at": datetime(2026, 11, 30, 10, 0, 0),
    }
    fake_repo = FakeUserRepo(fake_user)
    app.dependency_overrides[get_user_repo] = lambda: fake_repo

    try:
        token = AuthService.create_access_token({"sub": "tester@example.com"})
        client = TestClient(app)
        resp = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["email"] == "tester@example.com"
        assert data["name"] == "Tester"
        assert data["is_verified"] is True
    finally:
        app.dependency_overrides.clear()


def test_copywriting_library_authenticated():
    fake_user = {
        "_id": ObjectId(),
        "name": "Tester",
        "email": "tester@example.com",
        "is_verified": True,
        "created_at": datetime(2026, 11, 30, 10, 0, 0),
    }
    fake_repo = FakeUserRepo(fake_user)
    app.dependency_overrides[get_user_repo] = lambda: fake_repo

    try:
        token = AuthService.create_access_token({"sub": "tester@example.com"})
        client = TestClient(app)
        resp = client.get(
            "/api/v1/copywriting/library",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["categories"]) == 10
        assert data["total_templates"] == 59
        assert len(data["hook_groups"]) == 7
        assert len(data["formulas"]) >= 8
    finally:
        app.dependency_overrides.clear()


def test_verify_otp_brute_force_protection():
    fake_user = {
        "_id": ObjectId(),
        "name": "Tester",
        "email": "tester@example.com",
        "is_verified": False,
        "verification_code": "123456",
        "verification_code_expires_at": datetime(2099, 1, 1, 0, 0, 0),
        "created_at": datetime(2026, 11, 30, 10, 0, 0),
    }
    fake_repo = FakeUserRepo(fake_user)
    app.dependency_overrides[get_user_repo] = lambda: fake_repo

    try:
        client = TestClient(app)
        for i in range(4):
            resp = client.post(
                "/api/v1/auth/verify",
                json={"email": "tester@example.com", "code": "000000"},
            )
            assert resp.status_code == 400

        # Percobaan ke-5 harus memicu 429 dan menghapus OTP
        resp = client.post(
            "/api/v1/auth/verify",
            json={"email": "tester@example.com", "code": "000000"},
        )
        assert resp.status_code == 429
        assert fake_repo.cleared is True
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_user_repo_get_by_email_no_regex():
    from app.db.repositories.user_repo import UserRepository

    mock_collection = MagicMock()
    mock_collection.find_one = AsyncMock(return_value=None)
    mock_db = {"users": mock_collection}

    repo = UserRepository(mock_db)
    await repo.get_by_email("  User.*@Example.COM ")

    mock_collection.find_one.assert_awaited_once_with({"email": "user.*@example.com"})
