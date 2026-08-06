# Smart Element Discovery Engine (SEDE) v2 & Table Abstraction Architecture

## Objective
The Smart Element Discovery Engine (SEDE) v2 is the core discovery and locator generation
mechanism of the framework (`utilities/auto_element_capturer.py`, Stage 9 —
"Element Discovery (SEDE)" — of the UI `prepare` pipeline). It eliminates manual locator
recording and provides an automated DOM/Shadow DOM/iframe/Table crawling engine that constructs
scored and validated self-healing locators.

---

## Browser Driver: Playwright MCP, Not the Raw SDK

SEDE's live capture is AI-reasoning/discovery work, not deterministic execution of an
already-generated script — per this project's browser-automation convention (see
`framework-architecture.md`), it drives the browser through **Playwright MCP**
(`core/mcp_browser_client.py`), not the raw Playwright Python SDK.

This has one specific implication worth knowing: MCP's `browser_evaluate` tool only runs JS
against the current page or a single element, with no concept of "run this in a specific
iframe's context." SEDE's crawler needs exactly that (`page.frames()`, then
`frame.evaluate(...)` per frame, to build correct `frame_locator(...)` chains for nested
iframes) — so it uses MCP's `browser_run_code_unsafe` tool instead, which hands the crawler a
real Playwright-JS-API `page` object server-side and lets it call `page.frames()` directly, in
one round trip. The frame-iteration and locator-generation logic itself is unchanged from the
original raw-Playwright design described below — only how the browser is driven changed.

Session reuse (a per-site captured profile, or a saved `storage_state`) is resolved the same way
as Stage 5's exploration agent — see `framework-architecture.md`'s Playwright MCP section.

---

## High-Level Flow
```text
Launch via Playwright MCP (per-site profile / storage_state / isolated session)
     │
     ▼
Navigate Page (Headless/Headed, per config)
     │
     ▼
Crawl DOM + Shadow DOM + Nested iFrames (per-frame, via browser_run_code_unsafe)
     │
     ▼
Scan & Extract Complex Tables (Grids/AG Grid)
     │
     ▼
Generate Candidate Locators (Role, Label, TestID, XPath, etc.)
     │
     ▼
In-Browser XPath Uniqueness Validation (Snapshot Count == 1)
     │
     ▼
Compute Confidence Scores (Role: 95%, CSS: 80%, relative_xpath: 70%, abs_xpath: 10%)
     │
     ▼
Write to JSON Repository + Generate Markdown Documentation + Discovery-Mode Provenance
```

---

## Discovery-Mode Provenance

Live capture can fail (site unreachable, blocked, navigation error). `capture_elements()` never
lets that become a hard pipeline failure — instead it falls through a labeled chain and records
*which* path was actually taken, so a degraded result never silently masquerades as a fresh live
capture:

1. **`live_discovery`** — the live crawl succeeded against the real target URL.
2. **`cached_discovery`** — live capture failed; an existing `element_repository/{feature}.json`
   from a prior run was reused as-is.
3. **`imported_discovery`** — no existing repository either; seeded from another page's
   repository as a starting point.
4. **`ai_reconstruction`** — nothing to fall back to at all; a minimal, hand-authored placeholder
   repository was written (a couple of generic elements only — never a page-specific guess).

The chosen mode and the reason are written to
`element_repository/docs/{feature}_discovery_meta.json`, and `orchestrator.py` appends a warning
to the run's summary whenever the mode isn't `live_discovery`. **Known gap**: nothing downstream
(Element Repository Generation, Page Object Generation, POM Validation) currently reads this
label before proceeding — see `framework-architecture.md`'s Known Limitations. If you're
debugging a generated test script that looks wrong, check this file before assuming a locator
bug — it may simply never have seen the real page.

---

## JSON Repository Structure (V2)

Each repository file (e.g., `login_page.json`) maps element names to their ranked locator strategies:

```json
{
    "username_input": {
        "preferred": {
            "strategy": "testid",
            "value": "locator('[data-test=\"username\"]')",
            "confidence": 100
        },
        "fallbacks": [
            {
                "strategy": "testid",
                "value": "get_by_testid('username')",
                "confidence": 95
            },
            {
                "strategy": "css",
                "value": "locator('#user-name')",
                "confidence": 90
            },
            {
                "strategy": "placeholder",
                "value": "get_by_placeholder('Username')",
                "confidence": 90
            }
        ],
        "debug": {
            "absolute_xpath": "/html/body/div/form/input"
        }
    }
}
```

---

## Complex Table Detection & Abstraction

### Table Repository Layout
Dynamic tables are crawled and stored with their column headers and row action templates containing `{row_identifier}`:

```json
{
    "users_table_table": {
        "headers": ["Name", "Email", "Role", "Actions"],
        "rows": "dynamic",
        "actions": {
            "edit_button": {
                "preferred": {
                    "strategy": "relative_xpath",
                    "value": "//tr[td[contains(.,'{row_identifier}')]]//button[@title='Edit']",
                    "confidence": 70
                },
                "fallbacks": [
                    {
                        "strategy": "relative_xpath",
                        "value": "//tr[td[contains(.,'{row_identifier}')]]//button",
                        "confidence": 60
                    }
                ]
            }
        }
    }
}
```

### Table Abstraction Layer API
Page Objects consume tables dynamically using a `Table` helper class:
```python
# Instantiating the table component
users_table = page.get_table("users_table_table")

# Executing row actions dynamically by business data rather than index
users_table.click_action(row_identifier="Deepak", action="edit_button")
```

---

## Self-Healing Locator Execution

When Page Objects execute actions (`click`, `fill`, `get_text`, `is_visible`, `wait_for_element`), they run through a self-healing pipeline:

1. **Attempt Preferred**: Evaluate the highest confidence locator strategy.
2. **Attempt Fallbacks**: Sequentially cycle through fallback candidates (CSS, Role name, Placeholder, Relative XPath) if previous attempts time out or throw errors.
3. **Attempt Absolute XPath**: Optionally evaluate absolute XPath if enabled via `enable_absolute_xpath: true` in environment configurations.
4. **Declare Failure**: Throw error if all candidate paths fail.

This self-healing execution itself runs during deterministic test execution (Pytest, via
`pages/base_page.py` and `core/recovery_engine.py`) — the raw Playwright SDK, not Playwright MCP,
per the browser-driver convention in `framework-architecture.md`.
