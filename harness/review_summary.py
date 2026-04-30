"""Markdown review summaries for failed evaluator runs."""

from __future__ import annotations

from typing import Any, Mapping

from harness.reporting import now_utc_iso


def build_review_summary_markdown(
    *,
    story_id: str,
    contract: Mapping[str, Any],
    planner_output: Mapping[str, Any],
    generator_output: Mapping[str, Any],
    quality_gate_output: Mapping[str, Any],
    evaluator_output: Mapping[str, Any],
    reports: Mapping[str, str],
) -> str:
    """Build a human-readable Markdown summary for review-blocked stories.

    Args:
        story_id: Story identifier such as ``S013``.
        contract: Loaded story contract for the current run.
        planner_output: Structured planner worker output.
        generator_output: Structured generator worker output.
        quality_gate_output: Structured quality-gate output.
        evaluator_output: Structured evaluator worker output.
        reports: Mapping of report names to generated report paths.

    Returns:
        str: Markdown review summary content.
    """

    evaluator_payload = _worker_payload(evaluator_output)
    generator_payload = _worker_payload(generator_output)
    planner_status = _status_line(planner_output)
    generator_status = _status_line(generator_output)
    evaluator_status = _status_line(evaluator_output)
    verdict = str(evaluator_payload.get("verdict") or "FAIL")
    risk_level = str(evaluator_payload.get("risk_level") or "unknown")
    title = str(contract.get("title") or story_id)
    lines = [
        f"# {story_id} Review Summary",
        "",
        f"- Generated: {now_utc_iso()}",
        f"- Story: {title}",
        f"- Phase: {contract.get('phase_id', 'unknown')}",
        f"- Evaluator Verdict: {verdict}",
        f"- Risk Level: {risk_level}",
        f"- Planner Status: {planner_status}",
        f"- Generator Status: {generator_status}",
        f"- Evaluator Status: {evaluator_status}",
        "",
        "## What Happened",
        "",
        _paragraph(
            evaluator_payload.get("generator_summary")
            or evaluator_output.get("summary")
            or "The evaluator blocked this story and human review is required."
        ),
        "",
        "## Evaluator Findings",
        "",
        *_bullets(evaluator_payload.get("findings")),
        "",
        "## Quality Gates",
        "",
        f"- Summary: {_inline(quality_gate_output.get('summary', 'No quality gate summary recorded.'))}",
        *_gate_bullets(quality_gate_output.get("gates")),
        "",
        "## Acceptance Criteria",
        "",
        *_bullets(contract.get("acceptance_criteria")),
        "",
        "## Worker Diagnostics",
        "",
        f"- Planner: {_inline(planner_output.get('summary', 'No planner summary recorded.'))}",
        f"- Generator: {_inline(generator_output.get('summary', 'No generator summary recorded.'))}",
        f"- Evaluator: {_inline(evaluator_output.get('summary', 'No evaluator summary recorded.'))}",
        *_optional_tail_bullets(planner_output, "Planner"),
        *_optional_tail_bullets(generator_output, "Generator"),
        *_optional_tail_bullets(evaluator_output, "Evaluator"),
        "",
        "## Reports",
        "",
        *_report_bullets(reports),
        "",
        "## Suggested Review Command",
        "",
        "```powershell",
        (
            f"python scripts/run_configured_story.py --story-id {story_id} "
            '--review-decision approve --review-notes "<describe the requested fix>"'
        ),
        "```",
        "",
    ]
    if generator_payload:
        lines.extend(
            [
                "## Generator Output Snapshot",
                "",
                *_snapshot_bullets(generator_payload),
                "",
            ]
        )
    return "\n".join(lines)


def _worker_payload(worker_output: Mapping[str, Any]) -> Mapping[str, Any]:
    """Return the nested worker output payload when present.

    Args:
        worker_output: Structured worker result.

    Returns:
        Mapping[str, Any]: Nested ``output`` mapping or an empty mapping.
    """

    payload = worker_output.get("output", {})
    return payload if isinstance(payload, Mapping) else {}


def _status_line(worker_output: Mapping[str, Any]) -> str:
    """Format worker status and exit code for review summaries.

    Args:
        worker_output: Structured worker result.

    Returns:
        str: Compact status string.
    """

    status = str(worker_output.get("status") or "unknown")
    exit_code = worker_output.get("exit_code")
    if exit_code is None:
        return status
    return f"{status} (exit code {exit_code})"


def _paragraph(value: Any) -> str:
    """Format a value as a single Markdown paragraph.

    Args:
        value: Value to stringify.

    Returns:
        str: Paragraph-safe text.
    """

    return _truncate(str(value).replace("\r", " ").replace("\n", " ").strip())


def _inline(value: Any) -> str:
    """Format a value for use in a single Markdown bullet.

    Args:
        value: Value to stringify.

    Returns:
        str: Inline-safe text.
    """

    return _truncate(str(value).replace("\r", " ").replace("\n", " ").strip())


def _bullets(value: Any) -> list[str]:
    """Format a list-like value as Markdown bullets.

    Args:
        value: Value that may contain strings or dictionaries.

    Returns:
        list[str]: Markdown bullet lines.
    """

    if not value:
        return ["- None recorded."]
    if not isinstance(value, list):
        return [f"- {_inline(value)}"]
    lines: list[str] = []
    for item in value:
        if isinstance(item, Mapping):
            message = item.get("message") or item.get("title") or item.get("summary") or item
            lines.append(f"- {_inline(message)}")
            suggested_fix = item.get("suggested_fix")
            if suggested_fix:
                lines.append(f"- Suggested fix: {_inline(suggested_fix)}")
        else:
            lines.append(f"- {_inline(item)}")
    return lines or ["- None recorded."]


def _gate_bullets(value: Any) -> list[str]:
    """Format quality-gate entries as Markdown bullets.

    Args:
        value: Quality-gate list payload.

    Returns:
        list[str]: Markdown bullet lines.
    """

    if not isinstance(value, list) or not value:
        return ["- No individual gate results recorded."]
    lines: list[str] = []
    for gate in value:
        if isinstance(gate, Mapping):
            name = gate.get("gate", "unknown gate")
            status = gate.get("status", "unknown")
            summary = gate.get("summary", "")
            lines.append(f"- {name}: {status}. {_inline(summary)}")
        else:
            lines.append(f"- {_inline(gate)}")
    return lines


def _optional_tail_bullets(worker_output: Mapping[str, Any], label: str) -> list[str]:
    """Format stderr/stdout tails when they are useful for review.

    Args:
        worker_output: Structured worker result.
        label: Human-readable worker label.

    Returns:
        list[str]: Markdown bullet lines.
    """

    lines: list[str] = []
    for key in ("stderr_tail", "stdout_tail"):
        value = str(worker_output.get(key, "")).strip()
        if value:
            lines.append(f"- {label} {key}: {_truncate(value, max_length=700)}")
    return lines


def _report_bullets(reports: Mapping[str, str]) -> list[str]:
    """Format report path mappings as Markdown bullets.

    Args:
        reports: Report path mapping.

    Returns:
        list[str]: Markdown bullet lines.
    """

    if not reports:
        return ["- No report paths recorded."]
    return [f"- {key}: `{path}`" for key, path in sorted(reports.items())]


def _snapshot_bullets(payload: Mapping[str, Any]) -> list[str]:
    """Format a compact generator payload snapshot.

    Args:
        payload: Generator output payload.

    Returns:
        list[str]: Markdown bullet lines.
    """

    keys = ("scope_summary", "repair_findings", "changed_files", "tests_ran", "remaining_risks")
    lines: list[str] = []
    for key in keys:
        value = payload.get(key)
        if value:
            lines.append(f"- {key}: {_inline(value)}")
    return lines or ["- No generator payload snapshot recorded."]


def _truncate(value: str, max_length: int = 500) -> str:
    """Trim long values for compact review summaries.

    Args:
        value: Text to trim.
        max_length: Maximum number of characters to keep.

    Returns:
        str: Trimmed text.
    """

    stripped = value.strip()
    if len(stripped) <= max_length:
        return stripped
    return f"{stripped[: max_length - 3]}..."
