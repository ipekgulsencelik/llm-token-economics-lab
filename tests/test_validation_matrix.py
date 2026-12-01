"""Offline tests for Phase 3 static validation readiness (no Groq requests)."""

from __future__ import annotations

import json
from pathlib import Path

from lab_core.validation_matrix import (
    LAB_SPECS,
    build_matrix,
    default_live_execution_disabled,
    main,
    registered_lab_ids,
    render_markdown,
)

ROOT = Path(__file__).resolve().parents[1]


def test_manifest_matches_all_registered_labs_and_committed_artifacts():
    names = [spec[0] for spec in LAB_SPECS]
    assert names == [f"lab{i:02}" for i in range(1, 11)]
    assert set(names) == registered_lab_ids()
    report = build_matrix(ROOT)
    assert report["scope"] == "static_offline_scaffolding_only"
    assert report["default_live_execution_disabled"] is True
    assert report["scaffold_ready"] is True
    assert len(report["labs"]) == 10
    assert all(row["scaffold_status"] == "present" for row in report["labs"])
    assert all(row["offline_test_files"] for row in report["labs"])
    assert report["offline_test_results"] == "not_assessed"
    assert report["live_run_results"] == "not_assessed"
    assert default_live_execution_disabled(ROOT)
    assert report["labs"][6]["execution_mode"] == "offline_simulation"
    assert report["labs"][6]["live_provider_validation"] == "not_applicable"
    assert all(
        row["live_provider_validation"] == "not_assessed"
        for row in report["labs"] if row["lab"] != "lab07"
    )


def test_missing_artifacts_and_unsafe_default_fail_closed(tmp_path):
    empty = build_matrix(tmp_path, cli_labs={"lab01"})
    assert not empty["scaffold_ready"]
    assert empty["default_live_execution_disabled"] is False
    assert empty["labs"][0]["checks"]["cli_registered"] is True
    assert empty["labs"][0]["checks"]["guide_present"] is False
    assert empty["labs"][0]["checks"]["offline_test_files_present"] is False
    assert not default_live_execution_disabled(tmp_path)

    config = tmp_path / "config"
    config.mkdir()
    default = config / "default.toml"
    default.write_text("[execution]\nlive_api_enabled = true\n", encoding="utf-8")
    assert not default_live_execution_disabled(tmp_path)
    default.write_text("[execution]\nlive_api_enabled = false\n", encoding="utf-8")
    assert default_live_execution_disabled(tmp_path)
    default.write_text("invalid toml !", encoding="utf-8")
    assert not default_live_execution_disabled(tmp_path)


def test_cli_json_and_markdown_are_deterministic_and_never_claim_live_success(capsys):
    assert main(["--root", str(ROOT), "--format", "json", "--strict"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report == build_matrix(ROOT)
    assert "api_key" not in json.dumps(report).lower()

    assert main(["--root", str(ROOT), "--format", "md", "--strict"]) == 0
    rendered = capsys.readouterr().out
    assert rendered == render_markdown(report)
    assert "not_assessed" in rendered
    assert "static offline inventory" in rendered.lower()
    assert rendered.count("| lab") == 10  # one row for each laboratory


def test_strict_mode_fails_only_scaffolding_not_lack_of_live_runs(tmp_path, capsys):
    assert main(["--root", str(tmp_path), "--format", "json", "--strict"]) == 2
    report = json.loads(capsys.readouterr().out)
    assert report["scaffold_ready"] is False
    assert report["live_run_results"] == "not_assessed"
    assert main(["--root", str(tmp_path), "--format", "md"]) == 0
    assert "incomplete" in capsys.readouterr().out
