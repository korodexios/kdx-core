"""A user name may hold a dot ('jan.novak'); the console's session cookie must still work."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from kdx_core.kernel import ui_session
from kdx_core.kernel.users import UserStore
from kdx_core.modules.web_console.token_session import SESSION_PATH

from .test_console_token import build, call


@pytest.fixture
def chassis(project_root: Path):  # type: ignore[no-untyped-def]
    built = build(project_root, **{"core.ipc.ui_token_cookie": True})
    yield built
    built.shutdown()


def test_a_dotted_user_name_signs_in_with_the_cookie(chassis: Any) -> None:
    store: UserStore = chassis.ipc.users
    token = store.add("jan.novak", "operator")
    status, _, response = call(chassis, "POST", SESSION_PATH, {"X-Kdx-Token": token}, None)
    assert status == 200
    pair = (response.getheader("Set-Cookie") or "").split(";", 1)[0]
    status, data, _ = call(chassis, "GET", "/api/v1/whoami", {"Cookie": pair})
    assert status == 200 and data["name"] == "jan.novak"


def test_a_dotted_name_cannot_shift_the_signed_fields(tmp_path: Path) -> None:
    store = UserStore(tmp_path / "users.json")
    store.add("a.b", "viewer")
    key = ui_session.signing_key("a.b", "", store)
    value = ui_session.mint("a.b", key, 600)
    assert ui_session.caller_for(value, "", store) is not None
    head, rest = value.split(".", 1)
    assert rest.startswith("a.b.")
    # moving the dot boundary (name 'a', a bogus extra field) must not verify
    assert ui_session.caller_for(f"{head}.{rest.replace('a.b.', 'a.b', 1)}", "", store) is None
    name, started, expires, *tail = rest.rsplit(".", 5)
    later = ".".join([name, started, expires + "0", *tail])
    assert ui_session.caller_for(f"{head}.{later}", "", store) is None
