# Architecture & Workflow Diagram

This document outlines the architectural structure and workflow transitions of the **Intelligent Automation Platform QA Framework**.

## Project Index & File Layout
*   `qa-framework/`
    *   `orchestrator.py`: Lifecycle coordinator. Entry point for preparation and execution.
    *   `agents/`: Specialized AI agents executing discrete analysis tasks.
        *   `base_agent.py`: Interface parent managing rate-limited Gemini calls.
        *   `requirement_agent.py`: Analyzes `requirements.md` to output feature scope.
        *   `testcase_agent.py`: Runs the 13-phase test case generation loop.
        *   `website_exploration_agent.py`: Automates browser crawls.
        *   `website_context_agent.py`: Generates the global hierarchy website context.
    *   `core/`: Core utility systems.
        *   `browser_manager.py`: Playwright browser and context pool management.
        *   `config_manager.py`: Parses environment YAML configurations securely.
        *   `defect_manager.py`: Automated failure analyzer and evidence package assembler.
        *   `execution_memory.py`: Persists popup strategies, cookie maps, and healed locators.
    *   `config/`: YAML environment files.
        *   `qa.yaml`, `uat.yaml`, `prod.yaml`

---

## Architecture Flow Diagram

```mermaid
graph TD
    A[requirements.md] --> B(Requirement Agent)
    B --> C[Requirement Analysis]
    C --> D(Website Exploration Agent)
    D --> E[Interactive Element Discovery]
    E --> F(Website Context Agent)
    F --> G[Website Context Model]
    G --> H(Test Case Agent)
    H --> I[13-Phase Test Cases Plan]
    I --> J(POM & Script Generator Agents)
    J --> K[test_*.py Scripts & POMs]
```

## Test Execution Lifecycle

```mermaid
sequenceDiagram
    participant Orchestrator
    participant Validator as Dependency Validator
    participant Pytest as Pytest Runner
    participant DM as Defect Manager
    participant Memory as Execution Memory

    Orchestrator->>Validator: Validate configs & generated POM/Scripts
    Validator-->>Orchestrator: Validation Succeeded
    Orchestrator->>Pytest: Invoke tests/ui with specific markers
    activate Pytest
    Pytest->>Memory: Load previous successful state / cookies
    Pytest->>Pytest: Execute Test steps (Playwright)
    alt Failure Intercepted
        Pytest->>DM: Handle failure report & attachments
        DM->>DM: Capture Trace/Video/Screenshot
        DM->>DM: Predict Severity/Priority/RCA
        DM->>DM: Rebuild Dashboards & Packages
    else Test Passed
        Pytest->>Memory: Update cookie/popup learning parameters
    end
    Pytest-->>Orchestrator: Complete execution run
    deactivate Pytest
    Orchestrator->>DM: Package evidence & Build Allure reports
```
