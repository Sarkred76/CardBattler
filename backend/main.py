from __future__ import annotations

import os
import hashlib
import time
import uuid
import threading
import random
import json
from pathlib import Path
from typing import Any
from io import BytesIO
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse

from fastapi import FastAPI, HTTPException, Query, status
from fastapi.staticfiles import StaticFiles
from fastapi.responses import Response
from PIL import Image
from pydantic import BaseModel, Field
from .telegram_auth import TelegramAuthError, verify_init_data


app = FastAPI(title="Card Battler Mini App API", version="0.1.0")


class TelegramAuthRequest(BaseModel):
    init_data: str = Field(min_length=1, max_length=16_384)


class CollectionRequest(BaseModel):
    init_data: str = Field(min_length=1, max_length=16_384)


class HeroSelectionRequest(BaseModel):
    init_data: str = Field(min_length=1, max_length=16_384)
    card_id: int | None = None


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


def _as_bool(value: Any) -> bool:
    """Parse boolean flags stored in PostgreSQL JSONB or edited by the bot.

    In particular, bool("false") is True in Python, so string values must be
    interpreted explicitly rather than passed to bool().
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in {
            "true", "1", "yes", "on", "да", "вкл", "включено"
        }
    return False


def _card_uses_original_media(card: dict[str, Any]) -> bool:
    """Use the original media endpoint for animations, video, GIF and animated URLs."""
    media_type = str(card.get("media_type") or "photo").strip().lower()
    image_url = str(card.get("image_url") or "").strip()
    path = urlparse(image_url).path.lower()
    return (
        media_type in {"animation", "video", "gif"}
        or path.endswith((".gif", ".mp4", ".webm", ".mov", ".m4v"))
    )


def _card_display_media_type(card: dict[str, Any]) -> str:
    """Normalize the browser-facing media kind, preserving true GIFs as images."""
    media_type = str(card.get("media_type") or "photo").strip().lower()
    path = urlparse(str(card.get("image_url") or "").strip()).path.lower()
    if path.endswith(".gif") or media_type == "gif":
        return "gif"
    if path.endswith((".mp4", ".webm", ".mov", ".m4v")) or media_type in {"animation", "video"}:
        return "video"
    return media_type


def _card_media_endpoint(card: dict[str, Any]) -> str:
    return "media" if _card_uses_original_media(card) else "thumbnail"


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
        # Stats are read from the same JSONB card record that the Telegram bot edits.
        # A card is available only when all three values exist, are valid
        # non-negative integers, and are not all zero (all-zero marks a disabled card).
        stats: dict[str, int] = {}
        stats_valid = True
        for stat_name in ("value", "attack", "hp"):
            raw_stat = card.get(stat_name)
            if isinstance(raw_stat, bool) or raw_stat is None:
                stats_valid = False
                break
            try:
                parsed_stat = int(raw_stat)
                if parsed_stat < 0 or str(raw_stat).strip() not in {str(parsed_stat), f"+{parsed_stat}"}:
                    stats_valid = False
                    break
            except (TypeError, ValueError):
                stats_valid = False
                break
            stats[stat_name] = parsed_stat

        if stats_valid and all(stats[name] == 0 for name in ("value", "attack", "hp")):
            stats_valid = False

        try:
            hero_health = max(1, min(100, int(card.get("hero_health", 20) or 20)))
        except (TypeError, ValueError):
            hero_health = 20
        result.append({
            "id": card_id,
            "title": str(card.get("title") or f"Карточка #{card_id}"),
            "rarity": str(card.get("rarity") or "Unknown"),
            "media_type": _card_display_media_type(card),
            "media_source": str(card.get("media_source") or "url"),
            "image_url": str(card.get("image_url") or ""),
            "has_file": bool(card.get("file_id")),
            "is_hero": _as_bool(card.get("hero", False)),
            "hero_health": hero_health,
            # Extensible declarative effects. Unknown effect types are preserved for future handlers.
            "effects": card.get("effects", []) if isinstance(card.get("effects", []), list) else [],
            "stats_available": stats_valid,
            **(stats if stats_valid else {}),
        })
    result.sort(key=lambda item: item["id"])
    # Add the summoned card's display name for collection and battle card previews.
    catalogue_by_id = {item["id"]: item for item in result}
    for card in result:
        effects = card.get("effects", [])
        if not isinstance(effects, list):
            continue
        for effect in effects:
            if not isinstance(effect, dict) or str(effect.get("type", "")).lower() != "summon":
                continue
            try:
                summoned_id = int(effect.get("card_id") or card.get("summon_card_id") or 0)
            except (TypeError, ValueError):
                continue
            summoned_card = catalogue_by_id.get(summoned_id)
            if summoned_card:
                effect["summon_card_title"] = summoned_card.get("title") or f"Карта #{summoned_id}"
                effect["card_id"] = summoned_id
    return result


@app.post("/api/collection")
def get_collection(payload: CollectionRequest) -> dict[str, Any]:
    """Return the complete catalogue and this player's card counts."""
    user_id, profile = verify_miniapp_user(payload.init_data)
    counts = _owned_card_counts(profile)
    saved_deck = _saved_deck_ids(user_id)

    cards = read_card_catalogue()
    limited_ids = {card["id"] for card in cards if card["rarity"].strip().lower() == "limited"}
    cleaned_deck = [card_id for card_id in saved_deck if card_id not in limited_ids]
    if cleaned_deck != saved_deck:
        try:
            from psycopg import connect
            with connect(get_database_conninfo()) as conn:
                conn.execute(
                    "UPDATE miniapp_decks SET card_ids=%s::jsonb, updated_at=%s WHERE user_id=%s",
                    (json.dumps(cleaned_deck), time.time(), user_id),
                )
            saved_deck = cleaned_deck
        except Exception as exc:
            print(f"Limited cards deck cleanup failed: {type(exc).__name__}: {exc}", flush=True)
            raise HTTPException(status_code=503, detail="Не удалось обновить сохранённую колоду.") from exc
    for card in cards:
        # Limited cards live exclusively in the dedicated Hero section.
        if card["rarity"].strip().lower() == "limited":
            continue
        # Cards without complete, valid game characteristics stay out of Collection.
        if not card.get("stats_available", False):
            continue
        card["count"] = counts.get(card["id"], 0)
        # Media availability is independent from battle-stat availability:
        # show card artwork in the collection even when a card cannot be played.
        card["unavailable"] = not card.get("stats_available", False)
        auth_query = quote(payload.init_data, safe="")
        if _card_uses_original_media(card):
            if card.get("image_url") or (card["media_source"] == "file_id" and card["has_file"]):
                card["image_url"] = f"/api/cards/{card['id']}/media?init_data={auth_query}"
        elif card["image_url"] or (card["media_source"] == "file_id" and card["has_file"]):
            card["image_url"] = f"/api/cards/{card['id']}/thumbnail?init_data={auth_query}"
        card.pop("has_file", None)
        card.pop("media_source", None)
    cards = [card for card in cards if card["rarity"].strip().lower() != "limited"]
    return {"ok": True, "player_id": user_id, "cards": cards, "deck_ids": saved_deck}


@app.post("/api/hero")
def get_hero_section(payload: CollectionRequest) -> dict[str, Any]:
    """Return cards explicitly tagged hero and owned by this player."""
    user_id, profile = verify_miniapp_user(payload.init_data)
    counts = _owned_card_counts(profile)
    try:
        from psycopg import connect
        with connect(get_database_conninfo()) as conn:
            _ensure_matchmaking_schema(conn)
            row = conn.execute(
                "SELECT card_id FROM miniapp_player_heroes WHERE user_id=%s", (user_id,)
            ).fetchone()
        selected_id = int(row[0]) if row and row[0] is not None else None
        auth_query = quote(payload.init_data, safe="")
        heroes = []
        for card in read_card_catalogue():
            if not card.get("is_hero", False):
                continue
            count = counts.get(card["id"], 0)
            if count <= 0:
                continue
            card["count"] = count
            card["unavailable"] = not bool(card.get("stats_available"))
            if card.get("media_source") == "file_id" and card.get("has_file"):
                endpoint = _card_media_endpoint(card)
                card["image_url"] = f"/api/cards/{card['id']}/{endpoint}?init_data={auth_query}"
            elif _card_uses_original_media(card) and card.get("image_url"):
                card["image_url"] = f"/api/cards/{card['id']}/media?init_data={auth_query}"
            elif not card.get("image_url"):
                card["unavailable"] = True
            card.pop("has_file", None)
            card.pop("media_source", None)
            heroes.append(card)
        if selected_id not in {card["id"] for card in heroes}:
            selected_id = None
        return {"ok": True, "cards": heroes, "selected_hero_id": selected_id,
                "default_avatar_url": "/api/hero/default-avatar"}
    except HTTPException:
        raise
    except Exception as exc:
        print(f"Hero section read failed: {type(exc).__name__}: {exc}", flush=True)
        raise HTTPException(status_code=503, detail="Не удалось загрузить раздел «Герой».") from exc


@app.post("/api/hero/select")
def select_player_hero(payload: HeroSelectionRequest) -> dict[str, Any]:
    user_id, profile = verify_miniapp_user(payload.init_data)
    if payload.card_id is not None:
        card = next((item for item in read_card_catalogue() if item["id"] == payload.card_id), None)
        if not card or not card.get("is_hero", False):
            raise HTTPException(status_code=400, detail="Эта карта не отмечена тегом hero.")
        if _owned_card_counts(profile).get(payload.card_id, 0) <= 0:
            raise HTTPException(status_code=403, detail="Этой карты нет в вашей коллекции.")
    try:
        from psycopg import connect
        with connect(get_database_conninfo()) as conn:
            _ensure_matchmaking_schema(conn)
            if payload.card_id is None:
                conn.execute("DELETE FROM miniapp_player_heroes WHERE user_id=%s", (user_id,))
            else:
                conn.execute(
                    "INSERT INTO miniapp_player_heroes(user_id, card_id, updated_at) VALUES (%s, %s, %s) "
                    "ON CONFLICT(user_id) DO UPDATE SET card_id=EXCLUDED.card_id, updated_at=EXCLUDED.updated_at",
                    (user_id, payload.card_id, time.time()),
                )
        return {"ok": True, "selected_hero_id": payload.card_id,
                "message": "Выбор героя обновлён." if payload.card_id is not None else "Установлен базовый герой."}
    except HTTPException:
        raise
    except Exception as exc:
        print(f"Hero selection save failed: {type(exc).__name__}: {exc}", flush=True)
        raise HTTPException(status_code=503, detail="Не удалось сохранить выбранного героя.") from exc


@app.get("/api/hero/default-avatar")
def get_default_hero_avatar() -> Response:
    """Serve the shared system avatar, seeded and stored in PostgreSQL."""
    try:
        from psycopg import connect
        with connect(get_database_conninfo()) as conn:
            _ensure_matchmaking_schema(conn)
            row = conn.execute("SELECT image_bytes FROM miniapp_default_hero WHERE id=1").fetchone()
        if not row or not row[0]:
            raise RuntimeError("Базовая аватарка не найдена в БД")
        return Response(bytes(row[0]), media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"})
    except Exception as exc:
        print(f"Default hero avatar read failed: {type(exc).__name__}: {exc}", flush=True)
        raise HTTPException(status_code=503, detail="Не удалось загрузить базовую аватарку.") from exc


@app.get("/api/cards/{card_id}/media")
def get_card_media(card_id: int, init_data: str = Query(..., min_length=1, max_length=16_384)) -> Response:
    """Proxy original GIF/image/video media from Telegram or a configured URL."""
    verify_miniapp_user(init_data)
    try:
        from psycopg import connect
        import json
        import mimetypes

        with connect(get_database_conninfo()) as conn:
            row = conn.execute(
                "SELECT data FROM cards WHERE id = %s OR data->>'id' = %s ORDER BY (id = %s) DESC LIMIT 1",
                (card_id, str(card_id), card_id),
            ).fetchone()
        if not row or not isinstance(row[0], dict):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Карточка не найдена в таблице cards.")
        card = row[0]

        media_path = ""
        if card.get("media_source") == "file_id" and card.get("file_id"):
            token = get_bot_token()
            api_request = Request(
                f"https://api.telegram.org/bot{token}/getFile?file_id={quote(str(card['file_id']), safe='')}",
                headers={"User-Agent": "CardArenaMiniApp/1.0"},
            )
            with urlopen(api_request, timeout=15) as response:
                file_info = json.loads(response.read().decode("utf-8"))
            if not file_info.get("ok") or not file_info.get("result", {}).get("file_path"):
                raise RuntimeError("Telegram не вернул путь к медиафайлу")
            media_path = str(file_info["result"]["file_path"])
            media_request = Request(
                f"https://api.telegram.org/file/bot{token}/{media_path}",
                headers={"User-Agent": "CardArenaMiniApp/1.0"},
            )
        else:
            source_url = str(card.get("image_url") or "").strip()
            parsed = urlparse(source_url)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                raise HTTPException(status_code=404, detail="У карточки нет исходного медиафайла.")
            media_path = parsed.path
            media_request = Request(source_url, headers={"User-Agent": "CardArenaMiniApp/1.0"})

        with urlopen(media_request, timeout=25) as response:
            content = response.read()
            content_type = str(response.headers.get("Content-Type", "")).split(";", 1)[0].strip().lower()

        if not content_type or content_type == "application/octet-stream":
            content_type = mimetypes.guess_type(media_path)[0] or ""
        if not content_type:
            if content.startswith((b"GIF87a", b"GIF89a")):
                content_type = "image/gif"
            elif len(content) >= 12 and content[4:8] == b"ftyp":
                content_type = "video/mp4"
            elif content.startswith(b"\x1aE\xdf\xa3"):
                content_type = "video/webm"
            else:
                content_type = "application/octet-stream"

        if not (content_type.startswith("image/") or content_type.startswith("video/")):
            raise HTTPException(status_code=415, detail="Формат медиа карточки не поддерживается.")
        return Response(
            content,
            media_type=content_type,
            headers={"Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff"},
        )
    except HTTPException:
        raise
    except Exception as exc:
        print(f"Telegram/external media proxy failed for card {card_id}: {type(exc).__name__}: {exc}", flush=True)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Не удалось загрузить медиафайл карточки.",
        ) from exc


def _load_original_card_image(card: dict[str, Any], card_id: int) -> bytes:
    """Fetch original image bytes from Telegram or the card's configured URL."""
    if card.get("media_source") == "file_id" and card.get("file_id"):
        import json

        token = get_bot_token()
        api_request = Request(
            f"https://api.telegram.org/bot{token}/getFile?file_id={quote(str(card['file_id']), safe='')}"
        )
        with urlopen(api_request, timeout=15) as response:
            file_info = json.loads(response.read().decode("utf-8"))
        file_path = file_info.get("result", {}).get("file_path") if file_info.get("ok") else None
        if not file_path:
            raise RuntimeError("Telegram не вернул путь к изображению")
        media_request = Request(f"https://api.telegram.org/file/bot{token}/{file_path}")
        with urlopen(media_request, timeout=25) as response:
            return response.read()

    image_url = str(card.get("image_url") or "").strip()
    parsed = urlparse(image_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise HTTPException(status_code=404, detail="У карточки нет изображения.")
    request = Request(image_url, headers={"User-Agent": "CardArenaMiniApp/1.0"})
    with urlopen(request, timeout=20) as response:
        return response.read()


def _load_original_card_image_with_retries(
    card: dict[str, Any], card_id: int, max_attempts: int = 5
) -> bytes:
    """Retry temporary source/network failures, but stop after five attempts."""
    for attempt in range(1, max_attempts + 1):
        try:
            return _load_original_card_image(card, card_id)
        except HTTPError as exc:
            # Missing/forbidden images will not become available by retrying.
            retryable = exc.code == 429 or 500 <= exc.code < 600
            if not retryable or attempt == max_attempts:
                raise
            error = exc
        except (URLError, TimeoutError, ConnectionError, OSError) as exc:
            if attempt == max_attempts:
                raise
            error = exc

        delay = min(0.3 * (2 ** (attempt - 1)), 2.4)
        print(
            f"Image download retry {attempt}/{max_attempts - 1} for card {card_id} "
            f"after {type(error).__name__}: {error}; next attempt in {delay:.1f}s",
            flush=True,
        )
        time.sleep(delay)

    raise RuntimeError(f"Не удалось загрузить изображение карточки {card_id} после {max_attempts} попыток")


_THUMBNAIL_LOCKS: dict[str, threading.Lock] = {}
_THUMBNAIL_LOCKS_GUARD = threading.Lock()


def _thumbnail_cache_path(card_id: int, card: dict[str, Any]) -> Path:
    source_key = str(card.get("file_id") or card.get("image_url") or card_id)
    digest = hashlib.sha256(f"{card_id}:{source_key}".encode("utf-8")).hexdigest()

    # Prefer a persistent application data directory. Deployments with a mounted
    # persistent volume should set THUMBNAIL_CACHE_DIR to that mount explicitly.
    configured_dir = os.getenv("THUMBNAIL_CACHE_DIR", "").strip()
    candidates = [Path(configured_dir)] if configured_dir else [Path("/app/data/card_battler_thumbnails"), Path("/tmp/card_battler_thumbnails")]
    last_error: Exception | None = None
    for cache_dir in candidates:
        try:
            cache_dir.mkdir(parents=True, exist_ok=True)
            return cache_dir / f"{digest}.webp"
        except OSError as exc:
            last_error = exc
    raise RuntimeError(f"Не удалось создать каталог кэша миниатюр: {last_error}")


def _thumbnail_lock(cache_path: Path) -> threading.Lock:
    key = str(cache_path)
    with _THUMBNAIL_LOCKS_GUARD:
        lock = _THUMBNAIL_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _THUMBNAIL_LOCKS[key] = lock
        return lock


@app.get("/api/cards/{card_id}/thumbnail")
def get_card_thumbnail(
    card_id: int, init_data: str = Query(..., min_length=1, max_length=16_384)
) -> Response:
    """Return a cached, resized WebP thumbnail for a regular card image."""
    verify_miniapp_user(init_data)
    try:
        from psycopg import connect

        with connect(get_database_conninfo()) as conn:
            row = conn.execute(
                "SELECT data FROM cards WHERE id = %s OR data->>'id' = %s ORDER BY (id = %s) DESC LIMIT 1",
                (card_id, str(card_id), card_id),
            ).fetchone()
        if not row or not isinstance(row[0], dict):
            raise HTTPException(status_code=404, detail="Карточка не найдена в таблице cards.")
        card = row[0]
        cache_path = _thumbnail_cache_path(card_id, card)
        # Serialize cache misses within this worker. Re-check after acquiring the
        # lock because another request may have finished generating the thumbnail.
        with _thumbnail_lock(cache_path):
            if cache_path.is_file() and cache_path.stat().st_size > 0:
                image_bytes = cache_path.read_bytes()
            else:
                original = _load_original_card_image_with_retries(card, card_id, max_attempts=5)
                with Image.open(BytesIO(original)) as image:
                    image.thumbnail((320, 448), Image.Resampling.LANCZOS)
                    if image.mode not in ("RGB", "RGBA"):
                        image = image.convert("RGBA" if "transparency" in image.info else "RGB")
                    output = BytesIO()
                    image.save(output, format="WEBP", quality=78, method=4)
                    image_bytes = output.getvalue()
                # A unique temp file prevents collisions between workers/processes.
                temporary_path = cache_path.with_name(f"{cache_path.stem}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex}.tmp")
                try:
                    temporary_path.write_bytes(image_bytes)
                    temporary_path.replace(cache_path)
                finally:
                    try:
                        temporary_path.unlink(missing_ok=True)
                    except OSError:
                        pass

        return Response(
            image_bytes,
            media_type="image/webp",
            headers={"Cache-Control": "private, max-age=86400", "Vary": "Authorization"},
        )
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        print(f"Thumbnail generation failed for card {card_id}: {type(exc).__name__}: {exc}", flush=True)
        raise HTTPException(
            status_code=502, detail="Не удалось подготовить миниатюру карточки."
        ) from exc



# Matchmaking and online presence use dedicated PostgreSQL tables. They are
# independent from the bot's JSONB tables and safe across multiple API workers.
_MATCH_SCHEMA_READY = False
_MATCH_SCHEMA_LOCK = threading.Lock()


def _ensure_matchmaking_schema(conn) -> None:
    global _MATCH_SCHEMA_READY
    if _MATCH_SCHEMA_READY:
        return
    with _MATCH_SCHEMA_LOCK:
        if _MATCH_SCHEMA_READY:
            return
        conn.execute("""
            CREATE TABLE IF NOT EXISTS miniapp_player_heroes (
                user_id TEXT PRIMARY KEY,
                card_id BIGINT NOT NULL,
                updated_at DOUBLE PRECISION NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS miniapp_default_hero (
                id SMALLINT PRIMARY KEY CHECK (id = 1),
                image_bytes BYTEA NOT NULL,
                mime_type TEXT NOT NULL DEFAULT 'image/svg+xml'
            )
        """)
        default_hero_svg = b'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"><defs><radialGradient id="bg"><stop stop-color="#39465d"/><stop offset="1" stop-color="#101722"/></radialGradient><linearGradient id="gold" x2="0" y2="1"><stop stop-color="#f5dda4"/><stop offset="1" stop-color="#9c7139"/></linearGradient><linearGradient id="steel" x2="1" y2="1"><stop stop-color="#f0eee7"/><stop offset=".48" stop-color="#8d9bab"/><stop offset="1" stop-color="#354454"/></linearGradient></defs><circle cx="256" cy="256" r="245" fill="url(#bg)"/><circle cx="256" cy="256" r="224" fill="none" stroke="url(#gold)" stroke-width="9"/><circle cx="256" cy="256" r="207" fill="none" stroke="#d7b875" stroke-opacity=".28" stroke-width="2"/><path d="M256 70l18 33 37-8-7 38 34 18-34 18 7 38-37-8-18 33-18-33-37 8 7-38-34-18 34-18-7-38 37 8z" fill="#d7b875" opacity=".14"/><path d="M155 205l28-62 73-36 73 36 28 62-18 133-83 83-83-83z" fill="url(#steel)" stroke="url(#gold)" stroke-width="10" stroke-linejoin="round"/><path d="M183 203l25-48 48-25 48 25 25 48-26 20-47-17-47 17z" fill="#263344" stroke="#d7b875" stroke-width="5"/><path d="M180 227l76 30 76-30-13 100-63 63-63-63z" fill="#182536" stroke="#a9b5c2" stroke-width="6"/><path d="M256 257v123M205 274l51 24 51-24" fill="none" stroke="#d7b875" stroke-width="8" stroke-linecap="round"/><path d="M256 80l10 19-10 19-10-19zM94 256l19-10 19 10-19 10zM399 256l19-10 19 10-19 10z" fill="#f1d89c"/><path d="M140 390l-25 25m282-25l25 25" stroke="#d7b875" stroke-width="5" stroke-linecap="round" opacity=".6"/></svg>'''
        conn.execute(
            "INSERT INTO miniapp_default_hero(id, image_bytes, mime_type) VALUES (1, %s, 'image/svg+xml') ON CONFLICT(id) DO NOTHING",
            (default_hero_svg,),
        )
        conn.execute("""
            CREATE TABLE IF NOT EXISTS miniapp_presence (
                user_id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                last_seen DOUBLE PRECISION NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS miniapp_match_queue (
                user_id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                photo_url TEXT NOT NULL DEFAULT '',
                queued_at DOUBLE PRECISION NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS miniapp_decks (
                user_id TEXT PRIMARY KEY,
                card_ids JSONB NOT NULL,
                updated_at DOUBLE PRECISION NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS miniapp_match_lobbies (
                lobby_id TEXT PRIMARY KEY,
                player1_id TEXT NOT NULL,
                player1_name TEXT NOT NULL,
                player2_id TEXT NOT NULL,
                player2_name TEXT NOT NULL,
                player1_photo_url TEXT NOT NULL DEFAULT '',
                player2_photo_url TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'active',
                created_at DOUBLE PRECISION NOT NULL,
                finished_at DOUBLE PRECISION,
                first_player_id TEXT,
                turn_player_id TEXT,
                player1_deck JSONB NOT NULL DEFAULT '[]'::jsonb,
                player2_deck JSONB NOT NULL DEFAULT '[]'::jsonb,
                player1_hand JSONB NOT NULL DEFAULT '[]'::jsonb,
                player2_hand JSONB NOT NULL DEFAULT '[]'::jsonb,
                player1_charges INTEGER NOT NULL DEFAULT 1,
                player2_charges INTEGER NOT NULL DEFAULT 1,
                player1_max_charges INTEGER NOT NULL DEFAULT 1,
                player2_max_charges INTEGER NOT NULL DEFAULT 1,
                player1_turns INTEGER NOT NULL DEFAULT 0,
                player2_turns INTEGER NOT NULL DEFAULT 0
            )
        """)
        # Safe migrations for installations created by the earlier matchmaking test.
        conn.execute("ALTER TABLE miniapp_match_queue ADD COLUMN IF NOT EXISTS photo_url TEXT NOT NULL DEFAULT ''")
        conn.execute("ALTER TABLE miniapp_match_lobbies ADD COLUMN IF NOT EXISTS player1_photo_url TEXT NOT NULL DEFAULT ''")
        conn.execute("ALTER TABLE miniapp_match_lobbies ADD COLUMN IF NOT EXISTS player2_photo_url TEXT NOT NULL DEFAULT ''")
        conn.execute("ALTER TABLE miniapp_match_lobbies ADD COLUMN IF NOT EXISTS first_player_id TEXT")
        conn.execute("ALTER TABLE miniapp_match_lobbies ADD COLUMN IF NOT EXISTS turn_player_id TEXT")
        conn.execute("ALTER TABLE miniapp_match_lobbies ADD COLUMN IF NOT EXISTS turn_started_at DOUBLE PRECISION")
        conn.execute("ALTER TABLE miniapp_match_lobbies ADD COLUMN IF NOT EXISTS player1_ready BOOLEAN NOT NULL DEFAULT FALSE")
        conn.execute("ALTER TABLE miniapp_match_lobbies ADD COLUMN IF NOT EXISTS player2_ready BOOLEAN NOT NULL DEFAULT FALSE")
        conn.execute("ALTER TABLE miniapp_match_lobbies ADD COLUMN IF NOT EXISTS game_started_at DOUBLE PRECISION")
        conn.execute("ALTER TABLE miniapp_match_lobbies ADD COLUMN IF NOT EXISTS player1_played JSONB NOT NULL DEFAULT '[]'::jsonb")
        conn.execute("ALTER TABLE miniapp_match_lobbies ADD COLUMN IF NOT EXISTS player2_played JSONB NOT NULL DEFAULT '[]'::jsonb")
        conn.execute("ALTER TABLE miniapp_match_lobbies ADD COLUMN IF NOT EXISTS player1_last_burn JSONB")
        conn.execute("ALTER TABLE miniapp_match_lobbies ADD COLUMN IF NOT EXISTS player2_last_burn JSONB")
        conn.execute("ALTER TABLE miniapp_match_lobbies ADD COLUMN IF NOT EXISTS last_discharge JSONB")
        conn.execute("ALTER TABLE miniapp_match_lobbies ADD COLUMN IF NOT EXISTS last_summon JSONB")
        conn.execute("ALTER TABLE miniapp_match_lobbies ADD COLUMN IF NOT EXISTS last_ally_shield JSONB")
        conn.execute("ALTER TABLE miniapp_match_lobbies ADD COLUMN IF NOT EXISTS last_hero_effects JSONB NOT NULL DEFAULT '[]'::jsonb")
        conn.execute("ALTER TABLE miniapp_match_lobbies ADD COLUMN IF NOT EXISTS last_hero_ability JSONB")
        conn.execute("ALTER TABLE miniapp_match_lobbies ADD COLUMN IF NOT EXISTS last_resistance_summon JSONB")
        for column, definition in [
            ("player1_hero_ability_used_turn", "INTEGER NOT NULL DEFAULT -1"),
            ("player2_hero_ability_used_turn", "INTEGER NOT NULL DEFAULT -1"),
            ("player1_hero_abilities_used", "JSONB NOT NULL DEFAULT '{}'::jsonb"),
            ("player2_hero_abilities_used", "JSONB NOT NULL DEFAULT '{}'::jsonb"),
            ("player1_units", "JSONB NOT NULL DEFAULT '[]'::jsonb"),
            ("player2_units", "JSONB NOT NULL DEFAULT '[]'::jsonb"),
            ("player1_hero_health", "INTEGER NOT NULL DEFAULT 20"),
            ("player2_hero_health", "INTEGER NOT NULL DEFAULT 20"),
            ("player1_hero_resistance_deaths", "INTEGER NOT NULL DEFAULT 0"),
            ("player2_hero_resistance_deaths", "INTEGER NOT NULL DEFAULT 0"),
            ("player1_fatigue", "INTEGER NOT NULL DEFAULT 0"),
            ("player2_fatigue", "INTEGER NOT NULL DEFAULT 0"),
            ("player1_next_charge_penalty", "INTEGER NOT NULL DEFAULT 0"),
            ("player2_next_charge_penalty", "INTEGER NOT NULL DEFAULT 0"),
            ("player1_next_charge_bonus", "INTEGER NOT NULL DEFAULT 0"),
            ("player2_next_charge_bonus", "INTEGER NOT NULL DEFAULT 0"),
            ("player1_clockmaker_active", "BOOLEAN NOT NULL DEFAULT FALSE"),
            ("player2_clockmaker_active", "BOOLEAN NOT NULL DEFAULT FALSE"),
            ("clockmaker_reveal", "JSONB"),
            ("last_mind_control", "JSONB"),
            ("last_soul_possession", "JSONB"),
            ("last_giant_slayer", "JSONB"),
            ("last_luck", "JSONB"),
            ("winner_id", "TEXT"),
            ("last_attack", "JSONB"),
        ]:
            conn.execute(f"ALTER TABLE miniapp_match_lobbies ADD COLUMN IF NOT EXISTS {column} {definition}")
        for column, definition in [
            ("player1_deck", "JSONB NOT NULL DEFAULT '[]'::jsonb"),
            ("player2_deck", "JSONB NOT NULL DEFAULT '[]'::jsonb"),
            ("player1_hand", "JSONB NOT NULL DEFAULT '[]'::jsonb"),
            ("player2_hand", "JSONB NOT NULL DEFAULT '[]'::jsonb"),
            ("player1_charges", "INTEGER NOT NULL DEFAULT 1"),
            ("player2_charges", "INTEGER NOT NULL DEFAULT 1"),
            ("player1_max_charges", "INTEGER NOT NULL DEFAULT 1"),
            ("player2_max_charges", "INTEGER NOT NULL DEFAULT 1"),
            ("player1_turns", "INTEGER NOT NULL DEFAULT 0"),
            ("player2_turns", "INTEGER NOT NULL DEFAULT 0"),
            ("turn_started_at", "DOUBLE PRECISION"),
            ("player1_ready", "BOOLEAN NOT NULL DEFAULT FALSE"),
            ("player2_ready", "BOOLEAN NOT NULL DEFAULT FALSE"),
            ("game_started_at", "DOUBLE PRECISION"),
            ("player1_played", "JSONB NOT NULL DEFAULT '[]'::jsonb"),
            ("player2_played", "JSONB NOT NULL DEFAULT '[]'::jsonb"),
            ("player1_last_burn", "JSONB"),
            ("player2_last_burn", "JSONB"),
        ]:
            conn.execute(f"ALTER TABLE miniapp_match_lobbies ADD COLUMN IF NOT EXISTS {column} {definition}")
        _MATCH_SCHEMA_READY = True


def _telegram_photo_url(init_data: str, profile: dict[str, Any]) -> str:
    """Return the signed Telegram profile photo URL when available."""
    try:
        verified = verify_init_data(init_data, get_bot_token(), max_age_seconds=int(os.getenv("MAX_INIT_DATA_AGE_SECONDS", "86400")))
        photo = str(verified.get("user", {}).get("photo_url") or profile.get("photo_url") or "").strip()
        return photo if photo.startswith("https://") else ""
    except Exception:
        return ""


def _initialize_lobby_state(conn, lobby_id: str, player1_id: str, player2_id: str) -> None:
    """Shuffle both saved decks and deal the opening two cards exactly once."""
    decks = []
    hands = []
    clockmaker_flags = []
    catalogue = {int(item["id"]): item for item in read_card_catalogue()}
    clockmaker_reveal_items = []
    for player_id in (player1_id, player2_id):
        deck = _saved_deck_ids(player_id)
        # Clockmaker is checked once against the complete saved deck at match setup.
        # Reveal one copy before dealing, then return it to a random position in the deck.
        clockmaker_card_id = next(
            (int(card_id) for card_id in deck if _card_has_effect(catalogue.get(int(card_id)), "clockmaker")),
            None,
        )
        clockmaker_flags.append(clockmaker_card_id is not None)
        if clockmaker_card_id is not None:
            deck.remove(clockmaker_card_id)
            clockmaker_reveal_items.append({"owner_id": str(player_id), "card_id": clockmaker_card_id})
        random.shuffle(deck)
        hands.append(deck[:2])
        remaining_deck = deck[2:]
        if clockmaker_card_id is not None:
            # The revealed copy is not consumed and cannot enter the opening hand.
            remaining_deck.insert(random.randrange(len(remaining_deck) + 1), clockmaker_card_id)
        decks.append(remaining_deck)
    clockmaker_reveal = (
        {"event_id": time.time_ns(), "items": clockmaker_reveal_items}
        if clockmaker_reveal_items else None
    )
    first_player_id = random.choice([player1_id, player2_id])
    player1_hero_health = _hero_health_from_database(conn, player1_id)
    player2_hero_health = _hero_health_from_database(conn, player2_id)
    conn.execute(
        "UPDATE miniapp_match_lobbies SET first_player_id=%s, turn_player_id=%s, "
        "player1_deck=%s::jsonb, player2_deck=%s::jsonb, player1_hand=%s::jsonb, player2_hand=%s::jsonb, "
        "player1_charges=1, player2_charges=1, player1_max_charges=1, player2_max_charges=1, "
        "player1_turns=CASE WHEN %s=player1_id THEN 1 ELSE 0 END, "
        "player2_turns=CASE WHEN %s=player2_id THEN 1 ELSE 0 END, "
        "player1_clockmaker_active=%s, player2_clockmaker_active=%s, clockmaker_reveal=%s::jsonb, last_mind_control=NULL, turn_started_at=NULL, "
        "player1_ready=FALSE, player2_ready=FALSE, game_started_at=NULL, player1_played='[]'::jsonb, player2_played='[]'::jsonb, "
        "player1_last_burn=NULL, player2_last_burn=NULL, player1_units='[]'::jsonb, player2_units='[]'::jsonb, player1_hero_health=%s, player2_hero_health=%s, player1_fatigue=0, player2_fatigue=0, player1_hero_ability_used_turn=-1, player2_hero_ability_used_turn=-1, player1_hero_abilities_used='{}'::jsonb, player2_hero_abilities_used='{}'::jsonb, player1_hero_resistance_deaths=0, player2_hero_resistance_deaths=0, winner_id=NULL, last_attack=NULL, last_summon=NULL, last_resistance_summon=NULL, last_ally_shield=NULL, last_hero_effects='[]'::jsonb, last_hero_ability=NULL WHERE lobby_id=%s",
        (first_player_id, first_player_id, json.dumps(decks[0]), json.dumps(decks[1]),
         json.dumps(hands[0]), json.dumps(hands[1]), first_player_id, first_player_id,
         clockmaker_flags[0], clockmaker_flags[1], json.dumps(clockmaker_reveal) if clockmaker_reveal else None,
         player1_hero_health, player2_hero_health, lobby_id),
    )


def _hero_photo_details(
    conn, user_id: str, init_data: str, catalogue: dict[int, dict[str, Any]]
) -> tuple[str, str]:
    row = conn.execute("SELECT card_id FROM miniapp_player_heroes WHERE user_id=%s", (user_id,)).fetchone()
    if row and row[0] is not None:
        owned_row = conn.execute("SELECT data FROM users WHERE id=%s", (str(user_id),)).fetchone()
        owned_ids = (owned_row[0].get("cards", []) if owned_row and isinstance(owned_row[0], dict) else [])
        card_id = int(row[0])
        card = catalogue.get(card_id) if card_id in {int(value) for value in owned_ids if str(value).isdigit()} else None
        if card and _as_bool(card.get("is_hero", False)):
            media_type = str(card.get("media_type") or "photo").lower()
            auth_query = quote(init_data, safe="")
            if card.get("media_source") == "file_id" and card.get("has_file"):
                endpoint = _card_media_endpoint(card)
                return f"/api/cards/{int(card['id'])}/{endpoint}?init_data={auth_query}", media_type
            if _card_uses_original_media(card) and card.get("image_url"):
                return f"/api/cards/{int(card['id'])}/media?init_data={auth_query}", media_type
            if card.get("image_url"):
                return str(card["image_url"]), media_type
    return "/heroes/dc-pd-officer.png", "photo"


HERO_ACTIVE_ABILITY_DEFINITIONS: dict[str, dict[str, Any]] = {
    "hero_explosion": {
        "name": "Взрыв", "icon": "💣", "cost": 2, "mode": "click", "passive": False,
        "description": "За 2 заряда наносит 1 урон всем картам противника.",
    },
    "hero_black_lanterns": {
        "name": "Чёрные фонари", "icon": "🖐", "cost": 0, "mode": "passive", "passive": True,
        "description": "Все ваши карты при смертельном уроне имеют 50% шанс возродиться с 1 здоровьем.",
    },
    "hero_solar_energy": {
        "name": "Энергия солнца", "icon": "☀️", "cost": 3, "mode": "click", "passive": False,
        "description": "За 3 заряда все ваши карты на поле получают +1 к атаке и +1 к здоровью.",
    },
    "hero_resistance": {
        "name": "Сопротивление", "icon": "🛡️", "cost": 0, "mode": "passive", "passive": True,
        "description": "После смерти каждых 3 союзных карт призывает указанную карту.",
    },
    "hero_director": {
        "name": "Директор", "icon": "🎬", "cost": 0, "mode": "click", "passive": False, "resource": "health",
        "description": "За 1 здоровье героя возьмите 1 карту из колоды. Используется один раз за ход.",
    },
    "hero_journalist": {
        "name": "Журналист", "icon": "🖋️", "cost": 3, "mode": "click", "passive": False,
        "description": "За 3 заряда каждая карта на поле получает случайные атаку и здоровье от 1 до 5.",
    },
}


def _selected_hero_card(conn, user_id: str, catalogue: dict[int, dict[str, Any]]) -> dict[str, Any] | None:
    row = conn.execute("SELECT card_id FROM miniapp_player_heroes WHERE user_id=%s", (str(user_id),)).fetchone()
    if not row or row[0] is None:
        return None
    try:
        card = catalogue.get(int(row[0]))
    except (TypeError, ValueError):
        return None
    return card if card and bool(card.get("is_hero", False)) else None


def _hero_health_value(hero_card: dict[str, Any] | None) -> int:
    if not hero_card:
        return 20
    try:
        return max(1, min(100, int(hero_card.get("hero_health", 20) or 20)))
    except (TypeError, ValueError):
        return 20


def _hero_abilities_payload(
    hero_card: dict[str, Any] | None,
    used_turns: dict[str, Any] | None,
    turn_count: int,
    is_active_turn: bool,
    game_started: bool,
    charges: int,
    legacy_shot_used_turn: int = -1,
    hero_health: int = 20,
    catalogue: dict[int, dict[str, Any]] | None = None,
    hero_hand_count: int = 0,
) -> list[dict[str, Any]]:
    """Return public hero abilities and their current readiness state."""
    used = used_turns if isinstance(used_turns, dict) else {}
    result: list[dict[str, Any]] = []
    if hero_card is None:
        used_this_turn = int(legacy_shot_used_turn if legacy_shot_used_turn is not None else -1) == int(turn_count)
        result.append({
            "id": "dc_pd_shot", "name": "Выстрел", "icon": "🎯", "cost": 1,
            "mode": "target", "passive": False, "description": "Наносит 1 урон любой выбранной цели противника, игнорируя «Защитника».",
            "enabled": True, "used_this_turn": used_this_turn,
            "can_use": bool(is_active_turn and game_started and int(charges) >= 1 and not used_this_turn),
        })
        return result

    for effect in hero_card.get("effects", []) if isinstance(hero_card.get("effects", []), list) else []:
        if not isinstance(effect, dict) or effect.get("enabled", True) is False:
            continue
        ability_id = str(effect.get("type", "")).strip().lower()
        definition = HERO_ACTIVE_ABILITY_DEFINITIONS.get(ability_id)
        if not definition:
            continue
        is_passive = bool(definition.get("passive"))
        used_this_turn = int(used.get(ability_id, -1) if used.get(ability_id, -1) is not None else -1) == int(turn_count)
        cost = int(definition.get("cost", 0))
        description = definition["description"]
        if ability_id == "hero_resistance":
            resistance_effect = _card_effect(hero_card, "hero_resistance")
            try:
                summon_card_id = int((resistance_effect or {}).get("card_id") or (hero_card or {}).get("resistance_card_id") or 0)
            except (TypeError, ValueError):
                summon_card_id = 0
            summon_card = (catalogue or {}).get(summon_card_id)
            if summon_card and summon_card.get("stats_available"):
                description = f"После смерти каждых 3 ваших карт призывает «{summon_card.get('title') or f'Карта #{summon_card_id}'}» (ID {summon_card_id}), если на поле есть свободное место. Счётчик смертей сохраняется весь матч."
            elif summon_card:
                description = f"Карта #{summon_card_id} найдена, но у неё нет характеристик атаки и здоровья. Укажите другую карту для призыва."
            elif summon_card_id:
                description = f"После смерти каждых 3 ваших карт призывает карту #{summon_card_id}, если на поле есть свободное место. Сейчас карта с этим ID не найдена или у неё нет характеристик."
        can_use = bool(is_active_turn and game_started and not used_this_turn)
        if definition.get("resource") == "health":
            can_use = can_use and int(hero_health) > 1 and int(hero_hand_count) < 5
        else:
            can_use = can_use and int(charges) >= cost
        result.append({
            "id": ability_id,
            "name": definition["name"],
            "icon": definition["icon"],
            "cost": cost,
            "resource": str(definition.get("resource") or "charges"),
            "mode": definition["mode"],
            "passive": is_passive,
            "description": description,
            "enabled": True,
            "used_this_turn": False if is_passive else used_this_turn,
            "can_use": False if is_passive else can_use,
        })
    return result


def _player_has_hero_effect(conn, user_id: str, catalogue: dict[int, dict[str, Any]], effect_type: str) -> bool:
    hero_card = _selected_hero_card(conn, user_id, catalogue)
    return _card_has_effect(hero_card, effect_type)


def _resolve_hero_resistance_summons(
    conn,
    lobby_id: str,
    player1_id: str,
    player2_id: str,
    previous_player1_units: list[dict[str, Any]],
    previous_player2_units: list[dict[str, Any]],
    player1_units: list[dict[str, Any]],
    player2_units: list[dict[str, Any]],
    catalogue: dict[int, dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Count allied unit deaths and summon the configured card for every 3 deaths."""
    counters = conn.execute(
        "SELECT player1_hero_resistance_deaths, player2_hero_resistance_deaths, player1_turns, player2_turns "
        "FROM miniapp_match_lobbies WHERE lobby_id=%s FOR UPDATE",
        (lobby_id,),
    ).fetchone()
    count1, count2, turn1, turn2 = counters or (0, 0, 0, 0)
    count1, count2 = max(0, int(count1 or 0)), max(0, int(count2 or 0))
    player1_units = list(player1_units or [])
    player2_units = list(player2_units or [])
    summons: list[dict[str, Any]] = []

    def process_team(owner_id: str, before: list[dict[str, Any]], after: list[dict[str, Any]], death_counter: int, turn_number: int) -> int:
        hero_card = _selected_hero_card(conn, owner_id, catalogue)
        resistance_effect = _card_effect(hero_card, "hero_resistance")
        if not resistance_effect:
            return death_counter
        previous_ids = {str(unit.get("unit_id")) for unit in (before or []) if unit.get("unit_id")}
        current_ids = {str(unit.get("unit_id")) for unit in after if unit.get("unit_id")}
        death_counter += len(previous_ids - current_ids)
        try:
            summon_card_id = int(resistance_effect.get("card_id") or (hero_card or {}).get("resistance_card_id") or 0)
        except (TypeError, ValueError):
            summon_card_id = 0
        summon_card = catalogue.get(summon_card_id)
        if not summon_card or not summon_card.get("stats_available"):
            return death_counter
        while death_counter >= 3 and len(after) < 5:
            unit_id = uuid.uuid4().hex
            after.append({
                "card_id": summon_card_id,
                "unit_id": unit_id,
                "hp": max(1, int(summon_card.get("hp") or 1)),
                "max_hp": max(1, int(summon_card.get("hp") or 1)),
                "attack": max(0, int(summon_card.get("attack") or 0)),
                "summoned_turn": int(turn_number or 0),
                "attacked_turn": -1,
                "attack_count": 0,
                "shield": _card_has_effect(summon_card, "shield"),
                "rebirth_available": _card_has_effect(summon_card, "rebirth"),
                "resistance_summon_event_id": time.time_ns(),
            })
            summons.append({"owner_id": str(owner_id), "unit_id": unit_id, "card_id": summon_card_id})
            death_counter -= 3
        return death_counter

    count1 = process_team(str(player1_id), previous_player1_units or [], player1_units, count1, int(turn1 or 0))
    count2 = process_team(str(player2_id), previous_player2_units or [], player2_units, count2, int(turn2 or 0))
    event = {"event_id": time.time_ns(), "summons": summons} if summons else None
    conn.execute(
        "UPDATE miniapp_match_lobbies SET player1_hero_resistance_deaths=%s, player2_hero_resistance_deaths=%s, "
        "last_resistance_summon=COALESCE(%s::jsonb, last_resistance_summon) WHERE lobby_id=%s",
        (count1, count2, json.dumps(event) if event else None, lobby_id),
    )
    return player1_units, player2_units


def _try_resolve_unit_rebirth(
    unit: dict[str, Any],
    catalogue: dict[int, dict[str, Any]],
    black_lanterns_active: bool = False,
) -> str | None:
    """Resolve one lethal event: intrinsic Rebirth first, then Black Lanterns 50% aura."""
    if int(unit.get("hp", 0) or 0) > 0:
        return None
    can_rebirth = unit.get("rebirth_available")
    if can_rebirth is None:
        can_rebirth = _unit_has_effect(unit, catalogue, "rebirth")
    if can_rebirth:
        unit["hp"] = 1
        unit["max_hp"] = max(1, int(unit.get("max_hp", 1) or 1))
        unit["rebirth_available"] = False
        unit["rebirth_event_id"] = time.time_ns()
        return "rebirth"
    if black_lanterns_active and random.random() < 0.5:
        unit["hp"] = 1
        unit["max_hp"] = max(1, int(unit.get("max_hp", 1) or 1))
        unit["black_lantern_event_id"] = time.time_ns()
        return "black_lanterns"
    return None


def _hero_health_from_database(conn, user_id: str) -> int:
    """Read an individual hero's configured maximum health from cards.data."""
    row = conn.execute(
        "SELECT c.data FROM cards c JOIN miniapp_player_heroes h ON h.card_id=c.id WHERE h.user_id=%s",
        (str(user_id),),
    ).fetchone()
    if not row or not isinstance(row[0], dict) or not _as_bool(row[0].get("hero", False)):
        return 20
    try:
        return max(1, min(100, int(row[0].get("hero_health", 20) or 20)))
    except (TypeError, ValueError):
        return 20


def _card_has_effect(card: dict[str, Any] | None, effect_type: str) -> bool:
    """Check whether a card has an enabled declarative battlefield effect."""
    if not card:
        return False
    effects = card.get("effects", [])
    if not isinstance(effects, list):
        return False
    return any(
        isinstance(effect, dict)
        and str(effect.get("type", "")).strip().lower() == effect_type
        and effect.get("enabled", True) is not False
        for effect in effects
    )


def _card_effect(card: dict[str, Any] | None, effect_type: str) -> dict[str, Any] | None:
    """Return the enabled effect configuration for a card."""
    if not card or not isinstance(card.get("effects", []), list):
        return None
    for effect in card.get("effects", []):
        if (
            isinstance(effect, dict)
            and str(effect.get("type", "")).strip().lower() == effect_type
            and effect.get("enabled", True) is not False
        ):
            return effect
    return None


def _unit_effect(unit: dict[str, Any], catalogue: dict[int, dict[str, Any]], effect_type: str) -> dict[str, Any] | None:
    """Return a unit's native or Soul-Possession-granted battlefield effect."""
    for effect in (unit.get("granted_effects") or []):
        if (
            isinstance(effect, dict)
            and str(effect.get("type", "")).strip().lower() == effect_type
            and effect.get("enabled", True) is not False
        ):
            return effect
    try:
        card = catalogue.get(int(unit.get("card_id", 0)))
    except (TypeError, ValueError):
        card = None
    return _card_effect(card, effect_type)


def _unit_has_effect(unit: dict[str, Any], catalogue: dict[int, dict[str, Any]], effect_type: str) -> bool:
    return _unit_effect(unit, catalogue, effect_type) is not None


def _turn_duration_seconds(conn, lobby_id: str, player_id: str) -> int:
    """Return the active turn length for this player (60s, or 75s with Clockmaker at match start)."""
    row = conn.execute(
        "SELECT player1_id, player1_clockmaker_active, player2_clockmaker_active "
        "FROM miniapp_match_lobbies WHERE lobby_id=%s",
        (lobby_id,),
    ).fetchone()
    if not row:
        return 60
    has_clockmaker = bool(row[1] if str(player_id) == str(row[0]) else row[2])
    return 75 if has_clockmaker else 60


def _inspiration_settings(card: dict[str, Any] | None) -> tuple[str, int]:
    """Return the configured Inspiration stat and amount. Old cards default to +1 attack."""
    effect = _card_effect(card, "inspiration")
    if not effect:
        return "attack", 0
    raw_stat = (card or {}).get("inspiration_stat", effect.get("stat", "attack"))
    stat = str(raw_stat or "attack").strip().lower()
    if stat in {"hp", "health", "здоровье", "здоровья"}:
        stat = "health"
    elif stat in {"attack", "атака", "атаку"}:
        stat = "attack"
    else:
        stat = "attack"
    raw_amount = (card or {}).get("inspiration_amount", effect.get("amount", 1))
    try:
        amount = max(0, min(99, int(raw_amount)))
    except (TypeError, ValueError):
        try:
            amount = max(0, min(99, int(effect.get("amount", 1))))
        except (TypeError, ValueError):
            amount = 1
    return stat, amount


def _unit_inspiration_settings(unit: dict[str, Any], catalogue: dict[int, dict[str, Any]]) -> tuple[str, int]:
    try:
        card = catalogue.get(int(unit.get("card_id", 0)))
    except (TypeError, ValueError):
        card = None
    effect = _unit_effect(unit, catalogue, "inspiration")
    if not effect:
        return "attack", 0
    stat, amount = _inspiration_settings({
        **(card or {}),
        "effects": [effect],
        "inspiration_stat": effect.get("stat", (card or {}).get("inspiration_stat", "attack")),
        "inspiration_amount": effect.get("amount", (card or {}).get("inspiration_amount", 1)),
    })
    return stat, amount


def _unit_inspiration_attack_amount(unit: dict[str, Any], catalogue: dict[int, dict[str, Any]]) -> int:
    stat, amount = _unit_inspiration_settings(unit, catalogue)
    return amount if stat == "attack" else 0


def _unit_inspiration_health_amount(unit: dict[str, Any], catalogue: dict[int, dict[str, Any]]) -> int:
    stat, amount = _unit_inspiration_settings(unit, catalogue)
    return amount if stat == "health" else 0


def _sync_inspiration_health_auras(
    units: list[dict[str, Any]] | None,
    catalogue: dict[int, dict[str, Any]],
    black_lanterns_active: bool = False,
) -> list[dict[str, Any]]:
    """Apply/remove continuous Inspiration health bonuses on a team's units.

    The bonus increases both current and maximum health while its source is on
    the board. ``inspiration_health_bonus_applied`` tracks the amount already
    included in the unit's saved stats, so repeated syncs never stack it twice.
    If losing an aura reduces a unit to zero, Rebirth may rescue it once.
    """
    current_units = list(units or [])
    # Removing a source can remove health from several other units and cause a
    # chain of deaths. Recalculate until the team reaches a stable state.
    for _ in range(len(current_units) + 2):
        total_bonus = 0
        for source in current_units:
            total_bonus += _unit_inspiration_health_amount(source, catalogue)

        for unit in current_units:
            old_bonus = max(0, int(unit.get("inspiration_health_bonus_applied", 0) or 0))
            delta = total_bonus - old_bonus
            if delta:
                current_hp = int(unit.get("hp", 0) or 0)
                current_max_hp = int(unit.get("max_hp", current_hp) or current_hp)
                unit["hp"] = current_hp + delta
                unit["max_hp"] = max(1, current_max_hp + delta)
            unit["inspiration_health_bonus_applied"] = total_bonus

        dead_units = [unit for unit in current_units if int(unit.get("hp", 0) or 0) <= 0]
        if not dead_units:
            break

        removed_any = False
        surviving_units: list[dict[str, Any]] = []
        for unit in current_units:
            if int(unit.get("hp", 0) or 0) <= 0:
                try:
                    card = catalogue.get(int(unit.get("card_id", 0)))
                except (TypeError, ValueError):
                    card = None
                revival = _try_resolve_unit_rebirth(unit, catalogue, black_lanterns_active)
                if not revival:
                    removed_any = True
                    continue
            surviving_units.append(unit)
        current_units = surviving_units
        if not removed_any:
            break
    return current_units


def _effective_unit_attack(
    unit: dict[str, Any],
    allies: list[dict[str, Any]],
    enemies: list[dict[str, Any]],
    catalogue: dict[int, dict[str, Any]],
) -> int:
    """Calculate an on-board unit's attack after continuous Fear/Inspiration auras."""
    try:
        card_id = int(unit.get("card_id", 0))
    except (TypeError, ValueError):
        card_id = 0
    card = catalogue.get(card_id) or {}
    try:
        base_attack = int(unit.get("attack", card.get("attack", 0)) or 0)
    except (TypeError, ValueError):
        base_attack = int(card.get("attack", 0) or 0)

    inspiration_bonus = sum(
        _unit_inspiration_attack_amount(ally, catalogue)
        for ally in (allies or [])
    )

    fear_penalty = sum(
        1 for enemy in (enemies or [])
        if _unit_has_effect(enemy, catalogue, "fear")
    )
    return max(0, base_attack + inspiration_bonus - fear_penalty)


def _battle_payload(conn, user_id: str, init_data: str, profile: dict[str, Any]) -> dict[str, Any]:
    """Build the authoritative battlefield snapshot for the current player."""
    lobby = conn.execute(
        "SELECT lobby_id, player1_id, player1_name, player2_id, player2_name, player1_photo_url, player2_photo_url, "
        "first_player_id, turn_player_id, player1_deck, player2_deck, player1_hand, player2_hand, "
        "player1_charges, player2_charges, player1_max_charges, player2_max_charges, turn_started_at, "
        "player1_ready, player2_ready, game_started_at, player1_played, player2_played, player1_last_burn, player2_last_burn, "
        "player1_units, player2_units, player1_hero_health, player2_hero_health, last_attack, last_discharge, last_summon, last_resistance_summon, last_ally_shield, last_hero_effects, "
        "player1_turns, player2_turns, player1_hero_ability_used_turn, player2_hero_ability_used_turn, last_hero_ability, "
        "player1_hero_abilities_used, player2_hero_abilities_used, player1_clockmaker_active, player2_clockmaker_active, "
        "clockmaker_reveal, last_mind_control, last_soul_possession, last_giant_slayer, last_luck "
        "FROM miniapp_match_lobbies WHERE status='active' AND (player1_id=%s OR player2_id=%s) "
        "ORDER BY created_at DESC LIMIT 1", (user_id, user_id)
    ).fetchone()
    if not lobby:
        return {}
    if not lobby[7] or not lobby[8]:
        _initialize_lobby_state(conn, lobby[0], lobby[1], lobby[3])
        return _battle_payload(conn, user_id, init_data, profile)
    (lobby_id, p1_id, p1_name, p2_id, p2_name, p1_photo, p2_photo, first_player_id, turn_player_id,
     p1_deck, p2_deck, p1_hand, p2_hand, p1_charges, p2_charges, p1_max, p2_max,
     turn_started_at, p1_ready, p2_ready, game_started_at, p1_played, p2_played, p1_last_burn, p2_last_burn, p1_units, p2_units, p1_hero_health, p2_hero_health, last_attack, last_discharge, last_summon, last_resistance_summon, last_ally_shield, last_hero_effects,
     p1_turns, p2_turns, p1_hero_used_turn, p2_hero_used_turn, last_hero_ability,
     p1_hero_abilities_used, p2_hero_abilities_used, p1_clockmaker_active, p2_clockmaker_active,
     clockmaker_reveal, last_mind_control, last_soul_possession, last_giant_slayer, last_luck) = lobby
    is_first = user_id == p1_id
    opponent_name = p2_name if is_first else p1_name
    opponent_photo = p2_photo if is_first else p1_photo
    own_hand = p1_hand if is_first else p2_hand
    opponent_hand = p2_hand if is_first else p1_hand
    own_deck = p1_deck if is_first else p2_deck
    own_charges = p1_charges if is_first else p2_charges
    opponent_charges = p2_charges if is_first else p1_charges
    own_max = p1_max if is_first else p2_max
    catalogue = {item["id"]: item for item in read_card_catalogue()}
    auth_query = quote(init_data, safe="")

    def serialize_effects(source_card: dict[str, Any]) -> list[dict[str, Any]]:
        raw_effects = source_card.get("effects", [])
        if not isinstance(raw_effects, list):
            return []
        serialized = []
        for raw_effect in raw_effects:
            if not isinstance(raw_effect, dict):
                continue
            effect = dict(raw_effect)
            effect_type = str(effect.get("type", "")).lower()
            if effect_type == "summon":
                try:
                    summoned_id = int(effect.get("card_id") or source_card.get("summon_card_id") or 0)
                except (TypeError, ValueError):
                    summoned_id = 0
                summoned_card = catalogue.get(summoned_id)
                if summoned_card:
                    effect["summon_card_title"] = summoned_card.get("title") or f"Карта #{summoned_id}"
                    effect["card_id"] = summoned_id
            elif effect_type == "hero_resistance":
                try:
                    resistance_card_id = int(effect.get("card_id") or source_card.get("resistance_card_id") or 0)
                except (TypeError, ValueError):
                    resistance_card_id = 0
                resistance_card = catalogue.get(resistance_card_id)
                effect["card_id"] = resistance_card_id
                if resistance_card:
                    effect["resistance_card_title"] = resistance_card.get("title") or f"Карта #{resistance_card_id}"
            elif effect_type == "inspiration":
                stat, amount = _inspiration_settings(source_card)
                effect["stat"] = stat
                effect["amount"] = amount
            serialized.append(effect)
        return serialized

    hand = []
    # Hands store card template IDs, so duplicate copies of the same card can
    # occur. Give each occurrence a stable per-card key for React reconciliation.
    # Without this key, duplicate React keys can leave phantom cards or reuse the
    # wrong image after a stolen card or a draw is appended to the hand.
    hand_occurrences: dict[int, int] = {}
    for card_id in (own_hand or []):
        numeric_card_id = int(card_id)
        card = catalogue.get(numeric_card_id)
        if not card:
            continue
        occurrence = hand_occurrences.get(numeric_card_id, 0)
        hand_occurrences[numeric_card_id] = occurrence + 1
        media_type = str(card.get("media_type") or "photo").lower()
        endpoint = _card_media_endpoint(card)
        hand.append({
            "id": numeric_card_id,
            "hand_instance_key": f"{numeric_card_id}:{occurrence}",
            "title": card["title"], "rarity": card["rarity"],
            "image_url": f"/api/cards/{numeric_card_id}/{endpoint}?init_data={auth_query}",
            "media_type": media_type,
            "value": card.get("value", 0), "attack": card.get("attack", 0), "hp": card.get("hp", 0),
            "effects": serialize_effects(card),
            "has_defender": _card_has_effect(card, "defender"),
        })
    def serialize_played_cards(card_ids):
        result = []
        for card_id in (card_ids or []):
            try:
                card = catalogue.get(int(card_id))
            except (TypeError, ValueError):
                card = None
            if not card:
                continue
            media_type = str(card.get("media_type") or "photo").lower()
            endpoint = _card_media_endpoint(card)
            result.append({
                "id": int(card_id), "title": card["title"], "rarity": card["rarity"],
                "image_url": f"/api/cards/{card_id}/{endpoint}?init_data={auth_query}",
                "media_type": media_type,
                "value": card.get("value", 0), "attack": card.get("attack", 0), "hp": card.get("hp", 0),
                "effects": serialize_effects(card),
                "has_defender": _card_has_effect(card, "defender"),
            })
        return result
    own_units = p1_units if is_first else p2_units
    opponent_units = p2_units if is_first else p1_units
    own_units = _sync_inspiration_health_auras(list(own_units or []), catalogue)
    opponent_units = _sync_inspiration_health_auras(list(opponent_units or []), catalogue)
    own_turn_count = conn.execute("SELECT player1_turns, player2_turns FROM miniapp_match_lobbies WHERE lobby_id=%s", (lobby_id,)).fetchone()
    current_turn_count = int((own_turn_count[0] if is_first else own_turn_count[1]) or 0)
    opponent_turn_count = int((own_turn_count[1] if is_first else own_turn_count[0]) or 0)
    own_clockmaker_active = bool(p1_clockmaker_active if is_first else p2_clockmaker_active)
    active_turn_duration = 75 if bool(p1_clockmaker_active if turn_player_id == p1_id else p2_clockmaker_active) else 60
    player_hero_card = _selected_hero_card(conn, user_id, catalogue)
    opponent_id = p2_id if is_first else p1_id
    opponent_hero_card = _selected_hero_card(conn, opponent_id, catalogue)
    player_used_map = p1_hero_abilities_used if is_first else p2_hero_abilities_used
    opponent_used_map = p2_hero_abilities_used if is_first else p1_hero_abilities_used
    player_legacy_used = p1_hero_used_turn if is_first else p2_hero_used_turn
    opponent_legacy_used = p2_hero_used_turn if is_first else p1_hero_used_turn
    player_hero_abilities = _hero_abilities_payload(
        player_hero_card, player_used_map, current_turn_count, turn_player_id == user_id,
        game_started_at is not None, int(own_charges or 0), int(player_legacy_used if player_legacy_used is not None else -1),
        int(p1_hero_health if is_first else p2_hero_health), catalogue, len(own_hand or []),
    )
    opponent_hero_abilities = _hero_abilities_payload(
        opponent_hero_card, opponent_used_map, opponent_turn_count, turn_player_id == opponent_id,
        game_started_at is not None, int(opponent_charges or 0),
        int(opponent_legacy_used if opponent_legacy_used is not None else -1),
        int(p2_hero_health if is_first else p1_hero_health), catalogue, len(opponent_hand or []),
    )
    # Backward-compatible single-ability fields keep the existing DC PD Officer button working.
    player_default_ability = next((item for item in player_hero_abilities if item["id"] == "dc_pd_shot"), None)
    opponent_default_ability = next((item for item in opponent_hero_abilities if item["id"] == "dc_pd_shot"), None)
    player_hero_health_max = _hero_health_value(player_hero_card)
    opponent_hero_health_max = _hero_health_value(opponent_hero_card)
    def serialize_units(units, allies, enemies):
        result = []
        for unit in (units or []):
            card_id = int(unit.get("card_id", 0))
            cards = serialize_played_cards([card_id])
            if not cards:
                continue
            card = cards[0]
            granted = [item for item in (unit.get("granted_effects") or []) if isinstance(item, dict) and item.get("enabled", True) is not False]
            if granted:
                base_effects = list(card.get("effects") or [])
                seen_types = {str(item.get("type", "")).lower() for item in base_effects if isinstance(item, dict)}
                for item in granted:
                    effect_type = str(item.get("type", "")).lower()
                    if effect_type and effect_type not in seen_types:
                        base_effects.append(dict(item))
                        seen_types.add(effect_type)
                card["effects"] = base_effects
            card["has_defender"] = _unit_has_effect(unit, catalogue, "defender")
            card["attack"] = _effective_unit_attack(unit, allies or [], enemies or [], catalogue)
            card["hp"] = int(unit.get("hp", card["hp"]))
            card["unit_instance_id"] = str(unit.get("unit_id") or f"own-{len(result)}-{card_id}")
            card["transform_event_id"] = unit.get("transform_event_id")
            card["shield_active"] = bool(unit.get("shield", False))
            card["shield_break_event_id"] = unit.get("shield_break_event_id")
            card["burn_remaining"] = max(0, int(unit.get("burn_remaining", 0) or 0))
            card["invulnerable_active"] = int(unit.get("invulnerable_until_turn", -1) or -1) >= current_turn_count
            card["rebirth_available"] = bool(unit.get("rebirth_available", _unit_has_effect(unit, catalogue, "rebirth")))
            card["rebirth_event_id"] = unit.get("rebirth_event_id")
            card["black_lantern_event_id"] = unit.get("black_lantern_event_id")
            mind_control_skip_turn = int(unit.get("mind_control_skip_turn", -1) if unit.get("mind_control_skip_turn") is not None else -1)
            card["mind_control_skip_active"] = mind_control_skip_turn == current_turn_count
            attack_count = int(unit.get("attack_count", 0)) if int(unit.get("attacked_turn", -1)) == current_turn_count else 0
            max_attacks = 2 if _unit_has_effect(unit, catalogue, "double_attack") else 1
            card["attacks_remaining"] = max(0, max_attacks - attack_count)
            has_speed = _unit_has_effect(unit, catalogue, "speed")
            # A unit with zero effective attack cannot attack. This includes base-0
            # units and units reduced to zero by Fear after all aura modifiers.
            card["can_attack"] = (
                int(card.get("attack", 0) or 0) > 0
                and (has_speed or int(unit.get("summoned_turn", 0)) < current_turn_count)
                and attack_count < max_attacks
                and mind_control_skip_turn != current_turn_count
            )
            result.append(card)
        return result
    own_played = serialize_units(own_units, own_units or [], opponent_units or [])
    opponent_played = serialize_played_cards(p2_played if is_first else p1_played)
    # Opponent card health is read from the opponent's persistent unit state.
    for index, (card, unit) in enumerate(zip(opponent_played, opponent_units or [])):
        granted = [item for item in (unit.get("granted_effects") or []) if isinstance(item, dict) and item.get("enabled", True) is not False]
        if granted:
            base_effects = list(card.get("effects") or [])
            seen_types = {str(item.get("type", "")).lower() for item in base_effects if isinstance(item, dict)}
            for item in granted:
                effect_type = str(item.get("type", "")).lower()
                if effect_type and effect_type not in seen_types:
                    base_effects.append(dict(item))
                    seen_types.add(effect_type)
            card["effects"] = base_effects
        card["has_defender"] = _unit_has_effect(unit, catalogue, "defender")
        card["unit_instance_id"] = str(unit.get("unit_id") or f"opponent-{index}-{card['id']}")
        card["attack"] = _effective_unit_attack(unit, opponent_units or [], own_units or [], catalogue)
        card["hp"] = int(unit.get("hp", card["hp"]))
        card["transform_event_id"] = unit.get("transform_event_id")
        card["shield_active"] = bool(unit.get("shield", False))
        card["burn_remaining"] = max(0, int(unit.get("burn_remaining", 0) or 0))
        card["invulnerable_active"] = int(unit.get("invulnerable_until_turn", -1) or -1) >= opponent_turn_count
        card["rebirth_available"] = bool(unit.get("rebirth_available", _unit_has_effect(unit, catalogue, "rebirth")))
        card["rebirth_event_id"] = unit.get("rebirth_event_id")
        card["black_lantern_event_id"] = unit.get("black_lantern_event_id")
        mind_control_skip_turn = int(unit.get("mind_control_skip_turn", -1) if unit.get("mind_control_skip_turn") is not None else -1)
        card["mind_control_skip_active"] = mind_control_skip_turn == opponent_turn_count
    own_last_burn = p1_last_burn if is_first else p2_last_burn
    last_burn_payload = None
    if isinstance(own_last_burn, dict) and own_last_burn.get("card_id") is not None:
        burned_cards = serialize_played_cards([own_last_burn["card_id"]])
        if burned_cards:
            last_burn_payload = {**burned_cards[0], "event_id": own_last_burn.get("event_id")}
    last_fatigue_payload = None
    if isinstance(own_last_burn, dict) and own_last_burn.get("fatigue_damage") is not None:
        last_fatigue_payload = {
            "damage": int(own_last_burn.get("fatigue_damage") or 0),
            "event_id": own_last_burn.get("event_id"),
        }
    attack_payload = None
    if isinstance(last_attack, dict) and last_attack.get("attacker_card_id") is not None:
        attacker_cards = serialize_played_cards([last_attack["attacker_card_id"]])
        if attacker_cards:
            attack_payload = {
                **attacker_cards[0],
                "event_id": last_attack.get("event_id"),
                "attacker_id": str(last_attack.get("attacker_id") or ""),
                "target_type": str(last_attack.get("target_type") or ""),
                "target_card_id": last_attack.get("target_card_id"),
                "attacker_unit_id": last_attack.get("attacker_unit_id"),
                "target_unit_id": last_attack.get("target_unit_id"),
                "shield_break_unit_ids": last_attack.get("shield_break_unit_ids", []),
                "dodge_card_ids": last_attack.get("dodge_card_ids", []),
                "mercenary_card_ids": last_attack.get("mercenary_card_ids", []),
                "dodge_unit_ids": last_attack.get("dodge_unit_ids", []),
                "mercenary_unit_ids": last_attack.get("mercenary_unit_ids", []),
                "rebirth_unit_ids": last_attack.get("rebirth_unit_ids", []),
                "area_damage_unit_ids": last_attack.get("area_damage_unit_ids", []),
            }
    last_hero_ability_payload = None
    if isinstance(last_hero_ability, dict):
        last_hero_ability_payload = {
            "event_id": last_hero_ability.get("event_id"),
            "source_player_id": str(last_hero_ability.get("source_player_id") or ""),
            "target_type": str(last_hero_ability.get("target_type") or ""),
            "target_side": (
                "player" if str(last_hero_ability.get("target_player_id") or "") == str(user_id)
                else "opponent" if last_hero_ability.get("target_player_id")
                else ("opponent" if str(last_hero_ability.get("source_player_id") or "") == str(user_id) else "player")
            ),
            "target_unit_id": last_hero_ability.get("target_unit_id"),
            "ability_id": last_hero_ability.get("ability_id"),
            "effect": last_hero_ability.get("effect"),
            "affected_unit_ids": last_hero_ability.get("affected_unit_ids", []),
            "shield_broken": bool(last_hero_ability.get("shield_broken", False)),
            "dodged": bool(last_hero_ability.get("dodged", False)),
            "reborn": bool(last_hero_ability.get("reborn", False)),
        }
    hero_effect_payloads = []
    for event in (last_hero_effects or []):
        if not isinstance(event, dict):
            continue
        hero_effect_payloads.append({
            "event_id": event.get("event_id"),
            "effect": str(event.get("effect") or ""),
            "amount": max(0, int(event.get("amount", 0) or 0)),
            "target": "player" if str(event.get("target_player_id")) == str(user_id) else "opponent",
        })
    clockmaker_reveal_payload = None
    if game_started_at is not None and isinstance(clockmaker_reveal, dict):
        reveal_cards = []
        for item in clockmaker_reveal.get("items", []):
            if not isinstance(item, dict):
                continue
            try:
                reveal_card_id = int(item.get("card_id", 0) or 0)
            except (TypeError, ValueError):
                continue
            reveal_card = catalogue.get(reveal_card_id)
            if not reveal_card:
                continue
            reveal_owner_id = str(item.get("owner_id") or "")
            reveal_is_player = reveal_owner_id == str(user_id)
            reveal_owner_name = p1_name if reveal_owner_id == str(p1_id) else p2_name
            endpoint = _card_media_endpoint(reveal_card)
            reveal_cards.append({
                "id": reveal_card_id,
                "owner_side": "player" if reveal_is_player else "opponent",
                "owner_name": str(reveal_owner_name or "Игрок"),
                "title": reveal_card.get("title") or f"Карта #{reveal_card_id}",
                "rarity": reveal_card.get("rarity") or "common",
                "image_url": f"/api/cards/{reveal_card_id}/{endpoint}?init_data={auth_query}",
                "media_type": str(reveal_card.get("media_type") or "photo").lower(),
                "attack": int(reveal_card.get("attack", 0) or 0),
                "hp": int(reveal_card.get("hp", 0) or 0),
            })
        if reveal_cards:
            clockmaker_reveal_payload = {
                "event_id": clockmaker_reveal.get("event_id"),
                "cards": reveal_cards,
            }

    mind_control_payload = None
    if isinstance(last_mind_control, dict) and last_mind_control.get("event_id"):
        target_player_id = str(last_mind_control.get("target_player_id") or "")
        source_player_id = str(last_mind_control.get("source_player_id") or "")
        mind_control_payload = {
            "event_id": last_mind_control.get("event_id"),
            "target_side": "player" if target_player_id == str(user_id) else "opponent",
            "target_unit_id": str(last_mind_control.get("target_unit_id") or ""),
            "source_side": "player" if source_player_id == str(user_id) else "opponent",
        }

    soul_possession_payload = None
    if isinstance(last_soul_possession, dict) and last_soul_possession.get("event_id"):
        source_player_id = str(last_soul_possession.get("source_player_id") or "")
        target_player_id = str(last_soul_possession.get("target_player_id") or "")
        source_cards = serialize_played_cards([int(last_soul_possession.get("source_card_id") or 0)])
        if source_cards:
            soul_possession_payload = {
                "event_id": last_soul_possession.get("event_id"),
                "source_side": "player" if source_player_id == str(user_id) else "opponent",
                "target_side": "player" if target_player_id == str(user_id) else "opponent",
                "target_unit_id": str(last_soul_possession.get("target_unit_id") or ""),
                "source_card": source_cards[0],
            }

    giant_slayer_payload = None
    if isinstance(last_giant_slayer, dict) and last_giant_slayer.get("event_id"):
        source_player_id = str(last_giant_slayer.get("source_player_id") or "")
        target_player_id = str(last_giant_slayer.get("target_player_id") or "")
        source_cards = serialize_played_cards([int(last_giant_slayer.get("source_card_id") or 0)])
        victim_cards = serialize_played_cards([int(last_giant_slayer.get("victim_card_id") or 0)])
        if source_cards and victim_cards:
            giant_slayer_payload = {
                "event_id": last_giant_slayer.get("event_id"),
                "source_side": "player" if source_player_id == str(user_id) else "opponent",
                "target_side": "player" if target_player_id == str(user_id) else "opponent",
                "victim_unit_id": str(last_giant_slayer.get("victim_unit_id") or ""),
                "victim_reborn": bool(last_giant_slayer.get("victim_reborn", False)),
                "source_card": source_cards[0],
                "victim_card": victim_cards[0],
            }

    luck_payload = None
    if isinstance(last_luck, dict) and last_luck.get("event_id"):
        source_player_id = str(last_luck.get("source_player_id") or "")
        source_cards = serialize_played_cards([int(last_luck.get("source_card_id") or 0)])
        if source_cards:
            luck_payload = {
                "event_id": last_luck.get("event_id"),
                "source_side": "player" if source_player_id == str(user_id) else "opponent",
                "lucky": bool(last_luck.get("lucky", False)),
                "attack_before": int(last_luck.get("attack_before", 0) or 0),
                "hp_before": int(last_luck.get("hp_before", 1) or 1),
                "attack_after": int(last_luck.get("attack_after", 0) or 0),
                "hp_after": int(last_luck.get("hp_after", 1) or 1),
                "source_card": source_cards[0],
            }

    first_name = p1_name if first_player_id == p1_id else p2_name
    player_photo_url, player_photo_media_type = _hero_photo_details(conn, user_id, init_data, catalogue)
    opponent_photo_url, opponent_photo_media_type = _hero_photo_details(conn, opponent_id, init_data, catalogue)
    return {
        "lobby_id": lobby_id,
        "player": {"name": _display_player_name(profile), "photo_url": player_photo_url, "photo_media_type": player_photo_media_type, "health": int(p1_hero_health if is_first else p2_hero_health), "max_health": player_hero_health_max, "hero_ability": player_default_ability, "hero_abilities": player_hero_abilities},
        "opponent": {
            "name": opponent_name,
            "photo_url": opponent_photo_url,
            "photo_media_type": opponent_photo_media_type,
            "health": int(p2_hero_health if is_first else p1_hero_health),
            "max_health": opponent_hero_health_max,
            "hand_count": len(opponent_hand or []),
            "hero_ability": opponent_default_ability,
            "hero_abilities": opponent_hero_abilities,
        },
        "hand": hand, "played_cards": own_played, "opponent_played_cards": opponent_played,
        "last_burned_card": last_burn_payload,
        "last_fatigue_damage": last_fatigue_payload,
        "last_attack": attack_payload,
        "last_discharge": last_discharge if isinstance(last_discharge, dict) else None,
        "last_summon": last_summon if isinstance(last_summon, dict) else None,
        "last_resistance_summon": last_resistance_summon if isinstance(last_resistance_summon, dict) else None,
        "last_ally_shield": last_ally_shield if isinstance(last_ally_shield, dict) else None,
        "last_hero_effects": hero_effect_payloads,
        "last_hero_ability": last_hero_ability_payload,
        "clockmaker_reveal": clockmaker_reveal_payload,
        "last_mind_control": mind_control_payload,
        "last_soul_possession": soul_possession_payload,
        "last_giant_slayer": giant_slayer_payload,
        "last_luck": luck_payload,
        "deck_remaining": len(own_deck or []), "charges": own_charges,
        "max_charges": own_max, "is_my_turn": turn_player_id == user_id,
        "turn_player_name": p1_name if turn_player_id == p1_id else p2_name,
        "first_player_name": first_name, "is_first_player": first_player_id == user_id,
        "game_started": game_started_at is not None,
        "both_players_ready": bool(p1_ready and p2_ready),
        "turn_started_at": float(turn_started_at or 0),
        "turn_duration_seconds": active_turn_duration,
        "clockmaker_active": own_clockmaker_active,
        "turn_seconds_remaining": max(0, active_turn_duration - max(0, int(time.time() - float(turn_started_at or time.time())))) if game_started_at is not None else active_turn_duration,
    }


def _display_player_name(profile: dict[str, Any]) -> str:
    first = str(profile.get("first_name") or "").strip()
    last = str(profile.get("last_name") or "").strip()
    username = str(profile.get("username") or "").strip().lstrip("@")
    name = " ".join(part for part in (first, last) if part)
    return name or (f"@{username}" if username else "Игрок")


def _touch_presence(conn, user_id: str, display_name: str) -> int:
    now = time.time()
    conn.execute(
        "INSERT INTO miniapp_presence(user_id, display_name, last_seen) VALUES (%s, %s, %s) "
        "ON CONFLICT(user_id) DO UPDATE SET display_name=EXCLUDED.display_name, last_seen=EXCLUDED.last_seen",
        (user_id, display_name, now),
    )
    conn.execute("DELETE FROM miniapp_presence WHERE last_seen < %s", (now - 60,))
    # Remove abandoned queue entries when a player closes the Mini App.
    conn.execute(
        "DELETE FROM miniapp_match_queue q WHERE NOT EXISTS "
        "(SELECT 1 FROM miniapp_presence p WHERE p.user_id=q.user_id AND p.last_seen >= %s)",
        (now - 45,),
    )
    return conn.execute(
        "SELECT count(*) FROM miniapp_presence WHERE last_seen >= %s", (now - 45,)
    ).fetchone()[0]


def _try_match_player(conn, user_id: str) -> None:
    """Atomically pair this queued player with one other waiting player."""
    # A transaction-scoped advisory lock serializes pair creation across workers.
    conn.execute("SELECT pg_advisory_xact_lock(72419031)")
    current = conn.execute(
        "SELECT display_name, photo_url FROM miniapp_match_queue WHERE user_id = %s FOR UPDATE",
        (user_id,),
    ).fetchone()
    if not current:
        return
    candidate = conn.execute(
        "SELECT user_id, display_name, photo_url FROM miniapp_match_queue "
        "WHERE user_id <> %s ORDER BY queued_at, user_id FOR UPDATE SKIP LOCKED LIMIT 1",
        (user_id,),
    ).fetchone()
    if not candidate:
        return
    opponent_id, opponent_name, opponent_photo = candidate
    current_name, current_photo = current
    lobby_id = str(uuid.uuid4())
    now = time.time()
    conn.execute(
        "INSERT INTO miniapp_match_lobbies "
        "(lobby_id, player1_id, player1_name, player2_id, player2_name, player1_photo_url, player2_photo_url, status, created_at) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, 'active', %s)",
        (lobby_id, user_id, current_name, opponent_id, opponent_name, current_photo, opponent_photo, now),
    )
    conn.execute(
        "DELETE FROM miniapp_match_queue WHERE user_id IN (%s, %s)",
        (user_id, opponent_id),
    )
    _initialize_lobby_state(conn, lobby_id, user_id, opponent_id)


def _match_status(conn, user_id: str) -> dict[str, Any]:
    lobby = conn.execute(
        "SELECT lobby_id, player1_id, player1_name, player2_id, player2_name, player1_photo_url, player2_photo_url "
        "FROM miniapp_match_lobbies WHERE status='active' AND (player1_id=%s OR player2_id=%s) "
        "ORDER BY created_at DESC LIMIT 1",
        (user_id, user_id),
    ).fetchone()
    if lobby:
        lobby_id, p1_id, p1_name, p2_id, p2_name, p1_photo, p2_photo = lobby
        opponent_name = p2_name if user_id == p1_id else p1_name
        opponent_photo = p2_photo if user_id == p1_id else p1_photo
        return {"status": "matched", "lobby_id": lobby_id, "opponent_name": opponent_name, "opponent_photo_url": opponent_photo or ""}
    queued = conn.execute(
        "SELECT 1 FROM miniapp_match_queue WHERE user_id=%s", (user_id,)
    ).fetchone()
    if queued:
        return {"status": "searching"}
    finished = conn.execute(
        "SELECT winner_id FROM miniapp_match_lobbies WHERE status='finished' AND finished_at >= %s "
        "AND (player1_id=%s OR player2_id=%s) ORDER BY finished_at DESC LIMIT 1",
        (time.time() - 300, user_id, user_id),
    ).fetchone()
    return {"status": "finished", "winner_id": finished[0]} if finished else {"status": "idle"}


class MatchmakingRequest(BaseModel):
    init_data: str = Field(min_length=1, max_length=16_384)


class SpectatorWatchRequest(BaseModel):
    init_data: str = Field(min_length=1, max_length=16_384)
    lobby_id: str = Field(min_length=1, max_length=80)


class PlayCardRequest(BaseModel):
    init_data: str = Field(min_length=1, max_length=16_384)
    card_id: int = Field(ge=1)
    insert_index: int = Field(ge=0, le=5)
    target_unit_id: str | None = Field(default=None, min_length=1, max_length=80)
    target_enemy_unit_id: str | None = Field(default=None, min_length=1, max_length=80)
    mind_control_target_unit_id: str | None = Field(default=None, min_length=1, max_length=80)
    soul_possession_target_unit_id: str | None = Field(default=None, min_length=1, max_length=80)
    copy_target_unit_id: str | None = Field(default=None, min_length=1, max_length=80)
    copy_target_side: str | None = Field(default=None, pattern="^(ally|enemy)$")


class AttackRequest(BaseModel):
    init_data: str = Field(min_length=1, max_length=16_384)
    attacker_card_id: int = Field(ge=1)
    attacker_unit_id: str | None = Field(default=None, min_length=1, max_length=80)
    target_type: str = Field(pattern="^(card|hero)$")
    target_card_id: int | None = Field(default=None, ge=1)
    target_unit_id: str | None = Field(default=None, min_length=1, max_length=80)


class HeroAbilityRequest(BaseModel):
    init_data: str = Field(min_length=1, max_length=16_384)
    ability_id: str | None = Field(default=None, min_length=1, max_length=80)
    target_type: str = Field(default="none", pattern="^(card|hero|none)$")
    target_card_id: int | None = Field(default=None, ge=1)
    target_unit_id: str | None = Field(default=None, min_length=1, max_length=80)


class DeckSaveRequest(BaseModel):
    init_data: str = Field(min_length=1, max_length=16_384)
    card_ids: list[int] = Field(min_length=15, max_length=15)


def _owned_card_counts(profile: dict[str, Any]) -> dict[int, int]:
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
    return counts


def _saved_deck_ids(user_id: str) -> list[int]:
    try:
        from psycopg import connect
        with connect(get_database_conninfo()) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS miniapp_decks ("
                "user_id TEXT PRIMARY KEY, card_ids JSONB NOT NULL, updated_at DOUBLE PRECISION NOT NULL)"
            )
            row = conn.execute(
                "SELECT card_ids FROM miniapp_decks WHERE user_id=%s", (user_id,)
            ).fetchone()
        if not row:
            return []
        raw_ids = row[0] if isinstance(row[0], list) else []
        return [int(value) for value in raw_ids]
    except HTTPException:
        raise
    except Exception as exc:
        print(f"Saved deck read failed: {type(exc).__name__}: {exc}", flush=True)
        raise HTTPException(status_code=503, detail="Не удалось загрузить сохранённую колоду.") from exc


def _validate_deck(user_id: str, profile: dict[str, Any], card_ids: list[int]) -> list[str]:
    """Return names of cards no longer owned in sufficient quantities or not playable."""
    owned_counts = _owned_card_counts(profile)
    catalogue = {card["id"]: card for card in read_card_catalogue()}
    selected_counts: dict[int, int] = {}
    for card_id in card_ids:
        selected_counts[card_id] = selected_counts.get(card_id, 0) + 1

    missing: list[str] = []
    for card_id, selected_count in selected_counts.items():
        card = catalogue.get(card_id)
        if card is None:
            missing.append(f"Карточка #{card_id}")
            continue
        # Deck rule: exactly one copy of any card at most, regardless of owned quantity.
        if selected_count > 1 or selected_count > owned_counts.get(card_id, 0) or not card.get("stats_available") or card["rarity"].strip().lower() in {"highlight", "limited"}:
            missing.append(card["title"])
    return missing


@app.post("/api/deck/save")
def save_deck(payload: DeckSaveRequest) -> dict[str, Any]:
    user_id, profile = verify_miniapp_user(payload.init_data)
    if len(payload.card_ids) != 15:
        raise HTTPException(status_code=400, detail="В колоде должно быть ровно 15 карт.")
    missing = _validate_deck(user_id, profile, payload.card_ids)
    if missing:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Невозможно собрать колоду, отсутствуют карты: " + ", ".join(missing),
                "missing_cards": missing,
            },
        )
    try:
        from psycopg import connect
        import json
        with connect(get_database_conninfo()) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS miniapp_decks ("
                "user_id TEXT PRIMARY KEY, card_ids JSONB NOT NULL, updated_at DOUBLE PRECISION NOT NULL)"
            )
            conn.execute(
                "INSERT INTO miniapp_decks(user_id, card_ids, updated_at) VALUES (%s, %s::jsonb, %s) "
                "ON CONFLICT(user_id) DO UPDATE SET card_ids=EXCLUDED.card_ids, updated_at=EXCLUDED.updated_at",
                (user_id, json.dumps(payload.card_ids), time.time()),
            )
        return {"ok": True, "card_ids": payload.card_ids, "message": "Колода сохранена."}
    except HTTPException:
        raise
    except Exception as exc:
        print(f"Deck save failed: {type(exc).__name__}: {exc}", flush=True)
        raise HTTPException(status_code=503, detail="Не удалось сохранить колоду.") from exc


@app.post("/api/presence")
def update_presence(payload: MatchmakingRequest) -> dict[str, Any]:
    user_id, profile = verify_miniapp_user(payload.init_data)
    try:
        from psycopg import connect
        with connect(get_database_conninfo()) as conn:
            _ensure_matchmaking_schema(conn)
            online = _touch_presence(conn, user_id, _display_player_name(profile))
        return {"ok": True, "online_count": online}
    except HTTPException:
        raise
    except Exception as exc:
        print(f"Presence update failed: {type(exc).__name__}: {exc}", flush=True)
        raise HTTPException(status_code=503, detail="Не удалось обновить список онлайн-игроков.") from exc


@app.post("/api/matchmaking/search")
def start_matchmaking(payload: MatchmakingRequest) -> dict[str, Any]:
    user_id, profile = verify_miniapp_user(payload.init_data)
    name = _display_player_name(profile)
    saved_deck = _saved_deck_ids(user_id)
    if len(saved_deck) != 15:
        raise HTTPException(status_code=409, detail="Сначала соберите и сохраните колоду из 15 карт в разделе «Коллекция».")
    missing = _validate_deck(user_id, profile, saved_deck)
    if missing:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Невозможно собрать колоду, отсутствуют карты: " + ", ".join(missing),
                "missing_cards": missing,
            },
        )
    try:
        from psycopg import connect
        with connect(get_database_conninfo()) as conn:
            _ensure_matchmaking_schema(conn)
            _touch_presence(conn, user_id, name)
            # A user already in an active lobby cannot create a second search.
            existing = _match_status(conn, user_id)
            if existing["status"] == "matched":
                existing["battle"] = _battle_payload(conn, user_id, payload.init_data, profile)
                return existing
            conn.execute(
                "INSERT INTO miniapp_match_queue(user_id, display_name, photo_url, queued_at) VALUES (%s, %s, %s, %s) "
                "ON CONFLICT(user_id) DO UPDATE SET display_name=EXCLUDED.display_name, photo_url=EXCLUDED.photo_url",
                (user_id, name, _telegram_photo_url(payload.init_data, profile), time.time()),
            )
            _try_match_player(conn, user_id)
            result = _match_status(conn, user_id)
            if result.get("status") == "matched":
                result["battle"] = _battle_payload(conn, user_id, payload.init_data, profile)
            return result
    except HTTPException:
        raise
    except Exception as exc:
        print(f"Matchmaking start failed: {type(exc).__name__}: {exc}", flush=True)
        raise HTTPException(status_code=503, detail="Не удалось начать поиск игры.") from exc


@app.post("/api/matchmaking/status")
def matchmaking_status(payload: MatchmakingRequest) -> dict[str, Any]:
    user_id, profile = verify_miniapp_user(payload.init_data)
    try:
        from psycopg import connect
        with connect(get_database_conninfo()) as conn:
            _ensure_matchmaking_schema(conn)
            _touch_presence(conn, user_id, _display_player_name(profile))
            _try_match_player(conn, user_id)
            result = _match_status(conn, user_id)
            if result.get("status") == "matched":
                result["battle"] = _battle_payload(conn, user_id, payload.init_data, profile)
            return result
    except HTTPException:
        raise
    except Exception as exc:
        print(f"Matchmaking status failed: {type(exc).__name__}: {exc}", flush=True)
        raise HTTPException(status_code=503, detail="Не удалось проверить поиск игры.") from exc


@app.post("/api/matchmaking/ready")
def matchmaking_ready(payload: MatchmakingRequest) -> dict[str, Any]:
    """Mark this client as loaded; start the match only after both clients are ready."""
    user_id, profile = verify_miniapp_user(payload.init_data)
    try:
        from psycopg import connect
        with connect(get_database_conninfo()) as conn:
            _ensure_matchmaking_schema(conn)
            lobby = conn.execute(
                "SELECT lobby_id, player1_id, player2_id, game_started_at, clockmaker_reveal FROM miniapp_match_lobbies "
                "WHERE status='active' AND (player1_id=%s OR player2_id=%s) "
                "ORDER BY created_at DESC LIMIT 1 FOR UPDATE", (user_id, user_id)
            ).fetchone()
            if not lobby:
                raise HTTPException(status_code=409, detail="Активный матч не найден.")
            lobby_id, p1, p2, started_at, clockmaker_reveal = lobby
            if started_at is None:
                ready_column = "player1_ready" if user_id == p1 else "player2_ready"
                conn.execute(f"UPDATE miniapp_match_lobbies SET {ready_column}=TRUE WHERE lobby_id=%s", (lobby_id,))
                ready_state = conn.execute(
                    "SELECT player1_ready, player2_ready FROM miniapp_match_lobbies WHERE lobby_id=%s", (lobby_id,)
                ).fetchone()
                if ready_state and ready_state[0] and ready_state[1]:
                    now = time.time()
                    reveal_items = clockmaker_reveal.get("items", []) if isinstance(clockmaker_reveal, dict) else []
                    # Give both players enough time to see the shared reveal without losing turn time.
                    turn_clock_starts_at = now + (5.0 if reveal_items else 0.0)
                    conn.execute(
                        "UPDATE miniapp_match_lobbies SET game_started_at=%s, turn_started_at=%s WHERE lobby_id=%s AND game_started_at IS NULL",
                        (now, turn_clock_starts_at, lobby_id),
                    )
            return {"ok": True, "battle": _battle_payload(conn, user_id, payload.init_data, profile)}
    except HTTPException:
        raise
    except Exception as exc:
        print(f"Matchmaking ready failed: {type(exc).__name__}: {exc}", flush=True)
        raise HTTPException(status_code=503, detail="Не удалось подтвердить готовность к матчу.") from exc


@app.post("/api/matchmaking/play-card")
def play_battle_card(payload: PlayCardRequest) -> dict[str, Any]:
    user_id, profile = verify_miniapp_user(payload.init_data)
    try:
        from psycopg import connect
        with connect(get_database_conninfo()) as conn:
            _ensure_matchmaking_schema(conn)
            lobby = conn.execute(
                "SELECT lobby_id, player1_id, player2_id, turn_player_id, player1_hand, player2_hand, player1_deck, player2_deck, "
                "player1_played, player2_played, player1_charges, player2_charges, game_started_at, turn_started_at, player1_units, player2_units, player1_turns, player2_turns, player1_last_burn, player2_last_burn, player1_hero_health, player2_hero_health, player1_fatigue, player2_fatigue "
                "FROM miniapp_match_lobbies WHERE status='active' AND (player1_id=%s OR player2_id=%s) "
                "ORDER BY created_at DESC LIMIT 1 FOR UPDATE", (user_id, user_id)
            ).fetchone()
            if not lobby:
                raise HTTPException(status_code=409, detail="Активный матч не найден.")
            (lobby_id, p1, p2, turn_player, h1, h2, deck1, deck2, played1, played2, charges1, charges2, game_started_at, turn_started_at, units1, units2, turns1, turns2, burn1, burn2, hp1, hp2, fatigue1, fatigue2) = lobby
            if game_started_at is None:
                raise HTTPException(status_code=409, detail="Матч ещё не начался.")
            if turn_player != user_id:
                raise HTTPException(status_code=409, detail="Разыгрывать карты можно только в свой ход.")
            turn_duration = _turn_duration_seconds(conn, lobby_id, user_id)
            if turn_started_at and time.time() - float(turn_started_at) >= turn_duration:
                raise HTTPException(status_code=409, detail="Время вашего хода закончилось.")
            is_p1 = user_id == p1
            hand = list((h1 if is_p1 else h2) or [])
            enemy_hand = list((h2 if is_p1 else h1) or [])
            deck = list((deck1 if is_p1 else deck2) or [])
            played = list((played1 if is_p1 else played2) or [])
            last_burn = burn1 if is_p1 else burn2
            charges = int(charges1 if is_p1 else charges2)
            if payload.card_id not in [int(card_id) for card_id in hand]:
                raise HTTPException(status_code=409, detail="Этой карты нет в вашей руке.")
            catalogue = {item["id"]: item for item in read_card_catalogue()}
            own_black_lanterns = _player_has_hero_effect(conn, user_id, catalogue, "hero_black_lanterns")
            card = catalogue.get(payload.card_id)
            if not card:
                raise HTTPException(status_code=409, detail="Карта больше недоступна.")
            cost = max(0, int(card.get("value") or 0))
            if charges < cost:
                raise HTTPException(status_code=409, detail="Недостаточно зарядов для розыгрыша карты.")

            ally_shield_effect = _card_effect(card, "grant_ally_shield")
            burn_effect = _card_effect(card, "on_play_burn")
            mind_control_effect = _card_effect(card, "on_play_mind_control")
            soul_possession_effect = _card_effect(card, "on_play_soul_possession")
            giant_slayer_effect = _card_effect(card, "on_play_giant_slayer")
            luck_effect = _card_effect(card, "on_play_luck")
            invulnerability_effect = _card_effect(card, "on_play_invulnerability")
            copy_effect = _card_effect(card, "on_play_copy")
            summon_effect = _card_effect(card, "summon")
            steal_effect = _card_effect(card, "on_play_steal")
            damage_hero_effect = _card_effect(card, "on_play_damage_hero")
            heal_hero_effect = _card_effect(card, "on_play_heal_hero")
            summoned_card = None
            summoned_card_id = None
            if summon_effect:
                try:
                    summoned_card_id = int(summon_effect.get("card_id") or card.get("summon_card_id") or 0)
                except (TypeError, ValueError):
                    summoned_card_id = 0
                summoned_card = catalogue.get(summoned_card_id)
                if not summoned_card or not summoned_card.get("stats_available"):
                    raise HTTPException(status_code=409, detail="Для способности «Призыв» не настроена существующая карта с характеристиками. Укажите её через /edit_card [ID] summon_card_id [ID карты].")

            required_slots = (1 if summoned_card else 0) if soul_possession_effect else (2 if summoned_card else 1)
            if len(played) + required_slots > 5:
                message = "Для розыгрыша карты с призывом нужно два свободных места на поле." if summoned_card and not soul_possession_effect else "На вашей стороне уже находятся 5 карт."
                raise HTTPException(status_code=409, detail=message)

            units = list((units1 if is_p1 else units2) or [])
            enemy_units = list((units2 if is_p1 else units1) or [])
            burn_target_unit = None
            mind_control_target_unit = None
            mind_control_event = None
            soul_possession_target_unit = None
            soul_possession_event = None
            giant_slayer_event = None
            luck_event = None
            if ally_shield_effect:
                if not payload.target_unit_id:
                    raise HTTPException(status_code=409, detail="Выберите союзную карту, которой нужно дать щит.")
                if payload.target_unit_id != "self" and not any(str(unit.get("unit_id")) == payload.target_unit_id for unit in units):
                    raise HTTPException(status_code=409, detail="Выбранная союзная карта больше не находится на поле.")
            elif payload.target_unit_id:
                raise HTTPException(status_code=400, detail="Для этой карты выбор союзной цели не требуется.")

            if burn_effect:
                if enemy_units and not payload.target_enemy_unit_id:
                    raise HTTPException(status_code=409, detail="Выберите карту противника, на которую нужно наложить Ожог.")
                if payload.target_enemy_unit_id:
                    burn_target_unit = next(
                        (unit for unit in enemy_units if str(unit.get("unit_id")) == payload.target_enemy_unit_id),
                        None,
                    )
                    if not burn_target_unit:
                        raise HTTPException(status_code=409, detail="Выбранная карта противника больше не находится на поле.")
            elif payload.target_enemy_unit_id:
                raise HTTPException(status_code=400, detail="Эта карта не может накладывать Ожог.")

            if mind_control_effect:
                if enemy_units and not payload.mind_control_target_unit_id:
                    raise HTTPException(status_code=409, detail="Выберите карту противника, которая пропустит следующий ход.")
                if payload.mind_control_target_unit_id:
                    mind_control_target_unit = next(
                        (unit for unit in enemy_units if str(unit.get("unit_id")) == payload.mind_control_target_unit_id),
                        None,
                    )
                    if not mind_control_target_unit:
                        raise HTTPException(status_code=409, detail="Выбранная карта противника больше не находится на поле.")
            elif payload.mind_control_target_unit_id:
                raise HTTPException(status_code=400, detail="Эта карта не обладает способностью «Контроль разума».")

            if soul_possession_effect:
                if not payload.soul_possession_target_unit_id:
                    raise HTTPException(status_code=409, detail="Выберите союзную карту, в которую вселится душа.")
                soul_possession_target_unit = next(
                    (unit for unit in units if str(unit.get("unit_id")) == payload.soul_possession_target_unit_id),
                    None,
                )
                if not soul_possession_target_unit:
                    raise HTTPException(status_code=409, detail="Выбранная союзная карта больше не находится на поле.")
            elif payload.soul_possession_target_unit_id:
                raise HTTPException(status_code=400, detail="Эта карта не обладает способностью «Вселение души».")

            copy_target_unit = None
            if copy_effect:
                if not payload.copy_target_unit_id or not payload.copy_target_side:
                    raise HTTPException(status_code=409, detail="Выберите карту на поле боя, копией которой станет эта карта.")
                copy_target_pool = units if payload.copy_target_side == "ally" else enemy_units
                copy_target_unit = next(
                    (unit for unit in copy_target_pool if str(unit.get("unit_id")) == payload.copy_target_unit_id),
                    None,
                )
                if not copy_target_unit:
                    raise HTTPException(status_code=409, detail="Выбранная для копирования карта больше не находится на поле.")
                copy_target_card_id = int(copy_target_unit.get("card_id", 0) or 0)
                if copy_target_card_id not in catalogue:
                    raise HTTPException(status_code=409, detail="Не удалось определить карту для копирования.")
            elif payload.copy_target_unit_id or payload.copy_target_side:
                raise HTTPException(status_code=400, detail="Эта карта не может копировать другую карту.")

            insert_index = min(payload.insert_index, len(played))
            hand.remove(payload.card_id)
            if not soul_possession_effect:
                played.insert(insert_index, payload.card_id)
            current_turn = int(turns1 if is_p1 else turns2)
            source_unit_id = uuid.uuid4().hex
            source_unit = {
                "card_id": payload.card_id,
                "unit_id": source_unit_id,
                "hp": max(1, int(card.get("hp") or 1)),
                "max_hp": max(1, int(card.get("hp") or 1)),
                "attack": max(0, int(card.get("attack") or 0)),
                "summoned_turn": current_turn,
                "attacked_turn": -1,
                "attack_count": 0,
                "shield": _card_has_effect(card, "shield"),
                "rebirth_available": _card_has_effect(card, "rebirth"),
            }
            if invulnerability_effect:
                # Current turn N and the next own turn N+1 are protected.
                # end_battle_turn removes this marker after turn N+1 finishes.
                source_unit["invulnerable_until_turn"] = current_turn + 1
            if copy_target_unit is not None:
                copied_card_id = int(copy_target_unit.get("card_id", 0) or 0)
                copied_card = catalogue[copied_card_id]
                source_unit["card_id"] = copied_card_id
                source_unit["attack"] = max(0, int(copy_target_unit.get("attack", copied_card.get("attack", 0)) or 0))
                copied_health_aura = max(0, int(copy_target_unit.get("inspiration_health_bonus_applied", 0) or 0))
                source_unit["hp"] = max(1, int(copy_target_unit.get("hp", copied_card.get("hp", 1)) or 1) - copied_health_aura)
                source_unit["max_hp"] = max(1, int(copy_target_unit.get("max_hp", copied_card.get("hp", source_unit["hp"])) or source_unit["hp"]) - copied_health_aura)
                source_unit["inspiration_health_bonus_applied"] = 0
                # Copy the visible unit's active shield state; other temporary statuses
                # remain attached to their original battlefield instance.
                source_unit["shield"] = bool(copy_target_unit.get("shield") or _card_has_effect(copied_card, "shield"))
                source_unit["rebirth_available"] = bool(copy_target_unit.get("rebirth_available", _card_has_effect(copied_card, "rebirth")))

            # Luck is resolved server-side exactly once. Its result modifies the final
            # played unit stats (including a copied unit) before it reaches the board
            # or is consumed by Soul Possession.
            if luck_effect:
                attack_before = max(0, int(source_unit.get("attack", 0) or 0))
                hp_before = max(1, int(source_unit.get("hp", 1) or 1))
                max_hp_before = max(1, int(source_unit.get("max_hp", hp_before) or hp_before))
                lucky_result = random.random() < 0.5
                if lucky_result:
                    source_unit["attack"] = attack_before * 2
                    source_unit["hp"] = hp_before * 2
                    source_unit["max_hp"] = max_hp_before * 2
                else:
                    source_unit["attack"] = (attack_before + 1) // 2
                    source_unit["hp"] = max(1, (hp_before + 1) // 2)
                    source_unit["max_hp"] = max(1, (max_hp_before + 1) // 2)
                luck_event = {
                    "event_id": time.time_ns(),
                    "source_player_id": str(user_id),
                    "source_card_id": int(payload.card_id),
                    "source_unit_id": str(source_unit_id),
                    "lucky": bool(lucky_result),
                    "attack_before": attack_before,
                    "hp_before": hp_before,
                    "attack_after": int(source_unit["attack"]),
                    "hp_after": int(source_unit["hp"]),
                }

            if not soul_possession_effect:
                units.insert(insert_index, source_unit)
                played[insert_index] = int(source_unit["card_id"])
            else:
                # Soul Possession is a consumable on-play card: transfer its stats and
                # permanent battlefield abilities to the selected ally, then discard it.
                target_unit = soul_possession_target_unit
                source_attack = max(0, int(source_unit.get("attack", card.get("attack", 0)) or 0))
                source_health = max(1, int(source_unit.get("max_hp", card.get("hp", 1)) or 1))
                target_unit["attack"] = max(0, int(target_unit.get("attack", 0) or 0)) + source_attack
                target_unit["hp"] = max(0, int(target_unit.get("hp", 0) or 0)) + source_health
                target_unit["max_hp"] = max(1, int(target_unit.get("max_hp", 1) or 1)) + source_health
                granted_effects = list(target_unit.get("granted_effects") or [])
                granted_types = {str(item.get("type", "")).lower() for item in granted_effects if isinstance(item, dict)}
                target_card = catalogue.get(int(target_unit.get("card_id", 0) or 0))
                if target_card and isinstance(target_card.get("effects"), list):
                    granted_types.update(
                        str(item.get("type", "")).lower()
                        for item in target_card.get("effects", [])
                        if isinstance(item, dict) and item.get("enabled", True) is not False
                    )
                transferred_types = []
                for raw_effect in (card.get("effects") or []):
                    if not isinstance(raw_effect, dict) or raw_effect.get("enabled", True) is False:
                        continue
                    effect_type = str(raw_effect.get("type", "")).strip().lower()
                    trigger = str(raw_effect.get("trigger", "")).strip().lower()
                    # Transfer ongoing abilities only. On-play and match-start effects
                    # have already resolved (or are not meaningful after match start).
                    if (not effect_type or effect_type in granted_types or effect_type.startswith("on_play_")
                            or effect_type in {"summon", "discharge", "clockmaker", "grant_ally_shield", "on_play_soul_possession", "on_play_giant_slayer"}
                            or trigger in {"on_play", "match_start"}):
                        continue
                    copied_effect = dict(raw_effect)
                    if effect_type == "inspiration":
                        stat = str(card.get("inspiration_stat", copied_effect.get("stat", "attack")) or "attack")
                        amount = card.get("inspiration_amount", copied_effect.get("amount", 1))
                        copied_effect["stat"] = stat
                        copied_effect["amount"] = amount
                    granted_effects.append(copied_effect)
                    granted_types.add(effect_type)
                    transferred_types.append(effect_type)
                target_unit["granted_effects"] = granted_effects
                if "shield" in transferred_types:
                    target_unit["shield"] = True
                if "rebirth" in transferred_types:
                    target_unit["rebirth_available"] = True
                soul_possession_event = {
                    "event_id": time.time_ns(),
                    "source_player_id": str(user_id),
                    "target_player_id": str(user_id),
                    "source_card_id": int(source_unit.get("card_id", payload.card_id)),
                    "target_unit_id": str(target_unit.get("unit_id") or ""),
                    "transferred_effects": transferred_types,
                }

            ally_shield_event = None
            if ally_shield_effect:
                target_unit = source_unit if payload.target_unit_id == "self" else next(
                    unit for unit in units if str(unit.get("unit_id")) == payload.target_unit_id
                )
                target_unit["shield"] = True
                ally_shield_event = {
                    "event_id": time.time_ns(),
                    "owner_id": user_id,
                    "target_unit_id": str(target_unit.get("unit_id")),
                }

            if giant_slayer_effect and enemy_units:
                enemy_player_id = str(p2 if is_p1 else p1)
                enemy_black_lanterns = _player_has_hero_effect(conn, enemy_player_id, catalogue, "hero_black_lanterns")
                strongest_attack = max(_effective_unit_attack(unit, enemy_units, units, catalogue) for unit in enemy_units)
                strongest_candidates = [
                    unit for unit in enemy_units
                    if _effective_unit_attack(unit, enemy_units, units, catalogue) == strongest_attack
                ]
                giant_victim = random.choice(strongest_candidates)
                victim_card_id = int(giant_victim.get("card_id", 0) or 0)
                victim_unit_id = str(giant_victim.get("unit_id") or "")
                giant_victim["hp"] = 0
                revival = _try_resolve_unit_rebirth(giant_victim, catalogue, enemy_black_lanterns)
                victim_reborn = bool(revival)
                if not victim_reborn:
                    enemy_units = [unit for unit in enemy_units if unit is not giant_victim]
                giant_slayer_event = {
                    "event_id": time.time_ns(),
                    "source_player_id": str(user_id),
                    "target_player_id": enemy_player_id,
                    "source_card_id": int(source_unit.get("card_id", payload.card_id)),
                    "victim_card_id": victim_card_id,
                    "victim_unit_id": victim_unit_id,
                    "victim_reborn": victim_reborn,
                    "victim_attack": strongest_attack,
                }

            if burn_effect and burn_target_unit is not None:
                try:
                    burn_duration = max(1, min(10, int(burn_effect.get("duration", 2) or 2)))
                    burn_damage = max(1, int(burn_effect.get("damage", 1) or 1))
                except (TypeError, ValueError):
                    burn_duration, burn_damage = 2, 1
                burn_target_unit["burn_remaining"] = burn_duration
                burn_target_unit["burn_damage"] = burn_damage
                burn_target_unit["burn_source_unit_id"] = source_unit_id

            if mind_control_effect and mind_control_target_unit is not None:
                enemy_turn_count = int(turns2 if is_p1 else turns1)
                mind_control_target_unit["mind_control_skip_turn"] = enemy_turn_count + 1
                mind_control_event = {
                    "event_id": time.time_ns(),
                    "source_player_id": str(user_id),
                    "target_player_id": str(p2 if is_p1 else p1),
                    "target_unit_id": str(mind_control_target_unit.get("unit_id") or ""),
                }

            summon_event = None
            if summoned_card is not None and summoned_card_id is not None:
                summoned_unit_id = uuid.uuid4().hex
                summoned_unit = {
                    "card_id": summoned_card_id,
                    "unit_id": summoned_unit_id,
                    "hp": max(1, int(summoned_card.get("hp") or 1)),
                    "max_hp": max(1, int(summoned_card.get("hp") or 1)),
                    "attack": max(0, int(summoned_card.get("attack") or 0)),
                    "summoned_turn": current_turn,
                    "attacked_turn": -1,
                    "attack_count": 0,
                    "shield": _card_has_effect(summoned_card, "shield"),
                    "rebirth_available": _card_has_effect(summoned_card, "rebirth"),
                }
                summon_index = insert_index + (0 if soul_possession_effect else 1)
                played.insert(summon_index, summoned_card_id)
                units.insert(summon_index, summoned_unit)
                summon_event = {
                    "event_id": time.time_ns(),
                    "owner_id": user_id,
                    "source_unit_id": source_unit_id,
                    "summoned_unit_id": summoned_unit_id,
                    "card_id": summoned_card_id,
                }

            units = _sync_inspiration_health_auras(units, catalogue, own_black_lanterns)
            played = [int(unit.get("card_id", 0)) for unit in units if int(unit.get("card_id", 0) or 0) > 0]

            new_charges = charges - cost

            # Steal one random card from the opponent. A card was just removed
            # from our own hand, so a normal full hand has a free slot for it.
            if steal_effect and enemy_hand:
                stolen_index = random.randrange(len(enemy_hand))
                stolen_card_id = int(enemy_hand.pop(stolen_index))
                if len(hand) < 5:
                    hand.append(stolen_card_id)

            # Discharge delays the opponent's next charge-cap increase by one.
            discharge_event = None
            if _card_has_effect(card, "discharge"):
                discharge_event = {"event_id": time.time_ns(), "target": "opponent"}
                if is_p1:
                    conn.execute("UPDATE miniapp_match_lobbies SET player2_next_charge_penalty=player2_next_charge_penalty+1 WHERE lobby_id=%s", (lobby_id,))
                else:
                    conn.execute("UPDATE miniapp_match_lobbies SET player1_next_charge_penalty=player1_next_charge_penalty+1 WHERE lobby_id=%s", (lobby_id,))

            # The played card grants its owner +1 current charge on their next turn.
            # Current charges may temporarily exceed the maximum (for example 6/5).
            if _card_has_effect(card, "on_play_extra_charge"):
                bonus_column = "player1_next_charge_bonus" if is_p1 else "player2_next_charge_bonus"
                conn.execute(
                    f"UPDATE miniapp_match_lobbies SET {bonus_column}={bonus_column}+1 WHERE lobby_id=%s",
                    (lobby_id,),
                )

            # On-play effects resolve exactly once as part of this atomic play action.
            # The played card has already been removed from hand, so the endpoint cannot trigger it again.
            # Fatigue: each failed draw from an empty deck deals 1, 2, 3... damage.
            hero_effect_events = []
            if damage_hero_effect:
                target_player_id = p2 if is_p1 else p1
                if is_p1:
                    hp2 = max(0, int(hp2) - max(1, int(damage_hero_effect.get("damage", 1) or 1)))
                else:
                    hp1 = max(0, int(hp1) - max(1, int(damage_hero_effect.get("damage", 1) or 1)))
                hero_effect_events.append({
                    "event_id": time.time_ns(), "target_player_id": str(target_player_id),
                    "effect": "damage", "amount": max(1, int(damage_hero_effect.get("damage", 1) or 1)),
                })
            if heal_hero_effect:
                target_player_id = p1 if is_p1 else p2
                if is_p1:
                    old_hp = int(hp1)
                    hp1 = min(20, old_hp + max(1, int(heal_hero_effect.get("amount", 1) or 1)))
                    actual_heal = hp1 - old_hp
                else:
                    old_hp = int(hp2)
                    hp2 = min(20, old_hp + max(1, int(heal_hero_effect.get("amount", 1) or 1)))
                    actual_heal = hp2 - old_hp
                if actual_heal > 0:
                    hero_effect_events.append({
                        "event_id": time.time_ns(), "target_player_id": str(target_player_id),
                        "effect": "heal", "amount": actual_heal,
                    })

            if _card_has_effect(card, "on_play_draw"):
                if deck:
                    drawn_card_id = int(deck.pop(0))
                    if len(hand) < 5:
                        hand.append(drawn_card_id)
                        last_burn = None
                    else:
                        last_burn = {"card_id": drawn_card_id, "event_id": time.time_ns()}
                else:
                    if is_p1:
                        fatigue1 += 1
                        hp1 -= fatigue1
                        last_burn = {"fatigue_damage": fatigue1, "event_id": time.time_ns()}
                    else:
                        fatigue2 += 1
                        hp2 -= fatigue2
                        last_burn = {"fatigue_damage": fatigue2, "event_id": time.time_ns()}

            resistance_player1, resistance_player2 = (units, enemy_units) if is_p1 else (enemy_units, units)
            resistance_player1, resistance_player2 = _resolve_hero_resistance_summons(
                conn, lobby_id, p1, p2, list(units1 or []), list(units2 or []),
                resistance_player1, resistance_player2, catalogue,
            )
            resistance_player1 = _sync_inspiration_health_auras(resistance_player1, catalogue, _player_has_hero_effect(conn, p1, catalogue, "hero_black_lanterns"))
            resistance_player2 = _sync_inspiration_health_auras(resistance_player2, catalogue, _player_has_hero_effect(conn, p2, catalogue, "hero_black_lanterns"))
            units, enemy_units = (resistance_player1, resistance_player2) if is_p1 else (resistance_player2, resistance_player1)
            played = [int(unit.get("card_id", 0)) for unit in (units or []) if int(unit.get("card_id", 0) or 0) > 0]
            enemy_played = [int(unit.get("card_id", 0)) for unit in (enemy_units or []) if int(unit.get("card_id", 0) or 0) > 0]
            winner_id = p2 if int(hp1) <= 0 else p1 if int(hp2) <= 0 else None
            if is_p1:
                conn.execute(
                    "UPDATE miniapp_match_lobbies SET player1_hand=%s::jsonb, player2_hand=%s::jsonb, player1_deck=%s::jsonb, player1_played=%s::jsonb, player2_played=%s::jsonb, player1_units=%s::jsonb, player2_units=%s::jsonb, player1_charges=%s, player1_last_burn=%s::jsonb, player1_hero_health=%s, player2_hero_health=%s, player1_fatigue=%s, last_discharge=COALESCE(%s::jsonb, last_discharge), last_summon=COALESCE(%s::jsonb, last_summon), last_ally_shield=COALESCE(%s::jsonb, last_ally_shield), last_mind_control=COALESCE(%s::jsonb, last_mind_control), last_soul_possession=COALESCE(%s::jsonb, last_soul_possession), last_giant_slayer=COALESCE(%s::jsonb, last_giant_slayer), last_luck=COALESCE(%s::jsonb, last_luck), last_hero_effects=%s::jsonb, winner_id=%s, status=CASE WHEN %s::text IS NULL THEN status ELSE 'finished' END, finished_at=CASE WHEN %s::text IS NULL THEN finished_at ELSE %s END WHERE lobby_id=%s",
                    (json.dumps(hand), json.dumps(enemy_hand), json.dumps(deck), json.dumps(played), json.dumps(enemy_played), json.dumps(units), json.dumps(enemy_units), new_charges, json.dumps(last_burn) if last_burn is not None else None, hp1, hp2, fatigue1, json.dumps(discharge_event) if discharge_event else None, json.dumps(summon_event) if summon_event else None, json.dumps(ally_shield_event) if ally_shield_event else None, json.dumps(mind_control_event) if mind_control_event else None, json.dumps(soul_possession_event) if soul_possession_event else None, json.dumps(giant_slayer_event) if giant_slayer_event else None, json.dumps(luck_event) if luck_event else None, json.dumps(hero_effect_events), winner_id, winner_id, winner_id, time.time(), lobby_id),
                )
            else:
                conn.execute(
                    "UPDATE miniapp_match_lobbies SET player2_hand=%s::jsonb, player1_hand=%s::jsonb, player2_deck=%s::jsonb, player2_played=%s::jsonb, player1_played=%s::jsonb, player2_units=%s::jsonb, player1_units=%s::jsonb, player2_charges=%s, player2_last_burn=%s::jsonb, player2_hero_health=%s, player1_hero_health=%s, player2_fatigue=%s, last_discharge=COALESCE(%s::jsonb, last_discharge), last_summon=COALESCE(%s::jsonb, last_summon), last_ally_shield=COALESCE(%s::jsonb, last_ally_shield), last_mind_control=COALESCE(%s::jsonb, last_mind_control), last_soul_possession=COALESCE(%s::jsonb, last_soul_possession), last_giant_slayer=COALESCE(%s::jsonb, last_giant_slayer), last_luck=COALESCE(%s::jsonb, last_luck), last_hero_effects=%s::jsonb, winner_id=%s, status=CASE WHEN %s::text IS NULL THEN status ELSE 'finished' END, finished_at=CASE WHEN %s::text IS NULL THEN finished_at ELSE %s END WHERE lobby_id=%s",
                    (json.dumps(hand), json.dumps(enemy_hand), json.dumps(deck), json.dumps(played), json.dumps(enemy_played), json.dumps(units), json.dumps(enemy_units), new_charges, json.dumps(last_burn) if last_burn is not None else None, hp2, hp1, fatigue2, json.dumps(discharge_event) if discharge_event else None, json.dumps(summon_event) if summon_event else None, json.dumps(ally_shield_event) if ally_shield_event else None, json.dumps(mind_control_event) if mind_control_event else None, json.dumps(soul_possession_event) if soul_possession_event else None, json.dumps(giant_slayer_event) if giant_slayer_event else None, json.dumps(luck_event) if luck_event else None, json.dumps(hero_effect_events), winner_id, winner_id, winner_id, time.time(), lobby_id),
                )
            return {"ok": True, "winner_id": winner_id, "battle": _battle_payload(conn, user_id, payload.init_data, profile) if winner_id is None else None}
    except HTTPException:
        raise
    except Exception as exc:
        print(f"Battle play card failed: {type(exc).__name__}: {exc}", flush=True)
        raise HTTPException(status_code=503, detail="Не удалось разыграть карту.") from exc


@app.post("/api/matchmaking/attack")
def attack_battle_card(payload: AttackRequest) -> dict[str, Any]:
    user_id, profile = verify_miniapp_user(payload.init_data)
    try:
        from psycopg import connect
        with connect(get_database_conninfo()) as conn:
            _ensure_matchmaking_schema(conn)
            row = conn.execute(
                "SELECT lobby_id, player1_id, player2_id, turn_player_id, game_started_at, turn_started_at, "
                "player1_units, player2_units, player1_played, player2_played, player1_turns, player2_turns, "
                "player1_hero_health, player2_hero_health FROM miniapp_match_lobbies "
                "WHERE status='active' AND (player1_id=%s OR player2_id=%s) ORDER BY created_at DESC LIMIT 1 FOR UPDATE",
                (user_id, user_id),
            ).fetchone()
            if not row:
                raise HTTPException(status_code=409, detail="Активный матч не найден.")
            (lobby_id, p1, p2, turn_player, started, turn_started, units1, units2, played1, played2,
             turns1, turns2, hp1, hp2) = row
            if started is None or turn_player != user_id:
                raise HTTPException(status_code=409, detail="Атаковать можно только во время своего хода.")
            turn_duration = _turn_duration_seconds(conn, lobby_id, user_id)
            if turn_started and time.time() - float(turn_started) >= turn_duration:
                raise HTTPException(status_code=409, detail="Время вашего хода закончилось.")
            is_p1 = user_id == p1
            own = list((units1 if is_p1 else units2) or [])
            enemy = list((units2 if is_p1 else units1) or [])
            catalogue = {item["id"]: item for item in read_card_catalogue()}
            own_black_lanterns = _player_has_hero_effect(conn, p1 if is_p1 else p2, catalogue, "hero_black_lanterns")
            enemy_black_lanterns = _player_has_hero_effect(conn, p2 if is_p1 else p1, catalogue, "hero_black_lanterns")
            own = _sync_inspiration_health_auras(own, catalogue, own_black_lanterns)
            enemy = _sync_inspiration_health_auras(enemy, catalogue, enemy_black_lanterns)
            resistance_player1, resistance_player2 = (own, enemy) if is_p1 else (enemy, own)
            resistance_player1, resistance_player2 = _resolve_hero_resistance_summons(
                conn, lobby_id, p1, p2, list(units1 or []), list(units2 or []),
                resistance_player1, resistance_player2, catalogue,
            )
            resistance_player1 = _sync_inspiration_health_auras(resistance_player1, catalogue, _player_has_hero_effect(conn, p1, catalogue, "hero_black_lanterns"))
            resistance_player2 = _sync_inspiration_health_auras(resistance_player2, catalogue, _player_has_hero_effect(conn, p2, catalogue, "hero_black_lanterns"))
            own, enemy = (resistance_player1, resistance_player2) if is_p1 else (resistance_player2, resistance_player1)
            own_ids = [int(unit.get("card_id", 0)) for unit in own if int(unit.get("card_id", 0) or 0) > 0]
            enemy_ids = [int(unit.get("card_id", 0)) for unit in enemy if int(unit.get("card_id", 0) or 0) > 0]
            turn_no = int(turns1 if is_p1 else turns2)
            # Every battlefield copy has its own identity, even when card IDs match.
            for unit in own + enemy:
                if not unit.get("unit_id"):
                    unit["unit_id"] = uuid.uuid4().hex
            attacker = next(
                (u for u in own if str(u.get("unit_id")) == payload.attacker_unit_id),
                None,
            ) if payload.attacker_unit_id else next(
                (u for u in own if int(u.get("card_id", 0)) == payload.attacker_card_id),
                None,
            )
            if not attacker or int(attacker.get("card_id", 0)) != payload.attacker_card_id:
                raise HTTPException(status_code=409, detail="Атакующая карта не найдена.")
            has_speed = _unit_has_effect(attacker, catalogue, "speed")
            if int(attacker.get("summoned_turn", 0)) >= turn_no and not has_speed:
                raise HTTPException(status_code=409, detail="Карта не может атаковать в ход, когда она была разыграна.")
            has_double_attack = _unit_has_effect(attacker, catalogue, "double_attack")
            previous_attack_count = int(attacker.get("attack_count", 0)) if int(attacker.get("attacked_turn", -1)) == turn_no else 0
            max_attacks = 2 if has_double_attack else 1
            if previous_attack_count >= max_attacks:
                raise HTTPException(status_code=409, detail="Эта карта уже использовала все атаки в текущий ход.")
            if int(attacker.get("mind_control_skip_turn", -1) if attacker.get("mind_control_skip_turn") is not None else -1) == turn_no:
                raise HTTPException(status_code=409, detail="Эта карта находится под «Контролем разума» и пропускает текущий ход.")
            # Defender is a continuous battlefield rule: while any enemy defender survives,
            # attacks may target only one of those defender units.
            defending_units = [unit for unit in enemy if _unit_has_effect(unit, catalogue, "defender")]
            if defending_units:
                if payload.target_type != "card" or (payload.target_card_id is None and not payload.target_unit_id):
                    raise HTTPException(status_code=409, detail="Сначала необходимо победить все карты с ability «Защитник».")
                has_valid_defender_target = any(
                    str(unit.get("unit_id")) == payload.target_unit_id
                    if payload.target_unit_id else int(unit.get("card_id", 0)) == int(payload.target_card_id)
                    for unit in defending_units
                )
                if not has_valid_defender_target:
                    raise HTTPException(status_code=409, detail="Пока на поле есть «Защитник», атаковать можно только карты с этой способностью.")
            attack_value = _effective_unit_attack(attacker, own, enemy, catalogue)
            if attack_value <= 0:
                raise HTTPException(status_code=409, detail="Карта с атакой 0 не может атаковать.")
            attacker_has_poison = _unit_has_effect(attacker, catalogue, "poison")
            attacker_has_shield_piercing = _unit_has_effect(attacker, catalogue, "shield_piercing")
            attacker["attacked_turn"] = turn_no
            attacker["attack_count"] = previous_attack_count + 1
            shield_break_unit_ids = []
            dodge_card_ids = []
            mercenary_card_ids = []
            dodge_unit_ids = []
            mercenary_unit_ids = []
            rebirth_unit_ids = []

            target_turn_no = int(turns2 if is_p1 else turns1)

            def apply_unit_damage(
                unit: dict[str, Any],
                damage: int,
                unit_turn_no: int,
                black_lanterns_active: bool,
                ignore_shield: bool = False,
            ) -> None:
                if damage <= 0:
                    return
                # The incoming hit may affect either side. Check invulnerability against
                # the turn counter belonging to the damaged unit, not always the defender.
                if int(unit.get("invulnerable_until_turn", -1) or -1) >= int(unit_turn_no):
                    return
                # Shield Piercing bypasses only the Shield layer. It does not consume
                # that shield, and it does not bypass Invulnerability or Acrobat.
                if unit.get("shield") and not ignore_shield:
                    unit["shield"] = False
                    unit["shield_break_event_id"] = int(time.time() * 1000)
                    shield_break_unit_ids.append(str(unit["unit_id"]))
                    return
                if _unit_has_effect(unit, catalogue, "acrobat") and __import__("random").random() < (1.0 / 3.0):
                    dodge_card_ids.append(int(unit.get("card_id", 0)))
                    dodge_unit_ids.append(str(unit.get("unit_id")))
                    return
                else:
                    unit["hp"] = int(unit.get("hp", 0)) - damage
                    if int(unit.get("hp", 0)) <= 0:
                        revival = _try_resolve_unit_rebirth(unit, catalogue, black_lanterns_active)
                        if revival:
                            rebirth_unit_ids.append(str(unit.get("unit_id")))

            winner_id = None
            if payload.target_type == "hero":
                if payload.target_card_id is not None or payload.target_unit_id is not None:
                    raise HTTPException(status_code=400, detail="Некорректная цель атаки.")
                if is_p1:
                    hp2 = int(hp2) - attack_value
                    if hp2 <= 0: winner_id = p1
                else:
                    hp1 = int(hp1) - attack_value
                    if hp1 <= 0: winner_id = p2
            else:
                target = next(
                    (u for u in enemy if str(u.get("unit_id")) == payload.target_unit_id),
                    None,
                ) if payload.target_unit_id else next(
                    (u for u in enemy if int(u.get("card_id", 0)) == payload.target_card_id),
                    None,
                )
                if not target or (payload.target_card_id is not None and int(target.get("card_id", 0)) != payload.target_card_id):
                    raise HTTPException(status_code=409, detail="Целевая карта уже покинула поле боя.")
                defender_attack = _effective_unit_attack(target, enemy, own, catalogue)
                target_has_poison = _unit_has_effect(target, catalogue, "poison")
                # Area Damage hits the selected card and the immediately adjacent
                # cards in the opponent's current lane order. Neighbours do not retaliate.
                area_damage_unit_ids = []
                if _unit_has_effect(attacker, catalogue, "area_damage"):
                    target_index = next(index for index, unit in enumerate(enemy) if unit is target)
                    hit_targets = enemy[max(0, target_index - 1):min(len(enemy), target_index + 2)]
                    area_damage_unit_ids = [str(unit.get("unit_id")) for unit in hit_targets if unit is not target]
                else:
                    hit_targets = [target]

                # Poison, Shield, Invulnerability, Acrobat, Rebirth and Black Lanterns
                # are resolved independently for every card caught in the area hit.
                for hit_target in list(hit_targets):
                    hit_damage = max(1, int(hit_target.get("hp", 0) or 0)) if attacker_has_poison else attack_value
                    apply_unit_damage(
                        hit_target, hit_damage, target_turn_no, enemy_black_lanterns,
                        ignore_shield=attacker_has_shield_piercing,
                    )
                    if int(hit_target.get("hp", 0) or 0) <= 0:
                        if _unit_has_effect(attacker, catalogue, "mercenary"):
                            attacker["attack"] = int(attacker.get("attack", attack_value)) + 1
                            attacker["hp"] = int(attacker.get("hp", 0)) + 1
                            attacker["max_hp"] = int(attacker.get("max_hp", attacker["hp"] - 1)) + 1
                            mercenary_card_ids.append(int(attacker.get("card_id", 0)))
                            mercenary_unit_ids.append(str(attacker.get("unit_id")))
                enemy = [unit for unit in enemy if int(unit.get("hp", 0) or 0) > 0]
                enemy_ids = [int(unit.get("card_id", 0)) for unit in enemy]

                # Only the originally selected target returns the normal combat hit.
                retaliation_damage = max(1, int(attacker.get("hp", 0) or 0)) if target_has_poison else defender_attack
                apply_unit_damage(attacker, retaliation_damage, turn_no, own_black_lanterns)
                if int(attacker.get("hp", 0) or 0) <= 0:
                    own = [u for u in own if u is not attacker]
                    own_ids = [int(u["card_id"]) for u in own]
            own = _sync_inspiration_health_auras(own, catalogue, own_black_lanterns)
            enemy = _sync_inspiration_health_auras(enemy, catalogue, enemy_black_lanterns)
            resistance_player1, resistance_player2 = (own, enemy) if is_p1 else (enemy, own)
            resistance_player1, resistance_player2 = _resolve_hero_resistance_summons(
                conn, lobby_id, p1, p2, list(units1 or []), list(units2 or []),
                resistance_player1, resistance_player2, catalogue,
            )
            resistance_player1 = _sync_inspiration_health_auras(resistance_player1, catalogue, _player_has_hero_effect(conn, p1, catalogue, "hero_black_lanterns"))
            resistance_player2 = _sync_inspiration_health_auras(resistance_player2, catalogue, _player_has_hero_effect(conn, p2, catalogue, "hero_black_lanterns"))
            own, enemy = (resistance_player1, resistance_player2) if is_p1 else (resistance_player2, resistance_player1)
            own_ids = [int(unit.get("card_id", 0)) for unit in own if int(unit.get("card_id", 0) or 0) > 0]
            enemy_ids = [int(unit.get("card_id", 0)) for unit in enemy if int(unit.get("card_id", 0) or 0) > 0]
            attack_event = {
                "event_id": int(time.time() * 1000),
                "attacker_id": user_id,
                "attacker_card_id": int(attacker.get("card_id", payload.attacker_card_id)),
                "attacker_unit_id": str(attacker.get("unit_id")),
                "target_type": payload.target_type,
                "target_card_id": int(target.get("card_id", 0)) if payload.target_type == "card" else None,
                "target_unit_id": str(target.get("unit_id")) if payload.target_type == "card" else None,
                "shield_break_unit_ids": shield_break_unit_ids,
                "dodge_card_ids": dodge_card_ids,
                "mercenary_card_ids": mercenary_card_ids,
                "dodge_unit_ids": dodge_unit_ids,
                "mercenary_unit_ids": mercenary_unit_ids,
                "rebirth_unit_ids": rebirth_unit_ids,
                "black_lantern_unit_ids": [str(unit.get("unit_id")) for unit in own + enemy if unit.get("black_lantern_event_id")],
                "area_damage_unit_ids": area_damage_unit_ids if payload.target_type == "card" else [],
            }
            if is_p1:
                conn.execute("UPDATE miniapp_match_lobbies SET player1_units=%s::jsonb, player2_units=%s::jsonb, player1_played=%s::jsonb, player2_played=%s::jsonb, player1_hero_health=%s, player2_hero_health=%s, winner_id=%s, last_attack=%s::jsonb, status=CASE WHEN %s::text IS NULL THEN status ELSE 'finished' END, finished_at=CASE WHEN %s::text IS NULL THEN finished_at ELSE %s END WHERE lobby_id=%s",
                    (json.dumps(own), json.dumps(enemy), json.dumps(own_ids), json.dumps(enemy_ids), hp1, hp2, winner_id, json.dumps(attack_event), winner_id, winner_id, time.time(), lobby_id))
            else:
                conn.execute("UPDATE miniapp_match_lobbies SET player1_units=%s::jsonb, player2_units=%s::jsonb, player1_played=%s::jsonb, player2_played=%s::jsonb, player1_hero_health=%s, player2_hero_health=%s, winner_id=%s, last_attack=%s::jsonb, status=CASE WHEN %s::text IS NULL THEN status ELSE 'finished' END, finished_at=CASE WHEN %s::text IS NULL THEN finished_at ELSE %s END WHERE lobby_id=%s",
                    (json.dumps(enemy), json.dumps(own), json.dumps(enemy_ids), json.dumps(own_ids), hp1, hp2, winner_id, json.dumps(attack_event), winner_id, winner_id, time.time(), lobby_id))
            return {"ok": True, "winner_id": winner_id, "battle": _battle_payload(conn, user_id, payload.init_data, profile) if winner_id is None else None}
    except HTTPException:
        raise
    except Exception as exc:
        print(f"Battle attack failed: {type(exc).__name__}: {exc}", flush=True)
        raise HTTPException(status_code=503, detail="Не удалось выполнить атаку.") from exc


@app.post("/api/matchmaking/hero-ability")
def use_hero_ability(payload: HeroAbilityRequest) -> dict[str, Any]:
    """Use the selected hero's active ability. Each active ability is once per turn."""
    user_id, profile = verify_miniapp_user(payload.init_data)
    ability_id = str(payload.ability_id or "dc_pd_shot").strip().lower()
    try:
        from psycopg import connect
        with connect(get_database_conninfo()) as conn:
            _ensure_matchmaking_schema(conn)
            lobby = conn.execute(
                "SELECT lobby_id, player1_id, player2_id, turn_player_id, game_started_at, turn_started_at, "
                "player1_charges, player2_charges, player1_turns, player2_turns, "
                "player1_hero_ability_used_turn, player2_hero_ability_used_turn, "
                "player1_units, player2_units, player1_played, player2_played, "
                "player1_hero_health, player2_hero_health, player1_hero_abilities_used, player2_hero_abilities_used, "
                "player1_deck, player2_deck, player1_hand, player2_hand, player1_fatigue, player2_fatigue, player1_last_burn, player2_last_burn "
                "FROM miniapp_match_lobbies WHERE status='active' AND (player1_id=%s OR player2_id=%s) "
                "ORDER BY created_at DESC LIMIT 1 FOR UPDATE",
                (user_id, user_id),
            ).fetchone()
            if not lobby:
                raise HTTPException(status_code=409, detail="Активный матч не найден.")
            (lobby_id, p1, p2, turn_player, game_started_at, turn_started_at,
             charges1, charges2, turns1, turns2, used1, used2,
             units1, units2, played1, played2, hp1, hp2, abilities_used1, abilities_used2,
             deck1, deck2, hand1, hand2, fatigue1, fatigue2, burn1, burn2) = lobby
            if game_started_at is None:
                raise HTTPException(status_code=409, detail="Способности героя доступны после начала матча.")
            if turn_player != user_id:
                raise HTTPException(status_code=409, detail="Использовать способность можно только в свой ход.")
            turn_duration = _turn_duration_seconds(conn, lobby_id, user_id)
            if turn_started_at and time.time() - float(turn_started_at) >= turn_duration:
                raise HTTPException(status_code=409, detail="Время вашего хода закончилось.")

            is_p1 = user_id == p1
            charges = int(charges1 if is_p1 else charges2)
            current_turn = int(turns1 if is_p1 else turns2)
            used_map = dict((abilities_used1 if is_p1 else abilities_used2) or {})
            legacy_used_turn = int((used1 if is_p1 else used2) if (used1 if is_p1 else used2) is not None else -1)
            own = list((units1 if is_p1 else units2) or [])
            enemy = list((units2 if is_p1 else units1) or [])
            for unit in own + enemy:
                if not unit.get("unit_id"):
                    unit["unit_id"] = uuid.uuid4().hex
            catalogue = {item["id"]: item for item in read_card_catalogue()}
            selected_hero = _selected_hero_card(conn, user_id, catalogue)
            enemy_player_id = p2 if is_p1 else p1
            own_black_lanterns = _card_has_effect(selected_hero, "hero_black_lanterns")
            enemy_black_lanterns = _player_has_hero_effect(conn, enemy_player_id, catalogue, "hero_black_lanterns")

            if ability_id == "dc_pd_shot":
                if selected_hero is not None:
                    raise HTTPException(status_code=403, detail="Выстрел доступен только базовому герою DC PD Officer.")
                cost = 1
                mode = "target"
                if payload.target_type not in {"card", "hero"}:
                    raise HTTPException(status_code=400, detail="Выберите цель для Выстрела.")
                used_this_turn = legacy_used_turn == current_turn or int(used_map.get(ability_id, -1) or -1) == current_turn
            else:
                if selected_hero is None:
                    raise HTTPException(status_code=403, detail="Эта способность доступна только выбранному Limited-герою.")
                effect = _card_effect(selected_hero, ability_id)
                definition = HERO_ACTIVE_ABILITY_DEFINITIONS.get(ability_id)
                if not effect or not definition:
                    raise HTTPException(status_code=403, detail="У выбранного героя нет этой активной способности.")
                if definition.get("passive"):
                    raise HTTPException(status_code=400, detail="Эта способность пассивная и не требует нажатия.")
                cost = int(definition.get("cost", 0))
                mode = str(definition.get("mode", "click"))
                if mode == "click" and (payload.target_type != "none" or payload.target_card_id is not None or payload.target_unit_id is not None):
                    raise HTTPException(status_code=400, detail="Эта способность используется нажатием, без выбора цели.")
                used_this_turn = int(used_map.get(ability_id, -1) if used_map.get(ability_id, -1) is not None else -1) == current_turn

            if used_this_turn:
                raise HTTPException(status_code=409, detail="Эта способность уже использована в текущем ходу.")
            if charges < cost:
                raise HTTPException(status_code=409, detail=f"Для способности нужно {cost} заряд(а).")
            if ability_id == "hero_director":
                current_hero_health = int(hp1 if is_p1 else hp2)
                current_hero_hand = list((hand1 if is_p1 else hand2) or [])
                if current_hero_health <= 1:
                    raise HTTPException(status_code=409, detail="Для способности «Директор» нужно хотя бы 2 здоровья героя.")
                if len(current_hero_hand) >= 5:
                    raise HTTPException(status_code=409, detail="Рука заполнена: освободите место перед использованием «Директора».")

            target_unit = None
            shield_broken = False
            dodged = False
            reborn = False
            revived_unit_ids: list[str] = []
            affected_unit_ids: list[str] = []
            shield_break_unit_ids: list[str] = []
            dodge_unit_ids: list[str] = []
            event_id = time.time_ns()
            target_type = payload.target_type
            hero_effect_events: list[dict[str, Any]] = []
            target_player_id = enemy_player_id

            if ability_id == "dc_pd_shot":
                target_turn = int(turns2 if is_p1 else turns1)
                if payload.target_type == "hero":
                    if payload.target_card_id is not None or payload.target_unit_id is not None:
                        raise HTTPException(status_code=400, detail="Некорректная цель способности.")
                    if is_p1:
                        old_hp = int(hp2)
                        hp2 = max(0, old_hp - 1)
                    else:
                        old_hp = int(hp1)
                        hp1 = max(0, old_hp - 1)
                    hero_effect_events.append({"event_id": event_id, "target_player_id": str(target_player_id), "effect": "damage", "amount": min(1, old_hp)})
                else:
                    if not payload.target_unit_id:
                        raise HTTPException(status_code=400, detail="Для выбора карты нужен её идентификатор экземпляра.")
                    target_unit = next((unit for unit in enemy if str(unit.get("unit_id")) == payload.target_unit_id), None)
                    if not target_unit:
                        raise HTTPException(status_code=409, detail="Целевая карта уже покинула поле боя.")
                    if payload.target_card_id is not None and int(target_unit.get("card_id", 0)) != payload.target_card_id:
                        raise HTTPException(status_code=409, detail="Цель способности изменилась. Выберите карту ещё раз.")
                    if int(target_unit.get("invulnerable_until_turn", -1) or -1) < target_turn:
                        if target_unit.get("shield"):
                            target_unit["shield"] = False
                            target_unit["shield_break_event_id"] = event_id
                            shield_broken = True
                            shield_break_unit_ids.append(str(target_unit.get("unit_id")))
                        elif _unit_has_effect(target_unit, catalogue, "acrobat") and random.random() < (1.0 / 3.0):
                            dodged = True
                            dodge_unit_ids.append(str(target_unit.get("unit_id")))
                        else:
                            target_unit["hp"] = int(target_unit.get("hp", 0)) - 1
                            if int(target_unit.get("hp", 0)) <= 0:
                                revival = _try_resolve_unit_rebirth(target_unit, catalogue, enemy_black_lanterns)
                                if revival:
                                    reborn = True
                                    if revival == "black_lanterns":
                                        revived_unit_ids.append(str(target_unit.get("unit_id")))
                                else:
                                    enemy = [unit for unit in enemy if unit is not target_unit]
                    affected_unit_ids.append(str(target_unit.get("unit_id")))
            elif ability_id == "hero_explosion":
                target_type = "none"
                target_turn = int(turns2 if is_p1 else turns1)
                survivors = []
                for unit in enemy:
                    unit_id = str(unit.get("unit_id"))
                    if int(unit.get("invulnerable_until_turn", -1) or -1) >= target_turn:
                        survivors.append(unit)
                    elif unit.get("shield"):
                        unit["shield"] = False
                        unit["shield_break_event_id"] = event_id
                        shield_break_unit_ids.append(unit_id)
                        survivors.append(unit)
                    elif _unit_has_effect(unit, catalogue, "acrobat") and random.random() < (1.0 / 3.0):
                        dodge_unit_ids.append(unit_id)
                        survivors.append(unit)
                    else:
                        unit["hp"] = int(unit.get("hp", 0)) - 1
                        affected_unit_ids.append(unit_id)
                        if int(unit.get("hp", 0)) <= 0:
                            revival = _try_resolve_unit_rebirth(unit, catalogue, enemy_black_lanterns)
                            if revival:
                                if revival == "black_lanterns":
                                    revived_unit_ids.append(unit_id)
                                survivors.append(unit)
                            else:
                                continue
                        else:
                            survivors.append(unit)
                enemy = survivors
            elif ability_id == "hero_solar_energy":
                target_type = "none"
                target_player_id = user_id
                for unit in own:
                    unit["attack"] = max(0, int(unit.get("attack", 0) or 0)) + 1
                    unit["hp"] = int(unit.get("hp", 0) or 0) + 1
                    unit["max_hp"] = max(1, int(unit.get("max_hp", unit["hp"] - 1) or (unit["hp"] - 1))) + 1
                    affected_unit_ids.append(str(unit.get("unit_id")))
            elif ability_id == "hero_director":
                target_type = "none"
                target_player_id = user_id
                if is_p1:
                    hp1 = int(hp1) - 1
                    hero_effect_events.append({"event_id": event_id, "target_player_id": str(user_id), "effect": "damage", "amount": 1})
                    own_deck = list(deck1 or [])
                    own_hand = list(hand1 or [])
                    if own_deck:
                        drawn_card_id = int(own_deck.pop(0))
                        own_hand.append(drawn_card_id)
                        deck1, hand1 = own_deck, own_hand
                        burn1 = None
                    else:
                        fatigue1 = int(fatigue1 or 0) + 1
                        hp1 -= fatigue1
                        burn1 = {"fatigue_damage": fatigue1, "event_id": event_id}
                else:
                    hp2 = int(hp2) - 1
                    hero_effect_events.append({"event_id": event_id, "target_player_id": str(user_id), "effect": "damage", "amount": 1})
                    own_deck = list(deck2 or [])
                    own_hand = list(hand2 or [])
                    if own_deck:
                        drawn_card_id = int(own_deck.pop(0))
                        own_hand.append(drawn_card_id)
                        deck2, hand2 = own_deck, own_hand
                        burn2 = None
                    else:
                        fatigue2 = int(fatigue2 or 0) + 1
                        hp2 -= fatigue2
                        burn2 = {"fatigue_damage": fatigue2, "event_id": event_id}
            elif ability_id == "hero_journalist":
                target_type = "none"
                target_player_id = user_id
                for unit in own + enemy:
                    unit["attack"] = random.randint(1, 5)
                    random_health = random.randint(1, 5)
                    unit["hp"] = random_health
                    unit["max_hp"] = random_health
                    affected_unit_ids.append(str(unit.get("unit_id")))
            else:
                raise HTTPException(status_code=400, detail="Неизвестная способность героя.")

            own = _sync_inspiration_health_auras(own, catalogue, own_black_lanterns)
            enemy = _sync_inspiration_health_auras(enemy, catalogue, enemy_black_lanterns)
            resistance_player1, resistance_player2 = (own, enemy) if is_p1 else (enemy, own)
            resistance_player1, resistance_player2 = _resolve_hero_resistance_summons(
                conn, lobby_id, p1, p2, list(units1 or []), list(units2 or []),
                resistance_player1, resistance_player2, catalogue,
            )
            resistance_player1 = _sync_inspiration_health_auras(resistance_player1, catalogue, _player_has_hero_effect(conn, p1, catalogue, "hero_black_lanterns"))
            resistance_player2 = _sync_inspiration_health_auras(resistance_player2, catalogue, _player_has_hero_effect(conn, p2, catalogue, "hero_black_lanterns"))
            own, enemy = (resistance_player1, resistance_player2) if is_p1 else (resistance_player2, resistance_player1)
            own_ids = [int(unit.get("card_id", 0)) for unit in own if int(unit.get("card_id", 0) or 0) > 0]
            enemy_ids = [int(unit.get("card_id", 0)) for unit in enemy if int(unit.get("card_id", 0) or 0) > 0]
            new_charges = charges - cost
            used_map[ability_id] = current_turn
            if is_p1:
                player1_units, player2_units = own, enemy
                player1_played, player2_played = own_ids, enemy_ids
                player1_used_map, player2_used_map = used_map, dict((abilities_used2 or {}))
                legacy_used_new = current_turn if ability_id == "dc_pd_shot" else int(used1 if used1 is not None else -1)
                player1_charges, player2_charges = new_charges, int(charges2)
            else:
                player1_units, player2_units = enemy, own
                player1_played, player2_played = enemy_ids, own_ids
                player1_used_map, player2_used_map = dict((abilities_used1 or {})), used_map
                legacy_used_new = current_turn if ability_id == "dc_pd_shot" else int(used2 if used2 is not None else -1)
                player1_charges, player2_charges = int(charges1), new_charges

            ability_event = {
                "event_id": event_id,
                "source_player_id": str(user_id),
                "target_player_id": str(target_player_id),
                "ability_id": ability_id,
                "effect": "explosion" if ability_id == "hero_explosion" else "solar_energy" if ability_id == "hero_solar_energy" else "director_draw" if ability_id == "hero_director" else "journalist" if ability_id == "hero_journalist" else "shot",
                "target_type": target_type,
                "target_unit_id": str(target_unit.get("unit_id")) if target_unit is not None else None,
                "affected_unit_ids": affected_unit_ids,
                "revived_unit_ids": revived_unit_ids,
                "shield_break_unit_ids": shield_break_unit_ids,
                "dodge_unit_ids": dodge_unit_ids,
                "shield_broken": shield_broken,
                "dodged": dodged,
                "reborn": reborn,
            }
            winner_id = p1 if int(hp2) <= 0 else p2 if int(hp1) <= 0 else None
            conn.execute(
                "UPDATE miniapp_match_lobbies SET player1_units=%s::jsonb, player2_units=%s::jsonb, "
                "player1_played=%s::jsonb, player2_played=%s::jsonb, player1_charges=%s, player2_charges=%s, "
                "player1_hero_abilities_used=%s::jsonb, player2_hero_abilities_used=%s::jsonb, "
                "player1_hero_ability_used_turn=%s, player2_hero_ability_used_turn=%s, "
                "player1_hero_health=%s, player2_hero_health=%s, player1_deck=%s::jsonb, player2_deck=%s::jsonb, "
                "player1_hand=%s::jsonb, player2_hand=%s::jsonb, player1_fatigue=%s, player2_fatigue=%s, "
                "player1_last_burn=%s::jsonb, player2_last_burn=%s::jsonb, last_hero_ability=%s::jsonb, "
                "last_hero_effects=%s::jsonb, winner_id=%s, "
                "status=CASE WHEN %s::text IS NULL THEN status ELSE 'finished' END, "
                "finished_at=CASE WHEN %s::text IS NULL THEN finished_at ELSE %s END WHERE lobby_id=%s",
                (json.dumps(player1_units), json.dumps(player2_units), json.dumps(player1_played), json.dumps(player2_played),
                 player1_charges, player2_charges, json.dumps(player1_used_map), json.dumps(player2_used_map),
                 legacy_used_new if is_p1 else int(used1 if used1 is not None else -1),
                 int(used2 if is_p1 else legacy_used_new), hp1, hp2,
                 json.dumps(deck1 or []), json.dumps(deck2 or []), json.dumps(hand1 or []), json.dumps(hand2 or []),
                 int(fatigue1 or 0), int(fatigue2 or 0), json.dumps(burn1) if burn1 is not None else None,
                 json.dumps(burn2) if burn2 is not None else None, json.dumps(ability_event),
                 json.dumps(hero_effect_events), winner_id, winner_id, winner_id, time.time(), lobby_id),
            )
            return {
                "ok": True,
                "winner_id": winner_id,
                "battle": _battle_payload(conn, user_id, payload.init_data, profile) if winner_id is None else None,
            }
    except HTTPException:
        raise
    except Exception as exc:
        print(f"Hero ability failed: {type(exc).__name__}: {exc}", flush=True)
        raise HTTPException(status_code=503, detail="Не удалось использовать способность героя.") from exc



@app.post("/api/matchmaking/end-turn")
def end_battle_turn(payload: MatchmakingRequest) -> dict[str, Any]:
    user_id, profile = verify_miniapp_user(payload.init_data)
    try:
        from psycopg import connect
        with connect(get_database_conninfo()) as conn:
            _ensure_matchmaking_schema(conn)
            lobby = conn.execute(
                "SELECT lobby_id, player1_id, player2_id, turn_player_id, player1_deck, player2_deck, "
                "player1_hand, player2_hand, player1_max_charges, player2_max_charges, player1_turns, player2_turns, turn_started_at, game_started_at, player1_hero_health, player2_hero_health, player1_fatigue, player2_fatigue, player1_next_charge_penalty, player2_next_charge_penalty, player1_units, player2_units, player1_next_charge_bonus, player2_next_charge_bonus , first_player_id "
                "FROM miniapp_match_lobbies WHERE status='active' AND (player1_id=%s OR player2_id=%s) "
                "ORDER BY created_at DESC LIMIT 1 FOR UPDATE", (user_id, user_id)
            ).fetchone()
            if not lobby:
                raise HTTPException(status_code=409, detail="Активный матч не найден.")
            (lobby_id, p1, p2, turn_player, d1, d2, h1, h2, m1, m2, t1, t2, turn_started_at, game_started_at, hp1, hp2, fatigue1, fatigue2, penalty1, penalty2, units1, units2, bonus1, bonus2, first_player_id) = lobby
            if game_started_at is None:
                raise HTTPException(status_code=409, detail="Ожидаем подключения второго игрока.")
            current_turn_duration = _turn_duration_seconds(conn, lobby_id, turn_player)
            timed_out = bool(turn_started_at and time.time() - float(turn_started_at) >= current_turn_duration)
            if turn_player != user_id and not timed_out:
                raise HTTPException(status_code=409, detail="Сейчас ход противника.")
            if turn_player == user_id and not timed_out and getattr(payload, "timeout_only", False):
                raise HTTPException(status_code=409, detail="Время хода ещё не истекло.")
            next_player = p2 if turn_player == p1 else p1
            next_is_p1 = next_player == p1
            deck = list(d1 if next_is_p1 else d2 or [])
            hand = list(h1 if next_is_p1 else h2 or [])
            current_maximum = int(m1 if next_is_p1 else m2)
            pending_penalty = int(penalty1 if next_is_p1 else penalty2)
            pending_bonus = max(0, int(bonus1 if next_is_p1 else bonus2))
            turns_before_start = int(t1 if next_is_p1 else t2)
            is_second_player_first_turn = next_player != first_player_id and turns_before_start == 0
            normal_maximum = min(7, current_maximum + 1)
            # The second player gets no extra charge on their first turn;
            # instead, they draw one additional card at that turn's start.
            if is_second_player_first_turn:
                normal_maximum = current_maximum
            # Discharge suppresses the maximum increase; the bonus changes only current charges.
            maximum = max(1, normal_maximum - pending_penalty)
            new_charges = maximum + pending_bonus
            if next_is_p1:
                penalty1 = 0
                bonus1 = 0
            else:
                penalty2 = 0
                bonus2 = 0
            turns = (t1 if next_is_p1 else t2) + 1
            next_units = list((units1 if next_is_p1 else units2) or [])
            ending_is_p1 = turn_player == p1
            ending_turn_no = int(t1 if ending_is_p1 else t2)
            ending_units = list((units1 if ending_is_p1 else units2) or [])
            for ending_unit in ending_units:
                expires_after = ending_unit.get("invulnerable_until_turn")
                if expires_after is not None and ending_turn_no >= int(expires_after):
                    ending_unit.pop("invulnerable_until_turn", None)
                mind_control_skip_turn = ending_unit.get("mind_control_skip_turn")
                if mind_control_skip_turn is not None and ending_turn_no >= int(mind_control_skip_turn):
                    ending_unit.pop("mind_control_skip_turn", None)
            turn_catalogue = {item["id"]: item for item in read_card_catalogue()}
            next_player_black_lanterns = _player_has_hero_effect(conn, next_player, turn_catalogue, "hero_black_lanterns")
            transform_event_id = time.time_ns()
            surviving_units = []
            for unit in next_units:
                burn_remaining = max(0, int(unit.get("burn_remaining", 0) or 0))
                if burn_remaining > 0:
                    burn_damage = max(1, int(unit.get("burn_damage", 1) or 1))
                    if int(unit.get("invulnerable_until_turn", -1) or -1) >= turns:
                        # Invulnerability prevents this damage but does not pause Burn's duration.
                        pass
                    elif unit.get("shield"):
                        # Burn consumes the first-damage shield, just like other damage.
                        unit["shield"] = False
                        unit["shield_break_event_id"] = int(time.time() * 1000)
                    elif _unit_has_effect(unit, turn_catalogue, "acrobat") and random.random() < (1.0 / 3.0):
                        # Acrobat can dodge each incoming damage instance, including Burn.
                        pass
                    else:
                        unit["hp"] = int(unit.get("hp", 0)) - burn_damage
                    burn_remaining -= 1
                    if burn_remaining > 0:
                        unit["burn_remaining"] = burn_remaining
                    else:
                        unit.pop("burn_remaining", None)
                        unit.pop("burn_damage", None)
                        unit.pop("burn_source_unit_id", None)

                # Unit Rebirth takes priority; the selected hero's Black Lanterns
                # then gets its independent 50% rescue chance for any allied unit.
                if int(unit.get("hp", 0)) <= 0:
                    if not _try_resolve_unit_rebirth(unit, turn_catalogue, next_player_black_lanterns):
                        # A unit destroyed by Burn is removed before other start-of-turn effects.
                        continue

                if _unit_has_effect(unit, turn_catalogue, "transformation"):
                    # Swap the current attack and current health. Do not use max_hp:
                    # damage received during combat must affect the next transformation.
                    current_attack = int(unit.get("attack", 0))
                    current_health = int(unit.get("hp", unit.get("max_hp", 0)))
                    unit["attack"] = max(0, current_health)
                    unit["max_hp"] = max(1, current_attack)
                    unit["hp"] = unit["max_hp"]
                    unit["transform_event_id"] = transform_event_id

                if _unit_has_effect(unit, turn_catalogue, "venom"):
                    # Venom permanently adds two attack at every own turn start.
                    unit["attack"] = max(0, int(unit.get("attack", 0))) + 2

                if _unit_has_effect(unit, turn_catalogue, "regeneration"):
                    maximum_health = max(0, int(unit.get("max_hp", unit.get("hp", 0))))
                    current_health = max(0, int(unit.get("hp", maximum_health)))
                    if current_health < maximum_health:
                        unit["hp"] = min(maximum_health, current_health + 1)

                if int(unit.get("hp", 0)) > 0:
                    surviving_units.append(unit)

            next_units = _sync_inspiration_health_auras(surviving_units, turn_catalogue, next_player_black_lanterns)
            next_units_before_resistance_ids = {str(unit.get("unit_id")) for unit in next_units if unit.get("unit_id")}
            if next_is_p1:
                resistance_player1, resistance_player2 = next_units, ending_units
            else:
                resistance_player1, resistance_player2 = ending_units, next_units
            resistance_player1, resistance_player2 = _resolve_hero_resistance_summons(
                conn, lobby_id, p1, p2, list(units1 or []), list(units2 or []),
                resistance_player1, resistance_player2, turn_catalogue,
            )
            if next_is_p1:
                next_units, ending_units = resistance_player1, resistance_player2
            else:
                ending_units, next_units = resistance_player1, resistance_player2
            next_units = _sync_inspiration_health_auras(next_units, turn_catalogue, next_player_black_lanterns)
            for next_unit in next_units:
                if str(next_unit.get("unit_id")) not in next_units_before_resistance_ids:
                    next_unit["summoned_turn"] = turns
            next_played = [int(unit.get("card_id", 0)) for unit in next_units if int(unit.get("card_id", 0)) > 0]
            burn_event = None
            draw_count = 2 if is_second_player_first_turn else 1
            for _draw_index in range(draw_count):
                if deck:
                    drawn = deck.pop(0)
                    if len(hand) < 5:
                        hand.append(drawn)
                    else:
                        # The drawn card is burned; expose its identity only to its owner.
                        burn_event = {"card_id": int(drawn), "event_id": time.time_ns()}
                else:
                    # Each failed draw from an empty deck increases fatigue separately.
                    if next_is_p1:
                        fatigue1 += 1
                        hp1 -= fatigue1
                        burn_event = {"fatigue_damage": fatigue1, "event_id": time.time_ns()}
                    else:
                        fatigue2 += 1
                        hp2 -= fatigue2
                        burn_event = {"fatigue_damage": fatigue2, "event_id": time.time_ns()}
            winner_id = (p2 if next_is_p1 else p1) if (hp1 if next_is_p1 else hp2) <= 0 else None
            if next_is_p1:
                conn.execute(
                    "UPDATE miniapp_match_lobbies SET turn_player_id=%s, player1_deck=%s::jsonb, player1_hand=%s::jsonb, player1_played=%s::jsonb, player1_units=%s::jsonb, player2_units=%s::jsonb, "
                    "player1_max_charges=%s, player1_charges=%s, player1_turns=%s, player1_next_charge_penalty=%s, player1_next_charge_bonus=%s, player1_last_burn=%s::jsonb, player1_hero_health=%s, player1_fatigue=%s, winner_id=%s, status=CASE WHEN %s::text IS NULL THEN status ELSE 'finished' END, finished_at=CASE WHEN %s::text IS NULL THEN finished_at ELSE %s END, turn_started_at=%s WHERE lobby_id=%s",
                    (next_player, json.dumps(deck), json.dumps(hand), json.dumps(next_played), json.dumps(next_units), json.dumps(ending_units), maximum, new_charges, turns, penalty1, bonus1, json.dumps(burn_event) if burn_event else None, hp1, fatigue1, winner_id, winner_id, winner_id, time.time(), time.time(), lobby_id),
                )
            else:
                conn.execute(
                    "UPDATE miniapp_match_lobbies SET turn_player_id=%s, player2_deck=%s::jsonb, player2_hand=%s::jsonb, player2_played=%s::jsonb, player2_units=%s::jsonb, player1_units=%s::jsonb, "
                    "player2_max_charges=%s, player2_charges=%s, player2_turns=%s, player2_next_charge_penalty=%s, player2_next_charge_bonus=%s, player2_last_burn=%s::jsonb, player2_hero_health=%s, player2_fatigue=%s, winner_id=%s, status=CASE WHEN %s::text IS NULL THEN status ELSE 'finished' END, finished_at=CASE WHEN %s::text IS NULL THEN finished_at ELSE %s END, turn_started_at=%s WHERE lobby_id=%s",
                    (next_player, json.dumps(deck), json.dumps(hand), json.dumps(next_played), json.dumps(next_units), json.dumps(ending_units), maximum, new_charges, turns, penalty2, bonus2, json.dumps(burn_event) if burn_event else None, hp2, fatigue2, winner_id, winner_id, winner_id, time.time(), time.time(), lobby_id),
                )
            return {"ok": True, "status": "finished" if winner_id else "matched", "winner_id": winner_id, "battle": _battle_payload(conn, user_id, payload.init_data, profile) if winner_id is None else None}
    except HTTPException:
        raise
    except Exception as exc:
        print(f"Battle end turn failed: {type(exc).__name__}: {exc}", flush=True)
        raise HTTPException(status_code=503, detail="Не удалось передать ход.") from exc


@app.post("/api/matchmaking/cancel")
def cancel_matchmaking(payload: MatchmakingRequest) -> dict[str, Any]:
    user_id, _profile = verify_miniapp_user(payload.init_data)
    try:
        from psycopg import connect
        with connect(get_database_conninfo()) as conn:
            _ensure_matchmaking_schema(conn)
            conn.execute("DELETE FROM miniapp_match_queue WHERE user_id=%s", (user_id,))
            return _match_status(conn, user_id)
    except HTTPException:
        raise
    except Exception as exc:
        print(f"Matchmaking cancel failed: {type(exc).__name__}: {exc}", flush=True)
        raise HTTPException(status_code=503, detail="Не удалось отменить поиск.") from exc


@app.post("/api/matchmaking/finish")
def finish_matchmaking_test(payload: MatchmakingRequest) -> dict[str, Any]:
    user_id, _profile = verify_miniapp_user(payload.init_data)
    try:
        from psycopg import connect
        with connect(get_database_conninfo()) as conn:
            _ensure_matchmaking_schema(conn)
            conn.execute(
                "UPDATE miniapp_match_lobbies SET status='finished', finished_at=%s "
                "WHERE status='active' AND (player1_id=%s OR player2_id=%s)",
                (time.time(), user_id, user_id),
            )
            conn.execute("DELETE FROM miniapp_match_queue WHERE user_id=%s", (user_id,))
        return {"ok": True, "status": "finished"}
    except HTTPException:
        raise
    except Exception as exc:
        print(f"Matchmaking finish failed: {type(exc).__name__}: {exc}", flush=True)
        raise HTTPException(status_code=503, detail="Не удалось завершить тест матча.") from exc


@app.post("/api/spectator/active")
def spectator_active_matches(payload: MatchmakingRequest) -> dict[str, Any]:
    """List already-started matches that this viewer is not playing in."""
    user_id, _profile = verify_miniapp_user(payload.init_data)
    try:
        from psycopg import connect
        with connect(get_database_conninfo()) as conn:
            _ensure_matchmaking_schema(conn)
            rows = conn.execute(
                "SELECT lobby_id, player1_name, player2_name, player1_photo_url, player2_photo_url, "
                "turn_player_id, player1_id, player2_id, game_started_at, turn_started_at, "
                "player1_played, player2_played "
                "FROM miniapp_match_lobbies "
                "WHERE status='active' AND game_started_at IS NOT NULL "
                "AND player1_id<>%s AND player2_id<>%s "
                "ORDER BY created_at DESC LIMIT 50",
                (user_id, user_id),
            ).fetchall()
            matches = []
            for row in rows:
                (lobby_id, p1_name, p2_name, p1_photo, p2_photo, turn_player_id,
                 p1_id, p2_id, started_at, turn_started_at, p1_played, p2_played) = row
                if str(turn_player_id or "") == str(p1_id):
                    turn_name = p1_name
                elif str(turn_player_id or "") == str(p2_id):
                    turn_name = p2_name
                else:
                    turn_name = p1_name
                matches.append({
                    "lobby_id": str(lobby_id),
                    "player1_name": str(p1_name or "Игрок 1"),
                    "player2_name": str(p2_name or "Игрок 2"),
                    "player1_photo_url": str(p1_photo or ""),
                    "player2_photo_url": str(p2_photo or ""),
                    "turn_player_name": str(turn_name or "Игрок"),
                    "started_at": float(started_at or 0),
                    "turn_started_at": float(turn_started_at or 0),
                    "player1_units_count": len(p1_played or []),
                    "player2_units_count": len(p2_played or []),
                })
            return {"ok": True, "matches": matches}
    except HTTPException:
        raise
    except Exception as exc:
        print(f"Spectator list failed: {type(exc).__name__}: {exc}", flush=True)
        raise HTTPException(status_code=503, detail="Не удалось загрузить список активных матчей.") from exc


@app.post("/api/spectator/watch")
def spectator_watch_match(payload: SpectatorWatchRequest) -> dict[str, Any]:
    """Return a read-only battlefield snapshot oriented toward the player whose turn it is."""
    viewer_id, _viewer_profile = verify_miniapp_user(payload.init_data)
    try:
        from psycopg import connect
        with connect(get_database_conninfo()) as conn:
            _ensure_matchmaking_schema(conn)
            lobby = conn.execute(
                "SELECT status, player1_id, player1_name, player2_id, player2_name, "
                "turn_player_id, first_player_id, game_started_at "
                "FROM miniapp_match_lobbies WHERE lobby_id=%s",
                (payload.lobby_id,),
            ).fetchone()
            if not lobby:
                raise HTTPException(status_code=404, detail="Матч не найден.")
            status_value, p1_id, p1_name, p2_id, p2_name, turn_player_id, first_player_id, game_started_at = lobby
            if str(viewer_id) in {str(p1_id), str(p2_id)}:
                raise HTTPException(status_code=403, detail="Участники матча не могут входить в режим наблюдателя.")
            if status_value != "active":
                return {"ok": True, "status": "finished", "finished": True}
            if game_started_at is None:
                raise HTTPException(status_code=409, detail="Матч ещё не начался.")

            # The active player is rendered on the bottom side. When the turn
            # changes, the spectator's viewpoint automatically flips with it.
            if str(turn_player_id or "") == str(p1_id):
                perspective_id, perspective_name = str(p1_id), str(p1_name or "Игрок 1")
            elif str(turn_player_id or "") == str(p2_id):
                perspective_id, perspective_name = str(p2_id), str(p2_name or "Игрок 2")
            else:
                perspective_id, perspective_name = str(p1_id), str(p1_name or "Игрок 1")

            snapshot = _battle_payload(
                conn,
                perspective_id,
                payload.init_data,
                {"first_name": perspective_name},
            )
            if not snapshot:
                raise HTTPException(status_code=409, detail="Состояние матча пока недоступно.")

            # A spectator never receives either player's hand contents.
            snapshot["player_hand_count"] = len(snapshot.get("hand") or [])
            snapshot["hand"] = []
            snapshot["is_my_turn"] = False
            snapshot["is_spectator"] = True
            snapshot["spectator_perspective_id"] = perspective_id
            snapshot["spectator_perspective_name"] = perspective_name
            return {"ok": True, "status": "watching", "finished": False, "battle": snapshot}
    except HTTPException:
        raise
    except Exception as exc:
        print(f"Spectator watch failed: {type(exc).__name__}: {exc}", flush=True)
        raise HTTPException(status_code=503, detail="Не удалось открыть матч для наблюдения.") from exc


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
