"""BuildPlan AI - zone-based conceptual layout engine (multi-floor).

Zones run from the front of the plot (y = 0, street side) to the back.

    Single floor : Parking > Living + Dining (+ Kitchen if open) (+ pooja) > Bedrooms (+ study) > Kitchen + Bathrooms
    Multi floor  : Ground  : Parking > Living + Dining (+ Kitchen if open) (+ pooja) > [Bedroom + Bath] > Kitchen/Services + Stairs
                   Upper(s): [Balcony] > Bedrooms (+ study) > Bathrooms + Stairs

OPEN KITCHEN: pass open_kitchen=True (or "open_kitchen" in extra_rooms, or use
wants_open_kitchen(text)). The kitchen is then placed in the common row, beside the
dining area, and flagged {"open": True} so the renderer draws it without a wall.

The staircase sits at the same back-right position on every floor.

IMPORTANT: this is a conceptual planning engine, NOT a construction-ready drawing.
"""

import math
import re

FT_TO_M = 0.3048

PARKING_WIDTH = 10
PARKING_DEPTH = (15, 16, 16)    # (min, ideal, max)
COMMON_DEPTH = (8, 12, 16)      # living + dining
BEDROOM_DEPTH = (9, 11, 14)
SERVICE_DEPTH = (6, 10, 14)     # kitchen + bathrooms
BALCONY_DEPTH = (4, 5, 6)
BACK_DEPTH = 8                  # fixed depth of the back row on multi-floor plans
STAIR_WIDTH = 5

MIN_PLOT_WIDTH = 9
MIN_COMMON_WIDTH = 9
MIN_OPEN_COMMON_WIDTH = 8       # living / dining when the kitchen shares their row
MIN_OPEN_KITCHEN_WIDTH = 7
MIN_BEDROOM_WIDTH = 9
MIN_KITCHEN_WIDTH = 8
MIN_BATH_WIDTH = 5

MAX_BEDROOMS = 8
MAX_BATHROOMS = 4
MAX_FLOORS = 3
MAX_BEDROOMS_PER_ROW = 3

FLOOR_NAMES = ["Ground Floor", "First Floor", "Second Floor"]

# key -> (display name, type, weight, min width in ft)
EXTRA_CATALOG = {
    "pooja":   ("Pooja Room", "pooja", 0.7, 5),
    "study":   ("Study", "study", 1.0, 8),
    "store":   ("Store Room", "store", 0.8, 5),
    "utility": ("Utility", "utility", 0.8, 5),
    "balcony": ("Balcony", "balcony", 1.0, 6),
    "play":    ("Play Room", "play", 1.0, 8),
    "theater": ("Home Theater", "theater", 1.2, 10),
}
LEISURE = ("study", "play", "theater")   # private rooms placed with the bedrooms
EXTRA_KEYWORDS = {
    "pooja":   r"pooja|puja|prayer|mandir",
    "study":   r"\bstudy\b|home office|work ?room",
    "store":   r"\bstore\b|storage|store ?room",
    "utility": r"utility|laundry|wash area",
    "balcony": r"balcon|terrace",
    "play":    r"play ?room|kids? ?(room|play)|game ?room|games room",
    "theater": r"theat(er|re)|cinema|media room",
}
OPEN_KITCHEN_RE = re.compile(r"open[ _-]?(plan[ _-]?)?kitchen|kitchen (is |that is )?open", re.I)


# ---------- helpers ----------
def extra_rooms_from_text(text):
    """Detect requested extra rooms (pooja, study, ...) in free text."""
    text = str(text or "").lower()
    return [k for k, pat in EXTRA_KEYWORDS.items() if re.search(pat, text)]


def wants_open_kitchen(text):
    """True when free text (or a key such as "open_kitchen") asks for an open kitchen."""
    return bool(OPEN_KITCHEN_RE.search(str(text or "")))


def _norm_extras(extra_rooms):
    keys = []
    for item in extra_rooms or []:
        item = str(item).strip().lower()
        found = [item] if item in EXTRA_CATALOG else extra_rooms_from_text(item)
        keys += [k for k in found if k not in keys]
    return keys


def _number(value, label):
    try:
        if isinstance(value, bool):
            raise TypeError
        num = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be a number greater than zero.") from None
    if not math.isfinite(num) or num <= 0:
        raise ValueError(f"{label} must be a number greater than zero.")
    return num


def _count(value, label, maximum):
    try:
        if isinstance(value, bool):
            raise TypeError
        num = float(value)
    except (TypeError, ValueError):
        num = float("nan")
    if not (num.is_integer() and 1 <= num <= maximum):
        raise ValueError(f"{label} must be a whole number from 1 to {maximum}.")
    return int(num)


def _item(name, kind, weight, min_width):
    return {"name": name, "type": kind, "weight": weight, "min_width": min_width}


def _extra_item(key, f):
    name, kind, weight, min_w = EXTRA_CATALOG[key]
    return _item(name, kind, weight, min_w * f)


def _scaled(depth, f):
    return tuple(d * f for d in depth)


def _dist(n, k):
    return [n // k + (1 if i < n % k else 0) for i in range(k)]


def _pack_rows(items, plot_width):
    """Split items into rows so every room keeps at least its minimum width."""
    rows, current = [], []
    for item in items:
        trial = current + [item]
        total = sum(i["weight"] for i in trial)
        fits = all(plot_width * i["weight"] / total >= i["min_width"] for i in trial)
        if fits or not current:
            current = trial
        else:
            rows.append(current)
            current = [item]
    if current:
        rows.append(current)
    return rows


def _private_rows(items, width, f):
    """Bedrooms (and study) balanced across rows."""
    if not items:
        return []
    per_row = max(1, min(MAX_BEDROOMS_PER_ROW, int(width // (MIN_BEDROOM_WIDTH * f))))
    n_rows = math.ceil(len(items) / per_row)
    base, extra = divmod(len(items), n_rows)
    rows, i = [], 0
    for r in range(n_rows):
        k = base + (1 if r < extra else 0)
        rows.append({"items": items[i:i + k], "depth": _scaled(BEDROOM_DEPTH, f)})
        i += k
    return rows


def _pair_rows(pairs, width, f):
    """Bedroom + attached bathroom pairs, balanced across rows (open-kitchen plans)."""
    if not pairs:
        return []
    per_row = max(1, min(MAX_BEDROOMS_PER_ROW, int(width // ((MIN_BEDROOM_WIDTH + MIN_BATH_WIDTH) * f))))
    n_rows = math.ceil(len(pairs) / per_row)
    base, extra = divmod(len(pairs), n_rows)
    rows, i = [], 0
    for r in range(n_rows):
        k = base + (1 if r < extra else 0)
        flat = [it for pair in pairs[i:i + k] for it in pair]
        rows.append({"items": flat, "depth": _scaled(BEDROOM_DEPTH, f)})
        i += k
    return rows


def _depths(rows, avail, unit, reserved=0.0):
    """Row depths (front to back): ideal when possible, shrink to min, grow to max."""
    if not rows:
        return []
    mins = [r["depth"][0] for r in rows]
    ideals = [r["depth"][1] for r in rows]
    maxs = [r["depth"][2] for r in rows]
    need = sum(mins)
    if need > avail + 1e-9:
        raise ValueError(
            "The requested layout does not fit within the supplied plot dimensions. "
            f"It needs a plot length of at least {need + reserved:.1f} {unit} "
            f"(the plot is {avail + reserved:.1f} {unit})."
        )
    total_ideal = sum(ideals)
    if total_ideal > avail:
        t = (avail - need) / (total_ideal - need)
        return [lo + (ide - lo) * t for lo, ide in zip(mins, ideals)]
    grow = sum(mx - ide for ide, mx in zip(ideals, maxs))
    t = min(1.0, (avail - total_ideal) / grow) if grow > 0 else 0.0
    return [ide + (mx - ide) * t for ide, mx in zip(ideals, maxs)]


def _place_floor(rows, width, length, f, unit, floor, back_items=None, stair=False):
    reserve = BACK_DEPTH * f if stair else 0.0
    depths = _depths(rows, length - reserve, unit, reserve)
    rooms, y = [], 0.0
    for row, depth in zip(rows, depths):
        row_w = min(row.get("max_width", width), width)
        tw = sum(i["weight"] for i in row["items"])
        x = 0.0
        for it in row["items"]:
            w = row_w * it["weight"] / tw
            room = {"name": it["name"], "type": it["type"], "floor": floor,
                    "x": x, "y": y, "width": w, "length": depth}
            if it.get("open"):
                room["open"] = True
            rooms.append(room)
            x += w
        y += depth
    if stair:
        sw = STAIR_WIDTH * f
        gap = (length - reserve) - y
        if gap >= 6 * f:                              # fill the empty middle with a lounge
            rooms.append({"name": "Lounge", "type": "lounge", "floor": floor,
                          "x": 0.0, "y": y, "width": width, "length": gap})
        items = back_items or [_item("Lobby", "lobby", 1.0, 0)]
        tw = sum(i["weight"] for i in items)
        x = 0.0
        for it in items:
            w = (width - sw) * it["weight"] / tw
            rooms.append({"name": it["name"], "type": it["type"], "floor": floor,
                          "x": x, "y": length - reserve, "width": w, "length": reserve})
            x += w
        rooms.append({"name": "Staircase", "type": "stair", "floor": floor,
                      "x": width - sw, "y": length - reserve, "width": sw, "length": reserve})
    return rooms


# ---------- main function ----------
def create_layout(plot_width, plot_length, bedrooms, bathrooms, parking=False,
                  living_room=True, kitchen=True, dining=True, unit="ft",
                  floors=1, extra_rooms=None, open_kitchen=False):
    """
    Zone-based conceptual layout for 1-3 floors.

    `extra_rooms`: list of keys/phrases such as ["pooja", "study"] (see
    extra_rooms_from_text). Include "open_kitchen" (or pass open_kitchen=True) to
    place the kitchen beside the dining area with no wall between them.
    Returns the ground floor in "rooms" (backward compatible) and every floor in
    "floor_plans". Raises ValueError when the request is invalid or cannot fit.
    """
    unit = str(unit).strip().lower()
    if unit not in {"ft", "m"}:
        raise ValueError('Unit must be "ft" or "m".')
    f = FT_TO_M if unit == "m" else 1.0

    width = _number(plot_width, "Plot width")
    length = _number(plot_length, "Plot length")
    beds = _count(bedrooms, "Bedrooms", MAX_BEDROOMS)
    baths = _count(bathrooms, "Bathrooms", MAX_BATHROOMS)
    n_floors = _count(floors, "Floors", MAX_FLOORS)
    extras = _norm_extras(extra_rooms)
    want_open = bool(open_kitchen) or any(wants_open_kitchen(x) for x in (extra_rooms or []))
    parking, living_room, kitchen, dining = bool(parking), bool(living_room), bool(kitchen), bool(dining)
    if width < MIN_PLOT_WIDTH * f:
        raise ValueError(f"Plot width is too narrow; at least {MIN_PLOT_WIDTH * f:.1f} {unit} is needed.")

    warnings = []
    open_k = want_open and kitchen and (living_room or dining)
    if want_open and not open_k:
        warnings.append("An open kitchen needs a living or dining area to open into; a normal kitchen was used.")

    parking_row = {"items": [_item("Parking", "parking", 1.0, 0)],
                   "depth": _scaled(PARKING_DEPTH, f), "max_width": PARKING_WIDTH * f}

    def build_common(open_flag):
        cmin = (MIN_OPEN_COMMON_WIDTH if open_flag else MIN_COMMON_WIDTH) * f
        items = ([_item("Living Room", "living", 1.4 if open_flag else 1.2, cmin)] if living_room else []) \
            + ([_item("Dining", "dining", 1.0, cmin)] if dining else [])
        if open_flag:
            items.append(dict(_item("Kitchen", "kitchen", 1.2, MIN_OPEN_KITCHEN_WIDTH * f), open=True))
        # with an open kitchen the common row is already full, so the pooja room moves to the service row
        if "pooja" in extras and not open_flag:
            items.append(_extra_item("pooja", f))
        return items

    common = build_common(open_k)
    common_groups = _pack_rows(common, width)
    if open_k and not any(len(g) > 1 and any(i["type"] == "kitchen" for i in g) for g in common_groups):
        # not enough width to put the kitchen beside the dining area: keep a normal kitchen
        open_k = False
        warnings.append("The plot is too narrow for an open kitchen beside the dining area, so a "
                        "standard kitchen was used instead.")
        common = build_common(False)
        common_groups = _pack_rows(common, width)

    kitchen_item = _item("Kitchen", "kitchen", 2.2, MIN_KITCHEN_WIDTH * f)
    kitchen_service = ([kitchen_item] if (kitchen and not open_k) else []) \
        + ([_extra_item("pooja", f)] if ("pooja" in extras and open_k) else [])
    bath = lambda n: _item(f"Bathroom {n}", "bathroom", 1.0, MIN_BATH_WIDTH * f)
    bed = lambda n, w=1.0: _item(f"Bedroom {n}", "bedroom", w, MIN_BEDROOM_WIDTH * f)
    service_depth = _scaled(SERVICE_DEPTH, f)
    common_rows = [{"items": g, "depth": _scaled(COMMON_DEPTH, f)} for g in common_groups]
    plans = []   # list of (rows, back_items)

    if n_floors == 1:
        rows = [parking_row] if parking else []
        rows += common_rows
        leisure_items = [_extra_item(k, f) for k in LEISURE if k in extras]
        base_rows = rows
        store_util = [_extra_item(k, f) for k in ("store", "utility") if k in extras]

        def single_floor_rows(attach):
            out = list(base_rows)
            if attach:       # open-kitchen plans: every bathroom is attached to a bedroom
                pairs = [[bed(i + 1, 2.0)] + ([bath(i + 1)] if i < baths else []) for i in range(beds)]
                out += _pair_rows(pairs, width, f)
                out += _private_rows(leisure_items, width, f)
                svc = kitchen_service + store_util
            else:
                out += _private_rows([bed(i + 1) for i in range(beds)] + leisure_items, width, f)
                svc = kitchen_service + store_util + [bath(i + 1) for i in range(baths)]
            out += [{"items": g, "depth": service_depth} for g in _pack_rows(svc, width)]
            return out

        attach = open_k and baths <= beds
        rows = single_floor_rows(attach)
        if attach and sum(r["depth"][0] for r in rows) > length + 1e-9:
            rows = single_floor_rows(False)        # attached baths do not fit this plot length
        if "balcony" in extras:
            warnings.append("Balcony needs an upper floor; it was not added to this single-floor plan.")
        plans.append((rows, None))
    else:
        ground_beds = 1 if beds >= 3 else 0
        upper_beds = beds - ground_beds
        up = min(n_floors - 1, max(1, upper_beds))
        if up < n_floors - 1:
            warnings.append(f"Only {up + 1} floors are needed for this brief, so the plan uses {up + 1}.")
        n_floors = up + 1
        bed_split = _dist(upper_beds, up)
        bath_split = _dist(baths - 1, up)
        leisure = [[] for _ in range(up)]
        for i, k in enumerate(k for k in LEISURE if k in extras):
            leisure[i % up].append(k)           # one bathroom always stays on the ground floor
        bed_no = 1

        rows = [parking_row] if parking else []
        rows += common_rows
        service = kitchen_service + [_extra_item(k, f) for k in ("store", "utility") if k in extras]
        if ground_beds:
            rows.append({"items": [bed(1, 2.0), bath(1)], "depth": _scaled(BEDROOM_DEPTH, f)})
            bed_no = 2
        else:
            service.append(bath(1))
        groups = _pack_rows(service, width - STAIR_WIDTH * f)
        back = groups.pop() if groups else []
        rows += [{"items": g, "depth": service_depth} for g in groups]
        plans.append((rows, back))

        bath_no = 2
        for k in range(up):
            items = []
            for _ in range(bed_split[k]):
                items.append(bed(bed_no)); bed_no += 1
            items += [_extra_item(x, f) for x in leisure[k]]
            rows = []
            if k == up - 1 and "balcony" in extras:
                rows.append({"items": [_extra_item("balcony", f)], "depth": _scaled(BALCONY_DEPTH, f)})
            rows += _private_rows(items, width, f)
            baths_k = []
            for _ in range(bath_split[k]):
                baths_k.append(bath(bath_no)); bath_no += 1
            groups = _pack_rows(baths_k, width - STAIR_WIDTH * f)
            back = groups.pop() if groups else []
            rows += [{"items": g, "depth": service_depth} for g in groups]
            plans.append((rows, back))

    stair = n_floors > 1
    floor_rooms = [_place_floor(r, width, length, f, unit, i, back_items=b, stair=stair)
                   for i, (r, b) in enumerate(plans)]

    # ---------- safety checks: never return a wrong plan silently ----------
    eps = 1e-6
    for rooms in floor_rooms:
        for r in rooms:
            if (r["x"] < -eps or r["y"] < -eps or r["width"] <= 0 or r["length"] <= 0
                    or r["x"] + r["width"] > width + eps or r["y"] + r["length"] > length + eps):
                raise RuntimeError(f"Internal layout error: {r['name']} falls outside the plot.")
        for i, a in enumerate(rooms):
            for b in rooms[i + 1:]:
                if (a["x"] < b["x"] + b["width"] - eps and b["x"] < a["x"] + a["width"] - eps
                        and a["y"] < b["y"] + b["length"] - eps and b["y"] < a["y"] + a["length"] - eps):
                    raise RuntimeError(f"Internal layout error: {a['name']} overlaps {b['name']}.")
    flat = [r for rooms in floor_rooms for r in rooms]
    if (sum(r["type"] == "bedroom" for r in flat) != beds
            or sum(r["type"] == "bathroom" for r in flat) != baths):
        raise RuntimeError("Internal layout error: bedroom/bathroom count does not match the request.")
    for k in extras:
        if k == "balcony" and n_floors == 1:
            continue
        if not any(r["type"] == EXTRA_CATALOG[k][1] for r in flat):
            raise RuntimeError(f"Internal layout error: {EXTRA_CATALOG[k][0]} was not placed.")
    if kitchen and sum(r["type"] == "kitchen" for r in flat) != 1:
        raise RuntimeError("Internal layout error: the kitchen was not placed exactly once.")

    to_sqft = 1.0 / (f * f)
    plot_area = width * length
    occupied = sum(r["width"] * r["length"] for r in floor_rooms[0])
    built_up = sum(r["width"] * r["length"] for r in flat)
    for r in flat:
        for key in ("x", "y", "width", "length"):
            r[key] = round(r[key], 2)

    return {
        "plot": {"width": width, "length": length, "unit": unit, "area_sqft": round(plot_area * to_sqft, 2)},
        "y_zero_is": "front",
        "floors": n_floors,
        "rooms": floor_rooms[0],                       # ground floor (backward compatible)
        "floor_plans": [{"floor": i, "name": FLOOR_NAMES[i], "rooms": rooms}
                        for i, rooms in enumerate(floor_rooms)],
        "extras": extras,
        "open_kitchen": bool(open_k),
        "warnings": warnings,
        "occupied_area_sqft": round(occupied * to_sqft, 2),
        "built_up_area_sqft": round(built_up * to_sqft, 2),
        "open_area_sqft": round(max(0.0, plot_area - occupied) * to_sqft, 2),
        "conceptual": True,
        "note": ("This layout is a conceptual planning visualization and is not a "
                 "construction-ready architectural drawing."),
    }
