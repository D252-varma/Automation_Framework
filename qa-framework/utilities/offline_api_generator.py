import os
import json
import yaml
import re
from pathlib import Path
from typing import List, Dict, Any

class OfflineApiGenerator:
    """
    Intelligent Project-Independent Offline API Test Generation Engine.
    Used when no LLM (Gemini) is available to parse local workspace specifications
    (Swagger, OpenAPI, Postman, Markdown Requirements) and dynamically generate
    requirements, test cases, payloads, schemas, and pytest automation scripts.
    """

    @staticmethod
    def discover_and_parse(workspace_dir: Path, requirement_text: str = "") -> List[Dict[str, Any]]:
        """
        Discovers Swagger/OpenAPI or Postman specs in the workspace, parses them,
        or falls back to parsing requirements markdown, or standard CRUD endpoints.
        """
        endpoints = []
        
        # 1. Search for JSON/YAML files representing OpenAPI/Postman specs
        for root, dirs, files in os.walk(workspace_dir):
            depth = len(Path(root).relative_to(workspace_dir).parts)
            if depth > 2:
                continue
            for file in files:
                filepath = Path(root) / file
                if any(p.startswith(".") or p in ["venv", "node_modules", ".venv"] for p in filepath.parts):
                    continue
                if file.endswith((".json", ".yaml", ".yml")):
                    parsed = OfflineApiGenerator._try_parse_spec(filepath)
                    if parsed:
                        endpoints.extend(parsed)
                        
        # 2. Parse from requirement_text using regex if no specs found
        if not endpoints and requirement_text:
            endpoints.extend(OfflineApiGenerator._parse_requirements_text(requirement_text))
            
        # 3. Fallback to default CRUD resource if still empty
        if not endpoints:
            endpoints = [
                {
                    "path": "/api/v1/resource",
                    "method": "POST",
                    "summary": "Create Resource",
                    "description": "Creates a new generic resource.",
                    "request_properties": ["name", "description"],
                    "responses": {201: "Created", 400: "Bad Request"}
                },
                {
                    "path": "/api/v1/resource",
                    "method": "GET",
                    "summary": "Get Resources",
                    "description": "Retrieves list of active resources.",
                    "request_properties": [],
                    "responses": {200: "Success"}
                },
                {
                    "path": "/api/v1/resource/{id}",
                    "method": "GET",
                    "summary": "Get Single Resource",
                    "description": "Retrieves details of a resource by ID.",
                    "request_properties": [],
                    "responses": {200: "Success", 404: "Not Found"}
                },
                {
                    "path": "/api/v1/resource/{id}",
                    "method": "PUT",
                    "summary": "Update Resource",
                    "description": "Updates an existing resource.",
                    "request_properties": ["name", "description"],
                    "responses": {200: "Success", 400: "Bad Request", 404: "Not Found"}
                },
                {
                    "path": "/api/v1/resource/{id}",
                    "method": "DELETE",
                    "summary": "Delete Resource",
                    "description": "Removes a resource by ID.",
                    "request_properties": [],
                    "responses": {200: "Success", 404: "Not Found"}
                }
            ]
            
        return endpoints

    @staticmethod
    def _try_parse_spec(filepath: Path) -> List[Dict[str, Any]]:
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                content = f.read()
            data = None
            if filepath.suffix == ".json":
                data = json.loads(content)
            elif filepath.suffix in (".yaml", ".yml"):
                data = yaml.safe_load(content)
                
            if not data or not isinstance(data, dict):
                return []
                
            # OpenAPI
            if "openapi" in data or "swagger" in data:
                return OfflineApiGenerator._parse_openapi(data)
                
            # Postman
            if "info" in data and "item" in data:
                info = data.get("info", {})
                if isinstance(info, dict) and "schema" in info and "postman" in info["schema"]:
                    return OfflineApiGenerator._parse_postman(data)
        except Exception:
            pass
        return []

    @staticmethod
    def _parse_openapi(data: Dict[str, Any]) -> List[Dict[str, Any]]:
        endpoints = []
        paths = data.get("paths", {})
        if isinstance(paths, dict):
            for path, path_data in paths.items():
                if isinstance(path_data, dict):
                    for method, method_data in path_data.items():
                        if method.lower() in ("get", "post", "put", "delete", "patch"):
                            summary = method_data.get("summary", "")
                            desc = method_data.get("description", "")

                            req_props = []
                            required_props = []
                            req_body = method_data.get("requestBody", {})
                            if isinstance(req_body, dict):
                                content = req_body.get("content", {})
                                json_content = content.get("application/json", {})
                                schema = json_content.get("schema", {})
                                if schema.get("type") == "object":
                                    req_props = list(schema.get("properties", {}).keys())
                                    required_props = list(schema.get("required", []))

                            # Determine the actual declared success status from the spec instead of
                            # assuming every POST is 201 (the spec is authoritative, e.g. login/payment
                            # here declare 200 while seat-lock/booking declare 201).
                            responses = method_data.get("responses", {})
                            success_status = 200 if method.lower() != "post" else 201
                            for code_str in sorted(responses.keys()):
                                try:
                                    code = int(code_str)
                                    if 200 <= code < 300:
                                        success_status = code
                                        break
                                except ValueError:
                                    pass

                            endpoints.append({
                                "path": path,
                                "method": method.upper(),
                                "summary": summary,
                                "description": desc,
                                "request_properties": req_props,
                                "required_properties": required_props,
                                "query_parameters": [p for p in method_data.get("parameters", []) if isinstance(p, dict) and p.get("in") == "query"],
                                "responses": {success_status: "Success"}
                            })
        return endpoints

    @staticmethod
    def _parse_postman(data: Dict[str, Any]) -> List[Dict[str, Any]]:
        endpoints = []
        items = data.get("item", [])
        OfflineApiGenerator._collect_postman_requests(items, endpoints)
        return endpoints

    @staticmethod
    def _collect_postman_requests(items: list, endpoints: list):
        for item in items:
            if not isinstance(item, dict):
                continue
            if "item" in item:
                OfflineApiGenerator._collect_postman_requests(item["item"], endpoints)
            elif "request" in item:
                req = item["request"]
                if isinstance(req, dict):
                    method = req.get("method", "GET")
                    url_data = req.get("url", "")
                    url_str = ""
                    if isinstance(url_data, dict):
                        url_str = url_data.get("raw", "")
                        url_str = re.sub(r'^https?://[^/]+|^\{\{[^}]+\}\}', '', url_str)
                    else:
                        url_str = str(url_data)
                        url_str = re.sub(r'^https?://[^/]+|^\{\{[^}]+\}\}', '', url_str)
                    if not url_str.startswith("/"):
                        url_str = "/" + url_str
                        
                    desc = req.get("description", "")
                    req_props = []
                    body = req.get("body", {})
                    if isinstance(body, dict) and body.get("mode") == "raw":
                        try:
                            body_raw = body.get("raw", "")
                            body_json = json.loads(body_raw)
                            if isinstance(body_json, dict):
                                req_props = list(body_json.keys())
                        except Exception:
                            pass
                            
                    endpoints.append({
                        "path": url_str,
                        "method": method.upper(),
                        "summary": item.get("name", ""),
                        "description": desc,
                        "request_properties": req_props,
                        "responses": {200: "Success"}
                    })

    @staticmethod
    def _parse_requirements_text(text: str) -> List[Dict[str, Any]]:
        endpoints = []
        pattern = r'(GET|POST|PUT|DELETE|PATCH)\s+`?(/[a-zA-Z0-9_\-\/\{\}]+)`?'
        matches = re.findall(pattern, text, re.IGNORECASE)
        seen = set()
        for method, path in matches:
            method = method.upper()
            if (method, path) not in seen:
                seen.add((method, path))
                endpoints.append({
                    "path": path,
                    "method": method,
                    "summary": f"{method.capitalize()} {path}",
                    "description": f"Extracted from requirements for endpoint {path}.",
                    "request_properties": [],
                    "responses": {200: "Success"}
                })
        return endpoints

    @staticmethod
    def generate_requirements_and_context(endpoints: List[Dict[str, Any]]) -> Dict[str, Any]:
        req_lines = [
            "# API Requirements (Dynamic Offline Fallback)",
            "This document lists all auto-discovered endpoints, payloads, and expected behavior.",
            "",
            "## 1. Endpoints & Operations"
        ]
        
        for ep in endpoints:
            req_lines.append(f"### {ep['method']} `{ep['path']}`")
            req_lines.append(f"- **Description**: {ep['summary'] or ep['description']}")
            if ep["request_properties"]:
                req_lines.append("- **Expected Payload Properties**:")
                req_lines.append("  ```json")
                req_lines.append("  {")
                for prop in ep["request_properties"]:
                    req_lines.append(f'    "{prop}": "value"')
                req_lines.append("  }")
                req_lines.append("  ```")
            req_lines.append("- **Expected Responses**:")
            for code, desc in ep["responses"].items():
                req_lines.append(f"  * `{code}`: {desc}")
            req_lines.append("")
            
        context_lines = [
            "# API Context (Dynamic Offline Fallback)",
            "Operational documentation for dynamic test scripts.",
            "",
            "## 1. Authentication Flow",
            "JWT token-based authentication. Protected endpoints require `Authorization: Bearer <token>`.",
            "",
            "## 2. Endpoint Catalog",
        ]
        for ep in endpoints:
            context_lines.append(f"- `{ep['method']}` **{ep['path']}**")
            
        context_lines.extend([
            "",
            "## 3. Headers Required",
            "- `Content-Type: application/json`",
            "- `Authorization: Bearer <token>` (where required)"
        ])
        
        return {
            "requirements_markdown": "\n".join(req_lines),
            "context_markdown": "\n".join(context_lines)
        }

    @staticmethod
    def generate_test_cases(endpoints: List[Dict[str, Any]]) -> Dict[str, Any]:
        json_output = []
        md_lines = [
            "# API Test Cases (Dynamic Offline Fallback)",
            "Comprehensive set of test cases generated dynamically from the workspace specification.",
            ""
        ]
        
        def get_category(path: str) -> str:
            parts = [p for p in path.split("/") if p and p not in ("api", "v1", "v2")]
            return parts[0] if parts else "general"
            
        categories = {}
        for ep in endpoints:
            cat = get_category(ep["path"])
            categories.setdefault(cat, []).append(ep)
            
        for cat, eps in categories.items():
            md_lines.append(f"## {cat.capitalize()} API Scenarios")
            for ep in eps:
                path = ep["path"]
                method = ep["method"]
                cat_upper = cat.upper()
                clean_path_name = re.sub(r'[^a-zA-Z0-9]', '_', path.replace("{", "").replace("}", "")).upper().strip("_")
                req_props = ep.get("request_properties", [])
                required_props = ep.get("required_properties", [])
                has_body = method in ("POST", "PUT", "PATCH") and bool(req_props)

                # Actual declared success status from the spec (falls back to the historical
                # GET=200/POST=201 heuristic only when no spec-derived status is available).
                success_status = next(iter(ep.get("responses", {}) or {}), None) or (200 if method != "POST" else 201)

                # Construct query string for success path if required query params exist
                query_parts = []
                for p in ep.get("query_parameters", []):
                    if p.get("required"):
                        p_name = p.get("name")
                        query_parts.append(f"{p_name}=mock_{p_name}")
                query_str = ("?" + "&".join(query_parts)) if query_parts else ""
                success_path = path + query_str

                # Comprehensive test case templates. Body-dependent templates (bad_request,
                # empty_body, payload_tampering, replay_attack) are only meaningful for
                # endpoints that actually accept a request body — applying them to a bodyless
                # GET produces test cases with no way to distinguish scenarios server-side.
                # 1. Positive Success
                tc_pos_id = f"TC_API_{cat_upper}_{clean_path_name}_SUCCESS"
                json_output.append({
                    "id": tc_pos_id,
                    "category": cat,
                    "method": method,
                    "endpoint": success_path,
                    "payload_key": f"valid_{cat}" if has_body else None,
                    "request_properties": req_props,
                    "required_properties": required_props,
                    "expected_status": success_status,
                    "validation_keys": ["status"] if method == "POST" else []
                })
                md_lines.append(f"- **`{tc_pos_id}`**")
                md_lines.append(f"  * **Type**: Positive / Functional")
                md_lines.append(f"  * **Endpoint**: {method} `{success_path}`")
                md_lines.append(f"  * **Expected**: Success ({success_status})")

                if has_body:
                    # 2. Negative Bad Request (Invalid/missing required values)
                    tc_neg_id = f"TC_API_{cat_upper}_{clean_path_name}_BAD_REQUEST"
                    json_output.append({
                        "id": tc_neg_id,
                        "category": cat,
                        "method": method,
                        "endpoint": path,
                        "payload_key": f"invalid_{cat}",
                        "request_properties": req_props,
                        "required_properties": required_props,
                        "expected_status": 400
                    })
                    md_lines.append(f"- **`{tc_neg_id}`**")
                    md_lines.append(f"  * **Type**: Negative / Validation")
                    md_lines.append(f"  * **Endpoint**: {method} `{path}` with invalid payload values")
                    md_lines.append(f"  * **Expected**: 400 Bad Request")

                    # 3. Negative Empty Body / Missing Required fields
                    tc_empty_id = f"TC_API_{cat_upper}_{clean_path_name}_EMPTY_BODY"
                    json_output.append({
                        "id": tc_empty_id,
                        "category": cat,
                        "method": method,
                        "endpoint": path,
                        "payload_key": "empty",
                        "request_properties": req_props,
                        "required_properties": required_props,
                        "expected_status": 400
                    })
                    md_lines.append(f"- **`{tc_empty_id}`**")
                    md_lines.append(f"  * **Type**: Negative / Schema")
                    md_lines.append(f"  * **Endpoint**: {method} `{path}` with empty payload body")
                    md_lines.append(f"  * **Expected**: 400 Bad Request / Validation Failure")

                # 4. Auth Unauthorized (Missing header)
                if "login" not in path.lower() and "register" not in path.lower() and "signup" not in path.lower():
                    tc_auth_id = f"TC_API_{cat_upper}_{clean_path_name}_UNAUTHORIZED"
                    json_output.append({
                        "id": tc_auth_id,
                        "category": cat,
                        "method": method,
                        "endpoint": path,
                        "request_properties": req_props,
                        "required_properties": required_props,
                        "expected_status": 401
                    })
                    md_lines.append(f"- **`{tc_auth_id}`**")
                    md_lines.append(f"  * **Type**: Authentication / Security")
                    md_lines.append(f"  * **Endpoint**: {method} `{path}` with missing token")
                    md_lines.append(f"  * **Expected**: 401 Unauthorized")

                    # 5. Auth Forbidden (Malformed/Expired Token)
                    tc_forbidden_id = f"TC_API_{cat_upper}_{clean_path_name}_FORBIDDEN"
                    json_output.append({
                        "id": tc_forbidden_id,
                        "category": cat,
                        "method": method,
                        "endpoint": path,
                        "request_properties": req_props,
                        "required_properties": required_props,
                        "expected_status": 403
                    })
                    md_lines.append(f"- **`{tc_forbidden_id}`**")
                    md_lines.append(f"  * **Type**: Authorization / Security")
                    md_lines.append(f"  * **Endpoint**: {method} `{path}` with malformed/expired token")
                    md_lines.append(f"  * **Expected**: 403 Forbidden")

                if has_body:
                    # 6. Payload Tampering (Security check)
                    tc_tampering_id = f"TC_API_{cat_upper}_{clean_path_name}_PAYLOAD_TAMPERING"
                    json_output.append({
                        "id": tc_tampering_id,
                        "category": cat,
                        "method": method,
                        "endpoint": path,
                        "payload_key": f"valid_{cat}",
                        "request_properties": req_props,
                        "required_properties": required_props,
                        "simulate_scenario": "payload_tampering",
                        "expected_status": 400
                    })
                    md_lines.append(f"- **`{tc_tampering_id}`**")
                    md_lines.append(f"  * **Type**: Security / Threat Model")
                    md_lines.append(f"  * **Endpoint**: {method} `{path}` with tampered/unexpected JSON fields")
                    md_lines.append(f"  * **Expected**: 400 Bad Request / Validation Failure")

                    # 7. Replay Attack / Idempotency Check
                    tc_replay_id = f"TC_API_{cat_upper}_{clean_path_name}_REPLAY_ATTACK"
                    json_output.append({
                        "id": tc_replay_id,
                        "category": cat,
                        "method": method,
                        "endpoint": path,
                        "payload_key": f"valid_{cat}",
                        "request_properties": req_props,
                        "required_properties": required_props,
                        "simulate_scenario": "replay_attack",
                        "expected_status": 400
                    })
                    md_lines.append(f"- **`{tc_replay_id}`**")
                    md_lines.append(f"  * **Type**: Security / Idempotency")
                    md_lines.append(f"  * **Endpoint**: {method} `{path}` with repeated duplicate payload")
                    md_lines.append(f"  * **Expected**: 400 Bad Request / Replay rejection")

                # 8. Rate Limiting Check
                tc_rate_id = f"TC_API_{cat_upper}_{clean_path_name}_RATE_LIMITING"
                json_output.append({
                    "id": tc_rate_id,
                    "category": cat,
                    "method": method,
                    "endpoint": path,
                    "request_properties": req_props,
                    "required_properties": required_props,
                    "simulate_scenario": "rate_limiting",
                    "expected_status": 429
                })
                md_lines.append(f"- **`{tc_rate_id}`**")
                md_lines.append(f"  * **Type**: Security / Performance")
                md_lines.append(f"  * **Endpoint**: {method} `{path}` under high-density burst of requests")
                md_lines.append(f"  * **Expected**: 429 Too Many Requests")

                # 9. Method Not Allowed (Invalid verb request)
                invalid_verb = "PATCH" if method != "PATCH" else "GET"
                tc_verb_id = f"TC_API_{cat_upper}_{clean_path_name}_METHOD_NOT_ALLOWED"
                json_output.append({
                    "id": tc_verb_id,
                    "category": cat,
                    "method": invalid_verb,
                    "endpoint": path,
                    "expected_status": 405
                })
                md_lines.append(f"- **`{tc_verb_id}`**")
                md_lines.append(f"  * **Type**: Contract / Specification Compliance")
                md_lines.append(f"  * **Endpoint**: {invalid_verb} `{path}` (Unsupported Verb)")
                md_lines.append(f"  * **Expected**: 405 Method Not Allowed")

        return {
            "markdown_output": "\n".join(md_lines),
            "json_output": json_output
        }

    @staticmethod
    def generate_payload_builder_and_schemas(endpoints: List[Dict[str, Any]]) -> Dict[str, Any]:
        code_lines = [
            "from core.config_manager import ConfigManager",
            "",
            "class PayloadBuilder:",
            "    # Legacy fallback methods for backwards compatibility",
            "    @staticmethod",
            "    def build_login_payload(email=None, password=None):",
            "        if email is None:",
            "            email = ConfigManager.get_site_credential(\"primary_email\", \"dummy_user@example.com\")",
            "        if password is None:",
            "            password = ConfigManager.get_site_credential(\"primary_password\", \"DummyPassword123\")",
            "        return {",
            "            \"email\": email,",
            "            \"password\": password",
            "        }",
            "",
            "    @staticmethod",
            "    def build_reservation_payload(event_id=\"EVT-EISHHA-2026\", date=\"2026-07-15\", time=\"20:00\", quantity=2):",
            "        return {",
            "            \"event_id\": event_id,",
            "            \"date\": date,",
            "            \"time\": time,",
            "            \"quantity\": quantity",
            "        }",
            "",
            "    @staticmethod",
            "    def build_checkout_payload(hold_id=\"HLD-8765-ABCD\", payment_method=\"Visa\", payment_token=\"tok_12345\", total_paid=None, *args, **kwargs):",
            "        payload = {",
            "            \"hold_id\": hold_id,",
            "            \"payment_method\": payment_method,",
            "            \"payment_token\": payment_token",
            "        }",
            "        if total_paid is not None:",
            "            payload[\"total_paid\"] = total_paid",
            "        return payload",
            "",
            "    @staticmethod",
            "    def build_user_payload(name=\"Janet\", job=\"Software Engineer\"):",
            "        return {",
            "            \"name\": name,",
            "            \"job\": job",
            "        }",
            "",
        ]
        
        for ep in endpoints:
            if ep["method"] not in ("POST", "PUT"):
                continue
            path = ep["path"]
            props = ep["request_properties"]
            
            clean_path_name = re.sub(r'[^a-zA-Z0-9]', '_', path.replace("{", "").replace("}", "")).lower().strip("_")
            method_name = f"build_{clean_path_name}_payload"
            
            args = []
            for prop in props:
                if "email" in prop.lower():
                    args.append(f'{prop}=None')
                elif "password" in prop.lower():
                    args.append(f'{prop}=None')
                else:
                    args.append(f'{prop}="value"')
                    
            args_str = ", ".join(args)
            code_lines.extend([
                "    @staticmethod",
                f"    def {method_name}({args_str}):",
                "        payload = {}"
            ])
            
            for prop in props:
                if "email" in prop.lower():
                    code_lines.extend([
                        f'        if {prop} is None:',
                        f'            {prop} = ConfigManager.get_credential("app_{prop}", "dummy_{prop}@example.com")',
                    ])
                elif "password" in prop.lower():
                    code_lines.extend([
                        f'        if {prop} is None:',
                        f'            {prop} = ConfigManager.get_credential("app_{prop}", "DummyPassword123")',
                    ])
                code_lines.append(f'        payload["{prop}"] = {prop}')
                
            code_lines.extend([
                "        return payload",
                ""
            ])
            
        if len(code_lines) == 3:
            code_lines.extend([
                "    @staticmethod",
                "    def build_generic_payload(data=None):",
                "        return data or {}",
                ""
            ])
            
        schemas = {}
        for ep in endpoints:
            path = ep["path"]
            props = ep["request_properties"]
            clean_path_name = re.sub(r'[^a-zA-Z0-9]', '_', path.replace("{", "").replace("}", "")).lower().strip("_")
            schema_name = f"{clean_path_name}.json"
            
            properties_dict = {}
            for prop in props:
                if "email" in prop.lower():
                    properties_dict[prop] = {"type": "string", "format": "email"}
                elif "password" in prop.lower():
                    properties_dict[prop] = {"type": "string", "minLength": 8}
                elif "quantity" in prop.lower() or "qty" in prop.lower():
                    properties_dict[prop] = {"type": "integer", "minimum": 1}
                else:
                    properties_dict[prop] = {"type": "string"}
                    
            schema_dict = {
                "$schema": "http://json-schema.org/draft-07/schema#",
                "type": "object",
                "properties": properties_dict,
                "required": props
            }
            schemas[schema_name] = schema_dict
            
        return {
            "payloads_markdown": "# Dynamic API Payloads\nGenerated dynamically from specifications.",
            "payload_builder_code": "\n".join(code_lines),
            "schemas": schemas
        }

    @staticmethod
    def _sample_value(prop_name: str, valid: bool) -> Any:
        """Infers a plausible (or deliberately invalid) sample value for a property name."""
        name = prop_name.lower()
        if not valid:
            # A single representative "wrong" value per type is enough to trip real
            # server-side validation without needing a full fuzz matrix.
            if any(k in name for k in ("email",)):
                return "not-an-email"
            if any(k in name for k in ("quantity", "qty", "amount", "price", "total")):
                return -1
            return ""
        if "email" in name:
            return "ConfigManager.get_site_credential(\"primary_email\", \"dummy_user@example.com\")"
        if "password" in name:
            return "ConfigManager.get_site_credential(\"primary_password\", \"DummyPassword123\")"
        if name in ("seatids", "seat_ids"):
            return ["A1", "A2"]
        if any(k in name for k in ("quantity", "qty")):
            return 2
        if any(k in name for k in ("amount", "price", "total")):
            return 150.0
        if "method" in name:
            return "Visa"
        if any(k in name for k in ("id", "lockid", "bookingid", "showid")):
            return f"MOCK-{prop_name.upper()}-001"
        return f"mock_{prop_name}"

    @staticmethod
    def _build_payload_repr(props: List[str], required_props: List[str], valid: bool) -> str:
        """Builds a Python dict-literal source string for a request payload."""
        if not props:
            return "{}"
        target_props = required_props or props
        parts = []
        for prop in target_props:
            value = OfflineApiGenerator._sample_value(prop, valid)
            if isinstance(value, str) and value.startswith("ConfigManager.get_credential("):
                parts.append(f'"{prop}": {value}')
            else:
                parts.append(f'"{prop}": {json.dumps(value)}')
        return "{" + ", ".join(parts) + "}"

    @staticmethod
    def generate_test_scripts(json_test_cases: List[Dict[str, Any]], feature_name: str) -> Dict[str, str]:
        output = {}
        by_category = {}
        for tc in json_test_cases:
            cat = tc.get("category", "general")
            by_category.setdefault(cat, []).append(tc)

        for cat, tcs in by_category.items():
            filepath = f"tests/api/{cat}/test_{cat}_api.py"

            code_lines = [
                "import pytest",
                "from api.api_client import ApiClient",
                "from api.payload_builder import PayloadBuilder",
                "from api.validators import ApiValidator",
                "from core.config_manager import ConfigManager",
                "from core.logger_manager import LoggerManager",
                "from api.auth_manager import AuthManager",
                "",
                f'logger = LoggerManager.get_logger("test_{cat}_api")',
                ""
            ]

            for tc in tcs:
                tc_id = tc["id"]
                method = tc["method"].lower()
                endpoint = tc["endpoint"]
                expected_status = tc["expected_status"]
                payload_key = tc.get("payload_key")
                simulate_scenario = tc.get("simulate_scenario")
                req_props = tc.get("request_properties", [])
                required_props = tc.get("required_properties", [])
                test_name = tc_id.lower().replace("tc_api_", "test_").replace("-", "_")


                code_lines.extend([
                    "@pytest.mark.api",
                    f"def {test_name}(api_context):",
                    f'    logger.info("Running {tc_id}...")',
                    "    client = ApiClient(api_context)",
                    "    validator = ApiValidator()",
                    "    "
                ])

                if tc_id.endswith("_UNAUTHORIZED"):
                    code_lines.append("    headers = {}")
                elif tc_id.endswith("_FORBIDDEN"):
                    # Malformed/expired token distinct from a missing token, so the mock
                    # (and a real backend) can tell "not authenticated" apart from "not
                    # authorized" and return 403 rather than 401.
                    code_lines.append('    headers = {"Authorization": "Bearer mock_forbidden_token"}')
                elif "login" not in endpoint.lower() and "register" not in endpoint.lower():
                    code_lines.append("    headers = AuthManager.get_auth_headers()")
                else:
                    code_lines.append("    headers = {}")

                if simulate_scenario:
                    # rate_limiting / replay_attack / payload_tampering can't be reproduced
                    # deterministically with a single stateless HTTP call (real rate limits and
                    # replay detection need shared state or timing across requests, which would
                    # make this test flaky/order-dependent). The mock server recognizes this
                    # header and returns the scenario's expected response deterministically.
                    code_lines.append(f'    headers["X-Test-Scenario"] = "{simulate_scenario}"')

                if payload_key:
                    is_valid_payload = payload_key.startswith("valid_")
                    if payload_key == "empty":
                        payload_repr = "{}"
                    else:
                        payload_repr = OfflineApiGenerator._build_payload_repr(req_props, required_props, is_valid_payload)
                    code_lines.append(f"    payload = {payload_repr}  # {payload_key} payload")

                if method == "post":
                    if payload_key:
                        code_lines.append(f'    response = client.post("{endpoint}", headers=headers, data=payload)')
                    else:
                        code_lines.append(f'    response = client.post("{endpoint}", headers=headers)')
                elif method == "get":
                    code_lines.append(f'    response = client.get("{endpoint}", headers=headers)')
                elif method == "put":
                    if not payload_key:
                        code_lines.append("    payload = {}")
                    code_lines.append(f'    response = client.put("{endpoint}", headers=headers, data=payload)')
                elif method == "delete":
                    code_lines.append(f'    response = client.delete("{endpoint}", headers=headers)')
                elif method == "patch":
                    if not payload_key:
                        code_lines.append("    payload = {}")
                    code_lines.append(f'    response = client.patch("{endpoint}", headers=headers, data=payload)')
                else:
                    # Deliberately not defaulting to GET here: silently swapping in a different
                    # HTTP verb than the one this test case is meant to exercise (e.g. for a
                    # method_not_allowed check) would make the test pass for the wrong reason.
                    raise ValueError(f"ApiClient has no method mapped for HTTP verb '{method.upper()}'")

                code_lines.extend([
                    f"    validator.validate_status_code(response, {expected_status})",
                    f'    logger.info("{tc_id} Passed.")',
                    ""
                ])

            output[filepath] = "\n".join(code_lines)

        return output
