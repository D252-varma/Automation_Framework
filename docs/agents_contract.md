# AI Agent Contracts & Responsibilities

This document defines the interface contracts, input/output formats, and recovery behaviors of the AI agents within the framework.

**Site adapters**: The website an agent targets is never hardcoded. `qa-framework/config/sites/<site_id>.yaml` holds each website's identity (display name, domain, modules, base URLs, credential key names, known error-page patterns); the active env config selects one via `site: <site_id>`. Every agent's offline/fallback template below (used when the LLM call fails or is unavailable) is generated from that active site's adapter rather than from a fixed website's business domain — see `ConfigManager.get_site_config()`.

---

## 1. Requirement Analysis Agent (`RequirementAgent`)
*   **Responsibilities**: Analyzes the raw `requirements.md` file, identifies the core feature scope, extracts modules, and produces a structured JSON output of targets.
*   **Input Contract**:
    ```python
    raw_markdown: str # Contents of requirements.md
    ```
*   **Output Contract**:
    ```json
    {
      "feature": "movie_ticket_booking",
      "module": "Movies",
      "page_path": "/movies/dune-part-two/book",
      "flows": [
        "Select theatre and showtime",
        "Select seats and order food",
        "Complete payment flow"
      ]
    }
    ```
*   **Failure Mode**: Fallback to a parsed offline feature template if the LLM is rate-limited or fails.

---

## 2. Website Exploration Agent (`WebsiteExplorationAgent`)
*   **Responsibilities**: Performs automated crawler walks on the web application UI to record discovered pages and element paths.
*   **Input Contract**:
    ```python
    page_path: str # Starting relative URL path
    ```
*   **Output Contract**:
    ```json
    {
      "pages_crawled": ["/movies", "/movies/booking", "/payment"],
      "interactive_elements_discovered": 47
    }
    ```

---

## 3. Website Context Agent (`WebsiteContextAgent`)
*   **Responsibilities**: Ingests explored page metadata and designs a global hierarchical map representation of the application paths and navigation modules.
*   **Input Contract**:
    ```python
    exploration_data: Dict[str, Any] # Discovered page paths and actions
    ```
*   **Output Contract**:
    ```markdown
    # Website Context Map
    - Modules: [Movies, Events, Sports, Offers, Profile]
    - Entrypoints:
      - Movies: /movies
      - Payment: /checkout
    ```
*   **Failure Mode**: Falls back to a markdown template built from the active site adapter's `display_name`/`domain`/`modules` (no fixed business domain assumed).

---

## 4. Test Case Generation Agent (`TestcaseAgent`)
*   **Responsibilities**: Merges multi-source documents and runs a 13-phase AI reasoning workflow to generate comprehensive UI test scenarios.
*   **Input Contract**:
    ```python
    structured_scenarios: Dict[str, Any] # Dictionary containing combined requirement, flow, and elements context.
    ```
*   **Output Contract**:
    ```json
    {
      "status": "success",
      "markdown_output": "# Markdown Test Plan...",
      "json_output": [
        {
          "Test Case ID": "TC_001",
          "Test condition": "Positive",
          "Test case description": "Verify ticket reservation happily...",
          "Test steps": "1. Navigate... 2. Select...",
          "Expected result": "Reservation completes...",
          "Priority": "Critical",
          "Automation feasibility": "Yes"
        }
      ]
    }
    ```
*   **Failure Mode**: Fallback to standard offline test templates generating at least 9 scenarios per feature target.
