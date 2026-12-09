"""
Клієнт для взаємодії із зовнішнім API UkraineAlarm v3.
Забезпечує асинхронні HTTP-запити, обробку помилок шлюзу та кешування відповідей у пам'яті.
"""

import os
import time
from typing import Any
import httpx
from fastapi import HTTPException, status

UKRAINE_ALARM_BASE_URL = "https://api.ukrainealarm.com/api/v3"
REGIONS_CACHE_TTL = 3600  # Довідник регіонів і громад кешуємо на 1 годину
SHORT_CACHE_TTL = 30      # Оперативні дані тривог кешуємо на 30 секунд

# Окремий кеш для великого довідника регіонів
_regions_cache: dict[str, Any] = {
    "data": None,
    "expires_at": 0.0,
}

# Універсальний кеш для оперативних ендпоінтів: ключ -> {"data": ..., "expires_at": ...}
_endpoint_cache: dict[str, dict[str, Any]] = {}


def _get_token() -> str:
    """Зчитує та перевіряє наявність токена UkraineAlarm у змінних середовища."""
    token = os.getenv("UKRAINE_ALARM_TOKEN", "").strip()
    if not token or token == "your_ukrainealarm_token_here":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Токен UKRAINE_ALARM_TOKEN не налаштований на сервері",
        )
    return token


async def _fetch_from_ukraine_alarm(
    path: str, params: dict[str, Any] | None = None
) -> Any:
    """
    Виконує асинхронний GET-запит до UkraineAlarm API v3 з таймаутом 8 секунд.
    Перетворює мережеві збої та HTTP-помилки на відповідні винятки FastAPI (502 / 504).
    """
    token = _get_token()
    url = f"{UKRAINE_ALARM_BASE_URL}{path}"
    headers = {
        "Authorization": token,
        "Accept": "application/json",
    }

    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            response = await client.get(url, headers=headers, params=params)
            response.raise_for_status()
            return response.json()
    except httpx.TimeoutException:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Зовнішній сервіс UkraineAlarm не відповів вчасно (таймаут)",
        )
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Помилка зовнішнього API UkraineAlarm (HTTP {exc.response.status_code})",
        )
    except httpx.RequestError:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Не вдалося встановити з'єднання із сервером UkraineAlarm",
        )


async def _cached_fetch(
    cache_key: str,
    path: str,
    params: dict[str, Any] | None = None,
    ttl: int = SHORT_CACHE_TTL,
) -> Any:
    """
    Повертає актуальні дані з кешу або оновлює їх із зовнішнього API.
    У разі тимчасової недоступності зовнішнього сервісу повертає останні збережені дані (fallback).
    """
    now = time.time()
    cached = _endpoint_cache.get(cache_key)

    if cached and cached["data"] is not None and now < cached["expires_at"]:
        return cached["data"]

    try:
        data = await _fetch_from_ukraine_alarm(path, params=params)
        _endpoint_cache[cache_key] = {
            "data": data,
            "expires_at": now + ttl,
        }
        return data
    except HTTPException:
        # Fallback: якщо UkraineAlarm тимчасово відповів 429 або таймаутом — віддаємо останні валідні дані
        if cached and cached["data"] is not None:
            return cached["data"]
        raise


async def get_regions(force_refresh: bool = False) -> Any:
    """
    Отримує довідник областей, районів і громад України.
    Підтримує примусове оновлення кешу (force_refresh=True) та резервну видачу stale_cache.
    """
    now = time.time()
    cached_data = _regions_cache["data"]

    if (
        not force_refresh
        and cached_data is not None
        and now < _regions_cache["expires_at"]
    ):
        return {
            "source": "cache",
            "regions": cached_data,
        }

    try:
        data = await _fetch_from_ukraine_alarm("/regions")
        _regions_cache["data"] = data
        _regions_cache["expires_at"] = now + REGIONS_CACHE_TTL
        return {
            "source": "ukrainealarm_api",
            "regions": data,
        }
    except HTTPException:
        if cached_data is not None:
            return {
                "source": "stale_cache",
                "regions": cached_data,
            }
        raise


async def get_active_alerts() -> Any:
    """Повертає перелік усіх активних повітряних тривог по Україні (кеш 30 с)."""
    return await _cached_fetch("alerts:active", "/alerts")


async def get_region_alert(region_id: str) -> Any:
    """Повертає деталізований статус тривог для конкретного регіону або громади за ID."""
    return await _cached_fetch(f"alerts:region:{region_id}", f"/alerts/{region_id}")


async def get_sync_status() -> Any:
    """Повертає службовий статус синхронізації (lastActionIndex) зовнішнього шлюзу."""
    return await _cached_fetch("alerts:sync_status", "/alerts/status")