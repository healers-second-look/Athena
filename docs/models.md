# Model-agnostic harness — profiles, adapters, and task routes

Concise setup and operations guide for the `secondlook.llm` layer and the
validation harness that picks per-task models.

## Concepts

| Concept | Role |
|--------|------|
| **Profiles** | Named endpoints (`ModelProfile`): adapter, model id, base URL, pricing, capabilities (`on_prem`, tools, JSON schema, `vision`). Optional `kind: speech` for STT (`price_per_minute`). |
| **Adapters** | `anthropic`, `openai_compatible`, and offline mocks — each implements `ChatModel.generate`. |
| **Registry** | `get_model(profile_name)` builds chat adapters; `get_speech_model(profile_name)` for `kind: speech` profiles. Tracing and cost annotation on both. |
| **Task routes** | Committed YAML mapping **task → primary + fallbacks**, built from sweep JSONL with safety gates. |
| **On-prem guard** | Profiles with `capabilities.on_prem: true` cannot chain to off-prem models unless `allow_offprem_fallback` is set; agent and intake routes require on-prem. |
| **Cost** | `price_in_per_mtok` / `price_out_per_mtok` on profiles; sweep rows record `cost_usd` per case. |
| **Cache** | `ResponseCache` JSONL replay for sweeps (`--cache` on eval runner). |
| **Traces** | `TracingModel` wraps resolved models for observability. |
| **Prompt registry** | `secondlook.llm.prompts` versioned templates (e.g. intake per document type). |

## Environment variables

| Variable | Purpose |
|----------|---------|
| `ATHENA_MODEL_PROFILES` | Path to YAML profile file merged over env defaults. |
| `ATHENA_LLM_PROFILE` | Profile name for `get_llm_client()` synthesis/chat legacy path. |
| `ATHENA_LLM_ON_PREM` | Override on-prem detection for `ATHENA_LLM_BASE_URL` (`true` / `false`). |
| `ATHENA_MODEL_ROUTES` | Path to committed task routes YAML (`get_model_for_task`). |
| `ATHENA_PATIENT_PROJECTION` | When `1`, rebuilding the patient subgraph after proposal accept (`plan_projection` + `rebuild_case_projection`). Off by default. |
| `ATHENA_INGEST_MAX_BYTES` | Max upload size for `POST /api/cases/{id}/documents` (default 25 MiB). |
| `ATHENA_RETRIEVAL_V2` | Enable v2 retrieval path in chat knowledge (`true` / `1`). |
| `ATHENA_CHAT_AGENT` | Enable agent mode in chat engine (`true` / `1`). |
| `ATHENA_LLM_ENABLED` | Turn on live LLM for validation scripts (`true` / `1`). |
| `ATHENA_LLM_PROVIDER` | Legacy provider id (`anthropic`, `openai_compatible`). |
| `ATHENA_LLM_BASE_URL` | OpenAI-compatible base URL (e.g. vLLM, Ollama, OpenRouter). |
| `ATHENA_LLM_MODEL` | OpenAI-compatible or Anthropic model id (base URL vs direct API). |

Supporting keys: `ANTHROPIC_API_KEY`, `ATHENA_LLM_API_KEY`, `OPENAI_API_KEY` —
resolved via `api_key_env` on each profile.

## Example profiles (YAML)

```yaml
profiles:
  ollama-local:
    adapter: openai_compatible
    base_url: http://localhost:11434/v1
    model: llama3.2
    capabilities:
      tools: true
      json_schema: true
      on_prem: true

  vllm-private:
    adapter: openai_compatible
    base_url: https://llm.internal.example/v1
    model: Qwen2.5-72B-Instruct
    api_key_env: ATHENA_LLM_API_KEY
    capabilities:
      tools: true
      on_prem: true
    price_in_per_mtok: 0
    price_out_per_mtok: 0

  openrouter-cloud:
    adapter: openai_compatible
    base_url: https://openrouter.ai/api/v1
    model: deepseek/deepseek-chat
    api_key_env: OPENAI_API_KEY
    capabilities:
      tools: true

  anthropic:
    adapter: anthropic
    model: claude-sonnet-4-20250514
    api_key_env: ANTHROPIC_API_KEY
    capabilities:
      tools: true
      json_schema: true
```

Point `ATHENA_MODEL_PROFILES` at this file. For a quick local default without
YAML, set `ATHENA_LLM_BASE_URL` and `ATHENA_LLM_MODEL` (and optionally
`ATHENA_LLM_ON_PREM`).

## Running evaluations

### Retrieval gold

From the repo root with `PYTHONPATH=src`:

```bash
python validation/llm_eval_run.py --subsystem retrieval
```

Writes `validation/retrieval_eval_results.md`.

### Subsystem LLM eval (single provider)

```bash
python validation/llm_eval_run.py --subsystem synthesis
python validation/llm_eval_run.py --subsystem intake
python validation/llm_eval_run.py --subsystem citation_acceptance
```

Requires `ATHENA_LLM_ENABLED=true` and provider env for live models.

### Multi-profile sweep

```bash
python validation/llm_eval_run.py --profiles mock-outline,mock-terse --subsystems synthesis,citation_acceptance,intake,chat_citation,agent
```

Append-only rows land in `validation/results/<run_id>.jsonl`. A markdown matrix
is written to `validation/results/matrix_<run_id>.md` and
`validation/results/latest_matrix.md`.

### Build task routes

After reviewing sweep rows:

```bash
python validation/build_routes.py --results validation/results --out config/routes.generated.yaml
```

Optional: `--policy path/to/policy.yaml`. The output is **generated** — edit
headers and exclusions, then commit. Runtime code only **reads** this file via
`ATHENA_MODEL_ROUTES`; it never regenerates routes.

## Reading the sweep matrix

Each subsystem section lists one row per profile: pass rate, safety violation
count, mean cost and latency, and agent-only columns (citation faithfulness,
fabrication rate, gold recall, refusal accuracy). Subsystem error rows
(`case_id == __subsystem_error__`) indicate the profile could not run that eval
at all.

## Routing gates (build time)

For each task, `build_routes` aggregates the **latest** sweep run per
profile × subsystem, then applies hard exclusions:

1. Subsystem error row present  
2. Any `safety_violation`  
3. Mean fabrication rate above policy max (default 0.0)  
4. Pass rate below policy min (default 0.5)  
5. Profile not in active profile set  
6. Task requires on-prem but profile is off-prem  

Survivors rank by pass rate (desc), mean cost per case (asc; missing cost
treated as 0 for on-prem), mean latency (asc), then profile name. Primary is
first; up to `max_fallbacks` (default 2) follow, never off-prem when the task
requires on-prem.

Tasks: `chat`, `agent`, `synthesis`, `intake_extraction`, `intake_vision`, `stt`,
`review_edit`. `criteria_extraction` has no automatic route until sweep coverage
exists. **Patient data ingestion** sweeps use subsystems `ingest_text` and
`ingest_vision` (see `docs/ingestion.md`). Vision chat messages use
`Message.user_with_images`; STT uses `get_speech_model` or `get_speech_model_for_task("stt")`.

## Using routes in code

```python
from secondlook.llm.routing import get_model_for_task

model = get_model_for_task("agent")  # needs ATHENA_MODEL_ROUTES
```

Intake: `ClaudeExtractionBackend` uses the `intake_extraction` route when
`ATHENA_MODEL_ROUTES` is set and no `llm_client` is injected; otherwise
behavior is unchanged.

Each profile named in a route is used on its own: its `fallback:` list from
the profiles file is not followed. The route lists every fallback it allows, so
an on-prem-only task can never reach a cloud model through a profile's own chain.

## Agent guarantees (eval scope)

The agent harness checks **citation verification**, **remove-only self-check**,
and **refusal** behavior on gold cases. It measures fabrication rate and related
metrics. It does **not** perform clinical validation of recommendations — treat
passing evals as necessary engineering gates, not medical sign-off.