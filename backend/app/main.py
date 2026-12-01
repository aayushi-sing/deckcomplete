import os
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.core.analyze import analyze
from app.core.models import AnalysisResult, Decklist
from app.decklists import load_decklists

app = FastAPI(title="DeckComplete API")

# Read at startup; restart the backend after changing CORS_ORIGINS.
origins = [
    origin.strip().rstrip("/")
    for origin in os.environ.get("CORS_ORIGINS", "http://localhost:3000").split(",")
    if origin.strip()
]
if any("*" in origin for origin in origins):
    raise ValueError("CORS_ORIGINS must contain explicit origins, not a wildcard")
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_methods=["POST"],
    allow_headers=["Content-Type"],
)


class MatchRequest(BaseModel):
    text: str


def get_decklists() -> list[Decklist]:
    return load_decklists(Path(__file__).parent / "data" / "decklists")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/match", response_model=AnalysisResult)
def match(
    request: MatchRequest,
    decklists: Annotated[list[Decklist], Depends(get_decklists)],
) -> AnalysisResult:
    return analyze(request.text, decklists)
