# Constitution Files Guide

## Purpose

Constitution files are governance documents that define how AI-assisted testing work must be
performed. Agents load the constitutions relevant to their task and are instructed to follow
them before generating any output — see `agents/base_agent.py`'s `load_constitutions()` /
`get_system_prompt()`.

## Constitution Folder

```
qa-framework/constitutions/
├── testing-constitution.md          test case design, coverage, assertion quality
├── automation-constitution.md       Playwright/POM implementation standards
├── reporting-constitution.md        logging, Allure reports, failure evidence
├── review-constitution.md           code review checkpoints for generated code
├── security-constitution.md         credential/PII handling, sandbox isolation
├── ai-agent-constitution.md         agent rules of engagement and safety rails
├── testcase_generation.md           test case & test data generation protocols
└── test_script_generation.md        Playwright script coding standards
```

Each file follows the same three-part structure: **Purpose & Scope** (what it covers and
explicitly does not), **Core Mandates & Rules** (the binding requirements), and a **schema /
good-vs-bad-example** section so an agent (or a reviewer) can check compliance concretely rather
than just reading prose.

## How an Agent Loads a Constitution

An agent doesn't reference a filename directly — it passes a list of short logical names to
`BaseAgent.__init__(constitutions=[...])`, and `load_constitutions()` tries four filename
patterns per name, in order, using the first that exists:

```
{name}.md
{name}-constitution.md
{name}_generation.md
{name}_generation-constitution.md
```

This is why `testcase_generation.md` and `test_script_generation.md` don't carry the
`-constitution.md` suffix the other six do — an agent passing `"testcase"` or
`"test_script"` still resolves correctly via the third pattern. **When adding a 9th
constitution**, name the file so it matches one of these four patterns for whatever logical name
you intend agents to pass; no code change is needed beyond that.

## Which Agent Loads Which Constitution

| Agent | Constitutions |
|---|---|
| `requirement_agent.py` | `testing`, `ai-agent` |
| `website_exploration_agent.py` | `testing`, `ai-agent` |
| `legacy_test_knowledge_agent.py` | `testing`, `ai-agent` |
| `business_flow_agent.py` | `testing`, `ai-agent` |
| `testcase_agent.py` | `testing`, `security`, `ai-agent`, `testcase_generation` |
| `automation_agent.py` | `automation`, `reporting`, `ai-agent`, `test_script_generation` |
| `review_agent.py` | `review`, `security`, `ai-agent` |
| `healer_agent.py` | `testing`, `automation`, `review`, `ai-agent` |
| `website_context_agent.py` | *(none)* |
| All 8 `api_*_agent.py` agents | *(none)* |

### Known gap

The API-side pipeline and `website_context_agent.py` currently run under **no constitution at
all** — the governance system is fully wired into the UI-generation agents but was never extended
to the API agents when they were added. Given `security-constitution.md` explicitly covers
credential/token handling and several API agents generate exactly that (`api_automation_agent.py`,
`api_authentication_analysis_agent.py`), this is a real omission, not a deliberate design choice.
If you're touching the API agents, wiring in at minimum `ai-agent` + `security`, and
`testcase_generation`/`test_script_generation` for the two agents that generate those artifacts,
closes the gap using constitutions that already exist — no new file needed.

## Constitution Trigger Flow

```
User Request
     │
     ▼
Agent Starts
     │
     ▼
Load Relevant Constitutions (BaseAgent.load_constitutions)
     │
     ▼
Build System Prompt Including Constitution Text (get_system_prompt)
     │
     ▼
Generate Output (LLM call)
     │
     ▼
Return Result
```

Constitutions are injected as instructions in the system prompt — there is currently no separate
automated post-generation validation step that checks output against each rule mechanically (e.g.
no code scans a generated script for `time.sleep()` to enforce `automation-constitution.md`'s "no
hardcoded waits" rule). Compliance today relies on the LLM following the injected instructions,
plus `review_agent.py`'s output review for the automation-generation path specifically. Keep this
in mind before treating "constitution loaded" as equivalent to "rule enforced."
