"""Tests for the analytics engine."""

from datetime import datetime, timezone

import pytest

from bug_analyzer.analytics import (
    analyse_components,
    analyse_version,
    compare_versions,
    compute_risk_score,
    risk_label,
)
from bug_analyzer.models import Bug


def _make_bug(
    key="TEST-1",
    status="Open",
    priority="Major",
    affects=None,
    fix=None,
    components=None,
    created="2025-01-15T10:00:00+00:00",
    resolved=None,
) -> Bug:
    return Bug(
        key=key,
        summary=f"Bug {key}",
        status=status,
        priority=priority,
        created=datetime.fromisoformat(created),
        updated=datetime.fromisoformat(created),
        resolved=datetime.fromisoformat(resolved) if resolved else None,
        resolution="Fixed" if resolved else None,
        affects_versions=affects or [],
        fix_versions=fix or [],
        components=components or [],
        labels=[],
        assignee=None,
        reporter=None,
        description="Test description",
        comments=[],
    )


class TestRiskScore:
    def test_zero_total(self):
        assert compute_risk_score(
            open_count=0, total_count=0, open_blockers=0,
            open_criticals=0, avg_resolution_days=None,
        ) == 0.0

    def test_all_open(self):
        score = compute_risk_score(
            open_count=10, total_count=10, open_blockers=0,
            open_criticals=0, avg_resolution_days=None,
        )
        assert score == 30.0  # 100% open ratio * 30

    def test_blockers_add_risk(self):
        base = compute_risk_score(
            open_count=5, total_count=10, open_blockers=0,
            open_criticals=0, avg_resolution_days=None,
        )
        with_blockers = compute_risk_score(
            open_count=5, total_count=10, open_blockers=2,
            open_criticals=0, avg_resolution_days=None,
        )
        assert with_blockers > base

    def test_slow_resolution_adds_risk(self):
        fast = compute_risk_score(
            open_count=5, total_count=10, open_blockers=0,
            open_criticals=0, avg_resolution_days=5,
        )
        slow = compute_risk_score(
            open_count=5, total_count=10, open_blockers=0,
            open_criticals=0, avg_resolution_days=50,
        )
        assert slow > fast


class TestRiskLabel:
    def test_labels(self):
        assert risk_label(80) == "Critical"
        assert risk_label(55) == "High"
        assert risk_label(35) == "Medium"
        assert risk_label(15) == "Low"
        assert risk_label(5) == "Minimal"


class TestAnalyseVersion:
    def test_basic(self):
        bugs = [
            _make_bug("T-1", affects=["1.0"], status="Open", priority="Blocker"),
            _make_bug("T-2", affects=["1.0"], status="Resolved", priority="Minor",
                       resolved="2025-02-01T10:00:00+00:00"),
            _make_bug("T-3", fix=["1.0"], status="Open", priority="Critical"),
        ]
        va = analyse_version("1.0", bugs)
        assert va.total_bugs == 3
        assert va.open_bugs == 2
        assert va.resolved_bugs == 1
        assert va.open_blockers == 1
        assert va.open_criticals == 1
        assert va.risk_score > 0

    def test_no_bugs(self):
        va = analyse_version("9.9", [])
        assert va.total_bugs == 0
        assert va.risk_score == 0.0

    def test_timeline(self):
        bugs = [
            _make_bug("T-1", affects=["2.0"], created="2025-01-10T00:00:00+00:00"),
            _make_bug("T-2", affects=["2.0"], created="2025-01-20T00:00:00+00:00"),
            _make_bug("T-3", affects=["2.0"], created="2025-02-05T00:00:00+00:00",
                       status="Resolved", resolved="2025-02-10T00:00:00+00:00"),
        ]
        va = analyse_version("2.0", bugs)
        assert len(va.timeline) == 2  # Jan and Feb
        jan = va.timeline[0]
        assert jan.month == "2025-01"
        assert jan.opened == 2


class TestCompareVersions:
    def test_sorted_by_risk(self):
        bugs = [
            _make_bug("T-1", affects=["1.0"], status="Open", priority="Blocker"),
            _make_bug("T-2", affects=["2.0"], status="Resolved", resolved="2025-02-01T00:00:00+00:00"),
        ]
        results = compare_versions(bugs, ["1.0", "2.0"])
        assert results[0].version == "1.0"  # Higher risk first


class TestAnalyseComponents:
    def test_component_breakdown(self):
        bugs = [
            _make_bug("T-1", components=["Auth", "API"]),
            _make_bug("T-2", components=["Auth"]),
            _make_bug("T-3", components=["UI"]),
        ]
        comps = analyse_components(bugs)
        assert comps[0].component == "Auth"
        assert comps[0].total == 2
