# Solutions & Findings Log

This file tracks issues found in the QA automation framework, what was fixed, and what remains
as a known gap. Maintained by Claude during the 2026-07-19 deep-dive review.

## How this project works (quick orientation)

`qa-framework/orchestrator.py` drives two pipelines:

- **`prepare`** — a chain of AI agents (`agents/*.py`, calling Gemini via `agents/base_agent.py`'s
  `LlmExecutionManager`) that read `requirements_analysis.md`, explore the target site, and
  generate: requirement analysis → website context → business flow docs → element repository →
  Page Objects (POM) → test cases → Playwright/pytest scripts. Each stage is checkpointed in
  `.state/*.json` and (by default) requires human approval (HITL) before moving on.
- **`execute`** — runs the generated pytest suite (UI via Playwright, API via a local mock HTTP
  server driven by `openapi_spec_mock.json`) with self-healing locators, defect capture, and
  reporting.

Every agent has an **offline fallback** (`utilities/offline_api_generator.py`,
`agents/*_agent.py` fallback branches) that runs when `GEMINI_API_KEY` is absent or the LLM call
fails, so the pipeline is never fully blocked on the AI provider. Several of the bugs below were
in these fallback paths — they hadn't been exercised carefully, so they degraded silently.

---

## Fixed this session

### API test pipeline (highest-impact fix)
The full `tests/api/` suite was **32/49 failing**. Root cause, in `utilities/offline_api_generator.py`
(the fallback that runs when Gemini is unavailable, which is what actually produced the test
files on disk):
- `generate_test_scripts` emitted `payload = {}` for *every* scenario (success, bad_request,
  tampered, etc.) — every negative test sent the exact same empty body, indistinguishable from
  the success case.
- `_parse_openapi` hardcoded response codes to `{200: "Success"}` and a separate blanket
  "POST always expects 201" rule, ignoring what `openapi_spec_mock.json` actually declares
  (login/payment are spec'd as 200, seat-lock/booking as 201).
- `_FORBIDDEN` test cases were given a normal valid auth token instead of a malformed one, so
  they could never actually get a 403.
- No `PATCH` branch in the HTTP-method dispatch — silently fell back to `GET`, so the
  `method_not_allowed` check on the movies endpoint tested nothing.
- The "9 test templates" were applied uniformly even to bodyless GET endpoints, producing
  nonsensical cases (e.g. "payload tampering" on a plain `GET /movies`).
- `api/mock_server.py`'s legacy handlers (`/auth/login`, `/seat-lock`, `/payment`) never
  validated missing required fields, had no notion of a "forbidden" (vs "expired") token, and
  returned a bare 404 instead of 405 for a right-path/wrong-verb request. The `movies` endpoint's
  real timestamp-based rate limiter was also global, not per-endpoint, so unrelated tests running
  within the same 3-second window would trip false 429s.

**Fix**: corrected the spec parsing to use real declared status codes, made the generator build
real (or deliberately invalid) payloads per scenario, fixed FORBIDDEN to send a distinguishable
bad token, added a `patch()` method to `ApiClient` + generator dispatch, skip body-only templates
for bodyless GETs, added a `X-Test-Scenario` header convention so `rate_limiting` /
`replay_attack` / `payload_tampering` are simulated deterministically instead of depending on
real timing (which is inherently flaky across parallel/sequential runs), and hardened
`mock_server.py`'s validation (missing-field checks, forbidden-token 403, generic 405-vs-404).
Regenerated the 5 affected test files deterministically from `openapi_spec_mock.json` (no LLM
call needed, since the offline generator is spec-driven).

**Result: 43/45 passing** in the currently-active test files (was 17/49 across all files). The 2
remaining failures are in orphaned duplicate test files from an older generation — see
"Known duplication" below.

### Other fixes
| File | Bug | Fix |
|---|---|---|
| `utilities/auto_element_capturer.py:541` | `SyntaxWarning: invalid escape sequence '\s'` inside an embedded JS string (will become a hard `SyntaxError` in a future Python version) | Escaped the backslash |
| `tests/ui/test_movie_booking_execution.py:114` | `self.logger.info(...)` — the class has no `self.logger`, only a module-level `logger`; raises `AttributeError` (not caught by the surrounding `except BusinessConstraintException`) whenever the T&C popup is visible | Use the module-level `logger` |
| `core/config_manager.py::get_credential` | Silently returned the literal string `"PLACEHOLDER_BOOKMYSHOW_EMAIL"` from `config/qa.yaml` as if it were a real credential when no env var was set — a login flow would type that literal string into the email field instead of failing clearly | Treat `PLACEHOLDER_*` config values as unset, fall through to the caller's default |
| `agents/base_agent.py` | `execute()` (meant to be `BaseAgent`'s abstract method) was mis-indented under `LlmExecutionManager` instead — `BaseAgent` had no `execute` at all | Moved to `BaseAgent` |
| `core/execution_memory.py` | Wrong path depth (`parent.parent.parent`) — wrote to `Automation-framework/artifacts/` instead of `qa-framework/artifacts/`, unlike every sibling module | Fixed to `parent.parent` |
| `api/payload_builder.py::build_reservation_payload` | Accepted `event_id`/`date`/`time` but never included them in the returned payload | Included them |
| `api/payload_builder.py::build_api_v1_reservations_payload` | Default value was the literal string `"value"` | Changed to `2` |
| `agents/review_agent.py` | **`ReviewAgent.execute()` never read its input and unconditionally returned `APPROVED, score: 98, violations: []`** — the "Script Review & Quality Audit" pipeline stage (a HITL gate) could never actually catch a bad script | Rewrote to call Gemini for a real review with a JSON-structured response, and added a genuine static-analysis offline fallback (raw-locator/POM-bypass detection, hardcoded sleeps, missing assertions, bare `except`, hardcoded-credential literals) instead of a hardcoded pass |
| `agents/testcase_agent.py::_validate_and_scale_coverage` | Hardcoded `"Requirements Covered": "97%"` after scaling up test cases, regardless of the actual resulting count; also a duplicated no-op line | Recomputes the real percentage; removed the duplicate line |
| `api/mock_server.py` / `agents/automation_agent.py` / `agents/website_context_agent.py` | Conflicting business rule: mock server and most generated docs say **max 5 tickets/seats**, but the generated UI-test fallback template and the website-context fallback doc said **max 10** — whichever ran against the real thing would assert the wrong limit | Aligned both to 5 (the value actually enforced by `mock_server.py`'s seat-lock handler) |
| `config/recovery_profiles.yaml` | `agents/automation_agent.py`'s generated template calls `eil.attempt_recovery("sold_out", ...)`, but no `sold_out` profile existed (only `movie_housefull`) — the recovery attempt always silently no-op'd | Added a `sold_out` profile (same steps as `movie_housefull`) |
| `api/auth_manager.py` | Defaulted to `webook_email`/`webook.com` (a different project's leftover template values), not BookMyShow-aware | Prefers `bookmyshow_email` / `in.bookmyshow.com`, falls back to the old values |
| `core/report_manager.py::update_environment_properties` | Opened the Allure `environment.properties` file in **append** mode — if pytest is invoked directly multiple times against the same `--alluredir` (bypassing `orchestrator.py`'s cleanup), keys duplicate indefinitely and corrupt Allure's environment widget | Changed to overwrite (`"w"`) — each run should reflect only its own environment |

All of the above were verified with `py_compile` across the entire tree, plus a live run of the
UI smoke test (`tests/ui/test_verify.py`) and the full API suite.

### Legitimate session reuse (answers "avoid re-login every run" without cookie injection)
Added `core/session_manager.py` + a `storage_state` parameter on `BrowserManager.create_context()`,
wired into `conftest.py`'s `browser_context` fixture. This lets a login flow call
`SessionManager.save_state(context)` once, after which subsequent runs restore that session
(cookies + localStorage) instead of logging in from scratch — the same mechanism Playwright's own
docs recommend for this exact problem. **Disabled by default** (`session.reuse_enabled: false` in
`config/qa.yaml`) since no current login flow calls `save_state()` yet — enabling it is a
follow-up once you point me at (or write) the actual login test. This does not touch a real
person's session or attempt to look non-automated to the target site; it only persists sessions
this framework's own login created.

---

## Round 2: false-positive passing tests + cookie-consent handling (2026-07-19, later same session)

Triggered by a real screenshot of BookMyShow's Cloudflare block page ("Sorry, you have been
blocked") appearing during a live run, plus the report that tests still showed as PASSED while
stuck on the homepage.

**Root cause found**: `core/eil.py::ExecutionIntelligenceLayer.validate_navigation()` — a method
already built specifically to detect maintenance/anomaly pages — was **never called from
anywhere in the actual test execution path**. Dead code. So nothing was ever checking whether the
page that loaded was actually the page the test thought it was; downstream checks were weak
enough (e.g. `FlowValidator`'s "Mumbai Homepage" node uses url_pattern `r".*"`, which matches
literally any URL) that a run stuck on a block page could still trickle through to a "PASSED".

Fixed:
- Extended `validate_navigation()` to also recognize anti-bot/security-challenge pages
  (Cloudflare "you have been blocked" / "Attention Required", generic WAF/CAPTCHA indicators —
  not just the existing maintenance-page check), raising `BusinessConstraintException` with a
  clear message distinguishing "the site blocked us" from a real flow defect.
- **Wired it in** at `pages/base_page.py::navigate()` (every generated Page Object's navigation
  goes through this), so this check now runs automatically for any current or future generated
  test — not just the one file this session happened to touch.
- Wired the same check into `tests/ui/test_movie_booking_execution.py`'s `setup` fixture (which
  navigates directly via `page.goto()`, bypassing the POM `navigate()` method) — a block detected
  here now `pytest.skip()`s all 4 tests immediately with a clear reason, instead of each test
  independently limping through and reporting misleading results.
- Added numbered `STEP N: ...` log/console banners through that test file so a headed-mode run
  shows exactly what it's attempting at each point, instead of only a pass/fail at the end.
- Widened `BasePage.handle_cookie_consent()` — was 3 text-only selectors with a 500ms timeout;
  now covers common consent-platform button IDs (OneTrust, Cookiebot) plus more text variants,
  with a longer timeout, and is now also called after every `navigate()` (a banner can reappear
  on later navigations, not just the first page load).

Verified: full compile check clean, `pytest --collect-only` clean (47 tests), and the smoke +
full API suite still pass (40/40) — I did not run the live BookMyShow UI tests myself (see below
for why), so you'll want to run `pytest tests/ui/ -m ui --env=qa --headed` yourself to see the new
behavior: a genuine Cloudflare block should now show up as a clear, explicit skip with a
"Business Constraint at setup" reason instead of a false pass.

---

## Round 3: the Round 2 fix wasn't actually catching the block (2026-07-19, later still)

Round 2 added block detection but wired it in at only one point (setup, right after
`domcontentloaded`). Forensic analysis of your actual run artifacts (`execution/`,
`artifacts/defects/`, `logs/eil_recovery.log` — no live site access needed, these were already
on disk from your run) showed it still wasn't catching the block:

- `artifacts/defects/open/DF_000001/metadata.json` — a `TimeoutError` at
  `movie_booking_generated.py:96` — **last updated 17:02:29, inside your actual run window**,
  13 recurrences. `logs/eil_recovery.log` had zero `bot_challenge_detected` entries from any real
  run (only my own offline diagnostic test). So the block was happening, but neither of my Round
  2 checks were catching it. Two real bugs, both fixed:

  1. **The exact failing line was a raw, unguarded `page.locator(...).wait_for()` call in
     `pages/movie_booking_generated.py::click_first_movie_card()`** — it bypasses
     `BasePage._execute_with_healing()` (and therefore my Round-2 check) entirely, since it's a
     direct Playwright call, not routed through the self-healing framework. Fixed: wrapped it so
     a timeout there now explicitly calls `eil.validate_navigation()` before re-raising.

  2. **Timing**: Cloudflare's interstitial renders a transitional "checking your browser" state
     for a few seconds before settling into its final page (real content or the hard block). A
     check made immediately after `domcontentloaded` can catch that transitional state — which
     matches neither "the site is fine" nor any block indicator — and simply miss the eventual
     block. Fixed two ways: (a) added a `wait_for_load_state("networkidle", timeout=8000)` before
     the setup-level check, giving the interstitial time to settle; (b) more importantly, added a
     **safety-net check inside `BasePage._execute_with_healing()`'s final failure path** — right
     before it gives up and raises a generic locator-timeout error, it now checks
     `eil.validate_navigation()` first. This doesn't depend on timing at all: whenever *any*
     `self.click()`/`self.fill()`/`self.wait_for_element()` call is about to fail, the real cause
     (blocked vs. genuinely missing element) gets checked and reported correctly. This is the
     durable fix — it covers every current and future generated test that goes through the normal
     POM action methods, not just this one file's one call site.

Verified end-to-end **offline** (a local Playwright page serving the exact block-page HTML from
your screenshot, via `page.route()` — no request to bookmyshow.com): a locator that never appears
on that page now correctly raises `BusinessConstraintException` with a clear "anti-bot/security-
challenge page" message instead of a generic `TimeoutError`. Full regression (compile, smoke, API
suite) still clean, 40/40. I did not verify this against the live site myself — that boundary
hasn't changed — so it's still worth you re-running the suite to confirm you now see an explicit
skip/fail with a clear reason instead of the old confusing timeout, when the block does occur.

---

## New feature: Flaky Test Detector (from your changes2.md roadmap doc)

Added `core/flaky_test_detector.py`, wired into `conftest.py::pytest_sessionfinish`. Distinct from
the pre-existing "Flaky Tests & Retries" dashboard line (which only sees `pytest-rerun` retries
*within a single session*, and so can't actually tell "flaky" apart from "always broken" — a test
that fails every run isn't flaky, it's just broken):

- Persists every test's pass/fail/skip outcome per run to `execution/test_history.json` (rolling
  last 20 results per test).
- A test is only classified as flaky once it has **both passed and failed** across recorded runs
  — builds up naturally as you keep running the suite, not computed from one session.
- Writes `artifacts/flaky_tests_report.md` + `.json` after every session, and adds a
  "Flaky Tests — across recorded history" line to the existing execution dashboard.

Verified: unit-tested the classification logic directly (correctly flags a pass/fail/pass
pattern, correctly excludes an always-failing test and an always-passing test), and confirmed
it runs cleanly as part of the real suite (40/40 passing, report generated, `total_tests_tracked:
40`). This is the one item I picked from `changes2.md` to actually build — see that conversation
for why I didn't attempt the rest of that list (most of it is multi-day, unscoped speculative
work, and one item — "Stealth" under Environment Access Manager — is bot-detection evasion, which
I'm not building regardless of which feature list it's framed inside).

---

## Explicitly declined: bot-detection evasion via injected cookies

I did not implement loading manually-harvested BookMyShow cookies to make the framework look
human/avoid detection. BookMyShow is a live production site this project doesn't own or have
testing authorization for, and defeating its anti-automation defenses — even framed as "testing"
— isn't something I'll build. The session-reuse mechanism above solves the actual underlying
problem (not re-authenticating every run) legitimately, scoped to this framework's own sessions.
If there's a staging/sandbox environment or explicit written authorization from BookMyShow to
automate their production site, that changes the calculus — worth a conversation if that exists.

---

## Cleanup done (confirmed with you before deleting)

### Duplicate/orphaned generated artifacts — deleted
Multiple pipeline runs against different feature names had left stale files nothing referenced:
- **UI pages**: `pages/movie_ticket_booking_custom.py` + `movie_ticket_booking_page.py` (dead
  chain), `movie_ticket_booking_flow_custom.py` + `movie_ticket_booking_flow_generated.py` (841
  lines, fully dead), the matching 627KB `element_repository/movie_ticket_booking_flow.json`, and
  its doc `element_repository/docs/movie_ticket_booking_flow.md`. Live chain remains
  `movie_booking_page.py → movie_booking_custom.py → movie_booking_generated.py`, plus
  `movie_ticket_booking_generated.py` (imported directly by its test).
- **API tests**: `tests/api/payments/`, `tests/api/reservation/`, `tests/api/security/` (older
  generation, not driven by `openapi_spec_mock.json`), plus two empty leftover dirs
  `tests/api/events/`, `tests/api/seat_lock/`.

Verified after deletion: full compile check clean, `pytest --collect-only` clean (57 → 47 tests,
the 10 removed all belonged to deleted files), and `tests/api/` + smoke test all pass (40/40).

### Plaintext-looking credentials — replaced
`test_data/yaml/login_users.yaml` and `test_data/excel/login_users.xlsx` had a real-looking Gmail
address with a plaintext password. Replaced both with obviously-synthetic values
(`test.user+admin@example.com` / `test.user+guest@example.com`, `TestPass@0987`) and confirmed
`tests/ui/test_verify.py` (which loads these fixtures) still passes.

Also worth knowing: `pain_points.md` (§4.1, dated "DAY 1") documents this same credential pair as
also hardcoded in `core/eil.py` — a repo-wide grep confirms that's **already fixed** in the
current code (`eil.py`'s login recovery now reads credentials via `ConfigManager.get_credential`,
not a literal). `qa-framework/scripts/verify_no_secrets.py` is a narrow regression-guard script
specifically for that historical `eil.py` leak (two exact-string patterns, `.py` files only —
it wouldn't have caught the `.yaml`/`.xlsx` copies above); it still passes. Worth expanding to a
real secret scanner (covering non-`.py` files, generic patterns) if you want stronger guarantees
going forward, but that's a new capability, not a bug fix.

---

## Known gaps — not fixed, flagged for a decision

### Coverage numbers are synthetic, not measured
`agents/testcase_agent.py`'s "Coverage Validation Engine" (`Business Rules Covered`,
`UI Controls Covered`, `Negative Covered`, `Security Covered`, `Accessibility Covered`) computes
these as arithmetic on the test-case count (e.g. `min(92 + len(cases)//10, 100)`), not from any
actual analysis mapping test cases back to requirements/pages/rules. The
`minimum_*_coverage: 95` gates in `config/qa.yaml` can't meaningfully fail as a result. Real
coverage measurement would need to trace generated test cases back to parsed requirements/pages —
a real feature, not a quick fix; flagging rather than attempting it under this session's scope.

### `tests/ui/test_movie_ticket_booking.py` is a non-functional stub
It tries to load `test_data_movie_ticket_booking.json`, which doesn't exist anywhere in
`test_data/`; the `FileNotFoundError` is silently caught and it falls back to one dummy case. The
test body itself doesn't exercise the `case` parameter for anything beyond a label — it just
navigates and does `assert True`. It currently "passes" without testing any real booking flow.
Fixing this means either generating the missing data file or rewriting the test to do something
real — a design decision, not a one-line fix.

### Real, plaintext-looking credentials committed to the repo
`test_data/yaml/login_users.yaml` has what reads as a genuine Gmail address
(`probablyescape438@gmail.com`) with a plaintext password, checked into source. Even if it's a
disposable test account, this should be rotated/removed and referenced via env var instead — I
didn't touch it since I don't know whether it's a live account you still use. Flag for you to
confirm and I'll redact/rotate the reference.

### Minor items (low risk, documented not fixed)
- `api/chaining_engine.py` (`ChainingEngine`) is entirely unused/orphaned, and its `_context` dict
  has no per-test reset if it were ever wired in under `pytest-xdist`.
- `utilities/constitution_validator.py` is a standalone compliance-check CLI never invoked from
  the pipeline; its URL allowlist references an unrelated demo project's domains
  (`saucedemo.com`, `reqres.in`), not `bookmyshow.com` — would false-positive if ever run here.
- `api/validators.py::validate_contract` auto-generates (and trivially "passes") a schema from
  whatever the *first* response happens to look like, so contract validation never catches a
  first-time bug — only regressions relative to itself.
- `utilities/xpath_generator.py` — text containing both `'` and `"` can still produce a malformed
  XPath expression (edge case).
- `core/screenshot_manager.py` — per-second timestamp resolution in filenames; two screenshots
  with the same prefix in the same second silently overwrite each other.
- No log rotation on `logs/execution.log`; will grow unbounded on long-running suites.
- `core/defect_manager.py` / `core/screenshot_manager.py` anchor paths off the pytest CWD
  (`Path("artifacts/...")`) rather than `__file__`, unlike most other `core/*` modules — fragile
  if pytest is ever invoked from a different working directory.
- `DefectManager` only uses a Python `threading.Lock`, which gives no protection against
  duplicate defect IDs under `pytest-xdist` (multi-process) — `parallel_workers` is configurable
  in `qa.yaml` and would need a filesystem-level lock instead.

---

## On "never fail in any stage"

The framework already has real resilience infrastructure worth knowing about, so effort isn't
duplicated:
- **Locator self-healing**: `pages/base_page.py::_execute_with_healing` tries ranked fallback
  locators (`core/locator_tracker.py` ranks by historical success rate), then
  `core/recovery_engine.py` (popup dismissal / page reload by failure category via
  `core/defect_classifier.py`), then a DOM-fingerprint-matching last resort — and promotes
  whichever one worked back into the element repository JSON.
- **Flow-level recovery**: `core/eil.py`'s `attempt_recovery()` runs YAML-defined recovery
  profiles (`config/recovery_profiles.yaml`) for named triggers (housefull, seat-locked, session
  expired, payment timeout, offer expired, now also sold-out).
- **Pipeline-level**: `orchestrator.py` checkpoints every prepare stage in `.state/`, supports
  resume/retry/regenerate/skip on failure, and every agent has an offline fallback so a missing
  or failing `GEMINI_API_KEY` degrades the pipeline rather than blocking it outright.
- **Execution-level**: `HealerAgent` runs on any pytest failure and prints a diagnosis; every
  test failure gets a full defect record (screenshot, DOM, trace, video, root-cause, dashboard)
  via `core/defect_manager.py`.

"Never fail" in the literal sense isn't achievable or desirable for a UI test suite pointed at a
live third-party site — a real BookMyShow outage, a real bug, or a real bot-detection challenge
*should* surface as a failure, not get silently swallowed. What was actually broken was pieces
of this resilience machinery **failing silently while claiming success** (the ReviewAgent
rubber-stamp, the fabricated coverage numbers, the broken API mock/generator pair) — those are
fixed above. If you want stronger guarantees for a specific flow (e.g. "the login step must
never leave the suite fully blocked"), point me at that flow and I'll harden it specifically.
