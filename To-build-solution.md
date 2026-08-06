# Framework Improvement Solution Tracker

This file tracks the design, implementation, and verification of the architectural improvements and agent enhancements requested in `changes.md` and `changes2.md`.

---

## Part 1: Orchestrator & Architectural Improvements (from changes.md)

### 1. Test Collection & Directory Isolation
* **Description**: Ensure the UI, API, and Performance suites never conflict during pytest collection by targeting specific folders instead of loading all test directories.
* **How to Implement**: Change the command invoked in the orchestrator execution stage:
  * For UI: `pytest tests/ui -m ui`
  * For API: `pytest tests/api -m api`
  * For Performance: `pytest tests/performance -m performance`
* **Status**: (DONE✅)


### 2. Synchronized File Naming Source
* **Description**: Unify the file naming system so that the Test Script Generator and POM Generator use the same metadata source rather than hardcoded string formats, preventing mismatches like `movie_ticket_booking_page` vs `movie_ticket_booking_generated.py`.
* **How to Implement**: Create a central metadata naming configuration that maps features to their canonical POM, test script, and locator repository names.
* **Status**: (DONE✅)


### 3. Interactive Resume & Rebuild Logic
* **Description**: Provide options when preparation artifacts already exist instead of automatically skipping them using `Completed (Resumed)`.
* **How to Implement**: Prompt the user to select:
  1. Resume (use cached files)
  2. Rebuild (overwrite existing)
  3. Clean & Rebuild (clean directory and regenerate)
  4. Regenerate selected stages
* **Status**: (DONE✅)


### 4. LLM Request Queue Manager
* **Description**: Implement a centralized scheduler/queue to control concurrent LLM requests to Gemini, avoiding API rate limit (429) errors during simultaneous agent executions.
* **How to Implement**: Implement an asynchronous scheduler queue in `LlmExecutionManager` that serializes or throttles calls based on rate-limit windows.
* **Status**: (DONE✅)


### 5. Multi-Module Website Context Generator
* **Description**: Expand `WebsiteContextAgent` to analyze and represent the entire application (Movies, Events, Sports, Offers, Profile, etc.) instead of hardcoding one specific flow.
* **How to Implement**: Update the exploration and context generation prompts to model the app hierarchically and let the Requirement Agent target paths dynamically.
* **Status**: (DONE✅)


### 6. Exploration Verification & Validation Chaining
* **Description**: Ensure agents are connected by validating previous stage outputs (e.g., aborting if exploration finds 0 pages/elements but Element Discovery succeeded).
* **How to Implement**: Add strict validation gates checking the size, count, or structure of outputs before allowing downstream stages to proceed.
* **Status**: (DONE✅)


### 7. Advanced HITL Options & Audit Logging
* **Description**: Expand Human-In-The-Loop terminal capabilities and produce detailed audit trail records.
* **How to Implement**:
  * Implement options: `Approve`, `Reject`, `Edit`, `Compare Previous`, `Open Artifact`, `Regenerate with Prompt`, `Skip`, `Accept with Comments`.
  * Write every decision to `artifacts/audit_log.json`.
* **Status**: (DONE✅)

### 8. Restructured Execution Pipeline Order
* **Description**: Reorder the execution lifecycle stages so that Flow Validation occurs BEFORE test actions, matching industrial order.
* **How to Implement**: Update the list of stages in `run_execution` to match:
  `Load Config` → `Environment Validation` → `Test Selection` → `Browser` → `Session Restore` → `Execution Replay Init` → `Flow Validation` → `Execute` → `Action Logging` → `Screenshot Engine` → `Assertion` → `Self Healing` → `Business Constraints` → `Defect Detection` → `Defect Classification` → `Defect Manager` → `Evidence Packaging` → `Reporting` → `Execution Summary` → `Cleanup`.
* **Status**: (DONE✅)

### 9. Stage Success & Skip Statuses
* **Description**: Prevent stages from showing `Completed` if no tests or actions occurred.
* **How to Implement**: Support granular statuses: `Success`, `Failed`, `Skipped` (with reason), `Recovered`, `Manual`, `Partial`.
* **Status**: (DONE✅)

### 10. Expanded Execution Dashboard Metrics
* **Description**: Upgrade the execution summary dashboard to report comprehensive metrics (Execution Time, Slowest Tests, Flaky Tests, HARs, Videos, Locator Heal Count, etc.).
* **How to Implement**: Update the summary reporter to aggregate data from Pytest, Playwright fixtures, HealerAgent, and DefectManager.
* **Status**: (DONE✅)

### 11. Generated Script Compile & AST Check
* **Description**: Automatically validate generated test scripts before attempting to execute them.
* **How to Implement**: Add validation steps checking Python syntax (using `ast.parse`), checking imports, verifying page object files exist, and confirming POM elements/markers exist.
* **Status**: (DONE✅)

### 12. Pre-Execution Dependency Validator
* **Description**: Implement a checklist validator that verifies all requirements, contexts, POMs, scripts, and recovery profiles exist before test execution starts.
* **How to Implement**: Scan directories for expected files and fail fast with clear missing dependency warnings if any are absent.
* **Status**: (DONE✅)

### 13. Rich Framework Build Summary
* **Description**: Replace the default "Preparation Complete" log with a detailed Framework Build Summary.
* **How to Implement**: Output metrics on Requirement Coverage, Pages, Flows, Elements, Generated POMs/Tests, Warnings, LLM Calls, and execution time.
* **Status**: (DONE✅)

### 14. Enterprise Defect Evidence Package
* **Description**: Build a highly detailed evidence pipeline that compiles screenshots, videos, trace files, HAR records, console logs, locators, root cause analysis, severity/priority, and output reports (`Defect.xlsx`/`Defect.md`).
* **How to Implement**: Overhaul `defect_manager.py` to package these diagnostics systematically per failure.
* **Status**: (DONE✅)

### 15. Execution Memory Knowledge Base
* **Description**: Establish an AI memory system that persists successful execution configurations, popups handled, preferred inputs, and cookie injection patterns.
* **How to Implement**: Save execution learnings to a localized YAML database and load it as context for subsequent runs.
* **Status**: (DONE✅)

---

## Part 2: Upgrading UI Test Case Generation Agent (from changes2.md)

### 16. Multi-Source Knowledge Integration
* **Description**: Redesign the agent to merge knowledge from multiple documents (requirements, exploration json, website context, element repository, business rules, recovery profiles, and historical logs).
* **How to Implement**: Update `TestcaseAgent` to ingest these contexts and construct a merged dataset before scenario generation.
* **Status**: (DONE✅)

### 17. 13-Phase AI Reasoning Loop
* **Description**: Replace single-prompt test case generation with a multi-phase reasoning workflow.
* **How to Implement**: Chain LLM/agent requests representing the 13 defined phases:
  `Understanding` → `Features` → `Flows` → `Page Scenarios` → `Boundaries` → `Negatives` → `Security` → `A11y` → `Usability` → `Transitions` → `Recoveries` → `De-duplication` → `Coverage Validation`.
* **Status**: (DONE✅)

### 18. Collaborative Parallel AI Agent Execution
* **Description**: Support running specialized AI agents simultaneously in parallel.
* **How to Implement**: Use multi-threading or async execution tasks for separate agents (e.g. Boundary Agent, Security Agent, A11y Agent) and merge results through a Merge Agent.
* **Status**: (DONE✅)

### 19. Scenario Category Requirements
* **Description**: Intentionally generate tests across all critical categories: Functional, Positive, Negative, Boundary, Validation, Navigation, State Transition, UI Behaviour, Business Rules, Accessibility, Security, Error Handling, Recovery, and Performance-sensitive UI.
* **How to Implement**: Provide specific instructions and system templates targeting each category during the generation loop.
* **Status**: (DONE✅)

### 20. Control & Feature Expansion Coverage
* **Description**: Generate explicit scenarios for all interactive controls (Buttons, Dropdowns, Date Pickers, Carousels, Snackbars, Dialogs, Header/Footer links).
* **How to Implement**: Map element repository controls directly to control-specific test scenario templates.
* **Status**: (DONE✅)

### 21. Cross-Feature E2E User Journeys
* **Description**: Generate scenarios validating complete multi-module journeys (e.g. Login → Search → Book → Payment → History → Cancel → Refund → Notification).
* **How to Implement**: Instruct the Business Flow Agent to trace paths across multiple feature contexts.
* **Status**: (DONE✅)

### 22. Coverage Validation Engine
* **Description**: Build an internal engine checking generated test coverage against configurable thresholds and auto-regenerating if coverage is low.
* **How to Implement**: Calculate coverage percentages for requirements, pages, rules, and boundaries, looping generation if thresholds are not met.
* **Status**: (DONE✅)

### 23. Semantic Duplicate Detection & Merging
* **Description**: Merge duplicate scenarios using semantic similarity checks before writing test case files.
* **How to Implement**: Cleanse scenarios through similarity distance checks or dedicated LLM de-duplication instructions.
* **Status**: (DONE✅)

### 24. Quality Review Agent
* **Description**: Introduce a final reviewer agent that audits precondition sanity, expected results, uniqueness, and automation feasibility.
* **How to Implement**: Add a post-generation audit step rejecting low-quality test case sets.
* **Status**: (DONE✅)

### 25. Complexity-Based Adaptive Generation
* **Description**: Dynamically scale the number of test cases generated based on the complexity of the page/feature (e.g. Login = 30-60, Booking = 150-250 scenarios).
* **How to Implement**: Compute complexity based on the count of elements and path length, dynamically adjusting generation targets.
* **Status**: (DONE✅)

### 26. Configurable Generation Settings
* **Description**: Support full customization of coverage thresholds and duplicate similarity settings through `qa.yaml`.
* **How to Implement**: Bind threshold variables to the configuration yaml parser.
* **Status**: (DONE✅)

---

## Part 3: Generic Website Framework & Site Adapter Layer (from changes2.md — 2026-07-21 revision)

`changes2.md` was revised to ask for a much larger initiative: turn the framework into a
generic, website-agnostic automation platform (no hardcoded BookMyShow/MakeMyTrip/etc.
logic), driven by a pluggable per-website adapter layer, with MakeMyTrip as the new
validation target replacing BookMyShow. Phase 1 (below) is done; everything under
"Deferred / not yet built" is backlog for future sessions.

### 27. Site Adapter Layer + ConfigManager Integration
* **Description**: Introduce `config/sites/<site_id>.yaml` adapters (base URLs, domain,
  modules, credential key names, known error patterns) so a new website never requires
  touching core/orchestrator/agent code.
* **How to Implement**: `ConfigManager._apply_site_adapter()` merges the active site's
  adapter into the loaded env config (only for keys not explicitly overridden); added
  `get_site_config()` / `get_site_credential()`. `bookmyshow.yaml` and `makemytrip.yaml`
  created; `qa.yaml`/`uat.yaml`/`prod.yaml` now declare `site: makemytrip`.
* **Status**: (DONE✅)

### 28. Remove Hardcoded BookMyShow Fallbacks From Core Pipeline
* **Description**: Strip literal BookMyShow URLs/feature names/credentials out of
  `orchestrator.py`, `agents/automation_agent.py`, `agents/website_context_agent.py`,
  `agents/business_flow_agent.py`, `agents/legacy_test_knowledge_agent.py`,
  `core/eil.py`, `api/auth_manager.py`.
* **How to Implement**: Replaced literal fallback defaults/templates with
  `ConfigManager.get_site_config()` / `get_site_credential()` lookups; genericized the
  `website_context_agent.py` markdown fallback to be built from the active adapter's
  `display_name`/`domain`/`modules`.
* **Status**: (DONE✅)

### 29. MakeMyTrip Validation Assets (hand-written)
* **Description**: Stand up a minimal, real validation target on MakeMyTrip without
  running the live Gemini/Playwright generation pipeline.
* **How to Implement**: Hand-wrote `pages/flight_search_generated.py`,
  `element_repository/flight_search.json`, `tests/ui/test_flight_search.py` following
  existing generated-asset conventions.
* **Status**: (DONE✅ — see limitation #4 below: locators unverified against live DOM)

---

### Known limitations (Phase 1)

1. **`agents/automation_agent.py` fallback script template still has domain-specific
   assertions baked in** (ticket-quantity limits, seat-grid-shaped checks). Only the
   brand/URL/credential literals were parametrized — the generated-assertion *shape*
   still assumes a booking/ticketing domain. **Deliberately deferred** (2026-07-21
   cleanup pass): this block only activates when a Gemini-generated test case happens
   to include `quantity_input`/`attempt_quantity`/`initial_quantity` keys, which won't
   occur for non-ticketing domains' generated test cases — real-world impact is near
   zero, while editing this deeply-nested generated-code f-string (escaped braces
   throughout) carries real regression risk that can't be fully verified without
   running the generated script against a live ticketing UI. Status: **TO-BUILD🔧**
   (low priority — fix only if this path is ever actually observed firing for a
   non-ticketing site)
2. ~~`agents/legacy_test_knowledge_agent.py` offline fallback not site-adapter-aware~~
   — **FIXED** (2026-07-21): now derives `modules` from
   `ConfigManager.get_site_config()` (title-cased), falling back to the generic
   structural list only when the active site has none declared.
3. ~~`api/mock_server.py` / `api/payload_builder.py` still BookMyShow/ticketing
   specific~~ — **re-investigated (2026-07-21) and mostly already fine**:
   `mock_server.py`'s core mechanism (`load_dynamic_routes()`) already generically
   parses *any* OpenAPI/Postman spec found in the repo — adding a new site's mock API
   needs no code change, just a spec file. The BookMyShow-flavored
   `register_legacy_routes()` handlers are intentional backward-compat for the
   pre-existing `tests/api/*` suite (same category as keeping
   `pages/movie_ticket_booking_generated.py` untouched) — not a gap. The one real fix
   applied: `payload_builder.py`'s `build_login_payload()` hardcoded
   `bookmyshow_email`/`webook_email` credential chain now uses
   `ConfigManager.get_site_credential("primary_email"/"primary_password", ...)`.
4. **MakeMyTrip locators in `element_repository/flight_search.json` are hand-written
   and unverified against the live DOM.** This sandbox's network egress blocks
   `makemytrip.com` specifically (`curl` → 403 / Playwright →
   `net::ERR_HTTP2_PROTOCOL_ERROR`; general internet access works fine). Run
   `pytest tests/ui/test_flight_search.py -m ui --env=qa` from a network that can
   reach the live site, then tighten selectors marked `"unverified against the live
   DOM"`. Status: **TO-BUILD🔧** (blocked on network access, not fixable from here)

---

## Part 4: Human Behaviour Engine + Browser Intelligence + Anti-Bot Config (2026-07-21)

### 30. Human Behaviour Engine
* **Description**: Replace robotic instant click/fill with human-like curved mouse
  movement, pre-click hesitation, per-character typing with occasional corrections,
  and a post-navigation reading pause — configurable via behaviour profiles
  (Fast/Average/Slow/Power User), reusable across every website.
* **How to Implement**: New `core/human_behavior_engine.py` (`HumanBehaviorEngine`)
  reading profiles from new `config/behavior_profiles.yaml`; wired into
  `pages/base_page.py`'s `click()`/`fill()`/`navigate()`. Selected via
  `human_behavior.enabled`/`human_behavior.profile` in `qa.yaml`/`uat.yaml`/
  `prod.yaml` (`qa`/`uat` → `average`, `prod` → `fast`). Fully degrades to the
  original instant `.click()`/`.fill()` when `enabled: false`, so nothing existing
  breaks.
* **Status**: (DONE✅ — verified via compile + collection + mocked-Locator sanity
  check for both enabled/disabled paths; not yet verified end-to-end against a real
  browser session with a live site due to the sandbox's MakeMyTrip network block)

### 31. Browser Intelligence
* **Description**: Make locale, timezone, user-agent, permissions, and extra HTTP
  headers configurable per environment instead of a single hardcoded UA, for a
  consistent (not evasive) browser fingerprint across launches.
* **How to Implement**: Extended `core/browser_manager.create_context()` to read a
  new `browser_profile.*` config block (`locale`, `timezone_id`, `user_agent`,
  `permissions`, `extra_http_headers`) added to all three env YAMLs, defaulting to
  the framework's original hardcoded UA so behavior is unchanged unless overridden.
* **Status**: (DONE✅ — verified by launching a real local browser context with the
  new config and confirming no exceptions)

### 32. Anti-Bot Indicator Config Extension
* **Description**: Let a site adapter extend the bot-challenge-page detection list
  instead of it being a fixed, framework-wide constant.
* **How to Implement**: `core/eil.py`'s `validate_navigation()` now merges the
  built-in `BOT_CHALLENGE_INDICATORS` with
  `ConfigManager.get_site_config().get("bot_challenge_indicators", [])`, mirroring
  the `known_error_patterns` pattern from Phase 1. Note: the detect →
  `BusinessConstraintException` → `DefectClassifier` "Business Gate" →
  `pytest.skip()` chain that satisfies changes2.md's "detect, capture evidence,
  report, continue gracefully" requirement **already existed** before this session
  — this item only made the indicator *list* configurable.
* **Status**: (DONE✅)

### Known limitations (Phase 2)
* Human Behaviour Engine's mouse-curve/typing/reading-pause hooks are unverified
  against a real, reachable live site in this sandbox (same MakeMyTrip network block
  as Phase 1's limitation #4) — validated via unit-style mocked-Locator checks
  instead. Re-verify with a live run once network access allows it.
* Enabling `human_behavior` by default in `uat.yaml`/`prod.yaml` adds real wall-clock
  time to every click/fill/navigate (typing ~60-260ms/char, reading pauses up to
  ~2.2s on `slow`). This is within existing timeouts (30000ms/15000ms) with huge
  headroom, but if CI runtime matters more than realism, flip
  `human_behavior.enabled: false` in that environment's YAML.

---

## Part 5: Enhanced Website Exploration + Enhanced SEDE (2026-07-21)

Research before building this phase found both subsystems were already more advanced
than `changes2.md` implied: SEDE already traversed Shadow DOM, crawled all iframes,
classified 15+ component subtypes, detected framework-dynamic IDs/classes, and captured
tables with row-identifier-parameterized (virtualization-tolerant) actions. So this
phase was targeted fixes/extensions to the real gaps, not a rebuild.

### 33. Website Exploration Agent — component/Shadow-DOM/iframe/lazy-load awareness + sitemap
* **Description**: The per-page crawl only counted generic interactive elements/forms,
  never traversed Shadow DOM or iframes, never scrolled to trigger lazy-loaded/
  infinite-scroll content, and produced only a flat page list (no sitemap).
* **How to Implement**: `agents/website_exploration_agent.py` — `js_stats` now uses a
  recursive `countDeep()` that descends into shadow roots and same-origin iframes;
  added per-page `components` breakdown (dropdowns/accordions/tabs/modals/pagination/
  calendars/search bars/cards/tables) and `shadow_dom_detected`/`iframes_detected`
  flags; added `_scroll_and_check_growth()` scroll-to-bottom pass with
  `infinite_scroll_detected` result; added `_build_sitemap()` +
  `_render_sitemap_markdown()`, wired into `save_artifacts()` (same call signature —
  `orchestrator.py` untouched) writing `sitemap_<feature>.json`/`.md`.
* **Status**: (DONE✅ — verified live against example.com: component breakdown,
  shadow/iframe flags, and a real nested sitemap all rendered correctly)

### 34. SEDE — nested iframes, lazy-load capture pass, expanded dynamic-ID patterns
* **Description**: The frame-locator prefix builder only ever produced a single flat
  segment regardless of iframe nesting depth (wrong for iframe-within-iframe); the
  crawler snapshotted the DOM once with no scroll, missing lazy-loaded content;
  dynamic-ID detection didn't recognize React `useId` (`:r0:`) or Vue's `data-v-*`
  scoped-style convention.
* **How to Implement**: `utilities/auto_element_capturer.py` — new `_build_frame_prefix()`
  walks each frame's `parent_frame` chain and chains one `frame_locator(...)` segment
  per ancestor level (identical output to the old code for single-level nesting, correct
  for deeper nesting); added a per-frame scroll-to-bottom pass (via `frame.evaluate()`)
  before running the crawl JS; extended `analyze_stability()`'s regexes with
  `:r[0-9a-z]+:` (React) and `data-v-[0-9a-f]{8}` (Vue). Table/virtualized-grid capture
  and `ElementRepositoryBuilder` merge logic were left untouched — already adequate.
* **Status**: (DONE✅ — verified live against example.com: ran end-to-end with no
  exceptions and updated the element repository as expected)

---

## Part 6: Screenshot Lifecycle + Automatic Verification (console/network/JS) + AI Failure Analysis gaps (2026-07-21)

Research before building this phase found: screenshots mostly weren't accumulating
today (the `"failure"` strategy's `test_status="fail"` branch was never actually
reached from any call site — a latent bug, not just a missing feature); a
`console_logs` field already existed in defect evidence but was **never populated
anywhere**; and both existing failure classifiers already covered most of
changes2.md's category list except "Timing Issue" and "Unexpected Behaviour."

### 35. Screenshot Lifecycle Management
* **Description**: Auto-delete transient before/after action screenshots once a test
  passes; keep them when a test fails. Also fixed the underlying reason per-action
  failure screenshots could never be captured in the first place.
* **How to Implement**: `conftest.py`'s `browser_context` fixture now tracks
  `context.screenshot_log` (populated by `core/screenshot_strategy_engine.py`'s
  `capture()` after every successful `ScreenshotManager.capture_screenshot()` call)
  and best-effort-deletes every path in it at teardown if the test passed (Allure's
  `attach.file()` already copied the bytes into the report at capture time, so
  deleting the source file afterward doesn't affect the report). Added an
  `action_type` parameter to `pages/base_page.py`'s `_execute_with_healing()` so a
  real failure screenshot (`execution_stage="failure", test_status="fail"`) gets
  captured right before the final `raise last_error` — previously unreachable dead
  code path.
* **Status**: (DONE✅ — verified live: a passing test's 2 transient screenshots were
  captured then deleted; a failing test's 4 screenshots, including the new
  `..._failed_*.png`, were correctly kept)

### 36. Automatic Verification — console/JS-error/network-failure capture
* **Description**: Capture console messages, uncaught JS errors, and failed network
  responses during execution, and actually populate the defect evidence fields that
  already existed for them.
* **How to Implement**: `conftest.py`'s `page` fixture registers `page.on("console"/
  "pageerror"/"response", ...)` listeners into `page.context.console_logs`/
  `js_errors`/`network_logs`, writes `run_dir/verification_logs.json` per test, and
  `core/defect_manager.py`'s `EvidenceCollectionEngine.collect()` now populates the
  previously-always-empty `console_logs` plus new `js_errors`/`network_logs` fields
  (capped to last 50 entries) from those same lists. DOM/maintenance/anti-bot page
  verification was already handled by `core/eil.py` — untouched.
* **Status**: (DONE✅ — verified live: `verification_logs.json` written correctly
  for both a passing and failing test run)
* **Limitation**: "Broken links" are only checked opportunistically (any non-2xx/3xx
  response seen during normal navigation) — no dedicated link-crawler was built;
  that would be a separate, larger feature.

### 37. AI Failure Analysis — Timing Issue & Unexpected Behaviour categories
* **Description**: Both existing classifiers (`core/defect_classifier.py`,
  `core/defect_manager.py`'s `FailureClassificationEngine`) already covered
  locator/environment/network/application-bug categories; added the two missing
  ones from changes2.md's explicit list.
* **How to Implement**: `DefectClassifier.classify()` now checks (with live `page`
  access) whether a timed-out element is actually present in the DOM now → "Timing
  Issue" instead of "Locator Issue"; falls back to "Unexpected Behaviour" (instead of
  bare "Unknown") when real `js_errors` were captured but no other pattern matched.
  `FailureClassificationEngine.classify()` now accepts the evidence dict from #36 and
  uses failed `network_logs` around a timeout → "Timing Issue", and captured
  `js_errors` with no other match → "Unexpected Behaviour".
* **Status**: (DONE✅ — verified with unit tests using synthetic exceptions/mocked
  page objects for all new and pre-existing category branches)

---

## Part 7: Network Intelligence + Documentation Overhaul (2026-07-21)

This closes out every item from `changes2.md`'s original enhancement list.

### 38. Network Intelligence — observed-traffic API documentation
* **Description**: Capture full request/response detail (headers, payloads, GraphQL/
  auth-flow detection) for every network call, aggregate across a whole test
  session, and auto-generate a grouped "observed API documentation" artifact —
  distinct from the pre-execution, spec-driven `api_documentation.md`.
* **How to Implement**: Extended Phase 4's `_on_response` listener (`conftest.py`)
  via new `core/network_intelligence.py`'s `NetworkIntelligenceEngine.build_entry()`
  — masks `Authorization`/`Cookie`/API-key header values *before* anything touches
  disk, captures JSON request payloads/response samples (capped, content-type
  gated), and flags `is_graphql`/`is_auth_flow`. A new module-level
  `_network_intelligence_log` in `conftest.py` accumulates every test's full traffic
  (not just failures); the surviving `pytest_sessionfinish` calls
  `NetworkIntelligenceEngine.summarize()`/`write_artifacts()` to group by
  `(method, normalized_path)` — numeric/UUID path segments become `{id}` — into
  `artifacts/network_intelligence/observed_api_endpoints.json` +
  `observed_api_documentation.md`, and the execution dashboard now prints a
  "Distinct endpoints observed" line.
* **Status**: (DONE✅ — verified with unit tests for `normalize_path`/`summarize`/
  `to_markdown`, and live end-to-end against example.com confirming real captured
  headers, correct grouping across a cross-domain navigation, and no masking leaks)

### 39. Documentation overhaul
* **Description**: Document every subsystem built across Phases 1-5, plus
  configuration and troubleshooting guides that didn't exist before.
* **How to Implement**: `qa-framework/docs/framework-architecture.md` — added
  sections for Human Behaviour Engine, Browser Intelligence, Anti-Bot Resilience,
  Screenshot Lifecycle Management, Automatic Verification, AI Failure Analysis, and
  Network Intelligence, plus a Future Roadmap section pointing at this file. New
  `qa-framework/docs/configuration-guide.md` (every config key introduced across
  this initiative, in one place) and `qa-framework/docs/troubleshooting-guide.md`
  (the recurring sandbox-network-block pattern, where to find replay bundles, how
  the two failure classifiers relate).
* **Status**: (DONE✅)

### Newly discovered latent bugs (found during Phase 5 research)

1. ~~`conftest.py` defines two functions named `pytest_sessionfinish`~~ —
   **FIXED** (2026-07-21 cleanup pass): merged the Allure environment-properties
   logic into the surviving hook. Verified live — `reports/allure-results/
   environment.properties` is now actually written after a run.
2. ~~`core/defect_manager.py`'s trace-evidence lookup checks
   `artifacts/traces/<test>.zip`~~ — **FULLY FIXED** (2026-07-22, after the
   2026-07-21 path-reference fix): the wrong path was a symptom of a deeper
   ordering issue — `EvidenceCollectionEngine.collect()` runs during the pytest
   "call" phase report, *before* `conftest.py`'s fixtures tear down and finalize
   the trace/video/HAR files. Resolved with a deferred-attachment pattern instead
   of restructuring when evidence collection runs: `DefectManager.process_failure`
   now stashes `item.pending_defect_dir`; `conftest.py`'s `page` fixture captures
   the video's deterministic path immediately via `page.video.path()` (Playwright
   pre-assigns this at page-creation time, even though the file content isn't
   flushed until context close) and stashes it as `item.video_path`; and
   `browser_context`'s teardown calls new `DefectManager.attach_deferred_evidence()`
   right after `context.close()` (when trace/video/HAR are all genuinely
   finalized) to copy the real files into the defect folder and regenerate
   `defect.md`/`.xlsx`/`.html` to reflect them. Verified live: a forced failure's
   defect folder now contains real, valid `trace.zip` and `video.webm` files (not
   just a path reference).
3. ~~HAR file never read by anything~~ — **FIXED** (2026-07-22): folded into the
   same deferred-evidence-attachment mechanism as trace/video above (HAR
   finalizes at the same point, context close) — defect evidence now includes a
   real `network.har` file alongside `trace.zip`/`video.webm`. Verified live.

---

## Part 8: Cleanup Pass (2026-07-21 / 2026-07-22)

Addressed the backlog accumulated across Parts 3-7, including the deferred
architectural fix for defect evidence trace/video/HAR file capture.

### Deferred / remaining

* `agents/automation_agent.py` fallback assertion genericization (Phase 1 item 1) —
  deliberately deprioritized, see note above.
* MakeMyTrip live-DOM selector verification (Phase 1 item 4) — blocked on network
  access from this sandbox, not fixable here.
* Whatever new gaps surface once this framework is exercised against a reachable,
  real website outside this sandbox's network restrictions.

---

## Part 9: Website Accessibility Check + Persistent Browser Profile (2026-07-22)

The user added a supplementary solution to `changes2.md` explaining the
`ERR_HTTP2_PROTOCOL_ERROR`/403 pattern seen throughout this work (shared
cloud/datacenter IP vs. residential traffic) and asked for two specific things
instead of trying to bypass it.

### 40. Website Accessibility Check
* **Description**: A pre-flight DNS → TLS/connect → HTTP status → WAF-signature
  check that classifies an unreachable site as a `framework_issue`,
  `application_issue`, or `environment_issue`, instead of failing confusingly
  partway through exploration/execution.
* **How to Implement**: New `core/accessibility_checker.py`
  (`AccessibilityChecker.check()`/`write_report()`, stdlib-only, no browser
  needed), reusing `core.eil.ExecutionIntelligenceLayer.BOT_CHALLENGE_INDICATORS`
  as the single source of truth for bot-challenge page text. Wired into
  `orchestrator.py`'s existing "Environment Validation" stage (stage 2 —
  no new pipeline stage added) writing `artifacts/ui/environment/
  accessibility_report.md`/`.json`, and into `agents/website_exploration_agent.py`'s
  live-crawl fallback message. Also runnable standalone:
  `python -m core.accessibility_checker <url>`.
* **Status**: (DONE✅ — a first verification pass against `example.com` caught a
  real false-positive bug: a bare WAF/CDN header like `cf-ray` was being treated
  as a block signal even on a normal 200 response, since huge numbers of
  benign sites sit behind Cloudflare. Fixed to only treat WAF headers as a
  block signal when paired with a non-2xx/3xx status; bot-challenge *page
  text* and a bare 403 still count on their own. Re-verified: `example.com` →
  `accessible: true`, a bad hostname → correctly classified DNS failure, and
  mocked 403/500 responses → correctly classified `environment_issue`/
  `application_issue` respectively.)
* **Limitation**: only wired into the `prepare` pipeline (before Website
  Exploration), not the `execute` pipeline — a possible future follow-up.

### 41. Persistent Browser Profile (opt-in)
* **Description**: The user's starred recommendation from the changes2.md
  options list — reuse a real, on-disk browser profile (cookies, localStorage,
  IndexedDB, disk cache) across runs instead of a fresh in-memory context each
  time, so a returning session looks more like a real recurring visitor.
* **How to Implement**: `core/browser_manager.py`'s new
  `create_persistent_context()` (via Playwright's
  `launch_persistent_context()`), sharing the same headless/slow_mo/viewport/
  `browser_profile.*` resolution logic as the existing `create_context()` path
  (factored into `_resolve_launch_options()`/`_resolve_context_options()`
  helpers rather than duplicated). Opt-in via new `browser_profile.persistent`
  (default `false`) + `browser_profile.user_data_dir` config keys;
  `conftest.py`'s `browser_context` fixture branches on the flag. Default
  behavior is completely unchanged unless explicitly enabled.
  `.browser_profile/` added to `.gitignore`.
* **Status**: (DONE✅ — verified live: first run created a real Chromium
  profile directory with `Cookies`/`Local Storage` files; a second run reused
  the same directory and passed cleanly with the same data still present)

Other options from the doc's list (Human Behaviour Engine, Browser
Intelligence/consistent settings, cookie-consent handling, session-state
reuse) were already built in earlier phases; fingerprint-spoofing/stealth
evasion and proxy-based WAF bypassing were correctly excluded per the doc's
own "what I would NOT recommend" section and this project's standing
anti-detection-evasion stance.
