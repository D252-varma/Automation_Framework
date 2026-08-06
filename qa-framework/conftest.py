import os
import pytest
import sys
import shutil
import time
from pathlib import Path
import allure
from allure_commons.types import AttachmentType
from allure_commons import hookimpl as allure_hookimpl
from allure_commons import plugin_manager as allure_plugin_manager

# Add current directory to python path to resolve imports properly
sys.path.insert(0, str(Path(__file__).parent.absolute()))


# pain-point.md Gap 8 (changes.md Issue 2 — execution flow visibility): every generated test
# script already narrates its own progress via `with allure.step("Action: ...")` /
# `with allure.step("Verification: ...")` blocks (see any tests/ui/test_*.py), but that
# narration previously only ever reached the Allure HTML report, never the live console — a
# developer watching `execute` run had no way to see "current step / current action" as it
# happened. `allure_commons` exposes a generic `start_step`/`stop_step` hook pair that fires for
# every `allure.step(...)` regardless of which feature/site generated the script, so listening
# here gives live step narration for free, with zero changes to test-generation and zero
# per-feature/per-site hardcoding — it works retroactively for every already-generated script too.
class _LiveStepNarrator:
    """Prints each Allure step's title as it starts, and PASS/FAIL as it ends, live to the
    console — the generic, site-agnostic half of the execution-visibility fix (the other half is
    LoggerManager's `propagate` fix just above, which restores BasePage's own per-action
    narration to pytest's `log_cli` output).

    Plain `print()` is NOT enough here: pytest's default capture mode redirects the real OS
    stdout file descriptor for the duration of each test, so a plain `print()` (and even a
    direct `sys.__stdout__.write()`, which still goes through that same redirected fd) is
    silently swallowed for any test that ultimately PASSES — confirmed empirically
    (tests/ui/test_step_narrator_verify.py, pain-point.md Gap 8): zero `[Step]` output appeared
    for a passing test without `-s`, even though the hooks fired correctly. Only a FAILING
    test's captured output ever gets surfaced by pytest itself (in the post-mortem "Captured
    stdout call" section) — fine for Gap 5's failure-only diagnostics, not enough for step-by-step
    narration that's supposed to show up for every step, pass or fail, as it happens. The
    correct, pytest-native way to write past this is `CaptureManager.global_and_fixture_disabled()`
    (`_pytest/capture.py`), which briefly suspends capture around the write."""

    def __init__(self):
        self._starts = {}
        self._pytest_config = None  # set from pytest_configure below

    def _echo(self, line: str) -> None:
        capmanager = None
        if self._pytest_config is not None:
            capmanager = self._pytest_config.pluginmanager.get_plugin("capturemanager")
        if capmanager is not None:
            with capmanager.global_and_fixture_disabled():
                print(line)
        else:
            print(line)

    @allure_hookimpl
    def start_step(self, uuid, title, params):
        self._starts[uuid] = (title, time.monotonic())
        self._echo(f"[Step] -> {title}")

    @allure_hookimpl
    def stop_step(self, uuid, exc_type, exc_val, exc_tb):
        title, started = self._starts.pop(uuid, ("<unknown step>", None))
        elapsed = f" ({time.monotonic() - started:.2f}s)" if started is not None else ""
        if exc_type is None:
            self._echo(f"[Step] OK {title}{elapsed}")
        else:
            self._echo(f"[Step] FAIL {title}{elapsed} — {exc_type.__name__}: {exc_val}")


_live_step_narrator = _LiveStepNarrator()
allure_plugin_manager.register(_live_step_narrator)

# We defer imports of core classes until fixtures run, to ensure proper environment variables are loaded first.

def pytest_addoption(parser):
    """Register custom command-line options for environment switching."""
    parser.addoption(
        "--env",
        action="store",
        default="qa",
        help="Environment to run tests against: qa, uat, prod"
    )
    parser.addoption(
        "--indices",
        action="store",
        default=None,
        help="Comma-separated list of test case indices or ranges to execute (e.g., 1,3,5-10)"
    )
    parser.addoption(
        "--impacted-only",
        action="store_true",
        default=False,
        help=(
            "Smart Rerun: skip tests whose recorded dependency footprint (page-object modules "
            "and element_repository locator files) hasn't changed since the last recorded run. "
            "Tests with no footprint history yet are always run. See core/impact_analyzer.py."
        )
    )

def pytest_configure(config):
    """Configure environment variables and plugins before any tests run."""
    env_name = config.getoption("--env").lower()
    os.environ["EXECUTION_ENV"] = env_name

    # pain-point.md Gap 8: gives _LiveStepNarrator access to the CaptureManager plugin so its
    # step-narration prints can briefly suspend pytest's fd-level stdout capture and actually
    # reach the terminal live, for passing steps too, not just ones a test happens to fail on.
    _live_step_narrator._pytest_config = config
    
    # Pre-create logs and reports directory if they do not exist
    Path("logs").mkdir(exist_ok=True)
    Path("reports").mkdir(exist_ok=True)
    Path("artifacts").mkdir(exist_ok=True)
    Path("artifacts/screenshots").mkdir(exist_ok=True)
    Path("artifacts/videos").mkdir(exist_ok=True)
    Path("artifacts/traces").mkdir(exist_ok=True)

    # Centralize retry configuration from YAML config
    from core.config_manager import ConfigManager
    retry_count = ConfigManager.get("retry_count", 0)
    retry_count = min(retry_count, 2) # Cap at max 2 as per coding standards
    if config.pluginmanager.hasplugin("rerunfailures") and retry_count > 0:
        config.option.reruns = retry_count
        print(f"\n[Config] Rerun failures plugin configured with {retry_count} retries (loaded from YAML, capped at 2).")


    # Configure parallel execution workers from config (pytest-xdist)
    parallel_workers = ConfigManager.get("parallel_workers")
    if parallel_workers and config.pluginmanager.hasplugin("xdist"):
        if config.option.numprocesses is None:
            config.option.numprocesses = int(parallel_workers)
            print(f"[Config] Parallel execution configured with {parallel_workers} workers.")

@pytest.fixture(scope="session")
def browser_context_args(browser_context_args):
    """Injects stealth browser context headers and options to prevent anti-bot traffic blocks."""
    tz = ConfigManager.get("browser_profile.timezone_id") or os.environ.get("TZ") or "UTC"
    loc = ConfigManager.get("browser_profile.locale") or os.environ.get("LANG", "en-US").split(".")[0].replace("_", "-") or "en-US"
    
    site_name = ConfigManager.get("site", "default")
    from core.session_manager import SessionManager
    state_path = SessionManager.get_fresh_state_path(site_name)
    extra_args = {}
    if state_path and Path(state_path).exists():
        extra_args["storage_state"] = state_path

    return {
        **browser_context_args,
        **extra_args,
        "user_agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        "viewport": {"width": 1440, "height": 900},
        "device_scale_factor": 1,
        "is_mobile": False,
        "has_touch": False,
        "locale": loc,
        "timezone_id": tz,
        "extra_http_headers": {
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            "Sec-Ch-Ua": '"Not/A)Brand";v="8", "Chromium";v="126", "Google Chrome";v="126"',
            "Sec-Ch-Ua-Mobile": "?0",
            "Sec-Ch-Ua-Platform": '"macOS"',
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
            "Upgrade-Insecure-Requests": "1",
        },
    }

@pytest.fixture(autouse=True)
def apply_stealth_init_script(page):
    """Injects JS init scripts to mask Playwright/automation signatures on page context."""
    try:
        page.context.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
            window.navigator.chrome = { runtime: {} };
            Object.defineProperty(navigator, 'languages', { get: () => ['en-US', 'en'] });
            Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3, 4, 5] });
        """)
    except Exception:
        pass
    yield


def pytest_collection_modifyitems(session, config, items):
    """Filters collected test items based on the --indices argument, then the --impacted-only
    Smart Rerun filter (see core/impact_analyzer.py)."""
    indices_arg = config.getoption("--indices")
    if indices_arg:
        selected_indices = set()
        for part in indices_arg.split(","):
            part = part.strip()
            if not part:
                continue
            if "-" in part:
                start, end = part.split("-")
                selected_indices.update(range(int(start), int(end) + 1))
            else:
                selected_indices.add(int(part))

        selected_items = []
        for idx, item in enumerate(items, start=1):
            if idx in selected_indices:
                selected_items.append(item)

        deselected_items = [item for item in items if item not in selected_items]
        items[:] = selected_items
        if deselected_items:
            config.hook.pytest_deselected(items=deselected_items)

    if config.getoption("--impacted-only"):
        from core.impact_analyzer import ImpactAnalyzer
        from core.logger_manager import LoggerManager
        logger = LoggerManager.get_logger("impact_analyzer")

        analysis = ImpactAnalyzer.compute_impacted_tests()
        if not analysis["has_baseline"]:
            logger.info(f"[Smart Rerun] {analysis['reason']}")
        else:
            known_tests = analysis["known_tests"]
            impacted_tests = analysis["impacted_tests"]
            kept_items = [
                item for item in items
                if item.nodeid not in known_tests or item.nodeid in impacted_tests
            ]
            skipped_items = [item for item in items if item not in kept_items]
            items[:] = kept_items
            if skipped_items:
                config.hook.pytest_deselected(items=skipped_items)
            logger.info(
                f"[Smart Rerun] {analysis['reason']} "
                f"Running {len(kept_items)}/{len(kept_items) + len(skipped_items)} tests "
                f"({len(skipped_items)} skipped as unaffected by: {', '.join(analysis['changed_files']) or 'no changes'})."
            )

import time
_session_start_time = time.time()
_test_durations = {}
_rerun_counts = {}

_session_results = {
    "passed": [],
    "failed": [],
    "skipped": [],
    "deselected": []
}

# Network Intelligence: full observed traffic (not just failures) accumulated across every
# test in the session, summarized into artifacts/network_intelligence/ at session end.
_network_intelligence_log = []

# Smart Rerun: each test's recorded dependency footprint (page-object modules + element_repository
# files it loaded), harvested from page.context.dependency_files in the `page` fixture teardown
# and persisted at session end via core.impact_analyzer.ImpactAnalyzer.
_test_dependency_log = {}

def pytest_deselected(items):
    for item in items:
        _session_results["deselected"].append(item.nodeid)

def pytest_runtest_logreport(report):
    if report.when == "call":
        _test_durations[report.nodeid] = getattr(report, "duration", 0.0)
        # Check if it was a rerun failure/retry
        if getattr(report, "keywords", {}).get("rerun"):
            _rerun_counts[report.nodeid] = _rerun_counts.get(report.nodeid, 0) + 1

        if report.passed:
            _session_results["passed"].append(report.nodeid)
        elif report.failed:
            _session_results["failed"].append(report.nodeid)
        elif report.skipped:
            _session_results["skipped"].append((report.nodeid, report.longreprtext if hasattr(report, "longreprtext") else "Skipped"))
    elif report.when == "setup" and report.skipped:
        _session_results["skipped"].append((report.nodeid, report.longreprtext if hasattr(report, "longreprtext") else "Skipped"))

def pytest_sessionfinish(session, exitstatus):
    import json
    from pathlib import Path

    # Generate Allure environment properties. Was previously a second, identically-named
    # pytest_sessionfinish hook that Python silently shadowed at module load — merged in here
    # so it actually runs.
    alluredir = session.config.getoption("--alluredir")
    if alluredir:
        from core.config_manager import ConfigManager
        from core.report_manager import ReportManager
        properties = {
            "Environment": ConfigManager.get("environment", "qa"),
            "BaseUrl": ConfigManager.get("base_url", ""),
            "Browser": ConfigManager.get("browser", "chromium"),
            "Headless": str(ConfigManager.get("headless", True)),
            "ParallelWorkers": str(ConfigManager.get("parallel_workers", 1)),
            "RetryCount": str(ConfigManager.get("retry_count", 0)),
        }
        try:
            ReportManager.update_environment_properties(properties, alluredir)
        except Exception as e:
            print(f"Failed to write environment properties: {e}")

    passed_cnt = len(set(_session_results["passed"]))
    failed_cnt = len(set(_session_results["failed"]))
    
    skipped_dict = {}
    for nodeid, reason in _session_results["skipped"]:
        skipped_dict[nodeid] = reason
    skipped_cnt = len(skipped_dict)
    
    deselected_cnt = len(set(_session_results["deselected"]))
    total_cnt = passed_cnt + failed_cnt + skipped_cnt
    
    session_duration = round(time.time() - _session_start_time, 2)
    
    # Calculate slowest tests
    slowest = sorted(_test_durations.items(), key=lambda x: x[1], reverse=True)[:3]
    slowest_formatted = [f"  • {node.split('::')[-1]}: {dur:.2f}s" for node, dur in slowest]
    if not slowest_formatted:
        slowest_formatted = ["  • None"]
    slowest_str = "\n".join(slowest_formatted)
        
    # Calculate flaky tests
    flaky_cnt = len(_rerun_counts)
    flaky_list = [f"  • {node.split('::')[-1]} (Retries: {cnt})" for node, cnt in _rerun_counts.items()]
    if not flaky_list:
        flaky_list = ["  • None"]
    flaky_str = "\n".join(flaky_list)
        
    # Read collected artifact counts
    screenshots_dir = Path("artifacts/screenshots")
    videos_dir = Path("artifacts/videos")
    traces_dir = Path("artifacts/traces")
    
    screenshot_files = list(screenshots_dir.glob("*.png")) if screenshots_dir.exists() else []
    video_files = list(videos_dir.glob("*.webm")) if videos_dir.exists() else []
    trace_files = list(traces_dir.glob("*.zip")) if traces_dir.exists() else []
    
    # Open defects / density
    defects_dir = Path("artifacts/defects/open")
    defect_count = len(list(defects_dir.glob("DF_*"))) if defects_dir.exists() else 0
    defect_density = round(defect_count / max(total_cnt, 1), 2)
    
    deselection_explanation = "No tests were deselected."
    if deselected_cnt > 0:
        deselection_explanation = (
            f"Pytest filtered out {deselected_cnt} test cases because of CLI options/markers (e.g. -m ui alone, "
            f"leaving other layers like API and Performance tests unexecuted to target browser testing)."
        )

    # Historical flaky-test detection: distinct from the in-session "Retries" above, which only
    # sees a test rerun within *this* session (and can't tell "flaky" apart from "always broken").
    # This tracks pass/fail outcomes across every recorded run and only flags a test once it has
    # actually both passed and failed historically.
    from core.flaky_test_detector import FlakyTestDetector
    flaky_report = FlakyTestDetector.record_session_results(
        passed=list(set(_session_results["passed"])),
        failed=list(set(_session_results["failed"])),
        skipped=list(skipped_dict.keys()),
        reruns=_rerun_counts,
    )
    FlakyTestDetector.write_report(flaky_report, Path("artifacts"))

    # Network Intelligence: summarize all traffic observed this session into a grouped,
    # auto-generated "observed API documentation" artifact.
    endpoints_observed = 0
    try:
        from core.network_intelligence import NetworkIntelligenceEngine
        ni_summary = NetworkIntelligenceEngine.summarize(_network_intelligence_log)
        endpoints_observed = len(ni_summary["endpoints"])
        NetworkIntelligenceEngine.write_artifacts(_network_intelligence_log, Path("artifacts/network_intelligence"))
    except Exception as e:
        print(f"[Network Intelligence] Failed to summarize session traffic: {e}")

    # Smart Rerun: persist this session's dependency footprints (merged with existing history for
    # any test not collected this session) and refresh the content-hash baseline used by the next
    # --impacted-only run. Runs every session, not just --impacted-only ones, so the baseline
    # always reflects the latest known-good state.
    dependency_footprints_recorded = len(_test_dependency_log)
    try:
        from core.impact_analyzer import ImpactAnalyzer
        ImpactAnalyzer.merge_dependency_map(_test_dependency_log)
        ImpactAnalyzer.refresh_baseline()
    except Exception as e:
        print(f"[Smart Rerun] Failed to persist dependency footprint / refresh baseline: {e}")

    historical_flaky = flaky_report.get("flaky_tests", [])
    if historical_flaky:
        historical_flaky_str = "\n".join(
            f"  • {f['test'].split('::')[-1]}: {f['passed']}P/{f['failed']}F across {f['runs_considered']} runs "
            f"(flake rate {f['flake_rate'] * 100:.0f}%)"
            for f in historical_flaky[:5]
        )
    else:
        historical_flaky_str = "  • None detected yet (builds up across runs — see artifacts/flaky_tests_report.md)"

    dashboard = f"""
================================================================================
🚀 INTELLIGENT AUTOMATION PLATFORM - EXECUTION SUMMARY DASHBOARD
================================================================================
📊 Test Metrics:
  • Total Executed : {total_cnt}
  • Passed         : {passed_cnt}
  • Failed         : {failed_cnt}
  • Skipped        : {skipped_cnt}
  • Deselected     : {deselected_cnt} (Not Executed)
  • Session Time   : {session_duration}s
  • Defect Density : {defect_density} (Open defects per executed test)

⏱️ Slowest Tests:
{slowest_str}

🔄 Flaky Tests & Retries — this session ({flaky_cnt} total):
{flaky_str}

📈 Flaky Tests — across recorded history ({len(historical_flaky)} total):
{historical_flaky_str}

📁 Collected Artifact Evidences:
  • Screenshots    : {len(screenshot_files)} files captured
  • Videos         : {len(video_files)} recorded
  • Traces         : {len(trace_files)} zip bundles

🌐 Network Intelligence:
  • Distinct endpoints observed : {endpoints_observed}
  • Report saved to             : artifacts/network_intelligence/observed_api_documentation.md

🎯 Smart Rerun:
  • Dependency footprints recorded this session : {dependency_footprints_recorded}
  • Baseline file                                : execution/dependency_hashes.json
  • Run with --impacted-only to skip tests unaffected by changes since the last run.

🔍 Deselection Explanation:
  {deselection_explanation}

🛡️ Business Constraints / Gates Intercepted:
"""
    if skipped_dict:
        for node, reason in skipped_dict.items():
            clean_name = node.split("::")[-1]
            dashboard += f"  • {clean_name}: {reason.splitlines()[-1] if reason else 'Skipped'}\n"
    else:
        dashboard += "  • None\n"
        
    dashboard += f"""
💡 Execution Diagnostics:
  • Detailed Replay Bundles saved in: execution/
  • Allure HTML Report properties compiled.
================================================================================
"""
    print(dashboard)
    
    summary_md_path = Path("execution/execution_summary.md")
    summary_json_path = Path("execution/execution_summary.json")
    summary_md_path.parent.mkdir(exist_ok=True)
    
    with open(summary_md_path, "w", encoding="utf-8") as f:
        f.write(dashboard)
        
    summary_data = {
        "metrics": {
            "total": total_cnt,
            "passed": passed_cnt,
            "failed": failed_cnt,
            "skipped": skipped_cnt,
            "deselected": deselected_cnt,
            "duration_seconds": session_duration,
            "flaky_tests_count": flaky_cnt,
            "historical_flaky_tests_count": len(historical_flaky),
            "defect_density": defect_density
        },
        "slowest_tests": [{"test": node, "duration": dur} for node, dur in slowest],
        "flaky_tests": [{"test": node, "retries": cnt} for node, cnt in _rerun_counts.items()],
        "historical_flaky_tests": historical_flaky,
        "artifacts_collected": {
            "screenshots_count": len(screenshot_files),
            "videos_count": len(video_files),
            "traces_count": len(trace_files)
        },
        "deselection_reason": deselection_explanation,
        "skips": [{"test": node.split("::")[-1], "reason": reason} for node, reason in skipped_dict.items()]
    }
    with open(summary_json_path, "w", encoding="utf-8") as f:
        json.dump(summary_data, f, indent=2)

@pytest.hookimpl(tryfirst=True, hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """Hook to capture the test execution result for fixtures to use during teardown."""
    outcome = yield
    rep = outcome.get_result()
    setattr(item, "rep_" + rep.when, rep)

    if rep.when == "call" and rep.failed:
        setattr(item, "rep_exc", call.excinfo.value if hasattr(call, "excinfo") and call.excinfo else None)

        # pain-point.md Gap 5: pytest's own default reporting model only prints the full
        # exception/traceback in a single batched "FAILURES" section at the very end of the
        # session — with many failures compounded by reruns and a 60s pause-on-failure delay
        # (config/qa.yaml), that point can be a very long time away, so a developer watching live
        # sees only terse FAILED/RERUN lines with zero diagnostic detail. Print the real failure
        # immediately, per-test, the moment it happens. Deliberately a plain print(), not
        # LoggerManager.get_logger(...): that factory only attaches a console handler to a given
        # logger name if it's the *first* thing to instantiate that name, gated on
        # PYTEST_CURRENT_TEST not being set yet — a logger first created inside this hook (which
        # only ever fires *during* live test execution, when that env var is already set) never
        # gets a console handler and silently only reaches logs/execution.log, never the terminal
        # a developer is actually watching (confirmed live: the file-handler entry was there, the
        # console output wasn't). print() sidesteps that entirely — matching how every other
        # must-always-be-visible message in this codebase already does it (e.g. "[RCA Engine]",
        # "[Health Review]"). Complements, doesn't replace, pytest's own end-of-session report.
        try:
            exc = call.excinfo
            print(
                f"\n[Live Failure] {item.nodeid}\n"
                f"  Exception: {exc.typename if exc else 'Unknown'}: {exc.value if exc else rep.longrepr}\n"
                f"  Failing line: {exc.traceback[-1] if exc and exc.traceback else 'N/A'}\n"
                f"{rep.longreprtext}\n"
            )
        except Exception as log_err:
            print(f"[Live Failure Logging Error] Failed to log immediate failure detail: {log_err}")

        try:
            from core.defect_manager import DefectManager
            DefectManager.process_failure(item, call, rep)
        except Exception as e:
            print(f"[Defect Manager Error] Failed to process failure: {e}")


@pytest.fixture(scope="session")
def env_name():
    """Returns the name of the execution environment."""
    return os.environ.get("EXECUTION_ENV", "qa")

@pytest.fixture(scope="session", autouse=True)
def run_mock_server():
    """Session fixture to automatically start/stop the local mock API server in mock mode."""
    from core.config_manager import ConfigManager
    api_mode = ConfigManager.get("api_mode", "real")
    if api_mode == "mock":
        from api.mock_server import start_mock_server, stop_mock_server
        start_mock_server()
        yield
        stop_mock_server()
    else:
        yield

@pytest.fixture(scope="session")
def browser_manager():
    """Session fixture to initialize and manage Playwright browser instances."""
    from core.browser_manager import BrowserManager
    from core.logger_manager import LoggerManager
    
    logger = LoggerManager.get_logger("pytest_session")
    logger.info("Initializing BrowserManager for the test session...")
    
    bm = BrowserManager()
    bm.start_playwright()
    yield bm
    
    logger.info("Closing BrowserManager and stopping Playwright...")
    bm.stop_playwright()

@pytest.fixture(scope="function")
def browser_context(browser_manager, request):
    """Function fixture that yields a new browser context with dynamic execution replay tracking."""
    from core.logger_manager import LoggerManager
    from core.config_manager import ConfigManager
    import datetime
    import json
    logger = LoggerManager.get_logger("pytest_context")
    
    # 1. Initialize diagnostic run directory
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = Path("execution") / f"run_{request.node.name}_{timestamp}"
    run_dir.mkdir(parents=True, exist_ok=True)
    request.node.run_dir = run_dir
    
    video_dir = run_dir / "video"
    video_dir.mkdir(exist_ok=True)
    har_path = run_dir / "network.har"

    # Browser Profile reuse, in priority order:
    # 1. A per-site profile captured by Stage 2's environment fallback workflow (see
    #    core/environment_fallback_manager.py / core/browser_profile_manager.py) — the complete
    #    browser profile (cookies, localStorage, IndexedDB, disk cache) for the active site, so
    #    execution behaves like the same returning browser without any extra opt-in.
    # 2. The legacy global Persistent Browser Profile opt-in (browser_profile.persistent), a
    #    single shared user_data_dir not scoped to a specific site.
    # 3. The original behavior: a fresh context, optionally restoring a saved storage_state.
    site_name = ConfigManager.get("site", "default")
    from core.browser_profile_manager import BrowserProfileManager
    if BrowserProfileManager.has_profile(site_name):
        user_data_dir = str(BrowserProfileManager.profile_dir(site_name))
        logger.info(f"Creating persistent browser context for replay directory: {run_dir} (stored profile for site '{site_name}': {user_data_dir})...")
        context = browser_manager.create_persistent_context(user_data_dir, record_video_dir=video_dir, record_har_path=har_path)
    elif ConfigManager.get("browser_profile.persistent", False):
        user_data_dir = ConfigManager.get("browser_profile.user_data_dir", ".browser_profile")
        logger.info(f"Creating persistent browser context for replay directory: {run_dir} (profile: {user_data_dir})...")
        context = browser_manager.create_persistent_context(user_data_dir, record_video_dir=video_dir, record_har_path=har_path)
    else:
        from core.session_manager import SessionManager
        saved_state = SessionManager.get_fresh_state_path("default")
        logger.info(f"Creating browser context for replay directory: {run_dir}...")
        context = browser_manager.create_context(record_video_dir=video_dir, record_har_path=har_path, storage_state=saved_state)
    
    # Enable context action logging
    context.action_log = []
    # Transient before/after action screenshots recorded here get deleted on a passing test
    # (Screenshot Lifecycle Management) — see teardown below.
    context.screenshot_log = []

    # Start tracing
    logger.info("Starting Playwright trace recording...")
    context.tracing.start(screenshots=True, snapshots=True, sources=True)
        
    yield context
    
    # Teardown logic
    failed = False
    if hasattr(request.node, "rep_call"):
        failed = request.node.rep_call.failed
        
    # Save trace archive
    trace_zip_path = run_dir / "playwright_trace.zip"
    context.tracing.stop(path=str(trace_zip_path))
    logger.info(f"Trace archive saved: {trace_zip_path}")
    # pain-point.md Gap 5 (changes2.md follow-up) — see the matching screenshot correlation in
    # the `page` fixture's teardown above for why this can't be part of the immediate
    # exception/traceback print (the trace file doesn't exist until this point).
    if failed:
        print(f"[Live Failure] {request.node.nodeid}\n  Trace: {trace_zip_path}")
    try:
        allure.attach.file(
            str(trace_zip_path),
            name="Playwright Trace",
            attachment_type=AttachmentType.ZIP
        )
    except Exception as e:
        logger.warning(f"Failed to attach trace to Allure: {e}")

    # Screenshot Lifecycle Management: transient before/after action screenshots are only
    # useful for debugging a failing run. Allure already has its own copy (attach.file() copies
    # bytes at capture time, not a live reference), so it's safe to delete the originals here
    # once the test has passed.
    if not failed:
        for shot_path in getattr(context, "screenshot_log", []):
            try:
                Path(shot_path).unlink(missing_ok=True)
            except Exception as e:
                logger.debug(f"Failed to delete transient screenshot '{shot_path}': {e}")

    logger.info("Closing browser context...")
    context.close()

    # Deferred defect evidence: trace.zip is finalized above, and video is only guaranteed
    # finalized to disk once the context closes (Playwright docs) — both happen too late for
    # core/defect_manager.py's EvidenceCollectionEngine.collect() to copy them synchronously
    # (that runs during the pytest "call" phase report, before this teardown). If a defect was
    # just created for this test, retroactively attach the now-real files.
    pending_defect_dir = getattr(request.node, "pending_defect_dir", None)
    if pending_defect_dir:
        try:
            from core.defect_manager import DefectManager
            file_updates = {"trace": trace_zip_path, "har": har_path}
            video_path_str = getattr(request.node, "video_path", None)
            if video_path_str:
                file_updates["video"] = Path(video_path_str)
            DefectManager.attach_deferred_evidence(Path(pending_defect_dir), file_updates)
        except Exception as e:
            logger.warning(f"Failed to attach deferred defect evidence: {e}")

    # Save Action logs & Timeline JSON
    action_log_path = run_dir / "action_log.json"
    timeline_path = run_dir / "timeline.json"
    
    with open(action_log_path, "w", encoding="utf-8") as f:
        json.dump(context.action_log, f, indent=2)
    
    timeline_data = {
        "test_name": request.node.name,
        "timestamp": timestamp,
        "status": "FAILED" if failed else "PASSED",
        "actions_count": len(context.action_log),
        "timeline": [
            {
                "time": act["timestamp"],
                "event": f"{act['action'].upper()}: {act['element']}",
                "status": act["status"]
            }
            for act in context.action_log
        ]
    }
    with open(timeline_path, "w", encoding="utf-8") as f:
        json.dump(timeline_data, f, indent=2)
        
    logger.info(f"Action log and timeline saved to: {run_dir}")

@pytest.fixture(scope="function")
def page(browser_context, request):
    """Function fixture that yields a new page within the browser context and handles screenshots."""
    import json
    from core.logger_manager import LoggerManager
    from core.config_manager import ConfigManager
    logger = LoggerManager.get_logger("pytest_page")
    
    logger.info("Opening a new page...")
    page = browser_context.new_page()

    # Playwright pre-assigns the video's eventual filesystem path as soon as the page is
    # created (recording isn't flushed/finalized until the context closes, but the path string
    # itself is available immediately) — stash it now so defect evidence can reference the real
    # path instead of just the containing directory.
    try:
        if page.video:
            request.node.video_path = str(page.video.path())
    except Exception:
        pass

    # Automatic Verification: capture console messages, uncaught JS errors, and response
    # status codes as they happen, so failures have real console/network evidence attached
    # (core/defect_manager.py's EvidenceCollectionEngine reads these back) instead of an
    # always-empty console_logs list.
    page.context.console_logs = []
    page.context.js_errors = []
    page.context.network_logs = []

    def _on_console(msg):
        try:
            page.context.console_logs.append({"type": msg.type, "text": msg.text})
        except Exception:
            pass

    def _on_pageerror(exc):
        try:
            page.context.js_errors.append(str(exc))
        except Exception:
            pass

    def _on_response(response):
        try:
            from core.network_intelligence import NetworkIntelligenceEngine
            entry = NetworkIntelligenceEngine.build_entry(response)
            page.context.network_logs.append(entry)
        except Exception:
            pass

    page.on("console", _on_console)
    page.on("pageerror", _on_pageerror)
    page.on("response", _on_response)

    yield page

    # Handle failure/post-execution screenshot moving into execution folder
    failed = False
    if hasattr(request.node, "rep_call"):
        failed = request.node.rep_call.failed

    run_dir = getattr(request.node, "run_dir", None)
    if run_dir:
        try:
            failed_requests = [n for n in page.context.network_logs if n.get("status", 200) >= 400]
            with open(run_dir / "verification_logs.json", "w", encoding="utf-8") as f:
                json.dump({
                    "console_logs": page.context.console_logs,
                    "js_errors": page.context.js_errors,
                    "network_logs_failed": failed_requests,
                }, f, indent=2)
        except Exception as e:
            logger.warning(f"Failed to save verification logs: {e}")

        try:
            _network_intelligence_log.extend(page.context.network_logs)
        except Exception:
            pass

        # Smart Rerun: record this test's dependency footprint (see BasePage._record_dependency_files
        # and core/impact_analyzer.py). Best-effort — a test that never instantiated a BasePage
        # subclass (e.g. a pure-navigation smoke check) simply has an empty footprint.
        try:
            root_dir = Path(__file__).parent.absolute()
            script_rel = str(Path(str(request.node.fspath)).resolve().relative_to(root_dir))
            dependency_files = sorted(getattr(page.context, "dependency_files", set()))
            _test_dependency_log[request.node.nodeid] = {
                "script": script_rel,
                "dependency_files": dependency_files,
            }
        except Exception as e:
            logger.debug(f"Failed to record Smart Rerun dependency footprint: {e}")

        screenshot_dir = run_dir / "screenshots"
        screenshot_dir.mkdir(exist_ok=True)
        
        # Take page screenshot
        status_str = "Failure" if failed else "Success"
        screenshot_path = screenshot_dir / f"final_state_{status_str}.png"
        try:
            page.screenshot(path=str(screenshot_path))
            logger.info(f"Execution screenshot saved to: {screenshot_path}")
            # pain-point.md Gap 5 (changes2.md follow-up): screenshot/trace paths weren't part of
            # the live failure output — they can't be, since both are only written during fixture
            # teardown, which runs *after* pytest_runtest_makereport's immediate exception/
            # traceback print. Correlate them here instead, printed the moment each becomes
            # available, using the same "[Live Failure]" prefix and node ID so a developer scanning
            # the console can visually tie this back to the earlier immediate failure block for
            # the same test — still within that test's own output, not deferred to session end.
            if failed:
                print(f"[Live Failure] {request.node.nodeid}\n  Screenshot: {screenshot_path}")
        except Exception as e:
            logger.warning(f"Failed to capture final execution screenshot: {e}")
            
    if failed:
        from core.defect_classifier import DefectClassifier
        import json
        exc_obj = getattr(request.node, "rep_exc", None)
        element_name = "unknown"
        locator_str = ""
        if hasattr(browser_context, "action_log") and browser_context.action_log:
            failed_actions = [a for a in browser_context.action_log if a["status"] == "FAILED"]
            if failed_actions:
                element_name = failed_actions[-1]["element"]
                locator_str = failed_actions[-1]["locator"]
        
        try:
            analysis = DefectClassifier.classify(
                exc_obj or Exception("Unknown error"), 
                element_name, 
                locator_str, 
                page
            )
            analysis_path = run_dir / "defect_analysis.json" if run_dir else None
            if analysis_path:
                with open(analysis_path, "w", encoding="utf-8") as f:
                    json.dump(analysis, f, indent=2)
            logger.error(f"[Defect Classifier] Category: {analysis['category']} | Confidence: {analysis['confidence']*100}%")
            logger.error(f"[Defect Classifier] Cause: {analysis['cause']}")
            logger.error(f"[Defect Classifier] Suggested Fix: {analysis['fix']}")
        except Exception as classify_err:
            logger.warning(f"Failed to classify defect: {classify_err}")

        # Pause on failure if configured for visual inspection — skipped in debug mode
        # (orchestrator.py execute --debug, pain-point.md Gap 5), since debug mode's whole point
        # is to reach and report the first failure as fast as possible, not add a 60s wait to it.
        pause_on_fail = ConfigManager.get("execution.pause_on_failure", False) and not os.environ.get("QA_DEBUG_MODE")
        if pause_on_fail:
            logger.warning(f"[Pause on Failure] Test '{request.node.name}' failed. Pausing page for 60 seconds of visual inspection...")
            try:
                page.wait_for_timeout(60000)
            except Exception:
                pass

    logger.info("Closing page...")
    page.close()

@pytest.fixture(scope="function")
def api_context(browser_manager):
    """Function fixture for Playwright APIRequestContext."""
    from core.logger_manager import LoggerManager
    logger = LoggerManager.get_logger("pytest_api")
    
    logger.info("Creating a new APIRequestContext...")
    api_ctx = browser_manager.create_api_context()
    yield api_ctx
    
    logger.info("Disposing APIRequestContext...")
    api_ctx.dispose()
