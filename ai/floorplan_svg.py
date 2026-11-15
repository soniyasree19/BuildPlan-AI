"""
BuildPlan AI - Professional 2D conceptual floor-plan renderer
=============================================================

Pipeline position (unchanged):

    User requirements -> LLM -> structured plan -> RAG -> validation
        -> layout engine (room x / y / width / height)
        -> THIS MODULE (pure SVG/XML generated in Python)

This module is ONLY a renderer.  It never invents a house: every room is drawn
at the x / y / width / height supplied by the layout engine, and all
furniture, doors, windows, labels and dimensions are derived from that
geometry.  No external images, fonts or network access are used.

Public API (all names are aliases of the same function)
-------------------------------------------------------
    generate_floorplan_svg(layout, plan=None, **options) -> str
    render_floorplan_svg / build_floorplan_svg / generate_svg / render_svg /
    floorplan_to_svg / create_floorplan_svg / generate_floor_plan_svg

`layout` may be:
    * a dict containing "rooms" (list of dicts, or dict of dicts),
      optionally "plot_width" / "plot_length" (or "plot": {...}), "unit", "style"
    * a bare list of room dicts / objects
    * any object exposing `.rooms`
Each room needs x, y, width, height (aliases: w, h, length, depth ...) and a
name / type.  Missing optional fields are handled safely.

Interactivity contract (kept):
    <g class="floorplan-room" data-room-name data-room-type data-x data-y
       data-width data-height ...>
        <rect class="room-rectangle" .../>
Furniture, labels, walls, doors and windows use pointer-events="none" so the
.room-rectangle always receives the click.

Conceptual visualization only - not for construction.
"""
from __future__ import annotations

import hashlib
import logging
import math
import random
import re
from dataclasses import dataclass, field
from html import escape as _esc
from typing import Any, Dict, List, Optional, Tuple

__all__ = [
    "generate_floorplan_svg",
    "render_floorplan_svg",
    "build_floorplan_svg",
    "generate_svg",
    "render_svg",
    "floorplan_to_svg",
    "create_floorplan_svg",
    "generate_floor_plan_svg",
]

_log = logging.getLogger(__name__)

# --------------------------------------------------------------------------- #
# Palette / constants
# --------------------------------------------------------------------------- #
FONT = "'Segoe UI','Helvetica Neue',Helvetica,Arial,sans-serif"
C_INK = "#25282c"
C_MUTED = "#6b7078"
C_ACCENT = "#2f6f5e"
C_WALL = "#363a3f"
C_RULE = "#d9d5ca"
WOOD_D, WOOD_M, WOOD_L = "#8a6a4a", "#b58b5d", "#d6b88c"

FT_PER_M = 3.28084

# --------------------------------------------------------------------------- #
# Tiny SVG helpers
# --------------------------------------------------------------------------- #

def _n(v: float) -> str:
    s = f"{v:.2f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _x(s: Any) -> str:
    return _esc(str(s), quote=True)


def R(x, y, w, h, fill="none", stroke=None, sw=1.0, rx=0.0, op=None, extra=""):
    a = f'<rect x="{_n(x)}" y="{_n(y)}" width="{_n(max(w, 0))}" height="{_n(max(h, 0))}"'
    if rx:
        a += f' rx="{_n(rx)}"'
    a += f' fill="{fill}"'
    if stroke:
        a += f' stroke="{stroke}" stroke-width="{_n(sw)}"'
    if op is not None:
        a += f' opacity="{_n(op)}"'
    if extra:
        a += " " + extra
    return a + "/>"


def C(cx, cy, r, fill="none", stroke=None, sw=1.0, op=None):
    a = f'<circle cx="{_n(cx)}" cy="{_n(cy)}" r="{_n(max(r, 0))}" fill="{fill}"'
    if stroke:
        a += f' stroke="{stroke}" stroke-width="{_n(sw)}"'
    if op is not None:
        a += f' opacity="{_n(op)}"'
    return a + "/>"


def E(cx, cy, rx, ry, fill="none", stroke=None, sw=1.0, op=None, extra=""):
    a = (f'<ellipse cx="{_n(cx)}" cy="{_n(cy)}" rx="{_n(max(rx, 0))}" '
         f'ry="{_n(max(ry, 0))}" fill="{fill}"')
    if stroke:
        a += f' stroke="{stroke}" stroke-width="{_n(sw)}"'
    if op is not None:
        a += f' opacity="{_n(op)}"'
    if extra:
        a += " " + extra
    return a + "/>"


def L(x1, y1, x2, y2, stroke="#000", sw=1.0, op=None, dash=None):
    a = (f'<line x1="{_n(x1)}" y1="{_n(y1)}" x2="{_n(x2)}" y2="{_n(y2)}" '
         f'stroke="{stroke}" stroke-width="{_n(sw)}"')
    if op is not None:
        a += f' stroke-opacity="{_n(op)}"'
    if dash:
        a += f' stroke-dasharray="{dash}"'
    return a + "/>"


def P(points, fill="none", stroke=None, sw=1.0, op=None):
    pts = " ".join(f"{_n(px)},{_n(py)}" for px, py in points)
    a = f'<polygon points="{pts}" fill="{fill}"'
    if stroke:
        a += f' stroke="{stroke}" stroke-width="{_n(sw)}" stroke-linejoin="round"'
    if op is not None:
        a += f' opacity="{_n(op)}"'
    return a + "/>"


def T(x, y, s, size, fill=C_INK, weight="400", anchor="middle", extra=""):
    return (f'<text x="{_n(x)}" y="{_n(y)}" font-size="{_n(size)}" '
            f'font-weight="{weight}" fill="{fill}" text-anchor="{anchor}"'
            f'{(" " + extra) if extra else ""}>{_x(s)}</text>')


def _shade(hex_: str, f: float) -> str:
    h = hex_.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    if f >= 0:
        r, g, b = (int(c + (255 - c) * f) for c in (r, g, b))
    else:
        r, g, b = (int(c * (1 + f)) for c in (r, g, b))
    return f"#{r:02x}{g:02x}{b:02x}"


def _seed(*parts: Any) -> int:
    return int(hashlib.md5("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


# --------------------------------------------------------------------------- #
# Input normalisation
# --------------------------------------------------------------------------- #

def _num(v: Any, default: Optional[float] = None) -> Optional[float]:
    try:
        if v is None or isinstance(v, bool):
            return default
        if isinstance(v, str):
            m = re.search(r"-?\d+(?:\.\d+)?", v)
            return float(m.group()) if m else default
        f = float(v)
        return f if math.isfinite(f) else default
    except Exception:
        return default


def _as_mapping(o: Any) -> Dict[str, Any]:
    if isinstance(o, dict):
        return o
    for meth in ("model_dump", "dict", "_asdict"):
        f = getattr(o, meth, None)
        if callable(f):
            try:
                d = f()
                if isinstance(d, dict):
                    return d
            except Exception:
                pass
    try:
        return {k: v for k, v in vars(o).items() if not k.startswith("_")}
    except Exception:
        return {}


def _val(raw: Any, m: Dict[str, Any], *names: str) -> Any:
    for nme in names:
        if nme in m and m[nme] is not None:
            return m[nme]
    for nme in names:
        try:
            v = getattr(raw, nme, None)
        except Exception:
            v = None
        if v is not None and not callable(v):
            return v
    return None


_CONTAINER_KEYS = ("rooms", "room_list", "layout", "floorplan", "floor_plan",
                   "plan", "room_layout", "layout_data")


def _looks_like_room(o: Any) -> bool:
    m = _as_mapping(o)
    return any(k in m for k in ("width", "w", "height", "h", "length", "size", "dimensions"))


def _find_rooms(obj: Any, depth: int = 0) -> Optional[List[Any]]:
    if obj is None or depth > 4:
        return None
    if isinstance(obj, (list, tuple)):
        if obj and not isinstance(obj[0], (int, float, str)):
            return list(obj)
        return None
    if isinstance(obj, dict):
        d = obj
    else:
        d = None
        for k in _CONTAINER_KEYS:
            v = getattr(obj, k, None)
            if v is not None and not callable(v):
                r = _find_rooms(v, depth + 1)
                if r:
                    return r
        return None
    for k in _CONTAINER_KEYS:
        if k in d and d[k] is not None:
            v = d[k]
            if isinstance(v, dict):
                if any(kk in v for kk in _CONTAINER_KEYS):
                    r = _find_rooms(v, depth + 1)
                    if r:
                        return r
                elif v and all(isinstance(x, dict) for x in v.values()) \
                        and all(_looks_like_room(x) for x in v.values()):
                    out = []
                    for key, val in v.items():
                        vv = dict(val)
                        vv.setdefault("name", str(key))
                        out.append(vv)
                    return out
            r = _find_rooms(v, depth + 1)
            if r:
                return r
    return None


_KIND_RULES: List[Tuple[str, Tuple[str, ...]]] = [
    ("parking", ("parking", "garage", "carport", "car park", "car porch", "driveway")),
    ("garden", ("garden", "lawn", "landscape", "yard", "open area", "open space",
                "courtyard", "green area", "green space", "setback")),
    ("bathroom", ("bath", "toilet", "wc", "washroom", "restroom", "lavatory", "powder")),
    ("bedroom", ("bed", "master", "guest room", "kids room", "nursery")),
    ("kitchen", ("kitchen", "pantry")),
    ("dining", ("dining", "dinner")),
    ("stair", ("stair",)),
    ("passage", ("passage", "corridor", "hallway", "circulation", "lobby")),
    ("living", ("living", "hall", "lounge", "drawing", "family room", "sitting")),
    ("pooja", ("pooja", "puja", "prayer", "mandir", "worship")),
    ("study", ("study", "office", "library", "work")),
    ("utility", ("utility", "store", "storage", "laundry", "wash area", "service")),
    ("balcony", ("balcony", "terrace", "verandah", "veranda", "sit out", "sit-out", "deck")),
    ("entry", ("entry", "entrance", "foyer", "porch", "vestibule")),
]


def _classify(rtype: str, name: str) -> str:
    for src in (rtype, name):
        t = re.sub(r"[_\-]+", " ", (src or "")).lower()
        if not t.strip():
            continue
        for kind, keys in _KIND_RULES:
            if any(k in t for k in keys):
                return kind
    return "other"


@dataclass
class _Room:
    idx: int
    name: str
    rtype: str
    kind: str
    ox: float
    oy: float
    ow: float
    oh: float
    raw: Any = None
    rid: str = ""
    x0: float = 0.0
    y0: float = 0.0
    x1: float = 0.0
    y1: float = 0.0
    X: float = 0.0
    Y: float = 0.0
    W: float = 0.0
    H: float = 0.0
    open: bool = False

    @property
    def outdoor(self) -> bool:
        return self.kind in ("garden", "parking")


def _coerce_room(raw: Any, idx: int) -> Optional[_Room]:
    m = _as_mapping(raw)
    x = _num(_val(raw, m, "x", "x0", "left", "pos_x", "x_pos"))
    y = _num(_val(raw, m, "y", "y0", "top", "pos_y", "y_pos"))
    w = _num(_val(raw, m, "width", "w", "dx", "size_x", "room_width", "breadth"))
    h = _num(_val(raw, m, "height", "h", "length", "depth", "dy", "size_y", "room_length"))
    pos = _val(raw, m, "position", "pos", "origin")
    if pos is not None and (x is None or y is None):
        if isinstance(pos, dict):
            x = _num(pos.get("x"), x)
            y = _num(pos.get("y"), y)
        elif isinstance(pos, (list, tuple)) and len(pos) >= 2:
            x, y = _num(pos[0], x), _num(pos[1], y)
    size = _val(raw, m, "size", "dimensions", "dims")
    if size is not None and (w is None or h is None):
        if isinstance(size, dict):
            w = _num(size.get("width", size.get("w")), w)
            h = _num(size.get("height", size.get("h", size.get("length"))), h)
        elif isinstance(size, (list, tuple)) and len(size) >= 2:
            w, h = _num(size[0], w), _num(size[1], h)
        elif isinstance(size, str):
            nums = re.findall(r"\d+(?:\.\d+)?", size)
            if len(nums) >= 2:
                w, h = float(nums[0]), float(nums[1])
    x2 = _num(_val(raw, m, "x2", "x1_end", "right"))
    y2 = _num(_val(raw, m, "y2", "y1_end", "bottom"))
    if w is None and x is not None and x2 is not None:
        w = x2 - x
    if h is None and y is not None and y2 is not None:
        h = y2 - y
    if x is None or y is None or w is None or h is None or w <= 0 or h <= 0:
        return None
    rtype = str(_val(raw, m, "type", "room_type", "category", "kind") or "")
    name = str(_val(raw, m, "name", "label", "room_name", "title") or "")
    if not name:
        name = rtype.replace("_", " ").title() if rtype else f"Room {idx + 1}"
    if not rtype:
        rtype = name
    rid = str(_val(raw, m, "id", "room_id", "key") or "")
    room = _Room(idx, name, rtype, _classify(rtype, name), x, y, w, h, raw, rid)
    room.open = _val(raw, m, "open", "open_plan", "is_open") is True
    return room


def _snap(vals: List[float], tol: float) -> Dict[float, float]:
    vs = sorted(set(vals))
    groups: List[List[float]] = []
    for v in vs:
        if groups and v - groups[-1][-1] <= tol:
            groups[-1].append(v)
        else:
            groups.append([v])
    mp: Dict[float, float] = {}
    for g in groups:
        mean = sum(g) / len(g)
        for v in g:
            mp[v] = mean
    return mp


def _fmt_len(v: float, unit: str) -> str:
    if unit == "m":
        s = f"{v:.1f}".rstrip("0").rstrip(".")
        return f"{s} m"
    total = int(round(v * 12))
    ft, inch = divmod(total, 12)
    return f"{ft}'" if inch == 0 else f"{ft}'{inch}\""


# --------------------------------------------------------------------------- #
# SVG definitions (patterns, gradients, filters)
# --------------------------------------------------------------------------- #

def _defs(pp: float) -> str:
    pp = max(pp, 11.0)
    rnd = random.Random(11)
    d: List[str] = []
    d.append('<linearGradient id="g-glass" x1="0" y1="0" x2="1" y2="1">'
             '<stop offset="0" stop-color="#dbe8f0"/><stop offset=".55" stop-color="#a9c2d2"/>'
             '<stop offset="1" stop-color="#8fa9bb"/></linearGradient>')
    d.append('<radialGradient id="g-tree" cx=".38" cy=".34" r=".78">'
             '<stop offset="0" stop-color="#93c07e"/><stop offset=".6" stop-color="#5f9150"/>'
             '<stop offset="1" stop-color="#456f3e"/></radialGradient>')
    d.append('<radialGradient id="g-shrub" cx=".4" cy=".35" r=".8">'
             '<stop offset="0" stop-color="#a3c78c"/><stop offset="1" stop-color="#6c9a5b"/></radialGradient>')
    d.append('<linearGradient id="g-paper" x1="0" y1="0" x2="0" y2="1">'
             '<stop offset="0" stop-color="#ffffff"/><stop offset="1" stop-color="#f7f5ef"/></linearGradient>')
    d.append('<filter id="f-wall" x="-5%" y="-5%" width="110%" height="110%">'
             '<feDropShadow dx="1.6" dy="2.6" stdDeviation="2.4" flood-color="#000" flood-opacity=".32"/></filter>')
    d.append('<filter id="f-furn" x="-5%" y="-5%" width="112%" height="112%">'
             '<feDropShadow dx="1" dy="1.7" stdDeviation="1.1" flood-color="#2a2118" flood-opacity=".30"/></filter>')
    d.append('<filter id="f-card" x="-5%" y="-5%" width="112%" height="112%">'
             '<feDropShadow dx="0" dy="2" stdDeviation="4" flood-color="#000" flood-opacity=".10"/></filter>')

    # wood parquet (staggered planks)
    pl, pw = 3.2 * pp, 0.5 * pp
    tones = ["#d2aa78", "#c9a06c", "#d8b383", "#c59a66"]
    joints = [0.0, 0.5 * pl, 0.27 * pl, 0.73 * pl]
    parts = []
    for r, j in enumerate(joints):
        y = r * pw
        segs = [(0.0, pl)] if j == 0 else [(0.0, j), (j, pl)]
        for k, (a, b) in enumerate(segs):
            parts.append(R(a, y, b - a, pw, tones[(r + k) % 4], "#a47c4e", 0.7, extra='stroke-opacity=".55"'))
            parts.append(L(a, y + pw * .5, b, y + pw * .5, "#b98d5b", .5, .35))
    d.append(f'<pattern id="p-wood" width="{_n(pl)}" height="{_n(4 * pw)}" patternUnits="userSpaceOnUse">'
             + "".join(parts) + "</pattern>")

    def tile(pid, s, base, face, grout, gloss=0.18, checker=None):
        body = [R(0, 0, s, s, base)]
        body.append(R(.5, .5, s - 1, s - 1, face, grout, 1))
        body.append(f'<path d="M0 0 L{_n(s)} 0 L0 {_n(s)} Z" fill="#fff" opacity="{gloss}"/>')
        return (f'<pattern id="{pid}" width="{_n(s)}" height="{_n(s)}" patternUnits="userSpaceOnUse">'
                + "".join(body) + "</pattern>")

    d.append(tile("p-tile", 2 * pp, "#f1ede4", "#f4f1e9", "#d8d2c4"))
    d.append(tile("p-tile-bath", 0.9 * pp, "#e2eaee", "#e6eef2", "#c3d0d6", .25))
    d.append(tile("p-tile-out", 1.5 * pp, "#d9d6cf", "#dedbd4", "#bdb9b0", .12))
    s2 = 1.4 * pp
    d.append(f'<pattern id="p-tile-kitchen" width="{_n(2 * s2)}" height="{_n(2 * s2)}" patternUnits="userSpaceOnUse">'
             + R(0, 0, s2, s2, "#eae5da", "#cdc6b8", .8) + R(s2, 0, s2, s2, "#e1dccf", "#cdc6b8", .8)
             + R(0, s2, s2, s2, "#e1dccf", "#cdc6b8", .8) + R(s2, s2, s2, s2, "#eae5da", "#cdc6b8", .8)
             + "</pattern>")

    g = [R(0, 0, 96, 96, "#b4cf9b")]
    for _ in range(40):
        x, y = rnd.uniform(0, 96), rnd.uniform(0, 96)
        ln, a = rnd.uniform(2, 5), math.radians(rnd.uniform(-60, 60))
        col = rnd.choice(["#9dbb85", "#a6c48d", "#c1daa8", "#8fb078"])
        g.append(L(x, y, x + ln * math.sin(a), y - ln * math.cos(a), col, 1, .8))
    for _ in range(10):
        g.append(C(rnd.uniform(0, 96), rnd.uniform(0, 96), rnd.uniform(.8, 1.8), "#98b681", op=.55))
    d.append('<pattern id="p-grass" width="96" height="96" patternUnits="userSpaceOnUse">' + "".join(g) + "</pattern>")

    c = [R(0, 0, 60, 60, "#dbdad5")]
    for _ in range(40):
        c.append(C(rnd.uniform(0, 60), rnd.uniform(0, 60), rnd.uniform(.4, 1.1),
                   rnd.choice(["#cbcac5", "#e6e5e1", "#c2c1bc"]), op=.8))
    d.append('<pattern id="p-concrete" width="60" height="60" patternUnits="userSpaceOnUse">' + "".join(c) + "</pattern>")

    bw, bh = 1.6 * pp, 0.8 * pp
    pv = []
    for i, (x, w_) in enumerate([(0, bw / 2), (bw / 2, bw / 2)]):
        pv.append(R(x, 0, w_, bh, "#cbc7bf" if i == 0 else "#c5c1b9", "#b0aca3", .7))
    for i, (x, w_) in enumerate([(0, bw / 4), (bw / 4, bw / 2), (3 * bw / 4, bw / 4)]):
        pv.append(R(x, bh, w_, bh, "#c8c4bc" if i != 1 else "#cdc9c1", "#b0aca3", .7))
    d.append(f'<pattern id="p-paving" width="{_n(bw)}" height="{_n(2 * bh)}" patternUnits="userSpaceOnUse">'
             + "".join(pv) + "</pattern>")

    d.append(f'<pattern id="p-stripes" width="{_n(10 * pp)}" height="20" patternUnits="userSpaceOnUse">'
             + R(0, 0, 5 * pp, 20, "#ffffff", None, 0, 0, op=.13) + R(5 * pp, 0, 5 * pp, 20, "#2f5a2a", None, 0, 0, op=.05)
             + "</pattern>")
    for pid, base, dot in (("p-carpet-a", "#d8cdbb", "#c7baa4"), ("p-carpet-b", "#c4cfd3", "#b2c0c5"),
                           ("p-carpet-c", "#cfc3c0", "#bdafab")):
        cp = [R(0, 0, 14, 14, base)]
        for _ in range(14):
            cp.append(C(rnd.uniform(0, 14), rnd.uniform(0, 14), .7, dot, op=.8))
        d.append(f'<pattern id="{pid}" width="14" height="14" patternUnits="userSpaceOnUse">' + "".join(cp) + "</pattern>")
    return "<defs>" + "".join(d) + "</defs>"


_CSS = (
    ".buildplan-floorplan .floorplan-room{cursor:pointer}"
    ".buildplan-floorplan .floorplan-room:hover .room-rectangle{filter:brightness(1.07) saturate(1.1)}"
    ".buildplan-floorplan .floorplan-room.selected .room-rectangle,"
    ".buildplan-floorplan .floorplan-room.active .room-rectangle,"
    ".buildplan-floorplan .floorplan-room.is-selected .room-rectangle,"
    ".buildplan-floorplan .floorplan-room.highlight .room-rectangle{stroke:#e0a030;stroke-width:3}"
    ".buildplan-floorplan text{font-family:" + FONT + "}"
)

_FLOOR = {
    "bedroom": "p-wood", "living": "p-tile", "dining": "p-tile", "kitchen": "p-tile-kitchen",
    "bathroom": "p-tile-bath", "parking": "p-paving", "garden": "p-grass", "utility": "p-concrete",
    "study": "p-wood", "passage": "p-tile", "entry": "p-tile", "pooja": "p-tile",
    "balcony": "p-tile-out", "other": "p-tile", "stair": "p-tile",
}


# --------------------------------------------------------------------------- #
# Furniture drawers (local frame: origin top-left, "back"/head at TOP)
# --------------------------------------------------------------------------- #

def _item(rect, rot, fn, **kw) -> str:
    x0, y0, x1, y1 = rect
    bw, bh = x1 - x0, y1 - y0
    lw, lh = (bw, bh) if rot in (0, 180) else (bh, bw)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    body = fn(lw, lh, **kw)
    if rot == 0:
        return f'<g transform="translate({_n(cx - lw / 2)} {_n(cy - lh / 2)})">{body}</g>'
    return (f'<g transform="translate({_n(cx)} {_n(cy)}) rotate({rot}) '
            f'translate({_n(-lw / 2)} {_n(-lh / 2)})">{body}</g>')


def _d_bed(w, h, col="#a9b7bd", pillows=2):
    dk = _shade(col, -.25)
    m = w * 0.045
    s = [R(0, 0, w, h, "#7d5f43", "#4d3a28", 1, 3),
         R(w * .02, 0, w * .96, h * .075, "#9a7752", "#4d3a28", .8, 2),
         R(w * .06, h * .012, w * .88, h * .02, "#b99365", None, 0, 1, op=.7)]
    my = h * .07
    s.append(R(m, my, w - 2 * m, h - my - m * .6, "#fbf9f4", "#cfc8ba", .8, 3))
    ph, pt = h * .16, my + h * .025
    if pillows >= 2:
        pw_ = (w - 3.2 * m) / 2
        for i in range(2):
            x = m * 1.3 + i * (pw_ + m * .6)
            s.append(R(x + 1, pt + 1.6, pw_, ph, "#000", None, 0, 4, op=.10))
            s.append(R(x, pt, pw_, ph, "#ffffff", "#d4cec2", .8, 4))
            s.append(R(x + pw_ * .12, pt + ph * .16, pw_ * .76, ph * .68, "none", "#e4dfd4", .6, 3))
    else:
        x, pw_ = w * .2, w * .6
        s.append(R(x + 1, pt + 1.6, pw_, ph, "#000", None, 0, 4, op=.10))
        s.append(R(x, pt, pw_, ph, "#ffffff", "#d4cec2", .8, 4))
    dy = h * .38
    dw = w - 1.4 * m
    s.append(R(m * .7, dy, dw, h - dy - m * .3, col, dk, .8, 3))
    s.append(R(m * .7, dy, dw, h * .09, _shade(col, .42), _shade(col, -.1), .6, 3))
    for i in range(1, 4):
        s.append(L(m * .7 + dw * i / 4, dy + h * .09, m * .7 + dw * i / 4, h - m * .3, _shade(col, -.12), .5, .55))
    for j in range(1, 4):
        yy = dy + h * .09 + (h - dy - h * .09 - m * .3) * j / 4
        s.append(L(m * .7, yy, m * .7 + dw, yy, _shade(col, -.12), .5, .45))
    s.append(R(m * .7, h * .84, dw, h * .09, _shade(col, -.32), None, 0, 2, op=.85))
    return "".join(s)


def _d_sidetable(w, h):
    r = min(w, h) * 0.30
    return (R(0, 0, w, h, "#c9a679", WOOD_D, .9, 2) + C(w / 2 + 1, h / 2 + 1.4, r, "#000", None, 0, .15)
            + C(w / 2, h / 2, r, "#f6e9c8", "#a88a5c", .7) + C(w / 2, h / 2, r * .62, "none", "#d9c08c", .6)
            + C(w / 2, h / 2, r * .22, "#e8cf94"))


def _d_wardrobe(w, h):
    s = [R(0, 0, w, h, "#d8c3a0", "#7d6446", 1, 1)]
    s.append(R(w * .02, h * .12, w * .96, h * .84, "none", "#b39a74", .6))
    n = max(2, int(round(w / max(h * 1.1, 1))))
    for i in range(1, n):
        s.append(L(w * i / n, 0, w * i / n, h, "#7d6446", .9))
        s.append(R(w * i / n - 2.5, h * .7, 1.4, h * .22, "#6a5439"))
        s.append(R(w * i / n + 1.1, h * .7, 1.4, h * .22, "#6a5439"))
    return "".join(s)


def _d_rug(w, h, pat="p-carpet-a"):
    return (R(0, 0, w, h, f"url(#{pat})", "#b9ab93", 1, 5)
            + R(4, 4, w - 8, h - 8, "none", "#ffffff", 1, 3, op=.55))


def _d_sofa(w, h, col="#8c98a1", seats=3):
    arm, back = min(w * .12, h * .30), h * .28
    dk = _shade(col, -.18)
    s = [R(0, 0, w, h, dk, "#4f575e", 1, 4)]
    s.append(R(arm, back, w - 2 * arm, h - back - 1.2, col, dk, .8, 3))
    cw = (w - 2 * arm) / seats
    for i in range(seats):
        s.append(R(arm + i * cw + .9, back + 1.2, cw - 1.8, h - back - 3.4, _shade(col, .18), dk, .7, 3))
    s.append(R(0, 0, arm, h, col, dk, .8, 3))
    s.append(R(w - arm, 0, arm, h, col, dk, .8, 3))
    s.append(R(arm * .6, 0, w - arm * 1.2, back, dk, "#4f575e", .8, 3))
    ck = min(arm * .9, h * .26)
    s.append(R(arm + 1.5, back + 1.5, ck, ck, "#d9b98a", "#a8895c", .6, 2))
    s.append(R(w - arm - ck - 1.5, back + 1.5, ck, ck, "#b9c7a8", "#8aa078", .6, 2))
    return "".join(s)


def _d_coffee(w, h):
    return (R(0, 0, w, h, "#c9a77a", WOOD_D, 1, 3) + R(w * .08, h * .12, w * .84, h * .76, "#e8edf0", "#a9b4ba", .7, 2, op=.85))


def _d_tv(w, h):
    return (R(0, 0, w, h, "#7a5a3c", "#4e3a27", 1, 1.5)
            + R(w * .2, h * .12, w * .6, h * .34, "#1f2226", "#000", .6, 1)
            + R(w * .08, h * .15, w * .07, h * .6, "#5b4430") + R(w * .85, h * .15, w * .07, h * .6, "#5b4430"))


def _d_plant(cx, cy, r):
    s = [E(cx + r * .12, cy + r * .18, r * .95, r * .85, "#000", op=.15)]
    for k in range(8):
        a = k * 45
        s.append(E(cx, cy - r * .5, r * .22, r * .55, "#6fa05f" if k % 2 else "#5c8f4f", "#3f6b3b", .5,
                   extra=f'transform="rotate({a} {_n(cx)} {_n(cy)})"'))
    s.append(C(cx, cy, r * .28, "#a9c98f", "#4e7a45", .6))
    return "".join(s)


def _d_pot_plant(cx, cy, r):
    return C(cx, cy, r * .9, "#a9764f", "#6b4a30", .8, op=1) + _d_plant(cx, cy, r * .85)


def _d_armchair(w, h, col="#a58e7a"):
    dk = _shade(col, -.2)
    return (R(0, 0, w, h, dk, "#4f4337", 1, 4) + R(w * .14, h * .26, w * .72, h * .68, _shade(col, .15), dk, .7, 3)
            + R(0, 0, w * .14, h, col, dk, .7, 3) + R(w * .86, 0, w * .14, h, col, dk, .7, 3)
            + R(w * .08, 0, w * .84, h * .24, dk, "#4f4337", .7, 3))


def _d_chair(w, h):
    return (R(0, 0, w, h, "#9a7655", "#5e4630", .9, 3) + R(w * .12, h * .28, w * .76, h * .64, "#b08b66", None, 0, 2)
            + R(0, 0, w, h * .22, "#7d5c3f", "#5e4630", .8, 2))


def _d_dtable(w, h, rnd=False):
    if rnd:
        return E(w / 2, h / 2, w / 2, h / 2, "#b98e5f", WOOD_D, 1.1) + E(w / 2, h / 2, w * .38, h * .38, "none", "#d2ab7c", .8)
    return (R(0, 0, w, h, "#b98e5f", WOOD_D, 1.1, 3) + R(w * .05, h * .08, w * .9, h * .84, "none", "#d2ab7c", .8, 2)
            + C(w * .5, h * .5, min(w, h) * .09, "#e8e2d0", "#a58e68", .6))


def _d_counter(w, h, seam=20.0):
    s = [R(0, 0, w, h, "#e7e3da", "#77746c", 1, 0.5), L(1, h - 1.6, w - 1, h - 1.6, "#bdb8ac", 1)]
    x = seam
    while x < w - 2:
        s.append(L(x, h * .1, x, h - 1.6, "#c9c4b8", .6))
        x += seam
    return "".join(s)


def _d_fridge(w, h):
    return (R(0, 0, w, h, "#d4d9dc", "#6c7378", 1, 2) + R(w * .08, h * .08, w * .84, h * .84, "none", "#aab2b7", .6, 1)
            + L(w * .08, h * .55, w * .92, h * .55, "#aab2b7", .6) + R(w * .78, h * .64, w * .06, h * .26, "#7b8489"))


def _d_sink(w, h):
    s = [R(0, 0, w, h, "#d6dadc", "#6f787d", 1, 1)]
    bw = (w - w * .18) / 2
    for i in range(2):
        bx = w * .06 + i * (bw + w * .06)
        s.append(R(bx, h * .18, bw, h * .66, "#eef2f4", "#6f787d", .8, 3))
        s.append(C(bx + bw / 2, h * .52, min(bw, h) * .07, "#9aa3a8"))
    s.append(C(w * .5, h * .1, h * .08, "#8e979c", "#5b6469", .6))
    return "".join(s)


def _d_stove(w, h):
    s = [R(0, 0, w, h, "#3a3d42", "#1f2124", 1, 1.5)]
    r = min(w, h) * .17
    for fx, fy in ((.28, .3), (.72, .3), (.28, .72), (.72, .72)):
        s.append(C(w * fx, h * fy, r, "#2a2c30", "#9aa0a6", .9))
        s.append(C(w * fx, h * fy, r * .45, "none", "#9aa0a6", .7))
    return "".join(s)


def _d_kitchen_strip(w, h, parts, seam):
    s = [_d_counter(w, h, seam)]
    for kind, x0, ww in parts:
        fn = {"fridge": _d_fridge, "sink": _d_sink, "stove": _d_stove}[kind]
        s.append(f'<g transform="translate({_n(x0)} 0)">{fn(ww, h)}</g>')
    return "".join(s)


def _d_island(w, h, seam):
    s = [_d_counter(w, h, seam)]
    r = min(h * .32, w * .08)
    for i in range(3):
        s.append(C(w * (i + 1) / 4, h + r * 1.1, r, "#8d6a49", "#5e4630", .8))
    return "".join(s)


def _d_toilet(w, h):
    return (R(w * .1, 0, w * .8, h * .28, "#fafafa", "#9aa0a6", 1, 2)
            + E(w / 2, h * .28 + h * .36, w * .42, h * .36, "#fcfcfc", "#9aa0a6", 1)
            + E(w / 2, h * .28 + h * .38, w * .28, h * .24, "#eef1f3", "#c4c9ce", .7)
            + C(w * .5, h * .12, w * .05, "#b9bfc4"))


def _d_basin(w, h):
    return (R(0, 0, w, h, "#efeae0", "#9a9486", 1, 2) + E(w / 2, h * .56, w * .3, h * .28, "#ffffff", "#9aa0a6", .9)
            + C(w / 2, h * .18, h * .07, "#8e979c") + C(w / 2, h * .56, h * .04, "#aab2b7"))


def _d_shower(w, h):
    s = [R(0, 0, w, h, "#d9e5ea", "#8fa3ad", 1)]
    for i in range(1, 4):
        s.append(L(w * i / 4, 0, w * i / 4, h, "#bccdd5", .5))
        s.append(L(0, h * i / 4, w, h * i / 4, "#bccdd5", .5))
    s.append(C(w / 2, h / 2, min(w, h) * .06, "#9fb0b8", "#6d7e87", .6))
    s.append(C(w * .18, h * .18, min(w, h) * .09, "#c8d2d8", "#6d7e87", .8))
    s.append(R(w - 3, 0, 3, h, "#bfe0ee", "#7fb4cf", .8, op=.75))
    s.append(R(0, h - 3, w, 3, "#bfe0ee", "#7fb4cf", .8, op=.75))
    return "".join(s)


def _d_shelf(w, h):
    s = [R(0, 0, w, h, "#cdb994", "#7d6b4a", 1)]
    n = max(2, int(w // 14))
    for i in range(1, n):
        s.append(L(w * i / n, 0, w * i / n, h, "#9b8860", .7))
    return "".join(s)


def _d_washer(w, h):
    return (R(0, 0, w, h, "#f2f4f5", "#8a9298", 1, 2) + C(w / 2, h * .56, min(w, h) * .3, "#cfe0ea", "#6e7b84", 1)
            + C(w / 2, h * .56, min(w, h) * .17, "#a9c2d2") + C(w * .2, h * .12, min(w, h) * .05, "#6e7b84"))


def _d_desk(w, h):
    return (R(0, 0, w, h, "#c4a074", "#7a5c3c", 1, 1.5) + R(w * .34, h * .1, w * .32, h * .09, "#1f2226", None, 0, 1)
            + R(w * .38, h * .38, w * .24, h * .12, "#d7dadd", "#8a9298", .6, 1))


def _d_swivel(w, h):
    return C(w / 2, h / 2, min(w, h) / 2, "#4f565c", "#2c3136", 1) + C(w / 2, h / 2, min(w, h) * .22, "#6b7379")


def _d_car(w, h, col="#7f8c99"):
    dk = _shade(col, -.3)
    s = []
    for fy in (.14, .72):
        for fx in (-.04, .94):
            s.append(R(w * fx, h * fy, w * .1, h * .14, "#26282b", None, 0, 2))
    s.append(R(0, h * .015, w, h * .97, col, dk, 1.2, w * .22))
    s.append(R(w * .08, h * .09, w * .84, h * .15, _shade(col, .12), None, 0, w * .12))
    s.append(P([(w * .17, h * .24), (w * .83, h * .24), (w * .89, h * .38), (w * .11, h * .38)], "#2d3946", dk, .8))
    s.append(R(w * .13, h * .38, w * .74, h * .29, _shade(col, .22), dk, .8, w * .06))
    s.append(P([(w * .11, h * .67), (w * .89, h * .67), (w * .83, h * .78), (w * .17, h * .78)], "#2d3946", dk, .8))
    s.append(E(w * .2, h * .06, w * .09, h * .02, "#f5f1d0", dk, .5))
    s.append(E(w * .8, h * .06, w * .09, h * .02, "#f5f1d0", dk, .5))
    s.append(R(w * .12, h * .95, w * .16, h * .015, "#b8322b"))
    s.append(R(w * .72, h * .95, w * .16, h * .015, "#b8322b"))
    s.append(R(-w * .045, h * .33, w * .06, h * .05, col, dk, .6, 1))
    s.append(R(w * .985, h * .33, w * .06, h * .05, col, dk, .6, 1))
    return "".join(s)


def _d_tree(cx, cy, r, seed):
    rnd = random.Random(seed)
    s = [E(cx + r * .28, cy + r * .32, r * 1.02, r * .92, "#000", op=.17)]
    s.append(C(cx, cy, r, "url(#g-tree)", "#3f6b3b", .9))
    for _ in range(13):
        a = rnd.uniform(0, 6.283)
        d = rnd.uniform(.2, .7) * r
        s.append(C(cx + d * math.cos(a), cy + d * math.sin(a), r * rnd.uniform(.22, .4),
                   rnd.choice(["#6c9c5a", "#5a8c4c", "#7cab68"]), "#3f6b3b", .4, .6))
    for _ in range(6):
        a = rnd.uniform(0, 6.283)
        d = rnd.uniform(.1, .7) * r
        s.append(C(cx + d * math.cos(a), cy + d * math.sin(a), r * .07, "#b4d79c", op=.8))
    return "".join(s)


def _d_shrub(cx, cy, r, seed):
    rnd = random.Random(seed)
    s = [E(cx + r * .2, cy + r * .25, r * 1.0, r * .85, "#000", op=.14), C(cx, cy, r, "url(#g-shrub)", "#4f7c45", .7)]
    for _ in range(4):
        a = rnd.uniform(0, 6.283)
        d = rnd.uniform(.2, .55) * r
        s.append(C(cx + d * math.cos(a), cy + d * math.sin(a), r * .3, "#86b073", op=.7))
    if rnd.random() < .5:
        for _ in range(4):
            a = rnd.uniform(0, 6.283)
            d = rnd.uniform(.2, .7) * r
            s.append(C(cx + d * math.cos(a), cy + d * math.sin(a), r * .09, rnd.choice(["#e9b8c4", "#f3e3a2"])))
    return "".join(s)


# --------------------------------------------------------------------------- #
# Room render context + furnishing logic
# --------------------------------------------------------------------------- #
_OPP = {"top": "bottom", "bottom": "top", "left": "right", "right": "left"}


def _ovl(a, b, m=0.0) -> bool:
    return a[0] - m < b[2] and a[2] + m > b[0] and a[1] - m < b[3] and a[3] + m > b[1]


class _RC:
    def __init__(self, room: _Room, ppf: float, pads, unit: str):
        self.r = room
        self.p = ppf
        self.unit = unit
        l, t, r_, b = pads
        self.ux0, self.uy0 = room.X + l, room.Y + t
        self.ux1, self.uy1 = room.X + room.W - r_, room.Y + room.H - b
        self.obst: List[Tuple[float, float, float, float]] = []
        self.win: List[Tuple[float, float, float, float]] = []
        self.under: List[str] = []
        self.out: List[str] = []
        self.label_svg = ""
        self.house_side: Optional[str] = None
        self.cars = 0

    @property
    def uw(self):
        return self.ux1 - self.ux0

    @property
    def uh(self):
        return self.uy1 - self.uy0

    def inside(self, rc):
        return (rc[0] >= self.ux0 - .5 and rc[1] >= self.uy0 - .5 and rc[2] <= self.ux1 + .5 and rc[3] <= self.uy1 + .5)

    def clear(self, rc, margin=1.0, tall=False):
        if not self.inside(rc):
            return False
        for o in self.obst:
            if _ovl(rc, o, margin):
                return False
        if tall:
            for o in self.win:
                if _ovl(rc, o, 0):
                    return False
        return True

    def wall_len(self, wall):
        return self.uh if wall in ("left", "right") else self.uw

    def wall_rect(self, wall, Ln, D, f):
        span = self.wall_len(wall)
        if Ln > span + .5 or D > (self.uw if wall in ("left", "right") else self.uh) + .5:
            return None, 0
        off = f * max(span - Ln, 0)
        if wall == "top":
            return (self.ux0 + off, self.uy0, self.ux0 + off + Ln, self.uy0 + D), 0
        if wall == "bottom":
            return (self.ux0 + off, self.uy1 - D, self.ux0 + off + Ln, self.uy1), 180
        if wall == "left":
            return (self.ux0, self.uy0 + off, self.ux0 + D, self.uy0 + off + Ln), 270
        return (self.ux1 - D, self.uy0 + off, self.ux1, self.uy0 + off + Ln), 90

    def wall_item(self, wall, Ln, D, fracs=(.5, .2, .8, 0., 1.), tall=False, margin=1.0):
        for f in fracs:
            rc, rot = self.wall_rect(wall, Ln, D, f)
            if rc and self.clear(rc, margin, tall):
                return rc, rot, f
        return None

    def add(self, rect, rot, fn, reg=True, **kw):
        self.out.append(_item(rect, rot, fn, **kw))
        if reg:
            self.obst.append(rect)

    def corner_rect(self, corner, w, h):
        x0 = self.ux0 if "left" in corner else self.ux1 - w
        y0 = self.uy0 if "top" in corner else self.uy1 - h
        return (x0, y0, x0 + w, y0 + h)

    def plant(self, r_ft=0.9, corners=("top-left", "top-right", "bottom-left", "bottom-right"), max_n=2):
        n = 0
        r = r_ft * self.p
        for cn in corners:
            if n >= max_n:
                break
            rc = self.corner_rect(cn, 2 * r, 2 * r)
            if self.clear(rc, 1.0):
                self.out.append(_d_pot_plant((rc[0] + rc[2]) / 2, (rc[1] + rc[3]) / 2, r))
                self.obst.append(rc)
                n += 1
        return n


def _furnish_bedroom(rc: _RC, seed: int):
    p = rc.p
    wft, hft = rc.uw / p, rc.uh / p
    mn = min(wft, hft)
    if mn < 4.2 or wft * hft < 30:
        return
    if mn >= 11 and wft * hft >= 180:
        bw_, bl_ = 6.0, 6.9
    elif mn >= 9:
        bw_, bl_ = 5.0, 6.7
    else:
        bw_, bl_ = 4.2, 6.4
    cands = ["left", "right", "top", "bottom"] if wft >= hft else ["top", "bottom", "left", "right"]
    colors = ["#a9b7bd", "#c7b9a5", "#b5c2b0", "#c2aab0"]
    col = colors[seed % 4]
    placed = None
    for tall in (True, False):
        for wall in cands:
            depth = rc.uw if wall in ("left", "right") else rc.uh
            if depth < (bl_ + 1.3) * p:
                continue
            res = rc.wall_item(wall, bw_ * p, bl_ * p, (.5, .25, .75, 0., 1.), tall, 1.0)
            if res:
                placed = (wall, res)
                break
        if placed:
            break
    if not placed:
        return
    wall, (brc, rot, _f) = placed
    # rug (decorative) - only where no keep-out is touched
    ext = 1.0 * p
    fwd = 2.2 * p
    if wall == "top":
        rug = (brc[0] - ext, brc[1] + bl_ * p * .38, brc[2] + ext, brc[3] + fwd)
    elif wall == "bottom":
        rug = (brc[0] - ext, brc[1] - fwd, brc[2] + ext, brc[3] - bl_ * p * .38)
    elif wall == "left":
        rug = (brc[0] + bl_ * p * .38, brc[1] - ext, brc[2] + fwd, brc[3] + ext)
    else:
        rug = (brc[0] - fwd, brc[1] - ext, brc[2] - bl_ * p * .38, brc[3] + ext)
    rug = (max(rug[0], rc.ux0), max(rug[1], rc.uy0), min(rug[2], rc.ux1), min(rug[3], rc.uy1))
    if mn >= 9 and rug[2] - rug[0] > 3 * p and rug[3] - rug[1] > 3 * p and \
            not any(_ovl(rug, o, 0) for o in rc.obst):
        rc.under.append(_item(rug, 0, _d_rug, pat=["p-carpet-a", "p-carpet-b", "p-carpet-c"][seed % 3]))
    rc.add(brc, rot, _d_bed, col=col, pillows=2 if bw_ >= 4.8 else 1)
    # side tables
    tw = 1.6 * p
    gap = 0.15 * p
    if wall in ("top", "bottom"):
        y0 = brc[1] if wall == "top" else brc[3] - tw
        sides = [(brc[0] - gap - tw, y0, brc[0] - gap, y0 + tw), (brc[2] + gap, y0, brc[2] + gap + tw, y0 + tw)]
    else:
        x0 = brc[0] if wall == "left" else brc[2] - tw
        sides = [(x0, brc[1] - gap - tw, x0 + tw, brc[1] - gap), (x0, brc[3] + gap, x0 + tw, brc[3] + gap + tw)]
    for sr in sides:
        if rc.clear(sr, .5):
            rc.add(sr, 0, _d_sidetable)
    # wardrobe
    order = [_OPP[wall]] + [w for w in ("top", "bottom", "left", "right") if w not in (wall, _OPP[wall])]
    done = False
    for Lft in (6.0, 5.0, 4.0, 3.0):
        for w in order:
            res = rc.wall_item(w, Lft * p, 2.0 * p, (.5, 0., 1., .25, .75), True, 0.9 * p)
            if res:
                wrc, wrot, _ = res
                rc.add(wrc, wrot, _d_wardrobe)
                done = True
                break
        if done:
            break


def _furnish_living(rc: _RC, seed: int):
    p = rc.p
    wft, hft = rc.uw / p, rc.uh / p
    if min(wft, hft) < 5 or wft * hft < 40:
        rc.plant(.8, max_n=1)
        return
    walls = sorted(("top", "bottom", "left", "right"), key=lambda w: -rc.wall_len(w))
    sofa_col = ["#8c98a1", "#a39485", "#8d9a8c", "#9a8f9c"][seed % 4]
    done = False
    for wall in walls:
        depth = rc.uw if wall in ("left", "right") else rc.uh
        span = rc.wall_len(wall)
        if depth < 8.5 * p or span < 5.5 * p:
            continue
        sl = (7.0 if span >= 9.5 * p else 5.8) * p
        res = rc.wall_item(wall, sl, 3.0 * p, (.5, .3, .7, .1, .9), False, 1.0)
        if not res:
            continue
        srect, srot, f = res
        seats = 3 if sl >= 6.5 * p else 2
        # coffee table
        tl, td = min(3.6 * p, sl * .55), 1.9 * p
        gap = 1.3 * p
        if wall == "top":
            crect = (0, srect[3] + gap, tl, srect[3] + gap + td)
        elif wall == "bottom":
            crect = (0, srect[1] - gap - td, tl, srect[1] - gap)
        elif wall == "left":
            crect = (srect[2] + gap, 0, srect[2] + gap + td, tl)
        else:
            crect = (srect[0] - gap - td, 0, srect[0] - gap, tl)
        if wall in ("top", "bottom"):
            cx = (srect[0] + srect[2]) / 2
            crect = (cx - tl / 2, crect[1], cx + tl / 2, crect[3])
        else:
            cy = (srect[1] + srect[3]) / 2
            crect = (crect[0], cy - tl / 2, crect[2], cy + tl / 2)
        crot = 0 if wall in ("top", "bottom") else 90
        # rug
        if wall in ("top", "bottom"):
            rr = (crect[0] - 1.6 * p, min(srect[3], crect[1]) - .2 * p if wall == "top" else crect[1] - 1.3 * p,
                  crect[2] + 1.6 * p, crect[3] + 1.3 * p if wall == "top" else srect[1] + .2 * p)
            if wall == "top":
                rr = (rr[0], srect[3] + .4 * p, rr[2], crect[3] + 1.2 * p)
            else:
                rr = (rr[0], crect[1] - 1.2 * p, rr[2], srect[1] - .4 * p)
        else:
            if wall == "left":
                rr = (srect[2] + .4 * p, crect[1] - 1.6 * p, crect[2] + 1.2 * p, crect[3] + 1.6 * p)
            else:
                rr = (crect[0] - 1.2 * p, crect[1] - 1.6 * p, srect[0] - .4 * p, crect[3] + 1.6 * p)
        rr = (max(rr[0], rc.ux0), max(rr[1], rc.uy0), min(rr[2], rc.ux1), min(rr[3], rc.uy1))
        if rr[2] - rr[0] > 3 * p and rr[3] - rr[1] > 3 * p and not any(_ovl(rr, o, 0) for o in rc.obst):
            rc.under.append(_item(rr, 0, _d_rug, pat=["p-carpet-b", "p-carpet-a", "p-carpet-c"][seed % 3]))
        rc.add(srect, srot, _d_sofa, col=sofa_col, seats=seats)
        if rc.clear(crect, 1.0):
            rc.add(crect, crot, _d_coffee)
        # TV console on the opposite wall, aligned with the sofa
        opp = _OPP[wall]
        tvl = min(span * .5, 5.5 * p)
        tvres = rc.wall_item(opp, tvl, 1.6 * p, (f, .5, .25, .75), True, 1.0) or \
            rc.wall_item(opp, tvl, 1.6 * p, (f, .5, .25, .75), False, 1.0)
        if tvres:
            trc, trot, _ = tvres
            rc.add(trc, trot, _d_tv)
        # armchairs flanking the coffee table
        ach = 2.6 * p
        cxm, cym = (crect[0] + crect[2]) / 2, (crect[1] + crect[3]) / 2
        off = tl / 2 + .8 * p + ach / 2
        if wall in ("top", "bottom"):
            spots = [((cxm - off - ach / 2, cym - ach / 2, cxm - off + ach / 2, cym + ach / 2), 270),
                     ((cxm + off - ach / 2, cym - ach / 2, cxm + off + ach / 2, cym + ach / 2), 90)]
        else:
            spots = [((cxm - ach / 2, cym - off - ach / 2, cxm + ach / 2, cym - off + ach / 2), 0),
                     ((cxm - ach / 2, cym + off - ach / 2, cxm + ach / 2, cym + off + ach / 2), 180)]
        for ar, arot in spots:
            if rc.clear(ar, 1.0):
                rc.add(ar, arot, _d_armchair)
        done = True
        break
    if not done:
        w = walls[0]
        res = rc.wall_item(w, min(rc.wall_len(w), 6 * p), 3.0 * p)
        if res:
            rc.add(res[0], res[1], _d_sofa, col=sofa_col, seats=2)
    rc.plant(.9, max_n=2)


def _furnish_dining(rc: _RC, seed: int):
    p = rc.p
    horiz = rc.uw >= rc.uh
    configs = [(6.0, 3.5, 6, False), (5.0, 3.0, 4, False), (3.6, 3.6, 4, True)]
    cs = 1.5 * p
    tuck = .35 * cs
    for Lft, Wft, nch, rnd_ in configs:
        Ln, Wd = Lft * p, Wft * p
        for hz in ((horiz, not horiz) if not rnd_ else (True,)):
            tw, th = (Ln, Wd) if hz else (Wd, Ln)
            base_cx, base_cy = (rc.ux0 + rc.ux1) / 2, (rc.uy0 + rc.uy1) / 2
            for dx, dy in ((0, 0), (-.18, 0), (.18, 0), (0, -.18), (0, .18), (-.18, -.18), (.18, .18), (-.18, .18), (.18, -.18)):
                cx, cy = base_cx + dx * rc.uw, base_cy + dy * rc.uh
                chairs = []
                if rnd_:
                    for side, (ox, oy) in {"top": (0, -1), "bottom": (0, 1), "left": (-1, 0), "right": (1, 0)}.items():
                        chairs.append((cx + ox * (tw / 2 + cs / 2 - tuck), cy + oy * (th / 2 + cs / 2 - tuck), side))
                elif hz:
                    for sx in (-Ln / 4, Ln / 4):
                        chairs += [(cx + sx, cy - Wd / 2 - cs / 2 + tuck, "top"), (cx + sx, cy + Wd / 2 + cs / 2 - tuck, "bottom")]
                    if nch == 6:
                        chairs += [(cx - Ln / 2 - cs / 2 + tuck, cy, "left"), (cx + Ln / 2 + cs / 2 - tuck, cy, "right")]
                else:
                    for sy in (-Ln / 4, Ln / 4):
                        chairs += [(cx - Wd / 2 - cs / 2 + tuck, cy + sy, "left"), (cx + Wd / 2 + cs / 2 - tuck, cy + sy, "right")]
                    if nch == 6:
                        chairs += [(cx, cy - Ln / 2 - cs / 2 + tuck, "top"), (cx, cy + Ln / 2 + cs / 2 - tuck, "bottom")]
                trect = (cx - tw / 2, cy - th / 2, cx + tw / 2, cy + th / 2)
                crects = [(a - cs / 2, b - cs / 2, a + cs / 2, b + cs / 2) for a, b, _s in chairs]
                bbox = (min([trect[0]] + [c[0] for c in crects]), min([trect[1]] + [c[1] for c in crects]),
                        max([trect[2]] + [c[2] for c in crects]), max([trect[3]] + [c[3] for c in crects]))
                if not rc.clear(bbox, 1.5):
                    continue
                for (a, b, side), cr in zip(chairs, crects):
                    rc.out.append(_item(cr, {"top": 0, "bottom": 180, "left": 270, "right": 90}[side], _d_chair))
                rc.out.append(_item(trect, 0, _d_dtable, rnd=rnd_))
                rc.obst.append(bbox)
                rc.plant(.85, max_n=1)
                return
    rc.plant(.85, max_n=1)


def _furnish_kitchen(rc: _RC, seed: int):
    p = rc.p
    D = 2.0 * p
    seam = 2.0 * p
    wft, hft = rc.uw / p, rc.uh / p
    if min(wft, hft) < 4.5:
        return
    walls = sorted(("top", "left", "right", "bottom"), key=lambda w: -rc.wall_len(w))
    want_L = min(wft, hft) >= 7.5 and max(wft, hft) >= 9

    def best_strip(wall, Lmax, fixed_f=None):
        for frac in (1.0, .85, .7, .55):
            Ln = Lmax * frac
            if Ln < 3.2 * p:
                break
            fr = (fixed_f,) if fixed_f is not None else (0., 1., .5)
            res = rc.wall_item(wall, Ln, D, fr, False, -0.5)
            if res:
                return res
        return None

    leg1 = None
    w1 = None
    for w in walls:
        r1 = best_strip(w, rc.wall_len(w))
        if r1 and r1[0][2] - r1[0][0] > 0:
            leg1, w1 = r1, w
            break
    if not leg1:
        return
    rect1, rot1, _ = leg1
    len1 = rc.wall_len(w1) if True else 0
    len1 = max(rect1[2] - rect1[0], rect1[3] - rect1[1])
    rc.obst.append(rect1)
    leg2 = None
    w2 = None
    if want_L:
        for w in [x for x in walls if x not in (w1, _OPP[w1])]:
            fixed = 1. if (w in ("left", "right") and w1 == "top") or (w in ("top", "bottom") and w1 == "left") else 0.
            Lmax = rc.wall_len(w) - D
            r2 = best_strip(w, Lmax, fixed) if Lmax >= 4 * p else None
            if r2:
                leg2, w2 = r2, w
                break
    parts1 = []
    fr_w, st_w, sk_w = 2.6 * p, 2.5 * p, 3.0 * p
    if leg2:
        rect2, rot2, _ = leg2
        len2 = max(rect2[2] - rect2[0], rect2[3] - rect2[1])
        if len1 >= fr_w + st_w + .8 * p:
            parts1 = [("fridge", 0, fr_w), ("stove", len1 - st_w, st_w)]
        elif len1 >= st_w:
            parts1 = [("stove", (len1 - st_w) / 2, st_w)]
        parts2 = [("sink", (len2 - sk_w) / 2, sk_w)] if len2 >= sk_w + .4 * p else []
        rc.out.append(_item(rect1, rot1, _d_kitchen_strip, parts=parts1, seam=seam))
        rc.out.append(_item(rect2, rot2, _d_kitchen_strip, parts=parts2, seam=seam))
        rc.obst.append(rect2)
    else:
        if len1 >= fr_w + sk_w + st_w + 1.2 * p:
            mid = fr_w + (len1 - fr_w - st_w - sk_w) / 2
            parts1 = [("fridge", 0, fr_w), ("sink", mid, sk_w), ("stove", len1 - st_w, st_w)]
        elif len1 >= sk_w + st_w + .4 * p:
            parts1 = [("sink", 0, sk_w), ("stove", len1 - st_w, st_w)]
        elif len1 >= sk_w:
            parts1 = [("sink", (len1 - sk_w) / 2, sk_w)]
        rc.out.append(_item(rect1, rot1, _d_kitchen_strip, parts=parts1, seam=seam))
    # island
    if leg2 and wft >= 11 and hft >= 11:
        zx0 = rc.ux0 + (D if "left" in (w1, w2) else 0)
        zx1 = rc.ux1 - (D if "right" in (w1, w2) else 0)
        zy0 = rc.uy0 + (D if "top" in (w1, w2) else 0)
        zy1 = rc.uy1 - (D if "bottom" in (w1, w2) else 0)
        iw, ih = 5.0 * p, 2.5 * p
        icx, icy = (zx0 + zx1) / 2, (zy0 + zy1) / 2
        irect = (icx - iw / 2, icy - ih / 2, icx + iw / 2, icy + ih / 2)
        if (zx1 - zx0) >= iw + 5.5 * p and (zy1 - zy0) >= ih + 5.5 * p and rc.clear(irect, 2.4 * p):
            rc.add(irect, 0, _d_island, seam=seam)


def _furnish_bathroom(rc: _RC, seed: int):
    p = rc.p
    wft, hft = rc.uw / p, rc.uh / p
    if min(wft, hft) < 3.2:
        return
    # shower in the corner farthest from doors
    if min(wft, hft) >= 4.8 and wft * hft >= 28:
        S = min(3.0 * p, .55 * min(rc.uw, rc.uh))
        best = None
        for corner, rot in (("top-left", 0), ("top-right", 90), ("bottom-right", 180), ("bottom-left", 270)):
            rr = rc.corner_rect(corner, S, S)
            if rc.clear(rr, 1.0):
                score = sum(1 for o in rc.obst for _ in [0] if not _ovl(rr, o, 2.5 * p))
                if best is None or score > best[0]:
                    best = (score, rr, rot)
        if best:
            rc.add(best[1], best[2], _d_shower)
    for wall in ("top", "bottom", "left", "right"):
        res = rc.wall_item(wall, 1.6 * p, 2.3 * p, (.5, .2, .8, 0., 1.), False, 1.0)
        if res:
            rc.add(res[0], res[1], _d_toilet)
            break
    for wall in ("left", "right", "bottom", "top"):
        res = rc.wall_item(wall, 1.7 * p, 1.4 * p, (.5, .2, .8, 0., 1.), False, 1.0)
        if res:
            rc.add(res[0], res[1], _d_basin)
            break


def _furnish_utility(rc: _RC, seed: int):
    p = rc.p
    if min(rc.uw, rc.uh) < 3.0 * p:
        return
    walls = sorted(("top", "bottom", "left", "right"), key=lambda w: -rc.wall_len(w))
    for w in walls:
        res = rc.wall_item(w, min(rc.wall_len(w), 6 * p) * .9, 1.2 * p, (.5, 0., 1.), False, 1.0)
        if res:
            rc.add(res[0], res[1], _d_shelf)
            break
    for cn in ("bottom-right", "bottom-left", "top-right", "top-left"):
        rr = rc.corner_rect(cn, 2.1 * p, 2.1 * p)
        if rc.clear(rr, 1.0):
            rc.add(rr, 0, _d_washer)
            break


def _furnish_study(rc: _RC, seed: int):
    p = rc.p
    if min(rc.uw, rc.uh) < 5 * p:
        return
    for w in sorted(("top", "bottom", "left", "right"), key=lambda w: -rc.wall_len(w)):
        res = rc.wall_item(w, min(5.0 * p, rc.wall_len(w) * .7), 2.2 * p, (.5, .2, .8), True, 1.0)
        if res:
            rc.add(res[0], res[1], _d_desk)
            r_ = res[0]
            cx, cy = (r_[0] + r_[2]) / 2, (r_[1] + r_[3]) / 2
            sz = 1.6 * p
            if w == "top":
                cr = (cx - sz / 2, r_[3] + .2 * p, cx + sz / 2, r_[3] + .2 * p + sz)
            elif w == "bottom":
                cr = (cx - sz / 2, r_[1] - .2 * p - sz, cx + sz / 2, r_[1] - .2 * p)
            elif w == "left":
                cr = (r_[2] + .2 * p, cy - sz / 2, r_[2] + .2 * p + sz, cy + sz / 2)
            else:
                cr = (r_[0] - .2 * p - sz, cy - sz / 2, r_[0] - .2 * p, cy + sz / 2)
            if rc.clear(cr, .3):
                rc.add(cr, 0, _d_swivel)
            break
    for w in ("left", "right", "top", "bottom"):
        res = rc.wall_item(w, min(4.0 * p, rc.wall_len(w) * .6), 1.0 * p, (.5, 0., 1.), True, 1.0)
        if res:
            rc.add(res[0], res[1], _d_shelf)
            break


def _furnish_balcony(rc: _RC, seed: int):
    rc.plant(.8, max_n=2)
    p = rc.p
    if min(rc.uw, rc.uh) >= 5 * p:
        cx, cy = (rc.ux0 + rc.ux1) / 2, (rc.uy0 + rc.uy1) / 2
        t = 1.8 * p
        trect = (cx - t / 2, cy - t / 2, cx + t / 2, cy + t / 2)
        if rc.clear(trect, 1.5 * p):
            rc.out.append(_item(trect, 0, _d_dtable, rnd=True))
            rc.obst.append(trect)


def _furnish_parking(rc: _RC, seed: int):
    p = rc.p
    uw, uh = rc.uw, rc.uh
    vertical = uh >= uw
    if rc.house_side in ("top", "bottom") and uh >= 15 * p:
        vertical = True
    elif rc.house_side in ("left", "right") and uw >= 15 * p:
        vertical = False
    short, long_ = (uw, uh) if vertical else (uh, uw)
    n = max(1, min(3, int(short // (9.0 * p))))
    cw, cl = 6.3 * p, 14.5 * p
    sc = min(1.0, (long_ - 1.6 * p) / cl, (short / n - 1.2 * p) / cw)
    if sc < .55:
        return
    cw, cl = cw * sc, cl * sc
    colors = ["#7f8c99", "#a65d57", "#8f9a8e", "#5f6b7a"]
    slot = short / n
    for i in range(n):
        if vertical:
            sx0, sy0 = rc.ux0 + slot * i, rc.uy0
            sbay = (sx0 + 2, sy0 + 2, sx0 + slot - 2, rc.uy1 - 2)
            rect = (sx0 + slot / 2 - cw / 2, rc.uy0 + (uh - cl) / 2, sx0 + slot / 2 + cw / 2, rc.uy0 + (uh + cl) / 2)
            rot = 180 if rc.house_side == "bottom" else 0
        else:
            sx0, sy0 = rc.ux0, rc.uy0 + slot * i
            sbay = (sx0 + 2, sy0 + 2, rc.ux1 - 2, sy0 + slot - 2)
            rect = (rc.ux0 + (uw - cl) / 2, sy0 + slot / 2 - cw / 2, rc.ux0 + (uw + cl) / 2, sy0 + slot / 2 + cw / 2)
            rot = 270 if rc.house_side == "left" else 90
        rc.under.append(R(sbay[0], sbay[1], sbay[2] - sbay[0], sbay[3] - sbay[1], "none", "#f6f3ec", 1.4, 1, op=.9))
        rc.out.append(_item(rect, rot, _d_car, col=colors[(seed + i) % 4]))
        rc.obst.append(rect)
    rc.cars = n


def _furnish_garden(rc: _RC, seed: int):
    p = rc.p
    rnd = random.Random(seed)
    area = (rc.uw / p) * (rc.uh / p)
    mn = min(rc.uw, rc.uh) / p
    # trees
    if mn >= 7:
        ntree = max(1, min(8, int(area / 170)))
        placed = 0
        for _ in range(120):
            if placed >= ntree:
                break
            r = rnd.uniform(2.2, 3.3) * p
            r = min(r, mn * p / 2 - .4 * p)
            cx = rnd.uniform(rc.ux0 + r + 2, rc.ux1 - r - 2) if rc.uw > 2 * r + 4 else (rc.ux0 + rc.ux1) / 2
            cy = rnd.uniform(rc.uy0 + r + 2, rc.uy1 - r - 2) if rc.uh > 2 * r + 4 else (rc.uy0 + rc.uy1) / 2
            rect = (cx - r, cy - r, cx + r, cy + r)
            if rc.clear(rect, .8 * p):
                rc.out.append(_d_tree(cx, cy, r, rnd.randint(0, 99999)))
                rc.obst.append(rect)
                placed += 1
    # shrubs and small plants
    nshr = max(2, min(14, int(area / 45)))
    placed = 0
    for _ in range(160):
        if placed >= nshr:
            break
        r = rnd.uniform(.9, 1.5) * p
        r = min(r, max(mn * p / 2 - 2, 3))
        if rc.uw < 2 * r + 2 or rc.uh < 2 * r + 2:
            continue
        edge = rnd.random() < .6
        if edge:
            side = rnd.choice(["top", "bottom", "left", "right"])
            cx = rnd.uniform(rc.ux0 + r, rc.ux1 - r)
            cy = rnd.uniform(rc.uy0 + r, rc.uy1 - r)
            if side == "top":
                cy = rc.uy0 + r + 1
            elif side == "bottom":
                cy = rc.uy1 - r - 1
            elif side == "left":
                cx = rc.ux0 + r + 1
            else:
                cx = rc.ux1 - r - 1
        else:
            cx = rnd.uniform(rc.ux0 + r, rc.ux1 - r)
            cy = rnd.uniform(rc.uy0 + r, rc.uy1 - r)
        rect = (cx - r, cy - r, cx + r, cy + r)
        if rc.clear(rect, .4 * p):
            rc.out.append(_d_shrub(cx, cy, r, rnd.randint(0, 99999)))
            rc.obst.append(rect)
            placed += 1


def _furnish_stair(rc: _RC, seed: int):
    p = rc.p
    x0, y0, x1, y1 = rc.ux0, rc.uy0, rc.ux1, rc.uy1
    w, h = x1 - x0, y1 - y0
    if min(w, h) < 2.2 * p:
        return
    vertical = h >= w
    n = max(4, int((h if vertical else w) / (1.0 * p)))
    s = [R(x0, y0, w, h, "#ece7db", "#6f6a5e", 1.4)]
    for i in range(n):
        if vertical:
            s.append(R(x0, y0 + h * i / n, w, h / n, "#ffffff" if i % 2 else "#d9d3c5", None, 0, 0, op=.28))
            s.append(L(x0, y0 + h * i / n, x1, y0 + h * i / n, "#857f72", .9))
        else:
            s.append(R(x0 + w * i / n, y0, w / n, h, "#ffffff" if i % 2 else "#d9d3c5", None, 0, 0, op=.28))
            s.append(L(x0 + w * i / n, y0, x0 + w * i / n, y1, "#857f72", .9))
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    if vertical:
        s.append(L(cx, y0 + h * .1, cx, y1 - h * .1, "#2a2d31", 1.2))
        s.append(P([(cx, y1 - h * .1), (cx - 4, y1 - h * .1 - 8), (cx + 4, y1 - h * .1 - 8)], "#2a2d31"))
        s.append(T(cx, y0 + h * .1 - 3, "UP", max(7, min(11, w * .3)), "#2a2d31", "700"))
    else:
        s.append(L(x0 + w * .1, cy, x1 - w * .1, cy, "#2a2d31", 1.2))
        s.append(P([(x1 - w * .1, cy), (x1 - w * .1 - 8, cy - 4), (x1 - w * .1 - 8, cy + 4)], "#2a2d31"))
        s.append(T(x0 + w * .1, cy - 5, "UP", max(7, min(11, h * .3)), "#2a2d31", "700", "start"))
    rc.out.append("".join(s))
    rc.obst.append((x0, y0, x1, y1))


def _d_flowerbed(cx, cy, w, h, seed):
    rnd = random.Random(seed)
    s = [R(cx - w / 2, cy - h / 2, w, h, "#6a4f3a", "#4b392a", 1, h * .45),
         R(cx - w / 2 + 2, cy - h / 2 + 2, w - 4, h - 4, "#7a5d46", None, 0, h * .4)]
    for _ in range(max(6, int(w * h / 55))):
        x = rnd.uniform(cx - w / 2 + 4, cx + w / 2 - 4)
        y = rnd.uniform(cy - h / 2 + 4, cy + h / 2 - 4)
        s.append(C(x, y, 2.6, "#5f9150", None, 0, .9))
        s.append(C(x, y, 1.7, rnd.choice(["#d96b8a", "#f2c14e", "#f1ecf5", "#c94f4f", "#9a78d6"])))
    return "".join(s)


def _stones(rect, ppf, seed):
    rnd = random.Random(seed)
    x0, y0, x1, y1 = rect
    vertical = (y1 - y0) >= (x1 - x0)
    s = []
    if vertical:
        n = max(1, int((y1 - y0) / (1.7 * ppf)))
        for i in range(n):
            cy = y0 + (i + .5) * (y1 - y0) / n
            wd, hd = (x1 - x0) * .78, 1.15 * ppf
            cx = (x0 + x1) / 2 + rnd.uniform(-.1, .1) * ppf
            s.append(R(cx - wd / 2 + 1.2, cy - hd / 2 + 1.5, wd, hd, "#000", None, 0, 3, op=.16))
            s.append(R(cx - wd / 2, cy - hd / 2, wd, hd, "#cfcbc2", "#a29e94", .9, 3))
            s.append(R(cx - wd / 2 + 2, cy - hd / 2 + 2, wd - 4, hd * .4, "#ffffff", None, 0, 2, op=.25))
    else:
        n = max(1, int((x1 - x0) / (1.7 * ppf)))
        for i in range(n):
            cx = x0 + (i + .5) * (x1 - x0) / n
            wd, hd = 1.15 * ppf, (y1 - y0) * .78
            cy = (y0 + y1) / 2 + rnd.uniform(-.1, .1) * ppf
            s.append(R(cx - wd / 2 + 1.2, cy - hd / 2 + 1.5, wd, hd, "#000", None, 0, 3, op=.16))
            s.append(R(cx - wd / 2, cy - hd / 2, wd, hd, "#cfcbc2", "#a29e94", .9, 3))
    return "".join(s)


def _yard(room_rects, park_rects, plot, porch, ent, ppf, seed):
    """Compound wall, gates, hedge, lawn trees, flower beds and a stepping-stone path
    on the part of the plot that no room covers. Returns SVG for the yard layer."""
    px0, py0, px1, py1 = plot
    p = ppf
    rnd = random.Random(seed)
    T_ = 5.0
    gaps: Dict[str, List[Tuple[float, float]]] = {"top": [], "bottom": [], "left": [], "right": []}
    gate_leaves: List[Tuple[str, float, float]] = []
    for r in park_rects:                          # driveway gate where the parking touches the boundary
        for side, hit in (("top", abs(r[1] - py0) < 3), ("bottom", abs(r[3] - py1) < 3),
                          ("left", abs(r[0] - px0) < 3), ("right", abs(r[2] - px1) < 3)):
            if hit:
                a, b = (r[0], r[2]) if side in ("top", "bottom") else (r[1], r[3])
                gaps[side].append((a + .4 * p, b - .4 * p))
                gate_leaves.append((side, a + .4 * p, b - .4 * p))
                break
    path = None
    if ent:
        axis, sgn, pcx, pcy = ent
        pwid = 3.0 * p
        if axis == "h":
            start, boundary = pcy, (py1 if sgn > 0 else py0)
            stop = boundary
            for rc_ in room_rects:
                if rc_[0] < pcx + pwid / 2 and rc_[2] > pcx - pwid / 2:
                    if sgn > 0 and start - 1 <= rc_[1] < stop:
                        stop = rc_[1]
                    if sgn < 0 and stop < rc_[3] <= start + 1:
                        stop = rc_[3]
            if abs(stop - start) >= 2.5 * p:
                path = (pcx - pwid / 2, min(start, stop), pcx + pwid / 2, max(start, stop))
                if stop == boundary:
                    side = "bottom" if sgn > 0 else "top"
                    gaps[side].append((pcx - 1.75 * p, pcx + 1.75 * p))
                    gate_leaves.append((side, pcx - 1.75 * p, pcx + 1.75 * p))
        else:
            start, boundary = pcx, (px1 if sgn > 0 else px0)
            stop = boundary
            for rc_ in room_rects:
                if rc_[1] < pcy + pwid / 2 and rc_[3] > pcy - pwid / 2:
                    if sgn > 0 and start - 1 <= rc_[0] < stop:
                        stop = rc_[0]
                    if sgn < 0 and stop < rc_[2] <= start + 1:
                        stop = rc_[2]
            if abs(stop - start) >= 2.5 * p:
                path = (min(start, stop), pcy - pwid / 2, max(start, stop), pcy + pwid / 2)
                if stop == boundary:
                    side = "right" if sgn > 0 else "left"
                    gaps[side].append((pcy - 1.75 * p, pcy + 1.75 * p))
                    gate_leaves.append((side, pcy - 1.75 * p, pcy + 1.75 * p))

    def pieces(a, b, gp):
        out, cur = [], a
        for g0, g1 in sorted(gp):
            if g0 > cur:
                out.append((cur, g0))
            cur = max(cur, g1)
        if cur < b:
            out.append((cur, b))
        return out

    wall, posts = [], []
    edges = {"top": (px0, px1, py0, True), "bottom": (px0, px1, py1, True),
             "left": (py0, py1, px0, False), "right": (py0, py1, px1, False)}
    for side, (a, b, c, horiz) in edges.items():
        for u0, u1 in pieces(a, b, gaps[side]):
            if u1 - u0 < 2:
                continue
            if horiz:
                wall.append(R(u0, c - T_ / 2, u1 - u0, T_, "#d9d4c9", "#8b867a", .8))
                wall.append(L(u0, c - T_ / 2 + 1, u1, c - T_ / 2 + 1, "#ffffff", 1, .7))
            else:
                wall.append(R(c - T_ / 2, u0, T_, u1 - u0, "#d9d4c9", "#8b867a", .8))
                wall.append(L(c - T_ / 2 + 1, u0, c - T_ / 2 + 1, u1, "#ffffff", 1, .7))
        for g0, g1 in gaps[side]:
            for u in (g0, g1):
                bx, by = (u, c) if horiz else (c, u)
                posts.append(R(bx - 5, by - 5, 10, 10, "#c4bfb3", "#7d786c", 1, 1.5))
                posts.append(R(bx - 3, by - 3, 6, 6, "#e6e2d8", None, 0, 1))
    for cx_, cy_ in ((px0, py0), (px1, py0), (px0, py1), (px1, py1)):
        posts.append(R(cx_ - 5, cy_ - 5, 10, 10, "#c4bfb3", "#7d786c", 1, 1.5))
        posts.append(R(cx_ - 3, cy_ - 3, 6, 6, "#e6e2d8", None, 0, 1))
    gates = []
    for side, g0, g1 in gate_leaves:
        horiz = side in ("top", "bottom")
        c = edges[side][2]
        n = max(3, int((g1 - g0) / 6))
        if horiz:
            gates.append(R(g0, c - 1.5, g1 - g0, 3, "#2f3338", None, 0, 1))
            for i in range(n + 1):
                gates.append(L(g0 + (g1 - g0) * i / n, c - 3, g0 + (g1 - g0) * i / n, c + 3, "#2f3338", 1.4))
        else:
            gates.append(R(c - 1.5, g0, 3, g1 - g0, "#2f3338", None, 0, 1))
            for i in range(n + 1):
                gates.append(L(c - 3, g0 + (g1 - g0) * i / n, c + 3, g0 + (g1 - g0) * i / n, "#2f3338", 1.4))

    def blocked(cx, cy, r, m=0.0):
        for rc_ in list(room_rects) + ([porch] if porch else []) + ([path] if path else []):
            dx = max(rc_[0] - cx, 0, cx - rc_[2])
            dy = max(rc_[1] - cy, 0, cy - rc_[3])
            if dx * dx + dy * dy < (r + m) ** 2:
                return True
        return False

    def in_gap(cx, cy, pad):
        for side, lst in gaps.items():
            for g0, g1 in lst:
                if side in ("top", "bottom"):
                    if g0 - pad <= cx <= g1 + pad and abs(cy - edges[side][2]) < 2.2 * p:
                        return True
                elif g0 - pad <= cy <= g1 + pad and abs(cx - edges[side][2]) < 2.2 * p:
                    return True
        return False

    hedge, deco = [], []
    # hedge just inside the boundary
    step = 1.5 * p
    for side, (a, b, c, horiz) in edges.items():
        inset = 1.0 * p
        sgn_in = 1 if side in ("top", "left") else -1
        u = a + step / 2
        while u < b:
            cx, cy = (u, c + sgn_in * inset) if horiz else (c + sgn_in * inset, u)
            if not blocked(cx, cy, .9 * p, 0) and not in_gap(cx, cy, 1.6 * p):
                hedge.append(_d_shrub(cx, cy, p * rnd.uniform(.85, 1.05), rnd.randint(0, 99999)))
            u += step
    free_ft2 = max(0.0, (px1 - px0) * (py1 - py0) / (p * p) - sum((r[2] - r[0]) * (r[3] - r[1]) for r in room_rects) / (p * p))
    placed: List[Tuple[float, float, float]] = []
    ntree = max(0, min(7, int(free_ft2 / 170)))
    for _ in range(260):
        if len(placed) >= ntree:
            break
        r = rnd.uniform(2.0, 3.0) * p
        cx = rnd.uniform(px0 + r + 1.6 * p, px1 - r - 1.6 * p) if px1 - px0 > 2 * r + 3.2 * p else (px0 + px1) / 2
        cy = rnd.uniform(py0 + r + 1.6 * p, py1 - r - 1.6 * p) if py1 - py0 > 2 * r + 3.2 * p else (py0 + py1) / 2
        if blocked(cx, cy, r, .5 * p) or in_gap(cx, cy, 3 * p):
            continue
        if any((cx - a_) ** 2 + (cy - b_) ** 2 < (r + c_ + .8 * p) ** 2 for a_, b_, c_ in placed):
            continue
        placed.append((cx, cy, r))
    beds = 0
    for _ in range(160):
        if beds >= min(3, int(free_ft2 / 120)):
            break
        cx = rnd.uniform(px0 + 3 * p, px1 - 3 * p)
        cy = rnd.uniform(py0 + 3 * p, py1 - 3 * p)
        if blocked(cx, cy, 2.4 * p, .3 * p) or in_gap(cx, cy, 3 * p) or any((cx - a_) ** 2 + (cy - b_) ** 2 < (c_ + 2.4 * p) ** 2 for a_, b_, c_ in placed):
            continue
        deco.append(_d_flowerbed(cx, cy, 4.2 * p, 1.6 * p, rnd.randint(0, 99999)))
        placed.append((cx, cy, 2.0 * p))
        beds += 1
    nshr = max(0, min(18, int(free_ft2 / 60)))
    shr = 0
    for _ in range(220):
        if shr >= nshr:
            break
        r = rnd.uniform(.8, 1.3) * p
        cx = rnd.uniform(px0 + 2 * p, px1 - 2 * p)
        cy = rnd.uniform(py0 + 2 * p, py1 - 2 * p)
        if blocked(cx, cy, r, .3 * p) or in_gap(cx, cy, 2.5 * p) or any((cx - a_) ** 2 + (cy - b_) ** 2 < (r + c_ + .3 * p) ** 2 for a_, b_, c_ in placed):
            continue
        deco.append(_d_shrub(cx, cy, r, rnd.randint(0, 99999)))
        placed.append((cx, cy, r))
        shr += 1
    trees = [_d_tree(cx, cy, r, rnd.randint(0, 99999)) for cx, cy, r in placed if r >= 2.0 * p]
    stones = _stones(path, p, seed) if path else ""
    return ('<g class="yard" pointer-events="none">' + "".join(wall) + "".join(posts) + "".join(gates) + stones
            + "".join(deco) + "".join(hedge) + "".join(trees) + "</g>")


_FURNISH = {
    "stair": _furnish_stair,
    "bedroom": _furnish_bedroom, "living": _furnish_living, "dining": _furnish_dining,
    "kitchen": _furnish_kitchen, "bathroom": _furnish_bathroom, "utility": _furnish_utility,
    "study": _furnish_study, "balcony": _furnish_balcony, "parking": _furnish_parking,
    "garden": _furnish_garden,
}


# --------------------------------------------------------------------------- #
# Room labels
# --------------------------------------------------------------------------- #

def _plan_label(rc: _RC) -> Tuple[Tuple[float, float, float, float], List[str], float, str, float]:
    r = rc.r
    aw, ah = max(r.W - 10, 10), max(r.H - 8, 8)
    name = r.name.upper()
    dims = f"{_fmt_len(r.ow, rc.unit)} \u00d7 {_fmt_len(r.oh, rc.unit)}"

    def fit(lines):
        cw = max(len(s) for s in lines)
        fs = min(14.0, aw / (cw * 0.80))
        return min(fs, ah * .8 / (len(lines) * 1.15 + 1.0))

    lines = [name]
    if fit(lines) < 9.5 and " " in name:
        parts = name.split(" ")
        best = None
        for i in range(1, len(parts)):
            a, b = " ".join(parts[:i]), " ".join(parts[i:])
            sc = abs(len(a) - len(b))
            if best is None or sc < best[0]:
                best = (sc, [a, b])
        if best and fit(best[1]) > fit(lines):
            lines = best[1]
    fs = max(fit(lines), 4.5)
    fs2 = fs * .8
    show_dims = fs >= 6 and r.H > fs * 3.2 and r.W > len(dims) * fs2 * .5
    wl = max(max(len(s) for s in lines) * fs * .80, (len(dims) * fs2 * .56 if show_dims else 0)) + 8
    hl = len(lines) * fs * 1.15 + (fs2 * 1.3 if show_dims else 0) + 5
    cands = []
    for fx, fy in ((.5, .5), (.5, .22), (.5, .78), (.22, .5), (.78, .5), (.22, .22), (.78, .22), (.22, .78), (.78, .78)):
        cx = rc.ux0 + fx * rc.uw
        cy = rc.uy0 + fy * rc.uh
        cx = min(max(cx, rc.ux0 + wl / 2), max(rc.ux1 - wl / 2, rc.ux0 + wl / 2))
        cy = min(max(cy, rc.uy0 + hl / 2), max(rc.uy1 - hl / 2, rc.uy0 + hl / 2))
        box = (cx - wl / 2, cy - hl / 2, cx + wl / 2, cy + hl / 2)
        ov = 0.0
        for o in rc.obst:
            ix = min(box[2], o[2]) - max(box[0], o[0])
            iy = min(box[3], o[3]) - max(box[1], o[1])
            if ix > 0 and iy > 0:
                ov += ix * iy
        dist = abs(fx - .5) + abs(fy - .5)
        cands.append((ov + dist * 2, box))
    cands.sort(key=lambda c: c[0])
    return cands[0][1], lines, fs, (dims if show_dims else ""), fs2


def _label_svg(box, lines, fs, dims, fs2) -> str:
    x0, y0, x1, y1 = box
    cx = (x0 + x1) / 2
    s = ['<g class="room-label" pointer-events="none">',
         R(x0, y0, x1 - x0, y1 - y0, "#ffffff", None, 0, 3, op=.72)]
    y = y0 + 2.5 + fs * .92
    for ln in lines:
        s.append(T(cx, y, ln, fs, "#2a2d31", "700", extra='letter-spacing=".4"'))
        y += fs * 1.15
    if dims:
        s.append(T(cx, y + fs2 * .12, dims, fs2, "#5d636b", "500"))
    s.append("</g>")
    return "".join(s)


# --------------------------------------------------------------------------- #
# Walls, doors, windows
# --------------------------------------------------------------------------- #

@dataclass
class _Door:
    a0: float
    a1: float
    kind: str                 # door | opening | entry
    child: Optional[int]
    sign: int                 # +1 swings toward pos side, -1 toward neg side


@dataclass
class _Seg:
    o: str                    # 'h' or 'v'
    c: float
    a: float
    b: float
    pos: Optional[int]
    neg: Optional[int]
    t: float = 4.0
    doors: List[_Door] = field(default_factory=list)
    windows: List[Tuple[float, float]] = field(default_factory=list)

    @property
    def length(self):
        return self.b - self.a

    @property
    def exterior(self):
        return self.pos is None or self.neg is None


def _build_segments(house: List[_Room]) -> List[_Seg]:
    segs: List[_Seg] = []
    for orient in ("h", "v"):
        lines: Dict[float, List[Tuple[float, float, int, str]]] = {}
        for r in house:
            if orient == "h":
                lines.setdefault(round(r.Y, 2), []).append((r.X, r.X + r.W, r.idx, "pos"))
                lines.setdefault(round(r.Y + r.H, 2), []).append((r.X, r.X + r.W, r.idx, "neg"))
            else:
                lines.setdefault(round(r.X, 2), []).append((r.Y, r.Y + r.H, r.idx, "pos"))
                lines.setdefault(round(r.X + r.W, 2), []).append((r.Y, r.Y + r.H, r.idx, "neg"))
        for c, items in lines.items():
            pts = sorted({round(v, 2) for it in items for v in (it[0], it[1])})
            pieces: List[_Seg] = []
            for a, b in zip(pts, pts[1:]):
                if b - a < .5:
                    continue
                mid = (a + b) / 2
                cov = [it for it in items if it[0] < mid < it[1]]
                if not cov:
                    continue
                pos = next((it[2] for it in cov if it[3] == "pos"), None)
                neg = next((it[2] for it in cov if it[3] == "neg"), None)
                if pieces and pieces[-1].pos == pos and pieces[-1].neg == neg and abs(pieces[-1].b - a) < .01:
                    pieces[-1].b = b
                else:
                    pieces.append(_Seg(orient, c, a, b, pos, neg))
            segs.extend(pieces)
    return segs


_PREF = {
    "bedroom": {"passage": 5, "living": 4, "dining": 3, "entry": 4, "bedroom": 1, "bathroom": 1, "study": 1, "kitchen": 0},
    "bathroom": {"bedroom": 5, "passage": 4, "living": 3, "entry": 3, "dining": 1, "study": 1, "kitchen": -2},
    "kitchen": {"dining": 5, "living": 4, "passage": 3, "utility": 2, "entry": 2, "bedroom": -1, "bathroom": -3},
    "dining": {"living": 5, "kitchen": 4, "passage": 3, "entry": 3},
    "utility": {"kitchen": 5, "passage": 3, "living": 2, "dining": 2},
}


def _plan_openings(house: List[_Room], segs: List[_Seg], ppf: float, rooms_by_idx: Dict[int, _Room]):
    """Doors (BFS from the entry room), main entry and windows. Returns entry info."""
    if not house:
        return None
    entry_room = next((r for r in house if r.kind == "entry"), None) or \
        next((r for r in house if r.kind == "living"), None)
    ext_by_room: Dict[int, List[_Seg]] = {}
    for sg in segs:
        if sg.exterior:
            owner = sg.pos if sg.pos is not None else sg.neg
            ext_by_room.setdefault(owner, []).append(sg)
    if entry_room is None or not ext_by_room.get(entry_room.idx):
        entry_room = next((r for r in house if ext_by_room.get(r.idx)), house[0])

    # ---- main entry
    entry = None
    best = None
    for sg in ext_by_room.get(entry_room.idx, []):
        if sg.length < 3.6 * ppf:
            continue
        out_sign = -1 if sg.neg is None else +1       # outward normal sign along axis
        if sg.o == "h":
            side_score = 4 if out_sign > 0 else 1
        else:
            side_score = 3 if out_sign > 0 else 2
        sc = side_score * 10 + min(sg.length / ppf, 20) * .2
        if best is None or sc > best[0]:
            best = (sc, sg, out_sign)
    if best:
        _, sg, out_sign = best
        dw = min(3.5 * ppf, sg.length - 1.0 * ppf)
        a0 = sg.a + (sg.length - dw) / 2
        d = _Door(a0, a0 + dw, "entry", entry_room.idx, -out_sign)
        sg.doors.append(d)
        entry = (sg, d, out_sign)

    # ---- interior doors via BFS
    connected = {entry_room.idx}
    remaining = {r.idx for r in house} - connected
    interior = [s for s in segs if not s.exterior and s.length >= 3.2 * ppf]

    def cand(allowed_parent):
        out = []
        for s in interior:
            if s.doors:
                continue
            for child, parent in ((s.pos, s.neg), (s.neg, s.pos)):
                if child in remaining and parent in allowed_parent:
                    ck = rooms_by_idx[child].kind
                    pk = rooms_by_idx[parent].kind
                    pref = _PREF.get(ck, {"passage": 4, "living": 4, "dining": 3, "entry": 3, "kitchen": 2}).get(pk, 1)
                    out.append((pref * 10 + min(s.length / ppf, 15), s, child, parent))
        return out

    while remaining:
        cs = cand(connected)
        if not cs:
            cs = cand(remaining)
            if not cs:
                break
            cs.sort(key=lambda c: -c[0])
            _, s, child, parent = cs[0]
            remaining.discard(parent)
            connected.add(parent)
        else:
            cs.sort(key=lambda c: -c[0])
            _, s, child, parent = cs[0]
        ck, pk = rooms_by_idx[child].kind, rooms_by_idx[parent].kind
        open_k = ("kitchen" in (ck, pk)
                  and (rooms_by_idx[child].open or rooms_by_idx[parent].open)
                  and bool({ck, pk} & {"living", "dining"}))
        stair_pair = "stair" in (ck, pk)
        if (({ck, pk} == {"living", "dining"}) or open_k or stair_pair) and s.length >= (3.2 if stair_pair else 4) * ppf:
            ow = (s.length * .8 if stair_pair else
                  min(s.length - 1.2 * ppf, s.length * .9) if open_k else min(7.0 * ppf, s.length * .7))
            a0 = s.a + (s.length - ow) / 2
            s.doors.append(_Door(a0, a0 + ow, "opening", None, 1))
        else:
            dw = min(3.0 * ppf, s.length - .9 * ppf)
            m = min(.7 * ppf, (s.length - dw) / 2)
            a0 = s.a + m
            s.doors.append(_Door(a0, a0 + dw, "door", child, +1 if s.pos == child else -1))
        remaining.discard(child)
        connected.add(child)
    # rooms without any connection: try an exterior door
    for idx in list(remaining):
        for s in ext_by_room.get(idx, []):
            if s.length >= 3.2 * ppf and not s.doors:
                dw = min(3.0 * ppf, s.length - .9 * ppf)
                a0 = s.a + (s.length - dw) / 2
                s.doors.append(_Door(a0, a0 + dw, "door", idx, +1 if s.pos == idx else -1))
                break

    # ---- windows on exterior walls
    wdef = {"bedroom": 4.5, "living": 5.5, "dining": 4.5, "kitchen": 3.5, "bathroom": 2.0,
            "study": 4.0, "utility": 2.5, "entry": 3.0}
    for idx, sl in ext_by_room.items():
        kind = rooms_by_idx[idx].kind
        if kind not in wdef:
            continue
        for s in sl:
            wlen = wdef[kind] * ppf
            if s.length < wlen + 1.4 * ppf:
                wlen = s.length * .5
            if wlen < 1.7 * ppf:
                continue
            cnt = 2 if (s.length >= 14 * ppf and kind in ("living", "bedroom", "dining")) else 1
            fracs = [.5] if cnt == 1 else [.27, .73]
            if cnt == 1:
                fracs += [.3, .7]
            for fr in fracs:
                if len(s.windows) >= cnt:
                    break
                cx = s.a + fr * s.length
                w0, w1 = cx - wlen / 2, cx + wlen / 2
                if w0 < s.a + .5 * ppf or w1 > s.b - .5 * ppf:
                    continue
                if any(w0 < d.a1 + .8 * ppf and w1 > d.a0 - .8 * ppf for d in s.doors):
                    continue
                if any(w0 < v1 + .5 * ppf and w1 > v0 - .5 * ppf for v0, v1 in s.windows):
                    continue
                s.windows.append((w0, w1))
    return entry


# --------------------------------------------------------------------------- #
# Drawing: walls / doors / windows
# --------------------------------------------------------------------------- #

def _draw_walls(segs: List[_Seg]) -> str:
    out = []
    for s in segs:
        ops = sorted(((d.a0, d.a1) for d in s.doors))
        pieces = []
        cur = s.a
        for a0, a1 in ops:
            if a0 > cur + .1:
                pieces.append((cur, a0, cur == s.a, False))
            cur = a1
        if s.b > cur + .1:
            pieces.append((cur, s.b, cur == s.a, True))
        for a, b, ext_a, ext_b in pieces:
            e0 = s.t / 2 if ext_a else 0
            e1 = s.t / 2 if (ext_b and b == s.b) else 0
            if s.o == "h":
                out.append(R(a - e0, s.c - s.t / 2, (b + e1) - (a - e0), s.t, C_WALL))
            else:
                out.append(R(s.c - s.t / 2, a - e0, s.t, (b + e1) - (a - e0), C_WALL))
        for a0, a1 in ops:               # jambs
            for pnt in (a0, a1):
                if s.o == "h":
                    out.append(L(pnt, s.c - s.t / 2, pnt, s.c + s.t / 2, "#1c1e21", 1.3))
                else:
                    out.append(L(s.c - s.t / 2, pnt, s.c + s.t / 2, pnt, "#1c1e21", 1.3))
    return "".join(out)


def _draw_door(s: _Seg, d: _Door, ppf: float) -> str:
    if d.kind == "opening":
        return ""
    wd = d.a1 - d.a0
    if s.o == "h":
        H = (d.a0, s.c)
        Cn = (d.a1, s.c)
        O = (d.a0, s.c + d.sign * wd)
    else:
        H = (s.c, d.a0)
        Cn = (s.c, d.a1)
        O = (s.c + d.sign * wd, d.a0)
    cross = (O[0] - H[0]) * (Cn[1] - H[1]) - (O[1] - H[1]) * (Cn[0] - H[0])
    sweep = 1 if cross > 0 else 0
    sec = (f'<path d="M{_n(H[0])} {_n(H[1])} L{_n(O[0])} {_n(O[1])} A{_n(wd)} {_n(wd)} 0 0 {sweep} '
           f'{_n(Cn[0])} {_n(Cn[1])} Z" fill="#ffffff" fill-opacity=".38" stroke="#6b6f76" '
           f'stroke-width=".8" stroke-dasharray="3 2"/>')
    leaf = L(H[0], H[1], O[0], O[1], "#7a5c3e", 2.4)
    hinge = C(H[0], H[1], 1.6, "#3a3d42")
    thr = L(H[0], H[1], Cn[0], Cn[1], "#a79a86", 1.2, .9)
    return f"<g>{thr}{sec}{leaf}{hinge}</g>"


def _draw_window(s: _Seg, a: float, b: float) -> str:
    t = s.t
    if s.o == "h":
        return (R(a, s.c - t / 2, b - a, t, "#eef3f6", "#2e3236", 1) +
                R(a + 1.5, s.c - t * .22, b - a - 3, t * .44, "url(#g-glass)", "#6f8798", .6) +
                L(a + 1.5, s.c, b - 1.5, s.c, "#5f7686", .8) +
                L(a, s.c - t / 2 - 1, b, s.c - t / 2 - 1, "#ffffff", 1, .8) +
                L(a, s.c + t / 2 + 1, b, s.c + t / 2 + 1, "#ffffff", 1, .8))
    return (R(s.c - t / 2, a, t, b - a, "#eef3f6", "#2e3236", 1) +
            R(s.c - t * .22, a + 1.5, t * .44, b - a - 3, "url(#g-glass)", "#6f8798", .6) +
            L(s.c, a + 1.5, s.c, b - 1.5, "#5f7686", .8) +
            L(s.c - t / 2 - 1, a, s.c - t / 2 - 1, b, "#ffffff", 1, .8) +
            L(s.c + t / 2 + 1, a, s.c + t / 2 + 1, b, "#ffffff", 1, .8))


# --------------------------------------------------------------------------- #
# Dimensions / annotations
# --------------------------------------------------------------------------- #

def _arrow(x, y, dx, dy, size=7.0):
    nx, ny = -dy, dx
    return P([(x, y), (x + dx * size + nx * size * .38, y + dy * size + ny * size * .38),
              (x + dx * size - nx * size * .38, y + dy * size - ny * size * .38)], C_INK)


def _dim_h(x0, x1, y, ref_y, text, up=True) -> str:
    s = [L(x0, ref_y, x0, y + (6 if up else -6), "#7b8087", .8), L(x1, ref_y, x1, y + (6 if up else -6), "#7b8087", .8),
         L(x0, y, x1, y, C_INK, 1), _arrow(x0, y, 1, 0), _arrow(x1, y, -1, 0)]
    tw = len(text) * 7.2 + 14
    s.append(R((x0 + x1) / 2 - tw / 2, y - 9, tw, 18, "#ffffff", None, 0, 3))
    s.append(T((x0 + x1) / 2, y + 4.2, text, 12.5, C_INK, "600"))
    return "".join(s)


def _dim_v(y0, y1, x, ref_x, text) -> str:
    s = [L(ref_x, y0, x - 6, y0, "#7b8087", .8), L(ref_x, y1, x - 6, y1, "#7b8087", .8),
         L(x, y0, x, y1, C_INK, 1), _arrow(x, y0, 0, 1), _arrow(x, y1, 0, -1)]
    tw = len(text) * 7.2 + 14
    my = (y0 + y1) / 2
    s.append(f'<g transform="translate({_n(x)} {_n(my)}) rotate(-90)">'
             + R(-tw / 2, -9, tw, 18, "#ffffff", None, 0, 3) + T(0, 4.2, text, 12.5, C_INK, "600") + "</g>")
    return "".join(s)


def _north_arrow(cx, cy, angle=0.0) -> str:
    r = 24
    return (f'<g transform="translate({_n(cx)} {_n(cy)}) rotate({_n(angle)})">'
            + C(0, 0, r, "#ffffff", "#9b9a93", 1.2)
            + P([(0, -r + 4), (r * .42, r * .55), (0, r * .22), (-r * .42, r * .55)], "#2b2e33")
            + P([(0, -r + 4), (0, r * .22), (-r * .42, r * .55)], "#ffffff", "#2b2e33", .8)
            + T(0, -r - 6, "N", 14, C_INK, "700") + "</g>")


def _scale_bar(x, y, ppu, unit) -> str:
    total_u = 10 if unit == "ft" else 3
    step = total_u / 2
    s = []
    for i in range(2):
        s.append(R(x + i * step * ppu, y, step * ppu, 5, "#2b2e33" if i == 0 else "#ffffff", "#2b2e33", 1))
    lab = "'" if unit == "ft" else " m"
    s.append(T(x, y + 17, "0", 10, C_MUTED))
    s.append(T(x + step * ppu, y + 17, f"{_n(step)}{lab}", 10, C_MUTED))
    s.append(T(x + total_u * ppu, y + 17, f"{_n(total_u)}{lab}", 10, C_MUTED))
    return "".join(s)


def _logo(x, y, s=22) -> str:
    return (R(x, y, s, s, C_ACCENT, None, 0, 5)
            + f'<path d="M{_n(x + s * .2)} {_n(y + s * .52)} L{_n(x + s * .5)} {_n(y + s * .24)} L{_n(x + s * .8)} {_n(y + s * .52)}" '
              f'fill="none" stroke="#fff" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/>'
            + R(x + s * .3, y + s * .52, s * .4, s * .28, "none", "#fff", 1.6, 1))


def _check(x, y) -> str:
    return (C(x, y, 8, "#e4f0ea", None, 0)
            + f'<polyline points="{_n(x - 3.6)},{_n(y + .2)} {_n(x - 1)},{_n(y + 3)} {_n(x + 3.8)},{_n(y - 2.8)}" '
              f'fill="none" stroke="{C_ACCENT}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>')


# --------------------------------------------------------------------------- #
# Fallback
# --------------------------------------------------------------------------- #

def _empty_svg(msg: str) -> str:
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 220" width="640" height="220" '
            f'font-family="{FONT}"><rect width="640" height="220" fill="#ffffff"/>'
            f'<text x="320" y="95" text-anchor="middle" font-size="20" font-weight="700" fill="{C_INK}">BuildPlan AI</text>'
            f'<text x="320" y="125" text-anchor="middle" font-size="14" fill="{C_MUTED}">{_x(msg)}</text>'
            f'<text x="320" y="190" text-anchor="middle" font-size="11" fill="{C_MUTED}">'
            'Conceptual visualization \u2014 not a construction-ready architectural drawing.</text></svg>')


def _simple_fallback(rooms: List[_Room], msg: str) -> str:
    """Very plain but valid rendering used only if the premium renderer raises."""
    if not rooms:
        return _empty_svg(msg)
    x0 = min(r.ox for r in rooms)
    y0 = min(r.oy for r in rooms)
    x1 = max(r.ox + r.ow for r in rooms)
    y1 = max(r.oy + r.oh for r in rooms)
    sc = min(800 / max(x1 - x0, 1), 600 / max(y1 - y0, 1))
    W, H = (x1 - x0) * sc + 40, (y1 - y0) * sc + 40
    body = []
    for r in rooms:
        a = (f'data-room-name="{_x(r.name)}" data-room-type="{_x(r.rtype)}" data-x="{_n(r.ox)}" '
             f'data-y="{_n(r.oy)}" data-width="{_n(r.ow)}" data-height="{_n(r.oh)}"')
        rx, ry, rw, rh = 20 + (r.ox - x0) * sc, 20 + (r.oy - y0) * sc, r.ow * sc, r.oh * sc
        body.append(f'<g class="floorplan-room" {a}>'
                    + R(rx, ry, rw, rh, "#f4f1ea", "#363a3f", 3, extra='class="room-rectangle"')
                    + T(rx + rw / 2, ry + rh / 2, r.name, 12, C_INK, "700") + "</g>")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_n(W)} {_n(H)}" width="{_n(W)}" height="{_n(H)}" '
            f'font-family="{FONT}"><rect width="100%" height="100%" fill="#fff"/>{"".join(body)}</svg>')


# --------------------------------------------------------------------------- #
# Main renderer
# --------------------------------------------------------------------------- #

def _render(layout: Any, args: tuple, kw: Dict[str, Any]) -> str:
    meta: Dict[str, Any] = {}
    nums: List[float] = []
    for a in args:
        if isinstance(a, dict):
            meta.update(a)
        elif isinstance(a, (int, float)) and not isinstance(a, bool):
            nums.append(float(a))
        elif a is not None:
            meta.update(_as_mapping(a))
    if isinstance(kw.get("plan"), dict):
        meta.update(kw["plan"])
    if layout is None:
        layout = kw.get("layout")
    lay_map = _as_mapping(layout) if not isinstance(layout, (list, tuple)) else {}

    raw_rooms = kw.get("rooms") or _find_rooms(layout) or _find_rooms(meta)
    rooms: List[_Room] = []
    for i, rr in enumerate(raw_rooms or []):
        r = _coerce_room(rr, len(rooms))
        if r:
            rooms.append(r)
    if not rooms:
        return _empty_svg("No rooms to display")
    try:
        return _render_rooms(rooms, lay_map, meta, nums, kw)
    except Exception as exc:  # never break the API because of artwork
        _log.exception("floorplan_svg: premium renderer failed, using plain fallback")
        return _simple_fallback(rooms, f"Rendering fallback: {exc}")


def _lookup(keys: Tuple[str, ...], *sources: Dict[str, Any]) -> Any:
    for src in sources:
        for k in keys:
            if k in src and src[k] is not None:
                return src[k]
    return None


def _render_rooms(rooms: List[_Room], lay: Dict[str, Any], meta: Dict[str, Any], nums: List[float],
                  kw: Dict[str, Any]) -> str:
    # ---------- units / plot -------------------------------------------------
    unit_raw = str(_lookup(("unit", "units"), kw, lay, meta) or "ft").lower()
    unit = "m" if unit_raw.strip() in ("m", "meter", "meters", "metre", "metres") else "ft"
    ftpu = FT_PER_M if unit == "m" else 1.0
    tol = 0.1 if unit == "ft" else 0.03

    xm = _snap([r.ox for r in rooms] + [r.ox + r.ow for r in rooms], tol)
    ym = _snap([r.oy for r in rooms] + [r.oy + r.oh for r in rooms], tol)
    keep: List[_Room] = []
    for r in rooms:
        r.x0, r.x1 = xm[r.ox], xm[r.ox + r.ow]
        r.y0, r.y1 = ym[r.oy], ym[r.oy + r.oh]
        if r.x1 - r.x0 > 1e-6 and r.y1 - r.y0 > 1e-6:
            keep.append(r)
    rooms = keep
    for i, r in enumerate(rooms):
        r.idx = i

    bx0, by0 = min(r.x0 for r in rooms), min(r.y0 for r in rooms)
    bx1, by1 = max(r.x1 for r in rooms), max(r.y1 for r in rooms)

    pw = _num(_lookup(("plot_width",), kw, lay, meta))
    ph = _num(_lookup(("plot_length", "plot_height", "plot_depth"), kw, lay, meta))
    plot = _lookup(("plot", "plot_size"), kw, lay, meta)
    if (pw is None or ph is None) and plot is not None:
        if isinstance(plot, dict):
            pw = pw or _num(plot.get("width", plot.get("w")))
            ph = ph or _num(plot.get("length", plot.get("height", plot.get("depth", plot.get("h")))))
        elif isinstance(plot, (list, tuple)) and len(plot) >= 2:
            pw, ph = pw or _num(plot[0]), ph or _num(plot[1])
        elif isinstance(plot, str):
            nn = re.findall(r"\d+(?:\.\d+)?", plot)
            if len(nn) >= 2:
                pw, ph = pw or float(nn[0]), ph or float(nn[1])
    if (pw is None or ph is None) and len(nums) >= 2:
        pw, ph = nums[0], nums[1]
    if pw is None or ph is None:
        pw = pw or _num(_lookup(("width",), lay, meta))
        ph = ph or _num(_lookup(("height", "length"), lay, meta))
    eps = tol * 2
    if pw and ph and bx0 >= -eps and by0 >= -eps and bx1 <= pw + eps and by1 <= ph + eps:
        px0, py0, px1, py1 = 0.0, 0.0, float(pw), float(ph)
    else:
        px0, py0, px1, py1 = bx0, by0, bx1, by1
    PW, PH = px1 - px0, py1 - py0

    # ---------- canvas geometry ---------------------------------------------
    M = 36
    HEAD = 92
    LEFT, RIGHT, TOPD, BOTD = 64 + (60 if kw.get("_left_wide") else 0), 100, 66, 74
    avail_w, avail_h = 800.0, 620.0
    ppf = max(7.0, min(avail_w / (PW * ftpu), avail_h / (PH * ftpu), 36.0))
    s = ppf * ftpu                      # px per layout unit
    plan_w, plan_h = PW * s, PH * s
    PX0 = M + LEFT
    PY0 = M + HEAD + TOPD
    PANEL_W = 300
    panel_x = PX0 + plan_w + RIGHT
    W = panel_x + PANEL_W + M
    plan_bottom = PY0 + plan_h

    for r in rooms:
        r.X = PX0 + (r.x0 - px0) * s
        r.Y = PY0 + (r.y0 - py0) * s
        r.W = (r.x1 - r.x0) * s
        r.H = (r.y1 - r.y0) * s

    t_ext = max(5.0, min(12.0, .55 * ppf))
    t_int = max(3.0, min(7.0, .30 * ppf))

    house = [r for r in rooms if not r.outdoor]
    outdoor = [r for r in rooms if r.outdoor]
    by_idx = {r.idx: r for r in rooms}

    segs = _build_segments(house)
    for sg in segs:
        sg.t = t_ext if sg.exterior else t_int
    entry = _plan_openings(house, segs, ppf, by_idx)
    if entry and entry[0].o == "v" and entry[2] < 0 and not kw.get("_left_wide"):
        return _render_rooms(rooms, lay, meta, nums, {**kw, "_left_wide": True})   # entry faces left: add margin

    # side flags for furniture padding
    ext_side: Dict[int, Dict[str, bool]] = {r.idx: {} for r in rooms}
    for sg in segs:
        for rid, side in ((sg.pos, "top" if sg.o == "h" else "left"), (sg.neg, "bottom" if sg.o == "h" else "right")):
            if rid is not None:
                ext_side[rid][side] = ext_side[rid].get(side, False) or sg.exterior

    ctx: Dict[int, _RC] = {}
    for r in rooms:
        if r.outdoor:
            pads = (4, 4, 4, 4)
        else:
            def pd(side):
                return (t_ext if ext_side[r.idx].get(side) else t_int) / 2 + 3
            pads = (pd("left"), pd("top"), pd("right"), pd("bottom"))
        ctx[r.idx] = _RC(r, ppf, pads, unit)

    # house side for outdoor rooms (which side touches the house)
    for r in outdoor:
        for h in house:
            if abs(h.X + h.W - r.X) < 1 and h.Y < r.Y + r.H and h.Y + h.H > r.Y:
                ctx[r.idx].house_side = ctx[r.idx].house_side or "left"
            elif abs(r.X + r.W - h.X) < 1 and h.Y < r.Y + r.H and h.Y + h.H > r.Y:
                ctx[r.idx].house_side = ctx[r.idx].house_side or "right"
            elif abs(h.Y + h.H - r.Y) < 1 and h.X < r.X + r.W and h.X + h.W > r.X:
                ctx[r.idx].house_side = ctx[r.idx].house_side or "top"
            elif abs(r.Y + r.H - h.Y) < 1 and h.X < r.X + r.W and h.X + h.W > r.X:
                ctx[r.idx].house_side = ctx[r.idx].house_side or "bottom"

    # door keep-outs + window zones
    for sg in segs:
        for d in sg.doors:
            wd = d.a1 - d.a0
            if d.kind == "opening":
                kid = next((x_ for x_ in (sg.pos, sg.neg)
                            if x_ is not None and by_idx[x_].kind == "kitchen" and by_idx[x_].open), None)
                if kid is not None and min(by_idx[kid].W, by_idx[kid].H) / ppf >= 9.0:
                    sgn = +1 if kid == sg.pos else -1
                    z = 3.3 * ppf
                    b0, b1 = sg.c + sgn * 1.3 * ppf, sg.c + sgn * 3.1 * ppf
                    c0, c1 = d.a0 + .5 * ppf, d.a1 - .5 * ppf
                    if c1 - c0 > 3 * ppf:
                        if sg.o == "h":
                            zone = (d.a0, min(sg.c, sg.c + sgn * z), d.a1, max(sg.c, sg.c + sgn * z))
                            bar = (c0, min(b0, b1), c1, max(b0, b1))
                            brot = 180 if sgn > 0 else 0
                        else:
                            zone = (min(sg.c, sg.c + sgn * z), d.a0, max(sg.c, sg.c + sgn * z), d.a1)
                            bar = (min(b0, b1), c0, max(b0, b1), c1)
                            brot = 90 if sgn > 0 else 270
                        ctx[kid].out.append(_item(bar, brot, _d_island, seam=2.0 * ppf))
                        ctx[kid].obst.append(zone)
                continue
            for rid, side_sign in ((sg.pos, +1), (sg.neg, -1)):
                if rid is None:
                    continue
                depth = wd * (1.0 if d.sign == side_sign else .7)
                if sg.o == "h":
                    rect = (d.a0, sg.c, d.a1, sg.c + side_sign * depth)
                    rect = (rect[0], min(rect[1], rect[3]), rect[2], max(rect[1], rect[3]))
                else:
                    rect = (sg.c, d.a0, sg.c + side_sign * depth, d.a1)
                    rect = (min(rect[0], rect[2]), rect[1], max(rect[0], rect[2]), rect[3])
                ctx[rid].obst.append(rect)
        for w0, w1 in sg.windows:
            for rid, side_sign in ((sg.pos, +1), (sg.neg, -1)):
                if rid is None:
                    continue
                dpt = 1.3 * ppf
                if sg.o == "h":
                    rect = (w0, sg.c, w1, sg.c + side_sign * dpt)
                    rect = (rect[0], min(rect[1], rect[3]), rect[2], max(rect[1], rect[3]))
                else:
                    rect = (sg.c, w0, sg.c + side_sign * dpt, w1)
                    rect = (min(rect[0], rect[2]), rect[1], max(rect[0], rect[2]), rect[3])
                ctx[rid].win.append(rect)

    # ---------- main entry: porch + path ------------------------------------
    porch_svg = ""
    porch_rect = None
    ent_info = None
    entry_label = ""
    path_rects: List[Tuple[float, float, float, float]] = []
    if entry:
        sg, d, out_sign = entry
        pm, pd_ = .8 * ppf, 3.2 * ppf
        if sg.o == "h":
            if out_sign > 0:
                pr = (d.a0 - pm, sg.c + sg.t / 2, d.a1 + pm, sg.c + sg.t / 2 + pd_)
            else:
                pr = (d.a0 - pm, sg.c - sg.t / 2 - pd_, d.a1 + pm, sg.c - sg.t / 2)
        else:
            if out_sign > 0:
                pr = (sg.c + sg.t / 2, d.a0 - pm, sg.c + sg.t / 2 + pd_, d.a1 + pm)
            else:
                pr = (sg.c - sg.t / 2 - pd_, d.a0 - pm, sg.c - sg.t / 2, d.a1 + pm)
        parts = [R(pr[0], pr[1], pr[2] - pr[0], pr[3] - pr[1], "url(#p-concrete)", "#8d8a82", 1.2)]
        for k in (1, 2):
            f = k / 3
            if sg.o == "h":
                yy = pr[1] + (pr[3] - pr[1]) * (f if out_sign > 0 else 1 - f)
                parts.append(L(pr[0], yy, pr[2], yy, "#a3a097", 1))
            else:
                xx = pr[0] + (pr[2] - pr[0]) * (f if out_sign > 0 else 1 - f)
                parts.append(L(xx, pr[1], xx, pr[3], "#a3a097", 1))
        porch_svg = "".join(parts)
        porch_rect = pr
        cxm, cym = (pr[0] + pr[2]) / 2, (pr[1] + pr[3]) / 2
        if sg.o == "h":
            ent_info = ("h", 1 if out_sign > 0 else -1, cxm, pr[3] if out_sign > 0 else pr[1])
        else:
            ent_info = ("v", 1 if out_sign > 0 else -1, pr[2] if out_sign > 0 else pr[0], cym)
        if sg.o == "h" and out_sign > 0:
            entry_label = _arrow(cxm, pr[3] + 4, 0, -1, 7) + T(cxm, pr[3] + 24, "MAIN ENTRY", 10.5, C_INK, "700", extra='letter-spacing="1"')
        elif sg.o == "h":
            entry_label = _arrow(cxm, pr[1] - 4, 0, 1, 7) + T(cxm, pr[1] - 14, "MAIN ENTRY", 10.5, C_INK, "700", extra='letter-spacing="1"')
        elif out_sign > 0:
            entry_label = _arrow(cxm, pr[3] + 4, 0, -1, 7) + T(cxm + 6, pr[3] + 24, "MAIN ENTRY", 10.5, C_INK, "700", extra='letter-spacing="1"')
        else:
            entry_label = _arrow(cxm, pr[3] + 4, 0, -1, 7) + T(sg.c - sg.t / 2 - 4, pr[3] + 24, "MAIN ENTRY", 10.5, C_INK, "700", "end", 'letter-spacing="1"')
        # walkway across a garden directly in front of the entry
        pwid = 3.0 * ppf
        far = 14.0 * ppf
        if sg.o == "h":
            sy = pr[3] if out_sign > 0 else pr[1]
            probe = (cxm, sy + out_sign * 3)
            wr = (cxm - pwid / 2, sy, cxm + pwid / 2, sy + out_sign * far)
            wr = (wr[0], min(wr[1], wr[3]), wr[2], max(wr[1], wr[3]))
        else:
            sx = pr[2] if out_sign > 0 else pr[0]
            probe = (sx + out_sign * 3, cym)
            wr = (sx, cym - pwid / 2, sx + out_sign * far, cym + pwid / 2)
            wr = (min(wr[0], wr[2]), wr[1], max(wr[0], wr[2]), wr[3])
        for og in outdoor:
            if og.kind == "garden" and og.X <= probe[0] <= og.X + og.W and og.Y <= probe[1] <= og.Y + og.H:
                wr = (max(wr[0], og.X), max(wr[1], og.Y), min(wr[2], og.X + og.W), min(wr[3], og.Y + og.H))
                if wr[2] - wr[0] > 4 and wr[3] - wr[1] > 4:
                    path_rects.append(wr)
        for og in outdoor:
            for rr in [pr] + path_rects:
                if _ovl(rr, (og.X, og.Y, og.X + og.W, og.Y + og.H), 0):
                    ctx[og.idx].obst.append(rr)

    # ---------- furnish + labels --------------------------------------------
    show_furn = kw.get("show_furniture", True)
    cars_total = 0
    window_total = sum(len(sg.windows) for sg in segs)
    for r in rooms:
        rc = ctx[r.idx]
        seed = _seed(r.name, r.idx, int(r.X), int(r.Y))
        if r.kind == "garden":
            box, lines, fs, dims, fs2 = _plan_label(rc)
            rc.obst.append(box)
            rc.label_svg = _label_svg(box, lines, fs, dims, fs2)
            if show_furn:
                _furnish_garden(rc, seed)
        else:
            if show_furn:
                fn = _FURNISH.get(r.kind)
                if fn:
                    fn(rc, seed)
            box, lines, fs, dims, fs2 = _plan_label(rc)
            rc.label_svg = _label_svg(box, lines, fs, dims, fs2)
        cars_total += rc.cars

    # ---------- assemble ----------------------------------------------------
    out: List[str] = []
    title = str(kw.get("title") or "2D CONCEPTUAL FLOOR PLAN")
    style = str(_lookup(("style", "architectural_style", "design_style", "house_style"), kw, lay, meta) or "Modern")
    out.append(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_n(W)} __H__" width="{_n(W)}" height="__H__" '
               f'class="buildplan-floorplan" role="img" aria-label="BuildPlan AI 2D conceptual floor plan" '
               f'style="max-width:100%;height:auto;background:#fff" font-family="{FONT}">')
    out.append("<title>BuildPlan AI \u2013 2D Conceptual Floor Plan</title>")
    out.append("<desc>Conceptual visualization \u2014 not a construction-ready architectural drawing.</desc>")
    out.append(_defs(ppf))
    out.append(f"<style>{_CSS}</style>")
    out.append(f'<rect class="board-bg" width="{_n(W)}" height="__H__" fill="url(#g-paper)"/>')
    out.append(f'<rect x="14" y="14" width="{_n(W - 28)}" height="__HB__" rx="10" fill="none" stroke="#d9d5ca" stroke-width="1.2"/>')

    # header
    out.append(_logo(M, M - 6, 24) + T(M + 34, M + 12, "BuildPlan AI", 17, C_ACCENT, "700", "start", 'letter-spacing=".5"'))
    out.append(T(M, M + 52, title.upper(), 30, C_INK, "800", "start", 'letter-spacing="1.5"'))
    out.append(L(M, M + HEAD - 8, W - M, M + HEAD - 8, C_RULE, 1.2))

    # plot ground: lawn, compound wall, gates, hedge, trees, flower beds, stepping-stone path
    out.append('<g class="plot-ground" pointer-events="none">'
               + R(PX0, PY0, plan_w, plan_h, "url(#p-grass)", None, 0, 0, op=.85)
               + R(PX0, PY0, plan_w, plan_h, "url(#p-stripes)", None, 0, 0) + "</g>")
    if kw.get("show_yard", True):
        out.append(_yard([(r.X, r.Y, r.X + r.W, r.Y + r.H) for r in rooms],
                         [(r.X, r.Y, r.X + r.W, r.Y + r.H) for r in rooms if r.kind == "parking"],
                         (PX0, PY0, PX0 + plan_w, PY0 + plan_h), porch_rect, ent_info, ppf,
                         _seed("yard", int(PW * 10), int(PH * 10), len(rooms))))

    def room_group(r: _Room) -> str:
        rc = ctx[r.idx]
        attrs = (f'data-room-name="{_x(r.name)}" data-room-type="{_x(r.rtype)}" data-x="{_n(r.ox)}" '
                 f'data-y="{_n(r.oy)}" data-width="{_n(r.ow)}" data-height="{_n(r.oh)}" '
                 f'data-name="{_x(r.name)}" data-type="{_x(r.rtype)}" data-kind="{r.kind}"'
                 + (f' data-room-id="{_x(r.rid)}"' if r.rid else ""))
        g = [f'<g class="floorplan-room room-{r.kind}" id="floorplan-room-{r.idx}" {attrs}>',
             f'<title>{_x(r.name)} \u2013 {_x(_fmt_len(r.ow, unit))} \u00d7 {_x(_fmt_len(r.oh, unit))}</title>']
        stroke = ' stroke="#8a8f86" stroke-width="1.2"' if r.outdoor else ""
        g.append(f'<rect class="room-rectangle" x="{_n(r.X)}" y="{_n(r.Y)}" width="{_n(r.W)}" height="{_n(r.H)}" '
                 f'fill="url(#{_FLOOR.get(r.kind, "p-tile")})"{stroke} {attrs}/>')
        if r.kind == "garden":
            for pr_ in path_rects:
                if _ovl(pr_, (r.X, r.Y, r.X + r.W, r.Y + r.H), 0):
                    g.append(f'<g pointer-events="none">' + R(pr_[0], pr_[1], pr_[2] - pr_[0], pr_[3] - pr_[1],
                                                               "url(#p-concrete)", "#b3afa5", 1.2, 2)
                             + "</g>")
        g.append('<g class="furniture" pointer-events="none">')
        if rc.under:
            g.append("".join(rc.under))
        g.append(f'<g filter="url(#f-furn)">{"".join(rc.out)}</g>')
        g.append("</g>")
        g.append(rc.label_svg)
        g.append("</g>")
        return "".join(g)

    for r in rooms:                      # same order as layout.rooms (frontend selects by index)
        out.append(room_group(r))
    if porch_svg:
        out.append(f'<g class="entrance-porch" pointer-events="none" filter="url(#f-furn)">{porch_svg}</g>')
    out.append(f'<g class="walls" pointer-events="none" filter="url(#f-wall)">{_draw_walls(segs)}</g>')
    ow = []
    for sg in segs:
        for a, b in sg.windows:
            ow.append(_draw_window(sg, a, b))
        for d in sg.doors:
            ow.append(_draw_door(sg, d, ppf))
    out.append(f'<g class="openings" pointer-events="none">{"".join(ow)}</g>')
    out.append(f'<g class="entry-label" pointer-events="none">{entry_label}</g>')

    # dimensions
    if kw.get("show_dimensions", True):
        out.append('<g class="dimensions" pointer-events="none">')
        out.append(_dim_h(PX0, PX0 + plan_w, PY0 - 34, PY0 - 6, _fmt_len(PW, unit)))
        out.append(_dim_v(PY0, PY0 + plan_h, PX0 - 34 - (60 if kw.get("_left_wide") else 0), PX0 - 6, _fmt_len(PH, unit)))
        out.append("</g>")
    out.append(f'<g class="north-arrow" pointer-events="none">{_north_arrow(PX0 + plan_w + RIGHT / 2, PY0 + 8, float(kw.get("north_angle", 0) or 0))}</g>')
    out.append(f'<g class="scale-bar" pointer-events="none">{_scale_bar(PX0, plan_bottom + 40, s, unit)}</g>')

    # ---------- summary panel ------------------------------------------------
    def areas(kinds):
        return [r for r in rooms if r.kind in kinds]

    beds, baths = areas(("bedroom",)), areas(("bathroom",))
    livs, kits = areas(("living",)), areas(("kitchen",))
    dins, park = areas(("dining",)), areas(("parking",))
    gards = areas(("garden",))
    plot_str = f"{_fmt_len(PW, unit)} \u00d7 {_fmt_len(PH, unit)}"
    area_u = PW * PH * (ftpu ** 2)
    if unit == "ft":
        plot_str += f"  ({int(round(PW * PH)):,} sq ft)"

    def dim_of(lst):
        return f"{_fmt_len(lst[0].ow, unit)} \u00d7 {_fmt_len(lst[0].oh, unit)}" if lst else "\u2014"

    rows = [("Plot Size", plot_str), ("Bedrooms", str(len(beds))), ("Bathrooms", str(len(baths))),
            ("Living Room", dim_of(livs)), ("Kitchen", dim_of(kits)),
            ("Parking", (f"{cars_total} car{'s' if cars_total != 1 else ''}" if cars_total else ("Provided" if park else "\u2014"))),
            ("Style", style.title() if style.islower() else style)]
    feats: List[str] = []
    if livs:
        la = livs[0].ow * livs[0].oh * (ftpu ** 2)
        feats.append("Spacious Living Room" if la >= 180 else "Living Room")
    if dins:
        feats.append("Dining Area")
    if kits:
        feats.append("Open Kitchen" if any(r.open for r in kits) else "Modern Kitchen")
    if beds:
        feats.append(f"{len(beds)} Bedroom{'s' if len(beds) != 1 else ''}")
    if baths:
        feats.append(f"{len(baths)} Bathroom{'s' if len(baths) != 1 else ''}")
    if park:
        feats.append("Car Parking")
    if gards:
        feats.append("Garden / Green Area")
    if areas(("study",)):
        feats.append("Study / Work Area")
    if areas(("utility",)):
        feats.append("Utility / Store")
    if window_total >= 2:
        feats.append("Natural Ventilation")
    covered = sum(r.ow * r.oh for r in house) * (ftpu ** 2)
    if area_u > 0 and covered / area_u >= .5:
        feats.append("Efficient Space Utilization")
    feats = feats[:11]

    py = PY0 - 40
    ph_ = 28 + 36 + len(rows) * 30 + 22 + 36 + len(feats) * 26 + 18
    pn = [f'<g class="summary-panel" pointer-events="none">',
          R(panel_x, py, PANEL_W, ph_, "#ffffff", "#e1ddd3", 1, 12, extra='filter="url(#f-card)"')]
    yy = py + 36
    pn.append(T(panel_x + 20, yy, "PLAN SUMMARY", 12.5, C_ACCENT, "800", "start", 'letter-spacing="1.6"'))
    pn.append(L(panel_x + 20, yy + 9, panel_x + PANEL_W - 20, yy + 9, C_RULE, 1))
    yy += 34
    for lab, v in rows:
        pn.append(T(panel_x + 20, yy, lab.upper(), 10.5, C_MUTED, "600", "start", 'letter-spacing=".8"'))
        pn.append(T(panel_x + PANEL_W - 20, yy, v, 13, C_INK, "700", "end"))
        pn.append(L(panel_x + 20, yy + 11, panel_x + PANEL_W - 20, yy + 11, "#efece4", 1))
        yy += 30
    yy += 18
    pn.append(T(panel_x + 20, yy, "KEY FEATURES", 12.5, C_ACCENT, "800", "start", 'letter-spacing="1.6"'))
    pn.append(L(panel_x + 20, yy + 9, panel_x + PANEL_W - 20, yy + 9, C_RULE, 1))
    yy += 34
    for f_ in feats:
        pn.append(_check(panel_x + 28, yy - 4))
        pn.append(T(panel_x + 46, yy, f_, 13, C_INK, "500", "start"))
        yy += 26
    pn.append("</g>")
    out.append("".join(pn))

    # ---------- footer / final size -----------------------------------------
    content_bottom = max(plan_bottom + BOTD, py + ph_ + 24)
    fy = content_bottom + 8
    H = fy + 52
    out.append(L(M, fy, W - M, fy, C_RULE, 1.2))
    out.append(_logo(M, fy + 14, 20) + T(M + 28, fy + 30, "BuildPlan AI", 14, C_ACCENT, "700", "start"))
    out.append(T(W - M, fy + 30, "Conceptual visualization \u2014 not a construction-ready architectural drawing.", 12.5, C_MUTED, "500", "end"))
    out.append("</svg>")
    svg = "".join(out)
    return svg.replace("__HB__", _n(H - 28)).replace("__H__", _n(H))


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #

def generate_floorplan_svg(layout: Any = None, *args: Any, **kwargs: Any) -> str:
    """Render the layout engine output as a professional 2D conceptual floor plan (SVG string).

    Parameters (all optional except the room data):
        layout        dict / list / object with the rooms (x, y, width, height, name/type)
        *args         extra dict (plan metadata such as style) or two numbers (plot width, length)
        plot_width, plot_length|plot_height, unit ("ft"|"m"), style, title,
        show_furniture, show_dimensions, north_angle
    Never raises for malformed rooms: a plain but valid SVG is returned instead.
    """
    try:
        return _render(layout, args, kwargs)
    except Exception as exc:
        _log.exception("floorplan_svg: unexpected failure")
        return _empty_svg(f"Unable to render floor plan: {exc}")


# Aliases so existing imports keep working whichever name the backend uses.
render_floorplan_svg = generate_floorplan_svg
build_floorplan_svg = generate_floorplan_svg
generate_svg = generate_floorplan_svg
render_svg = generate_floorplan_svg
floorplan_to_svg = generate_floorplan_svg
create_floorplan_svg = generate_floorplan_svg
generate_floor_plan_svg = generate_floorplan_svg


if __name__ == "__main__":  # quick manual preview: python floorplan_svg.py
    demo = {
        "plot_width": 40, "plot_length": 50, "style": "Modern",
        "rooms": [
            {"name": "Garden", "type": "garden", "x": 0, "y": 0, "width": 40, "height": 9},
            {"name": "Living Room", "type": "living", "x": 0, "y": 9, "width": 16, "height": 15},
            {"name": "Dining", "type": "dining", "x": 16, "y": 9, "width": 12, "height": 12},
            {"name": "Kitchen", "type": "kitchen", "x": 28, "y": 9, "width": 12, "height": 12},
            {"name": "Bedroom 1", "type": "bedroom", "x": 0, "y": 24, "width": 14, "height": 14},
            {"name": "Bathroom", "type": "bathroom", "x": 14, "y": 24, "width": 7, "height": 9},
            {"name": "Bedroom 2", "type": "bedroom", "x": 26, "y": 21, "width": 14, "height": 17},
            {"name": "Parking", "type": "parking", "x": 0, "y": 38, "width": 22, "height": 12},
        ],
    }
    with open("floorplan_demo.svg", "w", encoding="utf-8") as fh:
        fh.write(generate_floorplan_svg(demo))
    print("wrote floorplan_demo.svg")
