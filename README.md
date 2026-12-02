# Revenue Ops AI

An evidence-led revenue intelligence workspace that turns public company signals into structured research and human-reviewed outreach drafts.

**Built with:** React · TypeScript · Vite · Python · FastAPI · PostgreSQL · LangGraph · Groq-compatible LLM API · Serper · LangSmith

> This is a portfolio engineering project. It demonstrates a bounded AI workflow with source provenance, deterministic guardrails, durable execution, and a human review point. It is not an autonomous sales agent: it does not send email or write to a CRM.

## Product

The React workspace has three practical areas:

- **Overview** — an editorial operations view of researched companies, workflow activity and pending decisions.
- **Lead research** — inspect a company dossier and its source register, generate a conventional draft, or queue the evidence-backed agent workflow.
- **Agent runs** — follow execution, inspect accepted and rejected opportunity hypotheses, review the draft and validation findings, then record an approval or rejection.

The interface uses a restrained, editorial B2B visual system. Evidence, workflow state and review decisions take priority over decorative AI effects.

## Workflow

```mermaid
flowchart TD
    A[Research a company] --> B[Search and synthesize public evidence]
    B --> C[Persist dossier and source records]
    C --> D[Queue agent run]
    D --> E[PostgreSQL queue and worker]
    E --> F[Bounded LangGraph workflow]
    F --> G[Audit evidence]
    G --> H[Generate opportunity hypotheses]
    H --> I[Deterministic validation]
    I --> J{Any supported opportunity?}
    J -- No --> K[Persist insufficient-evidence result]
    J -- Yes --> L[Generate outreach draft]
    L --> M[Validate draft claims]
    M --> N[Await human review]
    K --> N
    N --> O[Approve or reject]
```

1. Research uses targeted web search and stores a dossier plus structured source records.
2. Starting an agent run captures an immutable snapshot of that research.
3. A separate worker claims the durable PostgreSQL job and executes a finite LangGraph workflow.
4. The workflow audits evidence, proposes up to three opportunities, validates factual triggers, and only drafts outreach when an opportunity is accepted.
5. The run pauses for human review. Approval records a decision only; it never sends an email.

If the evidence is weak, stale, malformed, or does not support an opportunity, the workflow can finish with `insufficient_evidence` and no draft. That is an intentional safe outcome, not a generation failure.

## Architecture

| Layer | Responsibility |
|---|---|
| React + TypeScript | Responsive workspace, company dossiers, evidence inspection, run review and decisions |
| Clerk + FastAPI | Google OAuth, signed session verification, and protected versioned API endpoints |
| LangGraph | Bounded, typed orchestration of the sales workflow |
| Agent services | LLM generation adapters and deterministic evidence validators |
| PostgreSQL / SQLAlchemy | Workspace-owned leads, immutable run snapshots, results, durable queue and row-level security |
| Worker process | Lease-based claiming, heartbeat, retries and graph execution |
| LangSmith | Optional tracing with privacy-conscious configuration |
| Evaluation | Offline research benchmark and regression tests |

### Reliability choices

- PostgreSQL queue with `FOR UPDATE SKIP LOCKED`; no Redis/Celery dependency.
- Lease expiry, heartbeat renewal, fencing tokens and bounded retries.
- Immutable evidence snapshots so a later research refresh cannot silently change the basis of a run.
- Idempotent run creation and explicit lifecycle transitions.
- Model output is not trusted to select tools or decide workflow state.
- No network calls while database transactions are held open.
- No email sending, CRM mutation, or autonomous browsing in the agent workflow.

### Evidence validation limitation

The validators combine source-ID/provenance checks, lexical overlap, numeric support, freshness and event/reporting-period rules. They are deterministic guardrails, not semantic entailment. Human review remains necessary.

## Authentication and data isolation

Google OAuth is provided by Clerk. FastAPI verifies Clerk session tokens and resolves every request to a private workspace. The API uses a non-owner, `NOBYPASSRLS` PostgreSQL role; the standalone worker uses a separate role with narrowly scoped queue access. Leads and agent runs are workspace-scoped in the repositories and protected by PostgreSQL row-level security. Existing records are preserved in a legacy workspace and assigned to the configured owner on first sign-in. See [Authentication and workspace isolation](docs/authentication-and-tenancy.md) for Clerk setup, database role provisioning, environment variables, migration, and verification.

## Run locally (Windows PowerShell)

Requirements: Python 3.11+, PostgreSQL 15+, Node.js 20+, npm, and uv.

    uv sync
    Copy-Item .env.example .env
    Copy-Item frontend/web/.env.example frontend/web/.env.local

Configure the database, provider credentials, and Clerk backend settings in .env. Add your Clerk publishable key to frontend/web/.env.local. Set LEGACY_WORKSPACE_OWNER_EMAIL to the verified Google account that should receive existing records. Back up PostgreSQL before applying migrations.

Apply migrations:

    uv run alembic upgrade head

Start the API in one PowerShell window:

    uv run uvicorn app.main:app --reload --port 8001

Start the worker in a second window:

    uv run python -m app.workers

Start the React workspace in a third terminal:

    cd frontend/web
    npm install
    npm run dev

Open http://localhost:5173 and API docs at http://localhost:8001/docs. The legacy Streamlit UI remains available separately, but the React workspace is the primary authenticated interface.

## Verify

Run the full offline test suite:

```powershell
uv run python -m unittest discover -s tests -t . -v
```

Run the canonical research regression benchmark:

```powershell
uv run python -m app.evaluation
```

The tests and benchmark use controlled fixtures and do not require live provider credentials or network access.

## API surface

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/v1/research/` | Research a company |
| GET | `/api/v1/auth/me` | Resolve current account and workspace |\n| GET | `/api/v1/leads/` | List leads in the current workspace |
| POST | `/api/v1/outreach/{lead_id}/generate-email` | Generate and save a conventional outreach draft |
| POST | `/api/v1/agent-runs/` | Queue a run from an existing lead snapshot |
| GET | `/api/v1/agent-runs/` | List runs; optional `lead_id`, `limit`, `offset` |
| GET | `/api/v1/agent-runs/{run_id}` | Read run state and result |
| POST | `/api/v1/agent-runs/{run_id}/approve` | Record approval of a validated draft |
| POST | `/api/v1/agent-runs/{run_id}/reject` | Record rejection |

## Project structure

```text
app/
  api/             FastAPI routes
  core/            Configuration and database setup
  evaluation/      Offline evaluation runner
  models/          SQLAlchemy models
  repositories/    Persistence and queue operations
  schemas/         API and workflow contracts
  services/        Research, generation, validation and orchestration
  workers/         Standalone durable worker
frontend/
  main.py          Streamlit workspace
docs/
  research-evaluation.md
  stage-5-agent-orchestration.md
evals/
  research/        Versioned benchmark fixtures
tests/             Unit and API tests
```

## Portfolio highlights

- Composed a real research capability into a bounded, typed LangGraph workflow.
- Designed a durable PostgreSQL queue and standalone worker with leases, fencing and retries.
- Added evidence-aware generation and deterministic validation around LLM output.
- Implemented human-in-the-loop review with explicit lifecycle transitions.
- Built an offline evaluation benchmark and privacy-conscious optional observability.
- Kept the system understandable and runnable without introducing unnecessary infrastructure.

## Security and configuration

Never commit a populated `.env` file, API credentials, or private prospect data. LangSmith tracing is opt-in. The app is a local portfolio demonstration and should not be exposed publicly without authentication, authorization, rate limiting, and deployment hardening.
