# ============================================================
# BUILDPLAN AI - MULTI-FLOOR LAYOUT VALIDATOR
# ============================================================
# validate_multifloor_layout(layout, plan) checks the output of
# layout_engine.create_layout() on every floor and returns a list of
# {"name", "status", "message"} results, like validator.py does.

import math

from ai.layout_engine import EXTRA_CATALOG
from ai.validator import (
    AREA_SLACK, FAIL, FT_TO_M, INFO, PASS, TOLERANCE, WARNING,
    _is_number, _result, _room_kind, _room_name, rectangles_overlap,
)


def _floor_list(layout):
    plans = layout.get("floor_plans")
    if plans is None:
        plans = [{"name": "Ground Floor", "rooms": layout.get("rooms")}]
    return plans


def _structure_problems(layout):
    if not isinstance(layout, dict):
        return ["the layout must be a dictionary"]
    problems = []
    plot = layout.get("plot")
    if not (isinstance(plot, dict) and _is_number(plot.get("width"))
            and _is_number(plot.get("length"))):
        problems.append("the plot needs numeric 'width' and 'length'")
    plans = _floor_list(layout)
    if not isinstance(plans, list) or not plans:
        return problems + ["'floor_plans' must be a non-empty list"]
    for n, floor in enumerate(plans, 1):
        rooms = floor.get("rooms") if isinstance(floor, dict) else None
        if not isinstance(rooms, list) or not rooms:
            problems.append(f"floor {n} has no rooms")
            continue
        for i, room in enumerate(rooms, 1):
            if not isinstance(room, dict) or not all(
                    _is_number(room.get(k)) for k in ("x", "y", "width", "length")):
                problems.append(f"floor {n}, room {i} needs numeric x, y, width and length")
    return problems[:5]


def validate_multifloor_layout(layout, plan=None):
    """Checks every floor: sizes, boundary, overlaps, area, staircase, and (with a plan) the request."""
    problems = _structure_problems(layout)
    if problems:
        return [_result("Layout structure", FAIL, "Invalid layout: " + "; ".join(problems) + ".")]

    plot = layout["plot"]
    width, length = plot["width"], plot["length"]
    unit = str(plot.get("unit") or "ft").lower()
    to_sqft = 1 / (FT_TO_M ** 2) if unit == "m" else 1.0
    floors = [(f.get("name") or f"Floor {n}", f["rooms"])
              for n, f in enumerate(_floor_list(layout), 1)]
    results = []

    # ---- plot ----
    if width > 0 and length > 0:
        results.append(_result("Layout plot dimensions", PASS,
                               f"Layout uses a {width:g} × {length:g} {unit} plot with {len(floors)} floor(s)."))
    else:
        results.append(_result("Layout plot dimensions", FAIL, "Plot dimensions must be positive."))

    # ---- room sizes, boundary and overlaps on every floor ----
    bad_size, outside, overlaps = [], [], []
    for floor_name, rooms in floors:
        for i, room in enumerate(rooms, 1):
            label = f"{floor_name}: {_room_name(room, i)}"
            if room["width"] <= 0 or room["length"] <= 0:
                bad_size.append(label)
            if (room["x"] < -TOLERANCE or room["y"] < -TOLERANCE
                    or room["x"] + room["width"] > width + TOLERANCE
                    or room["y"] + room["length"] > length + TOLERANCE):
                outside.append(label)
        for i in range(len(rooms)):
            for j in range(i + 1, len(rooms)):
                if rectangles_overlap(rooms[i], rooms[j]):
                    overlaps.append(f"{floor_name}: {_room_name(rooms[i], i + 1)} / "
                                    f"{_room_name(rooms[j], j + 1)}")
    for name, found, ok, bad in (
        ("Room dimensions", bad_size, "All rooms on every floor have positive dimensions.",
         "Rooms with zero or negative dimensions: "),
        ("Plot boundary check", outside, "All rooms are inside the plot boundary on every floor.",
         "Rooms extending outside the plot: "),
        ("Room overlap check", overlaps, "No rooms overlap on any floor.", "Overlapping rooms: "),
    ):
        results.append(_result(name, FAIL, bad + ", ".join(found)) if found
                       else _result(name, PASS, ok))

    # ---- floor area (in the plot's own unit, so metres work too) ----
    available = width * length
    areas = [(name, sum(r["width"] * r["length"] for r in rooms)) for name, rooms in floors]
    too_big = [f"{name} ({area * to_sqft:,.0f} sq.ft)"
               for name, area in areas if area > available * AREA_SLACK]
    if too_big:
        results.append(_result("Floor area check", FAIL,
                               "Room area exceeds the plot area on: " + ", ".join(too_big) + "."))
    else:
        built_up = sum(area for _, area in areas)
        results.append(_result("Floor area check", PASS,
                               f"Built-up area is {built_up * to_sqft:,.0f} sq.ft across {len(floors)} "
                               f"floor(s) on a {available * to_sqft:,.0f} sq.ft plot."))

    # ---- staircase: one per floor, in the same place ----
    if len(floors) > 1:
        stairs = [(name, [r for r in rooms if _room_kind(r) == "stair"]) for name, rooms in floors]
        missing = [name for name, found in stairs if len(found) != 1]
        if missing:
            results.append(_result("Staircase check", FAIL,
                                   "Each floor needs exactly one staircase. Check: " + ", ".join(missing) + "."))
        else:
            ref = stairs[0][1][0]
            moved = [name for name, found in stairs[1:]
                     if any(not math.isclose(found[0][k], ref[k], abs_tol=TOLERANCE)
                            for k in ("x", "y", "width", "length"))]
            if moved:
                results.append(_result("Staircase check", FAIL,
                                       "The staircase is not in the same position on: " + ", ".join(moved) + "."))
            else:
                results.append(_result("Staircase check", PASS,
                                       "The staircase is in the same position on every floor."))

    # ---- notes from the layout engine ----
    for note in layout.get("warnings") or []:
        results.append(_result("Layout note", INFO, str(note)))

    if plan is not None:
        results.extend(_check_against_plan(plan, layout, floors, unit))
    return results


def _get(obj, *paths, default=None):
    """First value found along the given paths (works for objects and dicts),
    e.g. _get(plan, "plot.width_ft", "plot_width")."""
    for path in paths:
        value = obj
        try:
            for part in path.split("."):
                value = value[part] if isinstance(value, dict) else getattr(value, part)
        except (AttributeError, KeyError, TypeError):
            continue
        if value is not None:
            return value
    return default


def _to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _check_against_plan(plan, layout, floors, unit):
    """Compare the layout with the request. `plan` can be the HousePlan model or any
    simple object/dict with similar fields; a check is skipped when the plan does
    not carry the value it needs."""
    results = []
    plot = layout["plot"]
    factor = FT_TO_M if unit == "m" else 1.0

    # plot size (the plan is in feet)
    plan_w = _to_float(_get(plan, "plot.width_ft", "plot_width", "width_ft", "width"))
    plan_l = _to_float(_get(plan, "plot.length_ft", "plot_length", "length_ft", "length"))
    if plan_w is not None and plan_l is not None:
        if (math.isclose(plot["width"], plan_w * factor, rel_tol=1e-3, abs_tol=TOLERANCE)
                and math.isclose(plot["length"], plan_l * factor, rel_tol=1e-3, abs_tol=TOLERANCE)):
            results.append(_result("Layout matches plan plot", PASS,
                                   "Layout plot size matches the requested plot."))
        else:
            results.append(_result("Layout matches plan plot", FAIL,
                                   f"Layout plot is {plot['width']:g} × {plot['length']:g} {unit}, but the "
                                   f"plan is {plan_w:g} × {plan_l:g} ft."))

    # bedroom and bathroom totals across all floors
    all_rooms = [r for _, rooms in floors for r in rooms]
    for name, kind, label, paths in (
        ("Bedroom count", "bedroom", "bedroom(s)", ("rooms.bedrooms", "bedrooms")),
        ("Bathroom count", "bathroom", "bathroom(s)", ("rooms.bathrooms", "bathrooms")),
    ):
        requested = _to_float(_get(plan, *paths))
        if requested is None:
            continue
        requested = int(requested)
        found = sum(1 for r in all_rooms if _room_kind(r) == kind)
        if found == requested:
            results.append(_result(name, PASS, f"Layout has {found} {label} in total, as requested."))
        else:
            results.append(_result(name, FAIL,
                                   f"Layout has {found} {label} in total but {requested} were requested."))

    # ground floor: parking, living room, kitchen, dining
    ground = {_room_kind(r) for r in floors[0][1]}
    for kind, label, paths in (
        ("parking", "Parking", ("parking",)),
        ("living", "Living room", ("rooms.living_room", "living_room")),
        ("kitchen", "Kitchen", ("rooms.kitchen", "kitchen")),
        ("dining", "Dining area", ("rooms.dining", "dining")),
    ):
        requested = _get(plan, *paths)
        if requested is None:
            continue
        present = kind in ground
        if requested and present:
            results.append(_result(f"{label} in layout", PASS, f"{label} is on the ground floor."))
        elif requested:
            results.append(_result(f"{label} in layout", FAIL,
                                   f"{label} was requested but is missing from the ground floor."))
        elif present:
            results.append(_result(f"{label} in layout", WARNING,
                                   f"{label} is in the layout but was not requested."))

    # extra rooms (pooja, study, balcony, ...)
    everywhere = {_room_kind(r) for r in all_rooms}
    for key in _get(plan, "rooms.extras", "extras", default=[]) or []:
        key = str(key).strip().lower()
        if key not in EXTRA_CATALOG:
            continue
        label, kind = EXTRA_CATALOG[key][0], EXTRA_CATALOG[key][1]
        if kind in everywhere:
            results.append(_result(f"{label} in layout", PASS, f"{label} is in the layout."))
        elif key == "balcony" and len(floors) == 1:
            results.append(_result(f"{label} in layout", INFO,
                                   "A balcony needs an upper floor, so it was not added to this "
                                   "single-floor plan."))
        else:
            results.append(_result(f"{label} in layout", FAIL,
                                   f"{label} was requested but is missing from the layout."))

    # a bathroom should always be reachable on the ground floor
    if len(floors) > 1:
        if "bathroom" in ground:
            results.append(_result("Ground floor bathroom", PASS, "There is a bathroom on the ground floor."))
        else:
            results.append(_result("Ground floor bathroom", WARNING, "There is no bathroom on the ground floor."))

    # floors
    planned = _to_float(_get(plan, "floors", "num_floors"))
    if planned is not None:
        planned = int(planned)
        if len(floors) == planned:
            results.append(_result("Floors in layout", PASS, f"Layout has {len(floors)} floor(s) as requested."))
        else:
            results.append(_result("Floors in layout", INFO,
                                   f"The plan requests {planned} floor(s) but the layout uses {len(floors)}."))
    return results