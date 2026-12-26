from __future__ import annotations

import os
from pathlib import Path
from typing import Any
from io import BytesIO
from urllib.request import Request, urlopen
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Query, status
from fastapi.staticfiles import StaticFiles
from fastapi.responses import Response
from pydantic import BaseModel, Field
from .telegram_auth import TelegramAuthError, verify_init_data


app = FastAPI(title="Card Battler Mini App API", version="0.1.0")


class TelegramAuthRequest(BaseModel):
    init_data: str = Field(min_length=1, max_length=16_384)


class CollectionRequest(BaseModel):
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


def verify_miniapp_user(init_data: str) -> tuple[str, dict[str, Any]]:
    """Validate Telegram initData and return the existing admin profile."""
    try:
        verified = verify_init_data(
            init_data,
            get_bot_token(),
            max_age_seconds=int(os.getenv("MAX_INIT_DATA_AGE_SECONDS", "86400")),
        )
    except TelegramAuthError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Некорректно задан MAX_INIT_DATA_AGE_SECONDS.",
        ) from exc

    user_id = str(verified["user"]["id"])
    profile = read_existing_bot_player(user_id)
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Профиль не найден. Сначала откройте бота и отправьте ему команду /start.",
        )
    return user_id, profile


def read_card_catalogue() -> list[dict[str, Any]]:
    """Read the canonical card catalogue from the bot's cards table."""
    try:
        from psycopg import connect

        with connect(get_database_conninfo()) as conn:
            rows = conn.execute("SELECT id, data FROM cards ORDER BY id ASC").fetchall()
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        print(f"PostgreSQL card read failed: {type(exc).__name__}: {exc}", flush=True)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Не удалось загрузить каталог карточек.",
        ) from exc

    result: list[dict[str, Any]] = []
    for row_id, raw in rows:
        card = raw if isinstance(raw, dict) else {}
        card_id = card.get("id", row_id)
        try:
            card_id = int(card_id)
        except (TypeError, ValueError):
            continue
        result.append({
            "id": card_id,
            "title": str(card.get("title") or f"Карточка #{card_id}"),
            "rarity": str(card.get("rarity") or "Unknown"),
            "media_type": str(card.get("media_type") or "photo"),
            "media_source": str(card.get("media_source") or "url"),
            "image_url": str(card.get("image_url") or ""),
            "has_file": bool(card.get("file_id")),
        })
    result.sort(key=lambda item: item["id"])
    return result


@app.post("/api/collection")
def get_collection(payload: CollectionRequest) -> dict[str, Any]:
    """Return the complete catalogue and this player's card counts."""
    user_id, profile = verify_miniapp_user(payload.init_data)
    owned = profile.get("cards", [])
    if not isinstance(owned, list):
        owned = []
    counts: dict[int, int] = {}
    for value in owned:
        try:
            card_id = int(value)
        except (TypeError, ValueError):
            continue
        counts[card_id] = counts.get(card_id, 0) + 1

    cards = read_card_catalogue()
    for card in cards:
        card["count"] = counts.get(card["id"], 0)
        if card["media_source"] == "file_id" and card["has_file"]:
            card["image_url"] = f"/api/cards/{card['id']}/media?init_data={quote(payload.init_data, safe='')}"
        card.pop("has_file", None)
        card.pop("media_source", None)
    return {"ok": True, "player_id": user_id, "cards": cards}


@app.get("/api/cards/{card_id}/media")
def get_card_media(card_id: int, init_data: str = Query(..., min_length=1, max_length=16_384)) -> Response:
    """Proxy Telegram-hosted card media without exposing the bot token."""
    verify_miniapp_user(init_data)
    try:
        from psycopg import connect

        with connect(get_database_conninfo()) as conn:
            row = conn.execute("SELECT data FROM cards WHERE id = %s", (card_id,)).fetchone()
        if not row or not isinstance(row[0], dict):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Карточка не найдена.")
        card = row[0]
        file_id = card.get("file_id") if card.get("media_source") == "file_id" else None
        if not file_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Медиафайл не найден.")

        token = get_bot_token()
        api_request = Request(
            f"https://api.telegram.org/bot{token}/getFile?file_id={file_id}",
            headers={"User-Agent": "CardArenaMiniApp/1.0"},
        )
        with urlopen(api_request, timeout=15) as response:
            import json
            file_info = json.loads(response.read().decode("utf-8"))
        if not file_info.get("ok") or not file_info.get("result", {}).get("file_path"):
            raise RuntimeError("Telegram не вернул путь к медиафайлу")
        file_path = file_info["result"]["file_path"]
        media_request = Request(
            f"https://api.telegram.org/file/bot{token}/{file_path}",
            headers={"User-Agent": "CardArenaMiniApp/1.0"},
        )
        with urlopen(media_request, timeout=25) as response:
            content = response.read()
            content_type = response.headers.get("Content-Type", "application/octet-stream")
        return Response(content, media_type=content_type, headers={"Cache-Control": "private, max-age=300"})
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        print(f"Telegram media proxy failed for card {card_id}: {type(exc).__name__}: {exc}", flush=True)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Не удалось загрузить изображение карточки из Telegram.",
        ) from exc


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
