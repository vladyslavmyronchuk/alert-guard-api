import os
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from fastapi import HTTPException, Request, Security, status
from fastapi.security import APIKeyHeader

from app.database import get_db_connection

RATE_LIMIT_PER_MINUTE = int(os.getenv("RATE_LIMIT_PER_MINUTE", "30"))
WINDOW_SECONDS = 60

# Оголошуємо заголовок X-API-Key (також автоматично додає кнопку Authorize у /docs)
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

# Черга часових міток запитів за останні 60 секунд для кожного ключа
_request_timestamps: dict[str, deque[float]] = defaultdict(deque)


def verify_api_key(
    request: Request,
    api_key: str | None = Security(api_key_header),
) -> dict:
    if not api_key:
        request.state.api_key_owner = "missing_key"
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Відсутній заголовок X-API-Key",
        )

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, key_value, owner_name, is_active FROM api_keys WHERE key_value = ?",
        (api_key,),
    )
    row = cursor.fetchone()
    conn.close()

    if row is None or row["is_active"] != 1:
        request.state.api_key_owner = "invalid_key"
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Невірний або деактивований API-ключ",
        )

    owner_name = row["owner_name"]
    request.state.api_key_owner = owner_name

    # Перевірка rate limit (алгоритм ковзного вікна 60 секунд)
    now = time.time()
    timestamps = _request_timestamps[api_key]

    while timestamps and now - timestamps[0] >= WINDOW_SECONDS:
        timestamps.popleft()

    if len(timestamps) >= RATE_LIMIT_PER_MINUTE:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Перевищено ліміт запитів ({RATE_LIMIT_PER_MINUTE} за хвилину)",
            headers={"Retry-After": str(WINDOW_SECONDS)},
        )

    timestamps.append(now)
    return dict(row)


def write_request_log(
    owner: str, method: str, endpoint: str, status_code: int
) -> None:
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO request_logs (api_key_owner, method, endpoint, status_code, timestamp)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            owner,
            method,
            endpoint,
            status_code,
            datetime.now(timezone.utc).isoformat(),
        ),
    )
    conn.commit()
    conn.close()