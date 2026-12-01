"""Offline, read-only, run-specific cost and call-count preview.

Currently supports Lab05 model routing and Lab06 streaming because both expose
reproducible, side-effect-free execution matrices. Never calls any provider,
persists prompts, changes configuration, or authorizes a live run.
"""

from __future__ import annotations

import argparse
import json
import math
import tomllib
from datetime import date
from pathlib import Path
from typing import Any

from lab_core.budget import conservative_per_call_cost_ceiling
from lab_core.config import AppConfig, ConfigError, DEFAULT_CONFIG_PATH, load_config
from labs.lab05_model_routing.golden_dataset import TASK_BY_ID
from labs.lab05_model_routing.matrix import (
    PROFILES as LAB05_PROFILES,
    STRATEGY_ALWAYS_LARGE,
    STRATEGY_ALWAYS_SMALL,
    STRATEGY_ROUTER,
    build_routing_plan,
    strategies_for_profile,
    task_ids_for,
)
from labs.lab05_model_routing.runner import decide_for_strategy
from labs.lab06_streaming.experiments import build_incident_messages
from labs.lab06_streaming.matrix import (
    PROFILES as LAB06_PROFILES,
    build_single_condition_plan,
    build_streaming_plan,
    pairs_for_profile,
)

LAB05_EXPERIMENT_STRATEGY = {
    "fixed_model_baseline": STRATEGY_ALWAYS_SMALL,
    "always_large": STRATEGY_ALWAYS_LARGE,
    "rule_based_routing": STRATEGY_ROUTER,
}
LAB05_EXPERIMENTS = (*LAB05_EXPERIMENT_STRATEGY, "all")
LAB06_EXPERIMENTS = ("non_streaming", "streaming", "all")


def _planned_costs(
    config: AppConfig, *, lab: str, profile: str, experiment: str,
) -> tuple[list[tuple[str, float]], int]:
    """Return model/cost estimates from existing lab plan builders.

    Each cost combines estimated prompt tokens with max completion tokens.
    The prompt side is heuristic and cannot bound actual provider charges.
    """
    if lab == "lab05":
        if profile not in LAB05_PROFILES or experiment not in LAB05_EXPERIMENTS:
            raise ValueError("Unsupported Lab05 profile or experiment")
        section = config.lab05
        if experiment == "all":
            strategies = strategies_for_profile(profile)
        else:
            strategies = (LAB05_EXPERIMENT_STRATEGY[experiment],)
        plan = build_routing_plan(task_ids_for(profile), strategies)
        estimates: list[tuple[str, float]] = []
        for call in plan:
            task = TASK_BY_ID[call.task_id]
            selected_model = decide_for_strategy(
                call.strategy, task, section.small_model, section.large_model,
            ).selected_model
            price = config.pricing.get(selected_model)
            if price is None:
                raise ValueError(f"Missing pricing for model: {selected_model}")
            estimates.append((
                selected_model,
                conservative_per_call_cost_ceiling(
                    price, section.max_completion_tokens, task.prompt,
                ),
            ))
        return estimates, section.max_completion_tokens

    if lab == "lab06":
        if profile not in LAB06_PROFILES or experiment not in LAB06_EXPERIMENTS:
            raise ValueError("Unsupported Lab06 profile or experiment")
        section = config.lab06
        if not section.enabled:
            raise ValueError("Lab06 is disabled in this config")
        pairs = pairs_for_profile(profile, section.paired_repetitions)
        if experiment == "all":
            plan = build_streaming_plan(
                pairs, section.randomize_condition_order, section.randomization_seed,
            )
        else:
            plan = build_single_condition_plan(experiment, pairs)
        price = config.pricing.get(section.model)
        if price is None:
            raise ValueError(f"Missing pricing for model: {section.model}")
        # Mirrors the lab's own dry-run longest static prompt convention.
        prompt = build_incident_messages()[0]["content"]
        estimate = conservative_per_call_cost_ceiling(
            price, section.max_completion_tokens, prompt,
        )
        return [(section.model, estimate) for _ in plan], section.max_completion_tokens

    raise ValueError("Only lab05 and lab06 have supported offline matrix previews")


def preview_run(
    config: AppConfig, *, lab: str, profile: str, experiment: str,
    as_of: date, max_price_age_days: int = 30,
) -> dict[str, Any]:
    """Preflight one requested run; counts logical calls, not retries.

    Preview estimates may differ from the runtime's separate, more
    conservative max-prompt reservation. No provider availability check.
    """
    if max_price_age_days < 0:
        raise ValueError("max_price_age_days must be nonnegative")
    estimates, completion_limit = _planned_costs(
        config, lab=lab, profile=profile, experiment=experiment,
    )
    section = config.lab05 if lab == "lab05" else config.lab06
    count = len(estimates)
    total = sum(estimate for _, estimate in estimates)
    counts: dict[str, int] = {}
    for model, _ in estimates:
        counts[model] = counts.get(model, 0) + 1

    blockers: list[str] = []
    warnings: list[str] = []
    calls_cap = section.max_api_calls
    cost_cap = section.max_estimated_cost_usd
    if type(calls_cap) is not int or calls_cap <= 0:
        blockers.append("Missing positive max_api_calls")
    elif count > calls_cap:
        blockers.append(f"Planned logical calls ({count}) exceed cap ({calls_cap})")
    if type(cost_cap) not in (int, float) or not math.isfinite(cost_cap) or cost_cap <= 0:
        blockers.append("Missing positive max_estimated_cost_usd")
    elif total > cost_cap:
        blockers.append("Prompt/token heuristic estimate exceeds configured estimated-cost cap")

    age_rows = []
    for model in sorted(counts):
        pricing = config.pricing[model]
        if any(not math.isfinite(v) or v < 0 for v in (
            pricing.input_per_1m_usd, pricing.output_per_1m_usd,
            pricing.cached_input_per_1m_usd,
        )):
            blockers.append(f"Invalid token prices for {model}")
        try:
            verified = date.fromisoformat(pricing.price_verified_date)
        except (TypeError, ValueError):
            blockers.append(f"Invalid recorded pricing date for {model}")
            age_rows.append({"model": model, "days_old": None, "status": "invalid"})
            continue
        age = (as_of - verified).days
        if age < 0:
            blockers.append(f"Future recorded pricing date for {model}")
            status = "future_date"
        elif age > max_price_age_days:
            warnings.append(f"Recorded prices are stale for {model}")
            status = "stale"
        else:
            status = "current_by_recorded_date"
        age_rows.append({"model": model, "days_old": age, "status": status})

    warnings.extend([
        "This is a conservative heuristic estimate, not a guaranteed cost or "
        "invoice; actual prompt tokens, retries, and provider billing can differ",
        "The run-time budget gate can be stricter than this per-task preview",
        "Groq model availability, account access, and API parameter support "
        "have not been tested",
    ])

    return {
        "report_version": 1,
        "scope": "offline_run_specific_preview",
        "lab": lab,
        "profile": profile,
        "experiment": experiment,
        "as_of": as_of.isoformat(),
        "planned_logical_calls": count,
        "possible_operational_attempts_at_configured_retry_limit": count * config.retry.max_attempts,
        "max_completion_tokens_per_logical_call": completion_limit,
        "model_logical_calls": dict(sorted(counts.items())),
        "estimated_total_usd_heuristic": total,
        "max_api_calls": calls_cap,
        "max_estimated_cost_usd": cost_cap,
        "pricing_date_checks": age_rows,
        "blockers": blockers,
        "warnings": warnings,
        "structural_preview_passed": not blockers,
        "provider_calls_made": False,
        "provider_access_checked": False,
        "live_execution_approved": False,
    }


def render_markdown(result: dict[str, Any]) -> str:
    """Human-readable summary with explicit limitations and no prompt data."""
    lines = [
        "# Phase 3 — Run-specific Offline Preview",
        "",
        "No provider calls were made or authorized; pricing and model access "
        "have not been checked live.",
        "",
        f"- Selection: **{result['lab']} / {result['profile']} / {result['experiment']}**",
        f"- Planned logical calls: **{result['planned_logical_calls']}**",
        "- Possible attempts including configured operational retries: "
        f"**{result['possible_operational_attempts_at_configured_retry_limit']}**",
        f"- Estimated total (heuristic, USD): **{result['estimated_total_usd_heuristic']:.8f}**",
        f"- Configured call cap: **{result['max_api_calls']}**",
        f"- Configured estimated-cost cap: **{result['max_estimated_cost_usd']}**",
        f"- Structural preview passed: **{result['structural_preview_passed']}**",
        "- Live execution approved: **False**",
        "",
        "| Model | Planned logical calls |",
        "| --- | ---: |",
    ]
    for model, n in result["model_logical_calls"].items():
        lines.append(f"| {model} | {n} |")
    lines.extend(["", "## Pricing date checks", ""])
    for record in result["pricing_date_checks"]:
        lines.append(
            f"- {record['model']}: {record['status']} "
            f"({record['days_old'] if record['days_old'] is not None else 'N/A'} days)"
        )
    for section in ("blockers", "warnings"):
        lines.extend(["", f"## {section.title()}", ""])
        lines.extend(f"- {note}" for note in result[section])
        if not result[section]:
            lines.append("- None")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Preview Lab05/Lab06 planned calls/cost offline; no provider calls."
    )
    parser.add_argument("--lab", choices=("lab05", "lab06"), required=True)
    parser.add_argument("--experiment", default="all")
    parser.add_argument("--profile", default=None)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--format", choices=("md", "json"), default="md")
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    parser.add_argument("--max-price-age-days", type=int, default=30)
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--require-fresh-pricing", action="store_true")
    args = parser.parse_args(argv)
    if args.max_price_age_days < 0:
        parser.error("--max-price-age-days must be nonnegative")
    try:
        config = load_config(args.config)
    except (OSError, ConfigError, ValueError, TypeError, tomllib.TOMLDecodeError):
        parser.error("Could not load and validate configuration")
    section = config.lab05 if args.lab == "lab05" else config.lab06
    profile = args.profile or section.default_profile
    try:
        result = preview_run(
            config, lab=args.lab, profile=profile, experiment=args.experiment,
            as_of=args.as_of, max_price_age_days=args.max_price_age_days,
        )
    except ValueError:
        parser.error("Unsupported experiment, profile or missing model pricing")
    if args.format == "json":
        print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
    else:
        print(render_markdown(result), end="")
    stale = any(row["status"] == "stale" for row in result["pricing_date_checks"])
    failed = (args.strict and not result["structural_preview_passed"]) or (
        args.require_fresh_pricing and stale
    )
    return 2 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
