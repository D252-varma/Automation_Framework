import logging
import os
from pathlib import Path

class LoggerManager:
    """Centralized manager for configuring and retrieving loggers throughout the framework."""
    
    _configured_loggers = set()

    @classmethod
    def get_logger(cls, name: str) -> logging.Logger:
        """
        Retrieves a logger instance by name, pre-configured with file logging.
        Console logging is conditionally added if executing outside of Pytest to avoid console log duplication.
        """
        # Prefix names to group them under qa_framework namespace
        logger_name = f"qa_framework.{name}" if not name.startswith("qa_framework.") else name
        logger = logging.getLogger(logger_name)
        
        # If logger is already configured, return it
        if logger_name in cls._configured_loggers:
            return logger
            
        logger.setLevel(logging.DEBUG)
        
        # Ensure log directory exists
        log_dir = Path(__file__).parent.parent / "logs"
        log_dir.mkdir(exist_ok=True)
        
        # File Handler (captures all log levels)
        file_path = log_dir / "execution.log"
        file_handler = logging.FileHandler(file_path, encoding="utf-8")
        file_handler.setLevel(logging.DEBUG)
        file_formatter = logging.Formatter(
            "%(asctime)s [%(levelname)s] [%(name)s] %(message)s (%(filename)s:%(lineno)d)"
        )
        file_handler.setFormatter(file_formatter)
        logger.addHandler(file_handler)
        
        # Console Handler (only captures INFO and above)
        # Avoid console output duplication during pytest execution which captures log CLI/stdout
        # via pytest.ini's `log_cli = true` / `log_cli_level = INFO` — pytest's own logging
        # plugin attaches a handler to the root logger, so this logger just needs to propagate
        # there instead of getting its own duplicate console handler.
        #
        # pain-point.md Gap 8: `logger.propagate = False` used to be set unconditionally here,
        # which severed that exact path. Confirmed live: a `BasePage` subclass logger (first
        # created mid-test, inside a fixture/test body, well after pytest's per-phase
        # `catching_logs` context had already snapshotted which non-propagating loggers to attach
        # its handler to directly) never reached the console at all — "Navigating browser to:
        # ..." appeared in logs/execution.log but was completely absent from the terminal output
        # of the same run. Every `self.logger.info(...)` call throughout BasePage (navigate,
        # click, fill, get_text, healing/recovery narration) was silently console-invisible,
        # which is a direct cause of "the browser just sits there and I can't tell what it's
        # doing" — the narration existed the whole time, it just had nowhere to be seen live.
        if not os.environ.get("PYTEST_CURRENT_TEST"):
            console_handler = logging.StreamHandler()
            console_handler.setLevel(logging.INFO)
            console_formatter = logging.Formatter(
                "%(asctime)s [%(levelname)s] [%(name)s] %(message)s"
            )
            console_handler.setFormatter(console_formatter)
            logger.addHandler(console_handler)
            # Only disable propagation when we added our own console handler above — otherwise
            # (running under pytest) leave propagation at its default True so records reach
            # pytest's own root-logger handler and appear in `log_cli` output live.
            logger.propagate = False
        
        cls._configured_loggers.add(logger_name)
        return logger
