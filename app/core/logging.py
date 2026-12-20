import logging

import structlog

from app.core import redaction


def configure_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    redaction.install()
    structlog.configure(
        processors=[
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.JSONRenderer(),
            lambda _logger, _method, line: redaction.redact(line),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
    )
