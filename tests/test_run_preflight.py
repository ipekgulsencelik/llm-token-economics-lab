"""Regression coverage for read-only run-specific preview from real lab matrices."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date

import pytest

from lab_core.config import load_config
from lab_core.run_preflight import main, preview_run, render_markdown


@pytest.mark.parametrize(
    ("lab", "profile", "experiment", "count"),
    [
        ("lab05", "pilot", "all", 8),
        ("lab05", "default", "all", 12),
        ("lab05", "extended", "all", 18),
        ("lab05", "default", "always_large", 6),
        ("lab05", "pilot", "fixed_model_baseline", 4),
        ("lab06", "pilot", "all", 4),
        ("lab06", "default", "all", 10),
        ("lab06", "extended", "all", 16),
        ("lab06", "default", "streaming", 5),
        ("lab06", "default", "non_streaming", 5),
    ],
)
def test_native_plans_have_correct_call_count_and_no_provider_calls(
    lab, profile, experiment, count,
):
    config = load_config()
    result = preview_run(
        config, lab=lab, profile=profile, experiment=experiment,
        as_of=date(2026, 12, 1),
    )
    assert result["planned_logical_calls"] == count
    assert sum(result["model_logical_calls"].values()) == count
    assert result["possible_operational_attempts_at_configured_retry_limit"] == (
        count * config.retry.max_attempts
    )
    assert result["estimated_total_usd_heuristic"] > 0
    assert result["provider_calls_made"] is False
    assert result["live_execution_approved"] is False
    assert result["provider_access_checked"] is False
    assert result["structural_preview_passed"] is True
    assert result["blockers"] == []
    assert all(row["status"] == "current_by_recorded_date"
               for row in result["pricing_date_checks"])


def test_model_routing_selects_correct_models_from_actual_plan():
    result = preview_run(
        load_config(), lab="lab05", profile="extended", experiment="all",
        as_of=date(2026, 12, 1),
    )
    models = result["model_logical_calls"]
    assert set(models) == {"openai/gpt-oss-20b", "openai/gpt-oss-120b"}
    assert sum(models.values()) == 18
    # Always-large and always-small conditions both occur in extended.
    assert all(count >= 6 for count in models.values())


def test_missing_caps_are_blockers_and_strict_fails_without_live_requests():
    config = load_config()
    config = replace(config, lab06=replace(config.lab06, max_api_calls=2))
    preview = preview_run(
        config, lab="lab06", profile="default", experiment="all",
        as_of=date(2026, 12, 1),
    )
    assert not preview["structural_preview_passed"]
    assert any("Planned logical calls (10) exceed cap (2)" in message
               for message in preview["blockers"])

    config = replace(config, lab06=replace(config.lab06,
        max_api_calls=16, max_estimated_cost_usd=0.000000001))
    preview = preview_run(
        config, lab="lab06", profile="default", experiment="all",
        as_of=date(2026, 12, 1),
    )
    assert any("heuristic estimate exceeds configured" in msg
               for msg in preview["blockers"])


def test_price_freshness_is_separate_from_structural_run_checks():
    report = preview_run(
        load_config(), lab="lab05", profile="pilot", experiment="all",
        as_of=date(2027, 1, 2),
    )
    assert report["structural_preview_passed"]
    assert all(row["status"] == "stale" for row in report["pricing_date_checks"])
    assert any("Recorded prices are stale" in warning
               for warning in report["warnings"])


def test_cli_outputs_no_credentials_or_prompt_text(capsys):
    args = ["--lab", "lab05", "--profile", "pilot", "--as-of", "2026-12-01"]
    assert main(args + ["--format", "json", "--strict"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["planned_logical_calls"] == 8
    assert "GROQ_API_KEY" not in json.dumps(data)
    assert "prompt" not in data
    assert main(args + ["--format", "md", "--require-fresh-pricing"]) == 0
    rendered = capsys.readouterr().out
    assert rendered == render_markdown(data)
    assert "Live execution approved: **False**" in rendered
    assert main(args[:-1] + ["2027-01-02", "--require-fresh-pricing"]) == 2
    assert "stale" in capsys.readouterr().out


def test_unsupported_experiments_fail_cleanly_without_running_lab(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--lab", "lab05", "--experiment", "submit_batch"])
    assert exc.value.code == 2
    assert "Unsupported experiment" in capsys.readouterr().err
