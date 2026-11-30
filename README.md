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
2. The research service performs web searches and asks the configured language model to synthesize a company dossier.
3. The lead repository stores the research in PostgreSQL.
4. The dashboard loads leads from `GET /api/v1/leads/`.
5. A user can request an outreach draft through `POST /api/v1/outreach/{lead_id}/generate-email`.

The research workflow is currently a predefined search-and-synthesis pipeline. Dynamic agent planning, evidence-level citations, evaluation, and human approval are planned future stages.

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
MODEL_NAME=llama-3.3-70b-versatile
SERPER_API_KEY=your_serper_api_key
DB_ECHO=false
LOG_LEVEL=INFO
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

The baseline test suite uses Python's standard-library `unittest` runner:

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
| `SERPER_API_KEY` | Yes | Web search credential |
| `MODEL_NAME` | No | Model identifier; defaults to `llama-3.3-70b-versatile` |
| `DB_ECHO` | No | Enable SQLAlchemy SQL logging; defaults to `false` |
| `LOG_LEVEL` | No | Application log level; defaults to `INFO` |

Never commit a populated `.env` file or API credentials.
