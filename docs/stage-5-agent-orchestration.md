# Stage 5 — Agent orchestration and workflow execution

**Status: Implemented on `feature/stage-5-agent-orchestration`**

Stage 5 composes the existing company-research capability into a bounded, durable sales-assistance workflow. It is a portfolio demonstration of agent orchestration and reliability—not an autonomous sales system.

## Delivered

- Dedicated `agent_runs` persistence with immutable lead/research snapshots.
- PostgreSQL-backed queue using `FOR UPDATE SKIP LOCKED`.
- Separate worker process with expiring leases, heartbeat renewal, fencing tokens, bounded retries and recovery.
- Finite LangGraph workflow with typed, serializable state.
- Opportunity and outreach generation adapters using the configured Groq-compatible LLM endpoint.
- Deterministic checks for source provenance, freshness, reporting periods, numeric support, lexical overlap and selected unsupported commercial inferences.
- Agent-run API for enqueue, list, read, approve and reject.
- Streamlit review experience for run status, evidence audit, accepted/rejected opportunities, draft inspection and human decisions.
- No email sending, CRM mutation, autonomous browsing or model-controlled external actions.

## Workflow

```mermaid
flowchart TD
    A[Existing researched lead] --> B[Immutable evidence snapshot]
    B --> C[PostgreSQL queue]
    C --> D[Leased worker]
    D --> E[Evidence audit]
    E --> F[Generate up to 3 opportunities]
    F --> G[Validate factual triggers]
    G --> H{Supported opportunity?}
    H -- No --> I[Insufficient evidence]
    H -- Yes --> J[Generate outreach]
    J --> K[Validate draft]
    K --> L[Awaiting human review]
    I --> L
    L --> M[Approve or reject]
```

## Run locally

Run the API, worker and Streamlit dashboard in separate PowerShell windows:

```powershell
uv run uvicorn app.main:app --reload --port 8000
uv run python -m app.workers
uv run streamlit run frontend/main.py
```

Apply database migrations before starting the services:

```powershell
uv run alembic upgrade head
```

## API

- `POST /api/v1/agent-runs/` — queue a run with `lead_id`; optional `Idempotency-Key`.
- `GET /api/v1/agent-runs/` — list runs; optional `lead_id`, `limit`, `offset`.
- `GET /api/v1/agent-runs/{run_id}` — read status and result.
- `POST /api/v1/agent-runs/{run_id}/approve` — record approval of a validated draft.
- `POST /api/v1/agent-runs/{run_id}/reject` — record rejection and optional note.

Lifecycle: `queued` → `running` → `awaiting_approval` → `approved` or `rejected`; exhausted execution attempts end in `failed`.

Approval is only a recorded application decision. The API has no authentication layer, and approval is not a security boundary. No email is sent.

## Verification

The feature branch's latest reported local verification:

- Full test suite: **153 tests passed**.
- `python -m compileall app tests`: passed.
- Research evaluation benchmark: passed.

These results are from the developer's local environment and should be rerun after pulling the final presentation changes.

## Limitations and deliberate trade-offs

- Validators are heuristic guardrails, not semantic entailment or proof of truth.
- The workflow reuses the stored research snapshot; it does not browse or refresh evidence itself.
- PostgreSQL is sufficient for this single-instance portfolio demonstration; Redis/Celery and distributed orchestration are intentionally out of scope.
- The application has no authentication or role-based approval policy.
- Human review is required before any real-world use of a generated draft.
