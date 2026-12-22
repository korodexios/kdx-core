"""A malformed webhook target is reported without the secret it may hold.

'modules.webhooks.targets' is a secret key: a webhook URL often carries its key in the path
(Slack, Discord, n8n) or a password in the authority. The error reached 'kdx doctor' and the
status snapshot every viewer reads, quoting the whole target.
"""

from __future__ import annotations

import pytest

from kdx_core.modules.webhooks.module import parse_target


@pytest.mark.parametrize(
    "target",
    [
        "ftp://bob:PASS-SECRET@hooks.example/services/PATH-SECRET",
        "* http://bob:PASS-SECRET@hooks.example/services/PATH-SECRET extra",
        "{'url': 'http://bob:PASS-SECRET@127.0.0.1:9/PATH-SECRET'}",
    ],
)
def test_the_error_does_not_quote_the_secret(target: str) -> None:
    with pytest.raises(ValueError) as caught:
        parse_target(target)
    message = str(caught.value)
    assert "PASS-SECRET" not in message and "PATH-SECRET" not in message, message


def test_a_good_target_still_parses() -> None:
    parsed = parse_target("core.job.** https://n8n.example/webhook/abc")
    assert parsed.pattern == "core.job.**" and parsed.url.endswith("/webhook/abc")
