"""Writing gettext source: the header, one entry with its forms, and what an answer must be."""

from __future__ import annotations

from collections.abc import Sequence

from .plurals import forms, header
from .po import PoEntry, placeholders


def quote(text: str) -> str:
    """Return *text* as one quoted gettext string."""
    escaped = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{escaped}"'


def header_lines(domain: str, locale: str) -> list[str]:
    """Return the top of a translation of *domain* into *locale*."""
    return [
        f"# Translation of the {domain} domain into {locale}.",
        'msgid ""',
        'msgstr ""',
        quote(f"Language: {locale}\n"),
        quote("Content-Type: text/plain; charset=UTF-8\n"),
        quote(f"Plural-Forms: {header(locale)}\n"),
        "",
    ]


def entry_lines(source: PoEntry, strings: Sequence[str], count: int, mark: str = "") -> list[str]:
    """Return the lines of *source* translated as *strings*; a plural gets *count* forms."""
    lines = [f"{mark}msgid {quote(source.msgid)}"]
    if not source.plural:
        return [*lines, f"{mark}msgstr {quote(strings[0] if strings else '')}", ""]
    lines.append(f"{mark}msgid_plural {quote(source.plural)}")
    for index in range(count):
        text = strings[index] if index < len(strings) else ""
        lines.append(f"{mark}msgstr[{index}] {quote(text)}")
    return [*lines, ""]


def answer_strings(answer: object) -> tuple[str, ...]:
    """Return a translator's *answer* (a text, or a list of forms) as its strings."""
    parts = answer if isinstance(answer, list | tuple) else [answer]
    return tuple(str(part) for part in parts)


def refusal(source: PoEntry | None, answer: object, locale: str) -> str:
    """Return why *answer* cannot be the translation of *source*, or ''."""
    if source is None:
        return "not in the template (run kdx locale extract)"
    listed, count = isinstance(answer, list | tuple), forms(locale)
    if listed and not source.plural:
        return "this text has no plural forms; give one string"
    strings = answer_strings(answer)
    if source.plural and (not listed or len(strings) != count):
        return f"needs a list of {count} plural forms"
    if not all(text.strip() for text in strings):
        return "empty translation"
    wanted = placeholders(source.plural or source.msgid)
    if any(placeholders(text) != wanted for text in strings):
        return "placeholders differ from the source"
    return ""
