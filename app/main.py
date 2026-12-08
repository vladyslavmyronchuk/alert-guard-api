import os
import subprocess
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Literal
from fastapi import Depends, FastAPI, HTTPException, Request, status
from dotenv import load_dotenv
from app.database import init_db, get_db_connection
from app.security import verify_api_key, write_request_log
from app.schemas import WatchlistCreate, WatchlistUpdate, WatchlistOut
load_dotenv()

APP_VERSION = os.getenv("APP_VERSION", "1.0.0")
PUBLIC_PATHS = {"/health", "/version", "/docs", "/openapi.json", "/redoc"}


def get_git_commit_hash() -> str:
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
    init_db()
    yield


app = FastAPI(
    title="AlertGuard API",
    description="API-сервіс моніторингу повітряних тривог та локацій",
    version=APP_VERSION,
    lifespan=lifespan,
)


@app.middleware("http")
async def log_api_requests(request: Request, call_next):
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


@app.get("/health", tags=["Service"])
def health_check():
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
    return {
        "version": APP_VERSION,
        "git_commit": get_git_commit_hash(),
    }


@app.get("/me", tags=["Auth"])
def get_current_key_owner(client: dict = Depends(verify_api_key)):
    return {
        "owner": client["owner_name"],
        "is_active": bool(client["is_active"]),
    }


# --- CRUD для об'єктів моніторингу (5 ендпоінтів) ---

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


@app.get("/watchlist/{item_id}", response_model=WatchlistOut, tags=["Watchlist"])
def get_watchlist_item(
    item_id: int,
    client: dict = Depends(verify_api_key),
):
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