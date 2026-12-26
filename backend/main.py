from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, status
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from .telegram_auth import TelegramAuthError, verify_init_data


app = FastAPI(title="Card Battler Mini App API", version="0.1.0")


class TelegramAuthRequest(BaseModel):
    init_data: str = Field(min_length=1, max_length=16_384)


def get_bot_token() -> str:
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="На сервере не настроен BOT_TOKEN.",
        )
    return token


def get_database_conninfo() -> str:
    from psycopg.conninfo import make_conninfo

    database_url = os.getenv("DATABASE_URL", "").strip()
    if database_url:
        return make_conninfo(database_url, connect_timeout=10)

    required = ("DB_HOST", "DB_NAME", "DB_USER", "DB_PASSWORD")
    missing = [key for key in required if not os.getenv(key)]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Не настроено подключение к PostgreSQL: " + ", ".join(missing),
        )

    return make_conninfo(
        host=os.environ["DB_HOST"],
        port=os.getenv("DB_PORT", "5432"),
        dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        connect_timeout=10,
    )


def read_existing_bot_player(telegram_user_id: str) -> dict[str, Any] | None:
    """Read one existing bot profile directly from the shared PostgreSQL table.

    This is deliberately read-only. storage.py keeps a process-local memory cache;
    importing it into a second process would create two independent caches.
    """
    conninfo = get_database_conninfo()
    try:
        from psycopg import connect

        with connect(conninfo) as conn:
            row = conn.execute(
                "SELECT data FROM users WHERE id = %s",
                (telegram_user_id,),
            ).fetchone()
            admins_row = conn.execute(
                "SELECT data FROM state WHERE id = %s",
                ("admins",),
            ).fetchone()
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - report a safe message to the client
        # Full exception details are left to the platform logs, not sent to users.
        print(f"PostgreSQL read failed: {type(exc).__name__}: {exc}", flush=True)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Не удалось подключиться к базе игроков. Проверьте настройки PostgreSQL.",
        ) from exc

    if not row:
        return None

    # storage.py keeps the bot's top-level `admins` list in the `state` table.
    # Match the existing bot helper: user_id must be present in data["admins"].
    admins = admins_row[0] if admins_row else []
    if not isinstance(admins, list) or telegram_user_id not in {str(x) for x in admins}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Доступ к игре пока открыт только администраторам.",
        )

    profile = row[0]
    return profile if isinstance(profile, dict) else None


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/auth/telegram")
def authenticate_with_telegram(payload: TelegramAuthRequest) -> dict[str, Any]:
    try:
        verified = verify_init_data(
            payload.init_data,
            get_bot_token(),
            max_age_seconds=int(os.getenv("MAX_INIT_DATA_AGE_SECONDS", "86400")),
        )
    except TelegramAuthError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Некорректно задан MAX_INIT_DATA_AGE_SECONDS.",
        ) from exc

    telegram_user = verified["user"]
    telegram_user_id = str(telegram_user["id"])
    profile = read_existing_bot_player(telegram_user_id)

    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Профиль не найден. Сначала откройте бота и отправьте ему команду /start.",
        )

    # Existing bot profile is the source of player data. Telegram fields are fallbacks.
    cards = profile.get("cards", [])
    player = {
        "id": telegram_user_id,
        "first_name": profile.get("first_name") or telegram_user.get("first_name") or "Игрок",
        "last_name": profile.get("last_name") or telegram_user.get("last_name") or "",
        "username": profile.get("username") or telegram_user.get("username") or "",
        "cards_count": len(cards) if isinstance(cards, list) else 0,
    }

    return {"ok": True, "player": player}


# Serve the built React app from the same HTTPS origin as the API.
FRONTEND_DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"
if FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
