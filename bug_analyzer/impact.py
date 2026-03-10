"""Bug impact analyser — derives severity/impact insights from descriptions and comments."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from .models import Bug

# ── Keyword dictionaries ─────────────────────────────────────────────

# Words/phrases that signal high user-facing impact
_HIGH_IMPACT_KEYWORDS = [
    r"\bdata.?loss\b",
    r"\bcorrupt",
    r"\bcrash(es|ed|ing)?\b",
    r"\bsecurity\b",
    r"\bvulnerab",
    r"\bexploit",
    r"\bprivilege.?escalat",
    r"\bdenial.?of.?service\b",
    r"\bremote.?code.?exec",
    r"\bregress(ion|ed)\b",
    r"\bblock(s|ed|ing)?\b",
    r"\bbreak(s|ing)?\b",
    r"\bsevere\b",
    r"\bcritical\b",
    r"\bdeadlock\b",
    r"\boop[ms]\b",
    r"\bunrecoverable\b",
]

_MODERATE_IMPACT_KEYWORDS = [
    r"\bworkaround\b",
    r"\bperformance\b",
    r"\bslow(er|ness|ing)?\b",
    r"\btimeout\b",
    r"\berror\b",
    r"\bfail(s|ed|ure|ing)?\b",
    r"\binconsistent\b",
    r"\bunexpected\b",
    r"\bmissing\b",
    r"\bincorrect\b",
    r"\bwrong\b",
]

_LOW_IMPACT_KEYWORDS = [
    r"\bcosmetic\b",
    r"\btypo\b",
    r"\bui\b",
    r"\blabel\b",
    r"\balignment\b",
    r"\bminor\b",
    r"\btrivial\b",
    r"\bdocumentation\b",
]

_COMPILED_HIGH = [re.compile(p, re.IGNORECASE) for p in _HIGH_IMPACT_KEYWORDS]
_COMPILED_MOD = [re.compile(p, re.IGNORECASE) for p in _MODERATE_IMPACT_KEYWORDS]
_COMPILED_LOW = [re.compile(p, re.IGNORECASE) for p in _LOW_IMPACT_KEYWORDS]


# ── Data structures ──────────────────────────────────────────────────


@dataclass
class ImpactSignal:
    """A single keyword/phrase match found in text."""
    keyword: str
    severity: str  # "high", "moderate", "low"
    source: str    # "description" or "comment"
    snippet: str   # surrounding context


@dataclass
class BugImpact:
    """Impact assessment for a single bug."""
    bug_key: str
    summary: str
    priority: str
    status: str
    signals: list[ImpactSignal] = field(default_factory=list)
    impact_score: float = 0.0
    impact_level: str = "Unknown"
    has_workaround: bool = False
    is_regression: bool = False
    affected_components: list[str] = field(default_factory=list)
    comment_count: int = 0
    description_length: int = 0


# ── Analysis ─────────────────────────────────────────────────────────


def analyse_bug_impact(bug: Bug) -> BugImpact:
    """Scan a bug's description and comments for impact signals."""
    impact = BugImpact(
        bug_key=bug.key,
        summary=bug.summary,
        priority=bug.priority,
        status=bug.status,
        affected_components=bug.components,
        comment_count=len(bug.comments),
        description_length=len(bug.description),
    )

    # Scan description
    _scan_text(bug.description, "description", impact)
    # Also scan the summary line
    _scan_text(bug.summary, "description", impact)

    # Scan each comment
    for comment in bug.comments:
        _scan_text(comment.body, "comment", impact)

    # Derived flags
    impact.has_workaround = any(s.keyword == "workaround" for s in impact.signals)
    impact.is_regression = any(
        "regress" in s.keyword for s in impact.signals
    )

    # Score
    impact.impact_score = _compute_impact_score(bug, impact)
    impact.impact_level = _impact_level(impact.impact_score)
    return impact


def analyse_bugs_impact(bugs: list[Bug]) -> list[BugImpact]:
    """Analyse all bugs and return sorted by impact_score descending."""
    results = [analyse_bug_impact(b) for b in bugs]
    results.sort(key=lambda i: i.impact_score, reverse=True)
    return results


# ── Helpers ──────────────────────────────────────────────────────────


def _scan_text(text: str, source: str, impact: BugImpact) -> None:
    if not text:
        return
    for pat in _COMPILED_HIGH:
        for m in pat.finditer(text):
            impact.signals.append(ImpactSignal(
                keyword=m.group(),
                severity="high",
                source=source,
                snippet=_snippet(text, m.start(), m.end()),
            ))
    for pat in _COMPILED_MOD:
        for m in pat.finditer(text):
            impact.signals.append(ImpactSignal(
                keyword=m.group(),
                severity="moderate",
                source=source,
                snippet=_snippet(text, m.start(), m.end()),
            ))
    for pat in _COMPILED_LOW:
        for m in pat.finditer(text):
            impact.signals.append(ImpactSignal(
                keyword=m.group(),
                severity="low",
                source=source,
                snippet=_snippet(text, m.start(), m.end()),
            ))


def _snippet(text: str, start: int, end: int, window: int = 80) -> str:
    """Return a context window around the match."""
    s = max(0, start - window)
    e = min(len(text), end + window)
    fragment = text[s:e].replace("\n", " ").strip()
    if s > 0:
        fragment = "..." + fragment
    if e < len(text):
        fragment = fragment + "..."
    return fragment


def _compute_impact_score(bug: Bug, impact: BugImpact) -> float:
    """0-100 score combining priority, signal severity, and activity."""
    # Base from priority
    base = bug.priority_weight * 8  # 8-40

    # Signal severity points
    high_count = sum(1 for s in impact.signals if s.severity == "high")
    mod_count = sum(1 for s in impact.signals if s.severity == "moderate")
    signal_score = min(high_count * 6 + mod_count * 2, 35)

    # Regression bonus
    regression_bonus = 10 if impact.is_regression else 0

    # Activity: many comments suggest broad impact / attention
    activity_score = min(impact.comment_count * 1.5, 10)

    # Still-open penalty (unresolved bugs are riskier)
    open_penalty = 5 if bug.is_open else 0

    total = base + signal_score + regression_bonus + activity_score + open_penalty
    return round(min(total, 100), 1)


def _impact_level(score: float) -> str:
    if score >= 70:
        return "Critical"
    if score >= 50:
        return "High"
    if score >= 30:
        return "Moderate"
    if score >= 15:
        return "Low"
    return "Minimal"
