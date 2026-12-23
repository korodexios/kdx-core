"""Which form of a counted sentence a language uses: "1 file", "2 files"; "2 súbory", "5 súborov".

The rules are the usual gettext ones, by language. A language not listed counts like English (one,
and everything else). The order of the forms in a catalogue is the order of its rule.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final, NamedTuple

from .po import PoEntry, placeholders


class _Rule(NamedTuple):
    header: str
    pick: Callable[[int], int]


def _slavic(n: int) -> int:
    if n % 10 == 1 and n % 100 != 11:
        return 0
    return 1 if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else 2


_FEW = "n%10>=2 && n%10<=4 && (n%100<12 || n%100>14)"
_ENGLISH: Final = _Rule("nplurals=2; plural=(n != 1);", lambda n: int(n != 1))
_FRENCH: Final = _Rule("nplurals=2; plural=(n > 1);", lambda n: int(n > 1))
_ONE_FORM: Final = _Rule("nplurals=1; plural=0;", lambda n: 0)
_CZECH: Final = _Rule(
    "nplurals=3; plural=(n==1) ? 0 : (n>=2 && n<=4) ? 1 : 2;",
    lambda n: 0 if n == 1 else 1 if 2 <= n <= 4 else 2,
)
_POLISH: Final = _Rule(
    f"nplurals=3; plural=(n==1) ? 0 : ({_FEW}) ? 1 : 2;",
    lambda n: 0 if n == 1 else max(1, _slavic(n)),
)
_EAST_SLAVIC: Final = _Rule(
    f"nplurals=3; plural=(n%10==1 && n%100!=11) ? 0 : ({_FEW}) ? 1 : 2;", _slavic
)
_RULES: Final[dict[str, _Rule]] = {
    **dict.fromkeys(("cs", "sk"), _CZECH),
    "pl": _POLISH,
    **dict.fromkeys(("be", "bs", "hr", "ru", "sr", "uk"), _EAST_SLAVIC),
    **dict.fromkeys(("fr", "tr"), _FRENCH),
    **dict.fromkeys(("id", "ja", "ko", "th", "vi", "zh"), _ONE_FORM),
}


def _rule(locale: str) -> _Rule:
    return _RULES.get(locale.partition("_")[0].lower(), _ENGLISH)


def header(locale: str) -> str:
    """Return the ``Plural-Forms`` value of *locale*, for other gettext tools."""
    return _rule(locale).header


def forms(locale: str) -> int:
    """Return how many forms a counted sentence has in *locale*."""
    return int(_rule(locale).header.removeprefix("nplurals=").partition(";")[0])


def form(locale: str, count: int) -> int:
    """Return the index of the form *locale* uses for *count*."""
    return _rule(locale).pick(abs(int(count)))


def filled(source: PoEntry, entry: PoEntry | None, locale: str) -> bool:
    """Return whether *entry* says everything *source* asks for in *locale*."""
    if entry is None or entry.plural != source.plural:
        return False
    return all(entry.strings) and len(entry.strings) == (forms(locale) if source.plural else 1)


def keeps_fields(entry: PoEntry) -> bool:
    """Return whether every form of *entry* names the fields of its source."""
    wanted = placeholders(entry.plural or entry.msgid)
    return all(placeholders(text) == wanted for text in entry.strings)


def counted(entry: PoEntry | None, many: str, locale: str, count: int) -> str:
    """Return the form of a translated *entry* for *count*, or '' when it cannot be used."""
    if entry is None or entry.fuzzy or entry.plural != many:
        return ""
    usable = filled(entry, entry, locale) and keeps_fields(entry)
    return entry.forms[form(locale, count)] if usable else ""
