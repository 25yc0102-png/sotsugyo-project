import asyncio
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import HistoryEntry, SearchLog
from app.main import USER_COOKIE, app, get_hotpepper, get_now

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
    first_cookie = client.cookies.get(USER_COOKIE)
    assert first_cookie
    cookie_header = empty_response.headers["set-cookie"].lower()
    assert "httponly" in cookie_header
    assert "samesite=lax" in cookie_header

    response = client.post(
        "/api/history",
        json={"shopId": "shop-1", "shopName": "テスト店", "genreLabel": "居酒屋"},
    )
    assert response.status_code == 201

    history = client.get("/api/history").json()
    assert len(history) == 1
    assert set(history[0]) == {"id", "shopId", "shopName", "genreLabel", "selectedAt"}
    assert history[0]["shopId"] == "shop-1"
    assert history[0]["shopName"] == "テスト店"
    assert history[0]["genreLabel"] == "居酒屋"
    assert datetime.fromisoformat(history[0]["selectedAt"]).tzinfo is not None

    async def fetch_rows():
        async with app.state.sessions() as session:
            return list((await session.scalars(select(HistoryEntry))).all())

    [row] = asyncio.run(fetch_rows())
    assert row.user_id == first_cookie

    client.cookies.clear()
    assert client.get("/api/history").json() == []
    assert client.cookies.get(USER_COOKIE) != first_cookie


def test_shop_history_returns_only_the_latest_20(client):
    old_response = client.post(
        "/api/history",
        json={"shopId": "old-shop", "shopName": "古い店", "genreLabel": "居酒屋"},
    )
    assert old_response.status_code == 201
    old_id = old_response.json()["id"]

    async def age_old_entry():
        async with app.state.sessions() as session:
            row = await session.get(HistoryEntry, old_id)
            row.selected_at = datetime(2000, 1, 1, tzinfo=timezone.utc)
            await session.commit()

    asyncio.run(age_old_entry())

    for index in range(20):
        response = client.post(
            "/api/history",
            json={
                "shopId": f"shop-{index}",
                "shopName": f"店{index}",
                "genreLabel": "居酒屋",
            },
        )
        assert response.status_code == 201

    history = client.get("/api/history").json()
    assert len(history) == 20
    assert all(item["shopId"] != "old-shop" for item in history)
