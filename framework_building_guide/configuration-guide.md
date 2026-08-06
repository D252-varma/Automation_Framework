# Configuration Guide

Every config key the framework reads, in one place. Environment config lives in
`config/qa.yaml` / `config/uat.yaml` / `config/prod.yaml`, selected via the
`EXECUTION_ENV` environment variable (or `pytest --env=<qa|uat|prod>`, which
`conftest.py` translates into `EXECUTION_ENV` — see
`troubleshooting-guide.md` if a config change doesn't seem to take effect).

## Top-level env YAML keys

| Key | Purpose |
|---|---|
| `environment` | Label only (`qa`/`uat`/`prod`) — doesn't affect behavior directly. |
| `site` | Active website adapter id — see **Site Adapters** below. Everything website-specific (base URL, credentials, domain) is resolved from this. |
| `execution.headed` / `.slow_mo` / `.highlight_actions` / `.pause_on_failure` | Visible-run debugging aids: run non-headless, slow down each Playwright action, highlight the element before interacting, pause 60s on a failed test. |
| `browser` / `headless` | Browser engine (`chromium`/`firefox`/`webkit`) and headless mode. Also read by `core/mcp_browser_client.py` for AI-driven exploration/discovery (see `framework-architecture.md`'s Playwright MCP section) — one `headless` setting governs both execution paths. |
| `parallel_workers` / `retry_count` / `timeout` | `pytest-xdist` worker count, rerun-on-failure count, and the default Playwright action/navigation timeout (ms). |
| `viewport.width` / `.height` | Browser context viewport size. |
| `screenshot.*` | See **Screenshot Strategy** below. |
| `video_on_failure` / `trace_on_failure` | Whether to keep video/trace recordings for failed tests. |
| `api_mode` | `mock` (local mock server, `api/mock_server.py`) or `real` (hits `base_url` directly). |
| `session.reuse_enabled` / `.max_age_seconds` | Reuse a saved Playwright `storage_state` across runs instead of logging in every time (`core/session_manager.py`). |
| `credentials.*` | Secrets, resolved through `ConfigManager.get_credential()`/`get_site_credential()` — see **Credentials** below. Never put real secrets here; use environment variables instead (see below). |
| `defect_management.*` | Toggles for `core/defect_manager.py`'s auto-classification/report generation. |
| `test_case_generation.*` | Coverage thresholds and parallel-agent limits for `agents/testcase_agent.py`. |

## Site Adapters (`config/sites/<site_id>.yaml`)

Selected by the env YAML's `site: <site_id>` key. `core/config_manager.py`'s
`ConfigManager._apply_site_adapter()` merges these into the loaded config —
only for keys the env YAML doesn't already set explicitly, so per-environment
overrides still work.

| Key | Purpose |
|---|---|
| `site_id` | Must match the filename (`makemytrip.yaml` → `site_id: makemytrip`). |
| `display_name` | Human-readable name, merged into `application.name`. |
| `domain` | Business domain label (e.g. `travel_booking`), merged into `domain`. |
| `modules` | List of functional modules, merged into `modules`. |
| `default_feature` / `default_page_path` | Fallback feature name / start path used by `orchestrator.py` and `agents/automation_agent.py` when none is given explicitly. |
| `base_urls.<qa\|uat\|prod>` | Base URL per environment — resolved into `base_url` for the active `EXECUTION_ENV`. |
| `credentials.primary_email_key` / `.primary_password_key` | Names of the *actual* credential keys to look up (e.g. `makemytrip_email`) — resolved via `ConfigManager.get_site_credential("primary_email", ...)`. |
| `known_error_patterns` | Page-text substrings that mean "known error page, reload" (`core/eil.py`). |
| `bot_challenge_indicators` | Extra site-specific bot-challenge/WAF page-text substrings, merged with the built-in list in `core/eil.py`. |

Adding a new website should only ever require a new file here plus flipping
`site:` in the env YAML — never a change to `orchestrator.py`, an agent, or
`core/`. Currently configured: `makemytrip.yaml`, `demo_store.yaml`.

## Credentials

`ConfigManager.get_credential(name, default)` checks, in order: an uppercase
environment variable (`MAKEMYTRIP_EMAIL`), the same name in lowercase as an
environment variable, then `credentials.<name>` in the env YAML — rejecting
any value that starts with `PLACEHOLDER_` (the repo intentionally ships
placeholders instead of real secrets). Set real values via environment
variables in your shell/CI, never by editing the YAML placeholders in place.
`get_site_credential("primary_email"/"primary_password", default)` resolves
through the active site adapter's `credentials.primary_email_key`/
`primary_password_key` first, so callers never hardcode a website's
credential-key name. Use this indirected form (not a literal `get_credential("<site>_email")`)
anywhere generic/core code needs a credential — hardcoding a literal site's credential key into
shared code (e.g. a global recovery profile) is exactly the kind of site-specific leakage this
framework is designed to avoid.

## Human Behaviour Engine

```yaml
human_behavior:
  enabled: true      # false reverts every action to instant/robotic (default off if omitted)
  profile: average   # fast | average | slow | power_user — config/behavior_profiles.yaml
```

Each profile in `config/behavior_profiles.yaml` defines `mouse_move_steps`,
`mouse_speed_ms_per_step`, `pre_click_hesitation_ms` (range), `typing_delay_ms`
(range), `typing_correction_probability`, and `reading_pause_ms` (range).

## Browser Intelligence

```yaml
browser_profile:
  locale: en-US
  timezone_id: Asia/Kolkata
  user_agent: "Mozilla/5.0 ..."
  permissions: []            # e.g. ["geolocation", "notifications"]
  extra_http_headers: {}     # merged into every request from this context
  persistent: false          # legacy global opt-in — see Browser Profiles below
  user_data_dir: ".browser_profile"
```

All fields are optional — omitting `browser_profile` entirely falls back to
the framework's original hardcoded user-agent and no extra locale/timezone/
permissions/headers.

### Browser Profiles (per-site, automatic) vs. Persistent Browser Profile (legacy, global opt-in)

There are two related-but-different mechanisms:

- **Per-site captured profiles** (`.browser_profiles/<site>/`, `core/browser_profile_manager.py`)
  are captured automatically by Stage 2's fallback workflow when the sandbox can't reach the
  target site, and reused automatically on later runs and by AI-driven exploration/discovery via
  Playwright MCP — see `framework-architecture.md`. No config flag needed; this is the primary
  mechanism now.
- **`browser_profile.persistent: true`** is an older, global, opt-in mechanism used by
  `conftest.py`'s pytest execution fixture: when true, `create_persistent_context()` stores the
  *entire* profile at `user_data_dir` (a single shared directory, not per-site) instead of a
  fresh in-memory context restored from a saved `storage_state`. If a per-site captured profile
  exists for the active site, pytest execution prefers that automatically; this flag only matters
  as a fallback when one doesn't. `user_data_dir` is gitignored (`.browser_profile/`) since it
  accumulates real browser data, not something to check in — same for `.browser_profiles/`.

## Website Accessibility Check

`core/accessibility_checker.py`'s `AccessibilityChecker` runs automatically as
part of the "Environment Validation" pipeline stage (`orchestrator.py`'s
`prepare` command), before Website Exploration begins. It performs DNS → TLS/
connect → HTTP status → WAF/bot-challenge-signature checks against the active
site's `base_url` and writes `artifacts/ui/environment/
accessibility_report.md` (+ `.json`), classifying any failure as a
`framework_issue`, `application_issue`, or `environment_issue` (network/WAF/
datacenter-IP blocking) rather than letting the pipeline fail confusingly
partway through exploration. On repeated failure it hands off to
`core/environment_fallback_manager.py`'s persistent-browser capture workflow
rather than aborting — see `framework-architecture.md`'s Browser Profiles section.

Run it standalone any time: `python -m core.accessibility_checker <url>`.

## Screenshot Strategy

```yaml
screenshot:
  enabled: true
  strategy:
    - failure   # options: everything, failure, before_action, after_action,
                # before_after, navigation, click, input, selection, assertion
  attach_to_allure: true
  full_page: true
```

`core/screenshot_strategy_engine.py`'s `should_take_screenshot()` evaluates
this list against each action; `"failure"` only ever fires for a genuine
per-action failure screenshot (captured right before an element's locators are
exhausted — see Screenshot Lifecycle Management in
`framework-architecture.md`). Any screenshot *not* tied to the test's
ultimate failure is auto-deleted when the test passes.
