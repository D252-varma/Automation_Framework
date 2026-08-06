# Enterprise Autonomous AI QA Automation Framework

An application-agnostic, self-healing, agentic QA Automation Framework built on Python, Pytest, Playwright, and Gemini AI.

## Architecture & Directory Structure

```text
qa-framework/
├── orchestrator.py          # Central Multi-Agent Orchestration & Pipeline Runner
├── config/                  # Environment configs (qa.yaml) & site adapters (config/sites/)
├── core/                    # EIL, RecoveryEngine, ConfigManager, ArtifactConsistencyValidator, HealthDashboard
├── agents/                  # AI Pipeline Agents (AutomationAgent, HealerAgent, ReviewAgent, etc.)
├── pages/                   # Page Object Model objects (Three-File Split: *_generated, *_custom, *_page)
├── element_repository/      # Centralized JSON element repositories & locator definitions
├── tests/                   # UI, API, and Performance tests (tests/ui/, tests/api/)
├── artifacts/               # Primary AI artifacts (artifacts/ui/...) & execution evidence
├── test_data/               # External data-driven testing files (JSON/YAML)
├── logs/                    # Execution & LLM call logs (logs/preparation/llm_calls.log)
├── reports/                 # Allure reports & defect dashboards
└── constitutions/           # QA Automation rules & guidelines for agent code generation
```

## Quick Start & Setup

1. **Prerequisites**
   - Python 3.11+ is required.

2. **Environment Configuration**
   - Create a `.env` file in the root directory with your API key:
     ```env
     GEMINI_API_KEY=your_gemini_api_key_here
     ```

3. **Installation**
   ```bash
   pip install -r requirements.txt
   playwright install
   ```

4. **Running the Preparation Pipeline (AI Asset Generation)**
   - Generate test requirements, element repositories, POMs, and test scripts:
     ```bash
     python orchestrator.py prepare --type ui --feature movie_ticket_booking
     python orchestrator.py prepare --type api
     ```

5. **Executing Test Suites**
   - Run generated test suites via Orchestrator:
     ```bash
     python orchestrator.py execute --suite ui
     python orchestrator.py execute --suite api
     ```
   - Or run via Pytest directly using the active virtual environment:
     ```bash
     pytest tests/ui/ -v
     pytest --env=qa
     ```

## Key Features & Mitigations
- **Autonomous Multi-Agent Pipeline**: Automatically converts business requirements and OpenAPI specs into type-safe POMs and Pytest suites.
- **Three-File Split POM Pattern**: Generated classes (`*_generated.py`), custom classes (`*_custom.py`), and main page classes (`*_page.py`) ensure user-added methods are never overwritten.
- **Self-Healing Execution (EIL & RecoveryEngine)**: Mid-test dynamic healing for shifting DOM locators and post-run failure diagnostics via `HealerAgent`.
- **Dual-Write Consistency Engine**: Continuous auto-sync between `artifacts/ui/...` primary storage and legacy execution paths (`pages/`, `element_repository/`, `tests/ui/`).
- **Defect Management System (DMS)**: Self-contained evidence capture (screenshots, traces, video, logs) and duplicate clustering dashboard.

## Allure Reporting
Allure results are automatically generated in `reports/allure-results` during execution:
```bash
allure serve reports/allure-results
```
