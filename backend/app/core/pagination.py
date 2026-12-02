"""Pagination commune des listes de l'API (limit / offset)."""
from typing import Generic, TypeVar

from fastapi import Query
from pydantic import BaseModel

T = TypeVar("T")

DEFAULT_LIMIT = 50
MAX_LIMIT = 100


class PaginationParams:
    """Paramètres de pagination lus depuis la query string."""

    def __init__(
        self,
        limit: int = Query(DEFAULT_LIMIT, ge=1, le=MAX_LIMIT, description="Nombre maximal d'éléments"),
        offset: int = Query(0, ge=0, description="Nombre d'éléments à sauter"),
    ) -> None:
        self.limit = limit
        self.offset = offset


class Page(BaseModel, Generic[T]):
    """Page de résultats avec le nombre total d'éléments."""

    items: list[T]
    total: int
    limit: int
    offset: int
