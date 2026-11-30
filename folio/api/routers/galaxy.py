"""Owner: B3b. GET /galaxy: precomputed 2D coordinates of the book vectors (built by
`python -m folio.retrieval.galaxy_build`). Missing file = empty list, so the UI renders an empty galaxy."""
import json
import os
from pathlib import Path

from fastapi import APIRouter, Depends
from pydantic import BaseModel

router = APIRouter()


class GalaxyPoint(BaseModel):
    id: int
    title: str | None
    author: str | None = None
    subject: str | None = None
    x: float
    y: float
    is_benchmark: bool = False


def galaxy_path() -> Path:
    return Path(os.getenv("FOLIO_GALAXY_FILE", "data/galaxy.json"))


@router.get("/galaxy", response_model=list[GalaxyPoint])
def galaxy(path: Path = Depends(galaxy_path)):
    return json.loads(path.read_text("utf-8")) if path.exists() else []
