"""Jira API client for fetching bug data."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Iterator

from jira import JIRA


@dataclass
class JiraConfig:
    """Connection configuration for a Jira instance."""

    server: str = field(default_factory=lambda: os.environ.get("JIRA_SERVER", ""))
    email: str = field(default_factory=lambda: os.environ.get("JIRA_EMAIL", ""))
    api_token: str = field(default_factory=lambda: os.environ.get("JIRA_API_TOKEN", ""))

    def validate(self) -> list[str]:
        missing = []
        if not self.server:
            missing.append("JIRA_SERVER")
        if not self.email:
            missing.append("JIRA_EMAIL")
        if not self.api_token:
            missing.append("JIRA_API_TOKEN")
        return missing


class JiraClient:
    """Thin wrapper around the jira library focused on bug retrieval."""

    # Fields we always request from Jira
    FIELDS = [
        "summary",
        "status",
        "priority",
        "created",
        "updated",
        "resolutiondate",
        "resolution",
        "versions",        # Affects versions
        "fixVersions",     # Fix versions
        "components",
        "labels",
        "assignee",
        "reporter",
        "description",
        "comment",
        "issuetype",
    ]

    def __init__(self, config: JiraConfig | None = None) -> None:
        self.config = config or JiraConfig()
        missing = self.config.validate()
        if missing:
            raise ValueError(
                f"Missing Jira configuration: {', '.join(missing)}. "
                "Set them as environment variables or pass a JiraConfig."
            )
        self._jira = JIRA(
            server=self.config.server,
            basic_auth=(self.config.email, self.config.api_token),
        )

    def fetch_bugs(
        self,
        project: str,
        *,
        version: str | None = None,
        max_results: int = 0,
    ) -> Iterator[dict]:
        """Yield raw issue dicts for bugs in *project*.

        Parameters
        ----------
        project:
            The Jira project key (e.g. ``"MYPROJ"``).
        version:
            If given, restrict to bugs where this version appears in either
            *Affects versions* or *Fix versions*.
        max_results:
            Maximum issues to return. ``0`` means all.
        """
        jql_parts = [f'project = "{project}"', 'issuetype = Bug']
        if version:
            jql_parts.append(
                f'(affectedVersion = "{version}" OR fixVersion = "{version}")'
            )
        jql = " AND ".join(jql_parts) + " ORDER BY created DESC"

        start = 0
        page_size = 100
        fetched = 0
        while True:
            results = self._jira.search_issues(
                jql,
                startAt=start,
                maxResults=page_size,
                fields=",".join(self.FIELDS),
                expand="changelog",
            )
            if not results:
                break
            for issue in results:
                yield self._normalise(issue)
                fetched += 1
                if max_results and fetched >= max_results:
                    return
            start += len(results)
            if start >= results.total:
                break

    def fetch_versions(self, project: str) -> list[dict]:
        """Return all versions defined in *project*."""
        versions = self._jira.project_versions(project)
        return [
            {
                "id": v.id,
                "name": v.name,
                "released": getattr(v, "released", False),
                "release_date": getattr(v, "releaseDate", None),
                "archived": getattr(v, "archived", False),
            }
            for v in sorted(versions, key=lambda v: v.name)
        ]

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _normalise(issue) -> dict:
        """Convert a ``jira.Issue`` into a plain dict."""
        f = issue.fields
        return {
            "key": issue.key,
            "summary": f.summary,
            "status": str(f.status),
            "priority": str(f.priority) if f.priority else "None",
            "created": str(f.created),
            "updated": str(f.updated),
            "resolved": str(f.resolutiondate) if f.resolutiondate else None,
            "resolution": str(f.resolution) if f.resolution else None,
            "affects_versions": [v.name for v in (f.versions or [])],
            "fix_versions": [v.name for v in (f.fixVersions or [])],
            "components": [c.name for c in (f.components or [])],
            "labels": list(f.labels or []),
            "assignee": str(f.assignee) if f.assignee else None,
            "reporter": str(f.reporter) if f.reporter else None,
            "description": f.description or "",
            "comments": [
                {
                    "author": str(c.author),
                    "created": str(c.created),
                    "body": c.body,
                }
                for c in (f.comment.comments if f.comment else [])
            ],
        }
