# Coding Standards & Style Guide

This guide establishes the coding conventions and practices enforced in this project.

## 1. Python Style Guidelines
* Adhere to PEP 8 style standards (naming, layout, formatting).
* Use explicit, clear variable and method names.
* Use type hints for function signatures wherever possible.
* Absolute imports throughout (`from core.config_manager import ConfigManager`, not relative).

## 2. Page Object Model Structure
* Page classes must represent a page or a major component and inherit from `BasePage`.
* Page methods should contain actions (e.g. click, fill) and state checks (e.g. visibility, text extraction).
* Never perform assertions inside Page Object files. Keep assertions in test files.

## 3. Element Selector Guidelines
* Never hardcode raw string selectors in page objects or tests.
* Keep all selector definitions inside `element_repository/*.json` files.
* Prefer stable locators in the following order:
  1. Role (`get_by_role`)
  2. Label (`get_by_label`)
  3. Placeholder (`get_by_placeholder`)
  4. TestId (`get_by_testid`)
  5. CSS Selector
  6. Relative XPath
  7. Absolute XPath (for debug only)

## 4. Site-Specific Logic

Never hardcode a website's URL, domain text, selector, or credential key name into `core/`,
`orchestrator.py`, or an agent — those layers must work for any site. Anything genuinely specific
to one website belongs in that site's `config/sites/<site_id>.yaml` adapter (see
`configuration-guide.md`). If you find yourself writing `if site == "makemytrip":` anywhere
outside `config/sites/`, that's a sign the adapter layer is missing a field it should have
instead.
