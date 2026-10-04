"""Log lines are valid JSON with level, logger, message and extras (Architecture §10)."""

import io
import json
import logging

from config.logging import json_formatter


def test_stdlib_log_records_render_as_json() -> None:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(json_formatter())
    logger = logging.getLogger("orion.test")
    logger.addHandler(handler)
    try:
        logger.warning("card gateway call failed", extra={"payment_id": "p1"})
        try:
            raise ValueError("boom")
        except ValueError:
            logger.exception("handler failed")
    finally:
        logger.removeHandler(handler)
    first, second = (
        json.loads(line) for line in stream.getvalue().splitlines() if line.startswith("{")
    )
    assert first["event"] == "card gateway call failed"
    assert first["level"] == "warning" and first["logger"] == "orion.test"
    assert first["payment_id"] == "p1" and "timestamp" in first
    assert "ValueError: boom" in second["exception"]
