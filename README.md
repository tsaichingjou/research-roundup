# The Research Roundup

[![CI/CD](https://github.com/tsaichingjou/research-roundup/actions/workflows/cicd.yml/badge.svg?branch=main)](https://github.com/tsaichingjou/research-roundup/actions/workflows/cicd.yml)

New economics research, collected, scored and explained automatically. A daily
data pipeline reads 58 sources (central banks, research institutions and top
journals), an LLM scores and classifies every paper, and a monthly newsletter
presents the 5–8 that matter most for markets. A web API and a **research agent**
answer questions about the collection.

**See it live:** [dashboard](https://tsaichingjou.github.io/research-roundup/) ·
[a newsletter issue](https://tsaichingjou.github.io/research-roundup/issues/2026-11.html) ·
[how papers are scored](https://tsaichingjou.github.io/research-roundup/#method)

| | |
|---|---|
| **Data pipeline** | Python, SQL (SQLite), RSS and REST APIs; two scheduled runs a day on GitHub Actions |
| **AI** | Google Gemini: structured output, tool use, model fallback, evaluation |
| **Service** | FastAPI, Pydantic, Docker |
| **Quality** | 117 automated tests, CI/CD, daily health checks, LLM regression checks |

## How it fits together

```mermaid
flowchart LR
    S["58 sources<br/>RSS · Crossref · OpenAlex"] --> P["Daily pipeline<br/>fetch · clean · de-duplicate<br/>recover missing abstracts"]
    P --> D[("SQLite")]
    D <--> L["Gemini<br/>score · classify · write up"]
    D --> W["Newsletter and dashboard<br/>GitHub Pages"]
    D --> F["FastAPI<br/>read-only"]
    F <--> A["Research agent<br/>tool use"]
    F --> U["You: /docs, /papers, /ask"]
```

## Try it

You need [Docker](https://www.docker.com/products/docker-desktop/). The database is in the
repository, so the API has real data from the first start:

```bash
git clone https://github.com/tsaichingjou/research-roundup.git
cd research-roundup
cp .env.example .env          # optional: a free Gemini API key, for /ask only
docker compose up --build
```

Open <http://localhost:8000/docs> to try every endpoint in the browser.

| Endpoint | Returns |
|---|---|
| `GET /papers?topic=inflation&market_focus=EM&sort=score` | Matching papers |
| `GET /papers/{id}` | One paper with its abstract and, if it was selected, its write-up |
| `GET /reports/latest` | The newest monthly newsletter |
| `GET /health` | Whether the database is reachable, and when papers were last fetched |
| `POST /ask` | An answer in plain language, with its sources and every step the agent took |

## The research agent

The pipeline is a fixed sequence of steps. The agent is not: the model decides what to look
up, reads the result, and decides again until it can answer.

```mermaid
flowchart LR
    Q["Question"] --> M["Gemini decides"]
    M -- "asks for a tool" --> T["Our code checks the arguments<br/>and runs a read-only query"]
    T -- "result" --> M
    M -- "answers" --> C["Citations checked:<br/>only papers the tools returned"]
    C --> A["Answer + sources + steps"]
```

A real run of `python main.py ask "Which recent papers study monetary policy in emerging
markets? Compare two of them."`:

```text
What the agent did
  1. search_papers(sort='newest', market_focus='EM', topic='monetary policy') -> 8 papers
  2. get_paper(paper_id='13e5f4c6ae8ad882') -> Unpacking Macroeconomic Impacts of Climate Events and ...
  3. get_paper(paper_id='f8efe11d7e07034b') -> The Role of Inflation Targeting in Placement of Household ...
```

- **It cannot change anything.** Three tools, fixed queries, a read-only connection. The model
  never writes SQL.
- **It cannot run away.** At most 6 model turns and 10 tool calls per question, and 30
  questions an hour.
- **It cannot cite a paper that does not exist.** An unknown citation is sent back once, then
  removed, and the answer is marked `grounded: false`.
- **It survives a busy model.** The next model takes over and starts the question again.

## Design decisions

- **Documented APIs and feeds, not scraping**, so the pipeline keeps working when websites change.
- **A cheap model for every paper, a stronger one for the few that matter.** Scoring about 700
  papers a month and writing 5–8 summaries stays within Gemini's free tier.
- **LLM output is checked, not trusted.** Two independent models agree on 96% of a sample of 105
  classifications (Cohen's κ 0.94). Every number in a write-up is looked for in the paper's
  text. A frozen benchmark is re-run whenever a prompt or model changes.
- **Runs can be repeated safely.** GitHub's free scheduler can be hours late or skip a run, so
  nothing depends on the clock: nothing is stored or published twice, and the next run catches up.
- **SQLite, stored in the repository.** One writer, a few thousand rows and no server to run or
  pay for. With several writers or much more data, this would move to PostgreSQL.
- **One image, two jobs.** The pipeline and the API share a Docker image that runs as an
  ordinary user and contains no data and no keys.
- **A broken version is never published.** Each change is tested and built, and the API in the
  new image must answer from the real database. Only then is it published, tagged with its
  commit, to `ghcr.io/tsaichingjou/research-roundup`.

## Known limits

- The agent's citations are checked automatically; its wording is not. A paper can be real and
  still be overstated, so an answer is a starting point for reading, not a replacement for it.
- 96% is agreement between two models, not accuracy against an expert's labels.
- Search matches words, not meaning.
- The *Journal of Political Economy* is only partly covered (its site blocks automated access),
  and *Brookings Papers* has returned nothing so far
  ([details](TECHNICAL.md#source-coverage)).
- The API runs locally or from the published image; it has no public address yet.

## Run the pipeline yourself

Python 3.11+ and a free [Gemini API key](https://aistudio.google.com/apikey):

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env               # paste the key into .env
python -m pytest -q                # no network or key needed
python main.py fetch               # about 700 papers, a few minutes
python main.py publish             # score, select, write up last month's issue, build the site
open site/index.html
```

To run it on a schedule in your own fork, see
[Deployment and scheduling](TECHNICAL.md#deployment-and-scheduling).

## Repository map

| Path | What it holds |
|---|---|
| `src/fetchers/`, `src/pipeline.py`, `src/enrich.py`, `src/storage.py` | Data pipeline: fetch, clean, recover abstracts, store |
| `src/analysis.py`, `src/prompts.py`, `src/llm.py` | LLM scoring, classification, selection and write-ups |
| `src/agent.py`, `src/queries.py` | The research agent and the read-only queries behind it |
| `api/` | The FastAPI service |
| `src/quality.py`, `src/health.py`, `evaluation/` | Quality checks, health alerts and evaluation reports |
| `src/site.py`, `templates/`, `docs/` | Newsletter and dashboard |
| `config/` | Sources, models, selection rules and agent limits |
| `.github/workflows/` | Scheduled pipeline, LLM regression check, CI/CD |
| `tests/` | Automated tests |

Full design notes, source by source: **[TECHNICAL.md](TECHNICAL.md)**.
