import os
import json
import yaml
from pathlib import Path
from typing import Optional, Dict, Any

class ApiDiscoveryHelper:
    """
    Utility class to automatically discover and parse API specifications
    (Swagger/OpenAPI JSON/YAML or Postman Collections) from the workspace.
    """

    @staticmethod
    def discover_specs(workspace_dir: Path) -> str:
        """
        Scans workspace directory for API specifications and formats them as markdown.
        """
        discovered_content = []
        
        # Scan up to 2 levels deep
        for root, dirs, files in os.walk(workspace_dir):
            # Calculate depth
            depth = len(Path(root).relative_to(workspace_dir).parts)
            if depth > 2:
                # Do not scan deeper
                continue
                
            for file in files:
                filepath = Path(root) / file
                
                # Skip hidden directories, venv, node_modules
                if any(p.startswith(".") or p in ["venv", "node_modules", ".venv"] for p in filepath.parts):
                    continue
                    
                if file.endswith((".json", ".yaml", ".yml")):
                    spec_md = ApiDiscoveryHelper._try_parse_spec(filepath)
                    if spec_md:
                        discovered_content.append(spec_md)
                        
        if discovered_content:
            return "\n\n---\n\n# Auto-Discovered API Specifications\n\n" + "\n\n".join(discovered_content)
        return ""

    @staticmethod
    def _try_parse_spec(filepath: Path) -> Optional[str]:
        """Attempts to parse a file as Swagger/OpenAPI or Postman Collection."""
        try:
            content = ""
            with open(filepath, "r", encoding="utf-8") as f:
                content = f.read()
                
            # Try to load as JSON
            data = None
            if filepath.suffix == ".json":
                try:
                    data = json.loads(content)
                except Exception:
                    pass
            elif filepath.suffix in (".yaml", ".yml"):
                try:
                    data = yaml.safe_load(content)
                except Exception:
                    pass
                    
            if not data or not isinstance(data, dict):
                return None
                
            # Check for Swagger/OpenAPI
            if "openapi" in data or "swagger" in data:
                return ApiDiscoveryHelper._format_openapi(data, filepath.name)
                
            # Check for Postman Collection
            if "info" in data and "item" in data:
                info = data.get("info", {})
                if isinstance(info, dict) and "schema" in info:
                    if "schema" in info and "postman" in info["schema"]:
                        return ApiDiscoveryHelper._format_postman(data, filepath.name)
                        
        except Exception:
            pass
        return None

    @staticmethod
    def _format_openapi(data: Dict[str, Any], filename: str) -> str:
        """Formats OpenAPI specification dictionary to Markdown."""
        title = data.get("info", {}).get("title", "OpenAPI Specification")
        version = data.get("info", {}).get("version", "1.0.0")
        description = data.get("info", {}).get("description", "")
        
        md = [
            f"## [OpenAPI Specification] {title} (v{version})",
            f"*Source file: `{filename}`*",
            f"{description}\n",
            "### Endpoints Discovered:\n"
        ]
        
        paths = data.get("paths", {})
        if isinstance(paths, dict):
            for path, path_data in paths.items():
                if isinstance(path_data, dict):
                    for method, method_data in path_data.items():
                        if method.lower() in ("get", "post", "put", "delete", "patch", "options", "head"):
                            summary = method_data.get("summary", "")
                            desc = method_data.get("description", "")
                            md.append(f"*   `{method.upper()}` **{path}**")
                            if summary:
                                md.append(f"    *   *Summary*: {summary}")
                            if desc:
                                md.append(f"    *   *Description*: {desc}")
                                
                            # Parameters
                            params = method_data.get("parameters", [])
                            if params:
                                md.append("    *   *Parameters*:")
                                for param in params:
                                    if isinstance(param, dict):
                                        p_name = param.get("name", "")
                                        p_in = param.get("in", "")
                                        p_req = "Required" if param.get("required") else "Optional"
                                        md.append(f"        *   `{p_name}` ({p_in}, {p_req})")
                                        
                            # Request body (OpenAPI v3)
                            req_body = method_data.get("requestBody", {})
                            if isinstance(req_body, dict) and "content" in req_body:
                                md.append("    *   *Request Body*: JSON schema detected")
                                
        return "\n".join(md)

    @staticmethod
    def _format_postman(data: Dict[str, Any], filename: str) -> str:
        """Formats Postman Collection dictionary to Markdown."""
        name = data.get("info", {}).get("name", "Postman Collection")
        description = data.get("info", {}).get("description", "")
        
        md = [
            f"## [Postman Collection] {name}",
            f"*Source file: `{filename}`*",
            f"{description}\n",
            "### Items / Endpoints Discovered:\n"
        ]
        
        items = data.get("item", [])
        ApiDiscoveryHelper._parse_postman_items(items, md)
        return "\n".join(md)

    @staticmethod
    def _parse_postman_items(items: list, md: list, prefix: str = ""):
        """Recursively parses Postman folder hierarchy and appends requests to Markdown list."""
        for item in items:
            if not isinstance(item, dict):
                continue
                
            name = item.get("name", "")
            # Folder
            if "item" in item:
                folder_name = f"{prefix}/{name}" if prefix else name
                md.append(f"### Folder: `{folder_name}`")
                ApiDiscoveryHelper._parse_postman_items(item["item"], md, folder_name)
            # Request
            elif "request" in item:
                req = item["request"]
                if isinstance(req, dict):
                    method = req.get("method", "GET")
                    url_data = req.get("url", "")
                    url_str = ""
                    if isinstance(url_data, dict):
                        url_str = url_data.get("raw", "")
                    else:
                        url_str = str(url_data)
                    md.append(f"*   `{method}` **{url_str}** ({name})")
                    desc = req.get("description", "")
                    if desc:
                        md.append(f"    *   *Description*: {desc}")
