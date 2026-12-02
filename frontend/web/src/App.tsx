import { type FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { SignIn, useAuth, useUser, UserButton } from "@clerk/react";
import {
  Activity, ArrowDownRight, ArrowUpRight, Building2, Check, CheckCircle2,
  ChevronDown, ChevronRight, CircleAlert, FileSearch, Filter,
  Layers3, LoaderCircle, Plus, RefreshCw, Search, ShieldCheck,
  Sparkles, X, Zap
} from "lucide-react";

const API = (import.meta.env.VITE_API_URL || "http://127.0.0.1:8001/api/v1").replace(/\/$/, "");

type Source = { source_id?: string; title?: string; category?: string; published_at?: string; snippet?: string; url?: string };
type Lead = { id: number; company: string; industry: string; research_summary?: string | null; research_sources?: Source[]; email_subject?: string | null; email_body?: string | null; created_at?: string };
type Opportunity = { title?: string; trigger?: string; why_relevant?: string; conversation_angle?: string; source_ids?: string[]; reasons?: string[] };
type Run = { id: string; lead_id: number; status: string; current_step?: string | null; attempt_count: number; max_attempts: number; input_snapshot: { company?: string; industry?: string; research_sources?: Source[] }; result?: { outcome?: string; evidence_audit?: Record<string, number>; opportunities?: { accepted?: Opportunity[]; rejected?: Opportunity[] }; outreach_draft?: { subject?: string; body?: string } | null; outreach_validation?: { valid?: boolean; validated_claim_count?: number; findings?: { code?: string }[] } }; decision_note?: string | null; error_message?: string | null; error_code?: string | null; created_at: string };
type View = "Overview" | "Companies" | "Agent review";

async function request<T>(path: string, getToken: () => Promise<string | null>, init?: RequestInit): Promise<T> {
  const token = await getToken();
  if (!token) throw new Error("Your session has expired. Please sign in again.");
  const response = await fetch(`${API}/${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      ...(init?.headers || {}),
    },
  });
  if (!response.ok) {
    let message = "The request could not be completed.";
    try { const body = await response.json(); if (typeof body.detail === "string") message = body.detail; } catch { /* keep safe fallback */ }
    throw new Error(`${message} (HTTP ${response.status})`);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

function date(value?: string) {
  if (!value) return "—";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? value : new Intl.DateTimeFormat("en", { month: "short", day: "numeric", year: "numeric" }).format(parsed);
}
function initials(value: string) { return value.split(/\s+/).slice(0, 2).map(part => part[0]).join("").toUpperCase(); }
function Status({ value }: { value: string }) {
  return <span className={`status status-${value}`}><i />{value.replaceAll("_", " ")}</span>;
}
function Empty({ title, copy }: { title: string; copy: string }) {
  return <div className="empty"><div className="empty-icon"><Layers3 size={19} /></div><h3>{title}</h3><p>{copy}</p></div>;
}

function WorkspaceApp({ getToken, displayName, email, workspaceName }: { getToken: () => Promise<string | null>; displayName: string; email: string; workspaceName: string }) {
  const [view, setView] = useState<View>("Overview");
  const [leads, setLeads] = useState<Lead[]>([]);
  const [runs, setRuns] = useState<Run[]>([]);
  const [selectedLead, setSelectedLead] = useState<number | null>(null);
  const [selectedRun, setSelectedRun] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("all");
  const [company, setCompany] = useState("");
  const [industry, setIndustry] = useState("");
  const [researchOpen, setResearchOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const refresh = useCallback(async () => {
    try {
      const [leadData, runData] = await Promise.all([
        request<Lead[]>("leads/", getToken), request<Run[]>("agent-runs/?limit=50", getToken),
      ]);
      setLeads(leadData);
      setRuns(runData);
      setSelectedLead(current => current ?? leadData[0]?.id ?? null);
      setSelectedRun(current => current ?? runData[0]?.id ?? null);
      setError("");
    } catch (err) { setError(err instanceof Error ? err.message : "Unable to connect to the API."); }
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);

  const lead = leads.find(item => item.id === selectedLead) ?? leads[0];
  const run = runs.find(item => item.id === selectedRun) ?? runs[0];
  const filteredLeads = useMemo(() => leads.filter(item => `${item.company} ${item.industry}`.toLowerCase().includes(query.toLowerCase())), [leads, query]);
  const filteredRuns = useMemo(() => runs.filter(item => filter === "all" || item.status === filter), [runs, filter]);
  const pending = runs.filter(item => item.status === "awaiting_approval").length;
  const active = runs.filter(item => item.status === "queued" || item.status === "running").length;
  const drafts = leads.filter(item => Boolean(item.email_body)).length;

  async function startResearch(event: FormEvent) {
    event.preventDefault();
    if (!company.trim() || !industry.trim()) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await request("research/", getToken, { method: "POST", body: JSON.stringify({ company: company.trim(), industry: industry.trim() }) });
      setCompany(""); setIndustry(""); setResearchOpen(false); setNotice("Research dossier created."); await refresh(); setView("Companies");
    } catch (err) { setError(err instanceof Error ? err.message : "Research failed."); }
    finally { setBusy(false); }
  }
  async function createRun(id: number) {
    setBusy(true); setError(""); setNotice("");
    try {
      const created = await request<Run>("agent-runs/", getToken, { method: "POST", body: JSON.stringify({ lead_id: id }) });
      await refresh(); setSelectedRun(created.id); setView("Agent review"); setNotice("Agent workflow queued. The worker will process the immutable research snapshot.");
    } catch (err) { setError(err instanceof Error ? err.message : "Could not queue the workflow."); }
    finally { setBusy(false); }
  }
  async function decide(action: "approve" | "reject") {
    if (!run) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await request(`agent-runs/${run.id}/${action}`, getToken, { method: "POST", body: JSON.stringify({ note: null }) });
      await refresh(); setNotice(action === "approve" ? "Approval recorded. No email was sent." : "Run rejected.");
    } catch (err) { setError(err instanceof Error ? err.message : "Decision could not be recorded."); }
    finally { setBusy(false); }
  }

  const result = run?.result;
  const accepted = result?.opportunities?.accepted ?? [];
  const rejected = result?.opportunities?.rejected ?? [];
  const draft = result?.outreach_draft;
  const validation = result?.outreach_validation;
  const canApprove = run?.status === "awaiting_approval" && result?.outcome === "awaiting_approval" && accepted.length > 0 && Boolean(draft?.body) && validation?.valid === true;

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand"><div className="brand-mark">r.</div><div><strong>revops</strong><span>REVENUE INTELLIGENCE</span></div></div>
      <div className="workspace-switch"><div className="workspace-avatar">N</div><div><b>{workspaceName}</b><small>Private workspace</small></div><ChevronDown size={15} /></div>
      <div className="nav-label">WORKSPACE</div>
      <nav>
        {([["Overview", Layers3], ["Companies", Building2], ["Agent review", ShieldCheck]] as const).map(([label, Icon]) =>
          <button key={label} className={`nav-item ${view === label ? "active" : ""}`} onClick={() => setView(label)}>
            <Icon size={17} strokeWidth={1.8} /><span>{label}</span>
            {label === "Agent review" && pending > 0 && <em>{pending}</em>}
          </button>)}
      </nav>
      <div className="sidebar-bottom">
        <div className="system-state"><span className="live-dot" /><div><b>System operational</b><small>API connection established</small></div></div>
        <div className="profile"><div className="profile-avatar">{initials(displayName || email)}</div><div><b>{displayName || email}</b><small>Workspace member</small></div><UserButton /></div>
      </div>
    </aside>

    <main className="main-area">
      <header className="topbar">
        <div className="breadcrumb">Workspace <ChevronRight size={14} /> <strong>{view}</strong></div>
        <div className="top-actions"><span className="top-date">{new Intl.DateTimeFormat("en", { weekday: "short", month: "short", day: "numeric" }).format(new Date())}</span><button className="icon-button" aria-label="Refresh data" onClick={() => void refresh()}><RefreshCw size={16} /></button><UserButton /></div>
      </header>

      <div className="page-wrap">
        {error && <div className="alert alert-error"><CircleAlert size={17} />{error}<button onClick={() => setError("")}><X size={15} /></button></div>}
        {notice && <div className="alert alert-success"><CheckCircle2 size={17} />{notice}<button onClick={() => setNotice("")}><X size={15} /></button></div>}

        {view === "Overview" && <>
          <div className="page-heading"><div><div className="overline">MONITORING / OVERVIEW</div><h1>Good work starts with<br /><span>good intelligence.</span></h1><p>Your revenue research and agent activity, in one place.</p></div><button className="button button-dark" onClick={() => setResearchOpen(true)}><Plus size={16} /> New research</button></div>
          <div className="metric-grid">
            <div className="metric-card"><div className="metric-top"><span>COMPANIES RESEARCHED</span><Building2 size={17} /></div><div className="metric-number">{leads.length.toString().padStart(2, "0")}</div><div className="metric-foot">Company dossiers in workspace</div></div>
            <div className="metric-card"><div className="metric-top"><span>OUTREACH DRAFTS</span><FileSearch size={17} /></div><div className="metric-number">{drafts.toString().padStart(2, "0")}</div><div className="metric-foot">Conventional drafts saved</div></div>
            <div className="metric-card metric-accent"><div className="metric-top"><span>AWAITING YOUR REVIEW</span><ShieldCheck size={17} /></div><div className="metric-number">{pending.toString().padStart(2, "0")}</div><div className="metric-foot">Human decision required</div></div>
            <div className="metric-card"><div className="metric-top"><span>ACTIVE WORKFLOWS</span><Activity size={17} /></div><div className="metric-number">{active.toString().padStart(2, "0")}</div><div className="metric-foot">Queued or currently running</div></div>
          </div>
          <div className="section-grid">
            <section className="surface activity-panel"><div className="section-head"><div><div className="overline">WORKFLOW ACTIVITY</div><h2>Recent agent runs</h2></div><button className="text-button" onClick={() => setView("Agent review")}>View all <ArrowUpRight size={14} /></button></div>
              {runs.length ? <div className="activity-list">{runs.slice(0, 6).map(item => <button className="activity-row" key={item.id} onClick={() => { setSelectedRun(item.id); setView("Agent review"); }}><div className="activity-symbol"><Zap size={16} /></div><div className="activity-copy"><b>{item.input_snapshot?.company || `Lead #${item.lead_id}`}</b><small>Run {item.id.slice(0, 8)} · {date(item.created_at)}</small></div><Status value={item.status} /><ChevronRight size={15} className="row-arrow" /></button>)}</div> : <Empty title="No workflow activity yet" copy="Start an agent run from a company dossier. It will appear here as it moves through the queue." />}
            </section>
            <aside className="surface focus-panel"><div className="overline">YOUR NEXT STEP</div><div className="focus-icon"><ShieldCheck size={20} /></div><h3>{pending ? `${pending} review ${pending === 1 ? "decision" : "decisions"} waiting` : "Keep the evidence in focus"}</h3><p>{pending ? "Review the accepted opportunities, inspect their source evidence, and decide whether the draft is appropriate." : "The workflow is designed to stop when evidence is insufficient—not to invent a sales angle."}</p><button className="button button-outline" onClick={() => setView("Agent review")}>Open agent review <ArrowUpRight size={15} /></button><div className="focus-note"><CheckCircle2 size={14} /> Human approval required before any draft is accepted.</div></aside>
          </div>
          <section className="process-strip"><div className="section-head"><div><div className="overline">THE OPERATING MODEL</div><h2>From signal to considered action</h2></div><span className="muted-small">BOUNDED · EVIDENCE-LED · HUMAN-CONTROLLED</span></div><div className="process-steps"><div><span>01</span><b>Research</b><p>Collect public signals and preserve source provenance.</p></div><ArrowDownRight size={17} /><div><span>02</span><b>Evaluate</b><p>Audit evidence and test opportunity hypotheses.</p></div><ArrowDownRight size={17} /><div><span>03</span><b>Review</b><p>Inspect validated claims before recording a decision.</p></div></div></section>
        </>}

        {view === "Companies" && <div className="companies-layout">
          <section className="company-list-column"><div className="page-heading compact"><div><div className="overline">RESEARCH LIBRARY</div><h1>Companies</h1><p>Company intelligence, source records and outreach context.</p></div><button className="button button-dark" onClick={() => setResearchOpen(true)}><Plus size={16} /> New research</button></div>
            <div className="search-field"><Search size={16} /><input value={query} onChange={e => setQuery(e.target.value)} placeholder="Search companies or industries" /><span>{filteredLeads.length} records</span></div>
            <div className="company-table">{filteredLeads.map(item => <button key={item.id} className={`company-row ${lead?.id === item.id ? "selected" : ""}`} onClick={() => setSelectedLead(item.id)}><div className="company-avatar">{initials(item.company)}</div><div className="company-row-main"><b>{item.company}</b><small>{item.industry}</small></div><div className="company-row-meta"><b>{item.research_sources?.length ?? 0}</b><small>sources</small></div><ChevronRight size={16} /></button>)}
              {!filteredLeads.length && <Empty title="No companies found" copy="Try a different search, or create a new company research dossier." />}
            </div>
          </section>
          <section className="surface dossier-panel">{lead ? <>
            <div className="dossier-top"><div className="company-avatar large">{initials(lead.company)}</div><div><div className="overline">COMPANY DOSSIER / #{lead.id}</div><h2>{lead.company}</h2><p>{lead.industry}</p></div><button className="button button-dark small" onClick={() => void createRun(lead.id)} disabled={busy}><Sparkles size={15} /> Run agent</button></div>
            <div className="dossier-stats"><div><span>RESEARCH SOURCES</span><b>{lead.research_sources?.length ?? 0}</b></div><div><span>CREATED</span><b>{date(lead.created_at)}</b></div><div><span>OUTREACH</span><b>{lead.email_body ? "Draft saved" : "Not drafted"}</b></div></div>
            <div className="dossier-section"><div className="section-head"><div><div className="overline">SYNTHESIS</div><h3>Research summary</h3></div></div><div className="research-copy">{lead.research_summary || "No research summary is available for this company yet."}</div></div>
            <div className="dossier-section"><div className="section-head"><div><div className="overline">SOURCE REGISTER</div><h3>Evidence collected</h3></div><span className="count-tag">{lead.research_sources?.length ?? 0} sources</span></div>
              {lead.research_sources?.length ? <div className="source-list">{lead.research_sources.map((source, index) => <div className="source-row" key={source.source_id || index}><div className="source-id">{source.source_id || `S${index + 1}`}</div><div className="source-main"><b>{source.title || "Untitled source"}</b><small>{(source.category || "Uncategorised").replaceAll("_", " ")} · {date(source.published_at)}</small><p>{source.snippet || "No excerpt available."}</p>{source.url && <a href={source.url} target="_blank" rel="noreferrer">Open original source <ArrowUpRight size={12} /></a>}</div></div>)}</div> : <Empty title="No source records" copy="The research service did not return structured source records for this dossier." />}
            </div>
          </> : <Empty title="Select a company" copy="Choose a company from the list to inspect its dossier." />}</section>
        </div>}

        {view === "Agent review" && <><div className="page-heading compact"><div><div className="overline">ORCHESTRATION / HUMAN REVIEW</div><h1>Agent runs</h1><p>Inspect workflow evidence, generated hypotheses and validation before a decision.</p></div><button className="button button-outline" onClick={() => void refresh()}><RefreshCw size={15} /> Refresh queue</button></div>
          <div className="review-layout"><aside className="surface run-list"><div className="run-list-head"><b>Run queue</b><span>{runs.length} total</span></div><div className="filter-select"><Filter size={14} /><select value={filter} onChange={e => setFilter(e.target.value)}><option value="all">All statuses</option>{["queued","running","awaiting_approval","approved","rejected","failed"].map(value => <option key={value} value={value}>{value.replaceAll("_", " ")}</option>)}</select></div>
            {filteredRuns.map(item => <button className={`run-item ${run?.id === item.id ? "chosen" : ""}`} key={item.id} onClick={() => setSelectedRun(item.id)}><div className="run-item-top"><b>{item.input_snapshot?.company || `Lead #${item.lead_id}`}</b><Status value={item.status} /></div><small>{item.id.slice(0, 8)} · {date(item.created_at)}</small><div className="run-step">{item.current_step?.replaceAll("_", " ") || "Waiting to start"}</div></button>)}
            {!filteredRuns.length && <Empty title="Queue is clear" copy="No runs match this status. Start a workflow from a company dossier." />}
          </aside>
          <section className="review-detail">{run ? <>
            <div className="surface run-summary"><div><div className="overline">RUN DETAIL / {run.id.slice(0, 8).toUpperCase()}</div><h2>{run.input_snapshot?.company || `Lead #${run.lead_id}`}</h2><p>{run.input_snapshot?.industry || "Company workflow"} · Created {date(run.created_at)}</p></div><Status value={run.status} /></div>
            <div className="audit-grid">{[["Sources audited", result?.evidence_audit?.source_count ?? run.input_snapshot?.research_sources?.length ?? 0],["Usable evidence", result?.evidence_audit?.usable_source_count ?? "—"],["Accepted angles", accepted.length],["Rejected angles", rejected.length]].map(([label,value]) => <div className="audit-card" key={label}><span>{label}</span><b>{value}</b></div>)}</div>
            <div className="surface evidence-card"><div className="section-head"><div><div className="overline">EVIDENCE ASSESSMENT</div><h3>Opportunity hypotheses</h3></div><span className="count-tag">{accepted.length} accepted / {rejected.length} rejected</span></div>
              {accepted.length ? accepted.map((item,index) => <div className="opportunity accepted" key={index}><div className="opportunity-mark"><Check size={15} /></div><div><b>{item.title || `Opportunity ${index+1}`}</b><p>{item.trigger}</p>{item.why_relevant && <small>Relevance · {item.why_relevant}</small>}{item.conversation_angle && <small>Angle · {item.conversation_angle}</small>}<div className="source-chips">{(item.source_ids || []).map(id => <span key={id}>{id}</span>)}</div></div></div>) : <div className="insufficient"><CircleAlert size={17} /><div><b>No opportunity met the evidence threshold</b><p>The workflow withheld outreach rather than manufacture a reason to contact this company.</p></div></div>}
              {rejected.length > 0 && <details className="rejected-details"><summary>Rejected hypotheses ({rejected.length})</summary>{rejected.map((item,index) => <div className="rejected-item" key={index}><b>{item.title || "Rejected hypothesis"}</b><p>{item.trigger}</p><small>{(item.reasons || []).map(reason => reason.replaceAll("_", " ")).join(" · ")}</small></div>)}</details>}
            </div>
            <div className="surface draft-card"><div className="section-head"><div><div className="overline">GENERATED OUTREACH</div><h3>Draft review</h3></div>{draft && <span className={`validation-tag ${validation?.valid ? "valid" : "invalid"}`}>{validation?.valid ? "Validated" : "Not validated"}</span>}</div>
              {draft ? <><div className="draft-subject">{draft.subject || "No subject"}</div><div className="draft-body">{draft.body || "Draft body unavailable."}</div><div className="validation-foot"><ShieldCheck size={15} /> {validation?.validated_claim_count ?? 0} claims checked · {validation?.findings?.length ?? 0} findings</div></> : <Empty title="No outreach draft" copy="A draft is only generated when at least one opportunity passes evidence validation." />}
            </div>
            {run.status === "awaiting_approval" && <div className="decision-bar"><div><b>Human decision required</b><p>Approval records a decision only. It does not send email or update a CRM.</p></div><div className="decision-actions"><button className="button button-outline" onClick={() => void decide("reject")} disabled={busy}><X size={15} /> Reject</button><button className="button button-dark" onClick={() => void decide("approve")} disabled={busy || !canApprove}><Check size={15} /> Approve draft</button></div></div>}
            {["queued","running"].includes(run.status) && <div className="decision-bar"><div><b>Workflow in progress</b><p>Current step: {run.current_step || run.status}. Refresh to see the latest state.</p></div><button className="button button-outline" onClick={() => void refresh()}><RefreshCw size={15} /> Check status</button></div>}
            {run.status === "failed" && <div className="alert alert-error"><CircleAlert size={16} />Run failed: {run.error_message || run.error_code || "No additional details available."}</div>}
          </> : <div className="surface"><Empty title="No agent runs yet" copy="Queue an evidence-backed workflow from any researched company." /></div>}</section></div>
        </>}
      </div>
      <footer className="footer"><span>REVOPS INTELLIGENCE</span><span>Evidence first. Human judgment always.</span><span>LOCAL WORKSPACE</span></footer>
    </main>

    {researchOpen && <div className="modal-backdrop" onMouseDown={e => { if (e.target === e.currentTarget) setResearchOpen(false); }}><section className="research-modal"><button className="modal-close" onClick={() => setResearchOpen(false)}><X size={18} /></button><div className="overline">NEW COMPANY DOSSIER</div><h2>Start with a signal.</h2><p>Research a company to build a source-backed view of its business, recent activity and potential relevance.</p><form onSubmit={startResearch}><label>Company name<input autoFocus value={company} onChange={e => setCompany(e.target.value)} placeholder="e.g. NVIDIA" /></label><label>Industry<input value={industry} onChange={e => setIndustry(e.target.value)} placeholder="e.g. Semiconductors" /></label><button className="button button-dark full" disabled={busy || !company.trim() || !industry.trim()}>{busy ? <LoaderCircle className="spin" size={16} /> : <Search size={16} />} {busy ? "Researching…" : "Run company research"}</button></form><div className="modal-foot"><ShieldCheck size={14} /> Sources are retained with the resulting research dossier.</div></section></div>}
    {busy && <div className="busy-indicator"><LoaderCircle className="spin" size={14} /> Working</div>}
  </div>;
}


export default function App() {
  const { isLoaded, isSignedIn, getToken } = useAuth();
  const { user } = useUser();
  const [account, setAccount] = useState<{ workspace_name: string; email: string; full_name?: string | null } | null>(null);

  useEffect(() => {
    if (!isLoaded || !isSignedIn) { setAccount(null); return; }
    let active = true;
    void getToken().then(async token => {
      if (!token) return;
      const response = await fetch(`${API}/auth/me`, { headers: { Authorization: `Bearer ${token}` } });
      if (response.ok && active) setAccount(await response.json());
    }).catch(() => undefined);
    return () => { active = false; };
  }, [isLoaded, isSignedIn, getToken]);

  if (!isLoaded) return <main className="auth-setup"><section><div className="brand-mark">r.</div><p>Loading secure workspace…</p></section></main>;
  if (!isSignedIn) return (
    <main className="auth-page">
      <section className="auth-intro">
        <div className="brand"><div className="brand-mark">r.</div><div><strong>revops</strong><span>REVENUE INTELLIGENCE</span></div></div>
        <div className="auth-copy"><div className="overline">EVIDENCE-LED REVENUE WORK</div><h1>Better context.<br/><span>Better conversations.</span></h1><p>Research prospective accounts, evaluate commercial signals and review every AI-generated action in a private workspace.</p></div>
        <div className="auth-foot">PRIVATE BY DEFAULT <span>·</span> HUMAN REVIEW REQUIRED</div>
      </section>
      <section className="auth-form-panel"><div className="auth-form-inner"><div className="overline">YOUR WORKSPACE</div><h2>Sign in to RevOps</h2><p>Continue securely with your Google account.</p><SignIn routing="hash" signUpUrl="/sign-up" forceRedirectUrl="/" /></div></section>
    </main>
  );
  return <WorkspaceApp getToken={getToken} displayName={account?.full_name || user?.fullName || ""} email={account?.email || user?.primaryEmailAddress?.emailAddress || ""} workspaceName={account?.workspace_name || "Your workspace"} />;
}
