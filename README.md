# Revenue Ops AI

An AI-assisted revenue operations application for researching prospective companies, storing lead intelligence, and drafting personalized outreach.

## Current architecture

- **API:** FastAPI, with versioned routes under `/api/v1`.
- **Persistence:** PostgreSQL through SQLAlchemy's async ORM.
- **Schema management:** Alembic migrations.
- **Research and generation:** OpenAI-compatible client configured for Groq, plus Serper web search.
- **Dashboard:** Streamlit frontend in `frontend/main.py`.
- **Runtime:** Docker Compose for the API, dashboard, and PostgreSQL.

### Request flow

1. The dashboard submits a company and industry to `POST /api/v1/research/`.
2. The research service runs three targeted Serper searches concurrently.
3. Search records retain category, title, URL, snippet, provider publication date when available, and retrieval timestamp.
4. The synthesis step receives only successfully retrieved evidence. If every search fails, the request stops rather than asking the model to rely on internal knowledge.
5. The lead repository stores both the generated dossier and structured source records in PostgreSQL.
6. The dashboard loads leads from `GET /api/v1/leads/`.
7. A user can request an outreach draft through `POST /api/v1/outreach/{lead_id}/generate-email`.

Search requests use a configurable timeout and bounded exponential-backoff retries. Partial search failure is tolerated when at least one query returns usable evidence; complete search failure is reported as an upstream error.

Dynamic research planning, iterative evidence sufficiency checks, claim-level citation validation, and privacy-conscious LangSmith observability are implemented. Stage 4 adds a versioned offline benchmark with adversarial synthetic fixtures and two human-reviewed public-source cases based on official Microsoft and NVIDIA investor-relations releases. The public-source cases retain source provenance and reviewer notes and are included in canonical benchmark version 1.2.0. Run the full benchmark with `uv run python -m app.evaluation`. See [Research evaluation](docs/research-evaluation.md) for metrics, benchmark format, usage, and limitations.

Stage 5 is in implementation on `feature/stage-5-agent-orchestration`. Durable run persistence and the PostgreSQL queue/worker foundation are locally verified, including lease fencing, heartbeat renewal, and bounded retries. The initial LangGraph workflow core is locally verified, with typed serializable state, conditional insufficient-evidence routing, a three-opportunity limit, and injected generation/validation collaborators. Deterministic opportunity and draft-claim provenance validators are implemented and locally verified. Side-effect-free LLM generation adapters for opportunity candidates and claim-attributed outreach drafts are implemented on the feature branch and await local verification. API endpoints, dashboard review controls, and end-to-end integration remain outstanding. See the [agent orchestration design](docs/stage-5-agent-orchestration.md) for scope, safety boundaries, and acceptance criteria.

## Requirements

- Python 3.11+
- PostgreSQL 15+
- [uv](https://docs.astral.sh/uv/)
- A Groq API key
- A Serper API key

## Local setup (Windows PowerShell)

From the repository root:

```powershell
uv sync
Copy-Item .env.example .env
```

Edit `.env` and provide valid credentials and a local PostgreSQL database URL. Create the database before running migrations.

```env
DATABASE_URL=postgresql+asyncpg://postgres:your_password@localhost:5432/revops_ai
GROQ_API_KEY=your_groq_api_key
MODEL_NAME=openai/gpt-oss-120b
SERPER_API_KEY=your_serper_api_key
DB_ECHO=false
LOG_LEVEL=INFO
RESEARCH_TIMEOUT_SECONDS=10
RESEARCH_MAX_RETRIES=2
RESEARCH_RETRY_BASE_DELAY=0.5
```

Apply the database schema using Alembic:

```powershell
uv run alembic upgrade head
```

Start the API in one PowerShell window:

```powershell
uv run uvicorn app.main:app --reload
```

Start the dashboard in another:

```powershell
uv run streamlit run frontend/main.py
```

Open:
- API docs: http://localhost:8000/docs
- Liveness: http://localhost:8000/health
- Readiness: http://localhost:8000/health/ready
- Dashboard: http://localhost:8501

## Docker Compose

Set the provider API keys in `.env`, then run:

```powershell
docker compose up --build
```

The Compose configuration supplies the database URL for the backend service. Apply migrations inside the backend container before using the API:

```powershell
docker compose exec backend uv run alembic upgrade head
```

## Tests

The test suite uses Python's standard-library `unittest` runner:

```powershell
uv run python -m unittest discover -s tests -t . -v
```

Tests use placeholder environment values and do not require live Groq, Serper, or PostgreSQL services.

## Health checks

- `GET /health` is a liveness check. It confirms that the API process is responding.
- `GET /health/ready` executes a lightweight database query and returns HTTP 503 when PostgreSQL is unavailable.

The application does not create or mutate database tables during startup. Keep schema changes in Alembic migrations and apply them explicitly with `alembic upgrade head`.

## Environment variables

| Variable | Required | Purpose |
|---|---:|---|
| `DATABASE_URL` | Yes | Async SQLAlchemy PostgreSQL URL; use `postgresql+asyncpg://...` |
| `GROQ_API_KEY` | Yes | LLM provider credential |
| `SERPER_API_KEY` | Yes | Serper web search credential |
| `MODEL_NAME` | No | Model identifier; defaults to `openai/gpt-oss-120b` |
| `DB_ECHO` | No | Enable SQLAlchemy SQL logging; defaults to `false` |
| `LOG_LEVEL` | No | Application log level; defaults to `INFO` |
| `RESEARCH_TIMEOUT_SECONDS` | No | Per-request search timeout; defaults to `10` |
| `RESEARCH_MAX_RETRIES` | No | Number of retries for transient search failures; defaults to `2` |
| `RESEARCH_RETRY_BASE_DELAY` | No | Base delay in seconds for exponential backoff; defaults to `0.5` |

Never commit a populated `.env` file or API credentials.
