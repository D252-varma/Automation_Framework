import asyncio
import re
import sys
import json
from pathlib import Path

# Resolve imports correctly by adding framework root to path
sys.path.insert(0, str(Path(__file__).parent.parent.absolute()))
from utilities.element_repository_builder import ElementRepositoryBuilder
from utilities.xpath_generator import XPathGenerator

def sanitize_name(val: str) -> str:
    """Cleans a string into a valid snake_case python element identifier."""
    clean = re.sub(r'<[^>]*>', '', val)
    clean = re.sub(r'[^a-zA-Z0-9_]+', '_', clean)
    clean = re.sub(r'^_+|_+$', '', clean).lower()
    return clean or "element"

def classify_element(tag: str, type_attr: str, role: str, class_list: list = None, placeholder: str = "", aria_label: str = "", text: str = "") -> dict:
    """Deduces semantic and control categories for the element."""
    category = "Other"
    subtype = "Static Element"
    semantic = "UI Element"
    
    class_list = class_list or []
    classes_str = " ".join(class_list).lower()
    tag = tag.lower()
    type_attr = type_attr.lower() if type_attr else ""
    role = role.lower() if role else ""
    placeholder = placeholder.lower() if placeholder else ""
    aria_label = aria_label.lower() if aria_label else ""
    text = text.lower() if text else ""
    
    # 1. Check Table / Grid components
    if tag == "table" or role == "grid" or "grid" in classes_str:
        category = "Table/Grid"
        subtype = "Grid" if (role == "grid" or "grid" in classes_str) else "Table"
        semantic = "Table"
        return {"category": category, "subtype": subtype, "semantic": semantic}
        
    # 2. Check Accordion / Tabs / Tree View / Infinite Scroll / Modal / Toast
    if role == "tab" or role == "tablist" or "tab" in classes_str:
        category = "Navigation/Tab"
        subtype = "Tabs"
        semantic = "Tabs"
    elif role == "tree" or "tree" in classes_str:
        category = "Data View"
        subtype = "Tree View"
        semantic = "Tree View"
    elif "accordion" in classes_str:
        category = "Container"
        subtype = "Accordion"
        semantic = "Accordion"
    elif "infinite-scroll" in classes_str or "load-more" in classes_str or "scroll-container" in classes_str:
        category = "Container"
        subtype = "Infinite Scroll"
        semantic = "Infinite Scroll"
    elif role == "dialog" or "modal" in classes_str or "dialog-box" in classes_str:
        category = "Container"
        subtype = "Modal"
        semantic = "Modal"
    elif role == "alert" or "toast" in classes_str or "notification" in classes_str:
        category = "Feedback"
        subtype = "Toast"
        semantic = "Toast"
        
    # 3. Check specific form inputs
    else:
        form_tags = ["input", "select", "textarea", "button"]
        if tag in form_tags or role in ["button", "link", "checkbox", "radio", "combobox", "slider", "textbox"]:
            category = "Form Control"
            
            # Stepper
            if "stepper" in classes_str or "quantity" in classes_str or "qty" in classes_str or "increment" in classes_str or "decrement" in classes_str:
                subtype = "Stepper"
            # Slider
            elif type_attr == "range" or role == "slider" or "slider" in classes_str:
                subtype = "Slider"
            # Date Picker / Calendar
            elif type_attr in ["date", "datetime-local"] or "datepicker" in classes_str or "date-picker" in classes_str or "calendar" in classes_str or "dd/mm/yyyy" in placeholder:
                if "calendar" in classes_str or "calendar" in aria_label:
                    subtype = "Calendar"
                else:
                    subtype = "Date Picker"
            # Time Picker
            elif type_attr == "time" or "timepicker" in classes_str or "time-picker" in classes_str or "hh:mm" in placeholder:
                subtype = "Time Picker"
            # File Upload / Download
            elif type_attr == "file" or "upload" in classes_str or "file-upload" in classes_str:
                subtype = "Upload"
            elif "download" in classes_str or "download" in text or "download" in aria_label:
                subtype = "Download"
            # Checkbox
            elif type_attr == "checkbox" or role == "checkbox":
                subtype = "Checkbox"
            # Radio Button
            elif type_attr == "radio" or role == "radio":
                subtype = "Radio Button"
            # Combobox / Dropdown / Multi Select
            elif tag == "select" or role == "combobox" or "select" in classes_str or "dropdown" in classes_str:
                if "multiselect" in classes_str or "multi-select" in classes_str:
                    subtype = "Multi Select"
                elif role == "combobox":
                    subtype = "Combobox"
                else:
                    subtype = "Dropdown"
            # Textarea
            elif tag == "textarea":
                subtype = "Textarea"
            # Buttons
            elif tag == "button" or role == "button" or type_attr in ["button", "submit", "reset"]:
                if type_attr == "submit":
                    subtype = "Submit Button"
                elif type_attr == "reset":
                    subtype = "Reset Button"
                else:
                    subtype = "Button"
            # Textbox
            else:
                subtype = "Textbox"
                
    if role == "navigation" or tag == "nav":
        semantic = "Navigation"
    elif role == "banner" or tag == "header":
        semantic = "Header"
    elif role == "contentinfo" or tag == "footer":
        semantic = "Footer"
    elif tag == "aside":
        semantic = "Sidebar"
        
    return {
        "category": category,
        "subtype": subtype,
        "semantic": semantic
    }

def analyze_stability(id_attr: str, className: str) -> dict:
    """Analyzes the stability of ID and CSS classes using heuristic patterns."""
    id_stability = {"stable": True, "score": 95, "reason": "Stable ID"}
    class_stability = {"stable": True, "score": 85, "reason": "Standard CSS class"}
    
    if id_attr:
        is_numeric_suffix = bool(re.search(r'[-_]\d{4,}$|\d{6,}', id_attr))
        is_guid = bool(re.search(r'[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}', id_attr))
        is_hash = bool(re.search(r'^[0-9a-fA-F]{8,}$|^[a-zA-Z0-9]{20,}$', id_attr))
        # React's useId() convention (e.g. ":r0:", ":r1a:")
        is_react_use_id = bool(re.search(r'^:r[0-9a-z]+:$', id_attr))

        if is_numeric_suffix or is_guid or is_hash or is_react_use_id:
            id_stability = {
                "stable": False,
                "score": 20,
                "reason": "Framework generated / dynamic pattern detected (numeric suffix, hash, GUID, or React useId)"
            }

    if className:
        first_class = className.split()[0] if className.split() else ""
        is_dynamic_class = bool(re.search(r'^(css|sc)-[a-zA-Z0-9]{4,}$|^[a-zA-Z0-9]{5,10}$', first_class)) or len(first_class) > 20
        # Vue's scoped-style attribute convention (e.g. "data-v-7ba5bd90") shows up in classList/
        # attributes rather than a class name, but some Vue setups also mirror it into a class.
        is_vue_scoped = bool(re.search(r'^data-v-[0-9a-f]{8}$', first_class))
        if is_dynamic_class or is_vue_scoped:
            class_stability = {
                "stable": False,
                "score": 30,
                "reason": "Framework dynamic CSS class pattern detected (css-in-js hash or Vue scoped-style attribute)"
            }
            
    return {
        "id": id_stability,
        "class": class_stability
    }

def generate_fingerprint(item: dict, classification: dict) -> dict:
    """Creates an EIE Fingerprint representation for matching across DOM changes."""
    return {
        "tag": item.get("tagName", ""),
        "role": item.get("role", ""),
        "aria_label": item.get("ariaLabel", ""),
        "data_testid": item.get("testId", ""),
        "name": item.get("name", ""),
        "placeholder": item.get("placeholder", ""),
        "visible_text": item.get("textContent", "")[:100] if item.get("textContent") else "",
        "semantic": classification["semantic"],
        "nearest_form": item.get("nearestForm"),
        "nearest_section": item.get("nearestSection"),
        "parent_hierarchy": item.get("nearestDialog") or item.get("nearestNavigation") or item.get("nearestTable") or item.get("nearestCard") or ""
    }

def map_candidates_to_v2_format(candidates: list[tuple[str, int]], absolute_xpath: str) -> dict:
    """Formats scored locator candidates into the strategy mapping JSON schema."""
    def parse_strategy(expr: str) -> str:
        if "get_by_role" in expr:
            return "role"
        elif "get_by_label" in expr:
            return "label"
        elif "get_by_placeholder" in expr:
            return "placeholder"
        elif "get_by_testid" in expr:
            return "testid"
        elif "data-test" in expr:
            return "testid"
        elif "locator('#" in expr or "locator('input." in expr or "locator('button." in expr:
            return "css"
        elif "//" in expr:
            return "relative_xpath"
        return "css"
        
    pref_expr, pref_score = candidates[0]
    preferred = {
        "strategy": parse_strategy(pref_expr),
        "value": pref_expr,
        "confidence": pref_score
    }
    
    fallbacks = []
    seen = {pref_expr}
    for expr, score in candidates[1:]:
        if expr not in seen:
            seen.add(expr)
            fallbacks.append({
                "strategy": parse_strategy(expr),
                "value": expr,
                "confidence": score
            })
            
    result = {
        "preferred": preferred,
        "fallbacks": fallbacks
    }
    if absolute_xpath:
        result["debug"] = {
            "absolute_xpath": absolute_xpath
        }
    return result

def _fallback_capture(url: str, page_name: str, reason: str = "") -> tuple:
    """Reuses or seeds element repository when live browser capture is unavailable.

    Returns a (mode, detail) tuple so the caller can record *why* this repository isn't a fresh
    live discovery, instead of silently letting a stale/seeded/placeholder repository masquerade
    as this run's real capture (changes2.md: "SEDE technically succeeded even though navigation
    failed... classify results as Live Discovery / Cached Discovery / Imported Discovery / AI
    Reconstruction rather than silently mixing them").
    """
    framework_root = Path(__file__).parent.parent
    repo_path = framework_root / "element_repository" / f"{page_name}.json"
    artifact_path = framework_root / "artifacts" / "ui" / "element_repository" / f"{page_name}.json"
    suffix = f" (live capture failed: {reason})" if reason else ""

    if repo_path.exists() and repo_path.stat().st_size > 0:
        print(f"[SEDE] Reusing existing element repository: {repo_path}")
        return "cached_discovery", f"Reused existing repository at '{repo_path}'{suffix}."

    seed_candidates = [
        framework_root / "element_repository" / "movie_booking.json",
        framework_root / "element_repository" / "movie_ticket_booking.json",
    ]
    for seed in seed_candidates:
        if seed.exists() and seed.stat().st_size > 0:
            repo_path.parent.mkdir(parents=True, exist_ok=True)
            artifact_path.parent.mkdir(parents=True, exist_ok=True)
            content = seed.read_text(encoding="utf-8")
            repo_path.write_text(content, encoding="utf-8")
            artifact_path.write_text(content, encoding="utf-8")
            print(f"[SEDE] Seeded element repository from {seed.name} for '{page_name}'.")
            return "imported_discovery", f"Seeded from another page's repository '{seed.name}'{suffix}."

    minimal = {
        "primary_action_button": {
            "preferred": {"strategy": "text", "value": "Book Now"},
            "fallbacks": [{"strategy": "role", "value": "button"}],
        },
        "login_email_input": {
            "preferred": {"strategy": "placeholder", "value": "user@example.com"},
            "fallbacks": [{"strategy": "css", "value": "input[type='email']"}],
        },
    }
    repo_path.parent.mkdir(parents=True, exist_ok=True)
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(minimal, indent=4)
    repo_path.write_text(payload, encoding="utf-8")
    artifact_path.write_text(payload, encoding="utf-8")
    print(f"[SEDE] Created minimal fallback element repository for '{page_name}' (url: {url}).")
    return "ai_reconstruction", f"No existing or seed repository available; wrote a minimal hand-authored placeholder{suffix}."


def _write_discovery_meta(page_name: str, mode: str, url: str, detail: str) -> None:
    """Records SEDE's discovery-mode provenance as a sidecar file, kept separate from the
    element repository JSON itself (whose top-level keys are element definitions consumed by
    pages/base_page.py — mixing metadata into that structure would be read back as a fake
    element)."""
    import datetime as _dt

    framework_root = Path(__file__).parent.parent
    meta = {
        "page_name": page_name,
        "target_url": url,
        "mode": mode,
        "detail": detail,
        "timestamp": _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    for dest_dir in [
        framework_root / "element_repository" / "docs",
        framework_root / "artifacts" / "ui" / "element_repository",
    ]:
        dest_dir.mkdir(parents=True, exist_ok=True)
        try:
            (dest_dir / f"{page_name}_discovery_meta.json").write_text(
                json.dumps(meta, indent=2), encoding="utf-8"
            )
        except Exception as e:
            print(f"[SEDE] Failed to write discovery metadata to {dest_dir}: {e}")


def _build_frame_prefix(frame, target_idx: int) -> str:
    """Builds a chained frame_locator(...) prefix reflecting a frame's full ancestry, so
    elements inside a nested iframe (iframe-within-iframe) resolve correctly instead of only
    ever accounting for a single level of nesting. For a top-level iframe this produces the
    same single-segment prefix as before; for a doubly (or more) nested iframe it chains one
    frame_locator(...) segment per ancestor level, outermost first."""
    chain = []
    current = frame
    is_target = True
    while current and current.parent_frame is not None:
        name = current.name
        url = current.url
        if name:
            segment = f"frame_locator('iframe[name=\"{name}\"]')"
        elif url:
            clean_url = url.split("?")[0]
            segment = f"frame_locator('iframe[src*=\"{clean_url}\"]')"
        elif is_target:
            # Only the innermost (target) frame can fall back to a flat-list index — an
            # intermediate ancestor's position among its own siblings isn't available via
            # Playwright's Frame API without evaluating in the parent's context.
            segment = f"frame_locator('iframe').nth({target_idx - 1})"
        else:
            segment = "frame_locator('iframe')"
        chain.append(segment)
        is_target = False
        current = current.parent_frame
    chain.reverse()
    return "".join(segment + "." for segment in chain)


def capture_elements(url: str, page_name: str, site_name_override: str = None) -> str:
    """Navigates to URL, crawls DOM/iframes/tables, runs validation, and saves JSON/Markdown.

    `site_name_override`, when given, is used instead of the framework's configured `site` to
    resolve which browser profile/session to reuse (see _capture_elements_live) -- lets a caller
    that isn't tied to the active framework configuration (e.g. the standalone `sede` command,
    keyed purely off the URL it was given) stay fully independent of it. Existing callers that
    don't pass it (the automation pipeline's Stage 9) are completely unaffected.

    Returns a discovery-mode label: "live_discovery" when the crawl actually reached the target
    and captured its live DOM, or one of "cached_discovery" / "imported_discovery" /
    "ai_reconstruction" when live capture failed and a fallback repository was used instead. See
    _write_discovery_meta() for where that provenance is persisted (changes2.md: SEDE should
    classify results instead of silently mixing live and assumed data).
    """
    print(f"Starting Smart Element Discovery Engine (SEDE) v2 for page '{page_name}' targeting URL: {url}...")

    try:
        asyncio.run(_capture_elements_live(url, page_name, site_name_override))
        mode, detail = "live_discovery", f"Live capture succeeded against '{url}'."
    except Exception as exc:
        print(f"[SEDE] Live capture failed ({exc}). Using repository fallback.")
        mode, detail = _fallback_capture(url, page_name, reason=str(exc))

    _write_discovery_meta(page_name, mode, url, detail)
    return mode


async def _capture_elements_live(url: str, page_name: str, site_name_override: str = None) -> None:
    """Live element capture, driven through Playwright MCP (see core/mcp_browser_client.py) --
    element discovery is AI-reasoning/discovery work, not deterministic generated-test execution,
    per this project's browser-automation convention (CLAUDE.md)."""
    import os
    from core.config_manager import ConfigManager
    from core.mcp_browser_client import PlaywrightMCPClient

    site_name = site_name_override or ConfigManager.get("site", "default")

    # Legacy dedicated auth_profile knob (separate from the generic per-site session reuse
    # PlaywrightMCPClient resolves on its own via BrowserProfileManager/SessionManager) --
    # preserved here for existing configured users.
    profile = ConfigManager.get("auth_profile") or os.environ.get("AUTH_PROFILE")
    storage_state_override = None
    if profile:
        possible_path = Path(__file__).parent.parent / "config" / f"{profile}_state.json"
        if possible_path.exists():
            storage_state_override = str(possible_path)
            print(f"[SEDE] Loading authenticated state for profile '{profile}' from {possible_path}")

    custom_cookies = ConfigManager.get("custom_cookies")
    cookies_js = f"await page.context().addCookies({json.dumps(custom_cookies)});" if custom_cookies else ""

    # Recursive crawling script with Relative & Absolute XPath resolution and in-browser
    # Validation -- unchanged, evaluated per-frame from the Playwright-JS-API wrapper below.
    js_crawler = f"""
    () => {{
        const results = [];
        
        const isVisible = (el) => {{
            const style = window.getComputedStyle(el);
            return el.offsetWidth > 0 && el.offsetHeight > 0 && style.visibility !== 'hidden' && style.display !== 'none';
        }};
        
        const isInteractive = (el) => {{
            const tagName = el.tagName.toLowerCase();
            const type = el.getAttribute('type') || '';
            const role = el.getAttribute('role') || '';
            const hasClick = el.hasAttribute('onclick') || typeof el.onclick === 'function';
            
            // Exclude table headers, rows, table bodies from standard elements
            if (['table', 'thead', 'tbody', 'tfoot', 'tr'].includes(tagName)) return false;
            
            const standardTags = ['input', 'button', 'select', 'textarea', 'a'];
            if (standardTags.includes(tagName)) return true;
            if (role === 'button' || role === 'link' || role === 'checkbox' || role === 'radio') return true;
            if (hasClick) return true;
            return false;
        }};
        
        const checkXpathCount = (xpath) => {{
            try {{
                const result = document.evaluate(xpath, document, null, XPathResult.ORDERED_NODE_SNAPSHOT_TYPE, null);
                return result.snapshotLength;
            }} catch (e) {{
                return 0;
            }}
        }};
        
        const getAbsoluteXpath = {XPathGenerator.generate_absolute_xpath_js()};
        
        const getRelativeXpath = (el) => {{
            const tagName = el.tagName.toLowerCase();
            const attributes = ['data-test', 'data-testid', 'id', 'name', 'placeholder', 'type', 'value', 'title', 'role', 'aria-label'];
            for (const attr of attributes) {{
                if (el.hasAttribute(attr)) {{
                    const val = el.getAttribute(attr);
                    if (val) {{
                        if (attr === 'id' && (/\\d{{4,}}/.test(val) || /[a-f0-9]{{8,}}/.test(val))) {{
                            continue;
                        }}
                        const xpath = `//${{tagName}}[@${{attr}}='${{val}}']`;
                        if (checkXpathCount(xpath) === 1) return xpath;
                    }}
                }}
            }}
            
            const text = el.textContent ? el.textContent.trim() : '';
            if (text && text.length < 50 && !text.includes('\\n')) {{
                const textClean = text.replace(/'/g, "\\\\'");
                const xpathExact = `//${{tagName}}[text()='${{textClean}}']`;
                if (checkXpathCount(xpathExact) === 1) return xpathExact;
                
                const xpathContains = `//${{tagName}}[contains(text(),'${{textClean}}')]`;
                if (checkXpathCount(xpathContains) === 1) return xpathContains;
            }}
            
            // Fallback parent traversal
            let path = '';
            let current = el;
            while (current && current.nodeType === Node.ELEMENT_NODE) {{
                let stopAttrFound = false;
                for (const attr of ['data-test', 'data-testid', 'id']) {{
                    if (current.hasAttribute(attr)) {{
                        const val = current.getAttribute(attr);
                        if (val && !(attr === 'id' && (/\\d{{4,}}/.test(val) || /[a-f0-9]{{8,}}/.test(val)))) {{
                            const tag = current.tagName.toLowerCase();
                            const segment = `${{tag}}[@${{attr}}='${{val}}']`;
                            path = '/' + segment + path;
                            stopAttrFound = true;
                            break;
                        }}
                    }}
                }}
                if (stopAttrFound) {{
                    const fullXpath = '/' + path;
                    if (checkXpathCount(fullXpath) === 1) return fullXpath;
                    break;
                }}
                
                let index = 1;
                let sibling = current.previousSibling;
                const tag = current.tagName.toLowerCase();
                while (sibling) {{
                    if (sibling.nodeType === Node.ELEMENT_NODE && sibling.tagName.toLowerCase() === tag) {{
                        index++;
                    }}
                    sibling = sibling.previousSibling;
                }}
                
                let total = 0;
                let sib = current.parentNode ? current.parentNode.firstChild : null;
                while (sib) {{
                    if (sib.nodeType === Node.ELEMENT_NODE && sib.tagName.toLowerCase() === tag) {{
                        total++;
                    }}
                    sib = sib.nextSibling;
                }}
                
                const indexStr = total > 1 ? `[${{index}}]` : '';
                path = `/${{tag}}${{indexStr}}` + path;
                current = current.parentNode;
            }}
            return '/' + path;
        }};
        
        // 1. Crawl Standard Elements
        const traverse = (node) => {{
            if (!node) return;
            
            if (node.nodeType === Node.ELEMENT_NODE) {{
                // Skip elements inside tables (they are handled separately under table metadata)
                if (node.closest('table, .ag-root-wrapper, [role="grid"]')) {{
                    // Do not capture standard actions inside tables to avoid duplicates
                }} else if (isInteractive(node) && isVisible(node)) {{
                    const tagName = node.tagName.toLowerCase();
                    const type = node.getAttribute('type') || '';
                    const id = node.getAttribute('id') || '';
                    const name = node.getAttribute('name') || '';
                    const placeholder = node.getAttribute('placeholder') || '';
                    const ariaLabel = node.getAttribute('aria-label') || '';
                    const testId = node.getAttribute('data-testid') || node.getAttribute('data-test') || node.getAttribute('data-qa') || '';
                    const textContent = node.textContent ? node.textContent.trim() : '';
                    const role = node.getAttribute('role') || '';
                    const className = node.className && typeof node.className === 'string' ? node.className.trim() : '';
                    
                    let deducedRole = role;
                    if (!deducedRole) {{
                        if (tagName === 'button' || (tagName === 'input' && (type === 'button' || type === 'submit' || type === 'reset'))) {{
                            deducedRole = 'button';
                        }} else if (tagName === 'a') {{
                            deducedRole = 'link';
                        }} else if (tagName === 'input' && (type === 'checkbox')) {{
                            deducedRole = 'checkbox';
                        }} else if (tagName === 'input' && (type === 'radio')) {{
                            deducedRole = 'radio';
                        }} else if (tagName === 'select') {{
                            deducedRole = 'combobox';
                        }}
                    }}

                    const classList = node.classList ? Array.from(node.classList) : [];
                    const value = node.value || node.getAttribute('value') || '';
                    const title = node.getAttribute('title') || '';
                    const href = node.getAttribute('href') || '';
                    const src = node.getAttribute('src') || '';
                    const alt = node.getAttribute('alt') || '';
                    const tabindex = node.getAttribute('tabindex') || '';
                    const disabled = node.disabled || node.hasAttribute('disabled');
                    const readonly = node.readOnly || node.hasAttribute('readonly');
                    const required = node.required || node.hasAttribute('required');
                    const autocomplete = node.getAttribute('autocomplete') || '';

                    const dataAttributes = {{}};
                    for (let i = 0; i < node.attributes.length; i++) {{
                        const attr = node.attributes[i];
                        if (attr.name.startsWith('data-')) {{
                            dataAttributes[attr.name] = attr.value;
                        }}
                    }}

                    const ariaLabelledby = node.getAttribute('aria-labelledby') || '';
                    const ariaDescribedby = node.getAttribute('aria-describedby') || '';
                    const ariaHidden = node.getAttribute('aria-hidden') || '';
                    const ariaExpanded = node.getAttribute('aria-expanded') || '';
                    const ariaSelected = node.getAttribute('aria-selected') || '';
                    const ariaControls = node.getAttribute('aria-controls') || '';
                    const ariaCurrent = node.getAttribute('aria-current') || '';
                    const ariaRequired = node.getAttribute('aria-required') || '';

                    const getContainerInfo = (el, sel) => {{
                        const container = el.closest(sel);
                        if (!container) return null;
                        const tag = container.tagName.toLowerCase();
                        const cid = container.id ? '#' + container.id : '';
                        const ccls = container.className && typeof container.className === 'string' ? '.' + container.className.trim().split(/\\s+/)[0] : '';
                        return `${{tag}}${{cid}}${{ccls}}`;
                    }};

                    const nearestForm = getContainerInfo(node, 'form');
                    const nearestSection = getContainerInfo(node, 'section');
                    const nearestDialog = getContainerInfo(node, 'dialog, [role="dialog"], .modal');
                    const nearestNavigation = getContainerInfo(node, 'nav, [role="navigation"]');
                    const nearestTable = getContainerInfo(node, 'table');
                    const nearestCard = getContainerInfo(node, '.card, .panel, [class*="card"]');
                    
                    // XPath validation
                    const relativeXpath = getRelativeXpath(node);
                    const absoluteXpath = getAbsoluteXpath(node);
                    const xpathValid = checkXpathCount(relativeXpath) === 1;
                    
                    results.push({{
                        tagName,
                        type,
                        id,
                        name,
                        placeholder,
                        ariaLabel,
                        testId,
                        textContent,
                        role: deducedRole,
                        className,
                        relativeXpath,
                        absoluteXpath,
                        xpathValid,
                        classList,
                        value,
                        title,
                        href,
                        src,
                        alt,
                        tabindex,
                        disabled,
                        readonly,
                        required,
                        autocomplete,
                        dataAttributes,
                        ariaLabelledby,
                        ariaDescribedby,
                        ariaHidden,
                        ariaExpanded,
                        ariaSelected,
                        ariaControls,
                        ariaCurrent,
                        ariaRequired,
                        nearestForm,
                        nearestSection,
                        nearestDialog,
                        nearestNavigation,
                        nearestTable,
                        nearestCard
                    }});
                }}
            }}
            
            if (node.shadowRoot) {{
                traverse(node.shadowRoot);
            }}
            
            let child = node.firstChild;
            while (child) {{
                traverse(child);
                child = child.nextSibling;
            }}
        }};
        
        traverse(document.body);
        
        // 2. Crawl Tables
        const tables = document.querySelectorAll('table, .ag-root-wrapper, [role="grid"]');
        tables.forEach((tbl, tblIdx) => {{
            const headers = [];
            const headerCells = tbl.querySelectorAll('th, [class*="header-cell"], [role="columnheader"]');
            headerCells.forEach(cell => {{
                const txt = cell.textContent ? cell.textContent.trim() : '';
                if (txt) headers.push(txt);
            }});
            
            const rows = tbl.querySelectorAll('tr, .ag-row, [role="row"]');
            const actions = {{}};
            
            rows.forEach(row => {{
                // Skip header rows
                if (row.querySelector('th') || row.classList.contains('ag-header-row') || row.getAttribute('role') === 'columnheader') {{
                    return;
                }}
                
                const buttons = row.querySelectorAll('button, a, input[type="button"], input[type="submit"]');
                buttons.forEach(btn => {{
                    const btnText = btn.textContent ? btn.textContent.trim() : '';
                    const btnTitle = btn.getAttribute('title') || btn.getAttribute('aria-label') || '';
                    const nameVal = btnText || btnTitle;
                    if (!nameVal) return;
                    
                    const actionKey = nameVal.toLowerCase().replace(/[^a-z0-9]+/g, '_') + '_button';
                    
                    let relativeXpath = '';
                    if (btnTitle) {{
                        relativeXpath = `//tr[td[contains(.,'{{row_identifier}}')]]//${{btn.tagName.toLowerCase()}}[@title='${{btnTitle}}']`;
                    }} else if (btnText) {{
                        relativeXpath = `//tr[td[contains(.,'{{row_identifier}}')]]//${{btn.tagName.toLowerCase()}}[contains(text(),'${{btnText}}')]`;
                    }} else {{
                        relativeXpath = `//tr[td[contains(.,'{{row_identifier}}')]]//${{btn.tagName.toLowerCase()}}`;
                    }}
                    
                    actions[actionKey] = {{
                        "preferred": {{
                            "strategy": "relative_xpath",
                            "value": relativeXpath,
                            "confidence": 70
                        }},
                        "fallbacks": [
                            {{
                                "strategy": "relative_xpath",
                                "value": `//tr[td[contains(.,'{{row_identifier}}')]]//${{btn.tagName.toLowerCase()}}`,
                                "confidence": 60
                            }}
                        ]
                    }};
                }});
            }});
            
            if (headers.length > 0 && Object.keys(actions).length > 0) {{
                const tableName = tbl.getAttribute('id') || tbl.getAttribute('name') || `table_${{tblIdx + 1}}`;
                results.push({{
                    isTable: true,
                    tableName: tableName.toLowerCase().replace(/[^a-z0-9]+/g, '_') + '_table',
                    headers,
                    actions
                }});
            }}
        }});
        
        return results;
    }}
    """
    js_build_frame_prefix = """
    function buildFramePrefix(frame, targetIdx) {
        const chain = [];
        let current = frame;
        let isTarget = true;
        while (current && current.parentFrame()) {
            const name = current.name();
            const url = current.url();
            let segment;
            if (name) {
                segment = `frame_locator('iframe[name="${name}"]')`;
            } else if (url) {
                const cleanUrl = url.split('?')[0];
                segment = `frame_locator('iframe[src*="${cleanUrl}"]')`;
            } else if (isTarget) {
                segment = `frame_locator('iframe').nth(${targetIdx - 1})`;
            } else {
                segment = `frame_locator('iframe')`;
            }
            chain.push(segment);
            isTarget = false;
            current = current.parentFrame();
        }
        chain.reverse();
        return chain.map(s => s + '.').join('');
    }
    """

    code_template = """
async (page) => {
__COOKIES__
    await page.goto(__URL__, { timeout: 45000 });
    await page.waitForTimeout(3000);

__BUILD_FRAME_PREFIX__

    const jsCrawler = __JS_CRAWLER__;

    const frames = page.frames();
    const allDiscovered = [];
    for (let idx = 0; idx < frames.length; idx++) {
        const frame = frames[idx];
        try {
            const framePrefix = frame === page.mainFrame() ? "" : buildFramePrefix(frame, idx);

            // Scroll each frame's document to the bottom in a few increments before capture, so
            // lazy-loaded/infinite-scroll elements exist in the DOM when jsCrawler runs (a single
            // immediate snapshot only ever sees above-the-fold content).
            try {
                await frame.evaluate(() => {
                    return new Promise(resolve => {
                        let steps = 0;
                        const step = () => {
                            window.scrollTo(0, document.body.scrollHeight);
                            steps += 1;
                            if (steps >= 3) { resolve(true); return; }
                            setTimeout(step, 400);
                        };
                        step();
                    });
                });
            } catch (e) { /* frame may not have a scrollable document (e.g. a widget-only iframe) */ }

            const items = await frame.evaluate(jsCrawler);
            for (const item of items) {
                item.framePrefix = framePrefix;
                allDiscovered.push(item);
            }
        } catch (e) {
            // could not scan this frame, skip it
        }
    }
    return allDiscovered;
}
"""
    code = (
        code_template
        .replace("__COOKIES__", cookies_js)
        .replace("__URL__", json.dumps(url))
        .replace("__BUILD_FRAME_PREFIX__", js_build_frame_prefix)
        .replace("__JS_CRAWLER__", js_crawler)
    )

    async with PlaywrightMCPClient(site_name=site_name, storage_state_override=storage_state_override) as client:
        try:
            all_discovered = await client.run_code_unsafe(code)
        except Exception as e:
            # Re-raise instead of swallowing: capture_elements()'s caller needs to see this
            # failure to fall back to _fallback_capture() and record an honest discovery mode
            # (Cached/Imported/AI Reconstruction) instead of silently leaving a stale repository
            # file in place and letting the pipeline treat it as a fresh live discovery
            # (changes2.md: "SEDE technically succeeded even though navigation failed").
            print(f"[Error] Failed to navigate to {url}: {e}")
            raise

    if not isinstance(all_discovered, list):
        raise RuntimeError(f"Unexpected live-capture result: {all_discovered!r}")

    print(f"Discovery complete. Found {len(all_discovered)} element candidates.")

    new_locators = {}
    for item in all_discovered:
        prefix = item.get("framePrefix", "")
        
        # If crawled item is a table metadata block
        if item.get("isTable"):
            t_name = item["tableName"]
            new_locators[t_name] = {
                "headers": item["headers"],
                "rows": "dynamic",
                "actions": item["actions"]
            }
            continue
            
        # Scoped standard element candidates
        tag = item["tagName"]
        type_attr = item["type"]
        id_attr = item["id"]
        name_attr = item["name"]
        placeholder = item["placeholder"]
        aria_label = item["ariaLabel"]
        test_id = item["testId"]
        text = item["textContent"]
        role = item["role"]
        className = item.get("className", "")
        
        candidates = []
        
        # 1. Test ID (Data-test or data-testid)
        if test_id:
            candidates.append((f"locator('[data-test=\"{test_id}\"]')", 100))
            candidates.append((f"get_by_testid('{test_id}')", 95))
            
        # 2. Stable Element ID
        if id_attr:
            is_autogen = bool(re.search(r'\d{4,}', id_attr) or re.search(r'[a-f0-9]{8,}', id_attr))
            score = 20 if is_autogen else 90
            candidates.append((f"locator('#{id_attr}')", score))
            
        # 3. Role and Name
        if role and (aria_label or text):
            name_val = aria_label or text
            if len(name_val) < 60:
                name_escaped = name_val.replace("'", "\\'")
                candidates.append((f"get_by_role('{role}', {{ name: '{name_escaped}', exact: true }})", 95))
                candidates.append((f"get_by_role('{role}', {{ name: '{name_escaped}' }})", 90))
                
        # 4. Accessible label
        if aria_label:
            aria_escaped = aria_label.replace("'", "\\'")
            candidates.append((f"get_by_label('{aria_escaped}')", 90))
            
        # 5. Placeholders
        if placeholder:
            placeholder_escaped = placeholder.replace("'", "\\'")
            candidates.append((f"get_by_placeholder('{placeholder_escaped}')", 90))
            
        # 6. CSS tags/classes
        if className:
            first_class = className.split()[0]
            first_class_clean = re.sub(r'[^a-zA-Z0-9_-]', '', first_class)
            if first_class_clean:
                candidates.append((f"locator('{tag}.{first_class_clean}')", 80))
                
        # 7. Validated Relative XPath
        if item.get("xpathValid") and item.get("relativeXpath"):
            candidates.append((item["relativeXpath"], 70))
            
        # 8. Text content
        if text and len(text) < 40:
            text_escaped = text.replace("'", "\\'")
            candidates.append((f"get_by_text('{text_escaped}', exact=True)", 50))
            
        # 9. Fallback tag name
        candidates.append((f"locator('{tag}')", 10))
        
        # Sort by confidence score descending
        candidates.sort(key=lambda x: x[1], reverse=True)
        
        if not candidates:
            continue
            
        # Extract absolute xpath debug
        abs_xpath = item.get("absoluteXpath", "")
        
        # Map candidates to strategy mapping V2 structure
        v2_map = map_candidates_to_v2_format(candidates, abs_xpath)
        
        # Prepend frame prefix to preferred/fallbacks
        v2_map["preferred"]["value"] = prefix + v2_map["preferred"]["value"]
        for fb in v2_map["fallbacks"]:
            fb["value"] = prefix + fb["value"]
            
        # EIE Additions
        class_info = classify_element(
            tag, 
            type_attr, 
            role, 
            class_list=item.get("classList", []), 
            placeholder=placeholder, 
            aria_label=aria_label, 
            text=text
        )
        stability_info = analyze_stability(id_attr, className)
        fingerprint_info = generate_fingerprint(item, class_info)
        
        v2_map["identity"] = {
            "tag": tag,
            "id": id_attr,
            "class": className,
            "classList": item.get("classList", []),
            "name": name_attr,
            "role": role,
            "aria_label": aria_label,
            "placeholder": placeholder,
            "type": type_attr,
            "value": item.get("value", ""),
            "title": item.get("title", ""),
            "href": item.get("href", ""),
            "src": item.get("src", ""),
            "alt": item.get("alt", ""),
            "tabindex": item.get("tabindex", ""),
            "disabled": item.get("disabled", False),
            "readonly": item.get("readonly", False),
            "required": item.get("required", False),
            "autocomplete": item.get("autocomplete", ""),
            "data_testid": test_id,
            "data_attributes": item.get("dataAttributes", {}),
            "aria_labelledby": item.get("ariaLabelledby", ""),
            "aria_describedby": item.get("ariaDescribedby", ""),
            "aria_hidden": item.get("ariaHidden", ""),
            "aria_expanded": item.get("ariaExpanded", ""),
            "aria_selected": item.get("ariaSelected", ""),
            "aria_controls": item.get("ariaControls", ""),
            "aria_current": item.get("ariaCurrent", ""),
            "aria_required": item.get("ariaRequired", ""),
            "visible_text": text
        }
        v2_map["classification"] = class_info
        v2_map["stability"] = stability_info
        v2_map["fingerprint"] = fingerprint_info

        base_name = deduce_element_name(item)
        
        # Resolve name collisions
        unique_name = base_name
        counter = 2
        while unique_name in new_locators:
            unique_name = f"{base_name}_{counter}"
            counter += 1
            
        new_locators[unique_name] = v2_map
        
    print(f"Compiled {len(new_locators)} structured locator definitions.")
    ElementRepositoryBuilder.update_repository(page_name, new_locators)

def deduce_element_name(item: dict) -> str:
    """Deduces a readable snake_case name for the element based on its key attributes."""
    test_id = item["testId"]
    id_attr = item["id"]
    aria_label = item["ariaLabel"]
    text = item["textContent"]
    placeholder = item["placeholder"]
    name_attr = item["name"]
    role = item["role"]
    tag = item["tagName"]
    
    base_name = ""
    if test_id:
        base_name = sanitize_name(test_id)
    elif id_attr and not bool(re.search(r'\d{4,}', id_attr)):
        base_name = sanitize_name(id_attr)
    elif aria_label:
        base_name = sanitize_name(aria_label)
    elif placeholder:
        base_name = sanitize_name(placeholder)
    elif text and len(text) < 40:
        base_name = sanitize_name(text)
    elif name_attr:
        base_name = sanitize_name(name_attr)
    else:
        base_name = f"unknown_{tag}"
        
    if role in ["button", "link", "checkbox", "radio"]:
        if not base_name.endswith(f"_{role}"):
            base_name = f"{base_name}_{role}"
    elif tag == "input" and not base_name.endswith("_input"):
        base_name = f"{base_name}_input"
        
    return base_name

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python utilities/auto_element_capturer.py <URL> <page_name>")
        sys.exit(1)
        
    target_url = sys.argv[1]
    name_of_page = sys.argv[2]

    discovery_mode = capture_elements(target_url, name_of_page)
    print(f"[SEDE] Discovery mode: {discovery_mode}")
