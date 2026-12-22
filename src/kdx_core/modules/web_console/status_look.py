"""``kdx ui look --state-color waiting=#b45309 --bubbles error,waiting --bubble-style dot``.

The terminal twin of Settings, Look, States (and of its "Always show technical details"
switch): the colour of each status word, which states show as bubbles, number or dot. The
rules are the ones the browser and a hand-edited file meet in :mod:`kernel.ui_state_look`; this
file only turns flags into the ``settings`` change the preference store validates.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ...cli.render import tr
from ...constants import TAG_NOTE
from ...kernel.cli_contract import CliArgument, CliRequest
from ...kernel.i18n import N_
from ...kernel.ui_state_look import BUBBLE_STYLES

ACCENT_CONTRAST = 3.0  # WCAG 2 for UI parts and large text; the accent marks, it is not body text
TECHNICAL = {"always": "shown", "fold": None}
"""The flag's words, and what they store (folding is the default, so it stores nothing)."""
STATE_ARGS = (
    CliArgument(
        ("--state-color",),
        dest="state_color",
        metavar="STATE=COLOUR",
        help=N_(
            "Colour of a status word, like waiting=#b45309; several, comma-separated "
            "('waiting=none': the core's colour). Needs 3:1 on the theme you use."
        ),
    ),
    CliArgument(
        ("--bubbles",),
        dest="bubbles",
        metavar="STATES",
        help=N_(
            "Comma list of the states that show as bubbles: error, waiting, warning, "
            "running ('none': no bubbles at all)."
        ),
    ),
    CliArgument(
        ("--bubble-style",),
        dest="bubble_style",
        choices=BUBBLE_STYLES,
        help=N_("Bubbles show a number or a dot."),
    ),
    CliArgument(
        ("--states-reset",),
        dest="states_reset",
        action="store_true",
        help=N_("Forget your status colours, bubbles and style: back to the core's defaults."),
    ),
    CliArgument(
        ("--technical",),
        dest="technical",
        choices=tuple(TECHNICAL),
        help=N_("Technical fields: always open, or folded under 'Technical details'."),
    ),
)


def _words(value: Any) -> list[str]:
    return [word.strip().lower() for word in str(value or "").split(",") if word.strip()]


def _colours(text: str, colours: dict[str, str]) -> None:
    for pair in _words(text):
        state, sign, colour = pair.partition("=")  # the words are lower-cased by _words
        if not sign or not colour:
            raise ValueError(
                f"--state-color wants STATE=COLOUR, like waiting=#b45309, not {pair!r}"
            )
        if colour == "none":
            colours.pop(state, None)
        else:
            colours[state] = colour


def look_change(request: CliRequest, settings: Mapping[str, Any]) -> dict[str, Any]:
    """Return the ``settings`` change the state flags ask for (empty when none were given)."""
    change: dict[str, Any] = {}
    technical = request.option("technical")
    if technical:
        change["technical"] = TECHNICAL[str(technical)]
    asked = request.flag("states_reset")
    states: dict[str, Any] = {} if asked else dict(settings.get("states", {}))
    if request.option("state_color") is not None:
        colours = dict(states.get("colors", {}))
        _colours(str(request.option("state_color")), colours)
        states["colors"], asked = colours, True
    if request.option("bubbles") is not None:
        chosen = request.option("bubbles")
        states["bubbles"] = [] if str(chosen).strip().lower() == "none" else _words(chosen)
        asked = True
    if request.option("bubble_style") is not None:
        states["bubble_style"], asked = str(request.option("bubble_style")), True
    if asked:
        change["states"] = states or None
    return change


def look_view(settings: Mapping[str, Any]) -> dict[str, Any]:
    """Return the state part of ``kdx ui look``'s answer."""
    return {
        "states": dict(settings.get("states", {})),
        "technical": "always" if settings.get("technical") == "shown" else "fold",
    }


def accent_note(ratios: Mapping[str, float]) -> str:
    """Return a note naming the themes the accent is hard to see on (empty when it is fine)."""
    weak = [f"{name} {ratio}:1" for name, ratio in ratios.items() if ratio < ACCENT_CONTRAST]
    if not weak:
        return ""
    return tr(
        "{note} the accent is hard to see on: {themes} (3:1 is needed).",
        note=TAG_NOTE,
        themes=", ".join(weak),
    )
