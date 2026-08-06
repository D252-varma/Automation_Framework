import asyncio
import contextlib
import json
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from core.browser_manager import BrowserManager
from core.config_manager import ConfigManager
from core.logger_manager import LoggerManager

logger = LoggerManager.get_logger("mcp_browser_client")

_STEALTH_INIT_SCRIPT = str(Path(__file__).parent / "mcp_assets" / "stealth_init_script.js")

# Pinned rather than "@playwright/mcp@latest": with "@latest", every single launch makes npx hit
# the npm registry to check for a newer version even when the package is already cached, adding
# an avoidable network dependency to every run. Bump this deliberately when upgrading.
_MCP_PACKAGE_SPEC = "@playwright/mcp@0.0.78"

# How long __aenter__ will wait for the MCP server subprocess to spawn and complete its
# handshake before giving up. Without this, a stuck npx (most commonly: first-run "Ok to
# proceed? (y)" install prompt reading from a pipe instead of a TTY, which can never be
# answered) hangs the calling stage forever with no error and no visible child process.
_HANDSHAKE_TIMEOUT_SECONDS = 60

# @playwright/mcp's --browser flag takes channel-style names, not Playwright's "chromium"/
# "webkit" project names — everything else in this framework's config uses ConfigManager's
# "browser" key (see BrowserManager._get_browser_type), so this maps between the two.
_BROWSER_CHANNEL_MAP = {"chromium": None, "chrome": "chrome", "firefox": "firefox", "webkit": "webkit", "msedge": "msedge"}


class PlaywrightMCPClient:
    """
    Async client for the standalone Playwright MCP server (`npx @playwright/mcp`).

    Project convention: anything that requires AI reasoning, exploration, or discovery (e.g.
    WebsiteExplorationAgent, the Smart Element Discovery Engine) drives the browser through this
    client instead of the raw Playwright Python SDK. Deterministic execution of already-generated
    test scripts stays on the Playwright Python SDK via core/browser_manager.py and
    conftest.py's fixtures. See CLAUDE.md.

    Session reuse is resolved generically from a site name — no website-specific logic here. In
    priority order: a browser profile captured by Stage 2's environment fallback
    (core/browser_profile_manager.py, via --user-data-dir), then a saved storage_state
    (core/session_manager.py, via --isolated --storage-state), then a fresh isolated session.
    """

    def __init__(self, site_name: str = "default", storage_state_override: Optional[str] = None):
        self.site_name = site_name
        self._storage_state_override = storage_state_override
        self._stack: Optional[contextlib.AsyncExitStack] = None
        self._stderr_file = None
        self.session: Optional[ClientSession] = None

    def _build_args(self) -> List[str]:
        args: List[str] = ["-y", _MCP_PACKAGE_SPEC, "--no-sandbox", "--init-script", _STEALTH_INIT_SCRIPT]

        if BrowserManager._resolve_launch_options()["headless"]:
            args.append("--headless")

        viewport_width = ConfigManager.get("viewport.width", 1280)
        viewport_height = ConfigManager.get("viewport.height", 720)
        args += ["--viewport-size", f"{viewport_width}x{viewport_height}"]

        user_agent = ConfigManager.get("browser_profile.user_agent")
        if user_agent:
            args += ["--user-agent", user_agent]

        browser_name = ConfigManager.get("browser", "chromium").lower()
        channel = _BROWSER_CHANNEL_MAP.get(browser_name)
        if channel:
            args += ["--browser", channel]

        if self._storage_state_override:
            args += ["--isolated", "--storage-state", self._storage_state_override]
        else:
            from core.browser_profile_manager import BrowserProfileManager
            if BrowserProfileManager.has_profile(self.site_name):
                args += ["--user-data-dir", str(BrowserProfileManager.profile_dir(self.site_name))]
            else:
                from core.session_manager import SessionManager
                storage_state = SessionManager.get_fresh_state_path(self.site_name)
                if storage_state:
                    args += ["--isolated", "--storage-state", storage_state]
                else:
                    args += ["--isolated"]

        return args

    async def __aenter__(self) -> "PlaywrightMCPClient":
        # Resolve the executable up front instead of handing the bare string "npx" to the
        # subprocess layer: if it's missing (wrong PATH, Node not installed for whatever
        # environment this process is actually running under), fail immediately with a clear
        # message rather than however `create_subprocess_exec` happens to fail two layers down.
        npx_path = shutil.which("npx")
        if not npx_path:
            raise RuntimeError(
                "PlaywrightMCPClient: 'npx' was not found on PATH. Playwright MCP requires "
                "Node.js/npx to be installed and visible to this process. Run `node -v && npx -v` "
                "in the same environment/shell that launches the framework to verify."
            )

        params = StdioServerParameters(command=npx_path, args=self._build_args())
        logger.info(f"[PlaywrightMCPClient] Launching Playwright MCP server for site '{self.site_name}'...")

        # `errlog` is wired directly into the child process's stderr fd by anyio (a real OS pipe,
        # not something we can intercept at the Python level with a plain file-like object), so
        # a real backing file is needed to be able to read it back afterwards for diagnostics.
        self._stderr_file = tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace")

        async def _connect() -> None:
            self._stack = contextlib.AsyncExitStack()
            await self._stack.__aenter__()
            read, write = await self._stack.enter_async_context(stdio_client(params, errlog=self._stderr_file))
            self.session = await self._stack.enter_async_context(ClientSession(read, write))
            await self.session.initialize()

        try:
            await asyncio.wait_for(_connect(), timeout=_HANDSHAKE_TIMEOUT_SECONDS)
        except asyncio.TimeoutError:
            # Tearing down a stack that was cancelled mid-setup can itself raise (the MCP SDK's
            # internal task group racing its own stdio-reader task against the cancellation) —
            # that's just cleanup noise, and must never bury the clear timeout message below.
            if self._stack:
                try:
                    await self._stack.aclose()
                except Exception as cleanup_exc:
                    logger.warning(f"[PlaywrightMCPClient] Error while cleaning up after handshake timeout: {cleanup_exc}")
            captured = self._read_stderr()
            detail = f"\nCaptured stderr from the MCP server process:\n{captured}" if captured else (
                "\nThe MCP server process produced no stderr output at all before the timeout — "
                "this commonly means `npx` is stuck on a first-run 'Ok to proceed? (y)' install "
                "prompt, which can never be answered because it's reading from a pipe, not a "
                "terminal. Run `npx -y " + _MCP_PACKAGE_SPEC + "` manually once in a terminal, "
                "accept the prompt if one appears, then retry."
            )
            self._stderr_file.close()
            raise RuntimeError(
                f"PlaywrightMCPClient: Playwright MCP server did not complete its handshake within "
                f"{_HANDSHAKE_TIMEOUT_SECONDS}s for site '{self.site_name}'.{detail}"
            ) from None
        return self

    def _read_stderr(self) -> str:
        try:
            self._stderr_file.flush()
            self._stderr_file.seek(0)
            return self._stderr_file.read().strip()
        except Exception:
            return ""

    async def __aexit__(self, exc_type, exc, tb) -> None:
        try:
            if self.session:
                await self.session.call_tool("browser_close", {})
        except Exception:
            pass
        if self._stack:
            await self._stack.__aexit__(exc_type, exc, tb)
        if self._stderr_file:
            try:
                self._stderr_file.close()
            except Exception:
                pass

    async def navigate(self, url: str) -> None:
        result = await self.session.call_tool("browser_navigate", {"url": url})
        if result.isError:
            raise RuntimeError(f"browser_navigate failed for '{url}': {self._text(result)}")

    async def evaluate(self, function: str, target: Optional[str] = None) -> Any:
        """Runs `function` (a `() => {...}` or `(element) => {...}` JS source string) against the
        current page (or `target`, an element ref from a snapshot) and returns the parsed result."""
        arguments: Dict[str, Any] = {"function": function}
        if target:
            arguments["target"] = target
        result = await self.session.call_tool("browser_evaluate", arguments)
        text = self._text(result)
        if result.isError:
            raise RuntimeError(f"browser_evaluate failed: {text}")
        return self._parse_result(text)

    async def run_code_unsafe(self, code: str) -> Any:
        """Runs `code` (an `async (page) => {...}` JS source string containing arbitrary
        Playwright-JS-API calls) against the live Playwright `page` object server-side, and
        returns the parsed result. Used for logic that needs direct multi-frame access (e.g.
        `page.frames()`), which browser_evaluate's page/element-only scope can't reach."""
        result = await self.session.call_tool("browser_run_code_unsafe", {"code": code})
        text = self._text(result)
        if result.isError:
            raise RuntimeError(f"browser_run_code_unsafe failed: {text}")
        return self._parse_result(text)

    async def snapshot(self) -> str:
        result = await self.session.call_tool("browser_snapshot", {})
        return self._text(result)

    @staticmethod
    def _text(result) -> str:
        return "\n".join(c.text for c in result.content if getattr(c, "text", None))

    @staticmethod
    def _parse_result(text: str) -> Any:
        """Tool results come back as `### Result\\n<value>\\n### Ran Playwright code\\n...`;
        pulls out <value> and parses it as JSON when possible, else returns it as raw text."""
        match = re.search(r"### Result\n(.*?)\n### Ran Playwright code", text, re.DOTALL)
        raw = match.group(1).strip() if match else text.strip()
        try:
            return json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return raw
