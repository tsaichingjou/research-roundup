"""Read-only questions to the database, used by the API and the agent.

Storage (src/storage.py) belongs to the pipeline: opening it creates tables and
runs migrations. A service that only answers questions must not change anything,
so the connections here are opened in SQLite's read-only mode: a write fails.
User input always goes in as a `?` parameter, never into the SQL text itself.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

# Some journals date a paper by a future issue (a 2027 issue seen in 2026). Sorting on
# that would keep such papers on top for months, so a paper never counts as newer than
# the day it was first seen. Papers without a publication date use that day too.
PAPER_DATE = "MIN(substr(COALESCE(p.published, p.fetched_at), 1, 10), substr(p.fetched_at, 1, 10))"

PAPER_COLUMNS = f"""p.uid AS id, p.title, p.source_name AS source, p.url, p.authors,
    {PAPER_DATE} AS date, s.score, s.market_focus, s.topic"""


@contextmanager
def connect(db_path: str | Path):
    """A read-only connection. Raises sqlite3.OperationalError if the file is missing."""
    conn = sqlite3.connect(f"{Path(db_path).resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def _paper(row: sqlite3.Row) -> dict:
    return {**dict(row), "authors": json.loads(row["authors"] or "[]")}


def status(conn: sqlite3.Connection) -> dict:
    papers = conn.execute("SELECT COUNT(*) FROM papers").fetchone()[0]
    last = conn.execute("SELECT MAX(run_at) FROM fetch_log WHERE status = 'ok'").fetchone()[0]
    return {"papers": papers, "last_updated": last}


def search_papers(conn: sqlite3.Connection, topic: str | None = None, from_date: str | None = None,
                  market_focus: str | None = None, limit: int = 20,
                  sort: str = "newest") -> list[dict]:
    """`sort` is "newest" or "score" (most relevant first). `topic` is looked for in the title, the topic label and the abstract."""
    where, params = [], []
    if topic:
        # % and _ are wildcards in LIKE: escape them so they are searched for literally.
        text = topic.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        where.append("(p.title LIKE ? ESCAPE '\\' OR s.topic LIKE ? ESCAPE '\\' OR p.abstract LIKE ? ESCAPE '\\')")
        params += [f"%{text}%"] * 3
    if from_date:
        where.append(f"{PAPER_DATE} >= ?")
        params.append(from_date)
    if market_focus:
        where.append("s.market_focus = ?")
        params.append(market_focus)
    order = {"newest": "date DESC, s.score DESC", "score": "s.score DESC, date DESC"}[sort]
    sql = f"""SELECT {PAPER_COLUMNS} FROM papers p LEFT JOIN screening s ON s.uid = p.uid
              {'WHERE ' + ' AND '.join(where) if where else ''}
              ORDER BY {order}, p.uid LIMIT ?"""
    return [_paper(r) for r in conn.execute(sql, (*params, limit))]


def get_paper(conn: sqlite3.Connection, paper_id: str) -> dict | None:
    """One paper with its abstract and, if it was in a newsletter, its write-up."""
    row = conn.execute(f"""SELECT {PAPER_COLUMNS}, p.abstract, s.reason AS score_reason, a.payload
                           FROM papers p LEFT JOIN screening s ON s.uid = p.uid
                           LEFT JOIN analysis a ON a.uid = p.uid WHERE p.uid = ?""", (paper_id,)).fetchone()
    if row is None:
        return None
    paper = _paper(row)
    payload = paper.pop("payload")
    paper["write_up"] = json.loads(payload) if payload else None
    return paper


def latest_report(conn: sqlite3.Connection) -> dict | None:
    """The newest published issue with its papers, in newsletter order."""
    issue = conn.execute("SELECT id, title, intro, published_at, paper_uids FROM issues "
                         "ORDER BY id DESC LIMIT 1").fetchone()
    if issue is None:
        return None
    report = dict(issue)
    papers = [get_paper(conn, uid) for uid in json.loads(report.pop("paper_uids"))]
    report["papers"] = [p for p in papers if p]
    return report
