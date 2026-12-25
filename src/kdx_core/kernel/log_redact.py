"""Keep secrets that ride in a query string out of request log lines."""

from __future__ import annotations

import re
import urllib.parse
from typing import Final

# The whole piece up to the next separator, with or without a value: a pattern that itself looked
# for the "=" went back over the rest of the address from every "?", which takes quadratic time.
_PARAM: Final[re.Pattern[str]] = re.compile(r"([?&;])([^&;\s]*)")
_SENSITIVE: Final[tuple[str, ...]] = ("password", "token", "code", "key", "secret")


def _mask(found: re.Match[str]) -> str:
    sign, pair = found.groups()
    name, equals, value = pair.partition("=")
    if not equals:
        return found[0]
    seen = urllib.parse.unquote_plus(name).lower()
    return f"{sign}{name}={'***' if any(word in seen for word in _SENSITIVE) else value}"


def redacted(text: str) -> str:
    """Return *text* with the value of every sensitive query parameter replaced by ``***``.

    A name counts after percent-decoding, so ``pass%77ord`` is masked like ``password``.
    """
    return _PARAM.sub(_mask, str(text))
