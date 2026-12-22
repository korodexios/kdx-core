"""Names of wiki pages: what a slug and a language may look like, and which file they mean.

Both end up in a file name, and both arrive over the control plane, so neither may hold a
separator: a page never lands outside its wiki.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Final

TYPE_DIRS: Final[dict[str, str]] = {
    "source": "sources",
    "entity": "entities",
    "concept": "concepts",
    "synthesis": "synthesis",
    "decision": "decisions",
    "guide": "guides",
}
"""Page types and their folders: the LLM-wiki four plus two a software project needs."""
SLUG_PART: Final[re.Pattern[str]] = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
LANGUAGE: Final[re.Pattern[str]] = re.compile(r"^[a-z]{2,3}(_[A-Z]{2})?$")


def valid_slug(slug: str) -> bool:
    """Return True for 'deploy' or 'ops/deploy': lower-case parts, '-' and '_' allowed."""
    parts = str(slug).strip("/").split("/")
    return bool(parts) and len(parts) <= 3 and all(SLUG_PART.fullmatch(part) for part in parts)


def page_path(
    directory: Path, slug: str, language: str, default_language: str, page_type: str = ""
) -> Path:
    """Return where page *slug* lives: in its type's folder, suffixed unless default language.

    ``deploy`` in the default language is ``deploy.md`` - the name ``[[deploy]]`` resolves to
    in any LLM-wiki or Obsidian tool; its Slovak version is ``deploy.sk.md``.
    """
    relative = slug
    folder = TYPE_DIRS.get(page_type)
    if folder and "/" not in slug:
        relative = f"{folder}/{slug}"
    if not LANGUAGE.fullmatch(language) and language != default_language:
        raise ValueError(f"{language!r} is not a language code such as en, sk or pt_BR")
    suffix = "" if language == default_language else f".{language}"
    return directory / f"{relative}{suffix}.md"


def split_name(relative: Path, default_language: str) -> tuple[str, str, str]:
    """Return (slug, wikilink name, language) of the page file *relative* to its wiki."""
    stem = relative.name[: -len(".md")]
    head, dot, tail = stem.rpartition(".")
    is_language = bool(dot) and bool(LANGUAGE.fullmatch(tail))
    language = tail if is_language else default_language
    name = head if is_language else stem
    slug = "/".join([*relative.parent.parts, name]) if relative.parent.parts else name
    return slug, name, language
