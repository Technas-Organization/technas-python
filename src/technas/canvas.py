"""``technas.canvas``: draw the screen of a video call from your code. You describe it, Technas draws it.

    from technas.bot import Bot, CallKeys, Channel, Context, Keypad, Say
    from technas.canvas import ExamQuestion, Shown

    bot: Bot = Bot("examen", channels=[Channel.TECHNAS_CHAT])
    bot.keypad(Keypad(max_keys=1))
    bot.call_show()

    @bot.on_call_keys
    def answer(entry: CallKeys, ctx: Context) -> Say:
        question: ExamQuestion = ExamQuestion(number=3, total=10, text="Quelle est la capitale du Togo ?",
                                              choices=["Lomé", "Accra", "Cotonou"], shown=Shown.TEXT,
                                              seconds=20, elapsed=34)
        return Say("Question 3. Quelle est la capitale du Togo ?").show(question)

Three levels, from the simplest to the freest:

1. the templates of Technas, nothing to draw: ``ExamQuestion(…)`` and ``ExamPanel(…)``;
2. a ``Canvas``: you place ``Text``, ``Box``, ``Circle``, ``Image``, ``Clock`` and ``Bar`` yourself;
3. an image you made: ``Say("…").show("https://…")``, as before.

``Say("…").show(…)`` takes any of the three. Technas draws a canvas with its own fonts (the same picture whether the
bot is written in Python or in Node) and shows it in the video of the call, in place of the face of the assistant.
A ``Clock`` and a ``Bar`` then move at Technas, second by second: your code is not called again, and sends no other
image. Time starts when the picture arrives in the call.

    from technas.canvas import Align, Bar, Box, Canvas, Circle, Clock, Text, Weight

    def my_screen() -> Canvas:
        return Canvas(720, 720, background="#0F1B2D", items=[
            Text("Question 3 sur 10", x=36, y=30, size=34, color="#F2B441", weight=Weight.BOLD),
            Clock.elapsed(start=34, x=684, y=34, size=26, color="#9FB3CC", align=Align.RIGHT),
            Box(x=36, y=240, width=648, height=94, color="#1B2B45", radius=20),
            Circle(x=86, y=287, radius=31, color="#F2B441"),
            Text("1", x=86, y=268, size=38, color="#0F1B2D", weight=Weight.BOLD, align=Align.CENTER),
            Text("Lomé", x=140, y=270, size=34, width=520),
            Clock.remaining(20, x=36, y=610, size=44, color="#F2B441", alert_below=7, alert_color="#F26D5B"),
            Bar.remaining(20, x=36, y=668, width=648, height=22, color="#F2B441", track="#1B2B45", radius=11,
                          alert_below=7, alert_color="#F26D5B"),
        ])

Positions and sizes are whole numbers, in points of the canvas, from its top left corner. Colors are ``"#RRGGBB"``.
Everything else is an object or a constant (``Align``, ``Weight``, ``Fit``, ``ClockFormat``, ``Shown``): never a dict,
never a free string. Technas has the fonts, this module has none: it cannot measure a text. Give a text a ``width``,
``max_lines`` and ``min_size``, and Technas cuts it at the words, shrinks it down to ``min_size``, then ends it with
« … ». Never put two texts side by side on one line by guessing a width.

The templates are written here with the canvas itself: ``ExamQuestion(…).canvas()`` returns the ``Canvas`` it draws.
Read it, copy it, change a color, add your logo, and show yours.

Everything is checked when it is built: a ``ReplyError`` says what to write. A canvas is shown only where
``can_show`` is true (a video call on Technas Chat), for a bot with ``bot.call_show()``.

This module uses the standard library only: it travels with the bot.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, ClassVar, Dict, List, Optional, Sequence, Tuple, Union

from . import bot as _bot
from .bot import MAX_SHOW_URL, ReplyError

__all__ = ["Canvas", "Text", "Box", "Circle", "Image", "Clock", "Bar", "Align", "Weight", "Fit", "ClockFormat", "Shown",
           "ExamQuestion", "ExamPanel", "ExamStyle", "ExamLabels", "Item", "ReplyError",
           "MIN_CANVAS_SIDE", "MAX_CANVAS_SIDE", "MIN_CANVAS_ITEMS", "MAX_CANVAS_ITEMS", "MAX_CANVAS_IMAGES", "MAX_CANVAS_MOVING",
           "MAX_CANVAS_BYTES", "MAX_CANVAS_TEXT", "MIN_TEXT_SIZE", "MAX_TEXT_SIZE", "MAX_TEXT_LINES", "MIN_CIRCLE_RADIUS", "MAX_RADIUS",
           "MIN_CLOCK_SECONDS", "MAX_CLOCK_SECONDS", "MAX_CLOCK_START", "MIN_EXAM_CHOICES", "MAX_EXAM_CHOICES",
           "MAX_EXAM_NUMBER", "MAX_PANEL_LINES", "EXAM_ALERT_BELOW"]

#: A side of a canvas, in points: an even number from ``MIN_CANVAS_SIDE`` to ``MAX_CANVAS_SIDE``.
MIN_CANVAS_SIDE, MAX_CANVAS_SIDE = 240, 720
#: What a canvas holds at most: objects, images among them, and objects that move (clocks and bars).
MIN_CANVAS_ITEMS, MAX_CANVAS_ITEMS, MAX_CANVAS_IMAGES, MAX_CANVAS_MOVING = 1, 80, 4, 6
#: The whole description of a canvas, written as compact JSON in UTF-8, holds in this many bytes.
MAX_CANVAS_BYTES = 16_000
#: Characters of one ``Text``.
MAX_CANVAS_TEXT = 300
#: The size of a text, in points; and the lines a ``Text`` with a ``width`` may take.
MIN_TEXT_SIZE, MAX_TEXT_SIZE, MAX_TEXT_LINES = 10, 200, 12
#: The longest radius: of a ``Circle``, and of the corners of a ``Box``, an ``Image`` or a ``Bar``.
#: The corners of a Box, an Image and a Bar go from 0 to MAX_RADIUS; a circle has a radius of MIN_CIRCLE_RADIUS at least.
MIN_CIRCLE_RADIUS, MAX_RADIUS = 1, 360
#: Seconds a clock counts down from and a bar lasts; ``start`` and ``elapsed`` go from 0 to ``MAX_CLOCK_START``.
MIN_CLOCK_SECONDS, MAX_CLOCK_SECONDS, MAX_CLOCK_START = 1, 3600, 35_999
#: The answers of an ``ExamQuestion``: one key each, from 1.
MIN_EXAM_CHOICES, MAX_EXAM_CHOICES = 2, 4
#: The highest ``number`` and ``total`` of an ``ExamQuestion``, and the lines of an ``ExamPanel``.
MAX_EXAM_NUMBER, MAX_PANEL_LINES = 999, 6
#: Under this many seconds left, the clock and the bar of an ``ExamQuestion`` take the color ``ExamStyle.alert``.
EXAM_ALERT_BELOW = 7


class Align(_bot._Constant):
    """Where ``x`` is in a ``Text`` or a ``Clock``: its left edge, its center or its right edge."""

    LEFT = "gauche"
    CENTER = "centre"
    RIGHT = "droite"


class Weight(_bot._Constant):
    """How heavy a text is: Inter Regular, Inter SemiBold or Inter ExtraBold."""

    REGULAR = "normal"
    SEMIBOLD = "demi"
    BOLD = "gras"


class Fit(_bot._Constant):
    """How an ``Image`` fills its frame. ``CONTAIN``: the whole image, with margins. ``COVER``: the whole frame, cut."""

    CONTAIN = "contenir"
    COVER = "couvrir"


class ClockFormat(_bot._Constant):
    """What a ``Clock`` writes. ``MINUTES``: ``00:05``. ``SECONDS``: ``5 s``, Technas draws the unit next to the
    number. ``NUMBER``: ``5``, the number alone."""

    MINUTES = "mm:ss"
    SECONDS = "s"
    NUMBER = "n"


class Shown(_bot._Constant):
    """What an ``ExamQuestion`` shows of the question.

    ``TEXT``: the question and each answer with its key. ``LISTEN``: « Écoute attentivement » and the keys, nothing of
    what is said is written. ``PICTURE``: a picture and the keys.
    """

    TEXT = "texte"
    LISTEN = "ecoute"
    PICTURE = "photo"


class _Moves(_bot._Constant):
    """Which way a clock or a bar goes, as Technas reads it."""

    DOWN = "descend"
    UP = "monte"


_COLOR = re.compile(r"#[0-9A-Fa-f]{6}")


def _named(kind: Any) -> str:
    names = [f"{kind.__name__}.{one.name}" for one in kind]
    return ", ".join(names[:-1]) + " or " + names[-1]


def _whole(value: Any, what: str, low: int, high: int, example: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ReplyError(f"{what}: a whole number from {low} to {high}, received {value!r}. E.g. {example}.")
    return value


def _point(value: Any, what: str, example: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ReplyError(f"{what}: a whole number of points from the top left corner of the canvas, received "
                         f"{value!r}. E.g. {example}.")
    return value


def _color(value: Any, what: str) -> str:
    if not isinstance(value, str) or not _COLOR.fullmatch(value):
        raise ReplyError(f"{what}: a color is \"#RRGGBB\", six hexadecimal digits after the #, e.g. \"#F2B441\", "
                         f"received {value!r}.")
    return value.upper()


def _constant(value: Any, kind: Any, what: str) -> Any:
    if not isinstance(value, kind):
        raise ReplyError(f"{what}: {_named(kind)}, received {value!r}. A constant, never a free string.")
    return value


def _words(value: Any, what: str, example: str) -> str:
    if not isinstance(value, str):
        raise ReplyError(f"{what}: a str, received {value!r}. E.g. {example}.")
    if not value.strip():
        raise ReplyError(f"{what}: a text that is not empty. E.g. {example}.")
    if len(value) > MAX_CANVAS_TEXT:
        raise ReplyError(f"{what}: the text has {len(value)} characters, {MAX_CANVAS_TEXT} at most. Shorten it, or "
                         "write it in two Text.")
    return value


def _alert(below: Any, color: Any, what: str) -> Tuple[Optional[int], Optional[str]]:
    if below is None and color is None:
        return None, None
    if below is None or color is None:
        raise ReplyError(f"{what}: alert_below and alert_color go together, e.g. alert_below=7, "
                         "alert_color=\"#F26D5B\". Leave both out for no alert.")
    return (_whole(below, f"{what}, alert_below", MIN_CLOCK_SECONDS, MAX_CLOCK_SECONDS, "alert_below=7"),
            _color(color, f"{what}, alert_color"))


def _alert_wire(below: Optional[int], color: Optional[str]) -> Dict[str, Any]:
    return {} if below is None else {"alerte": {"sous": below, "couleur": color}}


@dataclass(frozen=True)
class Text:
    """A text. ``x`` is its left edge, its center or its right edge (``align``); ``y`` is the top of its first line.

        Text("Question 3 sur 10", x=36, y=30, size=34, color="#F2B441", weight=Weight.BOLD)
        Text("Quelle est la capitale du Togo ?", x=36, y=96, size=38, width=648, max_lines=3, min_size=24)

    ``size``: ``MIN_TEXT_SIZE`` to ``MAX_TEXT_SIZE`` points. ``width``: the room the text has, in points. With it,
    Technas cuts the text at the words over ``max_lines`` lines (1 to ``MAX_TEXT_LINES``), shrinks it down to
    ``min_size`` when it does not fit, then ends it with « … ». Without ``width`` the text is one line, as long as it
    is. ``MAX_CANVAS_TEXT`` characters at most.
    """

    text: str
    x: int
    y: int
    size: int = 32
    color: str = "#FFFFFF"
    weight: Weight = Weight.SEMIBOLD
    align: Align = Align.LEFT
    width: Optional[int] = None
    max_lines: int = 1
    min_size: Optional[int] = None

    def __post_init__(self) -> None:
        example = "Text(\"Lomé\", x=140, y=270, size=34)"
        _words(self.text, "Text(text, …)", example)
        _point(self.x, "Text(…, x=…)", example)
        _point(self.y, "Text(…, y=…)", example)
        _whole(self.size, "Text(…, size=…)", MIN_TEXT_SIZE, MAX_TEXT_SIZE, "size=34")
        object.__setattr__(self, "color", _color(self.color, "Text(…, color=…)"))
        _constant(self.weight, Weight, "Text(…, weight=…)")
        _constant(self.align, Align, "Text(…, align=…)")
        _whole(self.max_lines, "Text(…, max_lines=…)", 1, MAX_TEXT_LINES, "max_lines=3")
        if self.width is None:
            if self.max_lines != 1 or self.min_size is not None:
                raise ReplyError("Text(…, max_lines=…, min_size=…): a text is cut into lines and shrunk inside a "
                                 "width. Give it one, e.g. Text(\"…\", x=36, y=96, width=648, max_lines=3, "
                                 "min_size=24).")
        else:
            _whole(self.width, "Text(…, width=…)", 1, MAX_CANVAS_SIDE, "width=648")
        if self.min_size is not None:
            _whole(self.min_size, "Text(…, min_size=…), which goes up to size", MIN_TEXT_SIZE, self.size, "min_size=24")

    def to_wire(self) -> Dict[str, Any]:
        """The text as Technas receives it. You never need to call it."""
        wire: Dict[str, Any] = {"type": "texte", "texte": self.text, "x": self.x, "y": self.y, "taille": self.size,
                                "couleur": self.color, "poids": self.weight.value, "ancre": self.align.value}
        if self.width is not None:
            wire["largeur"] = self.width
        wire["lignes"] = self.max_lines
        if self.min_size is not None:
            wire["taille_min"] = self.min_size
        return wire


@dataclass(frozen=True)
class Box:
    """A rectangle, with round corners or not. ``x`` and ``y`` are its top left corner.

        Box(x=36, y=240, width=648, height=94, color="#1B2B45", radius=20)
    """

    x: int
    y: int
    width: int
    height: int
    color: str
    radius: int = 0

    def __post_init__(self) -> None:
        example = "Box(x=36, y=240, width=648, height=94, color=\"#1B2B45\", radius=20)"
        _point(self.x, "Box(x=…)", example)
        _point(self.y, "Box(…, y=…)", example)
        _whole(self.width, "Box(…, width=…)", 1, MAX_CANVAS_SIDE, "width=648")
        _whole(self.height, "Box(…, height=…)", 1, MAX_CANVAS_SIDE, "height=94")
        object.__setattr__(self, "color", _color(self.color, "Box(…, color=…)"))
        _whole(self.radius, "Box(…, radius=…)", 0, MAX_RADIUS, "radius=20")

    def to_wire(self) -> Dict[str, Any]:
        """The rectangle as Technas receives it. You never need to call it."""
        return {"type": "boite", "x": self.x, "y": self.y, "largeur": self.width, "hauteur": self.height,
                "couleur": self.color, "rayon": self.radius}


@dataclass(frozen=True)
class Circle:
    """A disc. ``x`` and ``y`` are its center.

        Circle(x=86, y=287, radius=31, color="#F2B441")
    """

    x: int
    y: int
    radius: int
    color: str

    def __post_init__(self) -> None:
        example = "Circle(x=86, y=287, radius=31, color=\"#F2B441\")"
        _point(self.x, "Circle(x=…)", example)
        _point(self.y, "Circle(…, y=…)", example)
        _whole(self.radius, "Circle(…, radius=…)", MIN_CIRCLE_RADIUS, MAX_RADIUS, "radius=31")
        object.__setattr__(self, "color", _color(self.color, "Circle(…, color=…)"))

    def to_wire(self) -> Dict[str, Any]:
        """The disc as Technas receives it. You never need to call it."""
        return {"type": "cercle", "x": self.x, "y": self.y, "rayon": self.radius, "couleur": self.color}


@dataclass(frozen=True)
class Image:
    """An image read at a public ``https://`` address, drawn in this frame. ``x`` and ``y``: its top left corner.

        Image("https://example.com/horloge.png", x=36, y=92, width=648, height=364, fit=Fit.CONTAIN, radius=20)

    JPEG, PNG, WebP or GIF (its first image); the link ``ctx.media.put`` returns works. ``Fit.CONTAIN`` shows the
    whole image, ``Fit.COVER`` fills the frame and cuts what goes beyond. ``MAX_CANVAS_IMAGES`` images per canvas.
    An address Technas cannot read leaves its frame empty: the rest of the canvas is shown.
    """

    url: str
    x: int
    y: int
    width: int
    height: int
    fit: Fit = Fit.CONTAIN
    radius: int = 0

    def __post_init__(self) -> None:
        example = "Image(\"https://example.com/horloge.png\", x=36, y=92, width=648, height=364)"
        if not isinstance(self.url, str):
            raise ReplyError(f"Image(url, …): the url is a str, received {self.url!r}. E.g. {example}.")
        if not self.url.startswith("https://") or any(c.isspace() for c in self.url):
            raise ReplyError(f"Image(url, …): the image is read from an https:// address without spaces, e.g. {example}. "
                             "Upload it, then give its link (a signed link works, e.g. the one ctx.media.put returns).")
        if len(self.url) > MAX_SHOW_URL:
            raise ReplyError(f"Image(url, …): the address has {len(self.url):,} characters, {MAX_SHOW_URL:,} at most.")
        _point(self.x, "Image(…, x=…)", example)
        _point(self.y, "Image(…, y=…)", example)
        _whole(self.width, "Image(…, width=…)", 1, MAX_CANVAS_SIDE, "width=648")
        _whole(self.height, "Image(…, height=…)", 1, MAX_CANVAS_SIDE, "height=364")
        _constant(self.fit, Fit, "Image(…, fit=…)")
        _whole(self.radius, "Image(…, radius=…)", 0, MAX_RADIUS, "radius=20")

    def to_wire(self) -> Dict[str, Any]:
        """The image as Technas receives it. You never need to call it."""
        return {"type": "image", "url": str(self.url), "x": self.x, "y": self.y, "largeur": self.width,
                "hauteur": self.height, "ajustement": self.fit.value, "rayon": self.radius}


@dataclass(frozen=True)
class Clock:
    """A time that moves by itself in the call. Build it with ``Clock.remaining(…)`` or ``Clock.elapsed(…)``.

        Clock.remaining(20, x=36, y=610, size=44, color="#F2B441", alert_below=7, alert_color="#F26D5B")
        Clock.elapsed(start=34, x=684, y=34, size=26, color="#9FB3CC", align=Align.RIGHT)

    ``Clock.remaining(seconds)`` goes down to zero and stays there. ``Clock.elapsed(start)`` goes up from ``start``.
    Time starts when the picture arrives in the call; your code is not called again. ``format``:
    ``ClockFormat.MINUTES`` (``00:20``), ``ClockFormat.SECONDS`` (``20 s``) or ``ClockFormat.NUMBER`` (``20``). ``alert_below`` and ``alert_color``,
    together: under this many seconds, the clock takes this color. ``x`` and ``y`` are read as those of a ``Text``.
    A clock is always drawn over what does not move. ``MAX_CANVAS_MOVING`` clocks and bars per canvas.
    """

    seconds: int
    x: int
    y: int
    size: int = 32
    color: str = "#FFFFFF"
    weight: Weight = Weight.SEMIBOLD
    align: Align = Align.LEFT
    format: ClockFormat = ClockFormat.MINUTES
    alert_below: Optional[int] = None
    alert_color: Optional[str] = None
    #: False: the clock goes down to zero (``Clock.remaining``). True: it goes up (``Clock.elapsed``).
    rising: bool = False

    def __post_init__(self) -> None:
        if self.rising is True:
            name, example = "Clock.elapsed(start=…, …)", "Clock.elapsed(start=34, x=684, y=34)"
            _whole(self.seconds, "Clock.elapsed(start=…)", 0, MAX_CLOCK_START, "start=34")
        elif self.rising is False:
            name, example = "Clock.remaining(seconds, …)", "Clock.remaining(20, x=36, y=610)"
            _whole(self.seconds, "Clock.remaining(seconds, …)", MIN_CLOCK_SECONDS, MAX_CLOCK_SECONDS, "Clock.remaining(20, x=36, y=610)")
        else:
            raise ReplyError("A clock is built with Clock.remaining(20, x=36, y=610) or Clock.elapsed(start=34, x=684, y=34).")
        _point(self.x, f"{name}, x", example)
        _point(self.y, f"{name}, y", example)
        _whole(self.size, f"{name}, size", MIN_TEXT_SIZE, MAX_TEXT_SIZE, "size=44")
        object.__setattr__(self, "color", _color(self.color, f"{name}, color"))
        _constant(self.weight, Weight, f"{name}, weight")
        _constant(self.align, Align, f"{name}, align")
        _constant(self.format, ClockFormat, f"{name}, format")
        below, color = _alert(self.alert_below, self.alert_color, name)
        object.__setattr__(self, "alert_color", color)

    @classmethod
    def remaining(cls, seconds: int, *, x: int, y: int, size: int = 32, color: str = "#FFFFFF",
                  weight: Weight = Weight.SEMIBOLD, align: Align = Align.LEFT,
                  format: ClockFormat = ClockFormat.MINUTES, alert_below: Optional[int] = None,
                  alert_color: Optional[str] = None) -> "Clock":
        """The time that is left: from ``seconds`` (1 to ``MAX_CLOCK_SECONDS``) down to zero, where it stays."""
        return cls(seconds, x, y, size, color, weight, align, format, alert_below, alert_color, False)

    @classmethod
    def elapsed(cls, start: int = 0, *, x: int, y: int, size: int = 32, color: str = "#FFFFFF",
                weight: Weight = Weight.SEMIBOLD, align: Align = Align.LEFT,
                format: ClockFormat = ClockFormat.MINUTES, alert_below: Optional[int] = None,
                alert_color: Optional[str] = None) -> "Clock":
        """The time that passes: up from ``start`` seconds (0 to ``MAX_CLOCK_START``), e.g. since the exam began."""
        return cls(start, x, y, size, color, weight, align, format, alert_below, alert_color, True)

    def to_wire(self) -> Dict[str, Any]:
        """The clock as Technas receives it. You never need to call it."""
        return {"type": "horloge", "sens": (_Moves.UP if self.rising else _Moves.DOWN).value, "secondes": self.seconds,
                "x": self.x, "y": self.y, "taille": self.size, "couleur": self.color, "poids": self.weight.value,
                "ancre": self.align.value, "forme": self.format.value,
                **_alert_wire(self.alert_below, self.alert_color)}


@dataclass(frozen=True)
class Bar:
    """A bar of time that moves by itself in the call. Build it with ``Bar.remaining(…)`` or ``Bar.elapsed(…)``.

        Bar.remaining(20, x=36, y=668, width=648, height=22, color="#F2B441", track="#1B2B45", radius=11,
                      alert_below=7, alert_color="#F26D5B")

    ``Bar.remaining(seconds)`` is full and empties in ``seconds``; ``Bar.elapsed(seconds)`` is empty and fills in
    ``seconds`` (1 to ``MAX_CLOCK_SECONDS``). ``elapsed=``: the seconds already gone when the picture is shown (0 to
    ``MAX_CLOCK_START``; read as ``bar.spent``). ``color``: the bar; ``track``: what is behind it. ``alert_below``
    and ``alert_color``, together: under this many seconds left, the bar takes this color. ``x`` and ``y``: its top
    left corner. A bar is always drawn over what does not move.
    """

    seconds: int
    x: int
    y: int
    width: int
    height: int
    color: str
    track: str
    radius: int = 0
    #: The seconds already gone when the picture is shown: ``elapsed=`` of ``Bar.remaining`` and ``Bar.elapsed``.
    spent: int = 0
    alert_below: Optional[int] = None
    alert_color: Optional[str] = None
    #: False: the bar empties (``Bar.remaining``). True: it fills (``Bar.elapsed``).
    filling: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.filling, bool):
            raise ReplyError("A bar is built with Bar.remaining(20, x=36, y=668, width=648, height=22, "
                             "color=\"#F2B441\", track=\"#1B2B45\") or Bar.elapsed(…).")
        kind = "Bar.elapsed" if self.filling else "Bar.remaining"
        name = f"{kind}(seconds, …)"
        example = f"{kind}(20, x=36, y=668, width=648, height=22, color=\"#F2B441\", track=\"#1B2B45\")"
        _whole(self.seconds, name, MIN_CLOCK_SECONDS, MAX_CLOCK_SECONDS, example)
        _point(self.x, f"{name}, x", example)
        _point(self.y, f"{name}, y", example)
        _whole(self.width, f"{name}, width", 1, MAX_CANVAS_SIDE, "width=648")
        _whole(self.height, f"{name}, height", 1, MAX_CANVAS_SIDE, "height=22")
        object.__setattr__(self, "color", _color(self.color, f"{name}, color"))
        object.__setattr__(self, "track", _color(self.track, f"{name}, track"))
        _whole(self.radius, f"{name}, radius", 0, MAX_RADIUS, "radius=11")
        _whole(self.spent, f"{name}, elapsed", 0, MAX_CLOCK_START, "elapsed=7")
        below, color = _alert(self.alert_below, self.alert_color, name)
        object.__setattr__(self, "alert_color", color)

    @classmethod
    def remaining(cls, seconds: int, *, x: int, y: int, width: int, height: int, color: str, track: str,
                  radius: int = 0, elapsed: int = 0, alert_below: Optional[int] = None,
                  alert_color: Optional[str] = None) -> "Bar":
        """A full bar that empties in ``seconds``. ``elapsed``: the seconds already gone."""
        return cls(seconds, x, y, width, height, color, track, radius, elapsed, alert_below, alert_color, False)

    @classmethod
    def elapsed(cls, seconds: int, *, x: int, y: int, width: int, height: int, color: str, track: str,
                radius: int = 0, elapsed: int = 0, alert_below: Optional[int] = None,
                alert_color: Optional[str] = None) -> "Bar":
        """An empty bar that fills in ``seconds``. ``elapsed``: the seconds already gone."""
        return cls(seconds, x, y, width, height, color, track, radius, elapsed, alert_below, alert_color, True)

    def to_wire(self) -> Dict[str, Any]:
        """The bar as Technas receives it. You never need to call it."""
        return {"type": "barre", "sens": (_Moves.UP if self.filling else _Moves.DOWN).value, "secondes": self.seconds,
                "ecoule": self.spent, "x": self.x, "y": self.y, "largeur": self.width, "hauteur": self.height,
                "couleur": self.color, "fond": self.track, "rayon": self.radius,
                **_alert_wire(self.alert_below, self.alert_color)}


#: What a ``Canvas`` holds.
Item = Union[Text, Box, Circle, Image, Clock, Bar]
_ITEMS = (Text, Box, Circle, Image, Clock, Bar)


@dataclass(frozen=True)
class Canvas:
    """The screen of a video call: a background and objects, drawn in the order of the list.

        Canvas(720, 720, background="#0F1B2D", items=[
            Text("Question 3 sur 10", x=36, y=30, size=34, color="#F2B441", weight=Weight.BOLD),
            Clock.remaining(20, x=36, y=610, size=44, color="#F2B441"),
        ])

    ``width`` and ``height``: even numbers from ``MIN_CANVAS_SIDE`` to ``MAX_CANVAS_SIDE`` points. ``items``: a list
    of ``Text``, ``Box``, ``Circle``, ``Image``, ``Clock`` and ``Bar``; ``MIN_CANVAS_ITEMS`` at least, ``MAX_CANVAS_ITEMS`` at most, of which
    ``MAX_CANVAS_IMAGES`` images and ``MAX_CANVAS_MOVING`` clocks and bars. What comes later in the list is drawn over
    what comes before; clocks and bars are always drawn over the rest. The ``x`` of each object is inside the
    width, its ``y`` inside the height. The whole description holds in ``MAX_CANVAS_BYTES`` bytes.

    Show it with ``Say("…").show(canvas)``, in a call where ``can_show`` is true.
    """

    width: int = 720
    height: int = 720
    background: str = "#000000"
    items: Sequence[Item] = ()

    def __post_init__(self) -> None:
        for name, side in (("width", self.width), ("height", self.height)):
            if (isinstance(side, bool) or not isinstance(side, int) or not MIN_CANVAS_SIDE <= side <= MAX_CANVAS_SIDE
                    or side % 2):
                raise ReplyError(f"Canvas({name}=…): an even number of points from {MIN_CANVAS_SIDE} to "
                                 f"{MAX_CANVAS_SIDE}, received {side!r}. E.g. Canvas(720, 720, background=\"#0F1B2D\", "
                                 "items=[…]).")
        object.__setattr__(self, "background", _color(self.background, "Canvas(…, background=…)"))
        if isinstance(self.items, (str, bytes, dict)) or not isinstance(self.items, (list, tuple)):
            raise ReplyError("Canvas(…, items=…): a list of Text, Box, Circle, Image, Clock and Bar, e.g. "
                             "items=[Text(\"Bonjour\", x=36, y=30)], received "
                             f"{_bot._kind(self.items)}.")
        items = tuple(self.items)
        object.__setattr__(self, "items", items)
        for place, item in enumerate(items, 1):
            if not isinstance(item, _ITEMS):
                raise ReplyError(f"Canvas(…, items=…): the object number {place} is {_bot._kind(item)}. A canvas holds "
                                 "Text, Box, Circle, Image, Clock and Bar objects, never a dict nor a string: "
                                 "Text(\"Bonjour\", x=36, y=30).")
            if not 0 <= item.x <= self.width or not 0 <= item.y <= self.height:
                raise ReplyError(f"Canvas(…, items=…): the object number {place} ({type(item).__name__}) is at "
                                 f"x={item.x}, y={item.y}, outside the canvas. x goes from 0 to {self.width}, y from 0 "
                                 f"to {self.height}.")
        if len(items) < MIN_CANVAS_ITEMS:
            raise ReplyError("Canvas(…, items=…): a canvas holds at least one object. For a plain screen, write one Box of "
                             "the size of the canvas: Canvas(items=[Box(x=0, y=0, width=720, height=720, "
                             "color=\"#0F1B2D\")]).")
        if len(items) > MAX_CANVAS_ITEMS:
            raise ReplyError(f"Canvas(…, items=…): {len(items)} objects, {MAX_CANVAS_ITEMS} at most. Draw what does "
                             "not change in one image, and place it with Image(…).")
        images = sum(1 for item in items if isinstance(item, Image))
        if images > MAX_CANVAS_IMAGES:
            raise ReplyError(f"Canvas(…, items=…): {images} images, {MAX_CANVAS_IMAGES} at most. Join them into one "
                             "image.")
        moving = sum(1 for item in items if isinstance(item, (Clock, Bar)))
        if moving > MAX_CANVAS_MOVING:
            raise ReplyError(f"Canvas(…, items=…): {moving} clocks and bars, {MAX_CANVAS_MOVING} at most. Keep the "
                             "ones the caller reads.")
        size = len(json.dumps(self.to_wire(), ensure_ascii=False, separators=(",", ":")).encode("utf-8", "surrogatepass"))
        if size > MAX_CANVAS_BYTES:
            raise ReplyError(f"Canvas(…): its description weighs {size:,} bytes, {MAX_CANVAS_BYTES:,} at most. "
                             "Shorten the texts and the addresses, or draw fewer objects.")

    def canvas(self) -> "Canvas":
        """This canvas: what ``.canvas()`` of a template returns too."""
        return self

    def to_wire(self) -> Dict[str, Any]:
        """The canvas as Technas receives it. You never need to call it."""
        return {"largeur": self.width, "hauteur": self.height, "fond": self.background,
                "elements": [item.to_wire() for item in self.items]}


# ── The templates of Technas, written with the canvas above: copy them, change them, show yours ─────

@dataclass(frozen=True)
class ExamStyle:
    """The six colors of an exam: ``ExamQuestion(…, style=ExamStyle(accent="#3DDC97"))``.

    ``background``: the screen. ``card``: the frame of an answer and the track of the bar. ``ink``: the question and
    the answers. ``soft``: the small phrases. ``accent``: the number, the keys, the clock and the bar. ``alert``: the
    clock and the bar under ``EXAM_ALERT_BELOW`` seconds.
    """

    background: str = "#0F1B2D"
    card: str = "#1B2B45"
    ink: str = "#FFFFFF"
    soft: str = "#9FB3CC"
    accent: str = "#F2B441"
    alert: str = "#F26D5B"

    def __post_init__(self) -> None:
        for name in ("background", "card", "ink", "soft", "accent", "alert"):
            object.__setattr__(self, name, _color(getattr(self, name), f"ExamStyle({name}=…)"))


@dataclass(frozen=True)
class ExamLabels:
    """The six phrases of the frame of an exam: ``ExamLabels.FRENCH``, ``ExamLabels.ENGLISH``, or yours.

        ExamLabels(number="Frage {number} von {total}", since="Seit Beginn", remaining="Noch",
                   answer="Antworte mit einer Taste", listen="Hör gut zu", once="Die Frage wird nur einmal gesagt")

    ``number``: ``{number}`` and ``{total}`` are replaced by those of the question. ``since``: over the time since
    the start. ``remaining``: over the time left (« Il reste », then « 5 s »). ``answer``: how to answer. ``listen`` and ``once``: what
    ``Shown.LISTEN`` writes in place of the question. A phrase left out is the French one.
    """

    number: str = "Question {number} sur {total}"
    since: str = "Depuis le début"
    remaining: str = "Il reste"
    answer: str = "Réponds par une touche"
    listen: str = "Écoute attentivement"
    once: str = "La question est dite une seule fois"

    FRENCH: ClassVar["ExamLabels"]
    ENGLISH: ClassVar["ExamLabels"]

    def __post_init__(self) -> None:
        for name in ("number", "since", "remaining", "answer", "listen", "once"):
            _words(getattr(self, name), f"ExamLabels({name}=…)", "ExamLabels(answer=\"Tape ta réponse\")")

    def numbered(self, number: int, total: int) -> str:
        """The phrase of the number, for this question: « Question 3 sur 10 »."""
        return self.number.replace("{number}", str(number)).replace("{total}", str(total))


ExamLabels.FRENCH = ExamLabels()
ExamLabels.ENGLISH = ExamLabels(number="Question {number} of {total}", since="Since the start", remaining="Time left",
                                answer="Answer with a key", listen="Listen carefully",
                                once="The question is said only once")

#: The frame a picture given as an address takes in an ``ExamQuestion``: alone, then over written answers.
_PICTURE_ALONE, _PICTURE_OVER_ANSWERS = (36, 92, 648, 364), (36, 92, 648, 200)


def _style(value: Any, where: str) -> ExamStyle:
    if not isinstance(value, ExamStyle):
        raise ReplyError(f"{where}(…, style=…): an ExamStyle, e.g. style=ExamStyle(accent=\"#3DDC97\"), received "
                         f"{value!r}.")
    return value


def _answer_rows(choices: Sequence[str], style: ExamStyle, top: int, height: int, step: int, radius: int, digit: int,
                 size: int) -> List[Item]:
    """One frame per answer: its key in a disc, then its text."""
    items: List[Item] = []
    for index, choice in enumerate(choices):
        y = top + index * step
        middle = y + height // 2
        items += [Box(x=36, y=y, width=648, height=height, color=style.card, radius=20),
                  Circle(x=86, y=middle, radius=radius, color=style.accent),
                  Text(str(index + 1), x=86, y=middle - digit // 2, size=digit, color=style.background,
                       weight=Weight.BOLD, align=Align.CENTER),
                  Text(choice, x=140, y=middle - size // 2, size=size, color=style.ink, width=520, max_lines=1,
                       min_size=20)]
    return items


def _keys(count: int, style: ExamStyle) -> List[Item]:
    """The keys alone, in a row: nothing of the answers is written."""
    apart = 168 if count < MAX_EXAM_CHOICES else 150
    items: List[Item] = []
    for index in range(count):
        x = 360 + (2 * index - (count - 1)) * apart // 2
        items += [Circle(x=x, y=526, radius=50, color=style.accent),
                  Text(str(index + 1), x=x, y=500, size=52, color=style.background, weight=Weight.BOLD,
                       align=Align.CENTER)]
    return items


@dataclass(frozen=True)
class ExamQuestion:
    """The screen of one question of an exam, drawn by Technas. Nothing to draw.

        question: ExamQuestion = ExamQuestion(number=3, total=10, text="Quelle est la capitale du Togo ?",
                                              choices=["Lomé", "Accra", "Cotonou"], shown=Shown.TEXT,
                                              seconds=20, elapsed=34)
        return Say("Question 3. Quelle est la capitale du Togo ?").show(question)

    At the top, the number (« Question 3 sur 10 ») and the time since the start; in the middle, the content; at the
    bottom, the seconds left, their bar, and « Réponds par une touche ».

    - ``Shown.TEXT``: the question and each answer with its key.
    - ``Shown.LISTEN``: « Écoute attentivement » and the keys WITHOUT the answers. Nothing of what is said is
      written: ``text`` and ``choices`` only count the keys, they never leave your code. ``write_choices=True`` is
      refused there.
    - ``Shown.PICTURE``: the picture and the keys without the answers; ``write_choices=True`` writes the answers
      under the picture. ``picture``: an ``Image`` you place yourself, or an ``https://`` address, placed for you.

    ``choices``: ``MIN_EXAM_CHOICES`` to ``MAX_EXAM_CHOICES`` answers, the keys 1 to 4 in this order. ``seconds``:
    the time to answer (the clock and the bar start when the picture arrives in the call); ``None``: no clock and
    no bar. ``elapsed``: the seconds since the exam began; ``None``: that clock is not drawn. ``style``: the colors
    (``ExamStyle``). ``labels``: the phrases of the frame (``ExamLabels.FRENCH``, ``ExamLabels.ENGLISH`` or yours).

    Technas does not hold the time to answer: ask to be called back (``ctx.later``) to go to the next question.
    ``.canvas()`` returns the ``Canvas`` this draws: copy it to make your own.
    """

    number: int
    total: int
    text: str
    choices: Sequence[str]
    shown: Shown = Shown.TEXT
    seconds: Optional[int] = None
    elapsed: Optional[int] = None
    picture: Union[Image, str, None] = None
    write_choices: bool = False
    style: ExamStyle = ExamStyle()
    labels: ExamLabels = ExamLabels.FRENCH

    def __post_init__(self) -> None:
        example = ("ExamQuestion(number=3, total=10, text=\"Quelle est la capitale du Togo ?\", "
                   "choices=[\"Lomé\", \"Accra\", \"Cotonou\"])")
        _whole(self.total, "ExamQuestion(…, total=…)", 1, MAX_EXAM_NUMBER, "total=10")
        _whole(self.number, "ExamQuestion(number=…), which goes up to total", 1, self.total, "number=3, total=10")
        _words(self.text, "ExamQuestion(…, text=…)", example)
        if isinstance(self.choices, (str, bytes, dict)) or not isinstance(self.choices, (list, tuple)):
            raise ReplyError("ExamQuestion(…, choices=…): a list of answers, e.g. choices=[\"Lomé\", \"Accra\", "
                             f"\"Cotonou\"], received {_bot._kind(self.choices)}.")
        choices = tuple(self.choices)
        object.__setattr__(self, "choices", choices)
        if not MIN_EXAM_CHOICES <= len(choices) <= MAX_EXAM_CHOICES:
            raise ReplyError(f"ExamQuestion(…, choices=…): {MIN_EXAM_CHOICES} to {MAX_EXAM_CHOICES} answers, one per "
                             f"key from 1 to {MAX_EXAM_CHOICES}; this question has {len(choices)}.")
        for place, choice in enumerate(choices, 1):
            _words(choice, f"ExamQuestion(…, choices=…), answer {place}", example)
        _constant(self.shown, Shown, "ExamQuestion(…, shown=…)")
        if self.seconds is not None:
            _whole(self.seconds, "ExamQuestion(…, seconds=…)", MIN_CLOCK_SECONDS, MAX_CLOCK_SECONDS, "seconds=20")
        if self.elapsed is not None:
            _whole(self.elapsed, "ExamQuestion(…, elapsed=…)", 0, MAX_CLOCK_START, "elapsed=34")
        if not isinstance(self.write_choices, bool):
            raise ReplyError(f"ExamQuestion(…, write_choices=…): True or False, received {self.write_choices!r}.")
        if self.shown is Shown.LISTEN and self.write_choices:
            raise ReplyError("ExamQuestion(…, shown=Shown.LISTEN, write_choices=True): a question to listen to writes "
                             "nothing of what is said. Leave write_choices out, or show the answers with "
                             "shown=Shown.TEXT.")
        if self.shown is Shown.PICTURE:
            if isinstance(self.picture, str):
                object.__setattr__(self, "picture", Image(self.picture, *self._frame()))
            elif not isinstance(self.picture, Image):
                raise ReplyError("ExamQuestion(…, shown=Shown.PICTURE) needs its picture: picture=\"https://example.com/"
                                 "horloge.png\", or an Image you place yourself, picture=Image(\"https://example.com/"
                                 f"horloge.png\", x=36, y=92, width=648, height=364); received {self.picture!r}.")
        elif self.picture is not None:
            raise ReplyError(f"ExamQuestion(…, picture=…): a picture goes with shown=Shown.PICTURE, and this question "
                             f"is shown=Shown.{self.shown.name}.")
        _style(self.style, "ExamQuestion")
        if not isinstance(self.labels, ExamLabels):
            raise ReplyError("ExamQuestion(…, labels=…): ExamLabels.FRENCH, ExamLabels.ENGLISH, or yours, e.g. "
                             f"labels=ExamLabels(answer=\"Tape ta réponse\"), received {self.labels!r}.")
        _words(self.labels.numbered(self.number, self.total), "ExamLabels(number=…), once the numbers are written",
               "ExamLabels(number=\"Question {number} sur {total}\")")
        self.canvas()

    def _frame(self) -> Tuple[int, int, int, int]:
        return _PICTURE_OVER_ANSWERS if self.write_choices else _PICTURE_ALONE

    def canvas(self) -> Canvas:
        """The ``Canvas`` this question draws, 720 by 720 points. Copy what follows to make your own."""
        style, labels, count = self.style, self.labels, len(self.choices)
        compact = count == MAX_EXAM_CHOICES                     # four answers: thinner frames
        items: List[Item] = [Text(labels.numbered(self.number, self.total), x=36, y=30, size=34, color=style.accent,
                                  weight=Weight.BOLD, width=410, max_lines=1, min_size=22)]
        if self.elapsed is not None:
            # The phrase over its clock, both from the right edge: no width is guessed.
            items += [Text(labels.since, x=684, y=20, size=18, color=style.soft, align=Align.RIGHT, width=230,
                           max_lines=1, min_size=12),
                      Clock.elapsed(start=self.elapsed, x=684, y=44, size=26, color=style.soft, align=Align.RIGHT)]
        if self.shown is Shown.TEXT:
            items.append(Text(self.text, x=36, y=96, size=38, color=style.ink, weight=Weight.BOLD, width=648,
                              max_lines=3, min_size=24))
            items += (_answer_rows(self.choices, style, top=240, height=76, step=88, radius=26, digit=32, size=30)
                      if compact else
                      _answer_rows(self.choices, style, top=240, height=94, step=112, radius=31, digit=38, size=34))
        elif self.shown is Shown.LISTEN:
            # Neither self.text nor self.choices is read here: what is said is never written.
            items += [Text(labels.listen, x=360, y=210, size=52, color=style.ink, weight=Weight.BOLD,
                           align=Align.CENTER, width=648, max_lines=1, min_size=30),
                      Text(labels.once, x=360, y=293, size=27, color=style.soft, align=Align.CENTER, width=648,
                           max_lines=1, min_size=16)]
            items += _keys(count, style)
        else:
            assert isinstance(self.picture, Image)
            items.append(self.picture)
            if not self.write_choices:
                items += _keys(count, style)
            elif compact:
                items += _answer_rows(self.choices, style, top=304, height=62, step=72, radius=22, digit=28, size=26)
            else:
                items += _answer_rows(self.choices, style, top=304, height=80, step=92, radius=27, digit=34, size=30)
        items.append(Text(labels.answer, x=684, y=632, size=22, color=style.soft, align=Align.RIGHT, width=400,
                          max_lines=1, min_size=14))
        if self.seconds is not None:
            # The phrase over the seconds left, then the bar under them.
            items += [Text(labels.remaining, x=36, y=586, size=20, color=style.soft, width=240, max_lines=1,
                           min_size=12),
                      Clock.remaining(self.seconds, x=36, y=610, size=44, color=style.accent, weight=Weight.BOLD,
                                      format=ClockFormat.SECONDS, alert_below=EXAM_ALERT_BELOW,
                                      alert_color=style.alert),
                      Bar.remaining(self.seconds, x=36, y=668, width=648, height=22, color=style.accent,
                                    track=style.card, radius=11, alert_below=EXAM_ALERT_BELOW,
                                    alert_color=style.alert)]
        return Canvas(720, 720, background=style.background, items=items)


@dataclass(frozen=True)
class ExamPanel:
    """A title and a few lines, centered: the welcome and the end of an exam.

        panel: ExamPanel = ExamPanel("Examen fini", ["8 sur 10", "Durée 03:12"])
        return Say("L'examen est fini. Tu as 8 bonnes réponses sur 10.").show(panel).hangup()

    ``lines``: ``MAX_PANEL_LINES`` at most. Up to 4, a long line goes on two lines; beyond, each line stays on one.
    ``style``: the colors (``ExamStyle``). ``.canvas()`` returns the ``Canvas`` this draws.
    """

    title: str
    lines: Sequence[str] = ()
    style: ExamStyle = ExamStyle()

    def __post_init__(self) -> None:
        example = "ExamPanel(\"Examen fini\", [\"8 sur 10\", \"Durée 03:12\"])"
        _words(self.title, "ExamPanel(title, …)", example)
        if isinstance(self.lines, (str, bytes, dict)) or not isinstance(self.lines, (list, tuple)):
            raise ReplyError(f"ExamPanel(title, lines): lines is a list of texts, e.g. {example}, received "
                             f"{_bot._kind(self.lines)}.")
        lines = tuple(self.lines)
        object.__setattr__(self, "lines", lines)
        if len(lines) > MAX_PANEL_LINES:
            raise ReplyError(f"ExamPanel(title, lines): {len(lines)} lines, {MAX_PANEL_LINES} at most. Say the rest, "
                             "or write it in the conversation.")
        for place, line in enumerate(lines, 1):
            _words(line, f"ExamPanel(title, lines), line {place}", example)
        _style(self.style, "ExamPanel")
        self.canvas()

    def canvas(self) -> Canvas:
        """The ``Canvas`` this panel draws, 720 by 720 points. Copy what follows to make your own."""
        style = self.style
        roomy = len(self.lines) <= 4
        items: List[Item] = [Text(self.title, x=360, y=130, size=50, color=style.accent, weight=Weight.BOLD,
                                  align=Align.CENTER, width=648, max_lines=2, min_size=30)]
        for index, line in enumerate(self.lines):
            items.append(Text(line, x=360, y=280 + index * (100 if roomy else 66), size=34, color=style.ink,
                              align=Align.CENTER, width=632, max_lines=2 if roomy else 1, min_size=22))
        return Canvas(720, 720, background=style.background, items=items)
