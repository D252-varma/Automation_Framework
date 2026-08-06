import subprocess
import pytest
from pathlib import Path
from core.config_manager import ConfigManager
from core.logger_manager import LoggerManager

logger = LoggerManager.get_logger("test_performance")

@pytest.mark.performance
def test_performance_smoke():
    """Runs a Locust smoke test headless execution and asserts success."""
    logger.info("Starting performance verification via Locust...")
    
    script_path = Path(__file__).parent.parent.parent / "locust" / "run_perf.sh"
    host_url = "https://jsonplaceholder.typicode.com"
    
    cmd = ["bash", str(script_path), "smoke", host_url]
    logger.info(f"Executing command: {' '.join(cmd)}")
    
    try:
        # Run the shell script, wait up to 90 seconds (smoke test is 1m)
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=90)
        
        logger.info(f"Locust output:\n{result.stdout}")
        if result.stderr:
            logger.warning(f"Locust stderr:\n{result.stderr}")
            
        assert result.returncode == 0, f"Locust performance test failed with return code {result.returncode}"
        
        # Check if report html is generated
        report_file = Path(__file__).parent.parent.parent / "reports" / "performance_smoke_report.html"
        assert report_file.exists(), f"Expected performance report file was not generated: {report_file}"
        logger.info("Locust smoke test completed and report verified successfully.")
    except subprocess.TimeoutExpired:
        logger.error("Locust smoke test execution timed out after 90 seconds.")
        raise
