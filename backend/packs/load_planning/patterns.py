"""Heuristics that lay identical rectangles flat: cartons on a pallet, pallets in a container."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    length: int
    width: int


def _grid(x0: int, y0: int, area_l: int, area_w: int, l: int, w: int) -> list[Rect]:
    return [Rect(x0 + i * l, y0 + j * w, l, w) for i in range(area_l // l) for j in range(area_w // w)]


def layer(area_l: int, area_w: int, l: int, w: int, rotate: bool) -> list[Rect]:
    """Most rectangles found using one or two blocks of different orientation, centred in the area."""
    shapes = [(l, w), (w, l)] if rotate and l != w else [(l, w)]
    best: list[Rect] = []
    for a, b in ((p, q) for p in shapes for q in shapes):
        for i in range(area_l // a[0] + 1):  # split along the length
            cut = i * a[0]
            found = _grid(0, 0, cut, area_w, *a) + _grid(cut, 0, area_l - cut, area_w, *b)
            best = max(best, found, key=len)
        for j in range(area_w // a[1] + 1):  # split across the width
            cut = j * a[1]
            found = _grid(0, 0, area_l, cut, *a) + _grid(0, cut, area_l, area_w - cut, *b)
            best = max(best, found, key=len)
    if not best:
        return []
    dx = (area_l - max(r.x + r.length for r in best)) // 2
    dy = (area_w - max(r.y + r.width for r in best)) // 2
    return sorted((Rect(r.x + dx, r.y + dy, r.length, r.width) for r in best), key=lambda r: (r.x, r.y))
