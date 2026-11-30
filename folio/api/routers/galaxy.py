"""Owner: B3b, shape aligned with the UI by B5. GET /galaxy -> {subjects: [str], points: [{id,x,y,s,b,t,a}]}:
s = index into subjects, b = 0 plain / 1 NarrativeQA / 2 QuALITY book, t = title, a = author.
Precomputed by `python -m folio.retrieval.galaxy_build`. Missing file = empty galaxy."""
import json
import os
from pathlib import Path

from fastapi import APIRouter, Depends
from pydantic import BaseModel

router = APIRouter()


class GalaxyPoint(BaseModel):
    id: int
    x: float
    y: float
    s: int
    b: int = 0
    t: str = ""
    a: str = ""


class Galaxy(BaseModel):
    subjects: list[str] = []
    points: list[GalaxyPoint] = []


def galaxy_path() -> Path:
    return Path(os.getenv("FOLIO_GALAXY_FILE", "data/galaxy.json"))


@router.get("/galaxy", response_model=Galaxy)
def galaxy(path: Path = Depends(galaxy_path)):
    return json.loads(path.read_text("utf-8")) if path.exists() else Galaxy()
