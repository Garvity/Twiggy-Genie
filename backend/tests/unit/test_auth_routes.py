"""FastAPI route contract tests for auth, profile, and user-linked MCP tokens."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_session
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
        return _FakeScalars([])

    def add(self, obj: User) -> None:
        if obj.id is None:
            obj.id = uuid.uuid4()
        self.users[obj.id] = obj

    async def commit(self) -> None:
        pass

    async def refresh(self, _obj: Any) -> None:
        pass


def _seed_registered_user(
    session: _FakeSession,
    *,
    name: str = "Garv",
    city: str = "Bengaluru",
    address: str | None = "12th Main, Indiranagar, Bengaluru",
    diet: str = "veg",
) -> tuple[User, str]:
    user = User(
        id=uuid.uuid4(),
        firebase_uid=f"fb-{uuid.uuid4().hex[:10]}",
        email=f"user-{uuid.uuid4().hex[:8]}@example.com",
        name=name,
        city=city,
        address=address,
        lat=12.97 if city else None,
        lng=77.59 if city else None,
        diet=diet,
        allergens=[],
        default_budget_paise=50_000,
    )
    session.add(user)
    return user, create_access_token(user.id, kind="user")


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


def test_eval_token_endpoint_creates_isolated_mcp_token(
    client: TestClient,
    fake_session: _FakeSession,
) -> None:
    res = client.post(
        "/api/eval/token",
        json={
            "diet": "eggetarian",
            "allergens": ["Peanuts", "Tree Nuts"],
            "city": "Bangalore",
            "budget": 500,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert set(body.keys()) == {"token"}
    payload = decode_access_token(body["token"])
    assert payload.kind == "mcp"
    created = fake_session.users[payload.user_id]
    assert created.is_eval is True
    assert created.diet == "eggetarian"
    assert created.allergens == ["peanut", "tree_nut"]
    assert created.city == "Bengaluru"
    assert created.address is not None
    assert created.default_budget_paise == 50_000
    # Eval MCP token is rejected on REST routes and cannot mint another MCP token.
    assert (
        client.get("/api/profile", headers={"Authorization": f"Bearer {body['token']}"}).status_code
        == 401
    )
    assert (
        client.post(
            "/api/auth/mcp-token",
            headers={"Authorization": f"Bearer {body['token']}"},
        ).status_code
        == 401
    )


def test_eval_token_endpoint_respects_eval_enabled_flag(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.api.routes import eval as eval_route

    monkeypatch.setattr(eval_route.settings, "eval_enabled", False)
    res = client.post(
        "/api/eval/token",
        json={"diet": "veg", "city": "Bengaluru", "budget": 500},
    )
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "FORBIDDEN"


def test_mcp_token_requires_authenticated_user(client: TestClient) -> None:
    assert client.post("/api/auth/mcp-token").status_code == 401
    assert (
        client.post(
            "/api/auth/mcp-token",
            headers={"Authorization": "Bearer bad-token"},
        ).status_code
        == 401
    )


def test_mcp_token_requires_complete_profile(
    client: TestClient,
    fake_session: _FakeSession,
) -> None:
    _user, token = _seed_registered_user(fake_session, city="", address=None)
    res = client.post(
        "/api/auth/mcp-token",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 403
    body = res.json()["error"]
    assert body["code"] == "PROFILE_INCOMPLETE"
    assert set(body["details"]["missing_fields"]) == {"city", "address"}


def test_mcp_token_is_bound_to_authenticated_user_and_expires(
    client: TestClient,
    fake_session: _FakeSession,
) -> None:
    user, token = _seed_registered_user(fake_session)
    res = client.post(
        "/api/auth/mcp-token",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["token_type"] == "bearer"
    assert body["user_id"] == str(user.id)
    assert body["expires_in_seconds"] > 0

    payload = decode_access_token(body["token"])
    assert payload.kind == "mcp"
    assert payload.user_id == user.id
    assert payload.jti is not None

    # An MCP token must not be usable on REST endpoints or to mint another MCP token.
    assert (
        client.post(
            "/api/auth/mcp-token",
            headers={"Authorization": f"Bearer {body['token']}"},
        ).status_code
        == 401
    )
    assert (
        client.get(
            "/api/profile",
            headers={"Authorization": f"Bearer {body['token']}"},
        ).status_code
        == 401
    )


def test_mcp_token_rejects_unregistered_account_without_identity(
    client: TestClient,
    fake_session: _FakeSession,
) -> None:
    anon = User(
        id=uuid.uuid4(),
        firebase_uid=None,
        email=None,
        name="Legacy",
        city="Bengaluru",
        address="MG Road",
        diet="veg",
        allergens=[],
        default_budget_paise=50_000,
    )
    fake_session.add(anon)
    token = create_access_token(anon.id, kind="user")
    res = client.post(
        "/api/auth/mcp-token",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "FORBIDDEN"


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


def test_profile_get_and_patch_normalizes_fields(
    client: TestClient,
    fake_session: _FakeSession,
) -> None:
    _user, token = _seed_registered_user(fake_session, diet="veg")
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
