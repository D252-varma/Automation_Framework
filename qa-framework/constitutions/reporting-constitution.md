# REPORTING CONSTITUTION
## Standards for Test Logs, Allure Reports, and Failure Evidence

This constitution governs the rules for logging, reporting, and evidence generation during test execution.

---

## PART 1 — PURPOSE & SCOPE

### What This Constitution Covers
- Allure report formatting, environment parameters, and metadata.
- Automated failure evidence capturing policies (screenshots, videos, traces).
- Logging format, levels (`DEBUG`, `INFO`, `WARNING`, `ERROR`), and destination paths.

### What This Constitution Does Not Cover
- Test script design and selectors (covered by the Automation Constitution).
- Pipeline integration setup (defined in `pipeline/`).

---

## PART 2 — CORE MANDATES & RULES

### 1. Traceability
* Test reports must indicate the exact environment (`qa`, `uat`, `prod`), base URL, browser type, and worker count used.
* Every test case in the report must map to its logs, making diagnostic reviews straightforward.

### 2. Failure Evidence
* Any failing test step must automatically attach the following diagnostics:
  * A clear screenshot of the page state at the exact moment of failure.
  * A video recording of the browser session.
  * A complete Playwright trace zip file (`.zip`) to allow timeline debugging.

### 3. Informative Reporting
* Reports must group test results logically by tags/markers (e.g. `ui`, `api`, `smoke`, `regression`).
* Test step descriptions should be human-readable and describe the actions being taken.

---

## PART 3 — METRIC TARGETS & CONFIGURATION

| Metric | Level | Destination | Purpose |
|---|---|---|---|
| Execution log | `DEBUG` | `logs/execution.log` | Deep troubleshooting / detailed test steps |
| Error / Failure | `ERROR` | `artifacts/` | Automatic screenshots, videos, and trace zips |
| Execution summary | `INFO` | Console Output | Live test progress monitoring |

### Failure Evidence Paths

| Artifact Type | Save Path | Allure Attachment Type |
|---|---|---|
| Screenshot | `artifacts/screenshots/{test_name}.png` | `AttachmentType.PNG` |
| Video | `artifacts/videos/{test_name}.webm` | `AttachmentType.WEBM` |
| Playwright Trace | `artifacts/traces/{test_name}.zip` | `AttachmentType.ZIP` |
