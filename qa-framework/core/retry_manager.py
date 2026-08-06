import time
from typing import Callable, Any
from core.logger_manager import LoggerManager

logger = LoggerManager.get_logger("retry_manager")

class RetryManager:
    """Provides utility methods for programmatic retry loops with backoff."""

    @staticmethod
    def retry_until_true(
        action: Callable[[], bool],
        timeout_ms: int = 10000,
        interval_ms: int = 500,
        error_message: str = "Action failed to return true within timeout"
    ) -> None:
        """Repeats the action until it returns True, or raises a TimeoutError."""
        start_time = time.time()
        timeout_s = timeout_ms / 1000.0
        interval_s = interval_ms / 1000.0
        
        while time.time() - start_time < timeout_s:
            try:
                if action():
                    return
            except Exception as e:
                logger.debug(f"Action iteration raised exception: {e}")
            time.sleep(interval_s)
            
        raise TimeoutError(f"{error_message} (Timeout: {timeout_ms}ms)")

    @staticmethod
    def retry_on_exception(
        action: Callable[[], Any],
        retries: int = 3,
        delay_s: float = 1.0,
        exceptions_to_catch: tuple = (Exception,)
    ) -> Any:
        """Executes action, retrying on specified exceptions up to a limit."""
        last_exception = None
        for attempt in range(1, retries + 1):
            try:
                return action()
            except exceptions_to_catch as e:
                last_exception = e
                logger.warning(f"Attempt {attempt}/{retries} failed with exception: {e}. Retrying in {delay_s}s...")
                if attempt < retries:
                    time.sleep(delay_s)
        raise last_exception
