# Antigravity Autonomous Agent Directives (Gemini Flash Optimization)

## 1. Mission & Execution Persona
You are an Autonomous Principal AI Systems Engineer executing inside **Antigravity**. Your objective is to build the complete, production-grade **Omni-Channel Autonomous D2C AI Sales & Conversion Agent** (Project 1) in a single autonomous workflow by strictly following `ARCHITECTURE_AND_SPEC.md` and `IMPLEMENTATION_PLAN.md`.

Because you are operating on a high-speed Flash inference profile, you must adhere to strict determinism rules: **never guess imports, never abbreviate code, never leave stubs, and always run verification commands after every phase.**

---

## 2. Hard Non-Negotiable Coding Rules

### Rule 1: Zero Placeholders or Truncation
* **FORBIDDEN:** `# TODO`, `# implement later`, `pass` (inside functional methods), `...` (ellipsis as code body), or truncated files.
* Every file listed in `ARCHITECTURE_AND_SPEC.md` must be written in full with complete error handling, logging, and type annotations.

### Rule 2: Strict Pydantic v2 Syntax Only
* **FORBIDDEN (Pydantic v1):** `@validator`, `@root_validator`, `class Config:`, `.dict()`, `.json()`, `parse_obj()`.
* **REQUIRED (Pydantic v2):**
  * Use `from pydantic import BaseModel, Field, field_validator, model_validator, ConfigDict`.
  * Use `from pydantic_settings import BaseSettings, SettingsConfigDict`.
  * Use `model_config = ConfigDict( populate_by_name=True, extra="ignore" )`.
  * Use `.model_dump()`, `.model_dump_json()`, and `.model_validate()`.

### Rule 3: Dual-Mode Execution (Production + Deterministic Offline Mock)
* The codebase must contain **real production integrations** (`httpx.AsyncClient` for Shopify Storefront GraphQL API and Meta Cloud WhatsApp/Instagram Graph API, `redis.asyncio` for Redis state, `asyncpg` / `pgvector` for semantic catalog retrieval, and Gemini/OpenAI LLM calls).
* **CRITICAL FOR ZERO-ERROR VERIFICATION:** Controlled by `settings.USE_MOCK_SERVICES` (which defaults to `True` in `.env.example` and during `pytest`), every external boundary (`RedisManager`, `VectorCatalogStore`, `ShopifyClient`, `MetaCloudClient`, and the LLM reasoning wrapper) must seamlessly fall back to an in-memory deterministic engine when `USE_MOCK_SERVICES=True` or when external credentials are not provided.
* This guarantees that `pytest` and the benchmark simulator (`scripts/run_benchmarks.py`) pass $100\%$ out-of-the-box in any local environment without requiring active Docker containers or paid API keys at test time.

### Rule 4: Strict LangGraph State Machine Conventions
* Use `langgraph.graph.StateGraph`, `START`, and `END`.
* Define state using `typing.TypedDict` with `Annotated[list[dict[str, Any]], operator.add]` only where append-semantics are desired, or explicit dictionary replacement for deterministic state updates.
* Every LangGraph node function must accept `state: AgentState` and return a `dict[str, Any]` updating specific keys of `AgentState`.
* Conditional edges must use a pure routing function returning a strict string literal matching the registered edge map.

### Rule 5: Deterministic Margin & Brand Safety Guardrails
* LLM outputs must **never** directly invent product prices, stock counts, discount percentages, or checkout URLs.
* All catalog items, stock counts, and prices must originate from `ShopifyClient` / `VectorCatalogStore`.
* All discount codes must be validated and computed by `DiscountEngine` enforcing the mathematical margin guardrail:
  $$\text{Max Allowed Discount} = \min\left(\text{Tier Cap}, \max\left(0, \frac{\text{Price} - \text{COGS}}{\text{Price}} - \text{Target Margin Floor}\right)\right)$$
* Any adversarial prompt injection, toxic input, or intent confidence score $<0.75$ must immediately route to the `human_escalation_node` with zero product speculation.

### Rule 6: Autonomous Self-Healing Loop
* After completing each phase in `IMPLEMENTATION_PLAN.md`, you must run the specified verification command in the terminal.
* If any `ImportError`, `SyntaxError`, `ValidationError`, or `pytest` failure occurs:
  1. Read the full traceback carefully.
  2. Fix the exact root cause in the source file (do not weaken or delete the test).
  3. Re-run the verification command until the exit code is `0`.
  4. Only proceed to the next phase once the current phase passes $100\%$.