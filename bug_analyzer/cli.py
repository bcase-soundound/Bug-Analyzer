"""CLI entry-point — rich-formatted Jira bug analytics."""

from __future__ import annotations

import sys

import click
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .analytics import (
    VersionAnalytics,
    analyse_components,
    analyse_version,
    compare_versions,
)
from .impact import analyse_bugs_impact, BugImpact
from .jira_client import JiraClient, JiraConfig
from .models import Bug

console = Console()


# ── Helpers ──────────────────────────────────────────────────────────


def _load_bugs(client: JiraClient, project: str, version: str | None, max_results: int) -> list[Bug]:
    """Fetch bugs from Jira and convert to Bug models."""
    with console.status("[bold green]Fetching bugs from Jira..."):
        raw = list(client.fetch_bugs(project, version=version, max_results=max_results))
    console.print(f"Fetched [bold]{len(raw)}[/bold] bugs.")
    return [Bug.from_dict(r) for r in raw]


def _risk_colour(label: str) -> str:
    return {
        "Critical": "bold red",
        "High": "red",
        "Medium": "yellow",
        "Low": "green",
        "Minimal": "dim green",
    }.get(label, "white")


def _impact_colour(level: str) -> str:
    return {
        "Critical": "bold red",
        "High": "red",
        "Moderate": "yellow",
        "Low": "green",
        "Minimal": "dim green",
    }.get(level, "white")


def _spark_bar(value: int, max_value: int, width: int = 20) -> str:
    """Simple text bar chart."""
    if max_value == 0:
        return ""
    filled = round(value / max_value * width)
    return "█" * filled + "░" * (width - filled)


# ── CLI group ────────────────────────────────────────────────────────


@click.group()
@click.option("--server", envvar="JIRA_SERVER", help="Jira server URL")
@click.option("--email", envvar="JIRA_EMAIL", help="Jira email")
@click.option("--token", envvar="JIRA_API_TOKEN", help="Jira API token")
@click.pass_context
def main(ctx: click.Context, server: str, email: str, token: str) -> None:
    """Jira Bug Analyzer — version risk, timeline & impact insights."""
    ctx.ensure_object(dict)
    ctx.obj["config"] = JiraConfig(
        server=server or "",
        email=email or "",
        api_token=token or "",
    )


# ── version-report ───────────────────────────────────────────────────


@main.command("version-report")
@click.argument("project")
@click.argument("version")
@click.option("--max-results", "-n", default=0, help="Max bugs to fetch (0 = all)")
@click.pass_context
def version_report(ctx: click.Context, project: str, version: str, max_results: int) -> None:
    """Full analytics report for a single version."""
    client = _make_client(ctx)
    bugs = _load_bugs(client, project, version, max_results)
    va = analyse_version(version, bugs)
    _render_version_report(va, bugs)


# ── compare-versions ─────────────────────────────────────────────────


@main.command("compare-versions")
@click.argument("project")
@click.argument("versions", nargs=-1, required=True)
@click.option("--max-results", "-n", default=0, help="Max bugs to fetch (0 = all)")
@click.pass_context
def compare_versions_cmd(ctx: click.Context, project: str, versions: tuple[str, ...], max_results: int) -> None:
    """Compare risk across multiple versions."""
    client = _make_client(ctx)
    bugs = _load_bugs(client, project, None, max_results)
    results = compare_versions(bugs, list(versions))
    _render_comparison(results)


# ── components ───────────────────────────────────────────────────────


@main.command("components")
@click.argument("project")
@click.option("--version", "-v", default=None, help="Restrict to a version")
@click.option("--max-results", "-n", default=0, help="Max bugs to fetch (0 = all)")
@click.pass_context
def components_cmd(ctx: click.Context, project: str, version: str | None, max_results: int) -> None:
    """Component-level bug breakdown."""
    client = _make_client(ctx)
    bugs = _load_bugs(client, project, version, max_results)
    comp_analytics = analyse_components(bugs)
    _render_components(comp_analytics)


# ── impact ───────────────────────────────────────────────────────────


@main.command("impact")
@click.argument("project")
@click.option("--version", "-v", default=None, help="Restrict to a version")
@click.option("--max-results", "-n", default=0, help="Max bugs to fetch (0 = all)")
@click.option("--top", "-t", default=20, help="Number of top-impact bugs to show")
@click.pass_context
def impact_cmd(ctx: click.Context, project: str, version: str | None, max_results: int, top: int) -> None:
    """Analyse individual bug impact from descriptions & comments."""
    client = _make_client(ctx)
    bugs = _load_bugs(client, project, version, max_results)
    impacts = analyse_bugs_impact(bugs)
    _render_impact(impacts[:top])


# ── list-versions ────────────────────────────────────────────────────


@main.command("list-versions")
@click.argument("project")
@click.pass_context
def list_versions_cmd(ctx: click.Context, project: str) -> None:
    """List all versions defined in a project."""
    client = _make_client(ctx)
    with console.status("[bold green]Fetching versions..."):
        versions = client.fetch_versions(project)
    table = Table(title=f"Versions in {project}")
    table.add_column("Name", style="cyan")
    table.add_column("Released", justify="center")
    table.add_column("Release Date")
    table.add_column("Archived", justify="center")
    for v in versions:
        table.add_row(
            v["name"],
            "✓" if v["released"] else "",
            v["release_date"] or "—",
            "✓" if v["archived"] else "",
        )
    console.print(table)


# ── Rendering ────────────────────────────────────────────────────────


def _render_version_report(va: VersionAnalytics, bugs: list[Bug]) -> None:
    # Header panel
    risk_style = _risk_colour(va.risk_label)
    header = Text()
    header.append(f"Version: {va.version}\n", style="bold cyan")
    header.append(f"Risk Score: {va.risk_score}/100 ", style=risk_style)
    header.append(f"({va.risk_label})\n", style=risk_style)
    header.append(f"Total Bugs: {va.total_bugs}  |  Open: {va.open_bugs}  |  Resolved: {va.resolved_bugs}\n")
    if va.open_blockers:
        header.append(f"Open Blockers: {va.open_blockers}  ", style="bold red")
    if va.open_criticals:
        header.append(f"Open Criticals: {va.open_criticals}  ", style="red")
    if va.avg_resolution_days is not None:
        header.append(f"\nAvg Resolution: {va.avg_resolution_days} days  |  Median: {va.median_resolution_days} days")
    console.print(Panel(header, title="Version Report", border_style="blue"))

    # Priority breakdown
    if va.by_priority:
        table = Table(title="Bugs by Priority")
        table.add_column("Priority", style="cyan")
        table.add_column("Count", justify="right")
        table.add_column("Bar")
        max_val = max(va.by_priority.values())
        for prio in ["Blocker", "Critical", "Major", "Minor", "Trivial"]:
            count = va.by_priority.get(prio, 0)
            if count:
                table.add_row(prio, str(count), _spark_bar(count, max_val))
        # Any remaining priorities not in the standard list
        for prio, count in va.by_priority.items():
            if prio not in ["Blocker", "Critical", "Major", "Minor", "Trivial"] and count:
                table.add_row(prio, str(count), _spark_bar(count, max_val))
        console.print(table)

    # Component breakdown
    if va.by_component:
        table = Table(title="Bugs by Component")
        table.add_column("Component", style="cyan")
        table.add_column("Count", justify="right")
        table.add_column("Bar")
        max_val = max(va.by_component.values())
        for comp, count in va.by_component.items():
            table.add_row(comp, str(count), _spark_bar(count, max_val))
        console.print(table)

    # Timeline
    if va.timeline:
        table = Table(title="Monthly Timeline")
        table.add_column("Month", style="cyan")
        table.add_column("Opened", justify="right", style="red")
        table.add_column("Resolved", justify="right", style="green")
        table.add_column("Net Open", justify="right")
        for t in va.timeline:
            net_style = "red" if t.net_open > 0 else "green"
            table.add_row(
                t.month,
                str(t.opened),
                str(t.resolved),
                Text(str(t.net_open), style=net_style),
            )
        console.print(table)

    # Top open bugs
    open_bugs = sorted(
        [b for b in bugs if b.is_open and (va.version in b.affects_versions or va.version in b.fix_versions)],
        key=lambda b: b.priority_weight,
        reverse=True,
    )
    if open_bugs:
        table = Table(title=f"Open Bugs ({min(len(open_bugs), 15)} of {len(open_bugs)})")
        table.add_column("Key", style="cyan")
        table.add_column("Priority")
        table.add_column("Summary", max_width=60)
        table.add_column("Components")
        table.add_column("Age (days)", justify="right")
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc)
        for b in open_bugs[:15]:
            age = (now - b.created).days
            table.add_row(
                b.key,
                b.priority,
                b.summary[:60],
                ", ".join(b.components) or "—",
                str(age),
            )
        console.print(table)


def _render_comparison(results: list[VersionAnalytics]) -> None:
    table = Table(title="Version Comparison (sorted by risk)")
    table.add_column("Version", style="cyan")
    table.add_column("Risk", justify="center")
    table.add_column("Score", justify="right")
    table.add_column("Total", justify="right")
    table.add_column("Open", justify="right")
    table.add_column("Resolved", justify="right")
    table.add_column("Blockers", justify="right")
    table.add_column("Criticals", justify="right")
    table.add_column("Avg Res. (d)", justify="right")
    for va in results:
        table.add_row(
            va.version,
            Text(va.risk_label, style=_risk_colour(va.risk_label)),
            str(va.risk_score),
            str(va.total_bugs),
            str(va.open_bugs),
            str(va.resolved_bugs),
            str(va.open_blockers),
            str(va.open_criticals),
            str(va.avg_resolution_days or "—"),
        )
    console.print(table)


def _render_components(comp_list: list) -> None:
    table = Table(title="Component Bug Breakdown")
    table.add_column("Component", style="cyan")
    table.add_column("Total", justify="right")
    table.add_column("Open", justify="right")
    table.add_column("Bar")
    table.add_column("Priorities")
    max_val = max((c.total for c in comp_list), default=1)
    for c in comp_list:
        prios = ", ".join(f"{k}: {v}" for k, v in c.by_priority.items())
        table.add_row(
            c.component,
            str(c.total),
            str(c.open),
            _spark_bar(c.total, max_val),
            prios,
        )
    console.print(table)


def _render_impact(impacts: list[BugImpact]) -> None:
    table = Table(title="Bug Impact Analysis (top bugs by impact)")
    table.add_column("Key", style="cyan")
    table.add_column("Impact", justify="center")
    table.add_column("Score", justify="right")
    table.add_column("Priority")
    table.add_column("Status")
    table.add_column("Summary", max_width=50)
    table.add_column("Flags")
    for imp in impacts:
        flags = []
        if imp.is_regression:
            flags.append("REGRESSION")
        if imp.has_workaround:
            flags.append("workaround")
        high_signals = sum(1 for s in imp.signals if s.severity == "high")
        if high_signals:
            flags.append(f"{high_signals} high-signals")

        table.add_row(
            imp.bug_key,
            Text(imp.impact_level, style=_impact_colour(imp.impact_level)),
            str(imp.impact_score),
            imp.priority,
            imp.status,
            imp.summary[:50],
            ", ".join(flags) or "—",
        )
    console.print(table)

    # Detail panel for top 5
    for imp in impacts[:5]:
        if not imp.signals:
            continue
        detail = Text()
        detail.append(f"{imp.bug_key}: {imp.summary}\n", style="bold")
        detail.append(f"Components: {', '.join(imp.affected_components) or '—'}\n")
        detail.append(f"Comments: {imp.comment_count}  |  Description length: {imp.description_length} chars\n\n")
        detail.append("Key signals:\n", style="underline")
        seen = set()
        for s in imp.signals:
            sig_key = (s.keyword.lower(), s.source)
            if sig_key in seen:
                continue
            seen.add(sig_key)
            colour = {"high": "red", "moderate": "yellow", "low": "dim"}.get(s.severity, "white")
            detail.append(f"  [{s.severity.upper()}] ", style=colour)
            detail.append(f'"{s.keyword}" in {s.source}\n')
            detail.append(f"    {s.snippet}\n\n", style="dim")
        console.print(Panel(detail, title=f"Impact Detail — {imp.bug_key}", border_style="yellow"))


# ── Client factory ───────────────────────────────────────────────────


def _make_client(ctx: click.Context) -> JiraClient:
    try:
        return JiraClient(ctx.obj["config"])
    except ValueError as exc:
        console.print(f"[bold red]Configuration error:[/] {exc}")
        sys.exit(1)


if __name__ == "__main__":
    main()
