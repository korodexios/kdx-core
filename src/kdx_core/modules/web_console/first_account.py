"""The first account, made in the browser while nobody can administer yet.

While no admin exists, ``POST /api/v1/ui/setup`` creates one from ``{name, password, code}``.
A request from the daemon's own machine needs no code; any other needs the 6-digit code the
daemon prints at start (``kdx ui setup-code`` prints it again). The code lives in memory only,
is never logged, and a wrong or missing one counts against the sender's address in the
sign-in limiter. Whoever gets the code wrong would hand a stranger the admin account, so every
refusal happens before anything is stored, and the store itself re-checks that no admin exists
inside the one locked section that adds the user: two racers make one 201 and one 409.
"""

from __future__ import annotations

import hmac
import json
import secrets
import sys
import threading
from collections.abc import Callable, Mapping
from typing import Any, Final

from ...cli.render import tr, write_line
from ...constants import TAG_ERROR, TAG_NOTE, ExitCode
from ...kernel.cli_contract import CliCommand, CliRequest
from ...kernel.client_origin import client_address, is_local
from ...kernel.context import CoreContext
from ...kernel.ipc import DISCOVERY_NAME, IpcDiscovery, IpcRequest, IpcResponse, IpcRoute
from ...kernel.ipc_hosts import is_loopback_host
from ...kernel.passwords import PasswordError
from ...kernel.proxy_advice import FIX, FIX_COMMAND, SHARED_ADDRESS, shares_one_address
from ...kernel.signin_limit import SignInLimiter
from ...kernel.user_names import AdminExists, UserError, UsersDamaged
from ...kernel.user_passwords import has_admin
from ...kernel.user_records import damaged_message
from ...kernel.users import OWNER_NAME, USERS_FILE_NAME, UserStore
from .addresses import reachable_for
from .caller_rules import refuse_over_rpc
from .front import page_path, tell_account_command
from .login_cli import link_command
from .no_daemon import tell_no_daemon
from .pair_cli import pair_command
from .sign_in_settings import sign_in_settings
from .sign_in_shared import (
    MAX_FIELD,
    json_only,
    request_facts,
    session_cookie,
    strict_refusal,
    throttled,
)
from .token_session import token_policy

__all__ = [
    "SETUP_CODE_PATH",
    "SETUP_PATH",
    "SetupCode",
    "announce_setup",
    "code_required",
    "first_account_routes",
    "setup_open",
    "sign_in_commands",
]
SETUP_PATH: Final[str] = "/api/v1/ui/setup"
SETUP_CODE_PATH: Final[str] = "/api/v1/ui/setup-code"
CODE_DIGITS: Final[int] = 6
MAX_WRONG: Final[int] = 10
LIMIT_KEY: Final[str] = "!setup"
"""The limiter's name key for wrong codes: no user name can look like it (names start a-z0-9)."""
NO_CODE: Final[str] = "the setup code is wrong or missing"


class SetupCode:
    """The 6-digit code that lets another device make the first account; in memory only.

    It is replaced after MAX_WRONG wrong tries (a count of its own, so it holds even when the
    sign-in limiter has forgotten a key) and retired by a successful setup; the next
    ``current()`` makes a fresh one, which only 'kdx ui setup-code' shows.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._code = ""
        self._wrong = 0
        self._bus: Any = None
        self._watch: tuple[Any, ...] = ()

    def _made(self) -> str:
        if not self._code:
            self._code = f"{secrets.randbelow(10**CODE_DIGITS):0{CODE_DIGITS}d}"
        return self._code

    def current(self) -> str:
        """Return this code, made on first use."""
        with self._lock:
            return self._made()

    def retire(self) -> None:
        """Drop the code and the count: the next one is new."""
        with self._lock:
            self._code, self._wrong = "", 0

    def matches(self, code: str) -> bool:
        """True when *code* is the current code; digits only, spaces ignored, constant time."""
        text = "".join(str(code)[:MAX_FIELD].split())
        digits = text if text.isascii() and text.isdigit() else "x"  # never equal to 6 digits
        with self._lock:
            right = hmac.compare_digest(digits.encode("ascii"), self._made().encode("ascii"))
            self._wrong = 0 if right else self._wrong + 1
            if self._wrong >= MAX_WRONG:
                self._code, self._wrong = "", 0
            return right

    def watch(self, context: CoreContext, stopping: Callable[[], None]) -> None:
        """Announce the first-account page whenever the control plane comes up; call
        *stopping* when the daemon starts to stop, while the audit log is still open."""
        self.close()
        self._bus = context.bus
        self._watch = (
            context.bus.subscribe(
                "core.ipc.started", lambda _: _started(context, self), name="web_console.setup"
            ),
            context.bus.subscribe("core.stopping", lambda _: stopping(), name="web_console.stop"),
        )

    def close(self) -> None:
        """Withdraw the listeners."""
        for subscription in self._watch:
            subscription.unsubscribe(self._bus)
        self._watch = ()


def spaced(code: str) -> str:
    """Return *code* the way it is shown: '123 456'."""
    return f"{code[:3]} {code[3:]}".strip()


def code_required(context: CoreContext, facts: Mapping[str, Any]) -> bool:
    """True when this request must bring the code: not local, and the switch is not off."""
    return bool(context.config.get_bool("core.ui.setup_code", True) and not facts["local"])


def setup_open(users: UserStore) -> bool:
    """True when nobody can administer and the users file is fully readable."""
    return not has_admin(users) and not users.skipped


def _store(context: CoreContext) -> UserStore | None:
    return getattr(getattr(context.chassis, "ipc", None), "users", None)


def _audit(context: CoreContext, outcome: str, name: str, address: str) -> None:
    """Tell the audit log who tried to set up; never the password or the code."""
    server = getattr(context.chassis, "ipc", None)
    if server is not None:
        server.audit_event("ui.setup", None, outcome, detail={"user": name}, address=address)


def _fields(request: IpcRequest) -> tuple[str, str, str] | None:
    """Return (name, password, code) from the JSON body only, None when it is malformed."""
    if {"password", "code", "name"} & set(request.query):
        return None
    body = request.payload if isinstance(request.payload, Mapping) else {}
    name, password, code = body.get("name", ""), body.get("password", ""), body.get("code", "")
    if not all(isinstance(x, str) for x in (name, password, code)):
        return None
    return name.strip()[:MAX_FIELD], password, code


def _refusal(context: CoreContext, facts: Mapping[str, Any]) -> Any:
    """Refuse before anything is stored when the new admin could not sign in or http is barred."""
    found = sign_in_settings(context.config, context.logs)
    if "password" not in found.methods:
        return 403, {"error": "password sign-in is off", "hint": "core.ui.sign_in"}
    if not token_policy(context.config)["cookie"]:
        return 403, {"error": "cookie sessions are off", "hint": "core.ipc.ui_token_cookie: true"}
    return strict_refusal(dict(facts))


def _create(users: UserStore, name: str, password: str) -> Any:
    """Return the new admin's token, or the (status, body) refusal when it cannot be made."""
    try:
        if not password:  # the store reads "" as 'no password': an admin must have one
            raise PasswordError("a password is required")
        return users.add(name, "admin", password, unless_admin=True)
    except AdminExists as exc:
        return 409, {"error": str(exc)}
    except UsersDamaged as exc:
        return 503, {"error": str(exc)}
    except (UserError, PasswordError) as exc:
        return 400, {"error": str(exc)}


def _setup_route(
    request: IpcRequest, context: CoreContext, setup: SetupCode, limiter: SignInLimiter
) -> Any:
    found = sign_in_settings(context.config, context.logs)
    facts = request_facts(request, context, found)
    users = _store(context)
    if users is None:
        return 404, {"error": "no user store here"}
    if has_admin(users):
        return 409, {"error": "setup is already done; sign in"}
    if users.skipped:
        return 503, {"error": _damaged(users)}
    refused = _refusal(context, facts) or json_only(request)
    fields = _fields(request)
    if refused is not None or fields is None:
        return refused or (400, {"error": "send name, password and code (text) in the JSON body"})
    name, password, code = fields
    address = client_address(request.peer, request.headers or {}, found.trusted)
    if code_required(context, facts):
        wrong = _code_refusal(context, setup, limiter, code, address)
        if wrong is not None:
            return wrong
    made = _create(users, name, password)
    if not isinstance(made, str):
        return made
    token = made
    setup.retire()
    _audit(context, "ok", name, address)
    line = session_cookie(request, context, name, facts["secure"], remember=False)
    return IpcResponse.text(
        json.dumps({"user": name, "role": "admin", "token": token}),
        status=201,
        content_type="application/json",
        headers=(("Cache-Control", "no-store"), *((("Set-Cookie", line),) if line else ())),
    )


def _code_refusal(
    context: CoreContext, setup: SetupCode, limiter: SignInLimiter, code: str, address: str
) -> Any:
    """Return the 429 or 403 answer for a wrong or missing code, None when it is right.

    Wrong codes share one limiter key besides the address: a botnet of many addresses still
    waits as one, the price being that strangers can hold remote setup back (local setup and
    'kdx ui setup-code' stay open).
    """
    wait = limiter.begin(LIMIT_KEY, address)
    if wait > 0:
        return throttled(limiter, "ui.setup", ("?", address), wait)
    right = setup.matches(code)
    limiter.settle(LIMIT_KEY, address, ok=right)
    if right:
        return None
    _audit(context, "wrong setup code", "?", address)
    return 403, {"error": NO_CODE, "hint": "run 'kdx ui setup-code' on the daemon's machine"}


def _code_route(request: IpcRequest, context: CoreContext, setup: SetupCode) -> Any:
    """Return the code to the owner token on the daemon's own machine, nobody else."""
    caller = request.caller
    if caller is None or caller.name != OWNER_NAME or caller.source != "shared":
        return 403, {"error": "the setup code is for the owner token only"}
    if not is_local(request.peer, {"host": "127.0.0.1"}):  # the socket, not a header or a proxy
        return 403, {"error": "the setup code is shown on the daemon's own machine only"}
    users = _store(context)
    needed = users is not None and setup_open(users)
    shown = needed and context.config.get_bool("core.ui.setup_code", True)
    damaged = users is not None and bool(users.skipped) and not has_admin(users)
    return {"code": setup.current() if shown else "", "needed": needed, "damaged": damaged}


def first_account_routes(
    module: str, context: Callable[[], CoreContext], setup: SetupCode, limiter: SignInLimiter
) -> tuple[IpcRoute, ...]:
    """Return the setup route (no token) and the route that shows the code (owner token)."""
    return (
        IpcRoute(
            path=SETUP_PATH,
            handler=lambda request: _setup_route(request, context(), setup, limiter),
            methods=("POST",),
            auth=False,
            module=module,
            summary="make the first admin from {name, password, code} while none exists; "
            "201 with the token shown once, 409 when done, 403 for a wrong code",
        ),
        IpcRoute(
            path=SETUP_CODE_PATH,
            handler=lambda request: _code_route(request, context(), setup),
            module=module,
            role="admin",
            summary="the setup code ({code, needed}); owner token on the daemon's machine only",
        ),
    )


def _damaged(users: UserStore) -> str:
    return damaged_message(users.path, users.skipped)


def announce_setup(context: CoreContext, setup: SetupCode) -> None:
    """At start, while nobody can administer: print where to open the console and the code.

    The code goes to the terminal only; the log line says it exists, never what it is.
    """
    server = getattr(context.chassis, "ipc", None)
    users, discovery = getattr(server, "users", None), getattr(server, "discovery", None)
    if users is None or discovery is None or has_admin(users):
        return
    log = context.logs.get("web_console.setup")
    if users.skipped:
        log.error(_damaged(users))
        write_line(
            f"{TAG_ERROR} "
            + tr(
                "{file} holds records that cannot be read; no first account is made until it is "
                "fixed",
                file=users.path,
            ),
            stream=sys.stderr,
            raw=True,
        )
        return
    if not (path := page_path(context.config)):
        return tell_account_command()
    url = reachable_for(context, discovery, path)[0]
    wants = context.config.get_bool("core.ui.setup_code", True)
    if wants:
        line = tr("first account: open {url} — code {code}", url=url, code=spaced(setup.current()))
    else:
        line = tr("first account: open {url}", url=url)
    write_line(f"{TAG_NOTE} {line}", stream=sys.stderr, raw=True)
    log.info(f"first account: open {url}" + (" (code on the terminal)" if wants else ""))
    if not wants and getattr(server, "lan_accessible", False):
        warning = tr("core.ui.setup_code is off: whoever opens the page first becomes admin")
        write_line(f"{TAG_ERROR} {warning}", stream=sys.stderr, raw=True)
        log.warning("setup_code is off on a LAN console: the first visitor becomes admin")


def _started(context: CoreContext, setup: SetupCode) -> None:
    """What the console says when the control plane comes up: the proxy, then the first account."""
    announce_proxy(context)
    announce_setup(context, setup)


def announce_proxy(context: CoreContext) -> None:
    """Warn at start-up when a public URL has no trusted proxy (M3; 'kdx doctor' says it too).

    Every visitor then arrives from the proxy's address and shares one sign-in throttle. Said
    only for a daemon bound to loopback, where a proxy on this machine is the one way in, and
    for the public URL and proxies as the sign-in reads them (a refused URL counts as none).
    """
    if not is_loopback_host(context.config.get_str("core.ipc.host", "")):
        return
    settings = sign_in_settings(context.config, context.logs)
    if not shares_one_address(settings.public_url, list(settings.trusted)):
        return
    context.logs.get("web_console.sign_in").warning(
        f"{SHARED_ADDRESS}; {FIX.format(command=FIX_COMMAND)}"
    )
    write_line(f"{TAG_ERROR} {tr(SHARED_ADDRESS)}", stream=sys.stderr, raw=True)
    write_line(f"{TAG_NOTE} {tr(FIX, command=FIX_COMMAND)}", stream=sys.stderr, raw=True)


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
    """Return the terminal side of signing in: 'kdx ui link', 'pair' and 'setup-code'."""
    return (
        link_command(module_name),
        pair_command(module_name),
        CliCommand(
            name="setup-code",
            help="Print the code that lets another device make the first account.",
            module_name=module_name,
            handler=_setup_code_command,
            show_in_wizard=False,
        ),
    )
