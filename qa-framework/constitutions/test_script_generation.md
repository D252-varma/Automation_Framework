# TEST SCRIPT GENERATION CONSTITUTION
## Guidelines for AI-Assisted Playwright Test Script Coding

This constitution defines standards for translating test cases into clean, executable, and robust Python Playwright scripts.

---

## PART 1 — PURPOSE & SCOPE

### What This Constitution Covers
- Generating Pytest test scripts using framework Page Objects.
- Loading test data dynamically from JSON/CSV files (Data-Driven Testing).
- Following clean code standards, dynamic wait mechanisms, and reporting attachments.

### What This Constitution Does Not Cover
- Manual test case planning (covered by the Test Case Generation Constitution).
- Browser launch settings (managed by core BrowserManager).

---

## PART 2 — CODING STANDARDS & SCRIPT PATTERNS

### 1. Page Object Model (POM) Usage
* Script must instantiate page objects and call only page actions.
* Never call raw Playwright page APIs (like `page.click` or `page.fill`) directly inside the test file if a Page Object is available.

### 2. Data-Driven Testing (DDT) Integration
* All test inputs must be parameterized and loaded from `test_data/test_data_{feature}.json`.
* Do not embed usernames, passwords, or configuration constants in test methods.

### 3. Setup and Teardown Isolation
* Utilize pytest fixtures to set up context and isolate tests.
* Ensure all tests run independently in parallel using pytest-xdist.

---

## PART 3 — COMPLIANT SCRIPT SCHEMA

All generated pytest files must adhere to this standard pattern.

**`test_data_{feature}.json`'s schema (see the Test Case Generation Constitution, Part 3 §2, for
the authoritative definition) is always a flat JSON array of test case objects — never a dict
keyed by category (no `"positive_cases"`/`"negative_cases"`/etc.). Load it and parametrize over
it directly; never index into it with `[...]` or `.get(...)`. If a test needs to target one
category specifically, filter on each case's own `"Test condition"` field instead.**

```python
import pytest
from pages.login_page import LoginPage
from utilities.data_loader import DataLoader

# Load test data — a flat list of test case objects; parametrize directly, no category indexing.
login_data = DataLoader.load_json("test_data_login.json")
positive_cases = [d for d in login_data if d.get("Test condition") == "Positive"]

@pytest.mark.ui
@pytest.mark.parametrize("data", positive_cases)
def test_positive_flows(page, data):
    """Executes happy path user flows based on test cases."""
    login_page = LoginPage(page)
    login_page.navigate()
    login_page.login(data["username"], data["password"])
    assert page.url.endswith(data["expected_url"]), f"Navigation failure: expected end with {data['expected_url']}"
```
