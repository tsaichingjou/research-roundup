"""The agent is tested with a scripted model: each test decides what the "LLM" says,
and checks what our code does with it. No network, no API key, same result every time."""

import copy
import json

import pytest
from fastapi.testclient import TestClient

from api import main as api
from src import agent, llm
from tests.test_api import papers  # noqa: F401 (fixture: a small database)

CFG = {"max_steps": 4, "max_tool_calls": 3}


def call(name, _id=None, **args):
    return {"functionCall": {"name": name, "args": args, **({"id": _id} if _id else {})}, "thoughtSignature": "SIG"}


class ScriptedModel:
    """Plays back prepared messages and records what it was sent."""
    model, usage = "fake", {"fake": {"requests": 1, "input": 10, "output": 5}}

    def __init__(self, *script):
        self.script, self.sent = list(script), []

    def generate_content(self, contents, system, tools, allow_tools=True):
        self.sent.append({"contents": copy.deepcopy(contents), "system": system, "allow_tools": allow_tools})
        nxt = self.script.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return {"role": "model", "parts": [{"text": nxt}] if isinstance(nxt, str) else nxt}


@pytest.fixture
def ask(papers, tmp_path):  # noqa: F811
    return lambda model, cfg=CFG: agent.ask("What is new on inflation?", tmp_path / "t.db", client=model, cfg=cfg)


def test_search_read_answer(ask, papers):  # noqa: F811
    uid = papers[0].uid
    model = ScriptedModel([call("search_papers", "c1", topic="inflation")], [call("get_paper", "c2", paper_id=uid)],
                          f"Brazil is studied [{uid}].")
    res = ask(model)
    assert res["answer"] == "Brazil is studied [1]." and res["grounded"]
    assert res["sources"][0]["title"] == "Inflation in Brazil"
    assert [(c["tool"], c["result"]) for c in res["tool_calls"]] == [
        ("search_papers", "2 papers"), ("get_paper", "Inflation in Brazil")]
    assert res["tokens"] == 15
    # the model's message goes back unchanged (signature included), then our result with its id
    sent = model.sent[1]["contents"]
    assert sent[1]["parts"][0]["thoughtSignature"] == "SIG"
    reply = sent[2]["parts"][0]["functionResponse"]
    assert reply["id"] == "c1" and len(reply["response"]["papers"]) == 2
    json.dumps(sent)        # everything sent must be JSON


def test_several_calls_in_one_turn(ask):
    model = ScriptedModel([call("search_papers", "a", topic="inflation"), call("get_latest_report", "b")], "Done.")
    assert len(ask(model)["tool_calls"]) == 2
    assert [p["functionResponse"]["id"] for p in model.sent[1]["contents"][2]["parts"]] == ["a", "b"]


@pytest.mark.parametrize("bad, message", [
    (call("delete_papers"), "Unknown tool"),
    (call("search_papers", limit=5000), "limit"),
    (call("search_papers", sql="DROP TABLE papers"), "sql"),
    (call("get_paper", paper_id="x' OR 1=1"), "paper_id"),
    (call("get_paper", paper_id="0" * 16), "No paper has this id")])
def test_a_bad_call_is_explained_to_the_model(ask, bad, message):
    model = ScriptedModel([bad], "Sorry, nothing found.")
    assert message in ask(model)["tool_calls"][0]["result"]
    assert "error" in model.sent[1]["contents"][2]["parts"][0]["functionResponse"]["response"]


def test_an_invented_source_is_sent_back_then_removed(ask, papers):  # noqa: F811
    fake, uid = "f" * 16, papers[0].uid
    fixed = ScriptedModel([call("search_papers")], f"A [{fake}].", f"B [{uid}].")
    res = ask(fixed)
    assert res["answer"] == "B [1]." and res["grounded"]
    assert fake in fixed.sent[2]["contents"][-1]["parts"][0]["text"]

    stubborn = ask(ScriptedModel([call("search_papers")], f"A [{fake}].", f"A [{fake}], B [{uid}, {fake}]."))
    assert stubborn["answer"] == "A, B [1]." and not stubborn["grounded"] and len(stubborn["sources"]) == 1


def test_it_cannot_loop_for_ever(ask):
    search = [call("search_papers", topic="inflation")]
    model = ScriptedModel(search, search, search, "Best I can say.")
    assert ask(model)["answer"] == "Best I can say."
    assert [s["allow_tools"] for s in model.sent] == [True, True, True, False]


def test_tool_calls_are_limited(ask):
    res = ask(ScriptedModel([call("search_papers")] * 5, "Done."))
    assert ["Tool limit" in c["result"] for c in res["tool_calls"]] == [False] * 3 + [True] * 2


def test_a_new_model_starts_the_conversation_again(ask):
    model = ScriptedModel([call("search_papers")], llm.ModelChanged("busy"), [call("get_latest_report")], "Done.")
    res = ask(model)
    assert [c["tool"] for c in res["tool_calls"]] == ["get_latest_report"]
    assert len(model.sent[2]["contents"]) == 1      # nothing from the first model is carried over


class Reply:
    headers = {}

    def __init__(self, status, payload):
        self.status_code, self.payload, self.text = status, payload, json.dumps(payload)

    def json(self):
        return self.payload


def test_gemini_request_and_fallback(monkeypatch):
    message = {"role": "model", "parts": [call("get_latest_report", "x")]}
    replies = [Reply(404, {"error": "model not found"}),
               Reply(200, {"candidates": [{"content": message}], "usageMetadata": {"promptTokenCount": 7}})]
    posts = []
    monkeypatch.setattr(llm.requests, "post", lambda url, **kw: posts.append((url, kw["json"])) or replies.pop(0))
    client = llm.GeminiClient(["one", "two"], api_key="k", min_interval_seconds=0)
    contents = [{"role": "user", "parts": [{"text": "hi"}]}]
    with pytest.raises(llm.ModelChanged):
        client.generate_content(contents, "sys", agent.DECLARATIONS)
    assert client.generate_content(contents, "sys", agent.DECLARATIONS, allow_tools=False) == message
    url, body = posts[1]
    assert "/two:" in url and body["toolConfig"]["functionCallingConfig"]["mode"] == "NONE"
    assert {d["name"] for d in body["tools"][0]["functionDeclarations"]} == set(agent.TOOLS)
    assert client.usage["two"]["input"] == 7


def test_declarations_match_the_checked_arguments():
    for d in agent.DECLARATIONS:
        assert set(d["parameters"]["properties"]) == set(agent.TOOLS[d["name"]][0].model_fields)


# --- POST /ask ------------------------------------------------------------------------------
@pytest.fixture
def client(papers, monkeypatch):  # noqa: F811
    monkeypatch.setattr(api, "_asked", api.deque())
    return TestClient(api.app)


def test_ask_endpoint(client, papers, monkeypatch):  # noqa: F811
    model = ScriptedModel([call("search_papers", topic="inflation")], f"See [{papers[0].uid}].")
    monkeypatch.setattr(agent, "GeminiClient", lambda *a, **k: model)
    body = client.post("/ask", json={"question": "Inflation?"}).json()
    assert body["answer"] == "See [1]." and body["sources"][0]["number"] == 1
    assert client.post("/ask", json={"question": ""}).status_code == 422


def test_ask_without_a_key(client, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    response = client.post("/ask", json={"question": "Inflation?"})
    assert response.status_code == 503 and "not configured" in response.json()["detail"]
    assert client.get("/health").status_code == 200     # the rest of the API still works


def test_ask_is_rate_limited(client, monkeypatch):
    monkeypatch.setattr(api, "ASK_PER_HOUR", 1)
    monkeypatch.setattr(agent, "GeminiClient", lambda *a, **k: ScriptedModel("Hello."))
    assert client.post("/ask", json={"question": "Hello?"}).status_code == 200
    assert client.post("/ask", json={"question": "Hello?"}).status_code == 429


def test_citations_in_a_chinese_answer():
    a, b = "a" * 16, "b" * 16
    seen = {i: {"id": i, "title": "T", "source": "S", "url": "U"} for i in (a, b)}
    text, sources = agent._number_sources(f"\u901a\u81a8\u3010{a}\u3001{b}\u3011\u3002", seen)
    assert text == "\u901a\u81a8 [1][2]\u3002" and len(sources) == 2
