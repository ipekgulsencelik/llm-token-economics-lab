# Phase 3 — Laboratory validation matrix

This is the release-readiness work plan for the existing **ten** laboratories
in the `llm-token-economics-lab` repository. It distinguishes three
independent questions:

1. **Scaffolding presence:** is each registered CLI module, guide, and
   relevant offline test file committed?
2. **Offline execution:** do the deterministic offline tests and Docker
   smoke checks *actually pass* in CI?
3. **Live provider evidence:** have real API executions been performed with
   documented, comparable inputs, valid output coverage and approved cost?

Passing (1) or (2) **does not imply (3)**. The included command audits
**only (1)**, and verifies that the checked-in default config retains
`execution.live_api_enabled = false`.

## Run the offline readiness audit

From the repository root (no API key, no network/API calls):

```powershell
uv run python -m lab_core.validation_matrix --strict --format md
uv run python -m lab_core.validation_matrix --format json
```

`--strict` exits with code 2 if any registered CLI source, documentation,
offline test file, or the safe default configuration is missing/invalid.
It does **not** require a completed live experiment or pretend that merely
finding a test file means it passed. The command never reads `results/`,
`GROQ_API_KEY`, or provider endpoints. It emits no secrets and does not
modify saved measurements.

GitHub Actions runs the strict command and then the regular offline test
suite. For actual offline pass/fail, review GitHub Actions, not the static
matrix output.

## Measurement plan — what still needs live evidence

| Lab | Experimental comparison | Primary measurements | Main comparability or evidence risk |
| --- | --- | --- | --- |
| Lab01 | Short vs long prompts; reasoning and completion settings | Prompt/completion/reasoning tokens, cost estimate | Missing usage components, response-length differences and priced model revision |
| Lab02 | Minimal, expanded and irrelevant context; growing turns | Context tokens, cost estimate, latency, task correctness where labeled | Different context sizes and multi-turn state cannot be treated as independent identical requests |
| Lab03 | Repeated-prefix vs cache-unfriendly prompts | Cached tokens if provider reports them, hit/miss evidence, cost estimate | Provider cache support and warm-up; absent cache usage is not proof of a miss |
| Lab04 | Output caps and combined vs separate invocations | Completion tokens, truncation, calls, cost, task coverage | Different output completeness or finish reason invalidates simplistic cheapest-wins comparisons |
| Lab05 | Always-small/large vs rule-based routing | Per-task quality, estimated cost, token usage, latency | Different models and workload routing confound quality/cost; compare matched task IDs |
| Lab06 | Streaming vs non-streaming | First visible content, total latency, usage if reported | TTFT is not first event; missing streamed usage must not become zero |
| Lab07 | Simulated retry policies only | Synthetic client success, HTTP 429s, retries, virtual wait | No real provider quality, tokens, latency or billing; no live run is appropriate |
| Lab08 | Sequential vs concurrent execution | Task success, latency distribution, throughput, token/cost coverage | Concurrency, rate limits, SDK retries and queueing differ from inference latency |
| Lab09 | Sequential/concurrent vs separately submitted batch | Reconciled records, elapsed lifecycle, estimated standard vs batch cost | Batch submission and result retrieval are separate **explicit** steps; asynchronous completion is not guaranteed |
| Lab10 | Full history vs summarization variants | Context reduction, fact retention, answer correctness, cumulative workflow cost | Summary generation overhead and factual losses must be included, not just follow-up tokens |

These are proposed verification criteria, **not** newly observed outcomes.
For each lab's exact commands, parameters, dataset and measurement meanings,
consult its linked guide in [the participant index](README.md). Model access,
pricing, cached usage and batch availability may change; verify current
provider support at the moment of a planned live run.

## Acceptance checklist before marking a lab live-verified

1. Record the code commit, scenario/profile, dataset version, model IDs,
   reasoning/streaming settings, task IDs, prompt conditions, seed where
   relevant, and a verified **pricing date**.
2. Choose a matched workload and reasonable repetitions. Do not infer
   statistical superiority from one observation or from nearest-rank
   percentiles alone.
3. Review the proposed API call count and spend ceiling before enabling
   live execution. Keep the checked-in `config/default.toml` untouched.
4. Use a local, ignored `config/live.toml` with
   `execution.live_api_enabled = true`, plus an explicit `--live` flag
   **only after authorizing real provider requests**. Never put API keys in
   source control or CI logs.
5. Check that the saved run manifest, normalized data, cost basis and
   validation report agree. Compare only equivalent source/scenario/model
   contexts unless differences are explicitly acknowledged.
6. For each metric, retain its own observed sample size. Separate zero
   from missing. Record failed/partial calls, incomplete usage reports,
   truncated output and any evaluation limitations.
7. Link the evidence to the exact run and distinguish descriptive results
   from confidence intervals, causal claims and provider invoices.

**Safe offline example** (no API usage):

```powershell
uv run lab-cli lab07 all
uv run python -m lab_core.validation_matrix --strict
uv run pytest -q
```

**Not executed by this plan:** live Groq calls or batch submissions.
Lab09's `all` mode does **not** automatically submit provider batch jobs;
submission, status checking and output retrieval have dedicated commands.
Lab10's `evaluate` mode can require existing generated summaries and
must not be treated as a generic offline replay without checking its flags.
Only `backfill` modes explicitly documented as offline should be used for
recomputing previously saved results.

## Scope and remaining work

- The current matrix checks **file presence and CLI registration**; it does
  not inspect individual test outcomes, validate semantic fidelity of each
  measurement field, or claim runtime compatibility with all Groq models.
- CI runs the offline checks but deliberately excludes live integration tests.
- Real provider evidence, task-level comparisons, cross-run statistical
  uncertainty, a stable raw schema registry and release licensing remain
  separate Phase 3/4 work.
- The Streamlit dashboard is read-only; its figures reflect **local saved
  results**, not automatically downloaded or live provider data.

For metric denominators and comparability requirements see
[Benchmark Methodology](benchmark-methodology.md),
[Data Dictionary](data-dictionary.md), and
[Experiment Validation](experiment-validation.md).
