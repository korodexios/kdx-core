"""At strict a secret in a queued task's payload is sealed in the queue file.

Before, 'queue.submit("mail", {"password": ...})' left the password in clear text in
data/jobs/queue.sqlite3 for as long as the task row lived. Now the file holds only the
sealed form; the handler still receives the real value.
"""

from __future__ import annotations

from pathlib import Path

from kdx_core.kernel.chassis import Chassis, ChassisOptions

SECRET = "queue-secret-789"


def _chassis(root: Path, level: str) -> Chassis:
    (root / "kdx.local.yml").write_text(
        f"core:\n  security:\n    level: {level}\n", encoding="utf-8"
    )
    chassis = Chassis.create(
        ChassisOptions(
            home=root,
            environ={},
            install_signals=False,
            cli_overrides={"core.log.file_enabled": False},
        )
    )
    chassis.initialize()
    return chassis


def test_strict_seals_queued_secrets_and_the_handler_sees_them(project_root: Path) -> None:
    chassis = _chassis(project_root, "strict")
    try:
        queue = chassis.context.job_queue()
        seen: list[object] = []
        queue.handle("mail", lambda task: seen.append(task.payload))
        queue.submit("mail", {"to": "a@b.c", "smtp": {"password": SECRET}, "api_key": SECRET})
        raw = b"".join(path.read_bytes() for path in queue.path.parent.glob("queue.sqlite3*"))
        assert SECRET.encode() not in raw
        assert SECRET not in str(queue.tasks()[0].payload)
        queue.run_one()
        assert seen == [{"to": "a@b.c", "smtp": {"password": SECRET}, "api_key": SECRET}]
    finally:
        chassis.shutdown()


def test_standard_keeps_payloads_as_they_are(project_root: Path) -> None:
    chassis = _chassis(project_root, "standard")
    try:
        queue = chassis.context.job_queue()
        queue.submit("mail", {"password": SECRET})
        assert queue.tasks()[0].payload == {"password": SECRET}
    finally:
        chassis.shutdown()
