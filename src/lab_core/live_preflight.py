"""Read-only Phase 3 preflight for lab configuration and pricing provenance.

This is NOT a live provider compatibility test or authorization to make Groq
requests. It never creates a provider client, reads API keys or executes labs.
"""

from __future__ import annotations

import argparse
import json
import math
import tomllib
from datetime import date
from pathlib import Path
from typing import Any

from lab_core.config import AppConfig, ConfigError, DEFAULT_CONFIG_PATH, load_config

# Explicit set of modeled live experiment modes. Lab01's basic modes and
# Lab09's separately submitted Batch jobs require independent run-time checks.
BUDGET_SECTIONS = (
    ("lab01 effort", "lab01_effort"),
    ("lab02", "lab02"),
    ("lab03", "lab03"),
    ("lab04", "lab04"),
    ("lab05", "lab05"),
    ("lab06", "lab06"),
    ("lab08", "lab08"),
    ("lab09 real-time", "lab09"),
    ("lab10", "lab10"),
)


def configured_models(config: AppConfig) -> dict[str, tuple[str, ...]]:
    """Find model IDs referenced by these experiments, without provider calls."""
    return {
        "lab01/lab02": (config.groq.default_model,),
        "lab03 caching": tuple(config.lab03.caching_capable_models),
        "lab04": (config.lab04.model,),
        "lab05": (config.lab05.small_model, config.lab05.large_model),
        "lab06": (config.lab06.model,),
        "lab08": (config.lab08.model,),
        "lab09": (config.lab09.model,),
        "lab10": (config.lab10.model,),
    }


def audit_config(
    config: AppConfig, *, as_of: date, max_price_age_days: int = 30,
) -> dict[str, Any]:
    """Audit explicit config guardrails; missing pricing/caps are blockers.

    A configured model with a pricing entry is *not* proof that Groq hosts
    that model. Likewise, a past verified-date string is only provenance
    declared by this repository, not a live confirmation.
    """
    if max_price_age_days < 0:
        raise ValueError("max_price_age_days must be nonnegative")

    blockers: list[str] = []
    warnings: list[str] = []
    budgets: list[dict[str, Any]] = []
    for label, section_name in BUDGET_SECTIONS:
        section = getattr(config, section_name)
        if section is None or getattr(section, "enabled", True) is False:
            budgets.append({"scope": label, "status": "not_configured_or_disabled"})
            continue
        calls = getattr(section, "max_api_calls", None)
        cost = getattr(section, "max_estimated_cost_usd", None)
        calls_valid = type(calls) is int and calls > 0
        cost_valid = type(cost) in (int, float) and math.isfinite(cost) and cost > 0
        if not calls_valid:
            blockers.append(f"{label}: no valid positive max_api_calls limit")
        if not cost_valid:
            blockers.append(f"{label}: no valid positive max_estimated_cost_usd limit")
        budgets.append({
            "scope": label,
            "max_api_calls": calls if calls_valid else None,
            "max_estimated_cost_usd": cost if cost_valid else None,
            "status": "configured" if calls_valid and cost_valid else "incomplete",
        })

    if config.lab09.enabled and (
        type(config.lab09.max_batch_input_requests) is not int
        or config.lab09.max_batch_input_requests <= 0
    ):
        warnings.append(
            "Lab09: batch input request ceiling is absent; review separate "
            "submission safeguards before submitting a provider batch job"
        )

    referenced = configured_models(config)
    model_ids = sorted({model for group in referenced.values() for model in group})
    if not all(isinstance(model, str) and model.strip() for model in model_ids):
        blockers.append("Empty or invalid model identifier in experiment configuration")

    pricing_rows: list[dict[str, Any]] = []
    stale_models: list[str] = []
    for model in model_ids:
        price = config.pricing.get(model)
        if price is None:
            blockers.append(f"No configured pricing entry for selected model: {model}")
            pricing_rows.append({"model": model, "status": "missing", "days_since_verification": None})
            continue
        values = (
            price.input_per_1m_usd,
            price.output_per_1m_usd,
            price.cached_input_per_1m_usd,
        )
        if any(not math.isfinite(v) or v < 0 for v in values):
            blockers.append(f"Invalid non-finite or negative pricing for selected model: {model}")
        try:
            checked = date.fromisoformat(price.price_verified_date)
        except (TypeError, ValueError):
            blockers.append(f"Missing or invalid pricing verification date for selected model: {model}")
            pricing_rows.append({"model": model, "status": "unknown", "days_since_verification": None})
            continue

        age = (as_of - checked).days
        status = "stale" if age > max_price_age_days else "current_by_recorded_date"
        if age < 0:
            status = "future_date"
            blockers.append(f"Future pricing verification date for selected model: {model}")
        if status == "stale":
            stale_models.append(model)
        pricing_rows.append({
            "model": model,
            "status": status,
            "price_verified_date": checked.isoformat(),
            "days_since_verification": age,
        })

    if stale_models:
        warnings.append(
            "Recorded price checks exceed the allowed age; independently "
            "verify current provider prices before running live experiments"
        )
    warnings.append(
        "Groq model availability and current provider pricing have NOT been "
        "checked; a local configuration audit cannot verify either"
    )
    warnings.append(
        "Local maximum estimated costs are not a guaranteed billing ceiling; "
        "failed attempts, retries and provider billing must be reviewed"
    )

    return {
        "report_version": 1,
        "scope": "offline_config_preflight",
        "as_of": as_of.isoformat(),
        "live_execution_enabled_in_selected_config": config.execution.live_api_enabled,
        "provider_calls_made": False,
        "provider_model_availability": "not_checked",
        "provider_prices_current": "not_checked",
        "lab07": "offline_simulation_only",
        "config_references": referenced,
        "budgets": budgets,
        "model_pricing": pricing_rows,
        "blockers": blockers,
        "warnings": warnings,
        "stale_pricing_models": stale_models,
        "structural_preflight_passed": not blockers,
        "live_experiment_approved": False,
    }


def render_markdown(report: dict[str, Any]) -> str:
    """Report only deliberately selected nonsecret fields."""
    lines = [
        "# Phase 3 — Offline Live-Experiment Preflight",
        "",
        "This is a configuration-only audit. **It did not call Groq**, "
        "confirm model availability, update provider prices or approve a paid run.",
        "",
        f"- Checked as of: **{report['as_of']}**",
        f"- Live switch enabled in selected config: **{report['live_execution_enabled_in_selected_config']}**",
        f"- Structural preflight passed: **{report['structural_preflight_passed']}**",
        "- Live experiment approved: **False**",
        "- Lab07: **offline simulation only**",
        "",
        "| Experiment scope | Max calls | Max estimated USD | Status |",
        "| --- | ---: | ---: | --- |",
    ]
    for row in report["budgets"]:
        lines.append(
            f"| {row['scope']} | {row.get('max_api_calls', 'N/A')} "
            f"| {row.get('max_estimated_cost_usd', 'N/A')} | {row['status']} |"
        )
    lines.extend([
        "",
        "| Configured model | Recorded pricing date | Age (days) | Status |",
        "| --- | --- | ---: | --- |",
    ])
    for row in report["model_pricing"]:
        lines.append(
            f"| {row['model']} | {row.get('price_verified_date', 'N/A')} "
            f"| {row['days_since_verification'] if row['days_since_verification'] is not None else 'N/A'} "
            f"| {row['status']} |"
        )
    for section in ("blockers", "warnings"):
        lines.extend(["", f"## {section.title()}", ""])
        lines.extend(f"- {message}" for message in report[section])
        if not report[section]:
            lines.append("- None in this offline audit")
    lines.extend([
        "",
        "A positive structural result is **not a spending guarantee** and cannot "
        "replace an approved, run-specific plan. Lab01 basic modes and Lab09 "
        "batch submission require separate budgeting and explicit authorization.",
        "",
    ])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Offline configuration/budget/pricing preflight; no API calls."
    )
    parser.add_argument(
        "--config", type=Path, default=DEFAULT_CONFIG_PATH,
        help="TOML configuration to inspect (default: checked-in safe config).",
    )
    parser.add_argument("--format", choices=("md", "json"), default="md")
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    parser.add_argument("--max-price-age-days", type=int, default=30)
    parser.add_argument(
        "--strict", action="store_true",
        help="Return code 2 on missing budget/pricing structure; staleness warns.",
    )
    parser.add_argument(
        "--require-fresh-pricing", action="store_true",
        help="Return code 2 for dated-out price assumptions as well; "
        "still does not verify provider pricing.",
    )
    args = parser.parse_args(argv)
    if args.max_price_age_days < 0:
        parser.error("--max-price-age-days must be nonnegative")
    try:
        config = load_config(args.config)
    except (OSError, ConfigError, ValueError, TypeError, tomllib.TOMLDecodeError):
        # Never dump arbitrary, locally supplied TOML contents or credentials.
        parser.error("Could not load and validate configuration TOML")
    report = audit_config(
        config, as_of=args.as_of, max_price_age_days=args.max_price_age_days,
    )
    if args.format == "json":
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        print(render_markdown(report), end="")
    failed = (args.strict and not report["structural_preflight_passed"]) or (
        args.require_fresh_pricing and bool(report["stale_pricing_models"])
    )
    return 2 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
