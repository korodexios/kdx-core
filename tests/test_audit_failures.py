"""An audit log that cannot be written says so in the chassis log, instead of going quiet.

A full disk used to drop every record without a word: the failure counter was never shown
anywhere, so nobody learnt that control-plane actions went unrecorded.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from kdx_core.kernel.audit import AuditLog
from kdx_core.kernel.users import Caller

OWNER = Caller("owner", "admin", "shared")


class _Collect(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


@pytest.fixture
def heard() -> _Collect:
    handler = _Collect()
    logger = logging.getLogger("kdx.audit")
    logger.addHandler(handler)
    yield handler
    logger.removeHandler(handler)


def test_a_failing_audit_log_warns_once_and_says_when_it_recovers(
    tmp_path: Path, heard: _Collect
) -> None:
    path = tmp_path / "audit.jsonl"
    path.mkdir()  # a directory where the file should be: every append fails
    log = AuditLog(path)
    for _ in range(3):
        log.record("rpc", caller=OWNER, outcome="exit 0", command="status")
    assert log.failures == 3
    errors = [item for item in heard.records if item.levelno >= logging.ERROR]
    assert len(errors) == 1, "one warning per outage, not one per lost record"
    assert "audit" in errors[0].getMessage()
    path.rmdir()
    log.record("rpc", caller=OWNER, outcome="exit 0", command="status")
    assert log.records == 1
    assert any(
        "3" in item.getMessage() and item.levelno == logging.WARNING for item in heard.records
    ), "the recovery names how many records were lost"
