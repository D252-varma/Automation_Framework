# TESTING CONSTITUTION
## AI-Assisted Test Case Design, Coverage, and Assertion Quality

This constitution governs the design, scope, and quality of test cases generated for or executed in this repository. It is a binding set of rules for both developers and AI agents.

---

## PART 1 — PURPOSE & SCOPE

### What This Constitution Covers
- Best practices and standards for test case design.
- Coverage criteria for positive, negative, boundary, and security test scenarios.
- Rules for isolating test data from test scripts.
- Criteria for high-quality, descriptive assertions.

### What This Constitution Does Not Cover
- Test execution runner configurations (covered by pytest.ini).
- Browser startup/shutdown lifecycle details (managed by BrowserManager).
- CI/CD execution pipeline structure (defined in `pipeline/`).

### Input Requirements for Test Design
| Input Source | Role / Impact | Description |
|---|---|---|
| Requirement Spec | Mandatory | Determines target features, business logic, and acceptance criteria. |
| Page Objects | Mandatory | Informs the test case on available UI actions and page layouts. |
| Element Repository | Mandatory | Provides details of existing elements, locators, and interactive components. |

---

## PART 2 — CORE MANDATES & RULES

### 1. Test Case Independence *(STRICT)*
* Every test case must be completely self-contained. It must not rely on the side effects, state, or success of preceding tests.
* Ensure test setup and teardown routines prepare and clean up the state as required.

### 2. Test Coverage & Risk Assessment
* Test designs must cover all logical flows of a feature: positive paths, negative inputs, boundary conditions, and security validation.
* Prioritize tests based on critical paths and business risks.

### 3. Data-Driven Isolation
* Never hardcode test data directly into test scripts.
* Test cases must pull their inputs and expected outcomes from standardized configuration or data files (JSON, YAML, or Excel).

### 4. Assertion Quality
* Every test must include precise assertions with meaningful failure messages.
* Assertions should focus on both positive confirmation (successful actions) and state validations.

---

## PART 3 — TEST STRUCTURE & COMPLIANCE

AI-generated test cases must adhere to the following schema to ensure consistency:

```json
{
  "id": "TC_LOGIN_001",
  "type": "positive",
  "name": "Verify successful login with valid credentials",
  "preconditions": "User is on login page",
  "steps": [
    "Input 'standard_user' into username field",
    "Input 'secret_sauce' into password field",
    "Click login button"
  ],
  "expected": "User is navigated to the inventory/dashboard page"
}
```

### Good vs. Bad Practices

| Practice | Good Example | Bad Example |
|---|---|---|
| **Assertions** | `assert page.url == expected_url, f"Expected {expected_url} but got {page.url}"` | `assert True` |
| **Data Usage** | `username = DataLoader.get("valid_user")` | `username = "standard_user"` |
| **Independence** | Independent setups per test run | Reusing session states from previous runs |
