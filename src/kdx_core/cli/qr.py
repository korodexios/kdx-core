"""A QR code of a short text, for a terminal: 'kdx ui pair' shows a sign-in link to a phone.

Only what a link needs: bytes, error correction level L, versions 1 to 10 (271 bytes). The code is
drawn on a screen, where nothing smudges it, so the smallest code that a camera reads easily is the
best one. ``matrix`` follows ISO/IEC 18004; the comments name its steps.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator

Matrix = list[list[bool]]

_BLOCKS = {  # version: (check bytes per block, data bytes of each block), level L
    1: (7, (19,)),
    2: (10, (34,)),
    3: (15, (55,)),
    4: (20, (80,)),
    5: (26, (108,)),
    6: (18, (68, 68)),
    7: (20, (78, 78)),
    8: (24, (97, 97)),
    9: (30, (116, 116)),
    10: (18, (68, 68, 69, 69)),
}
_ALIGNMENT = {7: (6, 22, 38), 8: (6, 24, 42), 9: (6, 26, 46), 10: (6, 28, 50)}
_MASKS: tuple[Callable[[int, int], bool], ...] = (
    lambda y, x: (y + x) % 2 == 0,
    lambda y, x: y % 2 == 0,
    lambda y, x: x % 3 == 0,
    lambda y, x: (y + x) % 3 == 0,
    lambda y, x: (y // 2 + x // 3) % 2 == 0,
    lambda y, x: (y * x) % 2 + (y * x) % 3 == 0,
    lambda y, x: ((y * x) % 2 + (y * x) % 3) % 2 == 0,
    lambda y, x: ((y + x) % 2 + (y * x) % 3) % 2 == 0,
)
_LEVEL_L = 0b01
_QUIET = 4
"""Light modules around the code: a camera needs them to find its edge."""


def _header_bytes(version: int) -> int:
    """Return the bytes the mode and the length take, rounded up with the closing zeros."""
    return 2 if version < 10 else 3


def _version_for(size: int) -> int:
    for version, (_, blocks) in _BLOCKS.items():
        if size + _header_bytes(version) <= sum(blocks):
            return version
    raise ValueError(f"{size} bytes do not fit a QR code of version {max(_BLOCKS)}")


def _codewords(data: bytes, version: int) -> list[int]:
    """Return the data as bytes of the code: mode, length, data, then the two filler bytes."""
    length_bits = 8 if version < 10 else 16
    bits = f"0100{len(data):0{length_bits}b}" + "".join(f"{byte:08b}" for byte in data) + "0000"
    words = [int(bits[at : at + 8], 2) for at in range(0, len(bits), 8)]
    room = sum(_BLOCKS[version][1]) - len(words)
    return words + [0xEC if index % 2 == 0 else 0x11 for index in range(room)]


def _times(left: int, right: int) -> int:
    """Multiply in GF(256) with the polynomial 0x11D."""
    product = 0
    while right:
        if right & 1:
            product ^= left
        left = (left << 1) ^ (0x11D if left & 0x80 else 0)
        right >>= 1
    return product


def _check_bytes(data: list[int], count: int) -> list[int]:
    """Return the Reed-Solomon check bytes: the remainder by (x-1)(x-2)(x-4)..."""
    generator, root = [1], 1
    for _ in range(count):
        shifted = [*generator, 0]
        for index, factor in enumerate(generator):
            shifted[index + 1] ^= _times(factor, root)
        generator, root = shifted, _times(root, 2)
    rest = [0] * count
    for byte in data:
        lead = byte ^ rest[0]
        rest = [*rest[1:], 0]
        for index in range(count):
            rest[index] ^= _times(generator[index + 1], lead)
    return rest


def _interleaved(words: list[int], version: int) -> list[int]:
    """Cut the bytes into blocks, add the check bytes, and take one of each block in turn."""
    count, sizes = _BLOCKS[version]
    blocks, at = [], 0
    for size in sizes:
        blocks.append(words[at : at + size])
        at += size
    checks = [_check_bytes(block, count) for block in blocks]
    mixed = [block[i] for i in range(max(sizes)) for block in blocks if i < len(block)]
    return mixed + [check[i] for i in range(count) for check in checks]


def _remainder(value: int, polynomial: int) -> int:
    """Return *value* with the check bits of a BCH code appended."""
    degree = polynomial.bit_length() - 1
    rest = value << degree
    while rest.bit_length() > degree:
        rest ^= polynomial << (rest.bit_length() - degree - 1)
    return (value << degree) | rest


class _Drawing:
    """The square while it is drawn: its modules, and which of them carry no data."""

    def __init__(self, version: int) -> None:
        self.version, self.size = version, 17 + 4 * version
        self.dark: Matrix = [[False] * self.size for _ in range(self.size)]
        self.fixed: Matrix = [[False] * self.size for _ in range(self.size)]
        self._patterns()

    def put(self, y: int, x: int, dark: bool) -> None:
        if 0 <= y < self.size and 0 <= x < self.size:
            self.dark[y][x], self.fixed[y][x] = dark, True

    def _patterns(self) -> None:
        last = self.size - 7
        for index in range(self.size):  # timing lines
            self.put(6, index, index % 2 == 0)
            self.put(index, 6, index % 2 == 0)
        for top, left in ((0, 0), (0, last), (last, 0)):  # finders with their light border
            for y in range(-1, 8):
                for x in range(-1, 8):
                    ring = max(abs(y - 3), abs(x - 3))
                    self.put(top + y, left + x, ring in (0, 1, 3))
        middles = _ALIGNMENT.get(self.version, (6, last) if self.version > 1 else ())
        for row in middles:
            for column in middles:
                if (row, column) in ((6, 6), (6, last), (last, 6)):  # a finder is there
                    continue
                for y in range(-2, 3):
                    for x in range(-2, 3):
                        self.put(row + y, column + x, max(abs(y), abs(x)) != 1)
        self.facts(0)
        if self.version >= 7:
            bits = _remainder(self.version, 0x1F25)
            for index in range(18):
                dark = bool(bits >> index & 1)
                self.put(index // 3, self.size - 11 + index % 3, dark)
                self.put(self.size - 11 + index % 3, index // 3, dark)

    def facts(self, mask: int) -> None:
        """Write the level and the mask twice beside the finders."""
        bits = _remainder(_LEVEL_L << 3 | mask, 0x537) ^ 0x5412
        for index in range(15):
            dark = bool(bits >> index & 1)
            down = index if index < 6 else index + 1 if index < 8 else self.size - 15 + index
            self.put(down, 8, dark)
            along = self.size - 1 - index if index < 8 else 7 if index == 8 else 14 - index
            self.put(8, along, dark)
        self.put(self.size - 8, 8, True)

    def free(self) -> Iterator[tuple[int, int]]:
        """Yield the places for data: two columns at a time from the right, up, then down."""
        up = True
        for right in range(self.size - 1, 0, -2):
            pair = right if right > 6 else right - 1  # the timing column is skipped
            for step in range(self.size):
                y = self.size - 1 - step if up else step
                for x in (pair, pair - 1):
                    if not self.fixed[y][x]:
                        yield y, x
            up = not up


def _penalty(dark: Matrix) -> int:
    """Rate how hard a camera finds *dark*: runs, squares, false finders, uneven shares."""
    size, total = len(dark), 0
    finder = "1011101"
    for lines in (dark, [list(column) for column in zip(*dark, strict=True)]):
        for line in lines:
            text = "".join("1" if module else "0" for module in line)
            run, before = 0, ""
            for module in f"{text} ":
                if module == before:
                    run += 1
                    continue
                total += run - 2 if run >= 5 else 0
                run, before = 1, module
            total += 40 * sum(
                text.startswith(pattern, at)
                for pattern in (f"0000{finder}", f"{finder}0000")
                for at in range(size)
            )
    for y in range(size - 1):
        for x in range(size - 1):
            total += 3 * (dark[y][x] == dark[y][x + 1] == dark[y + 1][x] == dark[y + 1][x + 1])
    share = sum(map(sum, dark)) * 100 / (size * size)
    return total + 10 * int(abs(share - 50) / 5)


def matrix(text: str) -> Matrix:
    """Return the QR code of *text* as rows of modules, True for a dark one, without a border."""
    data = text.encode("utf-8")
    version = _version_for(len(data))
    words = _interleaved(_codewords(data, version), version)
    bits = [bool(word >> bit & 1) for word in words for bit in range(7, -1, -1)]
    best: tuple[int, Matrix] | None = None
    for number, masked in enumerate(_MASKS):
        drawing = _Drawing(version)
        drawing.facts(number)
        places = list(drawing.free())
        for index, (y, x) in enumerate(places):
            drawing.dark[y][x] = (index < len(bits) and bits[index]) != masked(y, x)
        rating = _penalty(drawing.dark)
        if best is None or rating < best[0]:
            best = rating, drawing.dark
    assert best is not None
    return best[1]


def lines(text: str, *, blocks: bool) -> list[str]:
    """Return the lines that draw *text* in a terminal, with a light border.

    The light parts are drawn, so the code reads right in light letters on a dark ground. With
    *blocks* one line holds two rows (half blocks); without, a module is two characters wide.
    """
    code = matrix(text)
    wide = len(code) + 2 * _QUIET
    blank = [[False] * wide for _ in range(_QUIET)]
    side = [False] * _QUIET
    rows = [*blank, *([*side, *row, *side] for row in code), *blank]
    if not blocks:
        return ["".join("  " if dark else "##" for dark in row) for row in rows]
    if len(rows) % 2:
        rows.append([False] * wide)
    marks = {(True, True): " ", (True, False): "\u2584", (False, True): "\u2580"}
    return [
        "".join(marks.get(pair, "\u2588") for pair in zip(top, bottom, strict=True))
        for top, bottom in zip(rows[::2], rows[1::2], strict=True)
    ]


__all__ = ["lines", "matrix"]
