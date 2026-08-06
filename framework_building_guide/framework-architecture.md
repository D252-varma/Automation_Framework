# Framework Architecture

This is the canonical architecture reference for the Intelligent Automation Platform QA
Framework. It describes the system as it actually exists today, not as originally planned —
for the original planning/prompt documents this framework was bootstrapped from, see
`To-build-solution.md` and `solutions.md` in the repository root, which remain as historical
changelogs.

## Objective

An AI-agent-driven QA framework that, given a target website and a feature description,
autonomously explores the site, generates page objects and test scripts grounded in real
(or explicitly-labeled synthetic) discovery data, executes them, and classifies failures into
defects — while remaining generic enough to point at any website via a pluggable site-adapter
layer, with no per-website logic baked into core code.

## Technology Stack

| Concern | Technology |
|---|---|
| Language | Python 3.10+ |
| Test runner | Pytest |
| UI automation (test execution) | Playwright Python SDK |
| UI automation (AI exploration/discovery) | Playwright MCP (`npx @playwright/mcp`) — see **Playwright MCP** below |
| API automation | Playwright `APIRequestContext` (not the `requests` library — kept to one HTTP stack) |
| Performance testing | Locust |
| Reporting | Allure |
| Logging | Python `logging` module |
| Data storage | JSON, YAML, Excel |
| AI reasoning | Gemini, via each agent's `BaseAgent`/queue manager |

## Entry Point: `orchestrator.py`

Everything runs through `orchestrator.py`, which has two independent lifecycles:

- **`prepare`** — the AI asset-generation pipeline. Given `--suite ui|api|all --feature <name>`,
  it runs an ordered sequence of stages (see below) that explore the target site, generate
  requirements/context/test-knowledge documents, discover elements, and emit page objects,
  test cases, and executable test scripts.
- **`execute`** — the deterministic test-execution lifecycle. Given `--suite ui|api|smoke`, it
  validates prerequisites, runs the already-generated Pytest suite as a subprocess, and
  post-processes results into defects and reports.

Stages resume from the last completed step (`core/state_manager.py`, `.state/*.json`), support
`--reset-state` for a clean rebuild, and gate on Human-in-the-Loop (HITL) approval per stage
where configured (`_stage_requires_hitl`).

## Directory Structure

```
qa-framework/
├── orchestrator.py          # Main entry point — prepare & execute lifecycles
├── conftest.py               # Pytest fixtures: browser/context lifecycle, defect hook, replay capture
├── agents/                   # AI agents (LLM-driven generation stages)
├── core/                     # Framework infrastructure (no business/site logic)
├── utilities/                 # Element discovery, data loading, code generation helpers
├── pages/                    # Page Object classes (generated + hand-authored)
├── element_repository/       # Per-feature locator JSON (SEDE output)
├── config/
│   ├── qa.yaml / uat.yaml / prod.yaml     # Per-environment config
│   ├── sites/<site_id>.yaml               # Per-website adapters (see Site Adapters below)
│   ├── behavior_profiles.yaml             # Human Behaviour Engine timing profiles
│   └── recovery_profiles.yaml             # Generic (site-agnostic) self-healing recovery steps
├── constitutions/            # Governance rules AI agents must follow (see constitutions-guide.md)
├── tests/ui/ , tests/api/ , tests/performance/   # Generated + hand-authored test suites
├── test_data/                 # DDT data files (JSON/CSV/Excel)
├── test_knowledge_context/    # Existing manual test knowledge fed into Stage 7
├── .auth/                     # Saved storage_state per site (gitignored)
├── .browser_profiles/         # Captured full browser profiles per site (gitignored)
├── artifacts/                 # Generated docs, screenshots, videos, traces, defects
├── execution/                 # Per-test replay bundles (trace/action log/verification log)
├── logs/                      # execution.log, preparation logs
└── reports/                   # Allure results
```

## The `prepare` Pipeline — UI (`_prepare_ui_flow`)

Fifteen stages, each executed via `_execute_stage_with_recovery` (resume/checksum/HITL/retry
wrapper). "Input" below is how the stage actually receives data in the current implementation —
almost entirely **ad-hoc Python closure variables threaded stage-to-stage**, plus some disk
round-trips; see **Known Limitations** for why this matters.

| # | Stage | Does the work | Input | Output | On failure / degraded data |
|---|---|---|---|---|---|
| 1 | Configuration Validation | inline | `config/qa.yaml` | — | Hard fail, no fallback |
| 2 | Environment Validation | `core/accessibility_checker.py`, `core/environment_fallback_manager.py` | `base_url` | `artifacts/ui/environment/accessibility_report.*`, browser profile path | Sandbox-blocked → persistent-browser manual-capture fallback (see **Browser Profiles** below) |
| 3 | Requirements Loading | inline | `requirements_analysis.md` | — | Hard fail if missing/empty |
| 4 | Requirement Analysis Agent | `agents/requirement_agent.py` | requirements doc | `requirement_analysis_{feature}.md`, `req_analysis` dict | Non-dict output replaced with a minimal `{feature, page_path}` stub — recorded as a **critical** degradation (see **Known Limitations**) |
| 5 | Website Exploration Agent | `agents/website_exploration_agent.py` | `target_url` | `exploration_{feature}.json/.md`, sitemap | Has `_fallback_exploration()`; orchestrator also gates on `pages_crawled==0 or interactive_elements==0` — a crawl that "succeeds" with near-empty real data (e.g. the site kept reloading) still bypasses both, but if a human then explicitly Skips the resulting stage failure, that's now recorded as a critical degradation (any stage's Skip choice is) |
| 6 | Website Context Generation | `agents/website_context_agent.py` | Stage 4 + Stage 5 output (vars) | `Web_context_files/website_context.md` | No re-validation of Stage 5's content quality — writes whatever it's given |
| 7 | Existing Test Knowledge Analysis | `agents/legacy_test_knowledge_agent.py` | `test_knowledge_context/` file picker + requirements doc | `coverage_gap_report.md`, `test_knowledge` dict | Benign no-op if nothing selected; internal fallback if LLM unavailable, unvalidated |
| 8 | Business Flow Knowledge Generation | `agents/business_flow_agent.py` | Stages 4/6/5/7 output (vars) | `business_flow_{feature}.md` | `_fallback_markdown()` on LLM failure; no content-quality gate |
| 9 | Element Discovery (SEDE) | `utilities/auto_element_capturer.py` | `page_path`, `base_url` | `element_repository/{feature}.json` (disk), discovery-mode meta | Labels output `live_discovery` / `cached_discovery` / `imported_discovery` / `ai_reconstruction`; a non-live mode is recorded as a degradation (`ai_reconstruction` = critical, others = warning) |
| 10 | Element Repository Generation | inline | re-reads Stage 9's JSON **from disk** | `discovered_elements` dict, versioned artifact copy | No parse/content validation — forwards whatever Stage 9 wrote, degraded or not |
| 11 | Page Object Generation | inline (string templating, no LLM) | `discovered_elements` | `pages/{feature}_generated.py` (+ `_custom.py`/`_page.py`, **only if they don't already exist**) | Purely mechanical; generates methods for placeholder keys same as real ones |
| 12 | POM Validation | inline (`py_compile`) | generated page object file | — | Syntax-only gate; a semantically-wrong but syntactically-valid file passes |
| 13 | Test Strategy & Case Generation | `agents/testcase_agent.py` | merged `req_analysis`+`website_context`+`business_flow` (ad hoc dict) | `test_cases_{feature}.md`, `test_strategy.md`, `test_data_{feature}.json` | Internal count-based fallback; not re-validated by orchestrator |
| 14 | Automation Script Generation | `agents/automation_agent.py` | Stage 13 output + context vars | `test_{feature}.py` (artifact + `tests/ui/`) | Numerous internal locator-fallback heuristics, several with bare `except: pass` — **never reach the warnings list** |
| 15 | Script Review & Quality Audit | `agents/review_agent.py`, `core/generation_validator.py` | generated script (disk or var) | `review_{feature}.json`, `generation_validation_{feature}.json` | Produces a real 0-100 quality score and a valid/invalid flag. Neither blocks *this* stage by design (see inline code comments — the review heuristics false-positive on this project's own deterministic fallback patterns), but `GenerationValidator` failures (real, mechanical — a referenced element/method that doesn't exist) are now recorded as a critical degradation that blocks `execute`; `ReviewAgent`'s `NEEDS_REVISION` stays a non-blocking warning |

## The `prepare` Pipeline — API (`_prepare_api_flow`)

Fourteen stages, structurally parallel to the UI flow but thinner: no agent receives
`pipeline_context`; each stage passes a single markdown/dict variable forward through closures;
none of the UI flow's fallback/validation patterns (no `_fallback_exploration()`-equivalent, no
count-based gates) exist here. "API Integration Validation" is `py_compile`-only, same limit as
POM Validation. "API Preparation Summary" is currently a static-string stub.

`Configuration Validation → Environment Validation → Requirements Loading → API Requirement
Analysis → Endpoint Discovery → Request/Response Analysis → Authentication Analysis → Payloads &
Schemas Generation → API Documentation Generation → API Test Case Generation → API Automation
Script Generation → API Script Review & Quality Audit → API Integration Validation → API
Preparation Summary`

## The `execute` Pipeline (`run_execution`)

| Stage | What actually happens |
|---|---|
| Load Config / Environment Validation / Dependency Check | Real checks; any failure `sys.exit(1)`s — the only hard-abort points in `execute` |
| Test Selection / Session Restore / Flow Validation / Action Logging / Screenshot Engine / Assertion / Self Healing / Business Constraints | **Stub lambdas that print `"Success"` and return.** The real self-healing (`core/recovery_engine.py`) and business-constraint logic (`core/eil.py`) run *inside* the pytest subprocess below, not in these labeled stages — the names are placeholders for stages that don't independently validate anything |
| Execute | Runs the Pytest suite as a subprocess; failures trigger `HealerAgent` diagnosis (informational, non-gating) |
| Defect Detection / Classification / Manager | The *real* work happens inside the pytest run, via `conftest.py`'s failure hook → `core/defect_manager.py::process_failure` (wrapped in one broad try/except — a defect-pipeline bug silently drops the defect). These orchestrator-level stages just count already-written files afterward |
| Evidence Packaging / Reporting | Non-fatal; skip silently if there's nothing to package |

## Core Layer (`core/`)

No site-specific or business logic belongs here — everything is generic and driven by config or
the active site adapter.

**Configuration & state**: `config_manager.py` (dot-notation config + site-adapter merge +
credential resolution), `state_manager.py` (stage resume/checksums), `pipeline_context.py`
(cross-stage context object — see **Known Limitations**), `agent_registry.py`.

**Browser & session**: `browser_manager.py` (Playwright SDK launch/context, used by deterministic
execution only), `browser_profile_manager.py` (per-site captured profile directories),
`environment_fallback_manager.py` (Stage 2's manual-capture fallback), `session_manager.py`
(legacy `storage_state` cookie reuse), `auth_strategy_engine.py`, `mcp_browser_client.py`
(Playwright MCP client — AI-driven exploration/discovery only, see below),
`human_behavior_engine.py` (realistic mouse/typing/pacing).

**Resilience & healing**: `eil.py` (Execution Intelligence Layer — bot-challenge/maintenance-page
detection, navigation validation), `recovery_engine.py` (config-driven self-healing recovery
steps from `config/recovery_profiles.yaml`), `accessibility_checker.py` (pre-flight
DNS/TLS/HTTP/WAF check), `flow_validator.py`, `generation_validator.py`.

**Artifacts & quality**: `artifact_versioning.py`, `artifact_consistency.py`,
`obsolete_artifact_cleaner.py`, `locator_tracker.py`, `flaky_test_detector.py`,
`impact_analyzer.py`, `dependency_graph.py`, `execution_memory.py`.

**Reporting & defects**: `defect_classifier.py` (live-page, teardown-time classification),
`defect_manager.py` (static-metadata classification + evidence packaging, via pytest hook),
`report_manager.py`, `screenshot_manager.py`, `screenshot_strategy_engine.py`,
`network_intelligence.py`, `health_dashboard.py`, `logger_manager.py`, `retry_manager.py`.

**Site onboarding**: `site_adapter_generator.py` (auto-generates a `config/sites/<id>.yaml`
skeleton for a new site the first time it's targeted).

## Agents Layer (`agents/`)

All extend `agents/base_agent.py`'s `BaseAgent`, which loads named constitution files
(`constitutions=[...]`) and calls Gemini through a queue manager. See `constitutions-guide.md`
for the full governance system and — importantly — a known gap in which agents currently load
none.

| Agent | Constitutions loaded |
|---|---|
| `requirement_agent.py` | testing, ai-agent |
| `website_exploration_agent.py` | testing, ai-agent |
| `website_context_agent.py` | **none** |
| `legacy_test_knowledge_agent.py` | testing, ai-agent |
| `business_flow_agent.py` | testing, ai-agent |
| `testcase_agent.py` | testing, security, ai-agent, testcase_generation |
| `automation_agent.py` | automation, reporting, ai-agent, test_script_generation |
| `review_agent.py` | review, security, ai-agent |
| `healer_agent.py` | testing, automation, review, ai-agent |
| `api_requirement_agent.py`, `api_endpoint_discovery_agent.py`, `api_request_response_analysis_agent.py`, `api_authentication_analysis_agent.py`, `api_payload_generator_agent.py`, `api_documentation_agent.py`, `api_testcase_agent.py`, `api_automation_agent.py` | **none, all eight** |

## Utilities Layer (`utilities/`)

`auto_element_capturer.py` — the Smart Element Discovery Engine (SEDE), see
`element-capturing-design.md`. `element_repository_builder.py`, `xpath_generator.py`,
`data_loader.py` (JSON/YAML/Excel), `constitution_validator.py`, `api_discovery_helper.py`,
`offline_api_generator.py` (API test/payload code generation).

## Site Adapters (`config/sites/<site_id>.yaml`)

The mechanism that keeps the framework generic. Selected via `site: <site_id>` in the active env
YAML; `ConfigManager._apply_site_adapter()` merges the adapter's values into loaded config for
any key the env YAML doesn't already override. An adapter defines `base_urls` per environment,
`display_name`, `domain`, `modules`, `default_feature`/`default_page_path`,
`credentials.primary_email_key`/`primary_password_key` (indirection so core code never hardcodes
a specific site's credential key name — resolve via `ConfigManager.get_site_credential()`),
`known_error_patterns`, and `bot_challenge_indicators`. **Adding a new website should only ever
require a new file here — never a change to `orchestrator.py`, an agent, or `core/`.** Currently
configured: `makemytrip.yaml`, `demo_store.yaml`.

## Browser Profiles & Session Reuse (Stage 2)

When the sandbox can't reach the target site directly (`AccessibilityChecker` fails twice),
`EnvironmentFallbackManager` launches a real, visible, persistent browser and asks a human to
explore the site naturally (solving any CAPTCHA themselves — the framework never attempts to).
The full profile (cookies, localStorage, IndexedDB, disk cache) is captured to
`.browser_profiles/<site>/` via Playwright's `launch_persistent_context`. On the **next** run,
`BrowserProfileManager.has_profile()` finds it and it's reused directly — deliberately with **no
automated "is it still valid" pre-check**: an automated re-visit is itself a bot signal
regardless of which real cookies it replays, so probing for validity was found to trip the same
anti-bot challenge it was meant to detect, discarding a good profile as a false negative. A
profile is trusted until something using it for real actually fails; force a re-capture with
`BrowserProfileManager.invalidate(site_name)` or by deleting `.browser_profiles/<site>/`.

## Playwright MCP — AI-Driven Browsing vs. Deterministic Execution

**Project convention**: anything that requires AI reasoning, exploration, or discovery drives
the browser through **Playwright MCP** (`core/mcp_browser_client.py`, spawning
`npx @playwright/mcp`); anything that performs deterministic execution of already-generated test
scripts stays on the **Playwright Python SDK** (`core/browser_manager.py`, `conftest.py`'s
fixtures).

- **MCP-driven**: `agents/website_exploration_agent.py` (Stage 5), `utilities/auto_element_capturer.py`
  (Stage 9/SEDE — uses `browser_run_code_unsafe` for its multi-frame crawl, since MCP's
  `browser_evaluate` only reaches the page/element scope, not arbitrary frames).
- **Playwright-SDK-driven**: Pytest execution (`conftest.py`), Stage 2's manual persistent-browser
  fallback (a human is driving — no AI reasoning loop needed there).

`PlaywrightMCPClient` resolves session reuse generically from a site name (captured profile →
saved `storage_state` → fresh isolated session — same priority order as Stage 2), pins the MCP
package to a specific version (avoids a registry version-check on every launch), resolves `npx`
via `shutil.which()` up front, and wraps the handshake in a bounded timeout with captured stderr
— without the timeout, a stuck first-run `npx` install prompt (reading from a pipe, not a TTY)
hangs the calling stage forever with zero diagnostic output.

## Human Behaviour Engine

`core/human_behavior_engine.py` replaces instant Playwright `click()`/`fill()` calls
(`pages/base_page.py`) with curved mouse movement, pre-click hesitation, per-character typing
with occasional corrections, and post-navigation reading pauses. Driven by a named profile
(`fast`/`average`/`slow`/`power_user`, `config/behavior_profiles.yaml`), selected via
`human_behavior.profile`. `human_behavior.enabled: false` reverts to instant behavior. Nothing
here is hardcoded to a specific website.

## Anti-Bot Resilience

`eil.py`'s `validate_navigation()` detects bot-challenge/maintenance pages (a built-in list plus
any site-specific `bot_challenge_indicators`) and raises `BusinessConstraintException` — a known,
non-code-defect condition — instead of a confusing timeout or a silent false pass.
`accessibility_checker.py` runs a cheap, browser-less DNS→TLS→HTTP→WAF-signature check before
Stage 5 begins, classifying an unreachable site as a framework/application/environment issue up
front.

**Known hard limit, not a bug to chase further**: sites behind enterprise bot-management
(Akamai/PerimeterX/DataDome-class — MakeMyTrip during this framework's own development
repeatedly returned `403`/`ERR_HTTP2_PROTOCOL_ERROR` from certain networks even via plain `curl`)
fingerprint the CDP automation layer itself, not just cookies or `navigator.webdriver`. No amount
of profile reuse, stealth scripting, or MCP vs. raw-Playwright choice reliably defeats that with
either tool — reusing a captured profile removes one failure mode, not all of them.

## Screenshot Lifecycle Management

Every screenshot is tracked in `context.screenshot_log` for a test's duration. A passing test's
transient before/after screenshots are deleted at teardown (Allure already has its own copy from
capture time); a failing test keeps all of them plus a dedicated failure screenshot captured the
moment locator healing is exhausted.

## Automatic Verification & AI Failure Analysis

`conftest.py`'s `page` fixture listens for console messages, uncaught JS errors, and every
network response, writing `verification_logs.json` per test and feeding defect evidence on
failure. Two independent classifiers cover Business Gate / Flow Deviation / Locator Issue /
Timing Issue / Network / Environment / Infrastructure / Configuration / Authentication Issue /
Unexpected Behaviour / Application Bug: `defect_classifier.py` (teardown-time, live page access)
and `defect_manager.py`'s `FailureClassificationEngine` (via the pytest report hook, static
metadata) — intentionally two independent passes over different available signals, not one
shared implementation.

## Network Intelligence

`network_intelligence.py` captures headers (secrets masked before touching disk), payloads, and
response samples for every request, and at session end groups all observed traffic into
`artifacts/network_intelligence/observed_api_documentation.md`/`.json` — distinct from
`agents/api_documentation_agent.py`, which documents from static pre-execution spec analysis, not
live traffic.

---

## Known Limitations (read before assuming a stage's success means its data is good)

These are documented gaps — treat them as the current honest state of the system, not
aspirational TODOs.

1. **Fixed — degradation tracking now gates the pipeline.** `pipeline_context` was previously
   write-only (every stage recorded its output, nothing read it back). It's now load-bearing for
   exactly this purpose: `PipelineContext.record_degradation(stage, reason, severity)` is called
   whenever a stage falls back to synthetic/stub data or a human explicitly skips a failed stage
   (Stage 4's requirement-analysis stub substitution, Stage 5/any-stage's Skip path, Stage 9's
   non-`live_discovery` SEDE mode, Stage 15's `GenerationValidator`/`ReviewAgent` findings — each
   tagged `"critical"` or `"warning"` depending on how risky that specific fallback is). At the
   end of the UI `prepare` run, `pipeline_context.save_degradation_report()` persists everything
   to `artifacts/ui/degradation_report_{feature}.json` (`prepare` and `execute` are separate
   process invocations, so this has to hit disk to survive between them) and prints a clear
   summary if anything critical was found. `execute`'s Dependency Check stage
   (`_validate_pre_execution_dependencies`) reads every degradation report present and **refuses
   to run** if any critical finding exists, unless you explicitly pass `--ignore-degradation`.
   `pipeline_context` is still not used for general-purpose cross-stage data passing beyond
   this — that part of the original gap stands — but it is no longer decorative.
2. **The `execute` pipeline has several no-op stub stages** ("Self Healing," "Business
   Constraints," "Session Restore," etc.) that print success and do nothing — the real logic for
   those concerns runs inside the pytest subprocess, not in these labeled orchestrator stages.
3. **API agents (all 8) and `website_context_agent.py` load zero constitutions** — the governance
   system exists and is enforced on the UI-generation side, but not there.
4. Two known, small, standing bugs (see `troubleshooting-guide.md`): `conftest.py` defines
   `pytest_sessionfinish` twice (only the second runs), and `defect_manager.py`'s trace lookup
   checks the wrong path (`artifacts/traces/<test>.zip` instead of
   `execution/run_<test>_<timestamp>/playwright_trace.zip`).

## Where to Go Next

- **`constitutions-guide.md`** — the governance rules every agent is (or should be) bound by.
- **`configuration-guide.md`** — every config key, in one place.
- **`onboarding.md`** — environment setup and first run.
- **`element-capturing-design.md`** — SEDE's discovery algorithm in depth.
- **`api-implementation.md`** — the API testing pipeline in depth.
- **`troubleshooting-guide.md`** — known issues and how to diagnose the common failure modes.
- **`coding-standards.md`** — Python/POM style rules.
- **`automation-skills.md`** — the technology/skills surface this framework spans.
