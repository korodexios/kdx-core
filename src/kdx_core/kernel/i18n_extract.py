"""Find the translatable strings in Python source and keep gettext files in step.

A string is translatable when it is user-facing text the chassis writes itself:

- ``translate("...")`` and ``_t(request, "...")`` calls, and ``said("...")``, the text of an error
  that is shown translated on stdout;
- both sentences of ``translate_plural("...", "...", n)`` and ``ntr("...", "...", n)``;
- ``help="..."`` of ``CliCommand`` and ``CliArgument``;
- section titles, key labels, and table headers handed to ``print_section``,
  ``print_key_values``, and ``print_table``;
- whole static messages handed to ``write_line`` and ``write_status``, with or without a
  leading status tag;
- the visible texts of a ``[ui]`` table in ``kdx_module.toml`` (titles, help, headings, labels,
  empty texts, static text, string columns) when it says ``i18n = "<the domain>"``.

Command and flag names, JSON, logs, and dynamic text are not found, by design: they are
never translated.
"""

from __future__ import annotations

import ast
import tomllib
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final

from .i18n import CORE_DOMAIN, PoEntry, parse_po, placeholders
from .plurals import filled, forms
from .po_write import answer_strings, entry_lines, header_lines, refusal

PLACEHOLDER_VALUES: Final[tuple[str, ...]] = (
    "(empty)",
    "(none)",
    "(free)",
    "(not running)",
    "(none: defaults only)",
)
"""Values a report shows for "nothing here"; the renderer translates exactly these."""
DATA_LABELS: Final[tuple[str, ...]] = (
    "config_file",
    "local_config_file",
    "env_file",
    "state_dir",
    "log_dir",
    "data_dir",
    "durable_dir",
    "lock_file",
    "locks_dir",
    "builtin_modules_dir",
    "extra_module_dirs",
    "logger",
    "handlers",
    "color",
    "log_file",
    "installed",
    "received",
    "count",
    "clean_stop",
    "reload_count",
    "reload_enabled",
    "reload_requested",
    "reload_signals",
    "shutdown_requested",
)
"""Keys of data a report prints as labels ('kdx doctor': paths, logging, signals)."""
FIXED_WORDS: Final[tuple[str, ...]] = ("yes", "no", "(empty)")
"""Words every domain's catalogue carries."""
CORE_WORDS: Final[tuple[str, ...]] = (*FIXED_WORDS, *PLACEHOLDER_VALUES[1:], *DATA_LABELS)
"""What the chassis' own catalogue adds: report placeholders and data labels."""
"""Words the renderer prints by itself for booleans and empty collections."""

_TRANSLATE_CALLS: Final[frozenset[str]] = frozenset({"translate", "_t", "tr", "N_", "said"})
_PLURAL_CALLS: Final[frozenset[str]] = frozenset({"translate_plural", "ntr"})
_MESSAGE_CALLS: Final[frozenset[str]] = frozenset({"write_line", "write_status"})
_HELP_OWNERS: Final[frozenset[str]] = frozenset({"CliCommand", "CliArgument"})
_UX_CALLS: Final[frozenset[str]] = frozenset({"status", "note", "error", "heading", "confirm"})
"""Methods of the interactive layer (`ux.note("...")`) whose first argument is user text."""


@dataclass(frozen=True, slots=True)
class Found:
    """One source string and where it was first seen."""

    message: str
    where: str
    plural: str = ""


class Messages(dict[str, str]):
    """``{message: first file seen in}``; ``plurals`` holds the plural of a counted sentence."""

    def __init__(self) -> None:
        super().__init__()
        self.plurals: dict[str, str] = {}


def _name(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _text(node: ast.expr | None) -> str:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else ""


def _static_message(node: ast.expr | None) -> str:
    """Return the text of a constant or of an f-string whose only fields are TAG_* names."""
    if isinstance(node, ast.Constant):
        return _text(node).strip()
    if not isinstance(node, ast.JoinedStr):
        return ""
    parts: list[str] = []
    for item in node.values:
        if isinstance(item, ast.Constant):
            parts.append(str(item.value))
        elif isinstance(item, ast.FormattedValue) and _name(item.value).startswith("TAG_"):
            continue
        else:
            return ""
    return "".join(parts).strip()


def _first_strings(call: ast.Call) -> Iterator[ast.expr]:
    name = _name(call.func)
    args = call.args
    if name in _TRANSLATE_CALLS:
        yield from (args[1:2] if name == "_t" else args[:1])
    elif name == "print_section" or name in _MESSAGE_CALLS or name in _PLURAL_CALLS:
        yield from args[:1]
    elif name == "print_key_values":
        for arg in args[:1]:
            for node in ast.walk(arg):
                if isinstance(node, ast.Tuple) and len(node.elts) == 2:
                    yield node.elts[0]
    elif name == "print_table":
        for keyword in call.keywords:
            if keyword.arg == "headers" and isinstance(keyword.value, (ast.Tuple, ast.List)):
                yield from keyword.value.elts
        for arg in args[1:2]:  # headers given positionally
            if isinstance(arg, (ast.Tuple, ast.List)):
                yield from arg.elts
    elif name == "add_argument":
        for keyword in call.keywords:
            if keyword.arg == "help":
                yield keyword.value
    elif (
        name in _UX_CALLS
        and isinstance(call.func, ast.Attribute)
        and (_name(call.func.value) in ("ux", "_ux"))
    ):
        yield from args[:1]
    if name == "ConfigField":
        for keyword in call.keywords:
            if keyword.arg in ("label", "description"):
                yield keyword.value
    if name in _HELP_OWNERS:
        for keyword in call.keywords:
            if keyword.arg == "help":
                yield keyword.value


def scan_source(source: str, label: str) -> list[Found]:
    """Return the translatable strings of one module's *source*, in order of appearance."""
    tree = ast.parse(source)
    found: list[Found] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = _name(node.func)
        for expr in _first_strings(node):
            if name in _MESSAGE_CALLS or name in _UX_CALLS or isinstance(expr, ast.JoinedStr):
                message = _static_message(expr)
            else:
                message = _text(expr)
            if message and not message.isspace():
                plural = _text(node.args[1]) if name in _PLURAL_CALLS and node.args[1:] else ""
                where = f"{label}:{getattr(expr, 'lineno', node.lineno)}"
                found.append(Found(message, where, plural))
    found.sort(key=lambda item: (item.where.rpartition(":")[0], int(item.where.rpartition(":")[2])))
    return found


def scan_tree(root: Path, extra: Iterable[str] | None = None, *, domain: str = "") -> Messages:
    """Return {message: first file seen in} for every ``.py`` file below *root*.

    *extra* defaults to the words every catalogue carries, plus, for the chassis' own
    domain, the report placeholders and data labels a project never needs.
    """
    if extra is None:
        extra = CORE_WORDS if domain == CORE_DOMAIN else FIXED_WORDS
    messages = Messages()
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        label = path.relative_to(root).as_posix()
        try:
            found = scan_source(path.read_text(encoding="utf-8"), label)
        except (OSError, UnicodeDecodeError, SyntaxError):
            continue
        for item in found:
            messages.setdefault(item.message, label)  # file only: a moved line is no diff
            if item.plural:
                messages.plurals.setdefault(item.message, item.plural)
    for path in sorted(root.rglob("kdx_module.toml")):
        label = path.relative_to(root).as_posix()
        for message in scan_ui_table(path, domain or CORE_DOMAIN):
            messages.setdefault(message, label)
    for word in extra:
        messages.setdefault(word, "renderer")
    return messages


UI_TEXT_KEYS: Final[frozenset[str]] = frozenset(
    {"title", "help", "heading", "label", "empty", "text"}
)
"""The keys of a ``[ui]`` table whose values the manifest translates."""


def _said_by_action(action: dict[str, object]) -> list[str]:
    """Return the question of an action and what it says when done: a text, or one per result."""
    done = action.get("done")
    said = [action.get("ask"), *(done.values() if isinstance(done, dict) else [done])]
    return [text.strip() for text in said if isinstance(text, str) and text.strip()]


def scan_ui_table(path: Path, domain: str) -> list[str]:
    """Return the visible texts of *path*'s ``[ui]`` table when it names *domain*."""
    try:
        ui = tomllib.loads(path.read_text(encoding="utf-8")).get("ui")
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return []
    if not isinstance(ui, dict) or str(ui.get("i18n") or "") != domain:
        return []
    found: list[str] = []

    def walk(node: object, key: str = "") -> None:
        if isinstance(node, dict):
            for name, value in node.items():
                walk(value, str(name))
        elif isinstance(node, list):
            for item in node:
                if key == "actions" and isinstance(item, dict):
                    found.extend(_said_by_action(item))
                walk(item, "label" if key == "columns" else "")
        elif isinstance(node, str) and key in UI_TEXT_KEYS and node.strip():
            found.append(node.strip())

    walk(ui)
    return found


def render_pot(domain: str, messages: dict[str, str]) -> str:
    """Return the template text for *messages*, sorted so a diff stays small."""
    lines = [
        f"# Translatable strings of the {domain} domain.",
        f"# Copy to <locale>/{domain}.po and fill in the msgstr lines.",
        'msgid ""',
        'msgstr ""',
        '"Content-Type: text/plain; charset=UTF-8\\n"',
        "",
    ]
    plurals = messages.plurals if isinstance(messages, Messages) else {}
    for message in sorted(messages):
        source = PoEntry(message, "", plural=plurals.get(message, ""))
        lines += [f"#: {messages[message]}", *entry_lines(source, (), 2)]
    return "\n".join(lines)


@dataclass(frozen=True, slots=True)
class TodoItem:
    """One string a translator still has to handle."""

    msgid: str
    where: str
    placeholders: tuple[str, ...]
    current: str | list[str]
    fuzzy: bool
    plural: str = ""
    forms: int = 0

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-friendly view."""
        counted = {"plural": self.plural, "forms": self.forms} if self.plural else {}
        return {
            "msgid": self.msgid,
            **counted,
            "where": self.where,
            "placeholders": list(self.placeholders),
            "current": self.current,
            "fuzzy": self.fuzzy,
        }


def new_po(domain: str, locale: str, template: str) -> str:
    """Return an empty translation of *domain* for *locale*, built from the *template*."""
    return compose_po(domain, locale, template, "", {})[0]


def todo_items(template: str, translation: str, locale: str = "") -> list[TodoItem]:
    """Return the template strings *translation* has not translated (or left fuzzy)."""
    have = {entry.msgid: entry for entry in parse_po(translation)}
    items: list[TodoItem] = []
    for entry in parse_po(template):
        done = have.get(entry.msgid)
        if done is not None and not done.fuzzy and filled(entry, done, locale):
            continue
        now = done if done is not None else entry
        items.append(
            TodoItem(
                msgid=entry.msgid,
                where=entry.where,
                placeholders=tuple(sorted(placeholders(entry.plural or entry.msgid))),
                current=list(now.forms) if entry.plural else now.msgstr,
                fuzzy=bool(done and done.fuzzy),
                plural=entry.plural,
                forms=forms(locale) if entry.plural else 0,
            )
        )
    return items


def compose_po(
    domain: str,
    locale: str,
    template: str,
    translation: str,
    updates: Mapping[str, object],
) -> tuple[str, dict[str, object], dict[str, str]]:
    """Return (new text, applied, rejected-with-reason) after merging *updates*.

    The file is rebuilt in template order with ``msgmerge`` semantics: a string that is
    still in the template keeps its translation and fuzzy flag; a translated string that
    left the template is kept as an obsolete ``#~`` entry (``kdx locale tidy`` prunes
    them, and the string coming back revives its translation); readers and
    ``kdx locale check`` ignore obsolete entries. An update is rejected when its string
    is not in the template, is empty, or names different ``{fields}`` than its source; a
    counted sentence takes a list with every form of the language.
    """
    wanted = {entry.msgid: entry for entry in parse_po(template)}
    have = {entry.msgid: entry for entry in parse_po(translation)}
    old = {entry.msgid: entry for entry in _obsolete(translation)}
    for gone, earlier in old.items():
        if gone in wanted and gone not in have:
            have[gone] = replace(earlier, fuzzy=True)  # revived: confirm it
    problems = {msgid: refusal(wanted.get(msgid), new, locale) for msgid, new in updates.items()}
    rejected = {msgid: reason for msgid, reason in problems.items() if reason}
    applied = {msgid: new for msgid, new in updates.items() if msgid not in rejected}
    count, lines = forms(locale), header_lines(domain, locale)
    for msgid, entry in wanted.items():
        previous = have.get(msgid, entry)
        if previous.plural != entry.plural:
            previous = entry
        fresh = msgid in applied
        strings = answer_strings(applied[msgid]) if fresh else previous.strings
        flag = ["#, fuzzy"] if previous.fuzzy and not fresh else []
        lines += [f"#: {entry.where}", *flag, *entry_lines(entry, strings, count)]
    kept = {msgid: entry for msgid, entry in {**old, **have}.items() if msgid not in wanted}
    for msgid in sorted(kept):
        if any(kept[msgid].strings):
            lines += entry_lines(kept[msgid], kept[msgid].strings, count, "#~ ")
    return "\n".join(lines), applied, rejected


def _obsolete(text: str) -> list[PoEntry]:
    body = "\n".join(line[2:].lstrip() for line in text.splitlines() if line.startswith("#~"))
    return [entry for entry in parse_po(body) if any(entry.strings)]


def parse_obsolete(text: str) -> dict[str, str]:
    """Return {msgid: msgstr} for the obsolete (``#~``) entries of gettext *text*."""
    return {entry.msgid: entry.strings[0] for entry in _obsolete(text)}


def tidy_po(text: str) -> tuple[str, int]:
    """Return *text* without its obsolete entries, and how many were removed."""
    removed = len(parse_obsolete(text))
    kept = [line for line in text.splitlines() if not line.startswith("#~")]
    return "\n".join(kept).rstrip("\n") + "\n", removed
