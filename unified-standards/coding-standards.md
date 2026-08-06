coding-standards.md

Enterprise QA Automation Framework

Coding Standards and Development Guidelines

⸻

Purpose

This document defines the mandatory coding standards for the automation framework.

All developers and AI agents must follow these standards.

The goals are:

* Consistency
* Maintainability
* Scalability
* Readability
* Reusability

⸻

General Principles

Every implementation must follow:

1. Single Responsibility Principle
2. DRY (Don’t Repeat Yourself)
3. Reusability First
4. Configuration Driven Design
5. Data Driven Design
6. Centralized Locator Management
7. Centralized Logging
8. Centralized Reporting

⸻

Folder Standards

Required structure:

qa-framework/

├── config/
├── core/
├── pages/
├── tests/
├── api/
├── utilities/
├── element_repository/
├── logs/
├── reports/
├── artifacts/
├── test_data/
├── locust/
├── pipeline/
├── docs/
├── constitutions/

No developer may create arbitrary top-level folders.

⸻

Python Standards

Python Version:

3.11+

Follow:

PEP8

Maximum line length:

120 characters

Use type hints whenever possible.

Example:

def login(username: str, password: str) -> None:

⸻

Naming Conventions

Files

Use snake_case.

Correct:

login_page.py

api_client.py

config_manager.py

Incorrect:

LoginPage.py

Login_Page.py

loginPage.py

⸻

Classes

Use PascalCase.

Correct:

LoginPage

BrowserManager

ApiClient

Incorrect:

loginPage

browser_manager

⸻

Methods

Use snake_case.

Correct:

perform_login()

capture_screenshot()

get_user_token()

Incorrect:

PerformLogin()

performLogin()

⸻

Variables

Use snake_case.

Correct:

base_url

login_button

user_token

Incorrect:

baseURL

loginButton

UserToken

⸻

Documentation Standards

Every public class requires documentation.

Example:

“””
Handles login page operations.
“””

Every public method requires documentation.

Example:

“””
Perform login using supplied credentials.
“””

⸻

Configuration Standards

Configuration must NEVER be hardcoded.

Forbidden:

base_url = “https://qa.app.com”

timeout = 30

Required:

ConfigManager.get(“base_url”)

ConfigManager.get(“timeout”)

All configurable values must exist inside YAML files.

⸻

Environment Management

Supported environments:

qa

uat

prod

Environment switching must happen through configuration.

No code changes allowed during environment changes.

⸻

Page Object Model Standards

Page Objects contain:

* Actions
* Navigation
* Element Access

Page Objects must NOT contain:

* Test Cases
* Assertions
* Test Data

⸻

Correct Example

class LoginPage:

def login(self):
    pass

⸻

Incorrect Example

class LoginPage:

def login(self):
    assert True

Assertions do not belong in page objects.

⸻

Locator Standards

Locators must NEVER be stored directly in page objects.

Forbidden:

self.login_button = page.locator(”#login”)

Required:

Locator Repository

element_repository/login_page.json

⸻

Locator Priority

Priority Order:

1. get_by_role()
2. get_by_label()
3. get_by_placeholder()
4. get_by_testid()
5. locator()
6. xpath

XPath should only be used when no alternative exists.

⸻

Element Capturing Standards

Playwright Codegen must be used only for locator discovery.

Playwright Codegen must NOT generate test scripts.

Allowed:

Capture Locator

Generate Repository Entry

Forbidden:

Generate Automation Scripts

Store Generated Scripts

⸻

Locator Repository Standards

One file per page.

Correct:

login_page.json

dashboard_page.json

checkout_page.json

Incorrect:

all_locators.json

master_locator_file.json

⸻

Test Standards

Every test must:

* Have clear name
* Be independent
* Be repeatable
* Be environment agnostic

⸻

Test Naming Convention

Correct:

test_valid_login()

test_invalid_password()

test_checkout_success()

Incorrect:

test1()

login()

verify()

⸻

Data Driven Testing Standards

Test data must be external.

Supported:

JSON

YAML

Excel

Forbidden:

Embedded test data.

Example of forbidden:

username = “admin”

password = “admin123”

inside test files.

⸻

Assertion Standards

Assertions belong only in:

tests/

Never inside:

pages/

utilities/

core/

⸻

API Standards

All API testing must use:

Playwright APIRequestContext

Requests library is prohibited.

⸻

API Structure

api/

├── api_client.py
├── payload_builder.py
├── validators.py

⸻

API Validation Standards

Every API test must validate:

Status Code

Response Body

Response Schema

Business Rules

⸻

Authentication Standards

Tokens must never be hardcoded.

Tokens must never be stored in source code.

Use:

Environment Variables

Secret Managers

Pipeline Variables

⸻

Logging Standards

Every important action must be logged.

Examples:

Browser Launch

Navigation

Form Submission

API Request

API Response

Assertions

Failures

⸻

Log Levels

DEBUG

INFO

WARNING

ERROR

⸻

Failure Logging

Every failure must contain:

Timestamp

Environment

Test Name

Locator

Error Message

Stack Trace

⸻

Screenshot Standards

Capture screenshots automatically on failure.

Naming Convention:

test_name_timestamp.png

Example:

test_login_20260715_101500.png

⸻

Reporting Standards

Allure is mandatory.

Every report must contain:

Execution Summary

Passed

Failed

Skipped

Screenshots

Logs

Environment Information

⸻

Retry Standards

Use:

pytest-rerunfailures

Maximum retries:

2

Retries should only target transient failures.

Retries must not hide real defects.

⸻

Parallel Execution Standards

Use:

pytest-xdist

Worker count must come from configuration.

Do not hardcode worker counts.

⸻

Utility Standards

Utilities must be generic.

Correct:

read_json()

capture_screenshot()

generate_random_email()

Incorrect:

login_page_json_reader()

checkout_email_generator()

Utilities must remain reusable.

⸻

Exception Handling Standards

Never swallow exceptions.

Forbidden:

try:
pass
except:
pass

Required:

Log exception.

Raise meaningful error.

⸻

Performance Testing Standards

Performance testing must use:

Locust

Supported Test Types:

Smoke

Load

Stress

Spike

Peak

⸻

CI/CD Standards

Pipeline execution must support:

UI

API

Performance

Reports

Artifacts

⸻

Security Standards

Never commit:

Passwords

Tokens

Secrets

API Keys

Certificates

Private Keys

⸻

AI Agent Standards

All AI-generated code must:

Follow architecture documents

Follow constitution files

Follow coding standards

Reuse existing framework components

Avoid duplicate implementations

Generate documentation

Generate logging

Generate error handling

⸻

Pull Request Standards

Every pull request must contain:

Description

Execution Evidence

Report Link

Updated Documentation

⸻

Code Review Checklist

Before approval verify:

✓ No hardcoded values

✓ Uses configuration manager

✓ Uses locator repository

✓ Uses page objects

✓ Uses logging

✓ Uses reporting

✓ Uses DDT

✓ Uses framework utilities

✓ Documentation updated

✓ Standards followed

⸻

Definition of Done

A feature is considered complete only if:

✓ Code implemented

✓ Tests passing

✓ Logs generated

✓ Reports generated

✓ Documentation updated

✓ Coding standards followed

✓ Constitution requirements satisfied

✓ Review approved

No exception allowed.