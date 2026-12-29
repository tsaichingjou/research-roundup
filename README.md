# The Research Roundup

[![CI/CD](https://github.com/tsaichingjou/research-roundup/actions/workflows/cicd.yml/badge.svg?branch=main)](https://github.com/tsaichingjou/research-roundup/actions/workflows/cicd.yml)

An automated Python agent that monitors new economics research from leading
journals, central banks and research institutions, and produces a monthly
email-ready HTML newsletter of 5–8 curated papers, each with a summary, key
takeaways, why it matters for markets, and an EM / DM / Transversal
classification with its rationale.

**Live links**

- Interactive dashboard: <https://tsaichingjou.github.io/research-roundup/>
- Latest newsletter (October 2026): <https://tsaichingjou.github.io/research-roundup/issues/2026-10.html>
  (every issue is at `issues/YYYY-MM.html`, and the dashboard links to each)
- How the scores, labels and selection work: <https://tsaichingjou.github.io/research-roundup/#method>

Full design notes, source by source, are in **[TECHNICAL.md](TECHNICAL.md)**.

**Deliverables at a glance**

| The brief asks for | Where it is |
|---|---|
| Fully automated Python application | `main.py` and `src/`, run by GitHub Actions (`.github/workflows/pipeline.yml`): daily screening, monthly issue, catch-up |
| Responsive, email-ready HTML newsletter, published monthly | [`issues/2026-10.html`](https://tsaichingjou.github.io/research-roundup/issues/2026-10.html) (source in `templates/newsletter.html.j2`) |
| Supporting documentation | This README and [TECHNICAL.md](TECHNICAL.md) |
| Source configuration | `config/sources.yaml` (journals, NBER, IMF, BIS, Feds) and `config/institutions.yaml` (central banks) |
| Data pipeline | `src/fetchers/`, `src/pipeline.py`, `src/enrich.py`, `src/storage.py` |
| Analysis module | `src/analysis.py` and `src/prompts.py` (scoring, EM / DM / Transversal, selection, write-ups) |
| Sample output demonstrating quality and reliability | The October 2026 issue (also in the repository at `docs/issues/2026-10.html`), its [quality report](https://github.com/tsaichingjou/research-roundup/issues/1), the classification check in `evaluation/report.txt`, and 117 automated tests |

## How it works

```mermaid
flowchart TB
    subgraph S["1 · Collect (every day)"]
        direction LR
        A["58 sources<br/>journals · NBER · BPEA · IMF · BIS<br/>Fed Board + 12 Feds · G10 and European central banks"]
        B["Fetch<br/>RSS · Crossref API · OpenAlex API"]
        C[("SQLite database<br/>de-duplicated")]
        D["Missing abstract?<br/>OpenAlex → publisher page →<br/>paper's own text"]
        A --> B --> C --> D
    end
    subgraph T["2 · Screen (every day, Gemini lite)"]
        direction LR
        E["Relevance score 0–10<br/>+ EM / DM / Transversal<br/>from title, source, abstract"]
        F["No abstract anywhere:<br/>labelled from title,<br/>not scored, not selectable"]
    end
    subgraph U["3 · Write up (4th) and publish (5th of each month)"]
        direction LR
        G["Select 5–8 papers<br/>score ≥ 6 · at most 2 per source<br/>EM guard"]
        H["Write-ups, Gemini flash<br/>full text where open<br/>numbers checked against the text"]
        I["Email-ready newsletter<br/>+ dashboard on GitHub Pages"]
        G --> H --> I
    end
    D --> E
    D -.-> F
    E --> G
    Q["Quality checks<br/>benchmark re-run on any change ·<br/>monthly health report as a GitHub issue"]
    E -.-> Q
    H -.-> Q
```

Everything runs on GitHub Actions with no server: screening twice a day, write-ups
drafted on the 4th, the issue on the 5th (each issue covers one calendar month), and a catch-up that
remakes an issue that GitHub delayed or skipped. GitHub's free scheduler starts
runs hours late (7–8 hours in the first week), so the design never relies on
punctuality: runs are repeatable, and a late or skipped one is covered by the
next ([details](TECHNICAL.md#deployment-and-scheduling)).

## Highlights

- **Every source in the brief, 58 in all**: the five top journals, NBER, BPEA,
  the IMF and the BIS, the Federal Reserve Board and the 12 regional Feds, the
  G10 central banks and the ECB, and 25 European national central banks. They
  are read through stable, documented channels rather than scraping: RSS feeds
  (NBER, BIS, the Feds via Fed in Print), the Crossref API (journals and the IMF,
  by ISSN) and the OpenAlex API (central banks by institution, BPEA, and missing
  abstracts).
- **Google Gemini, two models for two jobs**: a fast, cheap model
  (`gemini-3.5-flash-lite`) scores and classifies every paper; a stronger one
  (`gemini-3.6-flash`) writes up only the 5–8 selected papers. Each falls back
  to another model when overloaded, every output records which model made it,
  and a month runs inside the free tier.
- **Scored and classified from the abstract**: each paper gets a relevance
  score (0–10) and an EM / DM / Transversal label from its title, source and
  abstract. Where the source gives no abstract, one is looked for in three
  places (OpenAlex, the publisher's page, the opening of the paper's own text).
  Papers with none anywhere are labelled from their title only, are not scored,
  and can never be among the papers chosen for the newsletter.
- **Write-ups from the full text**: the selected papers are written up from
  their open PDF or web page where one exists, so the key takeaways quote actual
  estimates; otherwise from the abstract, and each entry says which.
- **Classification checked, not assumed**: two independent models agree on
  96% of a stratified sample of 105 papers (Cohen's κ 0.94, EM 35/35); the
  disagreements are listed for human review ([details](TECHNICAL.md#evaluating-the-classification)).
- **Alerts only when a person is needed**: a daily health check opens a GitHub
  issue (emailed to the owner) if the API key fails, papers stay unscored for
  two days, a source fails three runs in a row, or an issue is still not right
  after the catch-up; it closes the issue itself once the problem is gone.
- **LLM quality kept up over time, automatically**: a frozen benchmark is
  re-run whenever the prompt or the models change, every number in a write-up
  is checked against the paper's text, and each issue gets a health report in
  English, posted as a GitHub issue that GitHub emails to the owner ([details](TECHNICAL.md#keeping-llm-quality-up)).
- **Runs itself**: GitHub Actions fetches and scores new papers twice a day,
  drafts the write-ups on the 4th and publishes the issue on the morning of the
  5th, with a catch-up that remakes an issue missed
  or delayed by GitHub, or written while the preferred model was overloaded.
- **A calendar month per issue, nothing lost**: the October issue covers
  1–31 October and closes on 5 November, so papers indexed a few days late make
  their own month; anything later joins the next issue as a late arrival.
- **Honest about gaps**: JPE is only partly covered (its site blocks automated access and its
  Crossref records carry no abstracts) and BPEA
  has returned no papers so far; both are documented in the
  [technical notes](TECHNICAL.md#source-coverage), as are the limits of the
  agreement check.
- **A dashboard for readers without context**: the newsletter, every paper
  of each period with filters, source coverage by market focus, and a "How it
  works" page explaining the scores, labels and rules.

## Run it

**On your own machine** (Python 3.11+, a free [Gemini API key](https://aistudio.google.com/apikey)):

```bash
git clone https://github.com/tsaichingjou/research-roundup.git
cd research-roundup
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # paste the Gemini API key into .env
python main.py fetch               # ~700 papers from the 58 sources, a few minutes
python main.py publish             # score, select, write up last month's issue, build the site
open site/index.html               # the dashboard (Windows: start site\index.html)
```

A first run makes roughly 70–90 Gemini calls, within the free tier.
The 117 tests run without network access or API keys:
`pip install -r requirements-dev.txt && python -m pytest -q`.

**The API**: `docker compose up --build`, then open <http://localhost:8000/docs> to try
every endpoint in the browser. It reads the published database and cannot change it.

| Endpoint | Returns |
|---|---|
| `GET /health` | Whether the database is reachable, and when papers were last fetched |
| `GET /papers?topic=inflation&from_date=2026-12-01&market_focus=EM&limit=20` | Matching papers, newest first |
| `GET /papers/{id}` | One paper with its abstract and, if selected, its write-up |
| `GET /reports/latest` | The newest monthly newsletter |
| `POST /ask` | An answer to a question in plain language, with sources and every step the agent took |

**The research agent** (`POST /ask`, or `python main.py ask "Which recent papers study monetary
policy in emerging markets?"`) needs `GEMINI_API_KEY` in `.env`. The monthly pipeline is a fixed
sequence of steps; here the model decides them:

```mermaid
flowchart LR
    Q["Question"] --> M["Gemini decides"]
    M -- "asks for a tool" --> T["Our code checks the arguments<br/>and runs a read-only query"]
    T -- "result" --> M
    M -- "answers" --> C["Citations checked:<br/>only papers the tools returned"]
    C --> A["Answer + sources + steps"]
```

- **Three tools**: `search_papers`, `get_paper`, `get_latest_report`. The model never writes SQL.
- **Limits**: 6 model turns and 10 tool calls per question, 30 questions an hour.
- **No invented sources**: an answer citing a paper no tool returned is sent back once; a
  citation that is still unknown is removed and the answer is marked `grounded: false`.

**The published image**: every change merged into `main` is tested, built, started once to
check that it answers, and published to GitHub's registry for Intel and ARM machines:
`docker pull ghcr.io/tsaichingjou/research-roundup:latest`.

**With Docker** (no Python set-up needed): the image holds the code and its
dependencies; the database, the built site and the API key stay outside it.

```bash
docker build -t research-roundup .
docker run --rm -v "$PWD/data:/app/data" -e RR_DATABASE_PATH=data/published.db \
  research-roundup show --limit 5                      # read the published database
docker run --rm --env-file .env -v "$PWD/data:/app/data" -v "$PWD/site:/app/site" \
  research-roundup publish                             # any main.py command works the same way
```

**Deployed, as here** (GitHub Actions + GitHub Pages): fork the repository, add
the secret `GEMINI_API_KEY` under *Settings → Secrets and variables → Actions*,
set *Settings → Pages → Source* to *GitHub Actions*, and start the *Research
Roundup pipeline* workflow once from the Actions tab. After that it runs on its
own. Schedules, run modes and every command are in
[TECHNICAL.md](TECHNICAL.md#deployment-and-scheduling).

## Key design decisions

- **Documented APIs and feeds, not scraping**, so the agent keeps working when
  sites change; the price is two gaps, JPE (abstracts only on a site that blocks automated access) and BPEA (not
  yet in OpenAlex), both [documented](TECHNICAL.md#source-coverage).
- **A cheap model for every paper, a stronger one for the few that matter**:
  scoring ~700 papers a month and writing 5–8 careful summaries stays within
  Gemini's free tier.
- **Abstracts for scoring, full text for writing**: the brief's rule (titles and
  abstracts) decides what is chosen; the write-ups read the open full text so
  the takeaways can quote actual estimates.
- **Fallbacks per paper, not per source**: a source is not dropped because some
  of its feed lacks abstracts; [the table](TECHNICAL.md#source-coverage) shows
  which sources needed which fallback.
- **Rules a reader can check**: selection thresholds, the scoring scale and the
  market-focus definitions are in config files and on the dashboard's "How it
  works" page, not hidden in code.

## Repository map

| Path | What it holds |
|---|---|
| `main.py` | Command-line entry point: `fetch`, `screen`, `publish`, `build` and the evaluation commands |
| `src/` | The agent: `fetchers/` (RSS, Crossref, OpenAlex), `enrich.py` and `fulltext.py` (abstracts and full text), `analysis.py` (scoring, selection, write-ups), `quality.py` (LLM quality checks), `site.py` (newsletter and dashboard) |
| `api/` | The read-only web API (FastAPI); its SQL is in `src/queries.py` |
| `src/agent.py` | The research agent: tools, loop, limits and citation check |
| `config/` | Sources, central banks, models, selection rules and site settings |
| `templates/` | Newsletter and dashboard design |
| `docs/` | The built website, as published on GitHub Pages |
| `data/published.db` | The database behind the live site |
| `evaluation/` | Classification agreement report, benchmark and monthly quality reports |
| `.github/workflows/` | Daily and monthly runs, regression check, CI/CD (test, build, publish the image) |
| `tests/` | 117 automated tests |
