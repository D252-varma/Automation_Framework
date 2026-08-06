# Onboarding & Getting Started Guide

Welcome to the team! This guide will help you set up the development environment, configure
environment keys, run the AI agent preparation pipeline, and execute automated test suites.

---

## 1. Quick Setup

Ensure you have Python 3.10+ installed, plus Node.js/`npx` (required for AI-driven exploration
and element discovery — see `framework-architecture.md`'s Playwright MCP section). Run the
following commands in the `qa-framework` directory:

```bash
# Create and activate virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install dependencies (includes the Python `mcp` SDK)
pip install -r requirements.txt

# Install Playwright browser engines
playwright install

# Verify Node/npx is available — required for Playwright MCP
node -v && npx -v
```

---

## 2. Environment & Credential Setup

Create a `.env` file in the root workspace directory with your Gemini API key:

```env
GEMINI_API_KEY=your_gemini_api_key_here
```

Credentials and site configurations are managed in:
- `config/qa.yaml` — Global test execution configuration (`environment`, `browser`, `viewport`, `parallel_workers`, `api_mode`).
- `config/sites/<site>.yaml` — Site-specific adapters (e.g. `makemytrip.yaml`, `demo_store.yaml`) defining base URLs, domain modules, and credential keys.

Never put real secrets in the YAML files — set them as environment variables. See
`configuration-guide.md`'s **Credentials** section for the exact resolution order.

---

## 3. Preparing AI Test Assets (`orchestrator.py prepare`)

Instead of writing page objects and test scripts manually from scratch, use the AI Multi-Agent
Preparation Pipeline:

```bash
# Prepare UI test assets for a feature
python orchestrator.py prepare --suite ui --feature flight_search

# Prepare API test assets
python orchestrator.py prepare --suite api

# Force a clean rebuild instead of resuming from the last completed stage
python orchestrator.py prepare --suite ui --reset-state
```

The UI pipeline (15 stages — full detail in `framework-architecture.md`) generates:
1. Requirement Analysis (`artifacts/ui/requirement_analysis/`)
2. Website Exploration & Context (`artifacts/ui/website_exploration/`, `Web_context_files/website_context.md`)
3. Element Repositories (`element_repository/*.json`)
4. Three-File Split Page Objects (`pages/{feature}_generated.py`, `pages/{feature}_custom.py`, `pages/{feature}_page.py`)
5. Test Cases & Pytest Scripts (`tests/ui/test_{feature}.py`)

First run against a new site can take a few minutes if Stage 2 (Environment Validation) falls
back to manual browser capture — see `framework-architecture.md`'s Browser Profiles section.
Later runs reuse the captured profile automatically.

---

## 4. Executing Tests (`orchestrator.py execute` or `pytest`)

* **Run via Orchestrator (Recommended)**:
  ```bash
  python orchestrator.py execute --suite ui
  python orchestrator.py execute --suite api
  ```
* **Run via Pytest directly**:
  ```bash
  pytest tests/ui/ -v
  ```
* **Run on a specific environment**:
  ```bash
  pytest --env=uat
  ```
* **Run with Smart Rerun (impacted tests only)**:
  ```bash
  pytest --impacted-only
  ```

---

## 5. Writing Custom Page Actions & Tests

- **Custom Page Actions**:
  Edit `pages/<feature>_custom.py` to add custom assertions, special synchronization waits, or complex action helpers. **This file is never overwritten by subsequent pipeline runs** (generation only writes it if it doesn't already exist).
- **Accessing Locators & POM Methods**:
  Use auto-generated semantic action methods (`fill_<element>`, `click_<element>`, `select_<element>`, `check_<element>`) or `perform_action_on_<element>()`.

---

## 6. If Something Goes Wrong

Check `troubleshooting-guide.md` first — it covers the most common setup and runtime issues
(env vars not taking effect, Playwright MCP hanging on first run, bot-blocked sites, missing
browser binaries, where to find failure evidence). For anything about *why* a stage behaves the
way it does, `framework-architecture.md`'s **Known Limitations** section documents the pipeline's
current honest gaps rather than letting you discover them the hard way.
