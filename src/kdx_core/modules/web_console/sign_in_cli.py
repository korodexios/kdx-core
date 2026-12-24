"""The terminal side of signing in: the commands that hand out a link, a code or a name."""

from __future__ import annotations

from ...cli.render import tr, write_line
from ...constants import TAG_ERROR, ExitCode
from ...kernel.cli_contract import CliCommand, CliRequest
from ...kernel.ipc import DISCOVERY_NAME, IpcDiscovery
from ...kernel.users import USERS_FILE_NAME
from .caller_rules import refuse_over_rpc
from .domain_cli import domain_command
from .first_account import SETUP_CODE_PATH, spaced
from .login_cli import link_command
from .no_daemon import tell_no_daemon
from .pair_cli import pair_command


def _setup_code_command(request: CliRequest) -> int:
    refuse_over_rpc(request)
    discovery = IpcDiscovery.load(request.context.paths.state_dir / DISCOVERY_NAME)
    if discovery is None or not discovery.is_process_alive():
        tell_no_daemon(request.context.paths.root, "ui setup-code")
        return int(ExitCode.ERROR)
    try:
        status, body = discovery.request(SETUP_CODE_PATH)
    except OSError as exc:
        write_line(f"{TAG_ERROR} {exc}")
        return int(ExitCode.ERROR)
    if status != 200 or not isinstance(body, dict):
        reason = body.get("error") if isinstance(body, dict) else ""
        write_line(f"{TAG_ERROR} {reason or tr('HTTP {status}', status=status)}")
        return int(ExitCode.ERROR)
    if body.get("damaged"):
        users = request.context.paths.durable_dir / USERS_FILE_NAME
        line = tr(
            "{file} holds records that cannot be read; no first account is made until it is fixed",
            file=users,
        )
        write_line(f"{TAG_ERROR} {line}")
        return int(ExitCode.ERROR)
    if not body.get("needed"):
        write_line("no setup needed: an admin exists")
    elif body.get("code"):
        write_line(tr("setup code: {code}", code=spaced(str(body["code"]))))
    else:
        write_line("setup needed; no code is asked (core.ui.setup_code is off)")
    return int(ExitCode.SUCCESS)


def sign_in_commands(module_name: str) -> tuple[CliCommand, ...]:
    """Return the terminal side of signing in: 'kdx ui link', 'pair', 'setup-code' and 'domain'."""
    return (
        link_command(module_name),
        pair_command(module_name),
        domain_command(module_name),
        CliCommand(
            name="setup-code",
            help="Print the code that lets another device make the first account.",
            module_name=module_name,
            handler=_setup_code_command,
            show_in_wizard=False,
        ),
    )
