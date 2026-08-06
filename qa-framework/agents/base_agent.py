import os
import json
import time
import urllib.request
from pathlib import Path
from typing import List, Dict, Any

def load_env():
    """Loads environment variables from .env if present in workspace root."""
    for path in [Path(__file__).parent.parent / ".env", Path(__file__).parent.parent.parent / ".env"]:
        if path.exists():
            try:
                with open(path, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith("#") and "=" in line:
                            k, v = line.split("=", 1)
                            os.environ[k.strip()] = v.strip().strip('"').strip("'")
            except Exception:
                pass

# Load environment on module import
load_env()

class BaseAgent:
    """
    Base Agent class that provides core capabilities like loading constitutions
    and setting up context for specific AI agent tasks.
    """
    
    def __init__(self, name: str, constitutions: List[str] = None, context: Any = None):
        self.name = name
        self.constitution_names = constitutions or []
        self.constitutions_content = {}
        # Unified execution context (core/pipeline_context.py), optional and backward compatible —
        # agents that don't pass/use one behave exactly as before. See PipelineContext's docstring
        # for why this doesn't replace orchestrator.py's existing explicit parameter passing.
        self.context = context
        self.load_constitutions()

    def load_constitutions(self) -> None:
        """Loads the content of the specified constitution markdown files."""
        base_dir = Path(__file__).parent.parent / "constitutions"
        for name in self.constitution_names:
            # Check different possible file names
            possible_files = [
                f"{name}.md",
                f"{name}-constitution.md",
                f"{name}_generation.md",
                f"{name}_generation-constitution.md"
            ]
            loaded = False
            for filename in possible_files:
                filepath = base_dir / filename
                if filepath.exists():
                    try:
                        with open(filepath, "r", encoding="utf-8") as f:
                            self.constitutions_content[name] = f.read()
                        loaded = True
                        break
                    except Exception as e:
                        print(f"[{self.name}] Failed to load constitution {name} from {filename}: {e}")
            if not loaded:
                print(f"[{self.name}] Constitution file not found for: {name}")

    def get_system_prompt(self, task_instruction: str) -> str:
        """Generates a system prompt that incorporates the loaded constitutions."""
        prompt = f"You are the {self.name}. {task_instruction}\n\n"
        if self.constitutions_content:
            prompt += "You MUST strictly follow these rules and guidelines from the project constitutions:\n"
            for name, content in self.constitutions_content.items():
                prompt += f"\n--- {name.upper()} CONSTITUTION ---\n{content}\n"
        return prompt

    def call_gemini(self, prompt: str, system_instruction: str = None) -> str:
        """Performs a real API call to Gemini 1.5 Flash using urllib if GEMINI_API_KEY is configured."""
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            return ""
        return LlmExecutionManager.execute_request(self.name, api_key, prompt, system_instruction)

    def execute(self, input_data: Any) -> Dict[str, Any]:
        """
        Executes the agent's core task.
        To be overridden by subclasses.
        """
        raise NotImplementedError("Subclasses must implement the execute method.")


import threading
import urllib.request
import queue
import hashlib

class LlmExecutionManager:
    """Centralized LLM execution management with a serialized queue scheduler, concurrency control, and backoff retries."""
    _lock = threading.Lock()
    _request_queue = queue.Queue()
    _scheduler_thread = None
    _last_request_time = 0.0
    _min_interval = 1.0  # Rate limit: min 1 second between starts
    _request_count = 0
    _token_estimate = 0
    _cache = {}
    _cache_loaded = False
    _cache_path = Path(__file__).parent.parent / "artifacts" / "llm_cache.json"
    _audit_log_path = Path(__file__).parent.parent / "logs" / "preparation" / "llm_calls.log"

    @classmethod
    def _cache_key(cls, prompt: str, system_instruction: str = None) -> str:
        raw = f"{system_instruction or ''}\x00{prompt}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    @classmethod
    def _ensure_cache_loaded(cls) -> None:
        """Lazily loads the disk-persisted LLM response cache once per process. This is what lets
        a transient LLM failure (429/503/timeout) or an interrupted `orchestrator.py prepare` run
        resume without re-paying for/re-generating prompts that already succeeded in an earlier
        attempt — the in-memory-only `_cache` previously reset on every process start
        (changes2.md priority #7: "artifact caching...so a transient LLM failure doesn't require
        regenerating earlier successful artifacts")."""
        if cls._cache_loaded:
            return
        cls._cache_loaded = True
        if cls._cache_path.exists():
            try:
                with open(cls._cache_path, "r", encoding="utf-8") as f:
                    disk_cache = json.load(f)
                if isinstance(disk_cache, dict):
                    cls._cache.update(disk_cache)
                    print(f"[LLM Manager] Loaded {len(disk_cache)} cached response(s) from {cls._cache_path}")
            except Exception as e:
                print(f"[LLM Manager] Failed to load disk cache from {cls._cache_path}: {e}")

    @classmethod
    def _persist_cache(cls) -> None:
        try:
            cls._cache_path.parent.mkdir(parents=True, exist_ok=True)
            with open(cls._cache_path, "w", encoding="utf-8") as f:
                json.dump(cls._cache, f, indent=2)
        except Exception as e:
            print(f"[LLM Manager] Failed to persist disk cache to {cls._cache_path}: {e}")

    @classmethod
    def invalidate(cls, agent_name: str, prompt: str, system_instruction: str = None) -> bool:
        """pain-point.md Gap 1: once Stage 15's GenerationValidator *proves* (via a real static
        check, not a guess) that a generated script is broken, the cache entry that produced it
        should stop being served as if it were still trustworthy — otherwise every subsequent
        `prepare` run keeps replaying the identical known-bad response forever, since nothing
        previously connected a downstream validation failure back to the cache that produced it.
        Generic: doesn't matter which agent/stage calls this, same cache-key reconstruction
        (`_cache_key`) already used by every read/write path. Returns True if an entry was
        actually evicted (so callers can log whether this was a cache hit or a fresh miss)."""
        cls._ensure_cache_loaded()
        cache_key = cls._cache_key(prompt, system_instruction)
        if cache_key in cls._cache:
            del cls._cache[cache_key]
            cls._persist_cache()
            print(f"[LLM Manager] Invalidated cached response for '{agent_name}' (proven invalid by downstream validation).")
            return True
        return False

    @classmethod
    def _write_audit(cls, agent_name: str, status: str, details: str) -> None:
        cls._audit_log_path.parent.mkdir(parents=True, exist_ok=True)
        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        entry = {
            "timestamp": timestamp,
            "agent": agent_name,
            "status": status,
            "details": details,
            "request_count": cls._request_count,
            "token_estimate": cls._token_estimate,
        }
        with open(cls._audit_log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")

    @classmethod
    def _start_scheduler(cls) -> None:
        with cls._lock:
            if cls._scheduler_thread is not None and cls._scheduler_thread.is_alive():
                return
            cls._scheduler_thread = threading.Thread(target=cls._scheduler_worker, daemon=True)
            cls._scheduler_thread.start()

    @classmethod
    def _scheduler_worker(cls) -> None:
        while True:
            try:
                # Poll request queue
                item = cls._request_queue.get(timeout=1.0)
            except queue.Empty:
                continue

            agent_name, api_key, prompt, system_instruction, event, holder = item
            
            # Enforce minimum interval between requests
            now = time.time()
            elapsed = now - cls._last_request_time
            if elapsed < cls._min_interval:
                time.sleep(cls._min_interval - elapsed)
            cls._last_request_time = time.time()

            # Execute the request
            result = cls._perform_request(agent_name, api_key, prompt, system_instruction)
            holder["result"] = result
            event.set()
            cls._request_queue.task_done()

    @classmethod
    def execute_request(cls, agent_name: str, api_key: str, prompt: str, system_instruction: str = None) -> str:
        cls._ensure_cache_loaded()
        cache_key = cls._cache_key(prompt, system_instruction)
        if cache_key in cls._cache:
            print(f"[LLM Manager] Cache hit for agent '{agent_name}'.")
            cls._write_audit(agent_name, "cache_hit", "Returned cached response")
            return cls._cache[cache_key]

        # Ensure scheduler thread is running
        cls._start_scheduler()

        response_event = threading.Event()
        response_holder = {"result": ""}

        # Put request in the queue
        cls._request_queue.put((agent_name, api_key, prompt, system_instruction, response_event, response_holder))

        # Wait for the scheduler to complete the request
        response_event.wait()
        return response_holder["result"]

    @classmethod
    def _perform_request(cls, agent_name: str, api_key: str, prompt: str, system_instruction: str = None) -> str:
        cls._request_count += 1
        est_tokens = (len(prompt) + len(system_instruction or "")) // 4
        cls._token_estimate += est_tokens
        print(f"[LLM Manager] Request #{cls._request_count} initiated by '{agent_name}' (Est. tokens: {est_tokens}, Total tokens: {cls._token_estimate})")

        # Call Gemini 2.5 Flash
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
        
        contents = {
            "contents": [
                {
                    "parts": [
                        {"text": prompt}
                    ]
                }
            ]
        }
        if system_instruction:
            contents["systemInstruction"] = {
                "parts": [
                    {"text": system_instruction}
                ]
            }
            
        headers = {"Content-Type": "application/json"}
        req_data = json.dumps(contents).encode("utf-8")
        
        req = urllib.request.Request(url, data=req_data, headers=headers, method="POST")
        
        max_attempts = 5
        base_delay = 2.0
        for attempt in range(max_attempts):
            try:
                with urllib.request.urlopen(req, timeout=90) as response:
                    resp_data = response.read().decode("utf-8")
                    resp_json = json.loads(resp_data)
                    result = resp_json["candidates"][0]["content"]["parts"][0]["text"]
                    cache_key = cls._cache_key(prompt, system_instruction)
                    cls._cache[cache_key] = result
                    cls._persist_cache()
                    cls._write_audit(agent_name, "success", f"Attempt {attempt + 1}/{max_attempts}")
                    return result
            except Exception as e:
                delay = base_delay * (2 ** attempt)
                import random
                jitter = random.uniform(0.5, 1.5)
                sleep_time = delay * jitter
                cls._write_audit(agent_name, "retry", f"Attempt {attempt + 1}/{max_attempts}: {e}")
                print(f"[LLM Manager] Attempt {attempt+1}/{max_attempts} failed for '{agent_name}': {e}. Retrying in {sleep_time:.2f}s...")
                time.sleep(sleep_time)

        print(f"[LLM Manager] ERROR: All {max_attempts} attempts failed for '{agent_name}'.")
        cls._write_audit(agent_name, "failed", f"All {max_attempts} attempts failed")
        return ""
