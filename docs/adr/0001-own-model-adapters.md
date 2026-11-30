# ADR 0001: Own thin LLM adapters instead of a meta-proxy library

## Status

Accepted (2026-12-01)

## Context

SecondLook routes patient-adjacent text through several LLM-backed subsystems
(chat, agent, synthesis, intake). We need to compare candidate models offline,
commit safe per-task routes, and run against Anthropic, self-hosted vLLM/Ollama,
or OpenAI-compatible gateways without locking the product to one vendor.

Clinical deployments care about supply-chain surface area: every transitive
dependency is a patch and audit obligation. A catch-all routing library (e.g.
LiteLLM) would centralize convenience but also centralize risk.

## Decision

We maintain **thin adapters** in `secondlook.llm`:

- **Anthropic**: official SDK + httpx, wrapped as `ChatModel`.
- **OpenAI-compatible**: httpx against the chat-completions schema (vLLM, Ollama,
  OpenRouter, Groq, Together, and Gemini-compatible endpoints that speak the
  same wire format).

Shared types (`Message`, `ModelResponse`, `Capabilities`), profile YAML
(`ModelProfile`), registry (`get_model`, `FallbackChatModel`), tracing, and
optional response cache live in one small package. Task routes are **generated
offline** from harness sweeps and read at runtime from a committed YAML file
(`ATHENA_MODEL_ROUTES`), never recomputed in production code paths.

## Alternatives considered

### LiteLLM (or similar meta-proxy)

**Rejected** for v1: large dependency graph, opaque provider behavior, and harder
to reason about in a regulated clinical setting. The adapter surface we need is
small (chat completions + tools on Anthropic). We may revisit an optional extra
later if multi-provider maintenance cost dominates.

### Hard-code Anthropic only

**Rejected**: blocks on-prem evaluation and sweep-driven routing; contradicts
the model-agnostic harness goal.

## Consequences

- **Positive**: Minimal dependencies; explicit capability checks; sweep results
  directly feed committed routes; on-prem guards are enforced in profiles and
  again at route load time.
- **Negative**: Each new wire format needs a first-class adapter (acceptable —
  we only add adapters we actually deploy).
- **Operational**: Operators maintain `config/model_profiles.yaml` (or env
  defaults), run `validation/build_routes.py` after sweeps, and point
  `ATHENA_MODEL_ROUTES` at the reviewed YAML.