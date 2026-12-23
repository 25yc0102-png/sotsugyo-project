import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import config
from app.main import app, get_hotpepper, get_now
from app.schemas import FrontendSearchRequest
from app.search import search_frontend_shops


class FakeHotPepperClient:
    def __init__(self, shops):
        self.shops = shops
        self.calls = []

    async def search(self, lat, lng, range_code, genres, budgets, keyword=None):
        self.calls.append((lat, lng, range_code, genres, budgets, keyword))
        return self.shops


def shop(shop_id, average, catch="", lat=35.681236, lng=139.767125, card=None, genre_code="G001", genre_name="居酒屋"):
    return {
        "id": shop_id,
        "name": shop_id,
        "catch": catch,
        "genre": {"code": genre_code, "name": genre_name},
        "sub_genre": {"name": "焼き鳥"},
        "budget": {"average": average},
        "open": "月～日: 11:00～23:00",
        "address": "東京都千代田区",
        "lat": lat,
        "lng": lng,
        "station_name": "東京駅",
        "card": card,
        "photo": {"pc": {"l": "https://example.test/shop.jpg"}},
        "urls": {"pc": "https://example.test/shop"},
    }


def request_body(**overrides):
    return {
        "genre": "izakaya",
        "budget": "under3000",
        "rangeMeters": 1000,
        "moods": ["calm"],
        "cuisines": ["yakitori"],
        "lat": 35.681236,
        "lng": 139.767125,
        **overrides,
    }


def test_frontend_search_filters_and_maps_shops():
    client = FakeHotPepperClient(
        [
            shop("matched", "2,500円", "落ち着いた個室の焼き鳥店", card="利用可"),
            shop("over-budget", "4,000円"),
            shop("unknown-budget", ""),
        ]
    )
    req = FrontendSearchRequest.model_validate(request_body())
    response = asyncio.run(
        search_frontend_shops(
            client,
            req,
            35.681236,
            139.767125,
            datetime.fromisoformat("2026-10-28T19:00:00+09:00"),
        )
    )

    assert client.calls == [(35.681236, 139.767125, 3, ["G001"], [], None)]
    assert [shop.id for shop in response.shops] == ["matched", "unknown-budget"]
    assert response.shops[0].genre_id == "izakaya"
    assert response.shops[0].genre_label == "居酒屋"
    assert response.shops[0].distance_meters == 0
    assert response.shops[0].mood == "calm"
    assert response.shops[0].cuisine == "yakitori"
    assert response.shops[0].credit_card == "利用可"
    assert response.shops[1].credit_card is None
    assert response.model_dump(by_alias=True)["shops"][0]["distanceMeters"] == 0
    assert response.model_dump(by_alias=True)["shops"][0]["creditCard"] == "利用可"


def test_frontend_search_genre_code_calls_hotpepper_with_code():
    """「その他」のジャンルコード G004 を指定すると、HotPepper には ["G004"] で問い合わせる。"""
    client = FakeHotPepperClient(
        [shop("washoku-shop", "2,500円", genre_code="G004", genre_name="和食")]
    )
    req = FrontendSearchRequest.model_validate(request_body(genre="G004"))
    response = asyncio.run(
        search_frontend_shops(
            client,
            req,
            35.681236,
            139.767125,
            datetime.fromisoformat("2026-10-28T19:00:00+09:00"),
        )
    )

    assert client.calls == [(35.681236, 139.767125, 3, ["G004"], [], None)]
    assert [shop.id for shop in response.shops] == ["washoku-shop"]
    assert response.shops[0].genre_id == "G004"
    assert response.shops[0].genre_label == "和食"


def test_frontend_search_genre_code_sorts_by_distance_only():
    """ジャンルコード指定では好みスコアを使わず、距離順になる。

    遠い店の紹介文に好みキーワード（落ち着いた個室・焼き鳥）があっても、
    近い店が先に来る。スコア順なら遠い店が先になる。
    """
    client = FakeHotPepperClient(
        [
            shop("far-with-keywords", "2,500円", "落ち着いた個室の焼き鳥店", lat=35.691236, genre_code="G004", genre_name="和食"),
            shop("near-plain", "2,500円", "駅前の和食店", genre_code="G004", genre_name="和食"),
        ]
    )
    req = FrontendSearchRequest.model_validate(request_body(genre="G004"))
    response = asyncio.run(
        search_frontend_shops(
            client,
            req,
            35.681236,
            139.767125,
            datetime.fromisoformat("2026-10-28T19:00:00+09:00"),
        )
    )

    assert [shop.id for shop in response.shops] == ["near-plain", "far-with-keywords"]
    assert response.shops[0].cuisine is None
    assert response.shops[0].mood is None
    assert response.shops[0].distance_meters == 0


def test_frontend_search_invalid_genre_code_fails_validation():
    """存在しないジャンルコード G999 はバリデーションエラーになる（エンドポイントでは 422）。"""
    with pytest.raises(ValidationError):
        FrontendSearchRequest.model_validate(request_body(genre="G999"))


def test_frontend_search_keyword_passed_to_hotpepper_without_genre():
    """キーワード「寿司」を送ると、ジャンルを指定せず（any＝[]）キーワード付きで問い合わせる。"""
    client = FakeHotPepperClient(
        [shop("sushi-shop", "2,500円", genre_code="G004", genre_name="和食")]
    )
    req = FrontendSearchRequest.model_validate(request_body(genre="any", keyword="寿司"))
    response = asyncio.run(
        search_frontend_shops(
            client,
            req,
            35.681236,
            139.767125,
            datetime.fromisoformat("2026-10-28T19:00:00+09:00"),
        )
    )

    assert client.calls == [(35.681236, 139.767125, 3, [], [], "寿司")]
    assert [shop.id for shop in response.shops] == ["sushi-shop"]
    assert response.shops[0].genre_id == "any"


def test_frontend_search_keyword_sorts_by_distance_only():
    """キーワード指定では好みスコアを使わず、距離順になる。

    遠い店の紹介文に好みキーワード（落ち着いた個室・焼き鳥）があっても、
    近い店が先に来る。スコア順なら遠い店が先になる。
    """
    client = FakeHotPepperClient(
        [
            shop("far-with-keywords", "2,500円", "落ち着いた個室の焼き鳥店", lat=35.691236, genre_code="G004", genre_name="和食"),
            shop("near-plain", "2,500円", "駅前の寿司店", genre_code="G004", genre_name="和食"),
        ]
    )
    req = FrontendSearchRequest.model_validate(request_body(genre="any", keyword="寿司"))
    response = asyncio.run(
        search_frontend_shops(
            client,
            req,
            35.681236,
            139.767125,
            datetime.fromisoformat("2026-10-28T19:00:00+09:00"),
        )
    )

    assert [shop.id for shop in response.shops] == ["near-plain", "far-with-keywords"]
    assert response.shops[0].cuisine is None
    assert response.shops[0].mood is None
    assert response.shops[0].distance_meters == 0


def test_frontend_search_blank_keyword_becomes_none():
    """空白だけのキーワードは指定なしとして扱い、HotPepper には送らない。"""
    client = FakeHotPepperClient([shop("sample", "2,500円")])
    req = FrontendSearchRequest.model_validate(request_body(genre="any", keyword="   "))
    assert req.keyword is None
    asyncio.run(
        search_frontend_shops(
            client,
            req,
            35.681236,
            139.767125,
            datetime.fromisoformat("2026-10-28T19:00:00+09:00"),
        )
    )
    assert client.calls == [(35.681236, 139.767125, 3, [], [], None)]


def test_frontend_search_keyword_too_long_fails_validation():
    """キーワードが51文字以上はバリデーションエラーになる（エンドポイントでは 422）。"""
    with pytest.raises(ValidationError):
        FrontendSearchRequest.model_validate(request_body(genre="any", keyword="あ" * 51))


def test_frontend_search_endpoint_returns_503_without_api_key(monkeypatch, tmp_path):
    monkeypatch.delenv("HOTPEPPER_API_KEY", raising=False)
    monkeypatch.setattr(config, "KEY_FILE", tmp_path / "missing-api-key")
    app.dependency_overrides.clear()

    with TestClient(app) as client:
        response = client.post("/api/shops/search", json=request_body())
        assert response.status_code == 503
        assert "HOTPEPPER_API_KEY" in response.json()["detail"]
        assert client.get("/api/health").json()["search_configured"] == "false"


def test_frontend_search_endpoint_uses_fake_hotpepper(monkeypatch, tmp_path):
    monkeypatch.setenv("HOTPEPPER_API_KEY", "test-key")
    monkeypatch.setattr("app.db.SQLITE_PATH", tmp_path / "test.db")
    fake = FakeHotPepperClient([shop("sample", "2,500円", card="利用可")])
    app.dependency_overrides[get_hotpepper] = lambda: fake
    # 店舗の営業時間（11:00～23:00）内に固定し、実行時刻で結果が変わらないようにする
    app.dependency_overrides[get_now] = lambda: datetime(
        2026, 10, 28, 19, 0, tzinfo=timezone(timedelta(hours=9))
    )

    try:
        with TestClient(app) as client:
            response = client.post("/api/shops/search", json=request_body())
            assert response.status_code == 200
            data = response.json()
            assert data["shops"][0]["id"] == "sample"
            assert data["shops"][0]["genreId"] == "izakaya"
            assert data["shops"][0]["creditCard"] == "利用可"
            assert data["shops"][0]["url"] == "https://example.test/shop"
            assert data["shops"][0]["mapUrl"].startswith("https://www.google.com/maps/")
    finally:
        app.dependency_overrides.clear()


def test_frontend_page_is_served_by_fastapi(monkeypatch, tmp_path):
    monkeypatch.setenv("HOTPEPPER_API_KEY", "test-key")
    monkeypatch.setattr("app.db.SQLITE_PATH", tmp_path / "static.db")

    with TestClient(app) as client:
        response = client.get("/")
        assert response.status_code == 200
        assert 'id="app"' in response.text
        assert client.get("/app.js").status_code == 200
        assert client.get("/styles.css").status_code == 200
