# API Testing Implementation

The API layer is a first-class citizen alongside UI testing, following the same
`prepare`/`execute` orchestration pattern (`framework-architecture.md`), sharing the same
reporting, configuration, logging, retry, and audit systems.

---

## Pipeline Mode

```bash
python orchestrator.py prepare --suite api --feature <name>
python orchestrator.py execute --suite api
```

`--suite ui|api|all` (not `--type`) selects which prepare pipeline runs — `all` runs UI then API
sequentially and merges their summaries.

---

## API Prepare Pipeline (14 stages)

Structurally parallel to the UI pipeline (`framework-architecture.md` has the full comparison
table and known limitations — the API flow is thinner: no agent receives `pipeline_context`, and
it lacks the UI flow's fallback/validation patterns like count-based gates).

`Configuration Validation → Environment Validation → Requirements Loading → API Requirement
Analysis → Endpoint Discovery → Request/Response Analysis → Authentication Analysis → Payloads &
Schemas Generation → API Documentation Generation → API Test Case Generation → API Automation
Script Generation → API Script Review & Quality Audit → API Integration Validation → API
Preparation Summary`

### API Requirement Agent (`agents/api_requirement_agent.py`)

Unlike the UI Requirement Agent, analyzes endpoints, HTTP methods, authentication/authorization
mechanisms, request/response payloads, status codes, business rules, security constraints, and
request/response dependencies. Generates `api_requirements.md`.

### API Test Case Generator (`agents/api_testcase_agent.py`)

Generates API-only test cases (no UI cases mixed in) across: Positive, Negative, Boundary,
Authorization, Authentication, Business Rule, Security, Schema Validation, Contract Validation,
Rate Limiting, Replay Attack, Payload Tampering, Input Validation, Idempotency, Error Handling,
Response Time, Pagination, Filtering, Sorting, Concurrency, State Transition, Dependency
Validation, Token Expiration, Token Refresh. Generates `api_test_cases.md`.

### API Test Script Generator (`agents/api_automation_agent.py`)

Generates Playwright `APIRequestContext` scripts (never the `requests` library — one HTTP stack
throughout), organized by feature under `tests/api/<feature>/`. Payloads are never hardcoded —
built through `api/payload_builder.py`'s `PayloadBuilder`.

---

## Supporting `api/` Modules

| Module | Responsibility |
|---|---|
| `api_client.py` | Thin wrapper over Playwright's `APIRequestContext` — GET/POST/PUT/PATCH/DELETE. |
| `auth_manager.py` | `AuthManager` — stores access/refresh tokens, `get_auth_headers()`, `refresh_tokens()`. Removes duplicated login logic from individual test scripts. |
| `chaining_engine.py` | `ChainingEngine` — `set`/`get`/`resolve_payload()` for request chaining (e.g. login → extract token → use in next request → extract an ID → use in the one after that) without hardcoding IDs or tokens anywhere. |
| `payload_builder.py` | `PayloadBuilder` — constructs request payloads from schemas/config rather than literals in test files. |
| `validators.py` | `ApiValidator` — `validate_status_code`, `validate_response_time`, `validate_value_match`, `validate_json_schema`, and `validate_contract` (schema-based contract testing: detects missing fields, wrong types, unexpected fields against `api/schemas/*.json`). |
| `mock_server.py` | Local mock API backend for `api_mode: mock` (see below). |

## Schema & Contract Validation

Schemas live under `api/schemas/*.json`. `ApiValidator.validate_contract(response_body,
schema_name)` checks the actual response against the stored schema and fails on missing fields,
renamed fields, wrong types, or unexpected additional fields — catching a backend contract change
before it silently breaks downstream consumers.

## Mock vs. Real Execution

```yaml
api_mode: mock   # or real
```

- **`mock`**: requests route to the local `api/mock_server.py`, responses are predefined, no
  external dependency.
- **`real`**: requests target the configured `base_url` directly, with real authentication and
  business validation.

The same generated test scripts run unmodified in either mode — only `api_mode` changes.

**Current state**: the bundled mock server and schemas model a ticket-reservation/booking domain
(login, hold/reserve/book tickets, checkout, cancellation) — this was the original validation
target before the framework's site-adapter layer existed and MakeMyTrip became the primary UI
target. It's independent of UI site selection (`site:` in the env YAML) and works as-is for
exercising the API pipeline; building it out for a different backend means adding schemas/mock
handlers for that backend's actual endpoints, same as any other mock-server work.

## Request Chaining Example

```
Login → Extract Token → Fetch Events → Extract Event ID → Reserve → Extract Reservation ID
  → Payment → Extract Booking ID → Cancellation
```

Each arrow is a `ChainingEngine.set()`/`.get()` pair — no ID or token is ever hardcoded into a
test script.

## API Reporting & Logging

Every request/response is attached to Allure: URL, method, headers, payload, response, status
code, response time, curl equivalent, and validation results. Every request/response is logged
with timestamps and correlation IDs.

## API ↔ UI Hybrid Validation

Supports verifying one layer's effect through the other — e.g. reserve via API, then open the UI
and confirm the reservation appears (or the reverse: create through UI, verify through API). See
`tests/test_hybrid_validation.py` for the pattern.

## Human-in-the-Loop

Same per-stage approval gating as the UI pipeline: API requirements → approval → API test cases →
approval → API scripts → approval → execution. See `_stage_requires_hitl` in `orchestrator.py`.

## Known Gaps

- **All 8 API agents load zero constitutions** (`constitutions=[]`) — see
  `constitutions-guide.md`'s Known Gap section. The API pipeline runs under no governance rules
  today, unlike the UI pipeline.
- **No `pipeline_context` usage, no fallback/validation gates** analogous to the UI flow's Stage 5
  exploration-count check or Stage 9 discovery-mode labeling — see
  `framework-architecture.md`'s Known Limitations for the full comparison.
- **`api_context.md` (an API-equivalent of `Web_context_files/website_context.md`)** was proposed
  as a future enhancement — giving the API Requirement Agent and Test Generator the same level of
  structured context UI agents get (endpoint catalog, auth flow, business rules, dependencies,
  rate limits, error codes, recovery strategies) — but has not been built. Currently the API flow
  regenerates this understanding fresh each run rather than persisting it as a reusable artifact.
