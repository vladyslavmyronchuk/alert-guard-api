from typing import Literal
from pydantic import BaseModel, Field


class WatchlistCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=100, examples=["Львів — Основний сервер"])
    region_id: str = Field(..., min_length=1, max_length=20, examples=["27"])
    priority: Literal["low", "medium", "high"] = Field(default="medium")
    note: str = Field(default="", max_length=300, examples=["Критичний вузол моніторингу"])


class WatchlistUpdate(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    region_id: str = Field(..., min_length=1, max_length=20)
    priority: Literal["low", "medium", "high"] = Field(default="medium")
    note: str = Field(default="", max_length=300)


class WatchlistOut(BaseModel):
    id: int
    name: str
    region_id: str
    priority: str
    note: str
    created_at: str