"""
Pydantic-схеми для валідації вхідних даних та серіалізації відповідей CRUD-ендпоінтів.
"""

from typing import Literal
from pydantic import BaseModel, Field


class WatchlistCreate(BaseModel):
    """Схема тіла запиту POST /watchlist для створення нового об'єкта моніторингу."""
    name: str = Field(..., min_length=2, max_length=100, examples=["Львів — Основний сервер"])
    region_id: str = Field(..., min_length=1, max_length=20, examples=["27"])
    priority: Literal["low", "medium", "high"] = Field(default="medium")
    note: str = Field(default="", max_length=300, examples=["Критичний вузол моніторингу"])


class WatchlistUpdate(BaseModel):
    """Схема тіла запиту PUT /watchlist/{item_id} для оновлення параметрів об'єкта."""
    name: str = Field(..., min_length=2, max_length=100)
    region_id: str = Field(..., min_length=1, max_length=20)
    priority: Literal["low", "medium", "high"] = Field(default="medium")
    note: str = Field(default="", max_length=300)


class WatchlistOut(BaseModel):
    """Вихідна модель об'єкта моніторингу, що повертається клієнту з БД."""
    id: int
    name: str
    region_id: str
    priority: str
    note: str
    created_at: str