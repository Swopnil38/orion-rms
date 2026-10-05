"""A minimal ESC/POS command builder (INT-04).

Only the commands a receipt or kitchen chit needs. Text is forced into CP437 and stripped of
control bytes: item names, notes and guest names are untrusted, and an embedded ESC byte must
never be able to change printer state (open the drawer, re-configure the printer).
"""

from __future__ import annotations

import textwrap

ESC = b"\x1b"
GS = b"\x1d"
LF = b"\n"

INIT = ESC + b"@"
CODE_PAGE_CP437 = ESC + b"t\x00"
CUT = GS + b"V" + b"\x42\x03"  # feed to the cutter, then a partial cut
# Pulse pin 2 (the drawer connector): ESC p m t1 t2.
DRAWER_KICK = ESC + b"p\x00\x19\xfa"

WIDTHS = (32, 42, 48)  # characters per line: 58 mm and 80 mm paper

_REPLACEMENTS = {
    "•": "*",
    "·": "*",
    "‘": "'",
    "’": "'",
    "“": '"',
    "”": '"',
    "–": "-",
    "—": "-",
    "…": "...",
    " ": " ",
    "€": "EUR ",
}


def clean(text: str) -> str:
    """Printable text only: no control characters, and only what CP437 can express."""
    text = "".join(_REPLACEMENTS.get(ch, ch) for ch in text)
    text = "".join(ch if ch == "\n" or (ch >= " " and ch != "\x7f") else " " for ch in text)
    return text.encode("cp437", errors="replace").decode("cp437")


def _row(text: str) -> bytes:
    return text.encode("cp437", errors="replace") + LF


class Escpos:
    """Accumulates one print job. ``bytes(job)`` is what goes to the printer."""

    def __init__(self, width: int = 42) -> None:
        if width not in WIDTHS:
            raise ValueError(f"width must be one of {WIDTHS}")
        self.width = width
        self._buf = bytearray(INIT + CODE_PAGE_CP437)

    def __bytes__(self) -> bytes:
        return bytes(self._buf)

    def raw(self, data: bytes) -> Escpos:
        self._buf += data
        return self

    def align(self, where: str) -> Escpos:
        code = {"left": 0, "center": 1, "right": 2}[where]
        return self.raw(ESC + b"a" + bytes([code]))

    def bold(self, on: bool) -> Escpos:
        return self.raw(ESC + b"E" + bytes([1 if on else 0]))

    def size(self, *, wide: bool = False, tall: bool = False) -> Escpos:
        return self.raw(GS + b"!" + bytes([(0x10 if wide else 0) | (0x01 if tall else 0)]))

    def line(self, text: str = "") -> Escpos:
        """One or more lines, wrapped to the paper width."""
        for part in clean(text).split("\n"):
            for row in textwrap.wrap(part, self.width, subsequent_indent="  ") or [""]:
                self.raw(_row(row))
        return self

    def columns(self, left: str, right: str) -> Escpos:
        """``left`` with ``right`` flush right on the last line; ``left`` wraps."""
        right = clean(right)
        room = max(self.width - len(right) - 1, 8)
        rows = textwrap.wrap(clean(left), room, subsequent_indent="  ") or [""]
        for row in rows[:-1]:
            self.raw(_row(row))
        last = rows[-1]
        pad = max(self.width - len(last) - len(right), 1)
        return self.raw(_row(last + " " * pad + right))

    def rule(self, char: str = "-") -> Escpos:
        return self.raw(_row(char * self.width))

    def feed(self, lines: int = 1) -> Escpos:
        return self.raw(ESC + b"d" + bytes([min(max(lines, 0), 10)]))

    def drawer_kick(self) -> Escpos:
        return self.raw(DRAWER_KICK)

    def cut(self) -> Escpos:
        return self.raw(CUT)
