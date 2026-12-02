"""Deterministic provenance checks for agent-generated opportunities and drafts.

These checks deliberately reuse the research service's conservative evidence
rules. They are guardrails, not a semantic-entailment model; human review remains
required before any draft is approved.
"""
from datetime import datetime, timezone
import re
from typing import Any

from pydantic import ValidationError

from app.schemas.research import ResearchSource
from app.services.researcher import CLAIM_STOP_WORDS, ResearchService


def _text_requires_normalization(value: str) -> bool:
    """Detect mojibake or non-canonical typography in user-facing generated text."""
    return ResearchService._normalize_statement(value) != value


def _contains_unsupported_commercial_inference(value: str) -> bool:
    """Flag sales-intent claims that are not established by company evidence."""
    patterns = (
        # Unsupported inference that financial performance creates spend capacity.
        r"\b(?:healthy|strong|improved|robust)\s+(?:cash\s+flow|balance\s+sheet|financials?)\b",
        r"\b(?:potential|available|additional|greater|more)\s+(?:budget|spending\s+capacity|investment\s+capacity|financial\s+headroom)\b",
        r"\b(?:budget|spending\s+capacity|investment\s+capacity)\b.{0,60}\b(?:available|availability|for\s+(?:further|additional|new))\b",
        r"\bcapacity\s+to\s+invest\b",
        r"\bbudget(?:ing)?\s+(?:space|headroom|capacity)\b",
        r"\ballocat(?:e|es|ed|ing)\s+(?:more\s+)?resources?\b.{0,100}\b(?:leverage|accelerat|expand|scale)\b",
        # Unsupported inference that a named partnership grants access or a route to market.
        r"\bco[ -]?sell(?:ing)?\b",
        r"\bjoint\s+go[ -]?to[ -]?market\b",
        r"\bgo[ -]?to[ -]?market\s+(?:resources|access|channels?)\b",
        r"\baccess\s+.{0,50}\b(?:joint\s+)?(?:go[ -]?to[ -]?market|partner(?:ship)?|sales)\s+(?:resources|channels?|opportunities)\b",
        r"\b(?:leverage|leveraging|use|using)\s+.{0,70}\b(?:initiative|partnership)\b.{0,70}\b(?:our|own|vendor|solution|roadmap|offering)\b",
        r"\bplatform\s+for\s+(?:co[ -]?selling|third[ -]?party|external)\b",
        # Explicit third-party demand or procurement assumptions.
        r"\b(?:external|third.party|outside)\s+(?:vendors?|providers?|partners?)\b",
        r"\b(?:vendors?|providers?)\s+(?:could|can|may|might)\s+help\b",
        r"\b(?:potential|growing|strong|clear)\s+interest\s+(?:in|for)\s+(?:expanding|additional|new|external)\b",
        r"\bopening\s+doors?\s+to\s+(?:technology\s+)?(?:vendors?|providers?|partners?)\b",
        r"\b(?:buying|purchase|procurement)\s+intent\b",
        # A partnership announcement alone does not establish demand for outside help.
        r"\bpotential\s+collaboration\s+points?\b",
        r"\b(?:additional|outside|external|speciali[sz]ed)\s+"
        r"(?:expertise|capabilities|support)\b.{0,100}\b"
        r"(?:valuable|add\s+value|needed|useful|welcome)\b",
        r"\bwhere\b.{0,100}\b(?:additional|outside|external)\s+"
        r"(?:expertise|capabilities|support)\b",
        r"\b(?:could|may|might|will)\s+drive\s+demand\s+for\b.{0,120}\b(?:consulting|implementation|data[ -]?centric|technology|professional)\s+(?:solutions?|services?)\b",
        r"\bdemand\s+for\b.{0,120}\b(?:consulting|implementation|data[ -]?centric)\s+(?:solutions?|services?)\b",
        r"\bbenefit\s+from\b.{0,80}\b(?:partnership|initiative)\b.{0,40}\bresources?\b",
        r"\b(?:partnership|initiative)['’]s?\s+resources?\b",
    )
    return any(re.search(pattern, value, re.IGNORECASE) for pattern in patterns)


def _normalize_sources(
    sources: list[dict[str, Any]],
) -> tuple[dict[str, ResearchSource], list[str]]:
    by_id: dict[str, ResearchSource] = {}
    errors: list[str] = []
    for index, record in enumerate(sources):
        if not isinstance(record, dict):
            errors.append(f"source_{index}_invalid_record")
            continue
        raw = dict(record)
        raw.setdefault("retrieved_at", datetime.now(timezone.utc))
        try:
            source = ResearchSource.model_validate(raw)
        except (ValidationError, TypeError, ValueError):
            errors.append(f"source_{index}_invalid_schema")
            continue
        if not source.source_id or not source.source_id.strip():
            errors.append(f"source_{index}_missing_id")
            continue
        if source.source_id in by_id:
            errors.append(f"source_{index}_duplicate_id")
            continue
        by_id[source.source_id] = source
    return by_id, errors


def _financial_amounts(text: str) -> set[tuple[str, Any]]:
    """Extract currency amounts with equivalent written and abbreviated scales."""
    from decimal import Decimal

    scales = {
        "k": Decimal("1000"),
        "thousand": Decimal("1000"),
        "m": Decimal("1000000"),
        "mn": Decimal("1000000"),
        "million": Decimal("1000000"),
        "bn": Decimal("1000000000"),
        "billion": Decimal("1000000000"),
        "tn": Decimal("1000000000000"),
        "trillion": Decimal("1000000000000"),
    }
    pattern = re.compile(
        r"(?<![a-z0-9])(?P<currency>[$€£])?\s*"
        r"(?P<value>\d[\d,]*(?:\.\d+)?)\s*"
        r"(?P<unit>trillion|billion|million|thousand|tn|bn|mn|m|k)\b",
        re.IGNORECASE,
    )
    return {
        (
            (match.group("currency") or "").upper(),
            Decimal(match.group("value").replace(",", "")) *
            scales[match.group("unit").lower()],
        )
        for match in pattern.finditer(text)
    }


def _source_supports_claim(statement: str, source: ResearchSource) -> bool:
    # Search snippets commonly abbreviate financial scales (for example, "$1bn")
    # while a model may expand them ("$1 billion"). Compare canonical amounts
    # before applying the existing lexical/numeric checks so equivalent formats
    # match without treating different scales as interchangeable.
    claim_amounts = _financial_amounts(statement)
    evidence_amounts = _financial_amounts(source.snippet)
    if claim_amounts and not claim_amounts.issubset(evidence_amounts):
        return False

    expanded_snippet = re.sub(
        r"(?<=\d)\s*(bn|mn|tn)\b",
        lambda match: {
            "bn": " billion",
            "mn": " million",
            "tn": " trillion",
        }[match.group(1).lower()],
        source.snippet,
        flags=re.IGNORECASE,
    )
    matching_source = source.model_copy(update={"snippet": expanded_snippet})
    if not ResearchService._claim_source_supports(statement, matching_source):
        return False

    # The research service's general-purpose lexical threshold is intentionally
    # permissive for report synthesis. Agent-generated outreach needs a stronger
    # overlap requirement: matching only the company name must not validate an
    # otherwise unsupported assertion (for example, an invented "bottleneck").
    claim_terms = {
        term for term in re.findall(r"[a-z0-9]+", statement.casefold())
        if len(term) > 2 and term not in CLAIM_STOP_WORDS
    }
    evidence_terms = {
        term for term in re.findall(r"[a-z0-9]+", matching_source.snippet.casefold())
        if len(term) > 2 and term not in CLAIM_STOP_WORDS
    }
    overlap = len(claim_terms & evidence_terms)
    required_overlap = min(3, len(claim_terms))
    if not claim_terms or overlap < required_overlap:
        return False
    if overlap / len(claim_terms) < 0.6:
        return False
    if source.category in {"financials", "strategy"}:
        if ResearchService._is_stale_publication(source):
            return False
    if source.category == "financials":
        if not ResearchService._claim_reporting_period_is_supported(statement, source):
            return False
        if ResearchService._is_valuation_commentary(statement, source):
            return False
    if source.category == "strategy":
        if not ResearchService._claim_status_matches_source(statement, source):
            return False
        if not ResearchService._is_material_strategic_signal(statement, source):
            return False
        if ResearchService._is_stale_acquisition_claim(statement, source):
            return False
    return True


def validate_opportunities(
    candidates: list[dict[str, Any]],
    sources: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    """Accept only well-formed hypotheses with source-backed trigger statements."""
    source_by_id, source_errors = _normalize_sources(sources)
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for index, candidate in enumerate(candidates):
        reasons: list[str] = []
        if not isinstance(candidate, dict):
            rejected.append({
                "candidate_index": index,
                "reasons": ["invalid_candidate"],
            })
            continue

        opportunity_id = candidate.get("opportunity_id")
        title = candidate.get("title")
        trigger = candidate.get("trigger")
        why_relevant = candidate.get("why_relevant")
        conversation_angle = candidate.get("conversation_angle")
        source_ids = candidate.get("source_ids")

        if not isinstance(opportunity_id, str) or not opportunity_id.strip():
            reasons.append("missing_opportunity_id")
        elif opportunity_id in seen_ids:
            reasons.append("duplicate_opportunity_id")
        else:
            seen_ids.add(opportunity_id)

        for field, value in (
            ("title", title),
            ("trigger", trigger),
            ("why_relevant", why_relevant),
            ("conversation_angle", conversation_angle),
        ):
            if not isinstance(value, str) or not value.strip():
                reasons.append(f"missing_{field}")
        if isinstance(title, str) and len(title) > 160:
            reasons.append("title_too_long")
        if isinstance(trigger, str) and len(trigger) > 600:
            reasons.append("trigger_too_long")
        if isinstance(why_relevant, str) and len(why_relevant) > 600:
            reasons.append("why_relevant_too_long")
        if isinstance(conversation_angle, str) and len(conversation_angle) > 600:
            reasons.append("conversation_angle_too_long")

        if (
            not isinstance(source_ids, list)
            or not source_ids
            or any(not isinstance(item, str) or not item.strip() for item in source_ids)
            or len(set(source_ids)) != len(source_ids)
        ):
            reasons.append("invalid_source_ids")
            source_ids = []

        supporting_ids = []
        source_checks: list[dict[str, Any]] = []
        if isinstance(trigger, str) and trigger.strip() and source_ids:
            for source_id in source_ids:
                source = source_by_id.get(source_id)
                if source is None:
                    reasons.append("unknown_source_id")
                    source_checks.append({
                        "source_id": source_id,
                        "supported": False,
                        "reason": "unknown_source_id",
                    })
                    continue
                supported = _source_supports_claim(trigger, source)
                source_checks.append({
                    "source_id": source_id,
                    "supported": supported,
                    "reason": None if supported else "trigger_not_supported_by_source",
                })
                if supported:
                    supporting_ids.append(source_id)
                else:
                    reasons.append("trigger_not_supported_by_source")

        if any(
            isinstance(value, str) and _contains_unsupported_commercial_inference(value)
            for value in (why_relevant, conversation_angle)
        ):
            reasons.append("unsupported_commercial_inference")

        if source_errors:
            reasons.extend(source_errors)
        if not supporting_ids:
            reasons.append("no_supporting_evidence")

        if reasons:
            # Preserve bounded model output for reviewer diagnostics. Previously
            # the API exposed only a title and reason codes, making false negatives
            # impossible to distinguish from genuinely unsupported triggers.
            rejected.append({
                "opportunity_id": opportunity_id if isinstance(opportunity_id, str) else None,
                "title": title[:160] if isinstance(title, str) else None,
                "trigger": trigger[:600] if isinstance(trigger, str) else None,
                "why_relevant": why_relevant[:600] if isinstance(why_relevant, str) else None,
                "conversation_angle": (
                    conversation_angle[:600] if isinstance(conversation_angle, str) else None
                ),
                "source_ids": source_ids[:10] if isinstance(source_ids, list) else [],
                "source_checks": source_checks,
                "reasons": sorted(set(reasons)),
            })
            continue

        accepted.append({
            **candidate,
            "source_ids": supporting_ids,
            "validation_status": "accepted",
        })

    return {"accepted": accepted, "rejected": rejected}


def validate_outreach_draft(
    draft: dict[str, Any],
    accepted_opportunities: list[dict[str, Any]],
    sources: list[dict[str, Any]],
) -> dict[str, Any]:
    """Require explicit, source-grounded factual claims in a reviewable draft."""
    findings: list[dict[str, str]] = []
    if not isinstance(draft, dict):
        return {"valid": False, "findings": [{"code": "invalid_draft"}]}

    subject = draft.get("subject")
    body = draft.get("body")
    claims = draft.get("claims")
    if not isinstance(subject, str) or not subject.strip() or len(subject) > 255:
        findings.append({"code": "invalid_subject"})
    if not isinstance(body, str) or not body.strip() or len(body) > 8000:
        findings.append({"code": "invalid_body"})
    if isinstance(subject, str) and _text_requires_normalization(subject):
        findings.append({"code": "subject_text_not_normalized"})
    if isinstance(body, str) and _text_requires_normalization(body):
        findings.append({"code": "body_text_not_normalized"})
    if isinstance(body, str) or isinstance(subject, str):
        searchable_text = f"{subject or ''}\n{body or ''}"
        # A draft is not review-ready while template tokens remain unresolved.
        if re.search(r"\[[^\]]+\]|<\s*(?:company|name|recipient)[^>]*>", searchable_text, re.IGNORECASE):
            findings.append({"code": "unresolved_template_placeholder"})
        # Without a known sender identity, a dangling complimentary close is
        # an unfinished draft even when no explicit placeholder remains.
        if isinstance(body, str) and re.search(
            r"(?:^|\n)\s*(?:best regards|kind regards|regards|sincerely|thanks|thank you),?\s*$",
            body,
            re.IGNORECASE,
        ):
            findings.append({"code": "incomplete_email_signoff"})
        # Catch the specific malformed congratulatory construction that can
        # result from attaching a finite verb to a possessive noun phrase.
        if isinstance(body, str) and re.search(
            r"\bcongratulations\s+on\b.{0,180}\b"
            r"(?:revenue|sales|profit|earnings|growth)\s+"
            r"(?:rose|grew|increased|declined|fell|reached|beat)\b",
            body,
            re.IGNORECASE | re.DOTALL,
        ):
            findings.append({"code": "awkward_congratulatory_construction"})
    if isinstance(body, str) and _contains_unsupported_commercial_inference(body):
        findings.append({"code": "unsupported_commercial_inference"})
    if isinstance(subject, str) and _contains_unsupported_commercial_inference(subject):
        findings.append({"code": "unsupported_commercial_inference"})
    if not isinstance(claims, list) or not claims:
        findings.append({"code": "missing_claims"})
        claims = []

    allowed_source_ids = {
        source_id
        for opportunity in accepted_opportunities
        for source_id in opportunity.get("source_ids", [])
        if isinstance(source_id, str)
    }
    source_by_id, source_errors = _normalize_sources(sources)
    if source_errors:
        findings.append({"code": "invalid_evidence_snapshot"})

    for index, claim in enumerate(claims):
        if not isinstance(claim, dict):
            findings.append({"code": f"claim_{index}_invalid"})
            continue
        statement = claim.get("statement")
        source_ids = claim.get("source_ids")
        if not isinstance(statement, str) or not statement.strip():
            findings.append({"code": f"claim_{index}_missing_statement"})
            continue
        if _text_requires_normalization(statement):
            findings.append({"code": f"claim_{index}_text_not_normalized"})
        if not isinstance(body, str) or statement.casefold() not in body.casefold():
            findings.append({"code": f"claim_{index}_not_in_body"})
        if (
            not isinstance(source_ids, list)
            or not source_ids
            or any(not isinstance(item, str) for item in source_ids)
        ):
            findings.append({"code": f"claim_{index}_invalid_source_ids"})
            continue
        if any(source_id not in allowed_source_ids for source_id in source_ids):
            findings.append({"code": f"claim_{index}_source_not_from_accepted_opportunity"})
            continue

        supported = False
        for source_id in source_ids:
            source = source_by_id.get(source_id)
            if source and _source_supports_claim(statement, source):
                supported = True
                break
        if not supported:
            findings.append({"code": f"claim_{index}_unsupported"})

    return {
        "valid": not findings,
        "findings": findings,
        "validated_claim_count": len(claims) if not findings else 0,
    }
