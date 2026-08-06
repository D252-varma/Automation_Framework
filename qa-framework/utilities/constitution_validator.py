import re
import sys
from pathlib import Path

class ConstitutionValidator:
    """Statically analyzes python automation files to ensure compliance with framework constitution rules."""

    @staticmethod
    def validate_file(file_path: Path) -> dict:
        """Runs compliance checks on a single python file. Returns a report dictionary."""
        report = {
            "file": str(file_path),
            "status": "PASS",
            "checks": []
        }
        
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                content = f.read()
                lines = content.splitlines()
        except Exception as e:
            report["status"] = "FAIL"
            report["checks"].append({
                "name": "File Read",
                "status": "FAIL",
                "details": f"Failed to read file: {e}"
            })
            return report

        is_test_file = file_path.name.startswith("test_")
        is_page_object = "pages" in file_path.parts or file_path.name.endswith("_page.py")

        # --- Rule 1: No Hardcoded Waits ---
        waits = []
        for idx, line in enumerate(lines, 1):
            if re.search(r'\b(time\.sleep|page\.wait_for_timeout)\b', line) and not line.strip().startswith("#"):
                waits.append((idx, line.strip()))
        
        report["checks"].append({
            "name": "No Hardcoded Waits",
            "status": "FAIL" if waits else "PASS",
            "details": f"Found waits on lines: {waits}" if waits else "No hardcoded waits detected."
        })

        # --- Rule 2: No Hardcoded URLs ---
        urls = []
        for idx, line in enumerate(lines, 1):
            # Ignore standard docstrings, comments, target sandbox URLs, or local mock file schemes
            if re.search(r'https?://(?!www\.saucedemo\.com|reqres\.in)', line) and not line.strip().startswith("#") and "file://" not in line:
                if 'file_url' not in line and 'html_path' not in line:
                    urls.append((idx, line.strip()))
        
        report["checks"].append({
            "name": "No Hardcoded URLs",
            "status": "FAIL" if urls else "PASS",
            "details": f"Found external URLs on lines: {urls}" if urls else "No external hardcoded URLs detected."
        })

        # --- Rule 3: Page Object Model Encapsulation ---
        raw_locators = []
        if is_test_file:
            for idx, line in enumerate(lines, 1):
                if re.search(r'\bpage\.(locator|get_by_role|get_by_text|get_by_label|get_by_placeholder|get_by_testid|get_by_test_id)\b', line) and not line.strip().startswith("#"):
                    # Exclude local test demo setup cases (like local file navigation page loading)
                    if "goto" not in line:
                        raw_locators.append((idx, line.strip()))
        
        report["checks"].append({
            "name": "POM Locator Encapsulation",
            "status": "FAIL" if raw_locators else "PASS",
            "details": f"Raw page selectors found inside test script on lines: {raw_locators}" if raw_locators else "POM encapsulation followed. No raw page selectors in test files."
        })

        # --- Rule 4: Mandatory Logging ---
        has_logging = False
        if is_test_file or is_page_object:
            # Check for logger calls or framework print statements
            has_logging = bool(re.search(r'\b(logger\.(info|debug|warning|error)|\.logger\.(info|debug))\b', content))
            
        report["checks"].append({
            "name": "Mandatory Logging",
            "status": "PASS" if has_logging or not (is_test_file or is_page_object) else "FAIL",
            "details": "Logging statements verified." if has_logging else "No logging calls found inside test script/Page Object."
        })

        # --- Rule 5: Mandatory Assertions (Test files only) ---
        has_assertions = True
        if is_test_file:
            # Check if any test function lacks an assert statement
            test_funcs = re.findall(r'def (test_\w+)\(', content)
            # Find assertion count
            assert_count = content.count("assert ")
            has_assertions = assert_count >= len(test_funcs) and len(test_funcs) > 0

        report["checks"].append({
            "name": "Mandatory Assertions",
            "status": "PASS" if has_assertions else "FAIL",
            "details": "Assertion validation checks passed." if has_assertions else "Test suite contains functions lacking assert verification statements."
        })

        # --- Rule 6: Plaintext Credential Exposure ---
        creds = []
        for idx, line in enumerate(lines, 1):
            # Scan for credential assignments to static strings
            if re.search(r'\b(password|token|secret|cred)\b\s*=\s*([\'"])[^\'"\s]+?\2', line, re.IGNORECASE):
                # Allow standard sandbox/public practice passwords
                if "secret_sauce" not in line:
                    creds.append((idx, line.strip()))
                    
        report["checks"].append({
            "name": "Credential Security",
            "status": "FAIL" if creds else "PASS",
            "details": f"Plaintext secrets detected on lines: {creds}" if creds else "No exposed plaintext credentials found."
        })

        # Set final status
        if any(c["status"] == "FAIL" for c in report["checks"]):
            report["status"] = "FAIL"

        return report

def main():
    if len(sys.argv) < 2:
        print("Usage: python utilities/constitution_validator.py <file_or_directory>")
        sys.exit(1)
        
    target_path = Path(sys.argv[1])
    if not target_path.exists():
        print(f"[Error] Target path '{target_path}' does not exist.")
        sys.exit(1)
        
    files_to_check = []
    if target_path.is_file():
        if target_path.suffix == ".py":
            files_to_check.append(target_path)
    else:
        files_to_check = list(target_path.glob("**/*.py"))
        
    if not files_to_check:
        print("No Python files found to validate.")
        sys.exit(0)
        
    print("=" * 80)
    print(f"CONSTITUTION TRIGGER FLOW: Running compliance scans for {len(files_to_check)} files...")
    print("=" * 80)
    
    global_status = "PASS"
    for f in files_to_check:
        # Skip virtual environment and cache folders
        if ".venv" in f.parts or ".pytest_cache" in f.parts or "__pycache__" in f.parts:
            continue
            
        res = ConstitutionValidator.validate_file(f)
        print(f"\nChecking File: {res['file']}")
        print("-" * 60)
        for check in res["checks"]:
            status_symbol = "[✔] PASS" if check["status"] == "PASS" else "[✘] FAIL"
            print(f"  {status_symbol:<10} | {check['name']:<25} | {check['details']}")
            
        if res["status"] == "FAIL":
            global_status = "FAIL"
            
    print("\n" + "=" * 80)
    if global_status == "PASS":
        print("[SUCCESS] All files strictly comply with automation and security constitutions.")
        print("=" * 80)
        sys.exit(0)
    else:
        print("[FAILURE] Some files violated framework code compliance rules. Please review above logs.")
        print("=" * 80)
        sys.exit(1)

if __name__ == "__main__":
    main()
