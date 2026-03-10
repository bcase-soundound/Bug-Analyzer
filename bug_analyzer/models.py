"""Domain models for bug analysis."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from dateutil.parser import parse as parse_date


@dataclass
class Comment:
    author: str
    created: datetime
    body: str


@dataclass
class Bug:
    """Represents a single Jira bug with all relevant fields."""

    key: str
    summary: str
    status: str
    priority: str
    created: datetime
    updated: datetime
    resolved: Optional[datetime]
    resolution: Optional[str]
    affects_versions: list[str]
    fix_versions: list[str]
    components: list[str]
    labels: list[str]
    assignee: Optional[str]
    reporter: Optional[str]
    description: str
    comments: list[Comment] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict) -> Bug:
        """Create a Bug from the dict returned by JiraClient."""
        return cls(
            key=data["key"],
            summary=data["summary"],
            status=data["status"],
            priority=data["priority"],
            created=parse_date(data["created"]),
            updated=parse_date(data["updated"]),
            resolved=parse_date(data["resolved"]) if data.get("resolved") else None,
            resolution=data.get("resolution"),
            affects_versions=data.get("affects_versions", []),
            fix_versions=data.get("fix_versions", []),
            components=data.get("components", []),
            labels=data.get("labels", []),
            assignee=data.get("assignee"),
            reporter=data.get("reporter"),
            description=data.get("description", ""),
            comments=[
                Comment(
                    author=c["author"],
                    created=parse_date(c["created"]),
                    body=c["body"],
                )
                for c in data.get("comments", [])
            ],
        )

    @property
    def is_open(self) -> bool:
        return self.status.lower() not in ("closed", "resolved", "done")

    @property
    def resolution_days(self) -> Optional[float]:
        if self.resolved:
            return (self.resolved - self.created).total_seconds() / 86400
        return None

    @property
    def priority_weight(self) -> int:
        """Numeric weight — higher means more severe."""
        weights = {
            "blocker": 5,
            "critical": 4,
            "major": 3,
            "minor": 2,
            "trivial": 1,
        }
        return weights.get(self.priority.lower(), 2)
