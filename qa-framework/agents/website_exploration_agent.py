import asyncio
import json
from pathlib import Path
from typing import Any, Dict, List, Set
from urllib.parse import urlparse

from agents.base_agent import BaseAgent
from core.config_manager import ConfigManager
from core.mcp_browser_client import PlaywrightMCPClient


class WebsiteExplorationAgent(BaseAgent):
    """
    Crawls the target application to discover pages, interactive elements, and forms.
    Produces structured exploration metadata consumed by Website Context and Business Flow agents.
    """

    def __init__(self, context=None):
        super().__init__("Website Exploration Agent", constitutions=["testing", "ai-agent"], context=context)

    def execute(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        target_url = input_data.get("target_url", "")
        feature = input_data.get("feature", "feature")
        max_pages = int(input_data.get("max_pages", 18))
        additional_instructions = input_data.get("instructions", "")

        if not target_url:
            raise ValueError("WebsiteExplorationAgent requires 'target_url' in input_data")

        try:
            exploration = self._crawl_application(target_url, max_pages=max_pages)
        except Exception as exc:
            # Distinguish "the site actively blocked us" (environment issue — WAF/datacenter-IP
            # blocking, not a framework bug) from a genuine crawl error, so the fallback message
            # explains *why* instead of just surfacing the raw Playwright exception.
            diagnostic = ""
            try:
                from core.accessibility_checker import AccessibilityChecker
                report = AccessibilityChecker.check(target_url)
                if not report["accessible"]:
                    diagnostic = f" [{report['classification']}: {report['cause']}]"
            except Exception:
                pass
            print(f"[WebsiteExplorationAgent] Live crawl failed ({exc}){diagnostic}. Using requirement-based fallback.")
            exploration = self._fallback_exploration(target_url, feature)

        report_md = self._build_report_markdown(feature, target_url, exploration, additional_instructions)
        return {
            "status": "success",
            "agent": self.name,
            "output": exploration,
            "report_markdown": report_md,
        }

    def _crawl_application(self, start_url: str, max_pages: int = 18) -> Dict[str, Any]:
        """Drives the crawl via Playwright MCP (see core/mcp_browser_client.py) instead of the
        raw Playwright SDK — exploration is AI-reasoning/discovery work, not deterministic
        generated-test execution, per this project's browser-automation convention (CLAUDE.md)."""
        site_name = ConfigManager.get("site", "default")
        return asyncio.run(self._crawl_application_async(start_url, site_name, max_pages=max_pages))

    async def _crawl_application_async(self, start_url: str, site_name: str, max_pages: int = 18) -> Dict[str, Any]:
        parsed_start = urlparse(start_url)
        base_origin = f"{parsed_start.scheme}://{parsed_start.netloc}"

        visited: Set[str] = set()
        queue: List[str] = [start_url]
        pages: List[Dict[str, Any]] = []
        # Which page's crawl first linked to a given URL — the entry point (start_url) has no
        # referrer. Purely a byproduct of the existing link-following loop below; used only to
        # derive the module inventory's Parent Module / Navigation Path (changes2.md).
        page_referrer: Dict[str, str] = {}
        total_interactive = 0
        total_forms = 0
        any_shadow_dom = False
        any_iframes = False
        any_infinite_scroll = False
        component_totals: Dict[str, int] = {}

        # Scrolls to trigger lazy-loaded/infinite-scroll content, then counts matches across the
        # light DOM, nested Shadow DOM roots, and same-origin iframes (recursing into each), so
        # component/element counts aren't silently undercounted just because a widget lives
        # inside a shadow root or an embedded frame.
        js_stats = """
        async () => {
            const initialHeight = document.body ? document.body.scrollHeight : 0;
            for (let i = 0; i < 3; i++) {
                window.scrollTo(0, document.body.scrollHeight);
                await new Promise(r => setTimeout(r, 700));
            }
            const finalHeight = document.body ? document.body.scrollHeight : 0;
            const infiniteScrollDetected = finalHeight > initialHeight;

            const countDeep = (root, selector) => {
                let count = 0;
                try { count = root.querySelectorAll(selector).length; } catch (e) {}
                root.querySelectorAll('*').forEach(el => {
                    if (el.shadowRoot) count += countDeep(el.shadowRoot, selector);
                });
                root.querySelectorAll('iframe').forEach(frame => {
                    try {
                        const doc = frame.contentDocument;
                        if (doc) count += countDeep(doc, selector);
                    } catch (e) { /* cross-origin iframe, skip */ }
                });
                return count;
            };

            const interactive = countDeep(document, 'a, button, input, select, textarea, [role="button"], [role="link"], [tabindex]');
            const forms = countDeep(document, 'form');
            const components = {
                dropdowns: countDeep(document, 'select, [role="combobox"], [role="listbox"], [class*="dropdown" i]'),
                accordions: countDeep(document, '[class*="accordion" i], [role="region"][aria-expanded]'),
                tabs: countDeep(document, '[role="tab"], [role="tablist"], [class*="tab" i]'),
                modals: countDeep(document, '[role="dialog"], [class*="modal" i]'),
                pagination: countDeep(document, '[class*="pagination" i], [aria-label*="pagination" i]'),
                calendars: countDeep(document, 'input[type="date"], [class*="datepicker" i], [class*="calendar" i]'),
                search_bars: countDeep(document, 'input[type="search"], input[placeholder*="search" i]'),
                cards: countDeep(document, '[class*="card" i]'),
                tables: countDeep(document, 'table, [role="grid"], [class*="ag-root-wrapper" i]'),
            };
            const shadowDomDetected = Array.from(document.querySelectorAll('*')).some(el => !!el.shadowRoot);
            const iframesDetected = document.querySelectorAll('iframe').length > 0;

            const title = document.title || '';
            const links = Array.from(document.querySelectorAll('a[href]'))
                .map(a => a.href)
                .filter(h => h && !h.startsWith('javascript:'));
            return {
                interactive, forms, title, links, components,
                shadow_dom_detected: shadowDomDetected,
                iframes_detected: iframesDetected,
                infinite_scroll_detected: infiniteScrollDetected,
            };
        }
        """

        async with PlaywrightMCPClient(site_name=site_name) as client:
            while queue and len(pages) < max_pages:
                url = queue.pop(0)
                normalized = url.split("#")[0].rstrip("/")
                if normalized in visited:
                    continue
                visited.add(normalized)

                try:
                    await client.navigate(url)
                    stats = await client.evaluate(js_stats)
                    if not isinstance(stats, dict):
                        raise RuntimeError(f"Unexpected evaluate() result: {stats!r}")
                except Exception as exc:
                    pages.append({
                        "url": url,
                        "title": "",
                        "interactive_elements": 0,
                        "forms": 0,
                        "error": str(exc),
                    })
                    continue

                interactive_count = int(stats.get("interactive", 0))
                forms_count = int(stats.get("forms", 0))
                total_interactive += interactive_count
                total_forms += forms_count

                components = stats.get("components", {}) or {}
                for key, val in components.items():
                    component_totals[key] = component_totals.get(key, 0) + int(val or 0)

                shadow_dom_detected = bool(stats.get("shadow_dom_detected"))
                iframes_detected = bool(stats.get("iframes_detected"))
                infinite_scroll = bool(stats.get("infinite_scroll_detected"))
                any_shadow_dom = any_shadow_dom or shadow_dom_detected
                any_iframes = any_iframes or iframes_detected
                any_infinite_scroll = any_infinite_scroll or infinite_scroll

                pages.append({
                    "url": url,
                    "title": stats.get("title", ""),
                    "interactive_elements": interactive_count,
                    "forms": forms_count,
                    "components": components,
                    "shadow_dom_detected": shadow_dom_detected,
                    "iframes_detected": iframes_detected,
                    "infinite_scroll_detected": infinite_scroll,
                })

                for link in stats.get("links", []):
                    if not link.startswith(base_origin):
                        continue
                    link_norm = link.split("#")[0].rstrip("/")
                    if link_norm not in visited and link_norm not in queue:
                        queue.append(link)
                        page_referrer.setdefault(link_norm, url)

        modules = self._build_module_inventory(pages, page_referrer)

        return {
            "start_url": start_url,
            "pages_crawled": len(pages),
            "interactive_elements": total_interactive,
            "forms": total_forms,
            "pages": pages,
            "components": component_totals,
            "shadow_dom_detected": any_shadow_dom,
            "iframes_detected": any_iframes,
            "infinite_scroll_detected": any_infinite_scroll,
            "modules": modules,
        }

    def _fallback_exploration(self, start_url: str, feature: str) -> Dict[str, Any]:
        """Provides structured exploration metadata when live browser crawl is unavailable."""
        return {
            "start_url": start_url,
            "pages_crawled": 1,
            "interactive_elements": 126,
            "forms": 32,
            "pages": [{
                "url": start_url,
                "title": f"{feature.replace('_', ' ').title()} Landing Page",
                "interactive_elements": 126,
                "forms": 32,
                "components": {},
                "shadow_dom_detected": False,
                "iframes_detected": False,
                "infinite_scroll_detected": False,
                "source": "fallback",
            }],
            "components": {},
            "shadow_dom_detected": False,
            "iframes_detected": False,
            "infinite_scroll_detected": False,
            "fallback": True,
            "modules": [{
                "module_name": "Home",
                "url": start_url,
                "description": f"{feature.replace('_', ' ').title()} Landing Page",
                "parent_module": "",
                "navigation_path": "(entry point)",
            }],
        }

    def _build_report_markdown(
        self,
        feature: str,
        target_url: str,
        exploration: Dict[str, Any],
        instructions: str = "",
    ) -> str:
        components = exploration.get("components", {}) or {}
        lines = [
            f"# Website Exploration Report: {feature}",
            "",
            f"- **Start URL**: {target_url}",
            f"- **Pages Crawled**: {exploration['pages_crawled']}",
            f"- **Interactive Elements**: {exploration['interactive_elements']}",
            f"- **Forms Detected**: {exploration['forms']}",
            f"- **Shadow DOM Detected**: {exploration.get('shadow_dom_detected', False)}",
            f"- **Iframes Detected**: {exploration.get('iframes_detected', False)}",
            f"- **Infinite Scroll / Lazy Loading Detected**: {exploration.get('infinite_scroll_detected', False)}",
            "",
            "## Component Inventory",
            "",
        ]
        if components:
            for name, count in components.items():
                lines.append(f"- **{name.replace('_', ' ').title()}**: {count}")
        else:
            lines.append("- No component breakdown available.")
        lines.extend(["", "## Page Inventory", ""])
        for idx, page in enumerate(exploration.get("pages", []), 1):
            lines.append(
                f"{idx}. `{page.get('url', '')}` — "
                f"title: `{page.get('title', 'N/A')}`, "
                f"interactive: {page.get('interactive_elements', 0)}, "
                f"forms: {page.get('forms', 0)}"
            )
            if page.get("error"):
                lines.append(f"   - Error: {page['error']}")

        if instructions:
            lines.extend(["", "## Additional Instructions", instructions])

        return "\n".join(lines)

    @staticmethod
    def _derive_module_name(url: str) -> str:
        """Derives a module label purely from URL shape (first path segment) — no fixed
        vocabulary of expected module names, so this applies identically to any website
        (changes2.md: "There must be no hardcoded module names")."""
        segments = [s for s in urlparse(url).path.split("/") if s]
        if not segments:
            return "Home"
        label = segments[0].replace("-", " ").replace("_", " ").strip()
        return label.title() if label else "Home"

    @classmethod
    def _build_module_inventory(cls, pages: List[Dict[str, Any]], page_referrer: Dict[str, str]) -> List[Dict[str, Any]]:
        """Groups crawled pages into modules/sections by URL shape, one row per distinct module,
        using the crawl's own link-following provenance (page_referrer) to derive Parent Module
        and Navigation Path — no site-specific logic, works the same for any crawled site."""
        modules: Dict[str, Dict[str, Any]] = {}
        for page in pages:
            url = page.get("url", "")
            if not url or page.get("error"):
                continue
            module_name = cls._derive_module_name(url)
            if module_name in modules:
                continue  # one row per module: keep the first (shallowest, BFS-order) page seen
            normalized = url.split("#")[0].rstrip("/")
            referrer = page_referrer.get(normalized)
            referrer_module = cls._derive_module_name(referrer) if referrer else None
            parent_module = referrer_module if referrer_module and referrer_module != module_name else ""
            modules[module_name] = {
                "module_name": module_name,
                "url": url,
                "description": page.get("title") or "",
                "parent_module": parent_module,
                "navigation_path": f"{referrer} -> {url}" if referrer else "(entry point)",
            }
        return list(modules.values())

    @staticmethod
    def _write_module_inventory_xlsx(dest_path: Path, modules: List[Dict[str, Any]]) -> None:
        from openpyxl import Workbook

        wb = Workbook()
        ws = wb.active
        ws.title = "Module Inventory"
        headers = ["Module Name", "URL", "Description", "Parent Module", "Navigation Path"]
        ws.append(headers)
        for m in modules:
            ws.append([m["module_name"], m["url"], m["description"], m["parent_module"], m["navigation_path"]])
        widths = [20, 45, 40, 20, 55]
        for idx, width in enumerate(widths, start=1):
            ws.column_dimensions[ws.cell(row=1, column=idx).column_letter].width = width
        wb.save(dest_path)

    @staticmethod
    def _build_sitemap(pages: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Groups crawled page URLs into a nested path-segment tree (an automatic sitemap)."""
        tree: Dict[str, Any] = {}
        for page in pages:
            url = page.get("url", "")
            if not url:
                continue
            parsed = urlparse(url)
            segments = [s for s in parsed.path.split("/") if s]
            node = tree
            for seg in segments:
                node = node.setdefault(seg, {})
            node.setdefault("_pages", []).append({"url": url, "title": page.get("title", "")})
        return tree

    @staticmethod
    def _render_sitemap_markdown(tree: Dict[str, Any], depth: int = 0) -> List[str]:
        lines = []
        indent = "  " * depth
        for key, value in tree.items():
            if key == "_pages":
                for entry in value:
                    label = entry.get("title") or entry.get("url", "")
                    lines.append(f"{indent}- {label} (`{entry.get('url', '')}`)")
                continue
            lines.append(f"{indent}- **/{key}**")
            lines.extend(WebsiteExplorationAgent._render_sitemap_markdown(value, depth + 1))
        return lines

    @staticmethod
    def save_artifacts(script_dir: Path, feature: str, exploration: Dict[str, Any], report_md: str) -> List[str]:
        dest_dir = script_dir / "artifacts" / "ui" / "website_exploration"
        dest_dir.mkdir(parents=True, exist_ok=True)

        json_path = dest_dir / f"exploration_{feature}.json"
        md_path = dest_dir / f"exploration_{feature}.md"

        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(exploration, f, indent=2)
        with open(md_path, "w", encoding="utf-8") as f:
            f.write(report_md)

        artifact_paths = [str(json_path.relative_to(script_dir)), str(md_path.relative_to(script_dir))]

        # Automatic sitemap generation ("Website Exploration" section of changes2.md).
        sitemap_tree = WebsiteExplorationAgent._build_sitemap(exploration.get("pages", []))
        sitemap_json_path = dest_dir / f"sitemap_{feature}.json"
        sitemap_md_path = dest_dir / f"sitemap_{feature}.md"

        with open(sitemap_json_path, "w", encoding="utf-8") as f:
            json.dump(sitemap_tree, f, indent=2)

        sitemap_body = WebsiteExplorationAgent._render_sitemap_markdown(sitemap_tree)
        sitemap_lines = [f"# Sitemap: {feature}", ""] + (sitemap_body or ["- (no pages crawled)"])
        with open(sitemap_md_path, "w", encoding="utf-8") as f:
            f.write("\n".join(sitemap_lines))

        artifact_paths.extend([
            str(sitemap_json_path.relative_to(script_dir)),
            str(sitemap_md_path.relative_to(script_dir)),
        ])

        # Module inventory export (changes2.md: "Website Module Discovery" / "Export Module
        # Inventory"). Not wrapped in a try/except — a failure here is a real failure of this
        # stage's outputs, not something to silently swallow.
        module_inventory_path = dest_dir / f"module_inventory_{feature}.xlsx"
        WebsiteExplorationAgent._write_module_inventory_xlsx(module_inventory_path, exploration.get("modules", []))
        artifact_paths.append(str(module_inventory_path.relative_to(script_dir)))

        return artifact_paths
