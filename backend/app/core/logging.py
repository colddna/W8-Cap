"""Structured JSON logging: one line per entry with ts, level, event and details.

Usage anywhere in the app:
    from app.core.logging import log
    log.info("event_name", {"key": "value"})

Never pass secrets, request bodies, headers or connection strings in details.
"""
import json
import logging
import sys
from datetime import datetime, timezone

_LEVELS = {"debug": logging.DEBUG, "info": logging.INFO, "warn": logging.WARNING, "error": logging.ERROR}
_NAMES = {logging.DEBUG: "debug", logging.INFO: "info", logging.WARNING: "warn", logging.ERROR: "error"}

_logger = logging.getLogger("app")


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return json.dumps(
            {
                "ts": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
                "level": _NAMES.get(record.levelno, record.levelname.lower()),
                "event": record.getMessage(),
                "details": getattr(record, "details", {}),
            },
            default=str,
        )


def setup_logging(level: str) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(_JsonFormatter())
    _logger.handlers = [handler]
    _logger.setLevel(_LEVELS[level])
    _logger.propagate = False
    # The request middleware logs every request as JSON; silence uvicorn's plain-text duplicate.
    logging.getLogger("uvicorn.access").disabled = True


class _Log:
    def debug(self, event: str, details: dict | None = None) -> None:
        _logger.debug(event, extra={"details": details or {}})

    def info(self, event: str, details: dict | None = None) -> None:
        _logger.info(event, extra={"details": details or {}})

    def warn(self, event: str, details: dict | None = None) -> None:
        _logger.warning(event, extra={"details": details or {}})

    def error(self, event: str, details: dict | None = None) -> None:
        _logger.error(event, extra={"details": details or {}})


log = _Log()
