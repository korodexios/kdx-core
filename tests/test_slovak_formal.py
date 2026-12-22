"""Slovak speaks to the person formally (vy), in the terminal and in the browser."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[1] / "src" / "kdx_core"
CATALOGUES = (
    SOURCE / "locales" / "sk" / "kdx.po",
    SOURCE / "modules" / "web_console" / "locales" / "sk" / "kdx-web.po",
    Path(__file__).resolve().parent / "fixtures" / "tickets" / "locales" / "sk" / "tickets.po",
)
# the informal (ty) forms a translation reached for so far; their formal twins end in -te / váš
INFORMAL = [
    "spusti",
    "pridaj",
    "pozri",
    "otvor",
    "vlož",
    "klikni",
    "zapni",
    "nastav",
    "zadaj",
    "použi",
    "skontroluj",
    "sleduj",
    "daj",
    "vyber",
    "potiahni",
    "zaostri",
    "napíš",
    "nainštaluj",
    "prepni",
    "zastav",
    "zapíš",
    "píš",
    "nájdi",
    "zvoľ",
    "tvoj",
    "tvoja",
    "tvoje",
    "chceš",
    "budeš",
    "uvidíš",
    "odovzdaj",
    "nahraď",
]
# pronouns of ty in every case
PRONOUNS = ["ty", "teba", "tebe", "tebou", "ťa", "ti", r"tvoj\w*"]
# a present-tense verb said to one person ends in -š (zastavíš, nepomenuješ, máš); these do not
NOT_A_VERB = {"váš", "náš", "príliš", "kôš", "Váš", "Náš"}
WORD = re.compile(r"\b(" + "|".join(INFORMAL + PRONOUNS) + r")\b", re.IGNORECASE)
SECOND_SINGULAR = re.compile(r"\b\w+š\b")


def _informal(text: str) -> bool:
    if WORD.search(text):
        return True
    return any(word not in NOT_A_VERB for word in SECOND_SINGULAR.findall(text))


def _translations(path: Path) -> list[str]:
    return re.findall(r'^msgstr "(.*)"$', path.read_text(encoding="utf-8"), re.MULTILINE)


@pytest.mark.parametrize("path", CATALOGUES, ids=lambda path: path.name)
def test_slovak_addresses_the_person_formally(path: Path) -> None:
    informal = [text for text in _translations(path) if _informal(text)]
    assert informal == []


def test_the_rule_catches_verb_endings_and_pronouns_but_not_vas() -> None:
    assert _informal("(zastavíš ich Ctrl+C)")
    assert _informal("kým nestlačíš Ctrl-C")
    assert _informal("pre teba dostupný")
    assert _informal("[ty sám]")
    assert _informal("odovzdaj ho súkromne")
    assert not _informal("Váš token je príliš krátky; prečítajte si text")
