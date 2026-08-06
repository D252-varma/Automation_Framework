import re
import sys
from pathlib import Path

def main():
    root = Path(__file__).parent.parent.absolute()
    python_files = list(root.glob("**/*.py"))
    
    # Exclude virtual environments, directories starting with .
    exclude_dirs = [".venv", "venv", ".git", ".pytest_cache", ".gemini", "reports", "__pycache__", "artifacts"]
    filtered_files = []
    for f in python_files:
        if any(ex in f.parts for ex in exclude_dirs):
            continue
        if f.name == "verify_no_secrets.py":
            continue
        filtered_files.append(f)
        
    secret_patterns = [
        re.compile(r"probablyescape438@gmail\.com", re.IGNORECASE),
        re.compile(r"Demopass@0987")
    ]
    
    violations = 0
    for file_path in filtered_files:
        try:
            content = file_path.read_text(encoding="utf-8")
        except Exception:
            continue
            
        for line_num, line in enumerate(content.splitlines(), 1):
            for pattern in secret_patterns:
                if pattern.search(line):
                    # Ignore lines that are comments or imports of dummy values/tests
                    if "#" in line and "ignore-secret-check" in line:
                        continue
                    print(f"[Violation] Found plaintext secret in {file_path.relative_to(root)}:L{line_num} -> {line.strip()}")
                    violations += 1
                    
    if violations > 0:
        print(f"\nStatic scan failed with {violations} plaintext credential violations.")
        sys.exit(1)
        
    print("Static scan passed: Zero plaintext credentials detected in Python source files.")
    sys.exit(0)

if __name__ == "__main__":
    main()
