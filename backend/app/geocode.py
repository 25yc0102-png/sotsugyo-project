"""地名・駅名から緯度・経度を求める（Photon / Nominatim・OpenStreetMap を使用）。

Nominatim を優先し、応答しない場合は Photon にフォールバックする。
Nominatim 利用時は識別可能な User-Agent を送る（利用ポリシー対応）。
日本国内の地名・駅名だけを対象とし、海外の同名・同番号の場所は採用しない。
"""

import httpx

PHOTON_URL = "https://photon.komoot.io/api/"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "meshi-gacha-graduation/1.0 (https://meshi.me)"


class GeocodeError(Exception):
    pass


async def _geocode_photon(http: httpx.AsyncClient, place: str) -> tuple[float, float] | None:
    response = await http.get(
        PHOTON_URL,
        params={"q": place, "limit": 1, "lang": "default", "lat": 35.68, "lon": 139.76},
        timeout=5,
    )
    response.raise_for_status()
    features = response.json().get("features", [])
    # Photon には国指定がないため、bbox だけでは韓国などが混ざる。
    # 日本（countrycode == "JP"）の結果だけを採用する。
    for feature in features:
        if feature.get("properties", {}).get("countrycode") == "JP":
            lng, lat = feature["geometry"]["coordinates"]
            return lat, lng
    return None


async def _geocode_nominatim(http: httpx.AsyncClient, place: str) -> tuple[float, float] | None:
    response = await http.get(
        NOMINATIM_URL,
        params={
            "q": place,
            "format": "jsonv2",
            "limit": 1,
            "countrycodes": "jp",
            "accept-language": "ja",
        },
        headers={"User-Agent": USER_AGENT},
        timeout=10,
    )
    response.raise_for_status()
    results = response.json()
    if not results:
        return None
    return float(results[0]["lat"]), float(results[0]["lon"])


async def geocode(http: httpx.AsyncClient, place: str) -> tuple[float, float]:
    # 数字だけの入力は地名・駅名ではないため、外部サービスに問い合わせない。
    if place.strip().isdigit():
        raise GeocodeError(f"「{place}」の場所が見つかりませんでした。")
    found = False
    for provider in (_geocode_nominatim, _geocode_photon):
        try:
            result = await provider(http, place)
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            continue
        if result is not None:
            return result
        found = True
    if found:
        raise GeocodeError(f"「{place}」の場所が見つかりませんでした。")
    raise GeocodeError("地名の検索に失敗しました。")
