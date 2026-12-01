"""Offline regression tests for the live-experiment configuration preflight."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date

from lab_core.config import DEFAULT_CONFIG_PATH, load_config
from lab_core.live_preflight import audit_config, main, render_markdown


def test_default_preflight_uses_verified_public_prices_without_live_approval():
    cfg = load_config()
    report = audit_config(cfg, as_of=date(2026, 12, 1))

    assert report["scope"] == "offline_config_preflight"
    assert report["provider_calls_made"] is False
    assert report["live_experiment_approved"] is False
    assert report["live_execution_enabled_in_selected_config"] is False
    assert report["provider_model_availability"] == "not_checked"
    assert report["provider_prices_current"] == "not_checked"
    assert report["lab07"] == "offline_simulation_only"
    assert report["structural_preflight_passed"]
    assert not report["blockers"]
    assert report["stale_pricing_models"] == []
    assert cfg.pricing["openai/gpt-oss-20b"].input_per_1m_usd == 0.17
    assert cfg.pricing["openai/gpt-oss-20b"].output_per_1m_usd == 0.36
    assert cfg.pricing["openai/gpt-oss-20b"].cached_input_per_1m_usd == 0.09
    assert cfg.pricing["openai/gpt-oss-120b"].input_per_1m_usd == 0.33
    assert cfg.pricing["openai/gpt-oss-120b"].output_per_1m_usd == 0.71
    assert cfg.pricing["openai/gpt-oss-120b"].cached_input_per_1m_usd == 0.17
    assert len(report["budgets"]) == 9
    assert all(row["status"] == "configured" for row in report["budgets"])
    assert "lab07" not in {row["scope"] for row in report["budgets"]}
    assert report["model_pricing"]
    assert all(row["days_since_verification"] == 0 for row in report["model_pricing"])


def test_unpriced_model_and_missing_limit_are_blockers():
    cfg = load_config()
    cfg = replace(cfg, lab05=replace(cfg.lab05, max_api_calls=None))
    cfg = replace(cfg, lab06=replace(cfg.lab06, model="new-model-not-priced"))
    report = audit_config(cfg, as_of=date(2026, 12, 1))
    assert report["structural_preflight_passed"] is False
    assert any("lab05: no valid positive max_api_calls" in x for x in report["blockers"])
    assert any("new-model-not-priced" in x for x in report["blockers"])
    assert not report["live_experiment_approved"]


def test_malformed_future_and_nonfinite_prices_fail_closed():
    cfg = load_config()
    p = cfg.pricing.copy()
    p["openai/gpt-oss-20b"] = replace(
        p["openai/gpt-oss-20b"], input_per_1m_usd=float("nan"),
        price_verified_date="2050-01-01",
    )
    cfg = replace(cfg, pricing=p)
    report = audit_config(cfg, as_of=date(2026, 12, 1))
    assert not report["structural_preflight_passed"]
    assert any("Invalid non-finite" in x for x in report["blockers"])
    assert any("Future pricing verification date" in x for x in report["blockers"])

    p["openai/gpt-oss-20b"] = replace(
        p["openai/gpt-oss-20b"], input_per_1m_usd=0.10,
        price_verified_date="no-date",
    )
    invalid = audit_config(replace(cfg, pricing=p), as_of=date(2026, 12, 1))
    assert any("Missing or invalid pricing verification date" in x for x in invalid["blockers"])


def test_live_enabled_does_not_turn_preflight_into_api_call_or_approval():
    cfg = load_config()
    cfg = replace(cfg, execution=replace(cfg.execution, live_api_enabled=True))
    report = audit_config(cfg, as_of=date(2026, 12, 1))
    assert report["live_execution_enabled_in_selected_config"] is True
    assert report["provider_calls_made"] is False
    assert report["live_experiment_approved"] is False
    assert report["stale_pricing_models"] == []


def test_cli_json_strict_and_freshness_modes(capsys):
    args = ["--config", str(DEFAULT_CONFIG_PATH), "--as-of", "2027-01-02"]
    assert main(args + ["--format", "json", "--strict"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["structural_preflight_passed"]
    assert report["stale_pricing_models"]
    assert "GROQ_API_KEY" not in json.dumps(report)
    # Old prices should age out again without future tests mutating TOML.
    assert all(row["days_since_verification"] == 32 for row in report["model_pricing"])

    assert main(args + ["--format", "md", "--require-fresh-pricing"]) == 2
    output = capsys.readouterr().out
    assert output == render_markdown(report)
    assert "stale" in output
    assert "did not call Groq" in output
    assert "Lab09 batch submission" in output


def test_invalid_config_cli_emits_no_local_contents(tmp_path, capsys):
    path = tmp_path / "live.toml"
    path.write_text("secret-local-value = [not valid", encoding="utf-8")

    import pytest

    with pytest.raises(SystemExit) as exc:
        main(["--config", str(path), "--format", "json", "--strict"])
    assert exc.value.code == 2
    captured = capsys.readouterr()
    assert "Could not load and validate configuration TOML" in captured.err
    assert "secret-local-value" not in captured.err
    assert captured.out == ""
