"""Message catalogues: one language service the chassis, its modules, and projects share.

The chassis writes English source strings. A *domain* (the chassis is ``kdx``, a
module or a project picks its own) owns a ``locales`` directory that holds gettext
sources, read directly - there is no compile step and no new dependency:

    <locales>/<domain>.pot                       the template: every source string
    <locales>/<locale>/<domain>.po               a translation
    <locales>/<locale>/LC_MESSAGES/<domain>.po   the same, in the classic gettext layout

``translate()`` returns the source string when a locale, a catalogue, or one entry is
missing, so a project runs before any translation exists. Diagnostics on stderr, logs,
and machine payloads (``--json``) are never translated: a grep or a parser must see the
same bytes in every language.
"""

from __future__ import annotations

import os
import re
import threading
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from .plurals import counted, filled, keeps_fields
from .po import PoEntry as PoEntry
from .po import parse_po as parse_po
from .po import placeholders as placeholders

DEFAULT_LOCALE: Final[str] = "en"
CORE_DOMAIN: Final[str] = "kdx"
AUTO_LOCALE: Final[str] = "auto"
ENVIRONMENT_KEYS: Final[tuple[str, ...]] = ("LC_ALL", "LC_MESSAGES", "LANG")
"""Consulted, in order, when the configured locale is ``auto``."""

_LOCALE_SHAPE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z]{2,3}(?:_[A-Za-z0-9]{2,4})?$")


def N_(text: str) -> str:
    """Mark *text* for the catalogue and return it unchanged.

    For text kept as data (a tier summary, a rule) that is shown translated later: the
    machine view (``--json``) keeps the English, the terminal passes it through ``tr()``.
    """
    return text


def normalize_locale(value: str | None) -> str:
    """Return *value* as ``ll`` or ``ll_RR`` ('sk_SK.UTF-8' -> 'sk_SK'), or '' when unusable."""
    text = str(value or "").strip().split(".", 1)[0].split("@", 1)[0].replace("-", "_")
    if not _LOCALE_SHAPE.match(text):
        return ""
    language, _, region = text.partition("_")
    return f"{language.lower()}_{region.upper()}" if region else language.lower()


def locale_chain(locale: str) -> tuple[str, ...]:
    """Return the locales to try for *locale*, most specific first: sk_SK -> (sk_SK, sk)."""
    cleaned = normalize_locale(locale)
    if not cleaned:
        return ()
    language = cleaned.partition("_")[0]
    return (cleaned,) if cleaned == language else (cleaned, language)


@dataclass(frozen=True, slots=True)
class Catalog:
    """The entries of one domain in one locale."""

    domain: str
    locale: str
    entries: Mapping[str, PoEntry]
    path: Path | None = None

    def lookup(self, message: str) -> str:
        """Return the translation of *message*, or '' when there is none."""
        entry = self.entries.get(message)
        return entry.msgstr if entry is not None and entry.translated else ""


@dataclass(frozen=True, slots=True)
class CatalogReport:
    """How complete one translation is against the domain's template."""

    domain: str
    locale: str
    total: int
    translated: int
    untranslated: tuple[str, ...]
    fuzzy: tuple[str, ...]
    obsolete: tuple[str, ...]
    broken_fields: tuple[str, ...]

    @property
    def complete(self) -> bool:
        """Return True when nothing is missing, stale, or malformed."""
        return not (self.untranslated or self.fuzzy or self.obsolete or self.broken_fields)

    @property
    def percent(self) -> int:
        """Return the share of translated strings, as a whole number."""
        return 100 if not self.total else int(100 * self.translated / self.total)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-friendly view."""
        return {
            "domain": self.domain,
            "locale": self.locale,
            "total": self.total,
            "translated": self.translated,
            "percent": self.percent,
            "untranslated": list(self.untranslated),
            "fuzzy": list(self.fuzzy),
            "obsolete": list(self.obsolete),
            "broken_fields": list(self.broken_fields),
            "complete": self.complete,
        }


def _read_entries(path: Path) -> dict[str, PoEntry]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return {}
    return {entry.msgid: entry for entry in parse_po(text)}


class I18n:
    """The language service: registered domains, the active locale, and ``translate``."""

    def __init__(self, locale: str = DEFAULT_LOCALE) -> None:
        self._lock = threading.RLock()
        self._domains: dict[str, Path] = {}
        self._cache: dict[tuple[str, str], Catalog | None] = {}
        self._locale = normalize_locale(locale) or DEFAULT_LOCALE

    @property
    def locale(self) -> str:
        """Return the active locale."""
        return self._locale

    def set_locale(self, locale: str) -> str:
        """Switch the active locale (an unusable value falls back to the default)."""
        with self._lock:
            self._locale = normalize_locale(locale) or DEFAULT_LOCALE
            return self._locale

    def register(self, domain: str, directory: str | Path) -> None:
        """Declare that *domain* keeps its catalogues under *directory*."""
        name = str(domain).strip()
        if not name:
            raise ValueError("a message domain needs a name")
        with self._lock:
            self._domains[name] = Path(directory)
            for key in [key for key in self._cache if key[0] == name]:
                del self._cache[key]

    def domains(self) -> dict[str, Path]:
        """Return the registered domains and their catalogue directories."""
        with self._lock:
            return dict(self._domains)

    def _catalog_path(self, domain: str, locale: str) -> Path | None:
        directory = self._domains.get(domain)
        if directory is None:
            return None
        for candidate in (
            directory / locale / f"{domain}.po",
            directory / locale / "LC_MESSAGES" / f"{domain}.po",
        ):
            if candidate.is_file():
                return candidate
        return None

    def catalog(self, domain: str, locale: str) -> Catalog | None:
        """Return the catalogue of *domain* for exactly *locale*, or None."""
        key = (domain, locale)
        with self._lock:
            if key in self._cache:
                return self._cache[key]
            path = self._catalog_path(domain, locale)
            found = Catalog(domain, locale, _read_entries(path), path) if path else None
            self._cache[key] = found
            return found

    def locales(self, domain: str | None = None) -> tuple[str, ...]:
        """Return the locales with a catalogue (for *domain*, or any), plus the default."""
        found: set[str] = {DEFAULT_LOCALE}
        with self._lock:
            names = [domain] if domain else list(self._domains)
            for name in names:
                directory = self._domains.get(str(name))
                if directory is None or not directory.is_dir():
                    continue
                for child in directory.iterdir():
                    cleaned = normalize_locale(child.name)
                    if cleaned and child.is_dir() and self._catalog_path(str(name), child.name):
                        found.add(cleaned)
        return tuple(sorted(found))

    def translate(self, message: str, /, *, domain: str = CORE_DOMAIN, **fields: object) -> str:
        """Return *message* in the active locale, formatted with *fields*.

        A missing locale, catalogue, or entry yields the source string itself. A
        translation that names a field the call did not pass is replaced by the source
        string rather than raising: a bad catalogue must never crash a command.
        """
        text = message
        for locale in locale_chain(self._locale):
            if locale == DEFAULT_LOCALE:
                break
            catalog = self.catalog(domain, locale)
            found = catalog.lookup(message) if catalog is not None else ""
            if found and placeholders(found) == placeholders(message):
                text = found
                break
        if not fields:
            return text
        values = {key: str(value) for key, value in fields.items()}
        try:
            return text.format(**values)
        except (KeyError, IndexError, ValueError):
            return message

    def translate_plural(
        self, one: str, many: str, count: int, /, *, domain: str = CORE_DOMAIN, **fields: object
    ) -> str:
        """Return the form of a counted sentence for *count*, which also fills ``{count}``.

        *one* and *many* are the English sentences ("{count} file", "{count} files"); a language
        with more forms has them in its catalogue. What ``translate`` falls back on applies here.
        """
        english = one if count == 1 else many
        text = english
        for locale in locale_chain(self._locale):
            if locale == DEFAULT_LOCALE:
                break
            catalog = self.catalog(domain, locale)
            found = counted(catalog.entries.get(one), many, locale, count) if catalog else ""
            if found:
                text = found
                break
        values = {key: str(value) for key, value in {"count": count, **fields}.items()}
        try:
            return text.format(**values)
        except (KeyError, IndexError, ValueError):
            return english

    def messages(self, domain: str) -> dict[str, str]:
        """Return every translation of *domain* for the active locale, ``{msgid: msgstr}``.

        The less specific locale is read first so a regional entry wins; an entry whose
        fields differ from its source is left out, as ``translate`` does. Empty when the
        locale is the default or has no catalogue.
        """
        found: dict[str, str] = {}
        for locale in reversed(locale_chain(self._locale)):
            catalog = self.catalog(domain, locale) if locale != DEFAULT_LOCALE else None
            for msgid, entry in (catalog.entries if catalog else {}).items():
                if entry.msgstr and entry.translated and keeps_fields(entry):
                    found[msgid] = entry.msgstr
        return found

    def check(self, domain: str, locale: str | None = None) -> list[CatalogReport]:
        """Compare translations of *domain* with its template; one report per locale."""
        directory = self._domains.get(domain)
        if directory is None:
            return []
        template = _read_entries(directory / f"{domain}.pot")
        wanted = (
            [locale]
            if locale
            else [item for item in self.locales(domain) if item != DEFAULT_LOCALE]
        )
        reports: list[CatalogReport] = []
        for name in wanted:
            catalog = self.catalog(domain, str(name))
            entries = dict(catalog.entries) if catalog else {}
            done = [k for k, src in template.items() if filled(src, entries.get(k), str(name))]
            untranslated = tuple(key for key in template if key not in done)
            fuzzy = tuple(key for key, item in entries.items() if item.fuzzy and key in template)
            obsolete = tuple(key for key in entries if key not in template)
            broken = tuple(
                key for key, item in entries.items() if item.translated and not keeps_fields(item)
            )
            translated = sum(not entries[key].fuzzy for key in done)
            reports.append(
                CatalogReport(
                    domain,
                    str(name),
                    len(template),
                    translated,
                    untranslated,
                    fuzzy,
                    obsolete,
                    broken,
                )
            )
        return reports


def environment_locale(environ: Mapping[str, str] | None = None) -> str:
    """Return the locale named by the process environment, or the default."""
    source = os.environ if environ is None else environ
    for key in ENVIRONMENT_KEYS:
        cleaned = normalize_locale(source.get(key, ""))
        if cleaned:
            return cleaned
    return DEFAULT_LOCALE


def accepted_locale(header: str | None, available: Iterable[str]) -> str:
    """Return the browser's most wanted language that *available* (or English) answers.

    *header* is an HTTP ``Accept-Language`` value such as ``sk-SK,sk;q=0.9,en;q=0.8``;
    ``sk_SK`` falls back to ``sk``. Returns '' when no language matches.
    """
    have = {normalize_locale(code) for code in available} | {DEFAULT_LOCALE}
    ranked: list[tuple[float, int, str]] = []
    for index, part in enumerate(str(header or "").split(",")):
        name, _, params = part.strip().partition(";")
        weight = 1.0
        key, _, value = params.strip().partition("=")
        if key.strip() == "q":
            try:
                weight = float(value)
            except ValueError:
                weight = 0.0
        if weight > 0 and name.strip() not in ("", "*"):
            ranked.append((-weight, index, name.strip()))
    for _weight, _index, name in sorted(ranked):
        for code in locale_chain(name):
            if code in have:
                return code
    return ""


def resolve_locale(configured: str | None, environ: Mapping[str, str] | None = None) -> str:
    """Return the locale for a configured value: ``auto`` reads the environment."""
    text = str(configured or "").strip()
    if text.lower() == AUTO_LOCALE:
        return environment_locale(environ)
    return normalize_locale(text) or DEFAULT_LOCALE


def core_locales_dir() -> Path:
    """Return the directory that holds the chassis's own catalogues."""
    return Path(__file__).resolve().parent.parent / "locales"


def project_domains(module_dirs: Iterable[Path]) -> list[tuple[str, Path]]:
    """Return the message domain of every package whose ``modules`` folder is in *module_dirs*.

    ``kdx init`` seeds ``<package>/modules`` beside ``<package>/locales/<package>.pot``: the
    package's name is the domain, and the template is what says that it has one.
    """
    found: dict[str, Path] = {}
    for package in (Path(directory).parent for directory in module_dirs):
        name, directory = package.name, package / "locales"
        if name and name != CORE_DOMAIN and (directory / f"{name}.pot").is_file():
            found.setdefault(name, directory)
    return list(found.items())


def build_i18n(configured: str | None, module_dirs: Iterable[Path] = ()) -> I18n:
    """Return the service with the locale resolved, the chassis' domain and the project's."""
    service = I18n(resolve_locale(configured))
    service.register(CORE_DOMAIN, core_locales_dir())
    for domain, directory in project_domains(module_dirs):
        service.register(domain, directory)
    return service
