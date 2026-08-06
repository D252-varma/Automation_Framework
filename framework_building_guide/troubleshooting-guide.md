# Troubleshooting Guide

## "My `--env`/config change didn't take effect"

`conftest.py`'s `pytest_configure()` sets `os.environ["EXECUTION_ENV"]` from
pytest's `--env` **CLI option** (default `"qa"`) — it overrides any
`EXECUTION_ENV` you already exported in your shell. If you need a non-default
environment, always pass it explicitly on the command line:

```bash
EXECUTION_ENV=uat pytest tests/ui -m ui --env=uat
```

Passing only the shell variable (without `--env=uat`) silently falls back to
`qa.yaml`.

## "The test fails with `net::ERR_HTTP2_PROTOCOL_ERROR` / a 403 from curl, but my code looks right"

Some target websites (encountered repeatedly with `makemytrip.com` during this
framework's own development/verification) block automated traffic at the
network edge from certain environments — confirmed by `curl` returning `403`
and Playwright failing entirely (`ERR_HTTP2_PROTOCOL_ERROR`/timeout) on that
domain specifically, while general internet access (e.g. `example.com`,
`google.com`) works fine from the same machine. Before assuming a locator or
framework bug:
1. Check `artifacts/ui/environment/accessibility_report.md` first — the
   "Environment Validation" pipeline stage runs `core/accessibility_checker.py`
   against `base_url` before exploration begins and writes a classified
   report (`framework_issue` / `application_issue` / `environment_issue`)
   automatically. Or run it standalone anytime:
   `python -m core.accessibility_checker <base_url>`. If it reports
   `environment_issue` with a WAF/datacenter-IP cause, that's your answer —
   it's not a test bug.
2. Manually: `curl -sS -o /dev/null -w "%{http_code}\n" <base_url>` — if this
   returns `403`/`000` while other sites return `200`, same conclusion.
3. Try the same run from a different network (e.g. your own machine instead
   of a CI sandbox) before debugging further. A per-site captured browser
   profile (`.browser_profiles/<site>/`, see `framework-architecture.md`) can
   also help with sites that treat brand-new, cookie-less sessions with more
   suspicion than returning ones, though it won't help against a network-level
   block.
4. `core/eil.py`'s `validate_navigation()` will raise a clear
   `BusinessConstraintException` ("anti-bot/security-challenge page detected")
   rather than a confusing timeout if the site serves an actual bot-challenge
   page (as opposed to blocking the connection outright, which surfaces as a
   Playwright network error instead).
5. This can be a hard limit, not something to keep debugging — see
   `framework-architecture.md`'s "Anti-Bot Resilience" section on
   CDP-fingerprinting bot management (Akamai/PerimeterX/DataDome-class). No
   amount of profile reuse or stealth scripting reliably defeats that.

## "Playwright MCP hangs forever with no error during exploration (Stage 5) or Element Discovery (Stage 9)"

Almost always a first-run `npx` install prompt (`Ok to proceed? (y)`) reading
from a pipe instead of a terminal — it can never be answered, so the framework
would wait forever without the timeout `core/mcp_browser_client.py` wraps
around the handshake (default 60s). If you hit the timeout error:
1. Run `npx -y @playwright/mcp@<version>` (see `_MCP_PACKAGE_SPEC` in
   `core/mcp_browser_client.py` for the exact pinned version) manually once in
   a real terminal and accept any prompt.
2. Verify `node -v && npm -v && npx -v` all resolve in the same
   shell/environment that launches the framework — a different `PATH` between
   your interactive shell and however the framework is actually invoked
   (IDE run button, CI, etc.) is a common cause of "works in my terminal, not
   here."
3. The timeout error includes any captured stderr from the MCP server process
   — read it, it's usually the real cause (registry timeout, missing browser
   binaries, etc.) rather than a framework bug.

## "Playwright browser binaries are missing"

```bash
playwright install --with-deps
```

## "Locust performance tests fail with `ModuleNotFoundError: No module named 'locust.scenarios'`"

Import statements must not prefix custom scenario modules with `locust.` — use the local folder
structure directly:
* **Correct**: `from scenarios.api_scenario import ApiScenario`
* **Incorrect**: `from locust.scenarios.api_scenario import ApiScenario`

## "A test failed — where do I look?"

Every test writes a full replay bundle to
`execution/run_<test_name>_<timestamp>/`:
- `playwright_trace.zip` — open with `playwright show-trace <path>` for a
  full step-by-step replay (also attached to the Allure report, or drag it
  into [trace.playwright.dev](https://trace.playwright.dev/) directly).
- `action_log.json` / `timeline.json` — every locator attempt (including
  healing fallbacks) with pass/fail status and timestamps.
- `verification_logs.json` — console messages, uncaught JS errors, and any
  failed (4xx/5xx) network responses captured during the test.
- `screenshots/final_state_{Success,Failure}.png` — always kept.
- `defect_analysis.json` — the `core/defect_classifier.py` category, cause,
  and suggested fix for a failing test.

For failures that get auto-filed as defects, check
`artifacts/defects/open/DF_XXXXXX/` for the full evidence package (screenshot,
DOM snapshot, and populated `console_logs`/`js_errors`/`network_logs` in
`metadata.json`).

## "How do the two failure classifiers relate to each other?"

- `core/defect_classifier.py` runs in the `page` fixture teardown
  (`conftest.py`), with **live access to the still-open page** — it can check
  whether a timed-out element is actually present in the DOM now (→ "Timing
  Issue") vs genuinely absent (→ "Locator Issue").
- `core/defect_manager.py`'s `FailureClassificationEngine` runs via the
  `pytest_runtest_makereport` hook, from **static exception metadata** plus
  the evidence dict (so it uses captured `network_logs`/`js_errors` instead of
  re-querying a page that may already be closed).

Both cover the same category vocabulary (Business Gate, Flow Deviation,
Locator Issue, Timing Issue, Network/Environment/Infrastructure/
Configuration/Authentication Issue, Unexpected Behaviour, Application Bug) —
they're intentionally two independent passes reusing different available
signals, not a single shared implementation.

## "Screenshots are missing after a passing run — is that a bug?"

No — that's Screenshot Lifecycle Management working as intended. Transient
before/after action screenshots are deleted once a test passes (Allure's
report already has its own copy from capture time). Only a failing test's
screenshots (including the dedicated failure screenshot) are kept on disk in
`artifacts/screenshots/`.

## "The pipeline says a stage succeeded but the generated test/context looks generic or wrong"

Read `framework-architecture.md`'s **Known Limitations** section first — several stages have
fallback paths that produce plausible-looking but synthetic or near-empty data. The clearest
signal is `artifacts/ui/degradation_report_{feature}.json`, written at the end of every
`prepare` run — if it has any `"severity": "critical"` entry, `execute` will refuse to run
against that feature by default (`--ignore-degradation` overrides it once you've reviewed why).
For anything not critical enough to be listed there, check, in order: the exploration artifact
(`artifacts/ui/website_exploration/exploration_{feature}.json` — look at `pages_crawled`/
`interactive_elements`/any `error` field per page) and the element-discovery meta file
(`element_repository/docs/{feature}_discovery_meta.json` — look at `mode`: anything other than
`live_discovery` means the element repository wasn't captured from the live site this run).

## "`execute` refuses to run: 'Execution blocked: ... critically degraded/fallback data'"

Working as intended — see the degradation gate described above. Open the listed
`artifacts/ui/degradation_report_{feature}.json`, read the `reason` for each `critical` entry,
and decide: fix the underlying cause and rerun `prepare` (best option — e.g. rerun Element
Discovery once the site is reachable so it's `live_discovery` instead of `ai_reconstruction`), or
run `execute --ignore-degradation` if you've reviewed it and want to proceed anyway (e.g. you're
deliberately testing against a placeholder repository).

## Known, not-yet-fixed issues (see `To-build-solution.md` in the repo root for the full backlog)

- `conftest.py` defines two functions named `pytest_sessionfinish` — Python
  keeps only the second, so the first's Allure environment-properties write
  never runs.
- `core/defect_manager.py`'s trace-evidence lookup checks
  `artifacts/traces/<test>.zip`, but traces are actually saved per-run at
  `execution/run_<test>_<timestamp>/playwright_trace.zip` — so defect evidence
  almost never finds a matching trace file.
