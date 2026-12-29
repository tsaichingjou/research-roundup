import sqlite3
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from api.main import app
from src import queries
from src.models import Paper
from src.storage import Storage

client = TestClient(app)
SEEN = datetime(2026, 11, 20, tzinfo=timezone.utc)


def _paper(n, title, published, abstract=""):
    return Paper(source_id="nber", source_name="NBER", title=title, url=f"https://example.org/{n}",
                 abstract=abstract, authors=["A. Author"], published=published, fetched_at=SEEN)


@pytest.fixture
def papers(tmp_path, monkeypatch):
    """A small database with three papers and one issue; the API is pointed at it."""
    path = tmp_path / "t.db"
    monkeypatch.setenv("RR_DATABASE_PATH", str(path))
    store = Storage(path)
    items = [_paper(1, "Inflation in Brazil", datetime(2026, 11, 10, tzinfo=timezone.utc)),
             _paper(2, "Bank lending", datetime(2026, 10, 1, tzinfo=timezone.utc), "It grew by 100% after inflation fell."),
             _paper(3, "Dated in the future", datetime(2027, 6, 1, tzinfo=timezone.utc))]
    store.save_papers(items)
    store.save_screening([{"uid": items[0].uid, "status": "scored", "score": 8, "market_focus": "EM",
                           "topic": "Monetary policy", "reason": "Relevant"}], model="m")
    store.save_analysis(items[0].uid, {"summary": "S", "key_takeaways": ["K1", "K2"], "relevance": "R",
                                       "market_focus": "EM", "market_focus_rationale": "Brazil"}, "m")
    store.save_issue({"id": "2026-11", "title": "November 2026", "intro": "Hello", "paper_uids": [items[0].uid],
                      "stats": {}, "published_at": "2026-12-05T00:00:00+00:00"})
    store.log_fetch("nber", "ok", 3, 3)
    return items


def titles(**params):
    response = client.get("/papers", params=params)
    assert response.status_code == 200
    return [p["title"] for p in response.json()]


def test_health(papers):
    body = client.get("/health").json()
    assert body["status"] == "ok" and body["papers"] == 3 and body["last_updated"]


def test_missing_database_is_503_without_details(tmp_path, monkeypatch):
    monkeypatch.setenv("RR_DATABASE_PATH", str(tmp_path / "none.db"))
    response = client.get("/health")
    assert response.status_code == 503 and "none.db" not in response.text
    assert not (tmp_path / "none.db").exists()      # reading must not create a database


def test_search_filters(papers):
    assert titles(topic="inflation") == ["Inflation in Brazil", "Bank lending"]     # title and abstract
    assert titles(topic="monetary") == ["Inflation in Brazil"]                      # topic label
    assert titles(market_focus="EM") == ["Inflation in Brazil"]
    assert titles(topic="inflation", from_date="2026-11-01") == ["Inflation in Brazil"]
    assert len(titles(limit=1)) == 1
    assert titles(sort="score")[0] == "Inflation in Brazil"                         # the only scored paper


def test_future_date_is_capped_at_the_day_first_seen(papers):
    first = client.get("/papers").json()[0]
    assert first["title"] == "Dated in the future" and first["date"] == "2026-11-20"


def test_search_text_is_data_not_sql(papers):
    assert titles(topic="' OR 1=1 --") == []
    assert titles(topic="100%") == ["Bank lending"]
    assert titles(topic="%") == ["Bank lending"]    # a literal percent sign, not "anything"


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"from_date": "yesterday"}, {"market_focus": "XX"}])
def test_bad_input_is_rejected(papers, params):
    assert client.get("/papers", params=params).status_code == 422


def test_one_paper(papers):
    body = client.get(f"/papers/{papers[0].uid}").json()
    assert body["write_up"]["key_takeaways"] == ["K1", "K2"] and body["score"] == 8
    assert client.get(f"/papers/{papers[1].uid}").json()["write_up"] is None
    assert client.get("/papers/unknown").status_code == 404


def test_latest_report(papers):
    body = client.get("/reports/latest").json()
    assert body["title"] == "November 2026" and [p["title"] for p in body["papers"]] == ["Inflation in Brazil"]


def test_no_report_yet(tmp_path, monkeypatch):
    monkeypatch.setenv("RR_DATABASE_PATH", str(tmp_path / "empty.db"))
    Storage(tmp_path / "empty.db")
    assert client.get("/reports/latest").status_code == 404


def test_connection_cannot_write(papers, tmp_path):
    with queries.connect(tmp_path / "t.db") as conn, pytest.raises(sqlite3.OperationalError, match="readonly"):
        conn.execute("DELETE FROM papers")
