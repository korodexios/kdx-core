"""A background job whose command ends with a declared result code is done, not failed."""

from __future__ import annotations

from typing import Any

from kdx_core.kernel.cli_contract import CliCommand
from kdx_core.kernel.jobs import Job, JobRegistry

from .test_ipc import ipc_chassis
from .test_jobs import wait_for

HELD, NOTHING = 31, 10


def review(code: int) -> CliCommand:
    child = CliCommand(
        name="approve",
        help="Approve.",
        module_name="desk",
        handler=lambda _r: code,
        outcome_codes={HELD: "WAITS"},
    )
    return CliCommand(
        name="review",
        help="Review.",
        module_name="desk",
        subcommands=(child,),
        outcome_codes={NOTHING: "NO_WORK"},
    )


def ended(command: CliCommand, words: list[str], code: int) -> Job:
    def prepare(job: Job) -> Any:
        job.resolved(command, words)
        return lambda: {"exit_code": code}

    registry = JobRegistry()
    job = registry.submit("review", prepare)
    wait_for(lambda: job.finished_at is not None and job.state != "running")
    return job


def test_a_declared_result_code_ends_the_job_as_done_and_names_it() -> None:
    job = ended(review(HELD), ["review", "approve"], HELD)
    assert job.command == "review approve"
    assert job.state == "done"
    assert job.as_dict()["exit_code"] == HELD
    assert job.as_dict()["outcome"] == "WAITS"


def test_a_code_of_the_group_counts_for_its_subcommands() -> None:
    job = ended(review(NOTHING), ["review", "approve"], NOTHING)
    assert (job.state, job.as_dict()["outcome"]) == ("done", "NO_WORK")


def test_any_other_code_is_a_failure_and_success_has_no_name() -> None:
    failed = ended(review(1), ["review", "approve"], 1)
    assert (failed.state, failed.as_dict()["outcome"]) == ("failed", None)
    fine = ended(review(0), ["review", "approve"], 0)
    assert (fine.state, fine.as_dict()["outcome"]) == ("done", None)


def test_the_daemon_reports_a_result_code_as_done(project_root) -> None:
    chassis = ipc_chassis(project_root)
    chassis.initialize()
    seen: list[Any] = []
    chassis.bus.subscribe("core.job.finished", lambda event: seen.append(event.payload))
    commands = chassis.registry.commands()
    chassis.registry.commands = lambda: (*commands, review(HELD))  # type: ignore[method-assign]
    try:
        started = chassis.submit_job("review approve")
        wait_for(lambda: bool(seen) and chassis.jobs.running() == 0)
        report = chassis.job_report(started["id"])
        assert (report["state"], report["outcome"]) == ("done", "WAITS")
        assert (seen[0]["ok"], seen[0]["exit_code"]) == (True, HELD)
    finally:
        chassis.shutdown()
