"""How the two admin sockets close, over a real test socket.

A refused token and a user who is not an admin close 1008. A token the server
could not check closes 1013 by qontinui-web's shared rule, which runs here for
real. Expected codes and texts are literals: they are what clients see.

``WebSocket.close`` is counted rather than the frames on the wire: Starlette
raises on a second close instead of sending it, so a handler that closes twice
still puts one frame on the wire.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException, WebSocket
from fastapi.testclient import TestClient
from qontinui_cloud_control.routes import admin_ws
from starlette.websockets import WebSocketDisconnect

TEMPORARY = "Temporary server failure, please try again"
TEMPORARY_REASON = (
    "authentication_unavailable: Temporary server failure, please try again"
)

ROUTES = {
    "health": "/admin/ws/admin/health?token=a-token",
    "metrics": "/admin/ws/admin/health/metrics?token=a-token&metrics=redis",
}


def _user(*, is_superuser: bool) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid4(), email="someone@example.com", is_superuser=is_superuser
    )


#: What the token check does, then the error frame's text, close code and reason.
REFUSALS: dict[str, tuple[dict[str, Any], str, int, str]] = {
    "refused-token": (
        {"side_effect": HTTPException(401, "Invalid or expired token")},
        "Authentication failed",
        1008,
        "Authentication failed",
    ),
    "sign-in-unavailable-503": (
        {"side_effect": HTTPException(503, {"error": "cognito_unavailable"})},
        TEMPORARY,
        1013,
        TEMPORARY_REASON,
    ),
    "database-error": (
        {"side_effect": ConnectionError("database is down")},
        TEMPORARY,
        1013,
        TEMPORARY_REASON,
    ),
    "not-an-admin": (
        {"return_value": _user(is_superuser=False)},
        "Admin access required",
        1008,
        "Admin access required",
    ),
}


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    app.include_router(admin_ws.router, prefix="/admin")
    return TestClient(app)


@pytest.fixture
def closes(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """The code of every ``WebSocket.close`` call, including one that raises."""
    codes: list[int] = []
    close = WebSocket.close

    async def counted(
        self: WebSocket, code: int = 1000, reason: str | None = None
    ) -> None:
        codes.append(code)
        await close(self, code, reason)

    monkeypatch.setattr(WebSocket, "close", counted)
    return codes


def _sign_in(monkeypatch: pytest.MonkeyPatch, outcome: dict[str, Any]) -> None:
    monkeypatch.setattr(admin_ws, "get_current_user_from_ws", AsyncMock(**outcome))


@pytest.mark.parametrize("refusal", REFUSALS)
@pytest.mark.parametrize("route", ROUTES)
def test_a_refusal_tells_the_client_why(
    monkeypatch: pytest.MonkeyPatch, client: TestClient, route: str, refusal: str
) -> None:
    outcome, message, code, reason = REFUSALS[refusal]
    _sign_in(monkeypatch, outcome)

    with client.websocket_connect(ROUTES[route]) as ws:
        assert ws.receive_json() == {"type": "error", "message": message}
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()

    assert (closed.value.code, closed.value.reason) == (code, reason)


def test_an_unchecked_token_is_not_called_a_refused_one(
    monkeypatch: pytest.MonkeyPatch, client: TestClient
) -> None:
    """The outage case alone, with the socket's address written out.

    The arming check reads the address from the test itself, not from ROUTES.
    """
    _sign_in(monkeypatch, {"side_effect": HTTPException(503, "sign-in is down")})

    with client.websocket_connect("/admin/ws/admin/health?token=a-token") as ws:
        assert ws.receive_json()["message"] == TEMPORARY
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()

    assert closed.value.code == 1013


@pytest.mark.parametrize("refusal", REFUSALS)
@pytest.mark.parametrize("route", ROUTES)
def test_each_refusal_closes_exactly_once(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
    closes: list[int],
    route: str,
    refusal: str,
) -> None:
    outcome, _message, code, _reason = REFUSALS[refusal]
    _sign_in(monkeypatch, outcome)

    with client.websocket_connect(ROUTES[route]) as ws:
        with pytest.raises(WebSocketDisconnect):
            while True:
                ws.receive_json()

    assert closes == [code]


@pytest.mark.parametrize("route", ROUTES)
def test_an_admin_is_let_in_and_closed_once_at_the_end(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
    closes: list[int],
    route: str,
) -> None:
    _sign_in(monkeypatch, {"return_value": _user(is_superuser=True)})
    # One update, then the client is gone.
    reading = AsyncMock(side_effect=[{"status": "ok"}, WebSocketDisconnect(1000)])
    monkeypatch.setattr(
        admin_ws,
        "health_service",
        SimpleNamespace(get_health_overview=reading, get_redis_status=reading),
    )
    monkeypatch.setattr(admin_ws, "AsyncSessionLocal", AsyncMock)
    monkeypatch.setattr(admin_ws, "asyncio", SimpleNamespace(sleep=AsyncMock()))

    with client.websocket_connect(ROUTES[route]) as ws:
        frame = ws.receive_json()
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()

    if route == "health":
        assert frame == {"type": "health_update", "data": {"status": "ok"}}
    else:
        assert frame["type"] == "metrics_update"
        assert frame["data"]["metrics"] == {"redis": {"status": "ok"}}
    assert closes == [1000]
