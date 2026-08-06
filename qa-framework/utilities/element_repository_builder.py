import re
import json
import sys
import datetime
from pathlib import Path
from typing import Dict, Any

def generate_change_report(page_name: str, existing_locs: dict, new_locs: dict) -> str:
    """Generates a DOM Change Report comparing existing and newly discovered locators."""
    added = []
    removed = []
    modified = []
    
    for k in new_locs.keys():
        if k not in existing_locs:
            added.append(k)
        else:
            old_item = existing_locs[k]
            new_item = new_locs[k]
            
            old_id_dict = old_item.get("identity", {})
            new_id_dict = new_item.get("identity", {})
            
            if old_id_dict and new_id_dict:
                changes = []
                risk_level = "LOW"
                recs = []
                
                for attr in ["role", "data_testid", "id", "class", "visible_text"]:
                    old_val = old_id_dict.get(attr)
                    new_val = new_id_dict.get(attr)
                    if old_val != new_val:
                        changes.append(f"Attribute '{attr}' changed from '{old_val}' to '{new_val}'")
                        if attr in ["role", "data_testid"]:
                            risk_level = "HIGH"
                            recs.append("Manual review required - critical locator attribute modified.")
                        elif attr == "visible_text" and (not old_val or not new_val or len(str(old_val)) != len(str(new_val))):
                            if risk_level != "HIGH":
                                risk_level = "MEDIUM"
                            recs.append("Verify if visible text change impacts test assertions.")
                        elif attr in ["id", "class"]:
                            stability = new_item.get("stability", {}).get(attr, {})
                            if not stability.get("stable", True):
                                pass
                            else:
                                if risk_level == "LOW":
                                    risk_level = "MEDIUM"
                                recs.append(f"Stable attribute '{attr}' changed. Verify if locator needs updating.")
                                
                if changes:
                    if risk_level == "LOW":
                        recs.append("Only dynamic attributes changed. Existing fingerprint remains valid.")
                    modified.append({
                        "name": k,
                        "changes": changes,
                        "risk": risk_level,
                        "recs": recs
                    })
                    
    for k in existing_locs.keys():
        if k not in new_locs:
            removed.append(k)
            
    if not added and not removed and not modified:
        return ""
        
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    report = []
    report.append(f"# DOM Change Report: `{page_name}`\n")
    report.append(f"**Generated At:** {timestamp}\n")
    report.append(f"## Summary of Changes")
    report.append(f"- **Added Elements:** {len(added)}")
    report.append(f"- **Removed Elements:** {len(removed)}")
    report.append(f"- **Modified Elements:** {len(modified)}\n")
    
    if added:
        report.append("### Added Elements")
        for a in added:
            cat = new_locs[a].get("classification", {}).get("subtype", "Unknown")
            report.append(f"- `{a}` (Type: {cat})")
        report.append("")
        
    if removed:
        report.append("### Removed Elements")
        for r in removed:
            report.append(f"- `{r}`")
        report.append("")
        
    if modified:
        report.append("### Modified Elements Detail")
        report.append("| Element Name | Modifications | Risk Level | Recommendations |")
        report.append("|---|---|---|---|")
        for m in modified:
            changes_desc = "<br>".join(m["changes"])
            recs_desc = " ".join(m["recs"])
            report.append(f"| `{m['name']}` | {changes_desc} | **{m['risk']}** | {recs_desc} |")
        report.append("")
        
    return "\n".join(report)

class ElementRepositoryBuilder:
    """Parses Playwright Codegen outputs and merges discovered elements into page-wise JSON repositories."""

    @staticmethod
    def parse_codegen_script(script_text: str) -> Dict[str, Dict[str, Any]]:
        """
        Parses playwright script actions and extracts the locator chains.
        Returns a dictionary of {element_name: {"preferred": locator_string, "fallbacks": []}}
        """
        locators = {}
        
        # Regex to match page locator calls ending with standard actions (fill, click, hover, check, select, etc.)
        pattern = r"page\.((?:get_by_|locator|xpath)[\s\S]+?)\.(?:fill|click|press|check|uncheck|select_option|hover|focus|dblclick|drag_to|screenshot)"
        matches = re.findall(pattern, script_text)
        
        for match in matches:
            locator_expr = match.strip()
            # Clean and normalize line breaks/whitespace
            locator_expr = re.sub(r"\s+", " ", locator_expr)
            element_name = ElementRepositoryBuilder._generate_element_name(locator_expr)
            if element_name:
                locators[element_name] = {
                    "preferred": locator_expr,
                    "fallbacks": []
                }
                
        return locators

    @staticmethod
    def _generate_element_name(locator_expr: str) -> str:
        """Translates a Playwright locator expression into a descriptive snake_case name."""
        # 1. Match get_by_role(role, options)
        role_match = re.match(r"get_by_role\s*\(\s*(['\"])(.*?)\1\s*,\s*(.+)\)", locator_expr)
        if role_match:
            role = role_match.group(2).lower()
            opts_str = role_match.group(3)
            name_match = re.search(r"name\s*[:=]\s*(['\"])(.*?)\1", opts_str)
            if name_match:
                name = name_match.group(2).lower()
                clean_name = re.sub(r"[^a-z0-9_]+", "_", name).strip("_")
                return f"{clean_name}_{role}"
            return f"element_{role}"
            
        # 2. Match get_by_label, get_by_placeholder, etc.
        method_match = re.match(r"get_by_(label|placeholder|text|testid|title|alt_text)\s*\(\s*(['\"])(.*?)\2\s*\)", locator_expr)
        if method_match:
            method = method_match.group(1)
            val = method_match.group(3).lower()
            clean_val = re.sub(r"[^a-z0-9_]+", "_", val).strip("_")
            suffix = "input" if method in ("label", "placeholder", "testid") else "element"
            return f"{clean_val}_{suffix}"
            
        # 3. Match locator(selector)
        loc_match = re.match(r"locator\s*\(\s*(['\"])(.*?)\1\s*\)", locator_expr)
        if loc_match:
            selector = loc_match.group(2)
            # Remove hash/dot tags and clean symbols
            clean_sel = re.sub(r"[^a-zA-Z0-9_]+", "_", selector).strip("_").lower()
            return f"{clean_sel}_locator"
            
        return "unknown_element"

    @staticmethod
    def _extract_locator_str(locator_entry: Any) -> str:
        """Helper to extract a string locator expression from old/new JSON formats."""
        if not locator_entry:
            return ""
        if isinstance(locator_entry, str):
            return locator_entry
        if isinstance(locator_entry, dict):
            if "value" in locator_entry:
                val = locator_entry["value"]
                if isinstance(val, str):
                    return val
                return ElementRepositoryBuilder._extract_locator_str(val)
            preferred = locator_entry.get("preferred")
            if preferred:
                return ElementRepositoryBuilder._extract_locator_str(preferred)
            loc = locator_entry.get("locator", "")
            if loc:
                return ElementRepositoryBuilder._extract_locator_str(loc)
        return ""

    @staticmethod
    def get_playwright_command(element_name: str, locator_str: str) -> str:
        """Generates a sample executable Playwright Python command for the element."""
        clean_loc = locator_str.strip()
        
        # If it doesn't already start with get_by or locator or frame_locator, wrap it in locator()
        if not (clean_loc.startswith("get_by_") or clean_loc.startswith("locator") or clean_loc.startswith("frame_locator")):
            clean_loc = f"locator('{clean_loc}')"
            
        if element_name.endswith("_button") or element_name.endswith("_link"):
            return f"page.{clean_loc}.click()"
        elif element_name.endswith("_input") or "search" in element_name or "text" in element_name:
            return f"page.{clean_loc}.fill('value')"
        elif element_name.endswith("_checkbox"):
            return f"page.{clean_loc}.check()"
        elif element_name.endswith("_combobox") or element_name.endswith("_select") or element_name.endswith("_dropdown"):
            return f"page.{clean_loc}.select_option('value')"
        else:
            return f"page.{clean_loc}.click()"

    @staticmethod
    def update_repository(page_name: str, new_locators: Dict[str, Dict[str, Any]], force_update: bool = False) -> None:
        """Updates or creates a locator repository JSON file for the given page name."""
        repo_dir = Path(__file__).parent.parent / "element_repository"
        repo_dir.mkdir(exist_ok=True)
        repo_path = repo_dir / f"{page_name}.json"
        
        existing_locators = {}
        if repo_path.exists():
            try:
                with open(repo_path, "r", encoding="utf-8") as f:
                    existing_locators = json.load(f)
            except Exception as e:
                print(f"Error loading existing repository: {e}")
                
        # Merge new locators with safety checks and EIE metadata enrichment
        added_count = 0
        
        # DOM Change Detection
        if existing_locators:
            report_content = generate_change_report(page_name, existing_locators, new_locators)
            if report_content:
                reports_dir = repo_dir / "docs" / "change_reports"
                reports_dir.mkdir(parents=True, exist_ok=True)
                timestamp_str = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                report_path = reports_dir / f"dom_change_report_{page_name}_{timestamp_str}.md"
                try:
                    with open(report_path, "w", encoding="utf-8") as f:
                        f.write(report_content)
                    print(f"[EIE] Generated DOM Change Report at: {report_path}")
                except Exception as e:
                    print(f"[Error] Failed to write DOM change report: {e}")

        for k, v in new_locators.items():
            is_table = "actions" in v
            if k in existing_locators:
                if is_table:
                    # Safely merge table actions
                    existing_actions = existing_locators[k].setdefault("actions", {})
                    new_actions = v.get("actions", {})
                    for act_name, act_val in new_actions.items():
                        if act_name not in existing_actions:
                            existing_actions[act_name] = act_val
                            added_count += 1
                else:
                    new_primary = ElementRepositoryBuilder._extract_locator_str(v)
                    existing_primary = ElementRepositoryBuilder._extract_locator_str(existing_locators[k])
                    
                    # Merge EIE metadata into existing locator definition
                    for eie_key in ["identity", "classification", "stability", "fingerprint"]:
                        if eie_key in v:
                            existing_locators[k][eie_key] = v[eie_key]
                    
                    if existing_primary != new_primary:
                        # Allow overwrite during healing updates (force_update=True)
                        if force_update:
                            existing_locators[k].update(v)
                            added_count += 1
                        else:
                            # If not forced, we just enriched with EIE, but don't overwrite locator path
                            added_count += 1
            else:
                existing_locators[k] = v
                added_count += 1
                
        if added_count > 0 or not repo_path.exists() or force_update:
            try:
                with open(repo_path, "w", encoding="utf-8") as f:
                    json.dump(existing_locators, f, indent=4)
                print(f"[Success] Updated '{repo_path.name}' repository: added/healed/enriched {added_count} elements.")
            except Exception as e:
                print(f"[Error] Failed to write repository file: {e}")
        else:
            print(f"[Info] No new unique locators to append in '{repo_path.name}'.")

        # Generate markdown documentation for manual testers
        try:
            docs_dir = repo_dir / "docs"
            docs_dir.mkdir(exist_ok=True)
            doc_path = docs_dir / f"{page_name}.md"
            
            with open(doc_path, "w", encoding="utf-8") as md_file:
                md_file.write(f"# Locator Repository: `{page_name}`\n\n")
                md_file.write("This file is auto-generated for manual testers and developers to understand the UI locators available for this page.\n\n")
                md_file.write("| Element Name | Locator Expression | Playwright Command / Usage | Description / Usage Hint |\n")
                md_file.write("|---|---|---|---|\n")
                
                # Sort keys for consistent documentation output
                for k in sorted(existing_locators.keys()):
                    entry = existing_locators[k]
                    if "actions" in entry:
                        continue  # Skip table components, documented below
                        
                    primary = ElementRepositoryBuilder._extract_locator_str(entry)
                    fallbacks = entry.get("fallbacks", [])
                    
                    # Clean markdown escaping for pipes inside expressions
                    primary_escaped = primary.replace("|", "\\|")
                    # Calculate Playwright command
                    cmd = ElementRepositoryBuilder.get_playwright_command(k, primary)
                    cmd_escaped = cmd.replace("|", "\\|")
                    # Deduce hint from name
                    hint = k.replace("_", " ").title()
                    
                    # Extract confidence
                    pref_block = entry.get("preferred")
                    confidence = pref_block.get("confidence", 95) if isinstance(pref_block, dict) else 95
                    hint = f"{hint}<br>**Confidence:** {confidence}%"
                    
                    if fallbacks:
                        fb_strs = []
                        for f in fallbacks:
                            f_str = ElementRepositoryBuilder._extract_locator_str(f)
                            f_conf = f.get("confidence", 70) if isinstance(f, dict) else 70
                            fb_strs.append(f"`{f_str.replace('|', '\\|')}` (Conf: {f_conf}%)")
                        hint = f"{hint}<br>**Fallbacks:** {', '.join(fb_strs)}"
                        
                    # Absolute XPath Debug Block
                    debug_block = entry.get("debug", {})
                    abs_xpath = debug_block.get("absolute_xpath") if isinstance(debug_block, dict) else None
                    if abs_xpath:
                        hint = f"{hint}<br>**Debug Absolute XPath:** `{abs_xpath.replace('|', '\\|')}`"
                        
                    # EIE metadata enhancement in docs
                    class_data = entry.get("classification", {})
                    stability_data = entry.get("stability", {})
                    identity_data = entry.get("identity", {})
                    fingerprint_data = entry.get("fingerprint", {})
                    
                    eie_desc = []
                    if class_data:
                        eie_desc.append(f"**Category:** {class_data.get('category')} / {class_data.get('subtype')}")
                        eie_desc.append(f"**Semantics:** {class_data.get('semantic')}")
                    
                    stable_attrs = []
                    dynamic_attrs = []
                    for attr_k, attr_v in stability_data.items():
                        if isinstance(attr_v, dict):
                            is_stable = attr_v.get("stable", True)
                            score = attr_v.get("score", 95)
                            reason = attr_v.get("reason", "")
                            desc_str = f"`{attr_k}` (Score: {score}%)"
                            if is_stable:
                                stable_attrs.append(desc_str)
                            else:
                                dynamic_attrs.append(f"{desc_str} - *{reason}*")
                                
                    if stable_attrs:
                        eie_desc.append(f"**Stable Attributes:** {', '.join(stable_attrs)}")
                    if dynamic_attrs:
                        eie_desc.append(f"**Dynamic Attributes:** {', '.join(dynamic_attrs)}")
                        
                    # ARIA accessibility information
                    if identity_data:
                        aria_info = []
                        for aria_k in ["role", "aria_label", "aria_labelledby", "aria_describedby", "aria_required"]:
                            aria_val = identity_data.get(aria_k)
                            if aria_val:
                                aria_info.append(f"`{aria_k}='{aria_val}'`")
                        if aria_info:
                            eie_desc.append(f"**Accessibility (ARIA):** {', '.join(aria_info)}")
                            
                    # Fingerprint summary
                    if fingerprint_data:
                        fingerprint_summary = []
                        for fp_k in ["tag", "role", "data_testid", "visible_text"]:
                            fp_v = fingerprint_data.get(fp_k)
                            if fp_v:
                                fingerprint_summary.append(f"`{fp_k}='{fp_v}'`")
                        if fingerprint_summary:
                            eie_desc.append(f"**Fingerprint Summary:** {', '.join(fingerprint_summary)}")
                            
                    if eie_desc:
                        hint = f"{hint}<br>" + "<br>".join(eie_desc)
                        
                    md_file.write(f"| `{k}` | `{primary_escaped}` | `{cmd_escaped}` | {hint} |\n")
                    
                # Append dedicated documentation for tables
                for k in sorted(existing_locators.keys()):
                    entry = existing_locators[k]
                    if "actions" not in entry:
                        continue
                        
                    md_file.write(f"\n## Table: `{k}`\n\n")
                    headers = entry.get("headers", [])
                    md_file.write(f"**Headers:** {', '.join(headers)}\n\n")
                    md_file.write("| Action Name | Preferred Locator | Strategy | Abstraction Command | Relative XPath / Fallbacks |\n")
                    md_file.write("|---|---|---|---|---|\n")
                    
                    actions = entry.get("actions", {})
                    for act_name in sorted(actions.keys()):
                        act_entry = actions[act_name]
                        pref = act_entry.get("preferred", {})
                        pref_val = ElementRepositoryBuilder._extract_locator_str(pref)
                        pref_strategy = pref.get("strategy", "role") if isinstance(pref, dict) else "role"
                        pref_conf = pref.get("confidence", 95) if isinstance(pref, dict) else 95
                        
                        # Calculate Abstraction Layer command usage
                        abs_cmd = f"page_object.get_table('{k}').click_action(row_identifier='John', action='{act_name}')"
                        
                        fallbacks = act_entry.get("fallbacks", [])
                        fb_strs = []
                        for f in fallbacks:
                            f_str = ElementRepositoryBuilder._extract_locator_str(f)
                            f_strat = f.get("strategy", "relative_xpath") if isinstance(f, dict) else "relative_xpath"
                            f_conf = f.get("confidence", 70) if isinstance(f, dict) else 70
                            fb_strs.append(f"`{f_str.replace('|', '\\|')}` (Strategy: {f_strat}, Conf: {f_conf}%)")
                            
                        debug_block = act_entry.get("debug", {})
                        abs_xpath = debug_block.get("absolute_xpath") if isinstance(debug_block, dict) else None
                        if abs_xpath:
                            fb_strs.append(f"`{abs_xpath.replace('|', '\\|')}` (Strategy: absolute_xpath, Conf: 10%)")
                            
                        fb_desc = "<br>".join(fb_strs) if fb_strs else "None"
                        md_file.write(f"| `{act_name}` | `{pref_val.replace('|', '\\|')}` (Conf: {pref_conf}%) | {pref_strategy} | `{abs_cmd}` | {fb_desc} |\n")
                        
            print(f"[Success] Generated Markdown documentation at: 'element_repository/docs/{page_name}.md'")
        except Exception as e:
            print(f"[Error] Failed to generate Markdown documentation: {e}")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python utilities/element_repository_builder.py <page_name>")
        sys.exit(1)
        
    page = sys.argv[1].replace(".json", "")
    print("Paste your Playwright Codegen script lines below. Press Ctrl+D (or Ctrl+Z on Windows + Enter) when done:")
    try:
        user_script = sys.stdin.read()
    except KeyboardInterrupt:
        print("\nOperation cancelled.")
        sys.exit(0)
        
    parsed_locs = ElementRepositoryBuilder.parse_codegen_script(user_script)
    if not parsed_locs:
        print("No valid locator operations found in the input.")
    else:
        print(f"\nDiscovered {len(parsed_locs)} elements:")
        for name, value in parsed_locs.items():
            primary = value.get("preferred") or value.get("locator", "")
            print(f"  * {name} -> {primary}")
        print()
        ElementRepositoryBuilder.update_repository(page, parsed_locs)
