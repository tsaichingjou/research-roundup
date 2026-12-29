"""The Research Roundup API: the paper database as a read-only web service.

    uvicorn api.main:app --reload      then open http://localhost:8000/docs
"""

from __future__ import annotations

import logging
import os
import sqlite3
import threading
import time
from collections import deque
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from src import agent, queries
from src.env import load_dotenv
from src.llm import LLMAuthError, LLMError

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")      # GEMINI_API_KEY, needed by /ask only
log = logging.getLogger("uvicorn.error")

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


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=500,
                          examples=["Which recent papers study monetary policy in emerging markets?"])


class Source(BaseModel):
    number: int                 # the [1], [2]... in the answer
    id: str
    title: str
    source: str
    url: str


class ToolCall(BaseModel):
    tool: str
    arguments: dict
    result: str                 # e.g. "5 papers", or the error the agent was given


class Answer(BaseModel):
    answer: str
    sources: list[Source]
    grounded: bool              # False if the agent cited a paper it never looked up
    tool_calls: list[ToolCall]  # what the agent decided to do, in order
    model: str
    tokens: int


def database_path() -> Path:
    """Read for each request so tests can change it."""
    return ROOT / os.environ.get("RR_DATABASE_PATH", "data/published.db")


def database():
    return queries.connect(database_path())


# /ask costs LLM quota, so it is limited for all callers together. Kept in memory:
# enough for one container; several would need a shared store such as Redis.
ASK_PER_HOUR = 30
_asked: deque[float] = deque()
_asked_lock = threading.Lock()


def check_ask_limit() -> None:
    now = time.monotonic()
    with _asked_lock:
        while _asked and now - _asked[0] > 3600:
            _asked.popleft()
        if len(_asked) >= ASK_PER_HOUR:
            raise HTTPException(status_code=429, detail="Too many questions this hour. Try again later.")
        _asked.append(now)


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
    sort: Literal["newest", "score"] = "newest",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[Paper]:
    """Search papers, newest or highest relevance score first."""
    with database() as conn:
        return queries.search_papers(conn, topic, from_date.isoformat() if from_date else None,
                                     market_focus, limit, sort)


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


@app.post("/ask")
def ask(body: Question) -> Answer:
    """Ask a question in plain language. An LLM agent decides which searches to run,
    reads the results and answers with its sources."""
    check_ask_limit()
    try:
        return agent.ask(body.question, database_path())
    except LLMAuthError:
        log.exception("/ask: Gemini API key missing or rejected")
        raise HTTPException(status_code=503, detail="The agent is not configured (GEMINI_API_KEY).")
    except LLMError:
        log.exception("/ask: the LLM failed")
        raise HTTPException(status_code=503, detail="The language model is not available. Try again later.")
