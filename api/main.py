"""The Research Roundup API: the paper database as a read-only web service.

    uvicorn api.main:app --reload      then open http://localhost:8000/docs
"""

from __future__ import annotations

import os
import sqlite3
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from src import queries

ROOT = Path(__file__).resolve().parent.parent

app = FastAPI(title="The Research Roundup API",
              description="New economics research from 58 sources, scored and classified by an LLM.")


# --- What each endpoint returns. FastAPI checks every answer against these and
# --- builds the /docs page from them.
class Health(BaseModel):
    status: str
    papers: int
    last_updated: str | None


class Paper(BaseModel):
    id: str
    title: str
    source: str
    url: str
    authors: list[str]
    date: date
    score: int | None           # 0-10; None if the paper has no abstract to score
    market_focus: str | None    # EM | DM | Transversal
    topic: str | None


class WriteUp(BaseModel):
    summary: str
    key_takeaways: list[str]
    relevance: str
    market_focus: str
    market_focus_rationale: str


class PaperDetail(Paper):
    abstract: str | None
    score_reason: str | None
    write_up: WriteUp | None    # only papers chosen for a newsletter have one


class Report(BaseModel):
    id: str
    title: str
    intro: str | None
    published_at: str
    papers: list[PaperDetail]


def database():
    """Open the database for one request. The path is read each time so tests can change it."""
    return queries.connect(ROOT / os.environ.get("RR_DATABASE_PATH", "data/published.db"))


@app.exception_handler(sqlite3.OperationalError)
def database_unavailable(request: Request, exc: sqlite3.OperationalError) -> JSONResponse:
    # 503 = "temporarily unavailable": monitoring sees a problem, users see no internals.
    return JSONResponse(status_code=503, content={"detail": "The database is not available."})


@app.get("/health")
def health() -> Health:
    """Is the database reachable, and when did the pipeline last fetch papers?"""
    with database() as conn:
        return Health(status="ok", **queries.status(conn))


@app.get("/papers")
def list_papers(
    topic: Annotated[str | None, Query(max_length=100, description="Words in the title, topic or abstract")] = None,
    from_date: Annotated[date | None, Query(description="YYYY-MM-DD")] = None,
    market_focus: Literal["EM", "DM", "Transversal"] | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[Paper]:
    """Search papers, newest first."""
    with database() as conn:
        return queries.search_papers(conn, topic, from_date.isoformat() if from_date else None,
                                     market_focus, limit)


@app.get("/papers/{paper_id}")
def read_paper(paper_id: str) -> PaperDetail:
    """One paper with its abstract and, if it was in a newsletter, its write-up."""
    with database() as conn:
        paper = queries.get_paper(conn, paper_id)
    if paper is None:
        raise HTTPException(status_code=404, detail="Paper not found")
    return paper


@app.get("/reports/latest")
def read_latest_report() -> Report:
    """The newest monthly newsletter."""
    with database() as conn:
        report = queries.latest_report(conn)
    if report is None:
        raise HTTPException(status_code=404, detail="No report has been published yet")
    return report
