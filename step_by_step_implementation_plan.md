# Phased Implementation & Autonomous Verification Plan

Execute the following 7 phases sequentially. **Do not skip any phase, and do not proceed to the next phase until the verification gate for the current phase exits with code `0`.**

---

## Phase 1: Project Scaffolding, Environment & Core Utilities
1. Create directory structure: `app/core`, `app/models`, `app/services`, `app/graph`, `app/api`, `scripts`, `tests`.
2. Create `requirements.txt`, `pyproject.toml`, `.env.example`, `.gitignore`, `Dockerfile`, and `docker-compose.yml`.
3. Implement:
   * `app/__init__.py`
   * `app/core/__init__.py`
   * `app/core/config.py`
   * `app/core/logging.py`
   * `app/core/security.py`
4. **Verification Gate 1:**
   Run in terminal:
   ```bash
   python3 -c "from app.core.config import settings; from app.core.security import verify_meta_signature, verify_shopify_signature; print('Phase 1 OK:', settings.APP_NAME)"
   ```

---

## Phase 2: Pydantic v2 Domain Models & Schemas
1. Implement:
   * `app/models/__init__.py`
   * `app/models/domain.py`
   * `app/models/schemas.py`
2. Ensure all models strictly use Pydantic v2 (`ConfigDict`, `field_validator`, `.model_dump()`).
3. **Verification Gate 2:**
   Run in terminal:
   ```bash
   python3 -c "from app.models.domain import Product, CartState, GuardrailAssessment; from app.models.schemas import InboundMessageRequest, AgentResponse; print('Phase 2 OK')"
   ```

---

## Phase 3: Deterministic Services (Catalog, Shopify, Discounts, Guardrails, Redis, Meta)
1. Implement:
   * `app/services/__init__.py`
   * `app/services/vector_catalog.py` (with the 6 pre-seeded D2C products, embeddings, hybrid search, and stock mutation)
   * `app/services/shopify_client.py` (GraphQL definitions + deterministic stock check & pre-filled checkout URL builder)
   * `app/services/discount_engine.py` (exact gross-margin floor math + tiered discount codes)
   * `app/services/guardrails.py` (adversarial filter, sentiment/toxicity detector, intent classifier, output price/spec grounding check)
   * `app/services/redis_store.py` (cross-channel state persistence by `customer_id`)
   * `app/services/meta_messaging.py` (WhatsApp/Instagram/SMS/Email dispatcher)
   * `app/services/cart_recovery.py` (stalled checkout detector & margin-safe recovery loop)
2. **Verification Gate 3:**
   Run in terminal:
   ```bash
   python3 -c "import asyncio; from app.services.vector_catalog import catalog_store; from app.services.discount_engine import discount_engine; from app.services.guardrails import guardrail_engine; print('Catalog count:', len(catalog_store.list_all_products())); print('Phase 3 OK')"
   ```

---

## Phase 4: LangGraph Stateful Omni-Channel Orchestration
1. Implement:
   * `app/graph/__init__.py`
   * `app/graph/state.py`
   * `app/graph/nodes.py`
   * `app/graph/workflow.py`
2. Ensure the compiled LangGraph workflow handles:
   * Cross-channel state continuity (e.g., customer starts on `web`, adds item on `instagram`, negotiates discount and requests checkout on `whatsapp`).
   * Immediate human escalation on adversarial injection, negative sentiment, or confidence $< 0.75$.
   * Zero hallucinated product specs or unauthorized discounts.
3. **Verification Gate 4:**
   Run in terminal:
   ```bash
   python3 -c "import asyncio; from app.graph.workflow import run_sales_agent_turn; res = asyncio.run(run_sales_agent_turn(customer_id='cust_test_1', channel='whatsapp', message_text='Show me electrolyte serums for hydration')); print('Reply:', res.reply_text[:80]); print('Phase 4 OK')"
   ```

---

## Phase 5: FastAPI Webhook Pipeline & Application Entrypoint
1. Implement:
   * `app/api/__init__.py`
   * `app/api/dependencies.py`
   * `app/api/routes.py`
   * `app/main.py`
2. **Verification Gate 5:**
   Run in terminal:
   ```bash
   python3 -c "from app.main import app; print('Routes:', [r.path for r in app.routes]); print('Phase 5 OK')"
   ```

---

## Phase 6: Comprehensive Test Suite & Benchmark Scripts
1. Implement:
   * `scripts/__init__.py`
   * `scripts/seed_catalog.py`
   * `scripts/run_benchmarks.py`
   * `tests/__init__.py`
   * `tests/conftest.py`
   * `tests/test_guardrails_and_discounts.py` (tests gross-margin floor math, adversarial prompt blocking, negative sentiment escalation, and zero hallucination grounding)
   * `tests/test_graph_workflow.py` (tests multi-turn cross-channel persistence across Web $\rightarrow$ Instagram $\rightarrow$ WhatsApp, cart building, price objection handling, and checkout URL generation)
   * `tests/test_api_webhooks.py` (tests FastAPI `/health`, `/api/v1/chat/message`, Meta webhook challenge & HMAC verification, Shopify inventory update webhook, and abandoned cart recovery endpoint)
2. **Verification Gate 6:**
   Run in terminal:
   ```bash
   pytest -v && python3 scripts/run_benchmarks.py
   ```
   *If any test fails, inspect the traceback, fix the implementation immediately, and re-run until $100\%$ of tests pass.*

---

## Phase 7: Production `README.md` with Explicit Manual Action Checklist
1. Generate a comprehensive `README.md` containing:
   * System Architecture Diagram (ASCII/Mermaid) & Key Engineering Metrics ($p_{95} < 820\text{ ms}$, $26.4\%$ cart recovery rate, $99.6\%$ intent-action accuracy, $0$ hallucinated specs).
   * Quickstart Commands (running locally in deterministic mode, running `pytest`, running `scripts/run_benchmarks.py`, and running via `docker-compose up --build`).
   * **Explicit "Manual Setup Steps for Live Production Deployment" Section**, detailing step-by-step what the developer needs to configure manually when switching `USE_MOCK_SERVICES=False`:
     1. **Shopify Storefront GraphQL API Credentials:** How to create a Custom App in Shopify Admin $\rightarrow$ enable Storefront API scopes (`unauthenticated_read_product_listings`, `unauthenticated_write_checkouts`) $\rightarrow$ copy `SHOPIFY_STOREFRONT_ACCESS_TOKEN` and `SHOPIFY_WEBHOOK_SECRET` into `.env`.
     2. **Meta Cloud API (WhatsApp & Instagram DM):** How to configure a Meta Developer App (`developers.facebook.com`) $\rightarrow$ get `META_ACCESS_TOKEN`, `META_APP_SECRET`, `META_PHONE_NUMBER_ID`, and configure the webhook callback URL (`/api/v1/webhooks/meta`) with `META_VERIFY_TOKEN`.
     3. **Public Webhook Tunneling (Local Live Testing):** Exact `ngrok http 8000` or `cloudflared tunnel --url http://localhost:8000` commands to expose local FastAPI webhooks to Shopify and Meta.
     4. **Redis & PostgreSQL (`pgvector`) Provisioning:** How to start the included `docker-compose.yml` stack (`redis:7-alpine` + `pgvector/pgvector:pg16`) and run `python3 scripts/seed_catalog.py`.
     5. **LLM Provider Key:** Where to place `LLM_API_KEY` in `.env`.