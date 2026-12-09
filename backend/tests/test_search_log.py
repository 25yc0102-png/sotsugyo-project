import asyncio

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import ShopDecisionHistory, SearchLog
from app.main import HISTORY_COOKIE_NAME, app, get_hotpepper, get_now

from .test_app import WED_19, FakeClient, shop

BODY = {"budget": "any", "appetite": "normal", "lat": 35.68, "lng": 139.76}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("HOTPEPPER_API_KEY", "test-key")
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{(tmp_path / 'test.db').as_posix()}")
    fake = FakeClient({(1, ()): [shop("a"), shop("b")]})
    app.dependency_overrides[get_hotpepper] = lambda: fake
    app.dependency_overrides[get_now] = lambda: WED_19
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def logs() -> list[SearchLog]:
    async def fetch():
        async with app.state.sessions() as session:
            return list((await session.scalars(select(SearchLog))).all())

    return asyncio.run(fetch())


def test_search_is_logged(client):
    res = client.post("/api/search", json={**BODY, "presented_ids": ["x"]})
    assert res.status_code == 200
    data = res.json()
    [log] = logs()
    assert data["log_id"] == log.id
    assert log.budget == "any" and log.location_type == "current" and log.place is None
    assert log.presented_count == 1
    assert sorted(log.shop_ids) == ["a", "b"]


def test_selection(client):
    log_id = client.post("/api/search", json=BODY).json()["log_id"]
    assert client.post(f"/api/search-logs/{log_id}/selection", json={"shop_id": "zzz"}).status_code == 400
    assert client.post("/api/search-logs/unknown/selection", json={"shop_id": "a"}).status_code == 404
    assert client.post(f"/api/search-logs/{log_id}/selection", json={"shop_id": "a"}).status_code == 204
    [log] = logs()
    assert log.selected_shop_id == "a" and log.selected_at is not None


def test_shop_history_is_saved_and_scoped_to_cookie(client):
    empty_response = client.get("/api/history")
    assert empty_response.json() == []
    first_cookie = client.cookies.get(HISTORY_COOKIE_NAME)
    assert first_cookie
    cookie_header = empty_response.headers["set-cookie"].lower()
    assert "httponly" in cookie_header
    assert "samesite=lax" in cookie_header

    response = client.post(
        "/api/history",
        json={"shopId": "shop-1", "shopName": "テスト店", "genreLabel": "居酒屋"},
    )
    assert response.status_code == 204

    history = client.get("/api/history").json()
    assert len(history) == 1
    assert set(history[0]) == {"id", "shopId", "shopName", "genreLabel", "selectedAt"}
    assert history[0]["shopId"] == "shop-1"
    assert history[0]["shopName"] == "テスト店"
    assert history[0]["genreLabel"] == "居酒屋"
    assert history[0]["selectedAt"].startswith("2026-10-21T")

    async def fetch_rows():
        async with app.state.sessions() as session:
            return list((await session.scalars(select(ShopDecisionHistory))).all())

    [row] = asyncio.run(fetch_rows())
    assert row.session_hash != first_cookie

    client.cookies.clear()
    assert client.get("/api/history").json() == []
    assert client.cookies.get(HISTORY_COOKIE_NAME) != first_cookie


def test_shop_history_returns_only_the_latest_20(client):
    for index in range(21):
        response = client.post(
            "/api/history",
            json={
                "shopId": f"shop-{index}",
                "shopName": f"店{index}",
                "genreLabel": "居酒屋",
            },
        )
        assert response.status_code == 204

    history = client.get("/api/history").json()
    assert len(history) == 20
    assert history[0]["shopName"] == "店20"
    assert history[-1]["shopName"] == "店1"
