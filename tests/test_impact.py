"""Tests for the impact analyser."""

from datetime import datetime, timezone

from bug_analyzer.impact import analyse_bug_impact, analyse_bugs_impact
from bug_analyzer.models import Bug, Comment


def _make_bug(
    key="TEST-1",
    summary="Test bug",
    priority="Major",
    status="Open",
    description="",
    comments=None,
) -> Bug:
    return Bug(
        key=key,
        summary=summary,
        status=status,
        priority=priority,
        created=datetime(2025, 1, 15, tzinfo=timezone.utc),
        updated=datetime(2025, 1, 15, tzinfo=timezone.utc),
        resolved=None,
        resolution=None,
        affects_versions=["1.0"],
        fix_versions=[],
        components=["Core"],
        labels=[],
        assignee=None,
        reporter=None,
        description=description,
        comments=comments or [],
    )


class TestBugImpact:
    def test_high_signal_in_description(self):
        bug = _make_bug(description="This causes a crash when loading data")
        impact = analyse_bug_impact(bug)
        high_signals = [s for s in impact.signals if s.severity == "high"]
        assert any("crash" in s.keyword.lower() for s in high_signals)
        assert impact.impact_score > 0

    def test_regression_detected(self):
        bug = _make_bug(description="This is a regression from version 0.9")
        impact = analyse_bug_impact(bug)
        assert impact.is_regression

    def test_workaround_detected(self):
        comment = Comment(
            author="dev",
            created=datetime(2025, 1, 16, tzinfo=timezone.utc),
            body="A workaround is to disable the cache",
        )
        bug = _make_bug(comments=[comment])
        impact = analyse_bug_impact(bug)
        assert impact.has_workaround

    def test_data_loss_scores_high(self):
        bug = _make_bug(
            priority="Blocker",
            description="Users experience data loss when saving",
        )
        impact = analyse_bug_impact(bug)
        assert impact.impact_level in ("Critical", "High")

    def test_cosmetic_scores_low(self):
        bug = _make_bug(
            priority="Trivial",
            description="Cosmetic issue with button alignment",
        )
        impact = analyse_bug_impact(bug)
        assert impact.impact_score < 50

    def test_sort_order(self):
        bugs = [
            _make_bug("T-1", priority="Trivial", description="Minor typo"),
            _make_bug("T-2", priority="Blocker", description="System crash with data loss"),
        ]
        results = analyse_bugs_impact(bugs)
        assert results[0].bug_key == "T-2"  # Higher impact first

    def test_comment_activity_adds_score(self):
        no_comments = _make_bug(description="Some error occurred")
        with_comments = _make_bug(
            description="Some error occurred",
            comments=[
                Comment("u1", datetime(2025, 1, 16, tzinfo=timezone.utc), "Me too"),
                Comment("u2", datetime(2025, 1, 17, tzinfo=timezone.utc), "Same here"),
                Comment("u3", datetime(2025, 1, 18, tzinfo=timezone.utc), "Blocking us"),
            ],
        )
        imp_no = analyse_bug_impact(no_comments)
        imp_with = analyse_bug_impact(with_comments)
        assert imp_with.impact_score > imp_no.impact_score
