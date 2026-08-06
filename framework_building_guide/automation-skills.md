# Automation Skills Matrix

The technology and domain-knowledge surface this framework spans.

**Programming**: Python 3.10+

**Test Framework**: Pytest (`pytest-xdist` for parallel execution, `pytest-rerunfailures` for
retries)

**UI Automation**:
- Playwright Python SDK — deterministic test execution
- Playwright MCP (`npx @playwright/mcp`) — AI-driven exploration and element discovery (see
  `framework-architecture.md`)

**API Automation**: Playwright `APIRequestContext` (see `api-implementation.md`)

**Performance Testing**: Locust

**Design Patterns**: Page Object Model, Data-Driven Testing, per-site adapter pattern
(`config/sites/`)

**Configuration**: YAML, JSON, Excel

**Reporting**: Allure

**Logging**: Python `logging` module

**CI/CD**: GitHub Actions, Jenkins, Azure DevOps

**Version Control**: Git

**API Knowledge**: REST, OpenAPI, Swagger, schema/contract validation

**Test Design**: Positive, Negative, Boundary, Security, Exploratory Testing

**AI-Assisted Testing**:
- Constitution-driven agents (`constitutions/`, `agents/base_agent.py`)
- Multi-agent orchestrated pipeline (`orchestrator.py`) — Requirement Analysis, Website
  Exploration, Context/Business-Flow Generation, Element Discovery, Test Case Generation,
  Automation Script Generation, Review
- Self-healing locator execution (`core/recovery_engine.py`)
- AI-driven failure classification (`core/defect_classifier.py`, `core/defect_manager.py`)

**Documentation**: Markdown, architecture/config/testing/troubleshooting standards (see
`framework-architecture.md`'s "Where to Go Next")
