# CLAUDE.md

Developer guidance, architecture standards, and common commands for the **Intelligent Automation Platform QA Framework**.

## Full Documentation

`framework_building_guide/` is the canonical, living documentation set — read
`framework-architecture.md` first (full pipeline stage-by-stage map, agent/core inventory, and a
**Known Limitations** section documenting current architecture gaps honestly). Also:
`constitutions-guide.md`, `configuration-guide.md`, `onboarding.md`, `element-capturing-design.md`,
`api-implementation.md`, `troubleshooting-guide.md`, `coding-standards.md`, `automation-skills.md`.
This CLAUDE.md file stays intentionally short — it's the quick-reference, not the source of truth.

## Common Commands

### 1. Project Preparation (Asset Generation)
Runs the autonomous agent pipeline (Analysis → Exploration → Context → Elements → POM → Test Strategy → Scripts):
* **UI Prep**: `python qa-framework/orchestrator.py prepare --suite ui --feature <name>`
* **API Prep**: `python qa-framework/orchestrator.py prepare --suite api --feature <name>`
* **Force Rebuild**: `python qa-framework/orchestrator.py prepare --suite ui --reset-state`

### 2. Test Execution
Runs the Playwright / Pytest lifecycle execution pipeline:
* **UI Suite**: `python qa-framework/orchestrator.py execute --suite ui`
* **API Suite**: `python qa-framework/orchestrator.py execute --suite api`
* **Smoke Tests**: `python qa-framework/orchestrator.py execute --suite smoke`
* **Specific Indices**: `python qa-framework/orchestrator.py execute --suite ui --indices "1,3-5"`
* **Pytest directly**: `pytest qa-framework/tests/ui/ -m ui --env=qa`

## Architecture & Project Structure
* `qa-framework/orchestrator.py`: Main life-cycle controller for both prep and execution.
* `qa-framework/agents/`: Autonomous AI Agents (Requirement, Testcase, WebsiteContext, WebsiteExploration, base_agent).
* `qa-framework/core/`: Common components (BrowserManager, DefectManager, ConfigManager, ExecutionMemory).
* `qa-framework/config/`: Localized YAML configs (`qa.yaml`, `uat.yaml`, `prod.yaml`).

## Coding & Collaboration Standards
* **Python Version**: Python 3.10+
* **Style Guide**: PEP 8 compliant, type hints preferred, absolute imports.
* **Testing Guidelines**: Pytest framework, Playwright page fixtures.
* **Agent Architecture**: Extend `BaseAgent` and call Gemini through the queue manager to avoid 429 errors.
* **Secrets/Credentials**: Never commit credentials in `.yaml` files. Use `ConfigManager.get_credential("key")` which loads from uppercase environment variables first.
* **Browser automation split**: anything that requires AI reasoning, exploration, or discovery
  (`WebsiteExplorationAgent`, the Smart Element Discovery Engine in
  `utilities/auto_element_capturer.py`) drives the browser through **Playwright MCP**
  (`core/mcp_browser_client.py`, spawns `npx @playwright/mcp`), not the raw Playwright SDK.
  Anything that performs deterministic execution of already-generated test scripts (pytest
  suite runs via `conftest.py`'s fixtures, Stage 2's manual-exploration persistent-browser
  fallback in `core/environment_fallback_manager.py`) stays on the Playwright Python SDK via
  `core/browser_manager.py`. Requires Node.js + `npx` on the machine running `prepare` (not
  needed for `execute`); `mcp` (Python SDK) is in `requirements.txt`.
