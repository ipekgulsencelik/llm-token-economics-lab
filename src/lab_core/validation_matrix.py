"""Offline-only Phase 3 validation-readiness inventory for ten training labs.

Checks code, CLI registration, documentation, tests, and the local default
live-execution gate. It does not run experiments, read credentials, inspect
private results, or assert that provider measurements have been verified.
"""

from __future__ import annotations

import argparse
import json
import tomllib
from pathlib import Path
from typing import Any, Collection

from lab_core.cli import build_parser

# The manifest is an explicit allowlist, not an unbounded filesystem scan.
# Titles and documentation filenames mirror the repository's ten lab guides.
LAB_SPECS: tuple[tuple[str, str, str, str], ...] = (
    ("lab01", "lab01_token_anatomy", "lab01-token-anatomy-and-reasoning-effort.md", "tokens, reasoning, cost"),
    ("lab02", "lab02_context_growth", "lab02-context-growth-and-context-bloat.md", "context size, tokens, latency"),
    ("lab03", "lab03_prompt_caching", "lab03-prompt-caching.md", "cache usage, tokens, estimated savings"),
    ("lab04", "lab04_output_control", "lab04-output-control-and-invocation-optimization.md", "output limit, calls, cost"),
    ("lab05", "lab05_model_routing", "lab05-model-routing.md", "routing, quality, estimated cost"),
    ("lab06", "lab06_streaming", "lab06-streaming-and-perceived-latency.md", "TTFT/visible content, total latency"),
    ("lab07", "lab07_rate_limiting", "lab07-rate-limiting-and-retry-strategies.md", "synthetic success, retries, virtual wait"),
    ("lab08", "lab08_concurrency", "lab08-async-processing-and-concurrency.md", "concurrency, throughput, latency"),
    ("lab09", "lab09_batch_processing", "lab09-batch-processing-and-asynchronous-workflows.md", "batch lifecycle, cost basis"),
    ("lab10", "lab10_conversation_summarization", "lab10-conversation-summarization.md", "fact retention, context, cost"),
)


def registered_lab_ids() -> set[str]:
    """Inspect parser choices without invoking any lab command or provider."""
    parser = build_parser()
    choices: set[str] = set()
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            choices.update(action.choices)
    return choices


def default_live_execution_disabled(root: Path) -> bool:
    """Fail closed for missing/malformed default TOML or a non-False gate."""
    try:
        with (root / "config" / "default.toml").open("rb") as handle:
            config = tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError):
        return False
    return config.get("execution", {}).get("live_api_enabled") is False


def build_matrix(root: Path, *, cli_labs: Collection[str] | None = None) -> dict[str, Any]:
    """Inventory only committed scaffolding; never infer live run success."""
    root = root.resolve()
    registered = set(cli_labs) if cli_labs is not None else registered_lab_ids()
    rows = []
    for lab_id, package, guide, focus in LAB_SPECS:
        code_path = root / "src" / "labs" / package / "cli.py"
        guide_path = root / "docs" / guide
        test_files = sorted((root / "tests" / "labs").glob(f"test_{lab_id}*.py"))
        checks = {
            "cli_registered": lab_id in registered,
            "cli_source_present": code_path.is_file(),
            "guide_present": guide_path.is_file(),
            "offline_test_files_present": bool(test_files),
        }
        simulated = lab_id == "lab07"
        rows.append({
            "lab": lab_id,
            "execution_mode": "offline_simulation" if simulated else "live_opt_in",
            "focus": focus,
            "scaffold_status": "present" if all(checks.values()) else "incomplete",
            "checks": checks,
            "offline_test_files": [p.relative_to(root).as_posix() for p in test_files],
            "live_provider_validation": "not_applicable" if simulated else "not_assessed",
        })
    safe = default_live_execution_disabled(root)
    return {
        "report_version": 1,
        "scope": "static_offline_scaffolding_only",
        "default_live_execution_disabled": safe,
        "scaffold_ready": safe and all(row["scaffold_status"] == "present" for row in rows),
        "offline_test_results": "not_assessed",
        "live_run_results": "not_assessed",
        "labs": rows,
    }


def render_markdown(report: dict[str, Any]) -> str:
    """Stable human-readable status; do not blur scaffolding and actual results."""
    lines = [
        "# Phase 3 — Lab validation readiness",
        "",
        "This is a **static offline inventory**, not evidence of passed tests "
        "or verified live Groq measurements.",
        "",
        f"- Default live execution disabled: **{report['default_live_execution_disabled']}**",
        f"- Scaffold ready: **{report['scaffold_ready']}**",
        "- Offline test run results: **not assessed by this report**",
        "- Provider live run results: **not assessed by this report**",
        "",
        "| Lab | Mode | CLI | Guide | Tests present | Scaffold | Live evidence |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in report["labs"]:
        c = row["checks"]
        lines.append(
            f"| {row['lab']} | {row['execution_mode']} "
            f"| {'yes' if c['cli_registered'] and c['cli_source_present'] else 'no'} "
            f"| {'yes' if c['guide_present'] else 'no'} "
            f"| {'yes' if c['offline_test_files_present'] else 'no'} "
            f"| {row['scaffold_status']} | {row['live_provider_validation']} |"
        )
    lines.extend([
        "",
        "Presence of test files does **not** prove the tests pass. Use CI/pytest "
        "for actual offline results. Lab07 measures synthetic outcomes only. "
        "For other labs, live provider validation requires a separate, explicit opt-in.",
        "",
    ])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Offline-only Phase 3 lab scaffolding audit; no API calls."
    )
    parser.add_argument(
        "--root", type=Path, default=Path(__file__).resolve().parents[2],
        help="Repository root (default: this source checkout).",
    )
    parser.add_argument("--format", choices=("md", "json"), default="md")
    parser.add_argument(
        "--strict", action="store_true",
        help="Exit 2 if scaffolding or safe default config is missing. "
        "Does not require live provider verification.",
    )
    args = parser.parse_args(argv)
    report = build_matrix(args.root)
    print(
        json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False)
        if args.format == "json" else render_markdown(report),
        end="\n" if args.format == "json" else "",
    )
    return 0 if not args.strict or report["scaffold_ready"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
