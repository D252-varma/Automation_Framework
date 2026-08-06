# TEST CASE GENERATION CONSTITUTION
## Guidelines for AI-Assisted Test Case and Test Data Generation

This constitution governs the rules, processes, and formats for generating automated test cases and corresponding test data from requirements. It must be read before every test case design session.

---

## PART 1 — PURPOSE & SCOPE

### What This Constitution Covers
- Generating comprehensive positive, negative, and boundary test scenarios.
- Separating test steps from the test data.
- Supplying mock/test data in JSON or CSV format.
- Outputting test cases into editable formats (Markdown, CSV, JSON) so manual additions are easy.
- Ensuring zero repetition or redundancy in test coverage.

### What This Constitution Does Not Cover
- Test execution commands or test runner configurations (covered by reporting and testing constitutions).
- Element location strategies (covered by the automation constitution).

---

## PART 2 — GENERATION PROTOCOLS & HIGH STANDARDS

### 1. Cover All Scenario Categories PER SCENARIO
For **every single scenario or use case** listed in the requirements, AI agents must produce test cases across all mandatory categories:
- **Positive Scenarios (Happy Paths)**: The scenario succeeds under valid, standard inputs and user flows.
- **Negative Scenarios (Error Paths)**: Graceful handling of invalid inputs, unauthorized access, missing data, or broken states.
- **Boundary Scenarios (Edge Cases)**: Inputs at extreme values — minimum, maximum, zero, empty, one more/less than the limit, etc.
- **Security Scenarios (Access Paths)**: Verification of authentication gates, session expiry, CSRF, masked entries, and role-based access.

### 2. Mandatory Minimum Per Scenario
- Each scenario/use case in the requirements file MUST produce **at minimum 4–6 test cases** across the four categories above.
- With 4 scenarios in a requirements file, the total minimum test case count is **16 to 24 test cases**.
- Test case counts **below 10 are always insufficient** for any requirements module and must be treated as an incomplete generation pass.

### 3. Coverage Matrix — Per-Scenario Enumeration
Before generating, build a mental **coverage matrix**:
```
Scenario Name | Positive | Negative | Boundary | Security
---------------------------------------------------------
Scenario 1    |  2–3     |  2–3     |  2–3     |  1–2
Scenario 2    |  2–3     |  2–3     |  2–3     |  1–2
...
```
Generate test cases to fill every cell of this matrix.

### 4. Explore Every Sub-Variation Within a Scenario
Within each scenario category:
- For **positive**: vary quantities, input formats, user roles, device types.
- For **negative**: invalid type, null, empty, too long, special characters, network error, session expired.
- For **boundary**: test exactly at the limit, 1 below, 1 above the defined limit.
- For **security**: unauthenticated access, expired token, session hijack attempt, direct URL navigation without login.

### 5. High Density and Non-Repetition
- Generate as many test cases as possible to maximize coverage — always aim for more rather than fewer.
- Avoid duplicate test cases. Every test case must test a **distinct flow, boundary, validation, or combination**.
- Use sequential numbering: `TC_001`, `TC_002`, ... across all scenarios, never reset per category.

### 6. Separation of Test Data
- Never embed test data inside the test case descriptions or steps.
- Provide a dedicated, standalone **Test Data Block** in JSON or CSV format mapping user inputs, credentials, and expected outcomes.

---

## PART 3 — OUTPUT SCHEMAS & FORMATS

### 1. Test Case Specification (Editable Markdown File: `test_data/test_cases_{feature}.md`)
Save the test case inventory in a markdown file with a structured checklist format to support manual edits:

```markdown
# Test Cases for [Feature Name]

## Positive Scenarios
- [ ] **TC_001_Valid_Login**
  * **Preconditions**: ...
  * **Steps**: ...
  * **Expected Result**: ...

## Negative Scenarios
- [ ] **TC_002_Invalid_Password**
  * **Preconditions**: ...
  * **Steps**: ...
  * **Expected Result**: ...
```

### 2. Test Data File (JSON File: `test_data/test_data_{feature}.json`)
**Canonical schema: a single flat JSON array of test case objects — never a dict keyed by
category.** This is the one schema every stage that touches this file (Test Case Generation,
which writes it, and Automation Script Generation, which reads it) must agree on; do not nest
cases under `"positive_cases"`/`"negative_cases"`/or any other category key. Category (positive,
negative, boundary, security, etc.) is a *field on each case object* (`"Test condition"`), not a
top-level grouping — this is how a single flat list still fully satisfies Part 2's "cover all
scenario categories" requirement:

```json
[
  {
    "Test Case ID": "TC_001",
    "Test case description": "Valid login with standard user credentials",
    "Test condition": "Positive",
    "Test steps": ["Navigate to login page", "Enter valid username and password", "Submit"],
    "Expected result": "User is redirected to the inventory page",
    "expected_url": "/inventory.html",
    "username": "standard_user",
    "password": "secret_sauce"
  },
  {
    "Test Case ID": "TC_002",
    "Test case description": "Login fails with an incorrect password",
    "Test condition": "Negative",
    "Test steps": ["Navigate to login page", "Enter valid username, wrong password", "Submit"],
    "Expected result": "An error message is shown and the user is not logged in",
    "expected_error": "Username and password do not match",
    "username": "standard_user",
    "password": "wrong_password"
  }
]
```

A consuming test script loads this file and parametrizes over it **directly** — e.g.
`@pytest.mark.parametrize("data", DataLoader.load_json("test_data_{feature}.json"))` — filtering
on `data["Test condition"]` if a test needs to target one category specifically, rather than
indexing into a dict of pre-split categories.
