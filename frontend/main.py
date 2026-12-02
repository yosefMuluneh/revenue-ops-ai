"""Streamlit workspace for evidence-led revenue research and agent review."""

from __future__ import annotations

import html
import os
from datetime import datetime
from typing import Any

import requests
import streamlit as st

import utils.transport
import utils.session
API_URL = os.getenv("API_URL", "http://localhost:8000/api/v1").rstrip("/")
REQUEST_TIMEOUT = (4, 45)

st.set_page_config(
    page_title="Revenue Ops · Revenue intelligence",
    page_icon="R",
    layout="wide",
    initial_sidebar_state="expanded",
)

# A restrained visual system: neutral canvas, ink typography, one focused accent.
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Manrope:wght@500;600;700;800&display=swap');

    :root {
      --ink: #17221f;
      --muted: #697772;
      --line: #e5eae7;
      --surface: #ffffff;
      --canvas: #f6f8f6;
      --accent: #176b55;
      --accent-soft: #eaf4ef;
    }
    html, body, [class*="css"] { font-family: 'DM Sans', sans-serif; }
    .stApp { background: var(--canvas); color: var(--ink); }
    [data-testid="stHeader"] { background: rgba(246,248,246,.88); }
    [data-testid="stSidebar"] {
      background: #fbfcfb;
      border-right: 1px solid var(--line);
    }
    [data-testid="stSidebar"] > div:first-child { padding-top: 1.25rem; }
    h1, h2, h3, h4 { font-family: 'Manrope', sans-serif !important; color: var(--ink); letter-spacing: -.035em; }
    h1 { font-size: clamp(2rem, 3vw, 2.65rem) !important; font-weight: 800 !important; }
    h2 { font-size: 1.45rem !important; font-weight: 700 !important; }
    h3 { font-size: 1.05rem !important; font-weight: 700 !important; }
    p, li { color: #34423d; }
    [data-testid="stMetric"] {
      background: var(--surface); border: 1px solid var(--line);
      border-radius: 14px; padding: 16px 18px;
    }
    [data-testid="stMetricLabel"] { color: var(--muted); font-size: .8rem; }
    [data-testid="stMetricValue"] { color: var(--ink); font-family: 'Manrope',sans-serif; }
    .eyebrow {
      color: var(--accent); font-size: .72rem; font-weight: 700;
      letter-spacing: .13em; text-transform: uppercase; margin-bottom: .45rem;
    }
    .page-subtitle { color: var(--muted); font-size: .98rem; margin-top: -.65rem; }
    .panel {
      background: var(--surface); border: 1px solid var(--line);
      border-radius: 16px; padding: 20px 22px; margin: 0 0 14px 0;
    }
    .panel-title { color: var(--ink); font-weight: 700; font-size: 1rem; margin-bottom: 5px; }
    .panel-copy { color: var(--muted); font-size: .88rem; line-height: 1.55; }
    .status {
      display: inline-flex; align-items: center; border-radius: 999px;
      padding: 4px 9px; font-size: .72rem; font-weight: 700;
      background: #eef1ef; color: #53615b; text-transform: capitalize;
    }
    .status.running, .status.queued { background: #fff4df; color: #80520a; }
    .status.awaiting_approval { background: #eaf1ff; color: #315a9c; }
    .status.approved { background: #e7f4ec; color: #246444; }
    .status.rejected, .status.failed { background: #fbeceb; color: #9c3d38; }
    .source-id {
      display: inline-block; border: 1px solid #dce7e0; background: #f5faf6;
      color: #27634e; border-radius: 6px; padding: 2px 6px;
      font-size: .72rem; font-weight: 700; margin: 2px 3px 2px 0;
    }
    .draft {
      white-space: pre-wrap; background: #f8faf8; border: 1px solid var(--line);
      border-radius: 12px; padding: 16px; color: #26352f;
      line-height: 1.65; font-size: .92rem;
    }
    div.stButton > button {
      border-radius: 10px; font-weight: 600; min-height: 2.55rem;
      border: 1px solid #dce4df; transition: all .15s ease;
    }
    div.stButton > button[kind="primary"] {
      background: var(--accent); border-color: var(--accent); color: white;
    }
    div.stButton > button[kind="primary"]:hover {
      background: #105440; border-color: #105440; color: white;
    }
    div[data-testid="stExpander"] {
      border: 1px solid var(--line); border-radius: 12px; background: white;
    }
    div[data-testid="stTabs"] button { font-weight: 600; }
    [data-testid="stDataFrame"] { border: 1px solid var(--line); border-radius: 12px; }
    .sidebar-brand { font-family: 'Manrope',sans-serif; font-size: 1.2rem; font-weight: 800; color: var(--ink); }
    .sidebar-caption { color: var(--muted); font-size: .78rem; margin-top: 2px; }
    hr { border-color: var(--line) !important; }
    </style>
    """,
    unsafe_allow_html=True,
)


def api_request(method: str, path: str, **kwargs: Any) -> Any:
    """Call the API and return decoded JSON; raise concise, user-safe errors."""
    url = f"{API_URL}/{path.lstrip('/')}"
    try:
        response = requests.request(
            method,
            url,
            timeout=kwargs.pop("timeout", REQUEST_TIMEOUT),
            **kwargs,
        )
    except requests.RequestException as exc:
        raise RuntimeError(
            "The API is unavailable. Check that the backend is running and API_URL is correct."
        ) from exc

    if not response.ok:
        try:
            detail = response.json().get("detail", "The request could not be completed.")
        except (ValueError, AttributeError):
            detail = "The request could not be completed."
        if isinstance(detail, (dict, list)):
            detail = "The request could not be completed. Check the input and try again."
        raise RuntimeError(f"{detail} (HTTP {response.status_code})")

    if response.status_code == 204 or not response.content:
        return None
    return response.json()


def safe_text(value: Any, fallback: str = "—") -> str:
    if value is None:
        return fallback
    text = str(value).strip()
    return text if text else fallback


def status_pill(value: str) -> str:
    label = html.escape(value.replace("_", " "))
    css = html.escape(value.replace(" ", "_"))
    return f'<span class="status {css}">{label}</span>'


def panel(title: str, copy: str = "") -> None:
    st.markdown(
        f'<div class="panel"><div class="panel-title">{html.escape(title)}</div>'
        f'<div class="panel-copy">{html.escape(copy)}</div></div>',
        unsafe_allow_html=True,
    )


def format_date(value: Any) -> str:
    if not value:
        return "—"
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.strftime("%b %d, %Y · %H:%M")
    except ValueError:
        return str(value)


def load_leads() -> list[dict[str, Any]]:
    data = api_request("GET", "leads/")
    return data if isinstance(data, list) else []


def load_runs(lead_id: int | None = None) -> list[dict[str, Any]]:
    params = {"limit": 50}
    if lead_id is not None:
        params["lead_id"] = lead_id
    data = api_request("GET", "agent-runs/", params=params)
    return data if isinstance(data, list) else []


def render_source_refs(source_ids: Any, source_map: dict[str, dict[str, Any]]) -> None:
    if not isinstance(source_ids, list) or not source_ids:
        st.caption("No source references supplied.")
        return
    for source_id in source_ids:
        source = source_map.get(str(source_id), {})
        title = safe_text(source.get("title"), str(source_id))
        st.markdown(
            f'<span class="source-id">{html.escape(str(source_id))}</span> '
            f'<span style="color:#65736d;font-size:.82rem">{html.escape(title)}</span>',
            unsafe_allow_html=True,
        )


def render_opportunity(item: dict[str, Any], source_map: dict[str, dict[str, Any]], index: int) -> None:
    title = safe_text(item.get("title"), f"Opportunity {index + 1}")
    with st.container(border=True):
        st.markdown(f"**{title}**")
        if item.get("trigger"):
            st.markdown(safe_text(item.get("trigger")))
        if item.get("why_relevant"):
            st.caption(f"Why it may matter · {safe_text(item.get('why_relevant'))}")
        if item.get("conversation_angle"):
            st.caption(f"Conversation angle · {safe_text(item.get('conversation_angle'))}")
        render_source_refs(item.get("source_ids"), source_map)


def render_run_detail(run: dict[str, Any]) -> None:
    result = run.get("result") if isinstance(run.get("result"), dict) else {}
    snapshot = run.get("input_snapshot") if isinstance(run.get("input_snapshot"), dict) else {}
    sources = snapshot.get("research_sources") or []
    source_map = {
        str(item.get("source_id")): item
        for item in sources
        if isinstance(item, dict) and item.get("source_id")
    }
    outcome = safe_text(result.get("outcome"), "No result yet")
    audit = result.get("evidence_audit") if isinstance(result.get("evidence_audit"), dict) else {}
    opportunities = result.get("opportunities") if isinstance(result.get("opportunities"), dict) else {}
    accepted = opportunities.get("accepted") if isinstance(opportunities.get("accepted"), list) else []
    rejected = opportunities.get("rejected") if isinstance(opportunities.get("rejected"), list) else []
    draft = result.get("outreach_draft") if isinstance(result.get("outreach_draft"), dict) else None
    validation = result.get("outreach_validation") if isinstance(result.get("outreach_validation"), dict) else {}

    left, right = st.columns([1.2, 1])
    with left:
        st.markdown("#### Evidence audit")
        a, b, c = st.columns(3)
        a.metric("Sources", audit.get("source_count", len(sources)))
        b.metric("Usable", audit.get("usable_source_count", "—"))
        c.metric("Malformed", audit.get("malformed_source_count", "—"))
        st.caption(f"Workflow outcome · **{outcome.replace('_', ' ')}**")
        st.markdown("#### Accepted opportunities")
        if accepted:
            for index, item in enumerate(accepted):
                if isinstance(item, dict):
                    render_opportunity(item, source_map, index)
        else:
            st.info("No opportunity passed validation. The workflow has withheld outreach rather than inventing a reason to contact this lead.")
        if rejected:
            with st.expander(f"Rejected candidates · {len(rejected)}"):
                for item in rejected:
                    if not isinstance(item, dict):
                        continue
                    st.markdown(f"**{safe_text(item.get('title'), 'Rejected candidate')}**")
                    if item.get("trigger"):
                        st.write(item["trigger"])
                    reasons = item.get("reasons") or []
                    if reasons:
                        st.caption("Validation findings: " + ", ".join(str(x).replace("_", " ") for x in reasons))
                    render_source_refs(item.get("source_ids"), source_map)

    with right:
        st.markdown("#### Outreach draft")
        if draft:
            st.markdown(f"**{safe_text(draft.get('subject'), 'Untitled subject')}**")
            st.markdown(
                f'<div class="draft">{html.escape(safe_text(draft.get("body"), "Draft body unavailable"))}</div>',
                unsafe_allow_html=True,
            )
            valid = validation.get("valid") is True
            st.markdown(
                f"{'Validated' if valid else 'Not validated'} · "
                f"{validation.get('validated_claim_count', 0)} claims checked"
            )
            if validation.get("findings"):
                st.caption("Findings: " + ", ".join(
                    str(item.get("code", "unknown")).replace("_", " ")
                    for item in validation["findings"] if isinstance(item, dict)
                ))
        else:
            st.info("No outreach draft was produced for this run.")
        st.caption("Approval records a human decision only. It does not send email or update a CRM.")


# Sidebar: clear product identity and one primary action.
with st.sidebar:
    st.markdown(
        '<div class="sidebar-brand">revops<span style="color:#176b55">.</span></div>'
        '<div class="sidebar-caption">Revenue intelligence workspace</div>',
        unsafe_allow_html=True,
    )
    st.divider()
    st.markdown("##### Research a company")
    with st.form("research_form", clear_on_submit=False):
        company_name = st.text_input("Company", placeholder="e.g. NVIDIA")
        industry = st.text_input("Industry", placeholder="e.g. Semiconductors")
        submitted = st.form_submit_button("Start research", type="primary", use_container_width=True)
    if submitted:
        if not company_name.strip() or not industry.strip():
            st.warning("Enter both a company and an industry.")
        else:
            try:
                with st.spinner(f"Researching {company_name.strip()}…"):
                    api_request(
                        "POST",
                        "research/",
                        json={"company": company_name.strip(), "industry": industry.strip()},
                        timeout=(4, 120),
                    )
                st.success("Research completed.")
                st.rerun()
            except RuntimeError as exc:
                st.error(str(exc))
    st.divider()
    st.caption("Research is evidence-led. Agent runs create reviewable drafts; they never send messages.")


# Header
st.markdown('<div class="eyebrow">Revenue operations · Research & orchestration</div>', unsafe_allow_html=True)
st.title("Revenue intelligence")
st.markdown(
    '<p class="page-subtitle">Turn public company signals into grounded research and human-reviewed outreach.</p>',
    unsafe_allow_html=True,
)

try:
    leads = load_leads()
    runs = load_runs()
    api_error = None
except RuntimeError as exc:
    leads, runs, api_error = [], [], str(exc)

if api_error:
    st.error(api_error)
    st.info("Start the FastAPI service, then refresh this page.")
    st.stop()

total_leads = len(leads)
drafted_leads = sum(bool(lead.get("email_body")) for lead in leads)
awaiting_review = sum(run.get("status") == "awaiting_approval" for run in runs)
active_runs = sum(run.get("status") in {"queued", "running"} for run in runs)

tab_overview, tab_leads, tab_runs = st.tabs(["Overview", "Lead research", "Agent runs"])

with tab_overview:
    metric_cols = st.columns(4)
    metric_cols[0].metric("Companies researched", total_leads)
    metric_cols[1].metric("Outreach drafts", drafted_leads)
    metric_cols[2].metric("Awaiting review", awaiting_review)
    metric_cols[3].metric("Active runs", active_runs)

    st.markdown("### Recent activity")
    if not runs and not leads:
        panel("Your workspace is ready", "Start with a company research brief using the form in the sidebar. Your first results will appear here.")
    else:
        recent_runs = sorted(runs, key=lambda item: item.get("created_at") or "", reverse=True)[:6]
        if recent_runs:
            for run in recent_runs:
                snapshot = run.get("input_snapshot") or {}
                company = safe_text(snapshot.get("company"), f"Lead #{run.get('lead_id')}")
                st.markdown(
                    f'<div class="panel"><div style="display:flex;justify-content:space-between;gap:12px;align-items:center">'
                    f'<div><div class="panel-title">{html.escape(company)}</div>'
                    f'<div class="panel-copy">Run {html.escape(str(run.get("id", ""))[:8])} · {html.escape(format_date(run.get("created_at")))}</div></div>'
                    f'{status_pill(safe_text(run.get("status"), "unknown"))}</div></div>',
                    unsafe_allow_html=True,
                )
        else:
            st.caption("No agent runs yet. Open Lead research to start an orchestration run.")

    st.markdown("### How the workflow works")
    c1, c2, c3 = st.columns(3)
    with c1:
        panel("01 · Research", "Collect company signals and preserve source records alongside the research dossier.")
    with c2:
        panel("02 · Orchestrate", "A bounded LangGraph workflow audits evidence, evaluates opportunities, and validates claims.")
    with c3:
        panel("03 · Review", "Inspect the evidence and draft, then record an explicit approval or rejection. Nothing is sent.")

with tab_leads:
    st.markdown("### Company workspace")
    st.caption("Open a company to inspect its research, generate a conventional draft, or start the evidence-backed agent workflow.")
    if not leads:
        panel("No researched companies yet", "Use the sidebar form to run your first company research.")
    else:
        lead_options = {
            f"{safe_text(lead.get('company'), 'Unknown company')} · {safe_text(lead.get('industry'))} · #{lead.get('id')}": lead
            for lead in leads
        }
        selected_label = st.selectbox("Select a company", list(lead_options.keys()), label_visibility="collapsed")
        lead = lead_options[selected_label]
        lead_id = lead.get("id")
        research_summary = safe_text(lead.get("research_summary"), "Research summary is not available.")
        sources = lead.get("research_sources") or []
        email_body = lead.get("email_body")
        email_subject = lead.get("email_subject")

        info_cols = st.columns([1.5, 1, 1])
        info_cols[0].markdown(f"#### {safe_text(lead.get('company'))}")
        info_cols[0].caption(safe_text(lead.get("industry")))
        info_cols[1].metric("Evidence sources", len(sources))
        info_cols[2].metric("Legacy draft", "Available" if email_body else "Not created")

        detail_research, detail_outreach = st.tabs(["Research dossier", "Outreach"])
        with detail_research:
            st.markdown(research_summary)
            if sources:
                with st.expander(f"Source register · {len(sources)}"):
                    for source in sources:
                        if not isinstance(source, dict):
                            continue
                        st.markdown(f"**{safe_text(source.get('source_id'))} · {safe_text(source.get('title'))}**")
                        st.caption(f"{safe_text(source.get('category'))} · {safe_text(source.get('published_at'), 'Publication date unavailable')}")
                        if source.get("url"):
                            st.markdown(f"[Open source]({source['url']})")
                        st.write(safe_text(source.get("snippet")))
                        st.divider()
        with detail_outreach:
            if email_body:
                st.markdown(f"**{safe_text(email_subject, 'No subject')}**")
                st.text_area("Existing draft", value=str(email_body), height=260, disabled=True)
            else:
                st.caption("No conventional outreach draft has been saved for this lead.")
            if st.button("Generate conventional draft", key=f"legacy_{lead_id}", disabled=not lead_id):
                try:
                    with st.spinner("Generating draft…"):
                        api_request("POST", f"outreach/{lead_id}/generate-email", timeout=(4, 90))
                    st.success("Draft generated.")
                    st.rerun()
                except RuntimeError as exc:
                    st.error(str(exc))

        st.divider()
        st.markdown("#### Agent workflow")
        st.caption("Creates an immutable research snapshot, evaluates up to three opportunities, and pauses for human review.")
        if st.button("Run evidence-backed workflow", type="primary", key=f"agent_{lead_id}", disabled=not lead_id):
            try:
                with st.spinner("Queueing agent run…"):
                    api_request("POST", "agent-runs/", json={"lead_id": lead_id})
                st.success("Agent run queued. Open Agent runs to follow its progress.")
                st.rerun()
            except RuntimeError as exc:
                st.error(str(exc))

with tab_runs:
    st.markdown("### Agent run review")
    st.caption("Inspect the evidence and validation outcome before recording a decision.")
    filter_options = ["All statuses", "queued", "running", "awaiting_approval", "approved", "rejected", "failed"]
    status_filter = st.selectbox("Filter runs", filter_options, label_visibility="collapsed")
    visible_runs = runs if status_filter == "All statuses" else [
        run for run in runs if run.get("status") == status_filter
    ]
    if not visible_runs:
        panel("No runs to show", "Start an evidence-backed workflow from a company's Lead research tab.")
    else:
        labels = {}
        for run in visible_runs:
            snapshot = run.get("input_snapshot") or {}
            company = safe_text(snapshot.get("company"), f"Lead #{run.get('lead_id')}")
            labels[f"{company} · {str(run.get('id', ''))[:8]} · {safe_text(run.get('status'))}"] = run
        selected_run_label = st.selectbox("Select a run", list(labels.keys()), label_visibility="collapsed")
        selected_run = labels[selected_run_label]
        st.markdown(
            f'<div style="display:flex;gap:12px;align-items:center;margin:4px 0 18px">'
            f'<span class="panel-title">{html.escape(safe_text((selected_run.get("input_snapshot") or {}).get("company")))}</span>'
            f'{status_pill(safe_text(selected_run.get("status"), "unknown"))}'
            f'</div>',
            unsafe_allow_html=True,
        )
        meta_cols = st.columns(4)
        meta_cols[0].caption("Run ID")
        meta_cols[0].code(str(selected_run.get("id", ""))[:18])
        meta_cols[1].caption("Current step")
        meta_cols[1].write(safe_text(selected_run.get("current_step")))
        meta_cols[2].caption("Attempts")
        meta_cols[2].write(f"{selected_run.get('attempt_count', 0)} / {selected_run.get('max_attempts', 0)}")
        meta_cols[3].caption("Created")
        meta_cols[3].write(format_date(selected_run.get("created_at")))

        render_run_detail(selected_run)

        current_status = selected_run.get("status")
        result = selected_run.get("result") if isinstance(selected_run.get("result"), dict) else {}
        draft = result.get("outreach_draft") if isinstance(result.get("outreach_draft"), dict) else None
        validation = result.get("outreach_validation") if isinstance(result.get("outreach_validation"), dict) else {}
        accepted = (result.get("opportunities") or {}).get("accepted") or []
        can_approve = (
            current_status == "awaiting_approval"
            and result.get("outcome") == "awaiting_approval"
            and bool(accepted)
            and bool(draft)
            and validation.get("valid") is True
        )

        if current_status == "awaiting_approval":
            st.divider()
            st.markdown("#### Record your decision")
            note = st.text_area("Review note (optional)", max_chars=2000, placeholder="Add context for this decision…")
            approve_col, reject_col = st.columns(2)
            with approve_col:
                if st.button("Approve draft", type="primary", use_container_width=True, disabled=not can_approve):
                    try:
                        api_request("POST", f"agent-runs/{selected_run['id']}/approve", json={"note": note or None})
                        st.success("Approval recorded. No email was sent.")
                        st.rerun()
                    except RuntimeError as exc:
                        st.error(str(exc))
            with reject_col:
                if st.button("Reject run", use_container_width=True):
                    try:
                        api_request("POST", f"agent-runs/{selected_run['id']}/reject", json={"note": note or None})
                        st.success("Rejection recorded.")
                        st.rerun()
                    except RuntimeError as exc:
                        st.error(str(exc))
            if not can_approve:
                st.caption("Approval is disabled because this run does not contain a validated outreach draft and accepted opportunity.")
        elif current_status in {"queued", "running"}:
            st.info("This run is still processing. Refresh the page to check for an update.")
            if st.button("Refresh run status"):
                st.rerun()
        elif selected_run.get("decision_note"):
            st.caption(f"Decision note · {selected_run['decision_note']}")

st.caption("Revenue Ops · Portfolio project · Evidence-led assistance, human-controlled decisions.")
