import os
import subprocess
from fastapi import FastAPI
from dotenv import load_dotenv

load_dotenv()

APP_VERSION = os.getenv("APP_VERSION", "1.0.0")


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


app = FastAPI(
    title="AlertGuard API",
    description="API-сервіс моніторингу повітряних тривог та локацій",
    version=APP_VERSION,
)


@app.get("/health", tags=["Service"])
def health_check():
    return {
        "status": "ok",
        "external_token_configured": bool(os.getenv("UKRAINE_ALARM_TOKEN")),
    }


@app.get("/version", tags=["Service"])
def version_info():
    return {
        "version": APP_VERSION,
        "git_commit": get_git_commit_hash(),
    }