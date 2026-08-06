// Generic anti-automation-fingerprint masking, injected into every page of every Playwright
// MCP session via `--init-script` (see core/mcp_browser_client.py). Not website-specific — the
// same signals (navigator.webdriver, missing chrome.runtime, empty plugins/languages) are what
// most bot-detection scripts check regardless of which site is being explored.
Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
window.chrome = { runtime: {} };
Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3, 4, 5] });
Object.defineProperty(navigator, 'languages', { get: () => ['en-US', 'en'] });
