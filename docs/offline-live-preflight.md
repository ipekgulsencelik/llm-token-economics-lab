# Phase 3 — Offline configuration and pricing preflight

The next step after [lab scaffolding readiness](live-validation-matrix.md)
is to audit the **configured** model IDs, price-date provenance, and
lab-specific limits before considering a real experiment. This command is
completely offline, uses `lab_core.config.load_config` (the same TOML loader
as the experiments), and never invokes Groq or reads provider credentials.

## Run on the checked-in safe configuration

```powershell
uv run python -m lab_core.live_preflight --config config/default.toml --strict
uv run python -m lab_core.live_preflight --format json
```

The first command validates that configured experiment modes have a
positive `max_api_calls` and `max_estimated_cost_usd` ceiling, that each
referenced model has a local pricing entry, and that the recorded
pricing dates and nonnegative finite prices are structurally valid. The
command also prints `execution.live_api_enabled` from the inspected file.

For this repository's current recorded price dates (**2026-10-21**), a
**2026-12-01** audit with a 30-day age threshold reports them as **stale**.
This is not a claim that Groq's current prices or model availability have
been checked. To request a nonzero exit code for aged-out price records,
use:

```powershell
uv run python -m lab_core.live_preflight --require-fresh-pricing
```

`--strict` fails only on missing/invalid modeled limits and pricing
**structure**; age-based warnings are deliberately separate so CI can
enforce safety invariants while exposing outdated assumptions.
`--require-fresh-pricing` also checks the 30-day freshness threshold.
Use `--max-price-age-days` to change that policy and `--as-of YYYY-MM-DD`
for deterministic audits. An acceptable date string is not independent
verification that the listed provider price is correct.

To inspect a personal local configuration without turning on API execution:

```powershell
uv run python -m lab_core.live_preflight --config config/live.toml --format md
```

It **does not** grant live execution permission or require `GROQ_API_KEY`.
It does not export the complete TOML file, key/value dump, prompt content,
credentials or local experiment results. Keep `config/live.toml` ignored
and never upload local secrets to Git.

## What is and is not covered

| Check | Meaning |
| --- | --- |
| Model IDs referenced in config | Can be found in the model selection/caching sections |
| Pricing presence and format | Every referenced model has a nonnegative finite local cost entry and an ISO date |
| Pricing age | Age of repository's **recorded verification date**, not a live provider price lookup |
| Experiment budget limits | Positive configured `max_api_calls` and `max_estimated_cost_usd` for Lab01 effort, Lab02–06, Lab08–10 real-time scopes |
| Lab07 | Explicitly excluded: no provider API requests |
| Groq model availability | **Not checked**; must be confirmed externally immediately before live experiments |
| Current Groq prices | **Not checked**; must be verified against the provider's current pricing before enabling experiments |
| Actual billing / retries | **Not guaranteed** by a local estimated cap; independently monitor any authorized run |
| Batch processing | Lab09's batch submission is a separate, explicitly authorized lifecycle, not automatically submitted by this tool |
| Other execution modes | Lab01 basic and any retired/optional modes require separate per-run cost review; this audit is not a universal gate |

This preflight is a **preparation and risk-reporting tool**, never a
certification, automated provider-availability test, or authorization to
make billable calls. In particular, `structural_preflight_passed = true`
does not imply `live_experiment_approved = true`. The latter is always
`false` in this report.

## Acceptance criteria before a permitted real experiment

First verify a model's current availability, supported parameters, and
pricing on the provider's current documentation. Then check the requested
scenario's exact planned call count, prompt size, output caps, retries and
cost limit. Record the source commit, model/pricing snapshot, workload,
request IDs, output coverage, observed-n denominators, and saved run
manifest. Obtain explicit authorization for the live request or any
separately submitted batch job.

CI runs only the default **offline** preflight and offline tests. Neither
this command nor the CI process opts into live calls. See
[Benchmark Methodology](benchmark-methodology.md),
[Experiment Comparison](experiment-comparison.md) and
[Lab Validation Matrix](live-validation-matrix.md) for interpretation.
