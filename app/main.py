"""
Головний модуль вебсервісу AlertGuard API.
Реалізує REST API для керування об'єктами моніторингу, перевірки статусу повітряних тривог
через UkraineAlarm API v3, автентифікацію за X-API-Key та аудит запитів.
"""

import os
import subprocess
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Literal
from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from dotenv import load_dotenv
from fastapi.middleware.cors import CORSMiddleware
from app.database import init_db, get_db_connection
from app.security import verify_api_key, write_request_log
from app.schemas import WatchlistCreate, WatchlistUpdate, WatchlistOut
from app.alarm_client import (
    get_regions,
    get_active_alerts,
    get_region_alert,
    get_sync_status,
)

load_dotenv()

APP_VERSION = os.getenv("APP_VERSION", "1.0.0")
# Шляхи, які не потребують авторизації та не засмічують журнал аудиту
PUBLIC_PATHS = {"/health", "/version", "/docs", "/openapi.json", "/redoc"}


def get_git_commit_hash() -> str:
    """Отримує короткий хеш поточного коміту Git для ендпоінта /version."""
    try:
        return (
            subprocess.check_output(
                ["git", "rev-parse", "--short", "HEAD"],
                stderr=subprocess.DEVNULL,
            )
            .decode("utf-8")
            .strip()
        )
    except Exception:
        return "unknown"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Контекст життєвого циклу застосунку: ініціалізує БД SQLite під час запуску сервера."""
    init_db()
    yield


app = FastAPI(
    title="AlertGuard API",
    description="API-сервіс моніторингу повітряних тривог та локацій",
    version=APP_VERSION,
    lifespan=lifespan,
)

# Налаштування CORS для доступу з вебінтерфейсу та локальної розробки
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://vladyslav-myronchuk.politechlinux.webuniverseua.com",
        "http://127.0.0.1:5001",
        "http://localhost:5001",
        "null",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def log_api_requests(request: Request, call_next):
    """Проміжне ПЗ (middleware) для автоматичного запису всіх захищених запитів у журнал аудиту."""
    response = await call_next(request)
    if request.url.path not in PUBLIC_PATHS:
        owner = getattr(request.state, "api_key_owner", "unknown")
        write_request_log(
            owner=owner,
            method=request.method,
            endpoint=request.url.path,
            status_code=response.status_code,
        )
    return response


# --- Службові ендпоінти (публічні, без X-API-Key) ---

@app.get("/health", tags=["Service"])
def health_check():
    """Перевіряє працездатність API, підключення до SQLite та наявність зовнішнього токена."""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM api_keys WHERE is_active = 1")
        active_keys = cursor.fetchone()[0]
        conn.close()
        db_status = "connected"
    except Exception as exc:
        db_status = f"error: {exc}"
        active_keys = 0

    return {
        "status": "ok" if db_status == "connected" else "degraded",
        "database": db_status,
        "active_api_keys": active_keys,
        "external_token_configured": bool(os.getenv("UKRAINE_ALARM_TOKEN")),
    }


@app.get("/version", tags=["Service"])
def version_info():
    """Повертає поточну версію сервісу та короткий хеш коміту з репозиторію Git."""
    return {
        "version": APP_VERSION,
        "git_commit": get_git_commit_hash(),
    }


@app.get("/me", tags=["Auth"])
def get_current_key_owner(client: dict = Depends(verify_api_key)):
    """Перевіряє валідність переданого X-API-Key та повертає інформацію про його власника."""
    return {
        "owner": client["owner_name"],
        "is_active": bool(client["is_active"]),
    }


# --- CRUD та аналітика об'єктів моніторингу ---

@app.post(
    "/watchlist",
    response_model=WatchlistOut,
    status_code=status.HTTP_201_CREATED,
    tags=["Watchlist"],
)
def create_watchlist_item(
    payload: WatchlistCreate,
    client: dict = Depends(verify_api_key),
):
    """Додає новий об'єкт моніторингу до таблиці watchlist у SQLite."""
    now = datetime.now(timezone.utc).isoformat()
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO watchlist (name, region_id, priority, note, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (payload.name, payload.region_id, payload.priority, payload.note, now),
    )
    new_id = cursor.lastrowid
    conn.commit()
    cursor.execute("SELECT * FROM watchlist WHERE id = ?", (new_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row)


@app.get("/watchlist", response_model=list[WatchlistOut], tags=["Watchlist"])
def list_watchlist_items(
    priority: Literal["low", "medium", "high"] | None = None,
    client: dict = Depends(verify_api_key),
):
    """Повертає список збережених об'єктів моніторингу з опціональною фільтрацією за пріоритетом."""
    conn = get_db_connection()
    cursor = conn.cursor()
    if priority:
        cursor.execute(
            "SELECT * FROM watchlist WHERE priority = ? ORDER BY id DESC",
            (priority,),
        )
    else:
        cursor.execute("SELECT * FROM watchlist ORDER BY id DESC")
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.get("/watchlist/status", tags=["Watchlist"])
async def check_watchlist_alerts(client: dict = Depends(verify_api_key)):
    """
    Звіряє всі об'єкти з локальної БД з актуальними тривогами UkraineAlarm API v3
    та повертає зведений статус по кожному об'єкту.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM watchlist ORDER BY id DESC")
    items = [dict(r) for r in cursor.fetchall()]
    conn.close()

    active_alerts = await get_active_alerts()
    # Індексуємо активні тривоги за regionId для швидкого пошуку O(1)
    alerts_by_region = {
        str(alert.get("regionId")): alert
        for alert in active_alerts
        if isinstance(alert, dict) and alert.get("regionId") is not None
    }

    results = []
    active_count = 0
    for item in items:
        region_key = str(item["region_id"])
        alert_info = alerts_by_region.get(region_key)
        is_alert = alert_info is not None
        if is_alert:
            active_count += 1
        results.append(
            {
                **item,
                "alert_active": is_alert,
                "region_name": alert_info.get("regionName") if alert_info else None,
                "active_alerts": alert_info.get("activeAlerts", []) if alert_info else [],
                "last_update": alert_info.get("lastUpdate") if alert_info else None,
            }
        )

    return {
        "total_objects": len(results),
        "alerts_active_count": active_count,
        "items": results,
    }


@app.get("/watchlist/{item_id}", response_model=WatchlistOut, tags=["Watchlist"])
def get_watchlist_item(
    item_id: int,
    client: dict = Depends(verify_api_key),
):
    """Повертає детальну інформацію про конкретний об'єкт моніторингу за його ID."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM watchlist WHERE id = ?", (item_id,))
    row = cursor.fetchone()
    conn.close()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Об'єкт із id={item_id} не знайдено",
        )
    return dict(row)


@app.put("/watchlist/{item_id}", response_model=WatchlistOut, tags=["Watchlist"])
def update_watchlist_item(
    item_id: int,
    payload: WatchlistUpdate,
    client: dict = Depends(verify_api_key),
):
    """Повністю оновлює дані існуючого об'єкта моніторингу за його ID."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM watchlist WHERE id = ?", (item_id,))
    if cursor.fetchone() is None:
        conn.close()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Об'єкт із id={item_id} не знайдено",
        )

    cursor.execute(
        """
        UPDATE watchlist
        SET name = ?, region_id = ?, priority = ?, note = ?
        WHERE id = ?
        """,
        (payload.name, payload.region_id, payload.priority, payload.note, item_id),
    )
    conn.commit()
    cursor.execute("SELECT * FROM watchlist WHERE id = ?", (item_id,))
    updated = cursor.fetchone()
    conn.close()
    return dict(updated)


@app.delete("/watchlist/{item_id}", tags=["Watchlist"])
def delete_watchlist_item(
    item_id: int,
    client: dict = Depends(verify_api_key),
):
    """Видаляє об'єкт моніторингу з бази даних за його ID."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM watchlist WHERE id = ?", (item_id,))
    deleted_count = cursor.rowcount
    conn.commit()
    conn.close()
    if deleted_count == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Об'єкт із id={item_id} не знайдено",
        )
    return {"deleted": True, "id": item_id}


# --- Інтеграція із зовнішнім API UkraineAlarm v3 ---

@app.get("/regions", tags=["Alerts"])
async def fetch_regions(
    force_refresh: bool = False,
    client: dict = Depends(verify_api_key),
):
    """Повертає довідник областей, районів та громад України (з кешуванням)."""
    return await get_regions(force_refresh=force_refresh)


@app.get("/alerts/active", tags=["Alerts"])
async def fetch_active_alerts(client: dict = Depends(verify_api_key)):
    """Повертає загальну кількість та перелік усіх активних тривог по Україні."""
    alerts = await get_active_alerts()
    return {
        "count": len(alerts) if isinstance(alerts, list) else 0,
        "alerts": alerts,
    }


@app.get("/alerts/region/{region_id}", tags=["Alerts"])
async def fetch_region_alert(
    region_id: str,
    client: dict = Depends(verify_api_key),
):
    """Повертає стан тривоги для конкретного регіону або громади за region_id."""
    return await get_region_alert(region_id)


@app.get("/alerts/sync-status", tags=["Alerts"])
async def fetch_sync_status(client: dict = Depends(verify_api_key)):
    """Повертає індекс останньої зміни стану тривог із сервісу UkraineAlarm."""
    return await get_sync_status()


# --- Аудит та логи запитів ---

@app.get("/logs", tags=["Audit"])
def get_request_logs(
    limit: int = Query(default=50, ge=1, le=200),
    client: dict = Depends(verify_api_key),
):
    """Повертає останні записи журналу звернень до API з таблиці request_logs."""
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT * FROM request_logs ORDER BY id DESC LIMIT ?",
        (limit,),
    )
    rows = cursor.fetchall()
    conn.close()
    return [dict(r) for r in rows]