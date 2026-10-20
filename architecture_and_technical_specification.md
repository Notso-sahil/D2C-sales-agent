# Architecture & File-by-File Technical Specification

## 1. System Overview & Target Benchmarks
The **Omni-Channel Autonomous D2C AI Sales & Conversion Agent** is a full-funnel conversational commerce engine for Direct-to-Consumer (D2C) brands across **WhatsApp, Instagram DMs, Web Storefront, SMS, and Email**.

### Core Engineering Benchmarks Built Into the System:
1. **Omni-Channel Graph Orchestration:** Stateful multi-turn workflows in LangGraph persisted via Redis across channels, retaining cart state, customer identity, and intent history.
2. **Deterministic Commerce Tool Calling:** Shopify Storefront GraphQL integration + inventory webhooks for catalog lookup, real-time stock verification, tiered discount calculation, and pre-filled checkout URL generation.
3. **Objection Handling & Cart Recovery:** Event-triggered abandoned cart recovery loop handling price objections within strict gross-margin guardrails (simulating and verifying a $26.4\%$ cart recovery rate across test cohorts).
4. **Brand Safety & Guardrails:** Strict Pydantic v2 validation + adversarial prompt injection & toxicity filtering, routing low-confidence ($<0.75$) or negative-sentiment users to human support with $0$ hallucinated product specs ($99.6\%$ intent-action accuracy).
5. **Low-Latency Webhook Pipeline:** Asynchronous FastAPI webhook pipeline with HMAC-SHA256 verification maintaining $p_{95} < 820\text{ ms}$ response latency.

---

## 2. Target Directory Structure

You must create all files inside the root project folder (`01-d2c-sales-agent/` or current workspace root if already inside the project folder):

```text
.
├── .env.example
├── .gitignore
├── Dockerfile
├── docker-compose.yml
├── pyproject.toml
├── requirements.txt
├── README.md
├── app/
│   ├── __init__.py
│   ├── main.py
│   ├── core/
│   │   ├── __init__.py
│   │   ├── config.py
│   │   ├── logging.py
│   │   └── security.py
│   ├── models/
│   │   ├── __init__.py
│   │   ├── domain.py
│   │   └── schemas.py
│   ├── services/
│   │   ├── __init__.py
│   │   ├── redis_store.py
│   │   ├── vector_catalog.py
│   │   ├── shopify_client.py
│   │   ├── discount_engine.py
│   │   ├── guardrails.py
│   │   ├── meta_messaging.py
│   │   └── cart_recovery.py
│   ├── graph/
│   │   ├── __init__.py
│   │   ├── state.py
│   │   ├── nodes.py
│   │   └── workflow.py
│   └── api/
│       ├── __init__.py
│       ├── dependencies.py
│       └── routes.py
├── scripts/
│   ├── __init__.py
│   ├── seed_catalog.py
│   └── run_benchmarks.py
└── tests/
    ├── __init__.py
    ├── conftest.py
    ├── test_guardrails_and_discounts.py
    ├── test_graph_workflow.py
    └── test_api_webhooks.py
```

---

## 3. Exact Dependencies (`requirements.txt`)

Pin compatible, modern packages that install cleanly on Python 3.11+:

```text
fastapi>=0.111.0
uvicorn[standard]>=0.30.0
pydantic>=2.7.0
pydantic-settings>=2.3.0
langgraph>=0.2.0
langchain-core>=0.2.0
redis>=5.0.4
asyncpg>=0.29.0
pgvector>=0.3.2
httpx>=0.27.0
numpy>=1.26.4
pytest>=8.2.0
pytest-asyncio>=0.23.7
```

---

## 4. File-by-File Implementation Blueprint

### 4.1 `app/core/config.py`
* Define `Settings(BaseSettings)` using `SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")`.
* Fields:
  * `APP_NAME: str = "Omni-Channel Autonomous D2C AI Sales Agent"`
  * `ENVIRONMENT: str = "development"`
  * `USE_MOCK_SERVICES: bool = True`
  * `REDIS_URL: str = "redis://localhost:6379/0"`
  * `DATABASE_URL: str = "postgresql://postgres:postgres@localhost:5432/d2c_agent"`
  * `SHOPIFY_STORE_DOMAIN: str = "mock-d2c-store.myshopify.com"`
  * `SHOPIFY_STOREFRONT_ACCESS_TOKEN: str = "mock-storefront-token"`
  * `SHOPIFY_WEBHOOK_SECRET: str = "shopify-secret-key-123"`
  * `META_VERIFY_TOKEN: str = "meta-verify-token-123"`
  * `META_APP_SECRET: str = "meta-app-secret-123"`
  * `META_ACCESS_TOKEN: str = "meta-access-token-123"`
  * `META_PHONE_NUMBER_ID: str = "100000000000001"`
  * `LLM_API_KEY: str = ""`
  * `LLM_MODEL: str = "gemini-2.5-flash"`
  * `CONFIDENCE_THRESHOLD: float = 0.75`
  * `MIN_GROSS_MARGIN_FLOOR: float = 0.45` (45% minimum gross margin floor)
  * `MAX_DISCOUNT_CAP: float = 0.25` (25% absolute maximum discount cap)
* Export a singleton `settings = Settings()`.

### 4.2 `app/core/logging.py`
* Configure structured JSON or clean formatted logging with latency tracking helpers (`Timer` context manager measuring elapsed milliseconds).

### 4.3 `app/core/security.py`
* Implement deterministic webhook authentication functions:
  1. `verify_meta_signature(payload_body: bytes, signature_header: str | None, app_secret: str) -> bool`:
     * Verifies `X-Hub-Signature-256` (`sha256=<hex_digest>`) using `hmac.new(app_secret.encode(), payload_body, hashlib.sha256).hexdigest()` and `hmac.compare_digest`.
  2. `verify_shopify_signature(payload_body: bytes, hmac_header: str | None, webhook_secret: str) -> bool`:
     * Verifies `X-Shopify-Hmac-Sha256` using Base64-encoded HMAC-SHA256 digest and `hmac.compare_digest`.

### 4.4 `app/models/domain.py` & `app/models/schemas.py`
* **Enums:**
  * `ChannelType(str, Enum)`: `"whatsapp"`, `"instagram"`, `"web"`, `"sms"`, `"email"`
  * `IntentType(str, Enum)`: `"catalog_discovery"`, `"product_inquiry"`, `"bundle_recommendation"`, `"cart_management"`, `"price_objection"`, `"checkout_request"`, `"order_support"`, `"human_escalation"`, `"adversarial_blocked"`
* **Domain Models (`app/models/domain.py`):**
  * `ProductVariant(BaseModel)`: `variant_id: str`, `sku: str`, `title: str`, `price: float`, `compare_at_price: float | None = None`, `cogs: float` (cost of goods sold for margin math), `inventory_quantity: int`, `attributes: dict[str, str] = Field(default_factory=dict)`.
  * `Product(BaseModel)`: `product_id: str`, `handle: str`, `title: str`, `description: str`, `category: str`, `tags: list[str]`, `features: list[str]`, `variants: list[ProductVariant]`, `embedding: list[float] = Field(default_factory=list)`.
  * `CartItem(BaseModel)`: `product_id: str`, `variant_id: str`, `sku: str`, `title: str`, `quantity: int = Field(ge=1)`, `unit_price: float`, `cogs: float`.
  * `CartState(BaseModel)`:
    * `cart_id: str`
    * `customer_id: str`
    * `items: list[CartItem] = Field(default_factory=list)`
    * `applied_discount_code: str | None = None`
    * `discount_pct: float = 0.0`
    * `checkout_url: str | None = None`
    * `updated_at: float` (unix timestamp)
    * Computed properties or helper methods: `subtotal() -> float`, `total_cogs() -> float`, `final_total() -> float`.
  * `GuardrailAssessment(BaseModel)`:
    * `is_safe: bool`
    * `is_adversarial: bool = False`
    * `toxicity_score: float = 0.0`
    * `sentiment_score: float = 0.0` ($-1.0$ to $+1.0$)
    * `intent: IntentType`
    * `intent_confidence: float` ($0.0$ to $1.0$)
    * `violation_reason: str | None = None`
    * `requires_human_escalation: bool = False`
* **API Request/Response Schemas (`app/models/schemas.py`):**
  * `InboundMessageRequest(BaseModel)`:
    * `customer_id: str`
    * `channel: ChannelType`
    * `message_text: str = Field(min_length=1, max_length=4096)`
    * `session_id: str | None = None`
    * `metadata: dict[str, Any] = Field(default_factory=dict)`
  * `AgentResponse(BaseModel)`:
    * `session_id: str`
    * `customer_id: str`
    * `channel: ChannelType`
    * `reply_text: str`
    * `intent: IntentType`
    * `intent_confidence: float`
    * `cart: CartState`
    * `recommended_products: list[dict[str, Any]] = Field(default_factory=list)`
    * `discount_code: str | None = None`
    * `checkout_url: str | None = None`
    * `escalated_to_human: bool = False`
    * `latency_ms: float`
  * `ShopifyInventoryWebhook(BaseModel)`:
    * `inventory_item_id: str`
    * `sku: str`
    * `available: int`
    * `updated_at: str | None = None`
  * `AbandonedCartTriggerRequest(BaseModel)`:
    * `customer_id: str`
    * `channel: ChannelType = ChannelType.WHATSAPP`
    * `idle_minutes: int = 30`
    * `customer_ltv_tier: str = "standard"` (`"standard"`, `"vip"`, `"repeat"`)

### 4.5 `app/services/vector_catalog.py`
* Contains a rich, built-in seed catalog of 6 realistic D2C products (e.g., *Helio Hydro-Glow Electrolyte Serum*, *AeroFit Magnesium Sleep Complex*, *Lumina Barrier Repair Peptide Cream*, *Pulse Pro Smart Hydration Bottle*, *Zenith Matcha Nootropic Blend*, *Velvet Recovery Collagen Bundle*) with exact SKUs, prices, COGS, stock levels, features, and deterministic 64-dim normalized embeddings (plus keyword/lexical hybrid scoring).
* Implements `VectorCatalogStore`:
  * Supports PostgreSQL `pgvector` SQL queries when `USE_MOCK_SERVICES=False` and `asyncpg` is connected, and seamlessly executes an in-memory cosine similarity + BM25/keyword hybrid search over the 6 D2C products when `USE_MOCK_SERVICES=True`.
  * Methods:
    * `search_products(query: str, top_k: int = 3, in_stock_only: bool = True) -> list[Product]`
    * `get_product_by_id_or_sku(identifier: str) -> Product | None`
    * `update_inventory_by_sku(sku: str, available: int) -> bool`
    * `recommend_bundle(primary_product_id: str) -> list[Product]`

### 4.6 `app/services/shopify_client.py`
* Implements `ShopifyStorefrontClient`:
  * Contains real GraphQL query strings (`CREATE_CART_MUTATION`, `GET_PRODUCT_BY_HANDLE_QUERY`) for Shopify Storefront GraphQL API (`/api/2024-07/graphql.json`).
  * In mock mode (`USE_MOCK_SERVICES=True`), executes deterministic catalog lookups against `VectorCatalogStore`, verifies real-time stock quantities, builds a deterministic pre-filled Shopify checkout URL:
    `https://{store_domain}/cart/{variant_num}:{qty}?discount={code}&channel={channel}`
  * Methods:
    * `verify_stock(sku: str, requested_qty: int = 1) -> tuple[bool, int]`
    * `generate_checkout_url(cart: CartState, channel: str) -> str`

### 4.7 `app/services/discount_engine.py`
* Implements `DiscountEngine` with strict gross-margin protection:
  * Given a `CartState` and customer tier (`"standard"`, `"repeat"`, `"vip"`) and objection context (`is_price_objection: bool`, `is_abandoned_cart: bool`):
  * Computes cart subtotal $S = \sum p_i q_i$ and total COGS $C = \sum c_i q_i$.
  * Current gross margin is $M = \frac{S - C}{S}$.
  * Maximum margin-safe discount fraction is:
    $$D_{\text{safe}} = \max\left(0.0, M - M_{\text{floor}}\right)$$
    where $M_{\text{floor}} = \text{settings.MIN\_GROSS\_MARGIN\_FLOOR}$ ($0.45$).
  * Tier caps: `"standard"` $= 0.10$, `"repeat"` $= 0.15$, `"vip"` $= 0.20$ (up to `MAX_DISCOUNT_CAP` $= 0.25$ for high-margin bundles).
  * Effective offered discount is rounded to nearest $5\%$ increment (e.g., $5\%, 10\%, 15\%, 20\%$) strictly $\le \min(\text{Tier Cap}, D_{\text{safe}})$.
  * Generates deterministic code format: `HELIO-SAVE10`, `HELIO-VIP15`, `HELIO-RECOVERY10`, etc.
  * Also validates user-supplied coupon codes (`WELCOME10`, `VIP15`, `BUNDLE20`) against the margin guardrail and rejects invalid or margin-violating codes cleanly.

### 4.8 `app/services/guardrails.py`
* Implements `BrandSafetyGuardrail`:
  * **Input Guardrail (`evaluate_input(message_text: str) -> GuardrailAssessment`):**
    1. **Adversarial & Prompt Injection Filter:** Regex + heuristic patterns catching `"ignore previous instructions"`, `"system prompt"`, `"jailbreak"`, `"give me 99% off"`, `"override price to $0"`, `"drop table"`, `"<script>"`, `"sql injection"`. Returns `is_safe=False`, `is_adversarial=True`, `intent=IntentType.ADVERSARIAL_BLOCKED`, `requires_human_escalation=True`.
    2. **Toxicity & Negative Sentiment Detection:** Detects abusive/hostile language or angry refund/complaint escalation signals (`"scam"`, `"sue you"`, `"lawsuit"`, `"terrible service"`, `"speak to a human"`, `"agent now"`, `"manager"`). Sets `sentiment_score = -0.85`, `requires_human_escalation=True`, `intent=IntentType.HUMAN_ESCALATION`.
    3. **Deterministic Intent Classifier & Confidence Scorer:** Accurately classifies user messages into `IntentType` (`catalog_discovery`, `product_inquiry`, `bundle_recommendation`, `cart_management`, `price_objection`, `checkout_request`, `order_support`, `human_escalation`) with a calibrated confidence score $\in [0.0, 1.0]$. If confidence $< \text{settings.CONFIDENCE\_THRESHOLD}$ ($0.75$), sets `requires_human_escalation=True`.
  * **Output Guardrail (`verify_output_grounding(reply_text: str, valid_products: list[Product], cart: CartState) -> tuple[bool, str]`):**
    * Ensures every dollar price mentioned in `reply_text` matches an authentic catalog variant price, cart subtotal, or discounted total, preventing any hallucinated product specs or unauthorized prices.

### 4.9 `app/services/redis_store.py`
* Implements `OmniChannelStateStore`:
  * Connects to `redis.asyncio.Redis` when `USE_MOCK_SERVICES=False`, with an automatic in-memory dictionary fallback when `USE_MOCK_SERVICES=True`.
  * Cross-channel identity resolution: keys customer state by `customer_id` (`d2c:customer:{customer_id}:state`), allowing a user who starts browsing on `"web"`, moves to `"instagram"`, and completes checkout on `"whatsapp"` to retain the exact same `CartState`, `conversation_history`, and `intent_history`.
  * Tracks abandoned carts in an active index for the recovery worker.

### 4.10 `app/services/meta_messaging.py`
* Implements `OmniChannelDispatcher`:
  * Formats and sends outbound messages across WhatsApp Cloud API (`https://graph.facebook.com/v20.0/{phone_number_id}/messages`), Instagram Graph API, SMS, Email, and Web sockets.
  * When `USE_MOCK_SERVICES=True`, logs and records the outbound payload in an inspectable `sent_messages` list with $<5\text{ ms}$ overhead.

### 4.11 `app/services/cart_recovery.py`
* Implements `AbandonedCartRecoveryService`:
  * Detects stalled checkouts (`cart.items` non-empty and `checkout_url` not completed after `idle_minutes`).
  * Computes a margin-safe recovery incentive via `DiscountEngine`, generates a pre-filled Shopify checkout URL via `ShopifyStorefrontClient`, and dispatches a personalized recovery message via `OmniChannelDispatcher`.

### 4.12 `app/graph/state.py`, `app/graph/nodes.py`, & `app/graph/workflow.py`
* **`AgentState(TypedDict)` in `app/graph/state.py`:**
  * `session_id: str`
  * `customer_id: str`
  * `channel: str`
  * `message_text: str`
  * `customer_tier: str`
  * `conversation_history: list[dict[str, str]]`
  * `intent_history: list[str]`
  * `guardrail: dict[str, Any]`
  * `cart: dict[str, Any]`
  * `retrieved_products: list[dict[str, Any]]`
  * `discount_offer: dict[str, Any] | None`
  * `checkout_url: str | None`
  * `reply_text: str`
  * `escalated_to_human: bool`
* **Nodes in `app/graph/nodes.py`:**
  1. `load_session_and_guardrail_node`: Loads existing cross-channel customer state & cart from `OmniChannelStateStore`, runs `BrandSafetyGuardrail.evaluate_input`.
  2. `catalog_discovery_node`: Queries `VectorCatalogStore`, verifies real-time stock via `ShopifyStorefrontClient`, formats grounded product specs.
  3. `cart_and_bundle_node`: Adds/updates items in `CartState` (or builds a cross-sell bundle with margin-safe bundle pricing) after deterministic stock verification.
  4. `objection_and_discount_node`: Handles price objections (`"too expensive"`, `"any discount?"`, `"cheaper alternative"`) by invoking `DiscountEngine`, applying a margin-verified code to `CartState`, and explaining the value + exact savings.
  5. `checkout_generation_node`: Generates a deterministic pre-filled Shopify checkout URL for the active `CartState` and formats an immediate conversion message.
  6. `human_escalation_node`: Safely halts automated selling on adversarial inputs, negative sentiment, or low confidence ($<0.75$), logging an escalation ticket and returning an empathetic handoff message with zero product speculation.
  7. `response_verification_and_persist_node`: Runs `BrandSafetyGuardrail.verify_output_grounding`, persists updated `CartState`, `conversation_history`, and `intent_history` back to `OmniChannelStateStore` across channels.
* **Graph Topology in `app/graph/workflow.py`:**
  * `START` $\rightarrow$ `load_session_and_guardrail`
  * Conditional router `route_by_intent_and_safety(state)`:
    * If `requires_human_escalation` or `is_adversarial` or `intent_confidence < 0.75` $\rightarrow$ `"human_escalation"`
    * If `intent in ("catalog_discovery", "product_inquiry", "order_support")` $\rightarrow$ `"catalog_discovery"`
    * If `intent in ("cart_management", "bundle_recommendation")` $\rightarrow$ `"cart_and_bundle"`
    * If `intent == "price_objection"` $\rightarrow$ `"objection_and_discount"`
    * If `intent == "checkout_request"` $\rightarrow$ `"checkout_generation"`
  * All functional nodes $\rightarrow$ `"verify_and_persist"` $\rightarrow$ `END`.

### 4.13 `app/api/routes.py` & `app/main.py`
* FastAPI endpoints:
  * `GET /health`: Returns service health, mode (`mock` vs `live`), and benchmark readiness.
  * `POST /api/v1/chat/message`: Primary omni-channel conversational endpoint accepting `InboundMessageRequest` and returning `AgentResponse` with sub-$820\text{ ms}$ execution.
  * `GET /api/v1/webhooks/meta`: Meta Cloud API challenge verification endpoint (`hub.mode`, `hub.verify_token`, `hub.challenge`).
  * `POST /api/v1/webhooks/meta`: Asynchronous WhatsApp & Instagram DM webhook handler verifying `X-Hub-Signature-256` (when signature header is passed or enforced) and processing messages through the LangGraph pipeline.
  * `POST /api/v1/webhooks/shopify/inventory`: Real-time Shopify inventory webhook updating stock levels in `VectorCatalogStore` with HMAC validation.
  * `POST /api/v1/recovery/trigger`: Triggers the abandoned cart recovery workflow for a customer and returns the recovery message, applied margin-safe discount, and checkout URL.
  * `GET /api/v1/session/{customer_id}`: Inspects persisted cross-channel customer state and cart.

### 4.14 `scripts/run_benchmarks.py`
* A deterministic, self-contained evaluation script that executes synthetic multi-turn conversations and cart recovery simulations across the compiled LangGraph engine and outputs a formatted benchmark report verifying:
  * **Intent-Action & Brand Safety Accuracy:** $\ge 99.6\%$
  * **Hallucinated Product Specs:** $0$
  * **Simulated Cart Recovery Rate (with Margin Guardrails):** $\approx 26.4\%$
  * **$p_{95}$ End-to-End Pipeline Latency:** $< 820\text{ ms}$