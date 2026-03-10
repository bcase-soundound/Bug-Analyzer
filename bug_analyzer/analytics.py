"""Analytics engine — version risk scoring, timelines, and component breakdown."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from .models import Bug


# ── Version-level analytics ──────────────────────────────────────────


@dataclass
class VersionTimeline:
    """Monthly open / resolved counts for a version."""

    month: str  # "YYYY-MM"
    opened: int = 0
    resolved: int = 0

    @property
    def net_open(self) -> int:
        return self.opened - self.resolved


@dataclass
class VersionAnalytics:
    """Aggregated analytics for a single product version."""

    version: str
    total_bugs: int = 0
    open_bugs: int = 0
    resolved_bugs: int = 0
    by_priority: dict[str, int] = field(default_factory=dict)
    by_status: dict[str, int] = field(default_factory=dict)
    by_component: dict[str, int] = field(default_factory=dict)
    timeline: list[VersionTimeline] = field(default_factory=list)
    avg_resolution_days: Optional[float] = None
    median_resolution_days: Optional[float] = None
    risk_score: float = 0.0
    risk_label: str = "Unknown"
    open_blockers: int = 0
    open_criticals: int = 0


def analyse_version(version: str, bugs: list[Bug]) -> VersionAnalytics:
    """Compute analytics for all *bugs* that relate to *version*."""
    relevant = [
        b for b in bugs
        if version in b.affects_versions or version in b.fix_versions
    ]
    if not relevant:
        return VersionAnalytics(version=version)

    open_bugs = [b for b in relevant if b.is_open]
    resolved_bugs = [b for b in relevant if not b.is_open]
    resolution_days = [b.resolution_days for b in resolved_bugs if b.resolution_days is not None]

    # Priority / status / component counts
    priority_counts = Counter(b.priority for b in relevant)
    status_counts = Counter(b.status for b in relevant)
    component_counts: Counter[str] = Counter()
    for b in relevant:
        component_counts.update(b.components)

    # Monthly timeline
    monthly: dict[str, dict[str, int]] = defaultdict(lambda: {"opened": 0, "resolved": 0})
    for b in relevant:
        m = b.created.strftime("%Y-%m")
        monthly[m]["opened"] += 1
    for b in resolved_bugs:
        if b.resolved:
            m = b.resolved.strftime("%Y-%m")
            monthly[m]["resolved"] += 1
    timeline = [
        VersionTimeline(month=m, opened=v["opened"], resolved=v["resolved"])
        for m, v in sorted(monthly.items())
    ]

    avg_res = (sum(resolution_days) / len(resolution_days)) if resolution_days else None
    median_res = _median(resolution_days) if resolution_days else None

    open_blockers = sum(1 for b in open_bugs if b.priority.lower() == "blocker")
    open_criticals = sum(1 for b in open_bugs if b.priority.lower() == "critical")

    risk = compute_risk_score(
        open_count=len(open_bugs),
        total_count=len(relevant),
        open_blockers=open_blockers,
        open_criticals=open_criticals,
        avg_resolution_days=avg_res,
    )

    return VersionAnalytics(
        version=version,
        total_bugs=len(relevant),
        open_bugs=len(open_bugs),
        resolved_bugs=len(resolved_bugs),
        by_priority=dict(priority_counts),
        by_status=dict(status_counts),
        by_component=dict(component_counts.most_common()),
        timeline=timeline,
        avg_resolution_days=round(avg_res, 1) if avg_res else None,
        median_resolution_days=round(median_res, 1) if median_res else None,
        risk_score=risk,
        risk_label=risk_label(risk),
        open_blockers=open_blockers,
        open_criticals=open_criticals,
    )


# ── Cross-version comparison ─────────────────────────────────────────


def compare_versions(bugs: list[Bug], versions: list[str]) -> list[VersionAnalytics]:
    """Return analytics for each version in *versions*, sorted by risk descending."""
    results = [analyse_version(v, bugs) for v in versions]
    results.sort(key=lambda a: a.risk_score, reverse=True)
    return results


# ── Component analytics ──────────────────────────────────────────────


@dataclass
class ComponentAnalytics:
    component: str
    total: int = 0
    open: int = 0
    by_priority: dict[str, int] = field(default_factory=dict)


def analyse_components(bugs: list[Bug]) -> list[ComponentAnalytics]:
    """Break down bugs by component."""
    by_comp: dict[str, list[Bug]] = defaultdict(list)
    for b in bugs:
        for c in b.components:
            by_comp[c].append(b)
    results = []
    for comp, comp_bugs in sorted(by_comp.items()):
        results.append(ComponentAnalytics(
            component=comp,
            total=len(comp_bugs),
            open=sum(1 for b in comp_bugs if b.is_open),
            by_priority=dict(Counter(b.priority for b in comp_bugs)),
        ))
    results.sort(key=lambda c: c.total, reverse=True)
    return results


# ── Risk scoring ─────────────────────────────────────────────────────


def compute_risk_score(
    *,
    open_count: int,
    total_count: int,
    open_blockers: int,
    open_criticals: int,
    avg_resolution_days: float | None,
) -> float:
    """Compute a 0–100 risk score for a version.

    Factors:
    - Ratio of open to total bugs  (weight 30)
    - Open blockers               (weight 30, each adds 15 pts, capped)
    - Open criticals              (weight 20, each adds 5 pts, capped)
    - Slow resolution time         (weight 20)
    """
    if total_count == 0:
        return 0.0

    open_ratio_score = min((open_count / total_count) * 30, 30)
    blocker_score = min(open_blockers * 15, 30)
    critical_score = min(open_criticals * 5, 20)
    resolution_score = 0.0
    if avg_resolution_days is not None:
        resolution_score = min(avg_resolution_days / 5, 20)  # 100+ days → max 20

    return round(open_ratio_score + blocker_score + critical_score + resolution_score, 1)


def risk_label(score: float) -> str:
    if score >= 70:
        return "Critical"
    if score >= 50:
        return "High"
    if score >= 30:
        return "Medium"
    if score >= 10:
        return "Low"
    return "Minimal"


# ── Helpers ──────────────────────────────────────────────────────────


def _median(values: list[float]) -> float:
    s = sorted(values)
    n = len(s)
    if n % 2 == 1:
        return s[n // 2]
    return (s[n // 2 - 1] + s[n // 2]) / 2
