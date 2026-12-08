import os
import subprocess
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, Request
from dotenv import load_dotenv
from app.database import init_db, get_db_connection
from app.security import verify_api_key, write_request_log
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