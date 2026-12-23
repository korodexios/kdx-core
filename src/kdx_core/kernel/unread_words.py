"""Words in the settings and in a manifest that nobody reads: 'kdx doctor' names them.

A misspelled ``depend_on`` is no error for a program, it is only never read; the module then starts
in the wrong order and nothing says why. The same goes for a sign-in method that does not exist and
for a language nobody translated.
"""

from __future__ import annotations

import difflib
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final

from .diagnostics import DiagnosticCheck, DiagnosticSeverity, diagnostic_check
from .i18n import AUTO_LOCALE, DEFAULT_LOCALE, I18n, locale_chain

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .chassis import Chassis

MANIFEST_KEYS: Final = (
    "name",
    "description",
    "version",
    "entrypoint",
    "enabled",
    "priority",
    "depends_on",
    "requires_core",
    "owner",
    "tags",
)
"""What the ``[module]`` table of a manifest may hold; ``owner`` and ``tags`` are for people."""
SIGN_IN_WORDS: Final = ("password", "link", "token")


def _near(word: str, known: tuple[str, ...]) -> str:
    return next(iter(difflib.get_close_matches(word.lower(), known, n=1, cutoff=0.75)), "")


def _manifest_words(chassis: Chassis) -> Iterator[DiagnosticCheck]:
    for record in chassis.registry.ordered():
        source = Path(record.spec.source or "")
        path = (source if source.is_dir() else source.parent) / "kdx_module.toml"
        try:
            table = tomllib.loads(path.read_text(encoding="utf-8"))["module"]
        except (OSError, ValueError, KeyError):
            continue  # no manifest is legal, and a broken one is reported by discovery
        for word in (key for key in table if key not in MANIFEST_KEYS):
            near = _near(word, MANIFEST_KEYS)
            yield diagnostic_check(
                name="manifest-key",
                message=f"kdx_module.toml: nobody reads {word!r} in [module]",
                severity=DiagnosticSeverity.WARNING if near else DiagnosticSeverity.INFO,
                hint=f"did you mean {near}?" if near else "data of your own belongs in [metadata]",
                module=record.spec.name,
            )


def _sign_in_words(config: Any) -> Iterator[DiagnosticCheck]:
    written = config.get("core.ui.sign_in", ())
    listed = [written] if isinstance(written, str) else written
    words = [str(word).strip() for word in listed] if isinstance(listed, list | tuple) else []
    unknown = [word for word in words if word.lower() not in SIGN_IN_WORDS]
    if unknown:
        yield diagnostic_check(
            name="sign-in-method",
            message=f"core.ui.sign_in names no way to sign in: {', '.join(map(repr, unknown))}",
            severity=DiagnosticSeverity.WARNING,
            hint="use " + ", ".join(SIGN_IN_WORDS),
            module="chassis",
        )


def _language(config: Any, i18n: I18n) -> Iterator[DiagnosticCheck]:
    written = config.get_str("core.locale", DEFAULT_LOCALE).strip()
    chain = locale_chain(written)
    if not written or written.lower() == AUTO_LOCALE or set(chain) & set(i18n.locales()):
        return
    yield diagnostic_check(
        name="locale",
        message=(
            f"core.locale {written!r} has no translation; texts are in English"
            if chain
            else f"core.locale {written!r} is not a language code; texts are in English"
        ),
        severity=DiagnosticSeverity.INFO if chain else DiagnosticSeverity.WARNING,
        hint="kdx locale list shows the languages; kdx locale set LANGUAGE picks one",
        module="chassis",
    )


def unread_checks(chassis: Chassis) -> list[DiagnosticCheck]:
    """Report every such word; one that looks like a typing mistake is a warning."""
    return [
        *_manifest_words(chassis),
        *_sign_in_words(chassis.config),
        *_language(chassis.config, chassis.context.i18n),
    ]
