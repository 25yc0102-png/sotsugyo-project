"""データベース（検索ログ・履歴）。

EC2上のSQLite（backend/meshi_gacha.db）で実装する。
"""

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import JSON, Boolean, DateTime, Integer, String
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

SQLITE_PATH = Path(__file__).resolve().parents[1] / "meshi_gacha.db"


class Base(DeclarativeBase):
    pass


class SearchLog(Base):
    """1回の検索（シャッフルを含む）の条件と結果。緯度・経度は保存しない。"""

    __tablename__ = "search_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    # 時刻はUTCで保存する
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True
    )

    # 入力条件
    budget: Mapped[str] = mapped_column(String(16))
    appetite: Mapped[str] = mapped_column(String(16))
    genre: Mapped[str | None] = mapped_column(String(8))
    location_type: Mapped[str] = mapped_column(String(16))  # current（現在地）または place（地名・駅名）
    place: Mapped[str | None] = mapped_column(String(100))
    presented_count: Mapped[int] = mapped_column(Integer)  # 0 なら初回検索、1以上ならシャッフル

    # 結果
    result: Mapped[str] = mapped_column(String(16))
    applied_budget: Mapped[str] = mapped_column(String(16))
    applied_range_m: Mapped[int] = mapped_column(Integer)
    relaxed: Mapped[bool] = mapped_column(Boolean)
    shop_ids: Mapped[list[str]] = mapped_column(JSON)

    # 利用者が決定した店舗（3.5）
    selected_shop_id: Mapped[str | None] = mapped_column(String(32))
    selected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


def get_database_url() -> str:
    return f"sqlite+aiosqlite:///{SQLITE_PATH.as_posix()}"


def create_engine(url: str) -> AsyncEngine:
    return create_async_engine(url)


async def create_tables(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


JST = timezone(timedelta(hours=9))


class HistoryEntry(Base):
    """Cookieで識別する利用者が選んだ店舗の履歴。"""

    __tablename__ = "history_entries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    shop_id: Mapped[str] = mapped_column(String(32))
    shop_name: Mapped[str] = mapped_column(String(200))
    genre_label: Mapped[str | None] = mapped_column(String(100))
    # 時刻は日本時間（JST）で保存する
    selected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(JST), index=True
    )
