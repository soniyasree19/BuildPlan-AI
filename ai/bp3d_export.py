"""
bp3d_export.py - gives the 3D viewer the SAME doors, windows, open-kitchen openings, main entry
and furniture that the 2D floor plan uses, WITHOUT editing ai/floorplan_svg.py.

How it works: importing this module wraps three internal functions of floorplan_svg
(_item, _plan_openings, _render_rooms). The 2D drawing is produced exactly as before; afterwards a hidden
<g id="bp3d-data"> element (doors / windows / openings / furniture, in layout units) is added to the SVG.

Enable (one line, near the top of backend.py, before the first plan is generated):
    import ai.bp3d_export  # noqa: F401
Disable: delete that line.  Nothing else changes.
"""
import json
import logging
from html import escape as _esc

try:
    from ai import floorplan_svg as fp          # normal layout: ai/floorplan_svg.py
except ImportError:                              # run from inside the ai/ folder
    import floorplan_svg as fp

_log = logging.getLogger(__name__)
_STATE = {"house": None, "segs": None}
_REC = []                                        # (function name, rect px, rotation, options)


def _x(s):
    return _esc(str(s), quote=True)


def _install():
    if getattr(fp, "_bp3d_export_installed", False):
        return
    orig_item, orig_plan, orig_render = fp._item, fp._plan_openings, fp._render_rooms

    def _item(rect, rot, fn, **kw):
        _REC.append((getattr(fn, "__name__", "?"), tuple(rect), rot, dict(kw)))
        return orig_item(rect, rot, fn, **kw)

    def _plan_openings(house, segs, ppf, rooms_by_idx):
        entry = orig_plan(house, segs, ppf, rooms_by_idx)
        _STATE["house"], _STATE["segs"] = house, segs      # same objects the renderer draws from
        return entry

    def _render_rooms(rooms, lay, meta, nums, kw):
        _REC.clear()
        _STATE["house"] = _STATE["segs"] = None
        svg = orig_render(rooms, lay, meta, nums, kw)
        if "bp3d-data" in svg:                              # nested call (entry on the left) already added it
            return svg
        try:
            block = _export(lay, meta, kw)
        except Exception:                                   # never break the 2D drawing
            _log.exception("bp3d_export: 3D export skipped")
            return svg
        i = svg.rfind("</svg>")
        return svg if (i < 0 or not block) else svg[:i] + block + svg[i:]

    fp._item, fp._plan_openings, fp._render_rooms = _item, _plan_openings, _render_rooms
    fp._bp3d_export_installed = True


def _export(lay, meta, kw):
    house, segs = _STATE["house"], _STATE["segs"]
    if not house or segs is None:
        return ""
    # pixel -> layout-unit mapping, derived from any house room (each has both pixel and unit coordinates)
    r0 = next((r for r in house if r.x1 > r.x0 and r.y1 > r.y0 and r.W > 0 and r.H > 0), None)
    if r0 is None:
        return ""
    sx, sy = r0.W / (r0.x1 - r0.x0), r0.H / (r0.y1 - r0.y0)

    def ux(v):
        return r0.x0 + (v - r0.X) / sx

    def uy(v):
        return r0.y0 + (v - r0.Y) / sy

    ops = []
    for sg in segs:
        cc, ca = (uy, ux) if sg.o == "h" else (ux, uy)
        for d in sg.doors:
            ops.append({"k": d.kind, "o": sg.o, "c": round(cc(sg.c), 3),
                        "a": round(ca(d.a0), 3), "b": round(ca(d.a1), 3), "s": d.sign})
        for w0, w1 in sg.windows:
            ops.append({"k": "window", "o": sg.o, "c": round(cc(sg.c), 3),
                        "a": round(ca(w0), 3), "b": round(ca(w1), 3), "s": 0})
    furn = []
    for name, rc, rot, kw_ in _REC:
        opts = {}
        for k, v in kw_.items():
            if k == "parts":
                opts[k] = [[p[0], round(p[1] / sx, 3), round(p[2] / sx, 3)] for p in v]
            elif k == "seam":
                continue                                    # pixel-based, not needed in 3D
            elif isinstance(v, (str, int, float, bool)):
                opts[k] = v
        furn.append({"f": name, "rot": rot, "kw": opts,
                     "r": [round(ux(rc[0]), 3), round(uy(rc[1]), 3), round(ux(rc[2]), 3), round(uy(rc[3]), 3)]})
    unit_raw = str(fp._lookup(("unit", "units"), kw, lay, meta) or "ft").lower().strip()
    unit = "m" if unit_raw in ("m", "meter", "meters", "metre", "metres") else "ft"
    return ('<g id="bp3d-data" display="none" pointer-events="none" data-unit="' + unit
            + '" data-openings="' + _x(json.dumps(ops, separators=(",", ":")))
            + '" data-furniture="' + _x(json.dumps(furn, separators=(",", ":"))) + '"/>')


_install()