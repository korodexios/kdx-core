"""An English text that remembers how it was made, so a person can be shown it in their language.

An error is written once, in English: that is what logs, ``--json`` and stderr carry. The same
error printed for the person at the terminal goes through the catalogue, which needs the sentence
without its values. ``said("{path} is a file", path=p)`` is the English string and keeps both.
"""

from __future__ import annotations


class Said(str):
    """The filled English text; ``template`` and ``fields`` are what a translation needs."""

    __slots__ = ("fields", "template")
    template: str
    fields: dict[str, str]


def said(template: str, /, **fields: object) -> Said:
    """Return *template* filled with *fields*; ``kdx locale extract`` collects the template."""
    values = {key: str(value) for key, value in fields.items()}
    text = Said(template.format(**values) if values else template)
    text.template, text.fields = template, values
    return text


__all__ = ["Said", "said"]
