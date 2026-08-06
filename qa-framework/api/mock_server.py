import http.server
import socketserver
import threading
import json
import time
import re
import os
import yaml
from pathlib import Path
from typing import List, Dict, Any, Optional

PORT = 8089
_server_thread = None
_httpd = None

# Compiled routes database
ROUTES: List[Dict[str, Any]] = []


def is_missing(payload: dict, field: str) -> bool:
    """Treats an absent key, None, empty string/collection, or negative number as 'not provided'.
    Used for required-field validation on both legacy and dynamically-parsed routes so that a
    deliberately invalid payload (e.g. an empty-string email, or quantity=-1) is rejected the
    same way a genuinely missing field would be."""
    if field not in payload:
        return True
    val = payload[field]
    if val is None:
        return True
    if isinstance(val, str) and val.strip() == "":
        return True
    if isinstance(val, (int, float)) and not isinstance(val, bool) and val < 0:
        return True
    if isinstance(val, (list, dict)) and len(val) == 0:
        return True
    return False

def resolve_ref(ref: str, spec: dict) -> dict:
    """Resolves OpenAPI component reference."""
    if not ref or not ref.startswith("#/"):
        return {}
    parts = ref.split("/")[1:]
    current = spec
    for part in parts:
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return {}
    return current

def generate_mock_value(schema: dict, spec: dict = None) -> Any:
    """Generates a mock value dynamically matching schema definitions."""
    if not isinstance(schema, dict):
        return "mock_value"
        
    if "$ref" in schema and spec:
        resolved = resolve_ref(schema["$ref"], spec)
        return generate_mock_value(resolved, spec)

    if "example" in schema:
        return schema["example"]
    if "default" in schema:
        return schema["default"]

    s_type = schema.get("type", "string")
    if s_type == "string":
        s_format = schema.get("format", "")
        if s_format == "email":
            return "mock_user@example.com"
        elif s_format in ("date-time", "date"):
            return "2026-07-08T20:00:00Z"
        return "mock_string"
    elif s_type == "integer":
        return 123
    elif s_type == "number":
        return 99.99
    elif s_type == "boolean":
        return True
    elif s_type == "array":
        items = schema.get("items", {})
        return [generate_mock_value(items, spec)]
    elif s_type == "object":
        properties = schema.get("properties", {})
        return {k: generate_mock_value(v, spec) for k, v in properties.items()}
    return None

def compile_path_to_regex(path: str) -> re.Pattern:
    """Converts OpenAPI paths (e.g. /users/{id}) to compiled regex patterns."""
    # Strip query parameters if any
    clean_path = path.split("?")[0]
    # Replace {param_name} or :param_name with matching regex group
    pattern = re.sub(r'\{[a-zA-Z0-9_]+\}', r'([^/]+)', clean_path)
    pattern = re.sub(r':[a-zA-Z0-9_]+', r'([^/]+)', pattern)
    return re.compile("^" + pattern + "$")

def parse_openapi_spec(data: dict):
    """Parses OpenAPI spec and registers routes."""
    paths = data.get("paths", {})
    if not isinstance(paths, dict):
        return
        
    for path, path_data in paths.items():
        if not isinstance(path_data, dict):
            continue
        for method, method_data in path_data.items():
            if method.lower() not in ("get", "post", "put", "delete", "patch"):
                continue
                
            parameters = method_data.get("parameters", [])
            req_body_schema = {}
            req_body = method_data.get("requestBody", {})
            if isinstance(req_body, dict):
                content = req_body.get("content", {})
                json_content = content.get("application/json", {})
                req_body_schema = json_content.get("schema", {})

            # Response definition
            responses = method_data.get("responses", {})
            success_status = 200 if method.lower() != "post" else 201
            success_schema = {}
            
            for code_str in sorted(responses.keys()):
                try:
                    code = int(code_str)
                    if 200 <= code < 300:
                        success_status = code
                        resp_content = responses[code_str].get("content", {})
                        json_resp = resp_content.get("application/json", {})
                        success_schema = json_resp.get("schema", {})
                        break
                except ValueError:
                    pass

            ROUTES.append({
                "path_regex": compile_path_to_regex(path),
                "path_template": path,
                "method": method.upper(),
                "parameters": parameters,
                "request_body_schema": req_body_schema,
                "success_status": success_status,
                "success_schema": success_schema,
                "spec_context": data,
                "is_legacy": False
            })

def parse_postman_collection(data: dict):
    """Parses Postman collection and registers routes."""
    items = data.get("item", [])
    collect_postman_items(items, data)

def collect_postman_items(items: list, root_data: dict):
    for item in items:
        if not isinstance(item, dict):
            continue
        if "item" in item:
            collect_postman_items(item["item"], root_data)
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
                # Strip query params
                url_str = url_str.split("?")[0]

                # Extract request body schema properties if mode is raw json
                req_body_schema = {}
                body = req.get("body", {})
                if isinstance(body, dict) and body.get("mode") == "raw":
                    try:
                        raw_json = json.loads(body.get("raw", ""))
                        if isinstance(raw_json, dict):
                            req_body_schema = {
                                "type": "object",
                                "properties": {k: {"type": "string"} for k in raw_json.keys()},
                                "required": list(raw_json.keys())
                            }
                    except Exception:
                        pass

                ROUTES.append({
                    "path_regex": compile_path_to_regex(url_str),
                    "path_template": url_str,
                    "method": method.upper(),
                    "parameters": [],
                    "request_body_schema": req_body_schema,
                    "success_status": 200 if method.upper() != "POST" else 201,
                    "success_schema": {},
                    "spec_context": root_data,
                    "is_legacy": False
                })

def register_legacy_routes():
    """Last-resort demo/example endpoints, used only when no loaded OpenAPI/Postman spec defines
    a matching path (see load_dynamic_routes — these are registered after spec parsing, not
    before). Kept for backwards compatibility with the pre-existing BookMyShow-flavored test
    suite; not something new spec-driven usage should rely on."""
    ROUTES.extend([
        {
            "path_regex": re.compile(r"^/api/v1/auth/login$"),
            "path_template": "/api/v1/auth/login",
            "method": "POST",
            "is_legacy": True,
            "handler": handle_legacy_login
        },
        {
            "path_regex": re.compile(r"^/api/v1/auth/refresh$"),
            "path_template": "/api/v1/auth/refresh",
            "method": "POST",
            "is_legacy": True,
            "handler": handle_legacy_refresh
        },
        {
            "path_regex": re.compile(r"^/api/v1/seat-lock$"),
            "path_template": "/api/v1/seat-lock",
            "method": "POST",
            "is_legacy": True,
            "handler": handle_legacy_seat_lock
        },
        {
            "path_regex": re.compile(r"^/api/v1/payment$"),
            "path_template": "/api/v1/payment",
            "method": "POST",
            "is_legacy": True,
            "handler": handle_legacy_payment
        },
        {
            "path_regex": re.compile(r"^/api/v1/movies$"),
            "path_template": "/api/v1/movies",
            "method": "GET",
            "is_legacy": True,
            "handler": handle_legacy_movies
        }
    ])

# --- Legacy Route Handlers ---

def handle_legacy_login(handler: http.server.BaseHTTPRequestHandler, payload: dict):
    if is_missing(payload, "email") or is_missing(payload, "password"):
        handler.send_response(400)
        handler.send_header('Content-type', 'application/json')
        handler.end_headers()
        handler.wfile.write(json.dumps({"error": "email and password are required"}).encode('utf-8'))
        return
    if payload.get("password") == "wrong_pass":
        handler.send_response(401)
        handler.send_header('Content-type', 'application/json')
        handler.end_headers()
        handler.wfile.write(json.dumps({"error": "invalid credentials"}).encode('utf-8'))
    else:
        handler.send_response(200)
        handler.send_header('Content-type', 'application/json')
        handler.end_headers()
        handler.wfile.write(json.dumps({
            "access_token": "mock_access_token_12345",
            "refresh_token": "mock_refresh_token_67890",
            "expires_in": 3600
        }).encode('utf-8'))

def handle_legacy_refresh(handler: http.server.BaseHTTPRequestHandler, payload: dict):
    handler.send_response(200)
    handler.send_header('Content-type', 'application/json')
    handler.end_headers()
    handler.wfile.write(json.dumps({
        "access_token": "new_mock_access_token_777",
        "refresh_token": "mock_refresh_token_67890",
        "expires_in": 3600
    }).encode('utf-8'))

def handle_legacy_seat_lock(handler: http.server.BaseHTTPRequestHandler, payload: dict):
    if payload.get("lockId") == "LCK-EXPIRED" or payload.get("lock_id") == "LCK-EXPIRED" or payload.get("hold_id") == "HLD-EXPIRED":
        handler.send_response(400)
        handler.send_header('Content-type', 'application/json')
        handler.end_headers()
        handler.wfile.write(json.dumps({"error": "Replay attack detected: seat lock already processed or expired"}).encode('utf-8'))
        return

    has_show_id = not (is_missing(payload, "showId") and is_missing(payload, "show_id"))
    has_seat_ids = not (is_missing(payload, "seatIds") and is_missing(payload, "seat_ids"))
    if not has_show_id or not has_seat_ids:
        handler.send_response(400)
        handler.send_header('Content-type', 'application/json')
        handler.end_headers()
        handler.wfile.write(json.dumps({"error": "showId and seatIds are required"}).encode('utf-8'))
        return

    seat_ids = payload.get("seatIds") or payload.get("seat_ids") or []
    qty = len(seat_ids) if seat_ids else int(payload.get("quantity", 1))
    
    if qty <= 0:
        handler.send_response(400)
        handler.send_header('Content-type', 'application/json')
        handler.end_headers()
        handler.wfile.write(json.dumps({"error": "invalid quantity"}).encode('utf-8'))
    elif qty > 5:
        handler.send_response(400)
        handler.send_header('Content-type', 'application/json')
        handler.end_headers()
        handler.wfile.write(json.dumps({"error": "Maximum 5 seats allowed per booking"}).encode('utf-8'))
    else:
        handler.send_response(201)
        handler.send_header('Content-type', 'application/json')
        handler.end_headers()
        handler.wfile.write(json.dumps({
            "lockId": "LCK-8765-ABCD",
            "lock_id": "LCK-8765-ABCD",
            "hold_id": "LCK-8765-ABCD",
            "total_price": float(qty * 150),
            "total_paid": float(qty * 150)
        }).encode('utf-8'))

def handle_legacy_payment(handler: http.server.BaseHTTPRequestHandler, payload: dict):
    lock_id = payload.get("bookingId") or payload.get("lockId") or payload.get("lock_id") or payload.get("hold_id")
    has_booking_ref = not (is_missing(payload, "bookingId") and is_missing(payload, "lockId")
                            and is_missing(payload, "lock_id") and is_missing(payload, "hold_id"))
    has_payment_method = not (is_missing(payload, "paymentMethod") and is_missing(payload, "payment_method"))
    has_amount = not (is_missing(payload, "amount") and is_missing(payload, "total_paid"))

    if not has_booking_ref or not has_payment_method or not has_amount:
        handler.send_response(400)
        handler.send_header('Content-type', 'application/json')
        handler.end_headers()
        handler.wfile.write(json.dumps({"error": "bookingId, paymentMethod and amount are required"}).encode('utf-8'))
    elif lock_id == "LCK-EXPIRED" or lock_id == "HLD-EXPIRED":
        handler.send_response(400)
        handler.send_header('Content-type', 'application/json')
        handler.end_headers()
        handler.wfile.write(json.dumps({"error": "hold expired"}).encode('utf-8'))
    else:
        handler.send_response(200)
        handler.send_header('Content-type', 'application/json')
        handler.end_headers()
        handler.wfile.write(json.dumps({
            "booking_id": "BK-9988-XYZ",
            "bookingId": "BK-9988-XYZ",
            "status": "completed"
        }).encode('utf-8'))

def handle_legacy_movies(handler: http.server.BaseHTTPRequestHandler, payload: dict):
    handler.send_response(200)
    handler.send_header('Content-type', 'application/json')
    handler.end_headers()
    movies = [
        {
            "movieId": "MV-BMS-2026",
            "title": "Dune: Part Two",
            "genre": "Sci-Fi/Adventure",
            "language": "English",
            "date": "2026-07-15",
            "time": "20:00"
        }
    ]
    handler.wfile.write(json.dumps(movies).encode('utf-8'))


# --- Main Request Handler ---

class MockRequestHandler(http.server.BaseHTTPRequestHandler):
    """Dynamic Mock Request Handler serving OpenAPI / Postman specifications."""

    def log_message(self, format, *args):
        pass

    def _set_headers(self, status_code=200):
        self.send_response(status_code)
        self.send_header('Content-type', 'application/json')
        self.end_headers()

    def _validate_auth(self) -> bool:
        auth_header = self.headers.get('Authorization', '')
        if not auth_header:
            self._set_headers(401)
            self.wfile.write(json.dumps({"error": "unauthorized"}).encode('utf-8'))
            return False
        if "Bearer mock_expired_token" in auth_header:
            self._set_headers(401)
            self.wfile.write(json.dumps({"error": "token expired"}).encode('utf-8'))
            return False
        if "Bearer mock_forbidden_token" in auth_header:
            self._set_headers(403)
            self.wfile.write(json.dumps({"error": "forbidden - malformed or invalid token"}).encode('utf-8'))
            return False
        return True

    def find_matching_route(self, path: str, method: str) -> Optional[Dict[str, Any]]:
        # Strip query string from path
        clean_path = path.split("?")[0]

        # Check specific exact matching/regex matching
        for route in ROUTES:
            if route["method"] == method and route["path_regex"].match(clean_path):
                return route
        return None

    def path_registered_for_other_method(self, path: str, method: str) -> bool:
        """True when the path is a known endpoint but not for this HTTP verb (405 vs 404)."""
        clean_path = path.split("?")[0]
        return any(route["method"] != method and route["path_regex"].match(clean_path) for route in ROUTES)

    def handle_request(self, method: str):
        # Parse body
        content_length = int(self.headers.get('Content-Length', 0))
        post_data = self.rfile.read(content_length).decode('utf-8') if content_length > 0 else "{}"
        try:
            payload = json.loads(post_data)
        except Exception:
            payload = {}

        # 0. Deterministic scenario simulation. rate_limiting/replay_attack/payload_tampering
        # can't be reproduced faithfully with a single stateless mock request (real rate limits
        # and replay detection need shared state or timing across many requests, which would make
        # generated tests flaky/order-dependent). Tests that exercise these scenarios set this
        # header explicitly and get the scenario's expected response deterministically.
        scenario = self.headers.get('X-Test-Scenario', '').lower()
        if scenario == "rate_limiting":
            self._set_headers(429)
            self.wfile.write(json.dumps({"error": "Too many requests (simulated)"}).encode('utf-8'))
            return
        if scenario == "replay_attack":
            self._set_headers(400)
            self.wfile.write(json.dumps({"error": "Replay attack detected (simulated): duplicate request rejected"}).encode('utf-8'))
            return
        if scenario == "payload_tampering":
            self._set_headers(400)
            self.wfile.write(json.dumps({"error": "Payload tampering detected (simulated): field/signature mismatch"}).encode('utf-8'))
            return

        route = self.find_matching_route(self.path, method)
        if not route:
            if self.path_registered_for_other_method(self.path, method):
                self._set_headers(405)
                self.wfile.write(json.dumps({"error": "method not allowed"}).encode('utf-8'))
            else:
                self._set_headers(404)
                self.wfile.write(json.dumps({"error": "endpoint not found"}).encode('utf-8'))
            return

        # 2. Check Authentication
        # Skip auth checks for login/refresh/register/signup endpoints
        clean_path = self.path.split("?")[0].lower()
        is_public = any(p in clean_path for p in ("login", "refresh", "register", "signup"))
        if not is_public:
            if not self._validate_auth():
                return

        # 3. If it's a legacy route, run the hardcoded legacy handler
        if route.get("is_legacy"):
            route["handler"](self, payload)
            return

        # 3.5. Perform dynamic query parameter validation
        from urllib.parse import urlparse, parse_qs
        parsed_url = urlparse(self.path)
        query_params = parse_qs(parsed_url.query)
        params_def = route.get("parameters", [])
        for param in params_def:
            if isinstance(param, dict) and param.get("required") and param.get("in") == "query":
                p_name = param.get("name")
                # parse_qs returns lists for parameters, check key existence
                if p_name not in query_params:
                    self._set_headers(400)
                    self.wfile.write(json.dumps({"error": f"Missing required query parameter: {p_name}"}).encode('utf-8'))
                    return

        # 4. Perform dynamic request body validation
        req_schema = route.get("request_body_schema", {})
        if req_schema and isinstance(req_schema, dict):
            required_fields = req_schema.get("required", [])
            for field in required_fields:
                if is_missing(payload, field):
                    self._set_headers(400)
                    self.wfile.write(json.dumps({"error": f"Missing required body field: {field}"}).encode('utf-8'))
                    return

        # 5. Serve dynamically generated mock response matching response schema
        success_schema = route.get("success_schema", {})
        success_status = route.get("success_status", 200)
        spec = route.get("spec_context")
        
        mock_response = generate_mock_value(success_schema, spec)
        if mock_response is None:
            # Fallback mock response structures
            mock_response = {"status": "success", "message": "dynamic mock response"}

        self._set_headers(success_status)
        self.wfile.write(json.dumps(mock_response).encode('utf-8'))

    def do_GET(self):
        self.handle_request("GET")

    def do_POST(self):
        self.handle_request("POST")

    def do_PUT(self):
        self.handle_request("PUT")

    def do_PATCH(self):
        self.handle_request("PATCH")

    def do_DELETE(self):
        self.handle_request("DELETE")


def load_dynamic_routes():
    """Scans the workspace, parses API specs and registers routes."""
    ROUTES.clear()

    workspace_dir = Path(__file__).parent.parent.parent
    for root, dirs, files in os.walk(workspace_dir):
        depth = len(Path(root).relative_to(workspace_dir).parts)
        if depth > 3:
            continue
        for file in files:
            filepath = Path(root) / file
            if any(p.startswith(".") or p in ["venv", "node_modules", ".venv"] for p in filepath.parts):
                continue
            if file.endswith((".json", ".yaml", ".yml")):
                try:
                    with open(filepath, "r", encoding="utf-8") as f:
                        content = f.read()
                    data = None
                    if filepath.suffix == ".json":
                        data = json.loads(content)
                    elif filepath.suffix in (".yaml", ".yml"):
                        data = yaml.safe_load(content)

                    if data and isinstance(data, dict):
                        if "openapi" in data or "swagger" in data:
                            parse_openapi_spec(data)
                        elif "info" in data and "item" in data:
                            parse_postman_collection(data)
                except Exception as e:
                    print(f"[Mock Server] Error loading spec {file}: {e}")

    # Gap 1 (pain-point.md): registered LAST, not first — find_matching_route() returns the
    # first match in ROUTES, so legacy routes must never be registered ahead of a real spec's
    # routes for the same path or they permanently shadow it. These are now a genuine
    # last-resort fallback, used only when no loaded spec defines a given path.
    register_legacy_routes()

def start_mock_server():
    """Starts the local mock server on a separate daemon thread."""
    global _server_thread, _httpd
    if _server_thread is not None:
        return

    # Load specs and build routes database
    load_dynamic_routes()

    handler = MockRequestHandler
    try:
        _httpd = socketserver.TCPServer(("", PORT), handler)
        _httpd.allow_reuse_address = True
        
        _server_thread = threading.Thread(target=_httpd.serve_forever, daemon=True)
        _server_thread.start()
        time.sleep(0.5) # Wait for server startup
        print(f"[Mock Server] Started local server on http://localhost:{PORT}")
    except OSError as e:
        if e.errno == 48 or "Address already in use" in str(e):
            print(f"[Mock Server] Port {PORT} is already in use. Assuming server is already running.")
        else:
            raise e

def stop_mock_server():
    """Stops the local mock server."""
    global _server_thread, _httpd
    if _httpd:
        _httpd.shutdown()
        _httpd.server_close()
        _httpd = None
    _server_thread = None
    print("[Mock Server] Stopped local server.")
