# Phase 3 — Run-specific offline preview (Lab05 and Lab06)

The repository-wide [live configuration preflight](offline-live-preflight.md)
checks only that configured models and caps exist. This additional CLI
previews a **specific workload** against the corresponding budget using
the real, deterministic experiment plan builders. The first implementation
supports only **Lab05 (model routing)** and **Lab06 (streaming)**. Other labs
retain the repository-wide preflight and their existing run-specific
`--dry-run` modes; unsupported labs are deliberately refused here.

## Commands

No API key, live configuration, or network is required:

```powershell
uv run python -m lab_core.run_preflight --lab lab05 --profile pilot --experiment all --strict
uv run python -m lab_core.run_preflight --lab lab05 --profile extended --experiment all --format json
uv run python -m lab_core.run_preflight --lab lab06 --profile default --experiment all --strict
uv run python -m lab_core.run_preflight --lab lab06 --profile default --experiment streaming
```

Supported Lab05 experiments: `all`, `fixed_model_baseline`,
`always_large`, `rule_based_routing`.
Supported Lab06 experiments: `all`, `non_streaming`, `streaming`.
Both accept `pilot`, `default` and `extended` profiles.

## How the preview works

The implementation reuses Lab05's `build_routing_plan`, the existing
deterministic `decide_for_strategy` (applied to the bundled golden tasks),
and Lab06's `build_streaming_plan`/`build_single_condition_plan`.
It does **not** reimplement the experimental matrices or mock LLM output.

It computes:

- Planned **logical API calls** by model, as intended by the selected
  experiment; no provider network attempts take place.
- The maximum number of **potential operational attempts** using the
  repository's configured `retry.max_attempts`. That is a theoretical
  maximum; it is not a prediction of actual retries or charges.
- The heuristic estimated total cost using the existing shared
  `conservative_per_call_cost_ceiling`: prompt length divided by four
  characters/token with a 1.5 safety margin, plus the configured completion
  token maximum. These are **not provider usage measurements**.
- Whether the planned logical call count exceeds the configured
  `max_api_calls` and whether the heuristic estimate exceeds
  `max_estimated_cost_usd`.
- Whether the model's **recorded** pricing date is older than the age
  threshold (`--max-price-age-days`, default 30).

The Lab05 estimate is calculated per task and selected model; Lab06 uses
its existing fixed incident prompt. Actual runtime budget reservation can
be stricter because it can reserve at the longest prompt / most expensive
model rate. A successful preview therefore **does not guarantee** that the
runtime will accept every request.

The `--strict` option returns status 2 for violated caps, absent model
price records, invalid prices or impossible/future dates.
`--require-fresh-pricing` additionally returns 2 for stale records.
`--as-of YYYY-MM-DD` enables reproducible date-sensitive tests.

## Safety and interpretation

This is a preparation tool, not live execution authorization.
`live_execution_approved` is always `false`.
No Groq credentials are read; prompts, raw model responses and local
saved results are not exported. No files are written, including
`results/`. The dashboard and the underlying experiment runners remain
unchanged.

The actual prompt token count is unknown before provider tokenization.
A high-token-density prompt, repeated retries, account-specific charges,
or billing on failed calls can exceed the preview. Therefore the
`estimated_total_usd_heuristic` field is **not a guaranteed price ceiling**.
The configured experiment budget remains a local estimate too.

The offline preview cannot verify model availability, Groq permissions,
supported request parameters, current prices, or account quotas. The
experimental design, retry policy and exact pricing should be approved
before invoking any `--live` command. Lab07 remains simulation-only;
Lab09's batch submission remains a separately controlled operation.

For more context see [Lab05](lab05-model-routing.md),
[Lab06](lab06-streaming-and-perceived-latency.md),
[Lab Validation Matrix](live-validation-matrix.md) and
[Benchmark Methodology](benchmark-methodology.md).
