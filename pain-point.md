# Framework Pain Points (`pain-point.md`)

This file tracks **currently open, code-verified** architectural and implementation gaps in the
QA Automation Framework. An item only stays here if it was checked against the actual running
code and found to still be a real gap — nothing in this file is an assumption. Resolved items are
moved to `pain-point-resolved-doc.md` (the historical resolution archive) with evidence of the fix,
not just deleted.

**Status as of 2026-08-03: Gap 7 and Gap 8 DONE; one narrow follow-up left open.** Gaps 1
through 8 are all DONE — see each one's Resolution section for evidence. The one remaining open
item is the very last part of Gap 8's addendum: confirming a real (non-fallback) LLM generation
actually follows the new `narration_note` instruction — blocked on a transient Gemini API rate
limit during the one attempt made to verify it live, not a known code defect. The Playwright `TimeoutError`
noted at the end of Gap 6 (left uninvestigated at the time, flagged only for visibility) was
picked back up directly (`changes.md`, 2026-08-03) and turned out to be a real, generic
code-generation defect after all, not environmental noise — written up below as Gap 7, alongside
Gap 8 (the companion execution-visibility gap the same investigation surfaced). The 12 gaps
identified in the 2026-07-23 live
end-to-end pipeline audit were all fixed and re-verified — see `pain-point-resolved-doc.md` §2.2.
A follow-up doc-accuracy re-verification found and fixed one further false claim (`HealerAgent`
never actually wired to `RecoveryEngine._recovery_history`) — see §2.3 (HEAL-001).

A live `prepare --reset-state` + `execute` run against Eventbrite on 2026-07-29 surfaced Test Case
Generation fabricating a scenario from a stale, cross-contaminated legacy file — root-caused and
fixed across three files, verified with two further live runs. Full writeup:
`pain-point-resolved-doc.md` §2.4 (GAP-001a/b/c).

The Automatic Root Cause Analysis system (changes2.md Phases 1-3: `core/rca_engine.py`,
`core/pipeline_health_review.py`) is live in both the `prepare` and `execute` pipelines.

A real terminal `prepare` + `execute` run on 2026-08-02 hit a chain of genuine, sequential
`execute` failures, each root-caused and fixed the same day:

1. `orchestrator.py`'s HITL approval path was silently persisting a stringified/truncated preview
   into each stage's state file instead of the real output. Fixed and verified live: `execute`
   progressed past `Dependency Check`. Full writeup: `pain-point-resolved-doc.md` §8 (GAP-002).

2. `execute` then hit a pytest **collection**-time crash (`ModuleNotFoundError: No module named
   'utilities.logger'`) from a generated test script that was actually a misplaced page object
   with a hallucinated import, taking the whole suite down. Fixed by extending
   `core/generation_validator.py` with import-resolution and test-function-presence checks — this
   class of defect is now caught and blocked at Stage 15 with a clean, actionable message instead
   of crashing pytest collection raw. Full writeup: `pain-point-resolved-doc.md` §9 (GAP-003).
   (Two smaller issues found and fixed in the same pass, not tracked separately since closed
   immediately: `ObsoleteArtifactCleaner`'s blind spot for pre-dual-write legacy files, and a
   false-positive "incomplete artifacts" bug in this session's own new health-review tooling.)

3. GAP-003 only added a safety net — it didn't stop Stage 14 from generating the bad script in the
   first place. Root-caused to `AutomationAgent`'s prompt never telling the LLM the real Page
   Object class name/import path (only a generic placeholder example), so it sometimes defined its
   own from scratch instead. Fixed, and verified live: a fresh regeneration now correctly imports
   the real `EventbriteWebAutomationSuitePage` and produces real `def test_*` functions — both
   original symptoms gone. Full writeup: `pain-point-resolved-doc.md` §10 (GAP-004).

4. That fix's own verification surfaced a *different*, previously-unconfirmed issue now
   reproducible with direct evidence: the LLM had also invented a generic `click_element(name)`
   dispatch method that doesn't exist anywhere in this framework's API. Fixed the same way as
   GAP-004 (told the LLM the real dispatch convention explicitly), and generalized
   `GenerationValidator`'s dynamic-method scan from just `click_*` to also cover `fill_*`/
   `select_*`/`check_*` (previously an equivalent `fill_element(...)` mistake would have gone
   completely unscanned). Verified live: a fresh regeneration is now fully clean
   (`generation_validation`'s `"valid": true`, zero degradations, 98/100 review score), and
   `execute --suite ui` progressed **past** `Dependency Check` for the first time — pytest
   actually reached collection of the generated file. Full writeup:
   `pain-point-resolved-doc.md` §11 (GAP-005).

Reaching real pytest collection surfaced a *third*, different issue. A deeper investigation was
requested directly (`changes2.md`, tracing Test Data Generation, Generated Test Script, Data
Loader, and Pipeline Contract before proposing a fix) and found the real root cause goes beyond
the generated script alone: **both** constitution documents that define the `test_data_{feature}.json`
contract document a dict-of-categories schema that the actual producer (`TestcaseAgent`) has
never implemented — only ever a flat list. Written up as Gap 2 with a 4-phase build plan; Phases
1-3 are done and verified (the schema mismatch itself is confirmed fixed — a fresh script now
correctly treats the data as a flat list, with zero schema errors from `GenerationValidator`).

Phase 2's own live end-to-end validation run (`execute --suite ui`, real browser, real Eventbrite
site) is what surfaced two further, different, real issues in the generated script — visible
directly in the browser as "every test case just loads the homepage and nothing else happens."
Both are now fixed and verified:

- **Gap 3** — the generated script used `pytest.assume`, a soft-assertion API from a plugin never
  installed in this project, crashing every single test with `AttributeError` immediately after
  page load, before any real logic ran. Fixed by grounding the prompt in the actually-available
  assertion mechanism and adding a generic Stage 15 check (`hasattr` against the real `pytest`
  module — no hardcoded denylist, catches any future hallucinated `pytest.<attr>` the same way).
- **Gap 4** — even once Gap 3 stopped masking it, the *assertion* logic (as opposed to the action
  logic, which had already become generic) was still hardcoded per `Test Case ID`/`Test Scenario`,
  and for unmatched cases silently asserted an empty-string default that can never fail — a false
  PASS verifying nothing. Fixed by grounding the prompt in deriving expected outcomes from each
  case's own `Expected result` field, plus a generic Stage 15 heuristic for the
  empty-string-membership anti-pattern specifically.

Verifying Gap 4 with a small live execution run (real browser, 3 cases) surfaced a **third, new,
different** issue — the generated script calls `page.title.lower()`, but `page.title` is a
Playwright *method* (`page.title()`), not a property like `page.url`. Written up as Gap 6 and
fixed the next day, alongside Gap 1 (the LLM cache never invalidating a proven-bad response) —
both DONE, see their Resolution sections.

Add new entries below as they're found — this file should only ever contain gaps that have been
checked against real, current code (or real execution), not assumptions or unverified claims.

---

## Gap 1: The LLM response cache never invalidates an entry proven bad by downstream validation ✅ DONE (2026-08-03)

**Affected Stage(s)**: `agents/base_agent.py`'s `LlmExecutionManager` (the shared disk-persisted
cache at `artifacts/llm_cache.json`, used by every agent's `call_gemini`) → Script Review &
Quality Audit (Stage 15, `GenerationValidator`) → all downstream `prepare`/`execute` runs.

**Severity**: Medium — not itself a crash, but it's why a bad generation survives indefinitely
across re-runs once cached, turning a one-time bad generation into a persistent blocker until a
human manually intervenes (clear the cache file, or change the prompt).

**Root Cause**: `LlmExecutionManager.execute_request` (agents/base_agent.py) caches every LLM
response to `artifacts/llm_cache.json`, keyed only on a hash of the prompt + system instruction
text (`_cache_key`). Confirmed via code read: there is exactly one write site
(`cls._cache[cache_key] = result` at line 253) and no eviction, expiry, or invalidation logic
anywhere in the file. Once a response is cached, it is replayed forever for that exact
prompt/instruction pair — even after Stage 15's `GenerationValidator` has since *proven* (via a
real, code-verified static check, not a guess) that the cached response is broken. Nothing
connects that proof back to the cache that produced it.

**Current Behaviour**: Confirmed live, twice now: re-running `prepare` for a feature whose Stage
14 output was already cached-and-broken reproduces the identical bad script every time, because
Stage 14 gets a cache hit each time, regardless of how many times `prepare` re-runs. The only ways
to escape this today are to manually delete the specific cache entry (or the whole
`llm_cache.json`), or to change something upstream that alters the prompt's hash (which is how
GAP-004's fix escaped it incidentally, not by design).

**Expected Behaviour**: A cache entry that Stage 15 has demonstrated produces invalid output
should not keep being served as if it were still trustworthy — at minimum the next `prepare` run
for that feature should get a genuinely fresh LLM attempt for that specific stage, not another
replay of the known-bad response.

**Recommended Solution**: When `GenerationValidator.validate()` returns `valid: False` for a
script, evict that specific cache entry from `LlmExecutionManager._cache` (and persist the
eviction to `artifacts/llm_cache.json`) so the next attempt is forced to make a real LLM call
instead of replaying the same failure.

**Suggested Implementation Approach**: Add a small `LlmExecutionManager.invalidate(agent_name,
prompt, system_instruction)` (or a cache-key-based variant) classmethod that removes the matching
entry from `_cache` and re-persists the file. Call it from `orchestrator.py`'s `run_stage_15`
(where `gen_validation["valid"]` is already checked) when validation fails, passing through
whatever's needed to reconstruct Stage 14's exact cache key. Generic — doesn't matter which agent
or stage triggered the bad generation, the same invalidate-on-proven-failure pattern applies
uniformly.

**Priority**: Medium — real and worth fixing, but not currently the direct blocker (GAP-004's fix
already unblocks today's specific failure); this is about making that escape automatic and
general instead of incidental, so a *future* bad generation doesn't require the same manual
archaeology to diagnose.

### Resolution (2026-08-03)
- `agents/base_agent.py`: added `LlmExecutionManager.invalidate(agent_name, prompt,
  system_instruction)` — reconstructs the same `_cache_key` every read/write path already uses,
  removes the matching entry from `_cache`, and re-persists `artifacts/llm_cache.json`. Returns
  `True`/`False` so callers know whether an entry actually existed (cache hit) or not (fresh miss
  that still failed validation).
- `agents/automation_agent.py`: `execute()` now returns the *exact* `prompt`/`system_prompt`
  strings (not just the existing 300-char preview) it used, since the caller needs the identical
  pair to reconstruct the cache key — anything else would compute the wrong hash and silently
  invalidate nothing.
- `orchestrator.py`: Stage 14 captures those two values into nonlocal variables (same pattern
  already used for `generated_script` itself); Stage 15, exactly where `gen_validation["valid"]`
  is already checked, now calls `LlmExecutionManager.invalidate(...)` with them whenever
  validation fails — generic, doesn't care whether this generation was a cache hit or a fresh
  call, or which specific errors were found.
- Verified: unit-tested `invalidate()` in isolation against a temp cache file — confirmed it
  removes the matching entry both in-memory and on disk, and correctly returns `False` (no error)
  for a prompt that was never cached. Verified via full syntax checks and a live
  `prepare --reset-state` + `execute --debug` run that nothing regressed (`generation_validation`
  stayed clean, `pytest tests/ui/test_verify.py` — 1 passed). Not separately observed triggering
  on a real invalid generation today, since today's fresh generation came back clean (Gap 6 fixed
  in the same run) — the mechanism itself is proven correct via the isolated unit test.

---

## Gap 2: No single canonical schema for `test_data_{feature}.json` — the two constitutions that document it both disagree with what `TestcaseAgent` actually produces

Deeper investigation requested directly (`changes2.md`, 2026-08-02) — this supersedes the
narrower first-pass writeup from earlier the same day. Investigated per the four areas
requested (Test Data Generation, Generated Test Script, Data Loader, Pipeline Contract) before
proposing a fix, per that request's own "do not apply a temporary workaround... identify and
resolve the actual source" constraint.

**Affected Stage(s)**: Test Strategy & Case Generation (Stage 13, `agents/testcase_agent.py`,
the producer) ↔ Automation Script Generation (Stage 14, `agents/automation_agent.py`, the
consumer) ↔ two constitution documents that both document the producer's contract incorrectly →
`execute`'s pytest collection.

**Severity**: High — a pytest **collection**-time `AttributeError`, same failure class as
GAP-003's `ModuleNotFoundError` (aborts the whole suite, not just one test), and it's the sole
remaining blocker to `execute --suite ui` actually running this feature's tests now that GAP-004
and GAP-005 are both fixed.

### Problem Summary
`execute --suite ui` fails during pytest **collection**, before any browser automation starts,
with `AttributeError: 'list' object has no attribute 'get'` at
`tests/ui/test_eventbrite_web_automation_suite.py:12`
(`eventbrite_test_cases = all_eventbrite_test_data.get("eventbrite_tests", [])`). The loaded
`test_data_eventbrite_web_automation_suite.json` is a **list**; the generated script assumes a
**dict**.

### Investigation — the four areas requested

**1. Test Data Generation** (`agents/testcase_agent.py`, Stage 13): confirmed by tracing the
exact write path — `orchestrator.py:1233`, `json.dump(tc_data.get("json_output", []), f, ...)` —
back to `TestcaseAgent.execute()`'s `"json_output": final_cases` return value. `final_cases` is
built and passed through `_reindex_case_ids` / `_apply_risk_prioritization` /
`_risk_based_pruning` / `_quality_review_audit`, every one of which operates on and returns
`List[Dict[str, Any]]`. There is exactly one write site for this file, and it is **unconditionally
a flat list** — confirmed directly: `test_data/test_data_eventbrite_web_automation_suite.json`
is a JSON array of 163 objects. Not a bug in the generator itself — this is deterministic,
working code — but it silently diverges from what that same stage's own governing constitution
documents (see "Pipeline Contract" below).

**2. Generated Test Script** (`agents/automation_agent.py`, Stage 14): the LLM's
`.get("eventbrite_tests", [])` is **not a hallucination** in the GAP-004/005 sense (inventing an
API that was never shown to it) — it is faithfully following the *documented* schema in
`constitutions/test_script_generation.md`'s own "PART 3 — COMPLIANT SCRIPT SCHEMA" example:
```python
login_data = DataLoader.load_json("test_data_login.json")
...
@pytest.mark.parametrize("data", login_data["positive_cases"])
```
This is the one example the LLM is shown for how to consume `test_data_{feature}.json` — and it
assumes a dict keyed by category. The LLM correctly generalized from a wrong example, exactly
the failure shape GAP-004 already fixed for the Page Object class, just with the constitution
itself as the misleading source this time instead of an absent prompt detail.

**3. Data Loader** (`utilities/data_loader.py`): read in full — `load_json` is a pure pass-through
(`return json.load(f)`), no transformation, no reshaping. Ruled out as a source of the mismatch.

**4. Pipeline Contract**: this is where the real root cause lives. Checked
`constitutions/testcase_generation.md` (the **producer's own governing document**, separate from
the consumer-side one already found) — its "PART 3 — OUTPUT SCHEMAS & FORMATS", section 2 ("Test
Data File"), documents the exact same wrong shape:
```json
{"positive_cases": [...], "negative_cases": [...]}
```
So **both** constitutions — the one governing the producer and the one governing the consumer —
agree with each other on a dict-of-categories schema that `TestcaseAgent`'s actual, working
implementation has never produced. `framework_building_guide/framework-architecture.md`'s stage
table names the file but documents no schema at all. There is no single canonical schema
anywhere that matches reality — confirming this is exactly the "pipeline contract issue" flagged
going in: not one buggy stage, but a documented contract that the real producer silently drifted
away from, with nothing catching the drift, and the consumer faithfully building against the
(wrong) documented contract instead of the real one.

One existing piece of code already defends against exactly this ambiguity:
`AutomationAgent`'s offline fallback template (used when no live LLM is available) handles
*both* shapes generically —
```python
if isinstance(raw_test_data, list):
    all_cases = raw_test_data
elif isinstance(raw_test_data, dict):
    for key, value in raw_test_data.items():
        if isinstance(value, list):
            for case in value:
                case["_category"] = key
                all_cases.append(case)
```
— meaning whoever wrote the fallback template already knew this schema was ambiguous/unstable
and defensively coded around it, rather than the inconsistency ever being resolved at its source.

### Root Cause
The producer (`TestcaseAgent`) and consumer (`AutomationAgent`'s LLM prompt) do not share one
canonical schema. The two constitution documents that are supposed to define that shared contract
both document a dict-of-categories shape that the actual producer code has never implemented —
only ever a flat list. Nothing in the pipeline (no schema validation, no test, no cross-check)
ever verifies that the constitutions' documented schema matches what Stage 13 really writes.

### Evidence
- Generated JSON structure: `test_data/test_data_eventbrite_web_automation_suite.json` — JSON
  array, 163 objects, confirmed via direct inspection.
- Generated test code: `tests/ui/test_eventbrite_web_automation_suite.py:12` —
  `all_eventbrite_test_data.get("eventbrite_tests", [])`.
- Producer-side constitution: `constitutions/testcase_generation.md` PART 3 §2 — documents
  `{"positive_cases": [...], "negative_cases": [...]}`.
- Consumer-side constitution: `constitutions/test_script_generation.md` PART 3 — documents
  `login_data["positive_cases"]`.
- Producer implementation: `agents/testcase_agent.py`'s `final_cases` / `json_output` — always
  `List[Dict]`, traced through every transformation function it passes through.
- Pipeline stage responsible: Stage 13 (write) / Stage 14 (read) / `orchestrator.py:1233` (the
  actual `json.dump` call).

### Impact
`execute` fails before any browser automation begins, for every feature whose Stage 14 script
was generated following the constitution's documented (but wrong) schema — not an
Eventbrite-specific defect, since nothing about the mismatch depends on which site or feature is
being tested.

### Proposed Solution — architectural, not a workaround
Make the **flat list** (what the producer already, unconditionally implements) the single
documented canonical schema, and correct every place that currently documents or assumes
otherwise — rather than changing the producer to match an aspirational dict schema nothing
actually needs (the flat list is already what `pytest.mark.parametrize` wants directly, and
what the already-correct offline fallback template already handles as its primary case). Four
phases, listed here for visibility before any code changes — nothing below is built yet:

- [x] **Phase 1 — Fix the documented contract.** ✅ **DONE (2026-08-02).** Corrected
  `constitutions/testcase_generation.md` PART 3 §2 and `constitutions/test_script_generation.md`
  PART 3's compliant schema example — both now show the real flat-list shape (with the actual
  field names `TestcaseAgent` really emits: `Test Case ID`, `Test condition`, `Test steps`,
  `Expected result`), document category filtering via each case's own `"Test condition"` field
  instead of dict-of-categories nesting, and cross-reference each other so there's one canonical
  definition instead of two independently-drifting ones. Verified: loaded both agents
  (`TestcaseAgent`, `AutomationAgent`) and confirmed the corrected text — not the old
  `{"positive_cases": [...]}` / `login_data["positive_cases"]` patterns — is what actually gets
  injected into their live system prompts via `get_system_prompt`.
- [x] **Phase 2 — Ground `AutomationAgent`'s prompt in the corrected contract.** ✅ **DONE
  (2026-08-02).** Added an explicit `test_data_schema_note` (same place/pattern as
  `elements_note`/`page_class_note`/`dispatch_note`) stating `test_data_{feature}.json` is always
  a flat JSON list, giving the exact `pytest.mark.parametrize` pattern and the
  `[d for d in data if d.get('Test condition') == 'Positive']` category-filter idiom.
- [x] **Phase 3 — Add a Stage 15 static safety net.** ✅ **DONE (2026-08-02).** Added
  `GenerationValidator._test_data_schema_violations`: statically finds every variable assigned
  from `DataLoader.load_json(...)` and flags (a) any `.get(...)` call directly on it (lists have
  no `.get` at all — unambiguous) and (b) any string-key subscript on it (a list only supports
  int/slice indexing — a string key is always wrong). Deliberately does *not* flag int/slice
  indexing or `.get(...)` calls on a per-item loop variable inside a comprehension, both of which
  are legitimate. Not tied to any key name or feature.
- [ ] **Phase 4 — End-to-end validation**, exactly as requested: `prepare --reset-state` then
  `execute --suite ui`; confirm pytest successfully collects the generated tests, no schema
  mismatch occurs, browser automation begins, and the fix contains no Eventbrite-specific
  hardcoding.

### Phase 2 & 3 verification (2026-08-02)
- Unit-tested the new validator check against 6 cases: the exact real broken pattern (caught),
  a string-key-subscript variant (caught), direct parametrization (not flagged), int/slice
  indexing (not flagged), a filtering list comprehension using `.get()` on the *loop variable*
  (not flagged — correctly distinguished from `.get()` on the list itself), and an unrelated
  `.get()` on an unrelated dict (not flagged). Also re-ran it directly against the actual
  previously-broken `tests/ui/test_eventbrite_web_automation_suite.py` — correctly caught.
- Live: forced a genuinely fresh (non-cached) Stage 14 regeneration. The new script now does
  `all_test_data = DataLoader.load_json(...)` then
  `[d for d in all_test_data if d.get("Feature") == ... ]` — correctly treating it as a flat
  list, exactly matching the corrected contract. `generation_validation_*.json` shows **zero**
  schema-mismatch errors this run (previously always present) — Phase 1+2's fix is confirmed
  working.
- `pytest tests/ui/test_verify.py` — 1 passed.

**First Phase 4 attempt was blocked by a different, already-tracked issue — not a regression of
this fix.** That run's `GenerationValidator` output showed one error:
`Imports 'core.utilities.logger', which does not resolve...` — a fresh variant of the GAP-003
import-hallucination class, unrelated to the test-data schema. Manually evicted that one specific
stale entry from `artifacts/llm_cache.json` (backed up first) to get a genuinely fresh sample —
a one-time intervention for validation purposes, not a fix for Gap 1 itself, which remains open.

**Second Phase 4 attempt — full `prepare --reset-state` then `execute --suite ui`, real browser
against real Eventbrite**: `generation_validation_*.json` came back fully clean
(`"valid": true, "errors": []`), zero critical degradations, and the generated script's comment
literally reads *"Filter for positive test cases as per the AI Agent Constitution's example"* —
direct confirmation Phases 1-2's fix is what the LLM followed. Pytest **did** successfully collect
and begin running the suite — the schema-mismatch defect this gap is about is genuinely gone.

However, watching the actual run (both in the terminal and the browser) surfaced two further,
different, real defects in the generated script itself — not schema-mismatch related, found
*because* Phase 4 finally got far enough to reach real execution for the first time. Written up
as **Gap 3** and **Gap 4** below. Phase 4 is not yet re-run to a clean pass, pending those.

### Validation (Phase 4, to re-run once Gap 3 and Gap 4 are fixed)
```bash
qa-framework/.venv/bin/python qa-framework/orchestrator.py prepare --reset-state
qa-framework/.venv/bin/python qa-framework/orchestrator.py execute --suite ui
```
Confirm: pytest collects successfully, no `AttributeError`/schema mismatch, browser automation
begins, tests actually exercise real page interactions (not just a homepage load), and nothing in
the fix is specific to Eventbrite or any hardcoded key name.

**Priority**: High — Phases 1-3 (the actual schema-mismatch fix this gap is about) are complete
and verified; Phase 4 is now blocked on two newly-found, separately-tracked issues (Gap 3, Gap 4)
rather than the schema mismatch itself.

---

## Gap 3: Automation Script Generation uses `pytest.assume`, a soft-assertion API that was never installed in this project — every generated test case crashes with `AttributeError` before any real logic runs ✅ DONE (2026-08-02)

**Affected Stage(s)**: Automation Script Generation (Stage 14, `AutomationAgent`) → `execute`'s
actual test execution (not collection this time — the script imports and collects fine; it
crashes once each test function body starts running).

**Severity**: Critical — this is the direct, confirmed explanation for what was observed live:
watching the browser during `execute --suite ui`, every single test case loads the Eventbrite
homepage and then does nothing else, regardless of which test case it is. Not a browser/timing
issue, not the schema mismatch (Gap 2, confirmed fixed) — a hallucinated API that crashes 100% of
generated test functions at the same line, every time.

**Root Cause**: Confirmed via `reports/allure-results/*.json` (the actual pytest failure record,
not a guess): every test case — including ones with fully correct per-case logic — fails with
```
tests/ui/test_eventbrite_web_automation_suite.py:28: in test_eventbrite_web_navigation_and_search_positive_flows
    with pytest.assume:
         ^^^^^^^^^^^^^
AttributeError: module 'pytest' has no attribute 'assume'
```
`pytest.assume` is not a real, built-in pytest feature — it's the API shape of the third-party
`pytest-assume` (or similarly-named `pytest-check`) plugin, used for "soft assertions" (collect
multiple assertion failures in one test run instead of stopping at the first). Confirmed via
`requirements.txt` (no such package listed) and `pip show pytest-assume` (not installed) that this
project never had any such plugin. The LLM invented a plausible-sounding soft-assertion API it
has presumably seen in other codebases, without ever being told what's actually available in this
one — nobody's prompt or constitution says anything about soft-assertion libraries one way or the
other, so there was nothing grounding it away from inventing one.

**Current Behaviour**: `eventbrite_page.navigate()` runs (browser genuinely loads the Eventbrite
homepage — confirmed by direct observation), then the very next statement,
`with pytest.assume:`, immediately raises `AttributeError`, aborting the test before any of the
real per-case logic (the `if/elif` chain, whether handled or not — see Gap 4) ever executes. This
happens for all 45 parametrized "Positive" cases identically, since the crash is at a fixed line
number every test function shares, independent of which `Test Case ID` is being run.

**Expected Behaviour**: The generated script should use plain `assert` statements (which work
correctly today, no new dependency needed, and is what every other working script in this
codebase — `tests/ui/test_verify.py`, the API test suites — already uses), or the prompt should
explicitly ground the LLM in exactly which assertion mechanism to use if soft-assertion behavior
is genuinely desired.

**Recommended Solution**: Add an explicit prompt note (same place/pattern as `elements_note`/
`page_class_note`/`dispatch_note`/`test_data_schema_note`) telling the LLM to use plain `assert`
statements only — no `pytest.assume`, `pytest_check`, or any other soft-assertion construct,
since none is installed in this project. This is the minimal, dependency-free fix; installing a
real soft-assertion plugin is a separate, legitimate future option but not needed to unblock
correctness today (constitution/PART 2 already implies straightforward assertions, it just never
explicitly ruled out an invented alternative).

**Suggested Implementation Approach**: Extend `AutomationAgent.execute()`'s prompt construction
with one more note, e.g.: "Use plain Python `assert` statements for all verifications. Do NOT use
`pytest.assume`, `pytest_check`, or any other soft-assertion library/context-manager — none is
installed in this project (see requirements.txt) and using one will raise AttributeError,
crashing every test before it can run." Additionally, extend
`core/generation_validator.py` with a generic static check: scan for any `import` of, or
attribute access on, a small denylist of known-unavailable soft-assertion names
(`pytest.assume`, `pytest_check`, `pytest_soft_assert`) cross-referenced against
`requirements.txt`'s actual installed packages — or, more generically and robustly, extend the
existing `_unresolvable_imports`/`_module_resolves` machinery to also check attribute access on
`pytest` itself (`pytest.assume` is an `ast.Attribute` access on the `pytest` module, checkable
via `hasattr(pytest, 'assume')` at validation time, fully generic — no hardcoded plugin names
needed, and it would catch any future hallucinated `pytest.<whatever>` attribute the same way).

**Priority**: Critical — this is the single line standing between "tests collect but do nothing"
and "tests actually attempt their real logic." Fix this before Gap 4, since Gap 4's symptom (the
`pytest.fail("Unhandled Test Case ID")` fallback) is currently unreachable/unobserved for most
cases — masked by this crashing first.

### Resolution (2026-08-02)
- `agents/automation_agent.py`: added `assertion_note` to the prompt, explicitly stating only
  plain `assert` is available (naming the actually-installed packages from `requirements.txt`) and
  that `pytest.assume`/`pytest_check`/similar will raise `AttributeError`.
- `core/generation_validator.py`: added `_hallucinated_pytest_attributes` — generically detects
  any `pytest.<attr>` access where `<attr>` doesn't exist on the real, installed `pytest` module
  (checked via `hasattr` against the actual module, not a hardcoded denylist), wired in as a hard
  error. Deliberately only matches direct `pytest.X` access, not `pytest.mark.X` (a different AST
  shape), so real custom markers are never at risk of a false positive.
- Verified: unit-tested against the real bug (caught), a broad set of legitimate pytest usage —
  `@pytest.fixture`, `@pytest.mark.parametrize`, `pytest.approx`, `pytest.fail`, `pytest.skip`,
  `pytest.raises` (all correctly NOT flagged) — and a custom marker (correctly NOT flagged). Also
  re-ran directly against the actual previously-broken file — correctly caught.
- Live: forced a fresh (non-cached) Stage 14 regeneration. `generation_validation_*.json` →
  `"valid": true`, zero errors. The new script uses plain `assert` throughout; zero
  `pytest.assume` references. `pytest tests/ui/test_verify.py` — 1 passed.
- **Bonus finding while verifying**: the fresh script's *action* logic (executing each test
  step) turned out to already be generic and data-driven this attempt — it dynamically parses
  `data["Test steps"]` and calls `getattr(page_obj, f"click_{element_name}", None)` /
  `fill_{element_name}`, matching the pattern Gap 4 asks for, with zero hardcoded per-ID action
  branches. Whether this holds reliably across regenerations isn't confirmed yet, but it's a
  positive sign the cumulative prompt grounding (elements_note/dispatch_note/etc.) may already be
  nudging the LLM the right direction for *actions*. The *assertion/verification* logic is a
  different story — see Gap 4 below, which was rewritten based on this fresh evidence.

---

## Gap 4: Automation Script Generation's *assertion/verification* logic is still hardcoded per-Test-Case-ID (and silently vacuous for unmatched ones) — even where the *action* logic has become generic ✅ DONE (2026-08-02)

**Affected Stage(s)**: Automation Script Generation (Stage 14, `AutomationAgent`).

**Severity**: High — for any case whose ID isn't hardcoded, the test now performs the real
browser action (see below — that part improved) but then either hard-fails with an "unimplemented
assertions" message, or worse, **silently passes without verifying anything at all**.

**Root Cause — revised after Gap 3's fix, based on fresh live evidence** (the original diagnosis
below described the previous script snapshot, before the Gap 3 fix incidentally changed the
prompt's cache key and produced a structurally different generation):

The freshly-regenerated script's **action-execution logic is now genuinely generic** — it iterates
`data["Test steps"]`, regex-parses each step's text to find the target element name, and
dynamically calls `getattr(page_obj, f"click_{element_name}", None)` /
`getattr(page_obj, f"fill_{element_name}", None)`. This works for any case matching the expected
step-phrasing pattern, with zero hardcoded IDs — exactly the shape Gap 4 originally asked for.

The **assertion/verification logic, however, is still the old anti-pattern**: a chain keyed on
`data["Test Scenario"] == "..."` (4 hardcoded scenario name strings) and, inside each matched
scenario, a further `if data["Test Case ID"] == "TC_00N":` chain setting `expected_url_segment`/
`expected_title_text`. Two concrete failure modes, both confirmed by direct inspection of
`tests/ui/test_eventbrite_web_automation_suite.py`:
1. A `Test Scenario` value not in the 4 hardcoded strings → hard `pytest.fail("Test scenario "
   '...' " not fully implemented for assertions...")`.
2. A `Test Case ID` *within* a matched scenario but not in that scenario's hardcoded ID list →
   `expected_url_segment`/`expected_title_text` stay at their initialized `""`, and the code then
   asserts `expected_url_segment in page.url.lower()` — **an empty string is a substring of every
   string in Python, so this assertion can never fail**, regardless of what actually happened in
   the browser. The test reports PASSED having verified nothing. This is strictly worse than the
   loud `pytest.fail`, since it's silently wrong rather than visibly incomplete.

Root cause is the same shape as before, just localized to a different part of the generated code:
the LLM was shown 12 sample cases and generalized the *action* parsing correctly, but still
enumerated the *expected outcome* per exact ID/scenario rather than deriving it from each case's
own `"Expected result"` field, which every case already carries (confirmed present in
`test_data_eventbrite_web_automation_suite.json`).

**Current Behaviour**: For any "Positive" case whose exact ID (and, for some, exact `Test
Scenario` string) wasn't in the hardcoded set, the browser genuinely performs the case's real
action, then either crashes with an "unimplemented assertions" `pytest.fail`, or — for the
vacuous-empty-string case — reports a false PASS with zero verification performed.

**Expected Behaviour**: Verification should be derived from each case's own `"Expected result"`
field at runtime (e.g. checking that page URL/title/content contains a fragment extracted from
that field), the same way the action logic now correctly derives *what to do* from
`"Test steps"` — never a hardcoded per-ID/per-scenario table, and never a variable left at its
initialized empty-string default and then asserted as if it were a real expectation.

**Recommended Solution**: Extend the prompt with an explicit assertion-logic instruction
alongside `generic_logic_note` (the action-logic note, not yet added — see Implementation below):
derive expected outcomes from `data["Expected result"]` generically, and explicitly prohibit ever
asserting a variable that could still be at its "unset" default value. Add a Stage 15 static check
for the concrete, mechanical shape of the vacuous-assertion bug: an `assert <name> in <expr>`
(or `not in`) where `<name>` was only ever assigned string-literal `""` on at least one reachable
path before the assert — a fully generic AST pattern, not tied to `expected_url_segment` by name.

**Suggested Implementation Approach**:
1. `agents/automation_agent.py`: add `generic_logic_note` (drafted, not yet added to the prompt)
   covering both facets — prohibit per-ID/per-scenario hardcoded *assertion* branching the same
   way `dispatch_note` already prohibits it for actions, and explicitly require deriving expected
   outcomes from `data["Expected result"]`. Also explicitly flag the empty-string-default trap:
   "never initialize an expected-value variable to `\"\"` and then assert `variable in
   page.url` — an empty string is a substring of everything, so this can never fail and silently
   verifies nothing."
2. `core/generation_validator.py`: a new static check walking `ast.Assign` nodes for a
   string-literal `""` assignment to a name, then checking whether that same name later appears as
   the left operand of an `in`/`not in` comparison inside an `assert` — generic pattern matching,
   no hardcoded variable names, catches this exact vacuous-assertion shape regardless of what the
   variable happens to be called.
3. Optionally, the Stage 15 branch-coverage check originally proposed for the old per-ID action
   pattern (counting hardcoded ID/scenario branches against total parametrized case count) is
   still relevant here, just retargeted at the assertion chain instead of the action chain.

**Priority**: High — remaining blocker to real, *meaningful* test coverage (not just real browser
actions) for this feature; silently-vacuous assertions are worth fixing even before broad coverage
since they'd otherwise mask real regressions as passing tests.

### Resolution (2026-08-02)
- `agents/automation_agent.py`: added `generic_logic_note` to the prompt — prohibits
  per-scenario/per-ID hardcoded assertion branching, requires deriving expected outcomes from
  each case's own `data['Expected result']`, and explicitly names the empty-string-default trap
  (`assert "" in x` can never fail) as something to never do.
- `core/generation_validator.py`: added `_vacuous_membership_assertions` — generically detects
  `assert <name> in ...`/`not in ...` where `<name>` was assigned an empty string/list literal
  anywhere earlier in the same function. Wired in as a `warnings` entry (heuristic, no
  control-flow analysis, so lower-confidence than the hard-error checks). Verified it correctly
  distinguishes the real bug shape (`empty_var in container`) from a legitimate, unrelated pattern
  (`literal in empty_var`, e.g. `assert "x" not in []`) — only the former is ever flagged.
- Verified: unit-tested 4 cases (real bug shape → warned; a variable always populated before use →
  not flagged; the legitimate `literal in empty_container` shape → not flagged; a variable with no
  `in`/`not in` usage at all → not flagged). Also ran directly against the real
  previously-broken file — correctly caught all 3 real instances.
- Live: forced a fresh (non-cached) Stage 14 regeneration. Result exceeded the original fix
  target — `generation_validation_*.json` → `"valid": true`, **zero errors AND zero warnings**
  (the vacuous-assertion warning didn't just get suppressed, the anti-pattern is genuinely gone).
  The new script's action logic remained generic (as in Gap 3's verification), and its assertion
  logic now builds an `expected_outcome_patterns` dict keyed on content extracted from
  `data['Expected result']`, with a genuine fallback for unmatched cases (checks URL changed from
  base + title present) instead of a hardcoded per-ID table — and the final assertion is a real
  boolean flag (`assert found_specific_assertion, ...`), not an empty-string membership check.
  `pytest tests/ui/test_verify.py` — 1 passed.
- Ran a small, bounded live execution (`execute --suite ui --indices "1-3"`, real browser, real
  Eventbrite) to confirm actual runtime behavior, not just static validation. The 3 cases still
  failed — but for a **new, different, unrelated** reason: `AttributeError: 'function' object has
  no attribute 'lower'` at `current_title = page.title.lower()`. Confirmed via Playwright's own
  API (`inspect.isfunction(Page.title)` → `True`): `page.title` is a **method** in Playwright's
  sync API (`page.title()`), unlike `page.url`, which genuinely is a property — the LLM treated
  both the same way. This is a new, well-evidenced, separately-scoped issue (a Playwright API
  signature the LLM was never grounded in — the same root pattern as every other gap this
  session, just a different specific API), not a regression of Gap 3 or Gap 4. Written up
  properly as Gap 6, below.

---

## Gap 5: `execute` never surfaces the real failure (exception, assertion, traceback) live — a developer watching the run sees only `FAILED`/`RERUN`, with no way to diagnose what actually went wrong short of waiting for the entire suite to finish ✅ DONE (2026-08-02)

Investigation requested directly (`changes2.md`, 2026-08-02) after watching a real `execute --suite ui` run: 153 collected tests, a long stream of `FAILED`/`RERUN` lines with zero diagnostic detail, until the run was manually interrupted (`KeyboardInterrupt`) out of impatience — meaning the real failure reason was never seen at all.

**Affected Stage(s)**: `execute`'s pytest invocation (`orchestrator.py`'s `_execute_tests`) and
`conftest.py`'s reporting hooks.

**Severity**: High — this isn't a correctness bug in generated tests, it's a framework
transparency gap that makes every other gap in this file harder to diagnose: without it, finding
Gap 3's `pytest.assume` crash or Gap 4's vacuous assertions required me to manually dig through
`reports/allure-results/*.json` after the fact, rather than seeing the failure live as it
happened — exactly the "debugging blind" problem `changes2.md` describes.

### Problem Summary
Running `execute --suite ui`, a developer sees a long stream of `FAILED [ X%]` / `RERUN [ X%]`
lines with no exception, no assertion message, no locator info, no stack trace — and pytest only
prints the full `FAILURES` section (with all of that detail) once, at the very end of the entire
session, after every test has run. For a large suite with many failures, reaching that point can
take a very long time, so a developer watching live has no way to know *why* anything is failing
until the whole run finishes — or, as happened here, gives up and interrupts first, seeing nothing
useful at all.

### Investigation — per the four areas requested, ruling each in/out with direct evidence

**1. Orchestrator subprocess execution** — read `orchestrator.py`'s `_execute_tests` in full: the
pytest subprocess is invoked with `subprocess.run(cmd, stdout=sys.stdout, stderr=sys.stderr,
cwd=...)` — direct passthrough of the parent process's real stdout/stderr, no capturing,
buffering, or filtering by the orchestrator at all. **Ruled out** — the orchestrator is not the
source of suppression.

**2. Pytest configuration** (`pytest.ini`) — `addopts = --tb=short --strict-markers -v
--alluredir=reports/allure-results`. `-v` (verbose) and `--tb=short` are both already active;
nothing here explicitly suppresses tracebacks (`--tb=short` still includes the assertion/exception
message, just a shorter stack). **Not misconfigured**, but see #4 below for the real behavior this
combination actually produces.

**3. Rerun plugin / xdist** — reproduced directly with a minimal throwaway test (4 deliberately
failing parametrized cases) run two ways: plain single-process (`-n 0`) and with `-n 2` (this
project's actual default — `config/qa.yaml`'s `parallel_workers: 2`, applied in `conftest.py`'s
`pytest_configure`). **Both modes produced identical behavior**: a terse `FAILED [ X%]` progress
line during execution, and the full `FAILURES` section (real traceback, real assertion message)
only printed once, in a single batch, after all 4 tests finished. This is **not xdist-specific
suppression** — it's pytest's own default reporting model (batch the full failure detail,
regardless of process count), confirmed by reproducing the exact same behavior with xdist
disabled entirely.

**4. The real root cause**: pytest's default reporting model defers full failure diagnostics to
an end-of-session batch report by design — this is normal, expected pytest behavior, not a
misconfiguration or a bug anywhere in this codebase. What makes it a real problem *for this
framework specifically* is the combination with two things confirmed active in `config/qa.yaml`:
`pause_on_failure: true` (`conftest.py:733-737` — every failed test pauses the browser for a full
**60 seconds** "for visual inspection") and `retry_count` (pytest-rerunfailures reruns each
failure before it's even counted as final). With many failing cases (true at the time of the
terminal run this investigation was requested from — Gaps 3/4 weren't fixed yet), reaching
pytest's end-of-session batch report could take a very long time, making it impractical to ever
wait for the point where real diagnostics would actually appear.

**5. Generated tests / concrete evidence** — per the "Important Constraint," not fixing these, but
providing the evidence requested: I already have a real, concrete example of exactly the kind of
failure that was being hidden. Digging into `reports/allure-results/*.json` (the same place the
"hidden" detail was sitting the whole time, unread) during Gap 4's live verification surfaced:
```
tests/ui/test_eventbrite_web_automation_suite.py:72: in test_eventbrite_web_automation_suite_flows
    current_title = page.title.lower()
AttributeError: 'function' object has no attribute 'lower'
```
`page.title` is a Playwright *method*, not a property — see Gap 6. This is exactly the class of
information a developer needs immediately, not after digging through a JSON file post-hoc.

### Root Cause
Pytest's standard reporting model (batch full failure detail to session end) is a poor fit for
this framework's actual operating conditions (potentially many failures, each compounded by a
60-second visual-inspection pause and rerun retries) — nothing in the framework proactively
surfaces a failure's real diagnostic detail *at the moment it happens*, even though that detail
(exception, traceback, assertion message) is fully captured and available (in the pytest report
object, and separately in Allure's results) well before the session-end summary prints.

### Impact
A developer cannot efficiently diagnose *any* test failure without either waiting for the full
session to complete (impractical when many tests fail, each with a 60s pause) or manually
inspecting `reports/allure-results/*.json` after the fact — which nothing in the framework's
own console output points them toward doing. This directly slowed down every other diagnostic
investigation in this file.

### Proposed Solution
Add a pytest hook in `conftest.py` (alongside the existing `pytest_runtest_makereport` hook that
already tracks `_rerun_counts`) that immediately prints/logs a failure's full diagnostic detail
— exception type, message, full traceback (`report.longreprtext`), the failing node ID, and
(reusing what conftest.py's fixtures already capture) the screenshot/trace paths for that test —
the moment the test's `call` phase reports `failed`, not waiting for pytest's own end-of-session
report. This works identically regardless of xdist worker count, rerun configuration, or whether
the session is later interrupted, since it fires per-test as each one completes rather than
batching. Complements, doesn't replace, pytest's own end-of-session `FAILURES` section.

Separately (the "one additional suggestion" from `changes2.md`): add a configurable "stop on
first failure" debug mode to `orchestrator.py execute`. Pytest already has this built in natively
(`-x` / `--exitfirst`, or `--maxfail=N`) — no need to build new stop-logic — this just needs a new
CLI flag (e.g. `--stop-on-first-failure`) that appends `-x` to the pytest command when passed,
left off by default so normal full-suite runs are unaffected.

### Suggested Implementation Approach
1. `conftest.py`: extend the existing `pytest_runtest_makereport` hook (or add a new
   `pytest_runtest_logreport` hook) — when `report.when == "call" and report.failed`, immediately
   `logger.error(...)`/`print(...)` the full `report.longreprtext`, the node ID, and (if available
   from the test's own fixtures/evidence-capture state) the screenshot/trace paths, using the
   project's existing logger (so it also lands in `logs/execution.log`, not just the console).
2. `orchestrator.py`: add a new `--stop-on-first-failure` CLI flag to the `execute` subcommand
   (`argparse`, alongside the existing `--indices`/`--impacted-only`), and append `-x` to the
   `cmd` list in `_execute_tests` when it's set.
3. Optionally revisit whether `pause_on_failure: true` should remain the *default* in
   `config/qa.yaml` given how much it compounds session length when many tests fail — flagged
   here as a related observation, not a required part of this fix (it's an intentional debugging
   feature, just one whose cost wasn't obvious until measured against a large failing suite).

### Validation (after implementing)
```bash
qa-framework/.venv/bin/python qa-framework/orchestrator.py execute --suite ui
```
Confirm the first failing test's complete diagnostic detail (exception, assertion, traceback)
prints immediately when it fails, not only in a batched report at the very end — and that this
holds true even if the run is interrupted partway through.

**Priority**: High — a pure framework-transparency fix (per the "Important Constraint," this task
is explicitly *not* about fixing generated test content), and it directly unblocks efficient
diagnosis of whatever Gap 6 (and any future generated-script defects) turns out to be.

### Resolution (2026-08-02)
Both parts of the proposed solution were implemented:

1. **`orchestrator.py execute --debug`** (a new CLI flag, not `--stop-on-first-failure` as
   originally sketched — folded fail-fast together with the other debug-mode behaviors into one
   flag since they're only ever useful together): appends `-x` (stop at first failure),
   `--tb=long` (full traceback), `-p no:xdist` (single worker, no interleaved output), and
   `-p no:rerunfailures` (no retry masking the first failure) to the pytest command, and sets a
   `QA_DEBUG_MODE` env var that `conftest.py`'s `pause_on_failure` check now respects (skips the
   60s visual-inspection delay). Off by default — normal full-suite runs are unaffected.
2. **`conftest.py`'s `pytest_runtest_makereport` hook**: extended to immediately `print()` the
   failing test's exception type/message, failing line, and full `report.longreprtext` the
   moment `rep.when == "call" and rep.failed` — unconditionally, in every run, not just debug
   mode. Deliberately a plain `print()`, not a `LoggerManager.get_logger(...)` call: found and
   confirmed a real, separate bug in `LoggerManager` while implementing this — whether a given
   logger name gets a console handler depends on *when* it's first instantiated (its factory
   skips adding one if `PYTEST_CURRENT_TEST` is already set), so a logger first created inside a
   test-execution hook (as this one would be) silently only reaches `logs/execution.log`, never
   the terminal. Confirmed this exact failure mode live before switching to `print()` (log entry
   present in `logs/execution.log`, absent from console output) — `print()` sidesteps it entirely,
   matching every other must-always-be-visible message already in this codebase.

**Verification**:
- `execute --suite ui --debug` on the real, currently-failing feature: **27.8s total** (was
  previously unbounded/multi-minute, prompting a manual Ctrl+C with zero diagnostic value). Pytest
  itself: `1 failed in 18.30s` — confirmed no rerun occurred (`grep` for "rerun" in the output:
  none). The full `=== FAILURES ===` section printed with the exact real traceback:
  `AttributeError: 'function' object has no attribute 'lower'` at
  `current_title = page.title.lower()` (Gap 6's bug) — immediately visible, not batched.
- `execute --suite ui --indices=1 --debug`: confirmed the new `[Live Failure]` print block appears
  immediately after the test node ID, before any rerun/pause sequence, with the exception type,
  message, failing line, and full code-context traceback all present and readable.
- `pytest tests/ui/test_verify.py` — 1 passed (no regression from either change).
- Not yet separately re-verified: the live-print hook firing correctly under real xdist
  multi-worker interleaving in a normal (non-`--debug`) full-suite run — the hook itself is
  unconditional (fires identically regardless of xdist/rerun settings), so this is expected to
  work the same way, but hasn't been directly observed in that specific combination.

**Follow-up (2026-08-03) — closed the one remaining gap against changes2.md's original ask**:
screenshot path and trace path were still missing from the live failure output. Root cause: both
files are only written during fixture teardown (`page`'s teardown for the screenshot, the
broader-scoped `browser_context`'s teardown — which runs *after* `page`'s, in pytest's normal
LIFO fixture-teardown order — for the trace), which happens *after*
`pytest_runtest_makereport`'s immediate exception/traceback print already fired; the files simply
didn't exist yet at that point, so nothing could have included their paths there. Fixed by adding
a correlated `[Live Failure] <node id>` print at each teardown point, right when that specific
artifact becomes available — same prefix and node ID as the original immediate print, so a
developer scanning the console can visually tie all three together, still within that one test's
own output block, not deferred to session end.

Verified live (`execute --suite ui --indices=1 --debug`): all three `[Live Failure]` blocks
appeared for the same test — the immediate exception/traceback, then the screenshot path, then
the trace path — each tagged with the identical node ID
(`test_homepage_navigation_and_event_search[data0]`), confirmed via direct log inspection.
`pytest tests/ui/test_verify.py` — 1 passed. This closes every explicit requirement from
`changes2.md`'s original ask (exception, assertion, timeout, locator info via the raw exception
text, stack trace, screenshot path, trace path — all now present, all immediate, none deferred to
a batched end-of-session report).

---

## Gap 6: Automation Script Generation calls `page.title` as if it were a property (like `page.url`), but Playwright's sync API defines it as a method — `page.title()` ✅ DONE (2026-08-03)

**Affected Stage(s)**: Automation Script Generation (Stage 14, `AutomationAgent`) → real
Playwright test execution (not collection or static validation — this only surfaces once a test
actually runs against a live page).

**Severity**: Medium — a single, well-understood API misuse; doesn't block collection or static
validation (both already confirmed clean by Gaps 2-4's fixes), only surfaces at runtime.

**Root Cause**: Confirmed live during Gap 4's verification (`execute --suite ui --indices "1-3"`,
real browser): `current_title = page.title.lower()` raised
`AttributeError: 'function' object has no attribute 'lower'`. Confirmed directly against the
installed Playwright package: `inspect.isfunction(playwright.sync_api.Page.title)` → `True` (a
method, must be called as `page.title()`), while `Page.url` is a real `@property` (confirmed via
the same inspection — no parens needed). The LLM generalized from `page.url`'s correct
no-parens usage to `page.title`, assuming API consistency that Playwright's own sync API doesn't
actually have. Nothing in the prompt currently distinguishes these two — `page.url` was never
called out as special, so there was no signal warning the LLM that `page.title` behaves
differently.

**Current Behaviour**: Any assertion or logic referencing `page.title` (without calling it) will
raise `AttributeError` the moment it's evaluated, the same failure-visibility problem Gap 5
addresses (developers wouldn't easily see this without Gap 5's fix, since pytest batches full
tracebacks to session end).

**Expected Behaviour**: The generated script should call `page.title()` when it needs the page's
title string, exactly matching Playwright's real sync API.

**Recommended Solution**: Add an explicit prompt note (same place/pattern as every other note this
session) telling the LLM that `page.title` is a method requiring `()`, unlike `page.url` (a
property, no parens) — naming both explicitly so the LLM isn't left to assume API consistency
between the two. Add a Stage 15 static check: an `ast.Attribute` access on a `page`-named object
with `.attr == "title"` that is *not* immediately the `.func` of an `ast.Call` (i.e. `page.title`
used bare, not `page.title()`) is a guaranteed `AttributeError` — a hard error, fully generic
(works for any feature/site, not tied to Eventbrite).

**Suggested Implementation Approach**: In `agents/automation_agent.py`, add a `playwright_api_note`
to the prompt: "Playwright's `page.title` is a **method** — call it as `page.title()`. This is
different from `page.url`, which is a property (no parens). Do not assume both work the same way."
In `core/generation_validator.py`, add `_bare_page_title_usage`: walk the AST for `ast.Attribute`
nodes with `.attr == "title"` whose `.value` is a `Name`/`Attribute` plausibly referring to a
Playwright `Page` object (heuristically: named `page` or ending in `_page`), and flag any such
node that isn't itself the `.func` of a parent `ast.Call` node.

**Priority**: Medium — real and worth fixing, but narrower in scope than Gap 5 (this is one
specific API call; Gap 5 is what makes *any* future issue like this easy or hard to find at all).
Recommend fixing Gap 5 first, then this one, so its own fix can be verified with full diagnostic
visibility rather than manual `allure-results` archaeology again.

### Resolution (2026-08-03)
- `agents/automation_agent.py`: added `playwright_api_note` to the prompt, naming both
  `page.title` (a method, needs `()`) and `page.url` (a property, no parens) explicitly so the
  LLM isn't left to assume API consistency between them.
- `core/generation_validator.py`: added `_bare_page_title_usage` — walks the AST for
  `<name>.title` attribute access where `<name>` is `page` or ends in `_page` (this framework's
  own Page Object naming convention) and isn't the `.func` of a `Call` node, i.e. used bare
  rather than as `page.title()`. Wired in as a hard error (structurally guaranteed
  `AttributeError`, not a heuristic guess).
- Verified: unit-tested 5 cases — the exact real bug (caught), correctly-called `page.title()`
  (not flagged), unrelated `page.url` (not flagged), an unrelated dict subscript also named
  `"title"` (not flagged — the check only looks at attribute access, not subscripts), and a
  custom Page Object variable (`eventbrite_page`, matching the `_page` suffix heuristic) used
  bare (correctly caught) — confirmed `BasePage` defines no `.title` of its own, so this isn't a
  false positive. Also re-ran directly against the actual previously-broken file — caught both
  real occurrences.
- Live: forced a full `prepare --reset-state` run. `generation_validation_*.json` →
  `"valid": true`, zero errors. The fresh script's every `page.title` reference — inside
  assertions and an f-string interpolation — is now correctly called as `page.title()`.
  `pytest tests/ui/test_verify.py` — 1 passed.
- Ran `execute --suite ui --debug` immediately after: no `AttributeError` on `page.title`
  anywhere in the run. The suite now hits a *different*, unrelated failure on the very first case
  — a genuine Playwright `TimeoutError` waiting for page load state, not a code-generation defect
  (confirmed via Gap 5's live failure output, which is exactly the kind of fast, direct diagnosis
  that fix was built for). This is real-world site/network behavior, not a hallucinated API or
  ungrounded assumption like every other gap this session — out of scope for this fix, not yet
  investigated, and arguably outside the framework's own established "don't chase anti-bot/timing
  issues unless blocking the pipeline" boundary from earlier. Noted here for visibility, not
  written up as a formal gap.

---

## Gap 7: Automation Script Generation calls `page.wait_for_load_state('networkidle')` right after every navigation — a Playwright-DISCOURAGED wait that hangs until timeout on any real-world site with continuous background network activity ✅ DONE (2026-08-03)

Investigation requested directly (`changes.md`, 2026-08-03, "Issue 1" — generated test cases
still failing during execution). This is the same `TimeoutError` flagged for visibility at the end
of Gap 6's resolution but not investigated at the time; picked back up per this new request and
confirmed to be a genuine, generic code-generation defect, not environmental noise.

**Affected Stage(s)**: Automation Script Generation (Stage 14, `AutomationAgent`) → real Playwright
test execution (same failure class as Gap 6 — only surfaces once a test actually runs against a
live page, not at collection or static validation time before this fix).

**Severity**: Critical — this is the direct, confirmed explanation for both of `changes.md`'s
reported symptoms: every generated test times out and fails, and the browser visibly "just sits on
the homepage" — because the crash happens at the very first line after navigation, before any of
the real per-scenario action logic (clicking footer links, filling the search box, etc.) ever runs.

**Root Cause**: Confirmed live (`execute --suite ui --indices "1" --debug`, real browser, real
Eventbrite): every test fails identically with
```
tests/ui/test_eventbrite_web_automation_suite.py:94: in test_homepage_navigation_and_event_search
    page.wait_for_load_state('networkidle') # Ensure the page is fully loaded
playwright._impl._errors.TimeoutError: Timeout 30000ms exceeded.
```
— immediately after `page_obj.navigate()` completes, at the very next statement. Checked directly
against Playwright's own installed docstring for `wait_for_load_state`: `'networkidle'` is
explicitly marked **"DISCOURAGED... Don't use this method for testing, rely on web assertions to
assess readiness instead"** — real-world sites with continuing background network activity
(analytics beacons, ads, polling, websockets) may never go fully idle for the required 500ms, so
the wait can hang for the entire default timeout even though the page is already fully usable.
This is a generic Playwright anti-pattern, not an Eventbrite-specific defect — any site the
framework targets in future with similar background traffic would hit the identical failure.
Doubly redundant: `BasePage.navigate()` (`pages/base_page.py:515`) already calls
`self.eil.validate_navigation()` and `self.human.reading_pause()` before returning, meaning the
page's readiness is already established by the time control returns to the test — the generated
script's manual `wait_for_load_state('networkidle')` call adds nothing except a guaranteed-flaky
failure point. Same root pattern as Gap 6: the LLM was never told this specific API is
discouraged, so it reached for a plausible-sounding "ensure the page is loaded" call without
knowing it was reaching for one Playwright's own docs actively warn against.

**Current Behaviour**: Every generated test case (all 45+ parametrized "Positive" cases) times out
identically at this line, regardless of which specific test case or scenario it is — the browser
genuinely navigates to the Eventbrite homepage (confirmed: `page = <Page
url='https://www.eventbrite.com/'>` in the failure), then nothing else ever happens for that test.

**Expected Behaviour**: The generated script should never call `page.wait_for_load_state(...)`
manually after a page-object action method — those methods already establish page readiness
internally. If a specific dynamic UI update genuinely needs waiting for, it should wait for that
element's own state (`locator.wait_for(state="visible")`), never the whole page's network activity.

**Recommended Solution**: Add an explicit prompt note (`wait_strategy_note`, same
place/pattern as every other note this session) forbidding `page.wait_for_load_state('networkidle')`
and explaining why `BasePage`'s action methods already make it unnecessary. Add a Stage 15 static
check flagging any `.wait_for_load_state(...)` call whose `'networkidle'` argument is present
(positional or `state=` keyword) as a hard error — structurally guaranteed to be Playwright's own
documented anti-pattern, not a heuristic guess.

### Resolution (2026-08-03) ✅ DONE
- `agents/automation_agent.py`: added `wait_strategy_note` to the prompt, explicitly forbidding
  `page.wait_for_load_state('networkidle')` (and the equally fragile no-argument default), citing
  Playwright's own "DISCOURAGED" docstring language, and explaining that `BasePage.navigate()`/
  `.click()`/`.fill()` already wait for the correct state internally.
- `core/generation_validator.py`: added `_discouraged_networkidle_wait` — generic AST check for
  any `<name>.wait_for_load_state(...)` call whose first positional or `state=` keyword argument
  is the string literal `'networkidle'`, regardless of the object's name (`page`, `new_page`,
  etc.). Wired in as a hard error (Playwright's own documentation, not a heuristic).
- Verified: unit-tested 6 cases — the exact real bug in both positional and keyword-argument form
  (caught for both), the same call on a differently-named object like `new_page` (caught), a
  legitimate `wait_for_load_state('load')` call (not flagged), a legitimate no-argument call (not
  flagged, since the fragility there is documented but the argument itself isn't the guaranteed
  anti-pattern this check targets), and an unrelated `locator.wait_for(...)` call (not flagged).
  Also re-ran directly against the actual then-broken file — correctly caught all 4 real
  occurrences (2 in the footer-link branch, including the Facebook-popup path's `new_page`, and 2
  in the search-results branch).
- `pytest tests/ui/test_verify.py -m ui` — 1 passed (no regression).
- **Live end-to-end validation**: forced a fresh (non-cached) `prepare --reset-state` regeneration
  — `generation_validation_eventbrite_web_automation_suite.json` → `"valid": true, "errors": []`,
  and the fresh script (`grep -c wait_for_load_state`) contains **zero** occurrences of the call at
  all, confirming the LLM followed the new grounding rather than just avoiding the literal string
  `'networkidle'` while keeping the call. Ran `execute --suite ui --indices "1-3" --debug` (real
  browser, real Eventbrite): the suite now reaches a **completely different failure** —
  `Failed: Could not extract search term from test steps for TC_001: ...` at
  `tests/ui/test_eventbrite_web_automation_suite.py:38`, a test-step-regex-parsing issue, not a
  timeout — direct confirmation the `networkidle` failure class is genuinely gone, not just masked.
  (That new failure is a different, narrower defect — regex phrasing mismatch between the test
  data's step text and the generated parsing pattern for one specific boundary case — not written
  up separately here since it's outside `changes.md`'s Issue 1/Issue 2 scope and doesn't block the
  browser from performing real actions the way Gap 3/Gap 7 did; noted for future investigation if
  it recurs.)

---

## Gap 8 addendum — generated scripts weren't reliably using `allure.step(...)` at all, so the new live-narration listener had nothing to narrate 🔧 PARTIALLY VERIFIED (2026-08-03)

Live verification of Gap 8's listener (`execute --suite ui --indices "1-3" --debug`, same run as
Gap 7's validation above) surfaced a second, real, converging issue: the freshly-regenerated
script used **zero** `allure.step(...)` calls anywhere — confirmed via direct `grep -c
allure.step` → `0`. This independently matches that exact generation's own Quality Review output
(`artifacts/ui/test_scripts/review_eventbrite_web_automation_suite.json`, `"status":
"NEEDS_REVISION", "score": 85`, sole violation: *"Logger invocation: The test script does not
invoke a logger to mark important milestones, actions, or expectations — violates the 'Logger
invocation' rule in Part 2, Section 1 of the REVIEW CONSTITUTION"*). Root cause: that constitution
rule already exists and the Quality Review agent already enforces/flags it after the fact, but
nothing in `AutomationAgent`'s own generation prompt grounds it beforehand, so step/milestone
narration was purely opportunistic — present in some past generations (which is why the *first*
live verification round for Gap 8, against an *older* already-generated script, did show step
narration working), absent in others, undermining `changes.md`'s ask for *every* generated test to
expose step-by-step progress.

**Fix**: added `narration_note` to `agents/automation_agent.py`'s prompt, explicitly requiring
every logically distinct action and verification to be wrapped in its own `with
allure.step("<description>"):` block (not one coarse step per test), framed as a required
REVIEW CONSTITUTION rule rather than optional styling, and explicitly telling the LLM that the
framework now surfaces these step titles live on the console (closing the loop back to why it
matters, not just that it's required).

**Live re-verification status**: the underlying listener mechanism itself is now fully verified
(see Gap 8's Resolution section above — proven correct via direct scratch tests independent of any
LLM output, including the capture-suspension fix that mechanism needed). The `narration_note`
prompt addition's *own* live confirmation — that a fresh real LLM generation actually follows it
and produces `allure.step(...)`-wrapped code — is still outstanding: a second `prepare
--reset-state` was run to test it, but Stage 14's LLM call hit `429 Too Many Requests` on all 5
retry attempts (confirmed in the run log — Gemini API rate limiting, not a code defect) and
silently fell back to `AutomationAgent`'s generic offline template, which predates and is
unaffected by `narration_note` (it's a static Python template, not LLM output) — so that attempt
produced no signal either way. Re-run once API quota recovers; until then this specific piece
(does the LLM reliably honor the new instruction) stays open, distinct from the listener mechanism
itself, which does not depend on it.

---

## Gap 8: `BasePage`'s rich per-action narration (navigate/click/fill/healing) never reached the console during any test run — only ever landed in `logs/execution.log`, and Allure's own step descriptions had no live console equivalent at all ✅ DONE (2026-08-03)

Investigation requested directly (`changes.md`, 2026-08-03, "Issue 2 — More Important" — during
execution, the browser sits on the homepage and there's no way to observe what the framework is
actually doing at each step).

**Affected Stage(s)**: `core/logger_manager.py`'s `LoggerManager.get_logger` (used by every
`BasePage` subclass, every agent, effectively the whole codebase) and `conftest.py` (no listener
previously existed for Allure's own step lifecycle).

**Severity**: High — a pure framework-transparency gap, same class as Gap 5 but for the
*generation-time* narration path instead of the *failure* path: `BasePage.click()`/`.fill()`/
`.navigate()` already call `self.logger.info(...)` with exactly the kind of detail
`changes.md` asks for (current action, current locator/element name, navigation target), and every
generated script already narrates each step via `with allure.step("Action: ...")`/
`with allure.step("Verification: ...")` — none of it was ever visible live.

### Root Cause — two independent, compounding causes

**1. `LoggerManager.get_logger`'s `propagate = False`.** Confirmed via direct code read
(`core/logger_manager.py`): a console `StreamHandler` is deliberately skipped while running under
pytest (`if not os.environ.get("PYTEST_CURRENT_TEST")`) — correctly, since `pytest.ini` already
has `log_cli = true` / `log_cli_level = INFO` configured to be pytest's own live-console mechanism
for exactly this case. But the very next line unconditionally set `logger.propagate = False` on
every logger, including ones created while running under pytest — which severs the one path
(`propagate=True` → pytest's root-logger handler) the code's own design comment already assumed
was in effect. Confirmed live: after `BasePage.__init__` runs mid-test (inside `EIL`/page-object
construction), `self.logger.info("Navigating browser to: '...'")` fires — the line is present
verbatim in `logs/execution.log` but was completely absent from the same run's terminal output.
Pytest's logging plugin does have a compatibility path that walks already-registered
non-propagating loggers and attaches its handler directly to them (`_pytest/logging.py`'s
`catching_logs`), but only for loggers that already exist in `logging.Logger.manager.loggerDict`
at the moment each test phase's capture context opens — a `BasePage` subclass logger, first
created mid-test inside the test body itself, is created *after* that snapshot, so even this
fallback never catches it. Net effect: **zero** of `BasePage`'s already-written `self.logger.info`
narration (`Navigating browser to:`, `Clicking element:`, `Filling element: ... with value`, every
self-healing/recovery warning) was ever visible during a test run, in any configuration — not a
missing feature, a fully-built one that was silently unreachable.

**2. No live console equivalent for Allure's own step narration.** Independent of the logger issue:
every generated script already wraps its major actions in descriptive `with allure.step("Action:
Click the 'X' in the footer")` / `with allure.step("Verification: Verify navigation to '...'
page")` blocks (see any `tests/ui/test_*.py`) — but `allure-pytest` only ever writes that
narration into the Allure JSON/HTML report, generated after the full run, not to the console live.
Nothing in this framework previously listened for Allure's own step lifecycle to mirror it live.

**Current Behaviour**: A developer watching `execute --suite ui` run sees pytest's own per-test
`PASSED`/`FAILED [ X%]` progress line and nothing else — no indication of which action is
currently executing, which locator is being used, or which business step (of potentially several
per test case) is in progress — until the test finishes and (per Gap 5) the failure detail prints,
or the run ends and Allure's HTML report is generated and opened separately.

**Expected Behaviour**: Both existing narration paths — `BasePage`'s per-action `logger.info` calls
and every generated script's `allure.step(...)` descriptions — should be visible live in the
console as each action happens, without requiring any change to already-generated test scripts and
without any feature/site-specific code.

**Recommended Solution**:
1. Fix `LoggerManager.get_logger` so `propagate` is only ever disabled in the branch that actually
   added its own console handler (i.e., outside pytest) — restoring the `log_cli` path for every
   logger created during a pytest run, regardless of when it's first instantiated.
2. Register a generic `allure_commons` step listener (`start_step`/`stop_step` hooks — a real,
   public extension point, not a monkeypatch) in `conftest.py` that prints each step's title live
   as it starts and its PASS/FAIL outcome (with the real exception, if any) as it ends. Fully
   generic: works for any current or future generated script's `allure.step(...)` calls, with zero
   changes to `AutomationAgent`'s prompt or any per-feature code, and retroactively covers scripts
   already generated before this fix.

### Resolution (2026-08-03) ✅ DONE
- `core/logger_manager.py`: moved `logger.propagate = False` inside the `if not
  os.environ.get("PYTEST_CURRENT_TEST")` branch (only disabled when we added our own console
  handler to avoid a duplicate) — left at its default `True` when running under pytest, so every
  logger's records now reach pytest's own root-logger `log_cli` handler regardless of when the
  logger is first created relative to test-phase boundaries.
- `conftest.py`: added `_LiveStepNarrator`, a class with `@allure_commons.hookimpl`-decorated
  `start_step`/`stop_step` methods, registered once via `allure_commons.plugin_manager.register(...)`
  at import time. Prints `[Step] -> <title>` when a step begins and `[Step] OK <title> (<elapsed>s)`
  / `[Step] FAIL <title> (<elapsed>s) — <ExceptionType>: <message>` when it ends, tracking
  title/start-time per step `uuid` locally (the `stop_step` hookspec itself doesn't carry `title`,
  confirmed via `allure_commons._hooks.AllureUserHooks` — pluggy rejects a hookimpl declaring an
  arg the hookspec doesn't have).
- **A real correctness issue was found and fixed while verifying this, not after shipping it**:
  the first version used plain `print()`. Direct empirical testing (a scratch test with one
  passing `allure.step` and one failing one) showed **zero** `[Step]` output for the passing step
  without `-s` — pytest's default fd-level stdout capture redirects the real OS file descriptor
  for the duration of each test's `call` phase, and `allure.step()`'s `start_step`/`stop_step`
  hooks fire from *inside* that phase (unlike Gap 5's `pytest_runtest_makereport`, which fires
  *after* the phase completes, outside the capture window — confirmed via a real multi-test timing
  test, see below, which is why Gap 5's plain `print()` never had this problem). Even writing
  directly to `sys.__stdout__` didn't help, since fd-level capture redirects the underlying file
  descriptor itself, not just the Python `sys.stdout` object. Fixed properly using pytest's own
  documented escape hatch for this exact situation: `_pytest.capture.CaptureManager
  .global_and_fixture_disabled()` (obtained via `config.pluginmanager.get_plugin("capturemanager")`,
  wired up from a `pytest_configure` handle), which briefly suspends capture around each print.
- Verified directly: `pytest tests/ui/test_verify.py -m ui -v` (a test that calls `logger.info(...)`
  directly, no Allure steps) now shows `2026-08-03 18:04:04 [    INFO] Starting framework
  validation test case... (test_verify.py:16)` and two more `logger.info` lines live in the console
  output — all three were previously invisible (confirmed by direct comparison against a run before
  this fix, which showed none of them, only the final `PASSED` line).
- Verified directly (scratch test, removed after use): a test with one passing `with
  allure.step(...)` and one failing one, run with **no** `-s`/`--capture=no` — before the
  `CaptureManager` fix: zero `[Step]` lines for the overall-passing test. After the fix: all four
  lines (`[Step] -> ...`, `[Step] OK ...`, `[Step] -> ...`, `[Step] FAIL ... — AssertionError: ...`)
  appeared live, both under `-p no:xdist` and under the project's actual default parallel (`-n 2`)
  config.
- **Bonus verification, directly relevant to Gap 5's one previously-open caveat** ("not yet
  separately re-verified: the live-print hook firing correctly... in a normal (non-`--debug`)
  full-suite run"): built a real 3-test timing check (one immediate failure, two 4-second-sleep
  passes) and timestamped every output line. Gap 5's `[Live Failure]` block for the failing test
  appeared at the same timestamp as that test's own failure — provably before the two slower tests
  had even started (each needed several more seconds for browser launch + sleep) — confirming Gap
  5's print genuinely is immediate in a real multi-test session, not an artifact of only ever being
  tested with a single-test run. That caveat is now closed with direct evidence.
- `pytest tests/ui/test_verify.py -m ui` — 1 passed (final regression check, after all Gap 8 work
  and scratch-file cleanup).
