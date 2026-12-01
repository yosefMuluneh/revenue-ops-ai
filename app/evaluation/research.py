"""Deterministic evaluation for evidence-grounded company research reports.

This module evaluates rendered CompanyResearchResult objects without calling an
LLM or any external service. It deliberately measures observable report
properties; it is not a substitute for human review of semantic correctness.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Iterable

from app.schemas.research import CompanyResearchResult
from app.services.researcher import ResearchService

SECTION_CATEGORIES = {
    "Financial & News Triggers": {"financials"},
    "Strategic Shifts": {"strategy"},
    "Personalization Hooks": {"leadership"},
}
HEADING_RE = re.compile(r"^###\\s+(.+?)\\s*$")
CITATION_RE = re.compile(r"\\[(S\\d+)\\]")
BULLET_RE = re.compile(r"^\\s*[-*]\\s+(.+?)\\s*$")


@dataclass(frozen=True)
class ExpectedFact:
    """A deterministic benchmark fact represented by required normalized terms."""

    fact_id: str
    section: str
    required_terms: tuple[str, ...]


@dataclass(frozen=True)
class EvaluationMetrics:
    case_id: str
    claim_count: int
    cited_claim_count: int
    citation_count: int
    valid_citation_count: int
    grounded_claim_count: int
    expected_fact_count: int
    matched_fact_count: int
    citation_coverage: float
    citation_validity: float
    claim_grounding_precision: float
    expected_fact_recall: float
    insufficient_evidence_expected: bool
    insufficient_evidence_correct: bool | None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class _ReportClaim:
    section: str
    text: str
    source_ids: tuple[str, ...]


def _parse_report(markdown: str) -> list[_ReportClaim]:
    claims: list[_ReportClaim] = []
    section = ""
    for line in markdown.splitlines():
        heading = HEADING_RE.match(line)
        if heading:
            section = heading.group(1).strip()
            continue
        bullet = BULLET_RE.match(line)
        if not bullet or section not in SECTION_CATEGORIES:
            continue
        raw = bullet.group(1)
        source_ids = tuple(dict.fromkeys(CITATION_RE.findall(raw)))
        text = CITATION_RE.sub("", raw).strip()
        if text and not text.lower().startswith("insufficient evidence"):
            claims.append(_ReportClaim(section, text, source_ids))
    return claims


def _normalized_terms(text: str) -> set[str]:
    return {term for term in re.findall(r"[a-z0-9]+", text.casefold())}


def evaluate_research_result(
    result: CompanyResearchResult,
    *,
    case_id: str,
    expected_facts: Iterable[ExpectedFact] = (),
    expect_insufficient_evidence: bool = False,
) -> EvaluationMetrics:
    """Score citation integrity, conservative snippet support, and fact recall."""
    claims = _parse_report(result.summary)
    sources = {source.source_id: source for source in result.sources if source.source_id}
    citation_ids = [source_id for claim in claims for source_id in claim.source_ids]
    cited_claim_count = sum(bool(claim.source_ids) for claim in claims)
    valid_citation_count = sum(source_id in sources for source_id in citation_ids)

    grounded_claim_count = 0
    for claim in claims:
        allowed_categories = SECTION_CATEGORIES[claim.section]
        for source_id in claim.source_ids:
            source = sources.get(source_id)
            if source is None:
                continue
            if allowed_categories is not None and source.category not in allowed_categories:
                continue
            if ResearchService._claim_source_supports(claim.text, source):
                grounded_claim_count += 1
                break

    facts = tuple(expected_facts)
    matched_fact_count = 0
    for fact in facts:
        required = set().union(*(_normalized_terms(term) for term in fact.required_terms))
        if any(
            claim.section == fact.section
            and required.issubset(_normalized_terms(claim.text))
            for claim in claims
        ):
            matched_fact_count += 1

    claim_count = len(claims)
    citation_count = len(citation_ids)
    no_claims = claim_count == 0
    return EvaluationMetrics(
        case_id=case_id,
        claim_count=claim_count,
        cited_claim_count=cited_claim_count,
        citation_count=citation_count,
        valid_citation_count=valid_citation_count,
        grounded_claim_count=grounded_claim_count,
        expected_fact_count=len(facts),
        matched_fact_count=matched_fact_count,
        citation_coverage=(cited_claim_count / claim_count) if claim_count else 1.0,
        citation_validity=(valid_citation_count / citation_count) if citation_count else 1.0,
        claim_grounding_precision=(grounded_claim_count / claim_count) if claim_count else 1.0,
        expected_fact_recall=(matched_fact_count / len(facts)) if facts else 1.0,
        insufficient_evidence_expected=expect_insufficient_evidence,
        insufficient_evidence_correct=(no_claims if expect_insufficient_evidence else None),
    )
