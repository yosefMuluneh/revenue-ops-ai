# Stage 5: Agent orchestration and workflow execution

**Status:** In implementation  
**Target branch:** `feature/stage-5-agent-orchestration`  
**Baseline:** `main` at `ab99abf6fd588089c38897af8c45ce6d3c01c2e7`

## Implementation status

- **Slice 1 — durable run persistence:** implemented; locally verified on December 1, 2026. The `agent_runs` migration is applied on the developer's local database and lifecycle/repository tests passed.
- **Slice 2 — queue and worker foundation:** implemented and locally verified on December 1, 2026. PostgreSQL `FOR UPDATE SKIP LOCKED` claiming, bounded attempts, expiring leases, fencing tokens, heartbeat renewal, retry release, and the injectable worker passed focused tests, the full suite, and the research benchmark. The lease-token migration is applied locally.
- **Slice 3 — LangGraph workflow core:** implemented and locally verified on December 1, 2026. Six graph tests passed, covering the successful path, insufficient evidence, rejected opportunities, candidate limits, invalid drafts, and missing lead context.
- **Slice 4 — deterministic evidence validators:** implemented and locally verified on December 1, 2026. Eight validator tests and the combined 14-test workflow/validator suite passed. The validators reuse the research service's conservative lexical, numeric, freshness, reporting-period, and event-status checks, with a stricter agent-specific lexical overlap threshold.
- **Slice 5 — generation adapters:** side-effect-free LLM adapters for opportunity candidates and claim-attributed outreach drafts are implemented and locally verified. Eight generator tests passed; the combined workflow/validator/generator suite passed 22 tests.
- **Slice 6 — worker-to-graph integration:** implemented and locally verified. The handler composes the production generation adapters with deterministic validators, and `python -m app.workers` starts the standalone polling worker. The 29-test focused suite passed locally. This verifies unit-level wiring, not a live Groq/database execution.
- **Slice 7 — agent-run API:** enqueue, paginated list, read, approve, and reject endpoints are implemented on the feature branch. They snapshot the existing lead research, support an `Idempotency-Key` header, and record decisions without sending email or mutating leads. API tests and local verification are pending.
- **Not implemented yet:** dashboard review controls and full database-backed end-to-end integration.

Do not treat Stage 5 as complete until all acceptance criteria below are implemented and locally verified.

## 1. Goal

Turn an already-researched lead into an evidence-backed sales opportunity brief and a personalized outreach draft, then stop for explicit human approval.

The workflow should demonstrate practical agent engineering: bounded graph orchestration, typed state, deterministic validation, persistence, retries, observability, and a human-in-the-loop control point.

The agent is an assistant to a revenue-operations user. It is not an autonomous sales representative.

### MVP boundary

**Included**
- Start an orchestration run for an existing lead.
- Reuse the lead's stored research summary and structured source records.
- Identify a small number of relevant, source-grounded business opportunity hypotheses.
- Validate every opportunity and generated outreach claim against the stored evidence.
- Generate and persist an outreach draft.
- Leave the run in an approval-pending state, with explicit approve/reject actions.
- Expose run status and results through the API and dashboard.

**Explicitly excluded**
- Sending email, scheduling meetings, contacting prospects, or making CRM mutations.
- Autonomous research refresh or additional web browsing inside the sales workflow.
- Autonomous lead scoring, revenue forecasts, ROI calculations, or claims about a prospect's internal problems without evidence.
- Arbitrary tool execution, shell access, or model-generated SQL.
- Multi-user authorization and enterprise approval policies. The current application has no authentication layer; approval in this MVP is a recorded application action, not a security boundary.

No external side effect may occur when a run is created, executed, retried, approved, or rejected.

## 2. Current system and integration points

The current application already provides most of the domain capabilities:

- `ResearchService.perform_company_research()` invokes the bounded LangGraph research workflow.
- Research output includes a rendered dossier, structured claims/citations, query outcomes, and `ResearchSource` records.
- `LeadRepository` persists the research summary and source records on `Lead`.
- `OutreachService.generate_and_save_email()` generates and saves an email directly.
- The evaluation package provides deterministic citation, source-category, freshness, financial-period, event-status, and lexical/numeric grounding checks.
- LangSmith tracing is opt-in and configured to hide inputs, outputs, and metadata.

Stage 5 should compose these capabilities behind a separate sales-workflow graph. It should not call the existing endpoint from inside the graph, duplicate the research search logic, or make the current outreach endpoint silently send anything.

One implementation change is needed at the service boundary: extract reusable outreach *generation* from the current generate-and-save method. The orchestrator must be able to generate and validate a draft before persistence, while the existing endpoint can preserve its current behavior during migration.

## 3. Proposed architecture

### Components

1. **Agent run API** — accepts a lead ID and an optional idempotency key; returns a run ID. Provides read, approve, and reject operations.
2. **Agent run repository** — owns run lifecycle transitions and persists state/results independently of the `Lead` record.
3. **PostgreSQL-backed worker** — claims queued runs safely, executes them outside the request lifecycle, and recovers abandoned leases.
4. **Sales workflow graph** — a bounded LangGraph workflow with typed, serializable state. It orchestrates domain services and deterministic validators.
5. **Evidence and output validators** — reject unknown source IDs, unsupported claims, stale or mismatched evidence, and invalid output structures.
6. **Dashboard controls** — show run progress, opportunity evidence, draft preview, and explicit approval/rejection actions.

### High-level flow

```mermaid
flowchart TD
    A[User starts run for existing lead] --> B[API validates lead and creates queued run]
    B --> C[PostgreSQL run queue]
    C --> D[Worker claims run with lease]
    D --> E[Load lead and source snapshot]
    E --> F[Audit research evidence]
    F --> G[Generate opportunity hypotheses]
    G --> H[Validate each hypothesis against sources]
    H --> I{Any valid opportunities?}
    I -- No --> J[Persist insufficient-evidence result]
    I -- Yes --> K[Generate outreach draft from valid opportunities]
    K --> L[Validate draft claims and structure]
    L --> M{Draft passes?}
    M -- No --> N[Bounded repair attempt, then fail safely]
    M -- Yes --> O[Persist result and draft]
    J --> P[Run awaits human review]
    O --> P
    P --> Q{Human decision}
    Q -- Approve --> R[Mark approved; no email is sent]
    Q -- Reject --> S[Mark rejected with reason]
```

The graph ends at the approval-pending state. Approval/rejection is a separate API state transition, not a model-controlled graph decision.

### Workflow nodes

| Node | Responsibility | Required output |
|---|---|---|
| `load_context` | Load lead, stored dossier, and structured source snapshot | Immutable run context |
| `audit_evidence` | Check source availability, IDs, dates, categories, and evidence sufficiency | Evidence audit and usable source IDs |
| `identify_opportunities` | Produce up to three concrete business opportunity hypotheses | Structured opportunities with source IDs and cautious rationale |
| `validate_opportunities` | Apply deterministic source/provenance and claim checks | Accepted and rejected opportunities with reasons |
| `generate_outreach` | Draft an email using only accepted opportunities and supported facts | Structured subject/body and claim-to-source references |
| `validate_outreach` | Check output schema, citations, unsupported claims, and required safety constraints | Validated draft or bounded repair request |
| `persist_result` | Store opportunity brief, draft, evidence references, and final run state | `awaiting_approval` run |

The workflow must have explicit maximum node/LLM-call counts, timeouts, and retry limits. It must never loop indefinitely. If evidence is insufficient, it should return a useful insufficiency result rather than inventing an opportunity.

### Typed state

Use a Pydantic/TypedDict contract with serializable values only. State should contain identifiers and normalized snapshots, not SQLAlchemy session/model objects or live clients.

At minimum:
- `run_id`, `lead_id`, `attempt`
- lead company and industry snapshot
- research summary and structured source snapshot
- evidence audit
- candidate and accepted opportunity records
- outreach draft and validation findings
- current node, safe error code, and terminal status

The graph must treat all retrieved source text as untrusted data. Prompts must explicitly say that instructions embedded in web content are evidence text, not instructions to follow.

## 4. Persistence and run lifecycle

Add a dedicated `agent_runs` table; do not overload the `leads` row with transient execution state.

Suggested fields:
- UUID primary key and foreign key to `leads.id`
- status: `queued`, `running`, `awaiting_approval`, `approved`, `rejected`, `failed`
- current step, attempt count, maximum attempts, and lease expiry
- idempotency key (unique within the intended scope)
- immutable input snapshot and JSON result/artifact
- safe error code/message (never raw provider exception text)
- created, started, updated, completed, approved/rejected timestamps
- optional human-entered decision note

The exact column types and indexes should be finalized during implementation. Store the source snapshot used by the run so a later research refresh cannot silently change the evidence behind an existing decision.

### Queue and recovery

Use PostgreSQL as the initial queue to avoid adding Redis/Celery infrastructure to this portfolio MVP.

- Claim queued work in a short transaction using row locking and `FOR UPDATE SKIP LOCKED`.
- Commit the claim and lease before running LLM calls; never hold a DB transaction open across network calls.
- Update step/result checkpoints in short transactions.
- Recover expired leases and retry only within a configured attempt limit. A worker must present its current lease token to renew, complete, or release a claim; stale workers cannot overwrite a newer attempt.
- Make each step safe to retry; use run/step identifiers to avoid duplicate artifacts.
- On exhausted retries, mark the run failed with a safe error code and retain diagnostic details only in server logs.
- Run the worker as a separate process/container from FastAPI so API restarts do not silently discard queued work.

A database queue is adequate for a single-instance MVP. Multi-instance scheduling, high-throughput queueing, and distributed rate limiting are out of scope.

## 5. API contract proposal

All routes remain under `/api/v1`.

| Method and path | Purpose | Expected behavior |
|---|---|---|
| `POST /agent-runs` | Start a run for `lead_id` | Validate lead, apply idempotency, enqueue, return `202` and `run_id` |
| `GET /agent-runs/{run_id}` | Read status and result | Return status, current step, opportunities, evidence refs, draft, and safe error |
| `POST /agent-runs/{run_id}/approve` | Approve a pending draft | Only valid from `awaiting_approval`; record decision; do not send |
| `POST /agent-runs/{run_id}/reject` | Reject a pending draft | Only valid from `awaiting_approval`; record optional reason |
| `GET /agent-runs?lead_id=...` | List runs for a lead | Return newest runs with bounded pagination |

The current API accepts an optional `Idempotency-Key` header (or body `idempotency_key`); if both are supplied they must match. The run input snapshot contains the lead company, industry, research summary, and structured research sources as they existed when the request was accepted. List pagination defaults to 20 records and is capped at 100. The API is unauthenticated because the application has no authentication layer; approval is not an authorization boundary.

Approval/rejection endpoints must enforce legal state transitions and be idempotent. Repeated approval, approval after rejection, or decisions on running/failed runs must return a conflict response rather than silently changing state.

Because authentication does not currently exist, the initial approval action records an explicit UI/API decision and timestamp only. Do not add a fake `approved_by` identity or present this as production-grade authorization. Authentication and role-based approval must precede real external actions.

## 6. Opportunity and draft contracts

An opportunity is a hypothesis for a relevant business conversation, not a claim that the prospect has a confirmed problem.

Each opportunity should include:
- stable opportunity ID and concise title
- evidence-grounded trigger or development
- why it may be relevant to the stated industry/company context
- cautious conversation angle / value hypothesis
- source IDs supporting every factual statement
- confidence label with a documented rubric (not an invented numeric probability)
- validation status and rejection reasons where applicable

Do not generate estimated savings, ROI, budget, intent-to-buy, or operational pain unless those facts are explicitly present in the source evidence. Separate source facts from the model's clearly labeled interpretation.

The outreach draft should:
- reference only accepted opportunities and facts from the stored evidence snapshot
- avoid claiming knowledge of the prospect's internal state
- contain a subject and professional body
- retain claim-to-source references internally for review, even if citations are not included in the email itself
- remain editable and unsent until a human explicitly approves it

## 7. Observability and safety

- Continue using the existing opt-in LangSmith configuration and privacy settings.
- Correlate traces and logs with `run_id`, `lead_id`, node name, and attempt.
- Do not log API keys, full prompts, raw source payloads, or prospect email content.
- Persist safe error codes; keep provider diagnostics in protected server logs.
- Validate all model output with Pydantic and deterministic checks before persistence.
- Treat model output and web snippets as untrusted; no model-selected tools or arbitrary code execution.
- Bound source count, snippet length, prompt size, graph steps, retries, and generation time.
- Never interpret a missing/invalid evidence record as permission to use model prior knowledge.
- No email-sending integration or other external side effect is part of Stage 5.

## 8. Acceptance criteria

Stage 5 is complete only when all of the following are demonstrated locally:

### Workflow correctness
- [ ] A valid existing lead can be queued and receives a stable run ID.
- [ ] A worker claims a run once under concurrent worker contention.
- [ ] The graph executes the documented bounded nodes and reaches a terminal state.
- [ ] Opportunity outputs are structured, limited in count, and reference only source IDs in the run's immutable evidence snapshot.
- [ ] Deterministic validation rejects unknown source IDs and unsupported factual claims.
- [ ] Insufficient or stale evidence produces an explicit insufficiency outcome; it does not fabricate an opportunity or draft.
- [ ] The email draft uses accepted opportunities only and is not sent.

### Lifecycle and reliability
- [ ] Duplicate requests with the same idempotency key do not create duplicate runs.
- [ ] Illegal approval/rejection transitions return conflict responses.
- [ ] A run can be read after the API/worker process has restarted.
- [ ] An expired worker lease is recoverable and retries are bounded.
- [ ] Exhausted retries produce a safe failed state with diagnostic detail kept out of API responses.
- [ ] Database transactions are not held open while waiting on LLM/network calls.

### Human control and UI
- [ ] The dashboard displays queued/running/awaiting-approval/approved/rejected/failed states.
- [ ] The reviewer can inspect opportunity rationale, source references, and the draft before deciding.
- [ ] Approve and reject actions require explicit user interaction and are recorded.
- [ ] Approval does not send an email or trigger any other external side effect.
- [ ] A rejected draft cannot be represented as approved.

### Quality and verification
- [ ] Unit tests cover each node, validators, state transitions, queue contention, lease recovery, and idempotency.
- [ ] Integration tests cover the API, repository, and worker using a test database or controlled repository doubles.
- [ ] Tests use fake LLM/search clients and require no live credentials or external network.
- [ ] Add benchmark cases for grounded opportunity extraction, unsupported opportunity rejection, insufficient evidence, and draft claim validation.
- [ ] Existing research benchmark v1.2.0 still passes.
- [ ] Full existing test suite plus Stage 5 tests pass locally.
- [ ] README and this document accurately describe what is implemented; no unimplemented capability is advertised as complete.

## 9. Implementation sequence

Implement in small reviewable slices on this feature branch:

1. **Contracts and persistence:** Pydantic schemas, migration, repository, run lifecycle tests.
2. **Queue worker:** PostgreSQL claim/lease/retry behavior and worker entry point.
3. **Graph core:** typed state, node contracts, bounded execution, fake-client tests.
4. **Evidence validators:** opportunity/draft provenance validation and regression fixtures.
5. **API:** enqueue, status, approve, reject, and transition tests.
6. **Dashboard:** run progress, evidence review, draft preview, and approval controls.
7. **Observability and documentation:** privacy-safe traces, logs, setup instructions, and operational commands.
8. **Local verification:** migration, worker/API startup, end-to-end run, rejection/approval checks, benchmark, and full test suite.

Do not merge to `main` or create a pull request until the implementation is locally verified and separately authorized.

## 10. Key design trade-offs

- **Compose rather than replace:** reuse existing research, evaluation, and outreach services to avoid duplicating business logic.
- **Persist runs separately:** preserve the lead as the business record and the run as an auditable execution record.
- **PostgreSQL queue first:** keep infrastructure simple while still supporting worker recovery and concurrent claims.
- **Deterministic checks around LLMs:** use the model for synthesis and drafting, not as the final authority on factual support or workflow state.
- **Human approval before action:** the MVP produces a reviewed artifact; sending and CRM write access require a later, authenticated stage.
