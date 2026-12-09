"""めしガチャ APIサーバー。"""

import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .conditions import GENRES
from .config import get_allowed_origins, get_api_key
from .db import HistoryEntry, SearchLog, create_engine, create_tables, get_database_url
from .geocode import GeocodeError, geocode
from .hotpepper import HotPepperClient, HotPepperError
from .schemas import (
    FrontendSearchRequest,
    FrontendSearchResponse,
    HistoryCreateRequest,
    HistoryEntryResponse,
    Genre,
    SearchRequest,
    SearchResponse,
    SelectionRequest,
)
from .search import search_frontend_shops, search_shops

JST = timezone(timedelta(hours=9))
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    engine = create_engine(get_database_url())
    await create_tables(engine)
    app.state.sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with httpx.AsyncClient(headers={"User-Agent": "meshi-gacha/0.1"}) as http:
        app.state.http = http
        api_key = get_api_key()
        app.state.hotpepper = HotPepperClient(api_key, http) if api_key else None
        yield
    await engine.dispose()


app = FastAPI(title="めしガチャ API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_allowed_origins(),
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


def get_http(request: Request) -> httpx.AsyncClient:
    return request.app.state.http


def get_hotpepper(request: Request) -> HotPepperClient:
    client = request.app.state.hotpepper
    if client is None:
        raise HTTPException(
            status_code=503,
            detail="検索APIキーが未設定です。HOTPEPPER_API_KEYを設定してください。",
        )
    return client


def get_now() -> datetime:
    return datetime.now(JST)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.sessions() as session:
        yield session


async def save_log(session: AsyncSession, req: SearchRequest, res: SearchResponse) -> str | None:
    """検索ログを記録する。記録に失敗しても検索結果は返す。"""
    log = SearchLog(
        budget=req.budget,
        appetite=req.appetite,
        genre=req.genre,
        location_type="current" if req.lat is not None else "place",
        place=None if req.lat is not None else req.place,
        presented_count=len(req.presented_ids),
        result=res.result,
        applied_budget=res.applied_budget,
        applied_range_m=res.applied_range_m,
        relaxed=res.relaxed,
        shop_ids=[shop.id for shop in res.shops],
    )
    try:
        session.add(log)
        await session.commit()
    except SQLAlchemyError:
        logger.exception("検索ログの記録に失敗しました。")
        await session.rollback()
        return None
    return log.id


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {
        "status": "ok",
        "search_configured": "true" if app.state.hotpepper else "false",
    }


@app.get("/api/genres")
async def genres() -> list[Genre]:
    return [Genre(code=code, name=name) for code, name in GENRES.items()]


@app.post("/api/search")
async def search(
    req: SearchRequest,
    http: httpx.AsyncClient = Depends(get_http),
    hotpepper: HotPepperClient = Depends(get_hotpepper),
    now: datetime = Depends(get_now),
    session: AsyncSession = Depends(get_session),
) -> SearchResponse:
    if req.lat is not None and req.lng is not None:
        lat, lng = req.lat, req.lng
    else:
        try:
            lat, lng = await geocode(http, req.place or "")
        except GeocodeError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    try:
        res = await search_shops(hotpepper, req, lat, lng, now)
    except HotPepperError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    res.log_id = await save_log(session, req, res)
    return res


@app.post("/api/shops/search", response_model=FrontendSearchResponse)
async def search_for_frontend(
    req: FrontendSearchRequest,
    http: httpx.AsyncClient = Depends(get_http),
    hotpepper: HotPepperClient = Depends(get_hotpepper),
    now: datetime = Depends(get_now),
) -> FrontendSearchResponse:
    if req.lat is not None and req.lng is not None:
        lat, lng = req.lat, req.lng
    else:
        try:
            lat, lng = await geocode(http, req.place or "")
        except GeocodeError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    try:
        return await search_frontend_shops(hotpepper, req, lat, lng, now)
    except HotPepperError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/api/search-logs/{log_id}/selection", status_code=204)
async def select_shop(
    log_id: str,
    body: SelectionRequest,
    session: AsyncSession = Depends(get_session),
    now: datetime = Depends(get_now),
) -> None:
    """利用者が決定した店舗を検索ログに記録する。"""
    log = await session.get(SearchLog, log_id)
    if log is None:
        raise HTTPException(status_code=404, detail="検索ログが見つかりません。")
    if body.shop_id not in log.shop_ids:
        raise HTTPException(status_code=400, detail="この検索で提示していない店舗です。")
    log.selected_shop_id = body.shop_id
    log.selected_at = now.astimezone(timezone.utc)
    await session.commit()


USER_COOKIE = "meshi_user_id"


def get_user_id(request: Request, response: Response) -> str:
    """Cookieの利用者IDを返す。なければ発行してCookieに保存する。"""
    user_id = request.cookies.get(USER_COOKIE, "")
    try:
        uuid.UUID(user_id)
    except ValueError:
        user_id = str(uuid.uuid4())
        response.set_cookie(
            USER_COOKIE,
            user_id,
            max_age=60 * 60 * 24 * 365,
            path="/",
            httponly=True,
            secure=request.url.scheme == "https"
            or request.headers.get("x-forwarded-proto") == "https",
            samesite="lax",
        )
    return user_id


@app.get("/api/history", response_model=list[HistoryEntryResponse])
async def list_history(
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> list[HistoryEntryResponse]:
    user_id = get_user_id(request, response)
    rows = await session.scalars(
        select(HistoryEntry)
        .where(HistoryEntry.user_id == user_id)
        .order_by(HistoryEntry.selected_at.desc())
        .limit(20)
    )
    return [
        HistoryEntryResponse(
            id=row.id,
            shop_id=row.shop_id,
            shop_name=row.shop_name,
            genre_label=row.genre_label,
            selected_at=(
                row.selected_at
                if row.selected_at.tzinfo is not None
                else row.selected_at.replace(tzinfo=timezone.utc)
            ),
        )
        for row in rows
    ]


@app.post("/api/history", response_model=HistoryEntryResponse, status_code=201)
async def create_history(
    body: HistoryCreateRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> HistoryEntryResponse:
    user_id = get_user_id(request, response)
    entry = HistoryEntry(
        user_id=user_id,
        shop_id=body.shop_id,
        shop_name=body.shop_name,
        genre_label=body.genre_label,
    )
    session.add(entry)
    await session.commit()
    await session.refresh(entry)
    return HistoryEntryResponse(
        id=entry.id,
        shop_id=entry.shop_id,
        shop_name=entry.shop_name,
        genre_label=entry.genre_label,
        selected_at=(
            entry.selected_at
            if entry.selected_at.tzinfo is not None
            else entry.selected_at.replace(tzinfo=timezone.utc)
        ),
    )


FRONTEND_DIR = Path(__file__).resolve().parents[2] / "meshi-gacha"
app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
