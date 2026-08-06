# AUTOMATION CONSTITUTION
## Standards for Automated Test Script Implementation & POM Compliance

This constitution defines the mandatory implementation guidelines for all Playwright automated test scripts and Page Objects. 

---

## PART 1 — PURPOSE & SCOPE

### What This Constitution Covers
- Strict rules for Page Object Model (POM) structure.
- Element locator strategy, priority ranking, and storage rules.
- Explicit wait strategies and page stabilization.
- Logging guidelines for element interactions.

### What This Constitution Does Not Cover
- Test case design and criteria (covered by the Testing Constitution).
- Security policies on credentials (covered by the Security Constitution).

---

## PART 2 — CORE MANDATES & RULES

### 1. Page Object Model (POM) Compliance
* All UI interactions must go through Page Objects that inherit from `BasePage`.
* Page objects must only expose actions, navigation, and element state checks. They must **never** contain assertions or test logic.

### 2. Element Locator Centralization
* Raw locator strings (CSS, XPath, IDs) must never be hardcoded in test scripts or page class methods.
* All locators must be defined in the central `element_repository/*.json` file corresponding to the Page Object.
* Locators must be fetched dynamically using `self.get_element("locator_name")` or the healing framework.

### 3. Explicit and Dynamic Waits
* Never use hardcoded sleeps (`time.sleep()` or `page.wait_for_timeout()`).
* Always use Playwright's automatic waiting and explicit web driver wait APIs (`wait_for_selector`, `wait_for_state`, etc.) to ensure tests are stable and performant.

### 4. Execution Logging
* Every action (clicks, text entries, page loads) must be recorded using the centralized `LoggerManager` at the appropriate log levels (`DEBUG` or `INFO`).

---

## PART 3 — LOCATOR PRIORITY & STRATEGIES

When creating locators, they must follow the priority list below:

| Priority | Selector Type | Example |
|---|---|---|
| 1 | Role | `get_by_role('button', name='Login')` |
| 2 | Label | `get_by_label('Username')` |
| 3 | Placeholder | `get_by_placeholder('Enter your password')` |
| 4 | Test ID | `get_by_testid('submit-btn')` |
| 5 | CSS Selector | `locator('input.btn-login')` |
| 6 | Relative XPath | `locator('//div[@class="login-box"]//input')` |
| 7 | Absolute XPath | `/html/body/div/form/button` (Debug Only) |

### Good vs. Bad Practices

```python
# GOOD: Using framework API and Page Objects
login_page.login(username, password)

# BAD: Hardcoding raw locator strings inside a test script
page.locator("input#user-name").fill("standard_user")
```
