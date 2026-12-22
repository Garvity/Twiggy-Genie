"""FastAPI route contract tests for auth, profile, and eval token (no DB required)."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_session
from app.core.config import settings
from app.core.security import create_access_token, decode_access_token
from app.main import app
from app.models import User


class _FakeScalars:
    def __init__(self, items: list[Any]) -> None:
        self._items = items

    def first(self) -> Any | None:
        return self._items[0] if self._items else None


class _FakeSession:
    """Minimal in-memory AsyncSession stand-in for HTTP contract tests."""

    def __init__(self) -> None:
        self.users: dict[uuid.UUID, User] = {}

    async def get(self, _model: Any, pk: uuid.UUID) -> User | None:
        return self.users.get(pk)

    async def scalars(self, _stmt: Any) -> _FakeScalars:
        # Match tests that exercise new-user creation (empty lookup).
        return _FakeScalars([])

    def add(self, obj: User) -> None:
        if obj.id is None:
            obj.id = uuid.uuid4()
        self.users[obj.id] = obj

    async def commit(self) -> None:
        pass

    async def refresh(self, _obj: Any) -> None:
        pass


@pytest.fixture
def fake_session() -> _FakeSession:
    return _FakeSession()


@pytest.fixture
def client(fake_session: _FakeSession) -> Any:
    async def _override_session() -> Any:
        yield fake_session

    app.dependency_overrides[get_session] = _override_session
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def test_eval_token_returns_strict_contract_shape(
    client: TestClient,
    fake_session: _FakeSession,
) -> None:
    res = client.post(
        "/api/eval/token",
        json={"diet": "jain", "allergens": ["Peanuts"], "city": "Bangalore", "budget": 450},
    )
    assert res.status_code == 200
    body = res.json()
    assert set(body.keys()) == {"token"}

    payload = decode_access_token(body["token"])
    assert payload.kind == "eval"
    user = fake_session.users[payload.user_id]
    assert user.is_eval is True
    assert user.diet == "jain"
    assert user.allergens == ["peanut"]
    assert user.city == "Bengaluru"
    assert user.default_budget_paise == 45_000


def test_eval_token_creates_fresh_user_every_time(
    client: TestClient,
    fake_session: _FakeSession,
) -> None:
    r1 = client.post("/api/eval/token", json={"diet": "veg", "city": "Mumbai", "budget": 300})
    r2 = client.post("/api/eval/token", json={"diet": "veg", "city": "Mumbai", "budget": 300})
    assert r1.status_code == 200 and r2.status_code == 200
    id1 = decode_access_token(r1.json()["token"]).user_id
    id2 = decode_access_token(r2.json()["token"]).user_id
    assert id1 != id2
    assert len(fake_session.users) == 2


def test_eval_token_respects_disabled_flag(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "eval_enabled", False)
    res = client.post("/api/eval/token", json={"diet": "veg", "city": "Bengaluru", "budget": 500})
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "FORBIDDEN"


def test_eval_token_rejects_invalid_diet(client: TestClient) -> None:
    res = client.post(
        "/api/eval/token",
        json={"diet": "carnivore", "city": "Bengaluru", "budget": 500},
    )
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "VALIDATION_ERROR"


def test_profile_requires_valid_bearer_token(client: TestClient) -> None:
    assert client.get("/api/profile").status_code == 401
    assert (
        client.get("/api/profile", headers={"Authorization": "Bearer bad-token"}).status_code == 401
    )
    expired = create_access_token(uuid.uuid4(), kind="user", ttl_seconds=-5)
    assert (
        client.get("/api/profile", headers={"Authorization": f"Bearer {expired}"}).status_code
        == 401
    )


def test_profile_get_and_patch_normalizes_fields(client: TestClient) -> None:
    tok_res = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500},
    )
    token = tok_res.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    g = client.get("/api/profile", headers=headers)
    assert g.status_code == 200
    assert g.json()["diet"] == "veg"

    p = client.patch(
        "/api/profile",
        headers=headers,
        json={
            "city": "Bombay",
            "allergens": ["groundnuts", "Tree Nuts"],
            "diet": "eggetarian",
            "default_budget_paise": 75000,
        },
    )
    assert p.status_code == 200
    data = p.json()
    assert data["city"] == "Mumbai"
    assert data["allergens"] == ["peanut", "tree_nut"]
    assert data["diet"] == "eggetarian"
    assert data["default_budget_paise"] == 75000
    assert data["lat"] is not None and data["lng"] is not None


def test_firebase_exchange_route_returns_jwt(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.api.routes import auth as auth_route

    async def _fake_exchange(_session: Any, id_token: str) -> tuple[str, User, bool]:
        assert id_token == "valid-fb-token"
        user = User(id=uuid.uuid4(), firebase_uid="fb-123", name="Garv", city="Bengaluru")
        return create_access_token(user.id, kind="user"), user, True

    monkeypatch.setattr(auth_route, "exchange_firebase_token", _fake_exchange)
    res = client.post("/api/auth/firebase", json={"id_token": "valid-fb-token"})
    assert res.status_code == 200
    body = res.json()
    assert body["token_type"] == "bearer"
    assert body["is_new_user"] is True
    assert decode_access_token(body["token"]).kind == "user"
