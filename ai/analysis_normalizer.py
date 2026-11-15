"""Normalizes Gemma analysis and Qwen suggestions into stable, UI-ready shapes.
Never guesses: anything unreadable stays None."""
import json
import re
from typing import Any, Optional

DISCLAIMER = (
    "BuildPlan AI provides conceptual planning suggestions and visualization. "
    "It is not a construction-ready architectural drawing."
)

# ---------- numbers & dimensions ----------
_FT_IN = re.compile(r"(\d+(?:\.\d+)?)\s*(?:'|ft|feet)\s*-?\s*(?:(\d+(?:\.\d+)?)\s*(?:\"|in|inch|inches)?)?", re.I)
_NUM = re.compile(r"\d+(?:\.\d+)?")


def to_feet(value: Any) -> Optional[float]:
    """30, '30', '30 ft', "30'-6\"" -> feet as float. Returns None if unreadable."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if value > 0 else None
    s = str(value).strip()
    m = _FT_IN.search(s)
    if m:
        ft = float(m.group(1))
        inch = float(m.group(2)) if m.group(2) else 0.0
        total = ft + inch / 12.0
        return round(total, 2) if total > 0 else None
    m = _NUM.search(s)
    if m:
        v = float(m.group(0))
        return v if v > 0 else None
    return None


_PAIR = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:'|ft|feet)?(?:\s*-?\s*\d+\s*\")?\s*(?:x|×|\*|by)\s*"
    r"(\d+(?:\.\d+)?)\s*(?:'|ft|feet)?",
    re.I,
)


def parse_pair(text: Any) -> tuple[Optional[float], Optional[float]]:
    """'30 x 40 ft' / '30ft × 40ft' -> (30.0, 40.0)."""
    if not isinstance(text, str):
        return None, None
    m = _PAIR.search(text)
    if not m:
        return None, None
    return to_feet(m.group(1)), to_feet(m.group(2))


def parse_plot(raw: dict) -> dict:
    plot = raw.get("plot") if isinstance(raw.get("plot"), dict) else {}
    width = to_feet(plot.get("width", raw.get("plot_width")))
    length = to_feet(plot.get("length", plot.get("depth", raw.get("plot_length"))))

    if width is None or length is None:
        # Try any string field that might hold "30 x 40"
        candidates = [raw.get("plot"), raw.get("plot_size"), raw.get("plot_dimensions"),
                      raw.get("dimensions"), plot.get("size"), plot.get("dimensions")]
        for c in candidates:
            w, l = parse_pair(c)
            if w and l:
                width = width or w
                length = length or l
                break

    area = to_feet(plot.get("area", raw.get("plot_area")))
    if area is None and width and length:
        area = round(width * length, 1)
    return {"width": width, "length": length, "area": area, "unit": "ft"}


# ---------- rooms ----------
def classify_room(name: str) -> str:
    n = (name or "").lower()
    if "bed" in n:
        return "bedroom"          # checked first: "master bedroom with attached bath"
    if any(k in n for k in ("bath", "toilet", "wc", "washroom", "lavatory")):
        return "bathroom"
    if any(k in n for k in ("living", "hall", "lounge", "drawing")):
        return "living_room"
    if "dining" in n:
        return "dining"
    if "kitchen" in n:
        return "kitchen"
    if any(k in n for k in ("parking", "garage", "car porch", "carport")):
        return "parking"
    if "store" in n:
        return "store"
    if "utility" in n or "wash area" in n:
        return "utility"
    if "balcony" in n or "terrace" in n:
        return "balcony"
    if any(k in n for k in ("garden", "lawn", "open space", "courtyard")):
        return "garden"
    if "stair" in n:
        return "staircase"
    if "pool" in n:
        return "pool"
    return "other"


def _room_dims(r: dict) -> tuple[Optional[float], Optional[float]]:
    w = to_feet(r.get("width"))
    l = to_feet(r.get("length", r.get("depth")))
    if w and l:
        return w, l
    for key in ("dimensions", "size", "dimension"):
        pw, pl = parse_pair(r.get(key))
        if pw and pl:
            return pw, pl
    return w, l


def normalize_rooms(raw_rooms: Any) -> list[dict]:
    rooms: list[dict] = []
    if not isinstance(raw_rooms, list):
        return rooms
    for item in raw_rooms:
        if isinstance(item, str):
            item = {"name": item}
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or item.get("type") or "").strip()
        if not name:
            continue
        w, l = _room_dims(item)
        floor = item.get("floor")
        rooms.append({
            "name": name,
            "type": classify_room(item.get("type") or name) if classify_room(name) == "other" else classify_room(name),
            "width": w,
            "length": l,
            "floor": str(floor) if floor not in (None, "") else None,
        })
    # de-duplicate identical (name, floor) entries
    seen, unique = set(), []
    for r in rooms:
        key = (r["name"].lower(), r["floor"])
        if key not in seen:
            seen.add(key)
            unique.append(r)
    return unique


def _count_or_none(rooms: list[dict], rtype: str, fallback: Any) -> Optional[int]:
    if rooms:
        return sum(1 for r in rooms if r["type"] == rtype)
    try:  # no room list: accept the model's number only if it is a real int
        v = int(fallback)
        return v if v >= 0 else None
    except (TypeError, ValueError):
        return None


def _has(rooms: list[dict], rtype: str, fallback: Any) -> Optional[bool]:
    if any(r["type"] == rtype for r in rooms):
        return True
    if isinstance(fallback, bool):
        return fallback if fallback else (False if rooms else None)
    return False if rooms else None


# ---------- main normalizer ----------
def normalize_analysis(raw: Any) -> dict:
    """Takes whatever Gemma produced (dict or JSON string) -> canonical analysis."""
    if isinstance(raw, str):
        raw = extract_json(raw) or {}
    if not isinstance(raw, dict):
        raw = {}

    rooms = normalize_rooms(raw.get("rooms"))
    plot = parse_plot(raw)

    observations = [str(o).strip() for o in (raw.get("observations") or []) if str(o).strip()]
    limitations = [str(x).strip() for x in (raw.get("limitations") or []) if str(x).strip()]

    if rooms and not any(r["width"] and r["length"] for r in rooms):
        limitations.append("Individual room dimensions could not be reliably detected.")
    if plot["width"] is None and plot["length"] is None:
        limitations.append("Plot dimensions could not be reliably detected.")
    limitations = list(dict.fromkeys(limitations))

    try:
        floors = int(raw.get("floors")) if raw.get("floors") is not None else None
    except (TypeError, ValueError):
        floors = None

    return {
        "plot": plot,
        "floors": floors,
        "bedrooms": _count_or_none(rooms, "bedroom", raw.get("bedrooms")),
        "bathrooms": _count_or_none(rooms, "bathroom", raw.get("bathrooms")),
        "kitchen": _has(rooms, "kitchen", raw.get("kitchen")),
        "living_room": _has(rooms, "living_room", raw.get("living_room")),
        "dining": _has(rooms, "dining", raw.get("dining")),
        "parking": _has(rooms, "parking", raw.get("parking")),
        "store": _has(rooms, "store", raw.get("store")),
        "balcony": _has(rooms, "balcony", raw.get("balcony")),
        "pool": _has(rooms, "pool", raw.get("pool")),
        "rooms": rooms,
        "observations": observations,
        "limitations": limitations,
    }


def _fmt(n: Optional[float]) -> str:
    if n is None:
        return "Not detected"
    return str(int(n)) if float(n).is_integer() else f"{n:g}"


def build_view_model(a: dict) -> dict:
    """UI-ready structure. The frontend should render ONLY this."""
    checks = []

    def count_line(n, singular, plural):
        if n is None:
            return {"ok": False, "text": f"{plural}: Not detected"}
        return {"ok": n > 0, "text": f"{n} {singular if n == 1 else plural}"}

    checks.append(count_line(a["bedrooms"], "Bedroom", "Bedrooms"))
    checks.append(count_line(a["bathrooms"], "Bathroom", "Bathrooms"))
    for key, label in (("kitchen", "Kitchen"), ("living_room", "Living Room"),
                       ("dining", "Dining area"), ("parking", "Parking")):
        if a[key]:
            checks.append({"ok": True, "text": f"{label} detected"})

    p = a["plot"]
    if p["width"] is None and p["length"] is None:
        plot_text = "Plot: Not detected"
    else:
        plot_text = f"Plot: {_fmt(p['width'])} × {_fmt(p['length'])} ft"
    checks.append({"ok": p["width"] is not None and p["length"] is not None, "text": plot_text})

    rooms_ui = []
    for r in a["rooms"]:
        dims = f"{_fmt(r['width'])} × {_fmt(r['length'])} ft" if r["width"] and r["length"] else "Dimensions not readable"
        rooms_ui.append({"name": r["name"], "dims": dims, "floor": r["floor"]})

    floors: dict[str, list] = {}
    if any(r["floor"] for r in rooms_ui):
        for r in rooms_ui:
            floors.setdefault(r["floor"] or "Unspecified", []).append(r)

    return {
        "summary": checks,
        "rooms": rooms_ui,
        "rooms_by_floor": floors or None,
        "observations": a["observations"],
        "limitations": a["limitations"],
        "disclaimer": DISCLAIMER,
    }


# ---------- JSON extraction (fixes the raw-JSON display) ----------
def extract_json(text: str) -> Any:
    if not isinstance(text, str):
        return text
    cleaned = re.sub(r"```(?:json)?", "", text).strip()
    decoder = json.JSONDecoder()
    for i, ch in enumerate(cleaned):
        if ch in "[{":
            try:
                obj, _ = decoder.raw_decode(cleaned[i:])
                return obj
            except json.JSONDecodeError:
                continue
    return None


# ---------- suggestions ----------
_CATEGORY_ALIASES = {
    "light": "Natural Light & Ventilation", "ventilation": "Natural Light & Ventilation",
    "space": "Space Planning", "kitchen": "Kitchen/Living/Dining Usability",
    "access": "Accessibility", "storage": "Storage", "parking": "Parking",
    "circulation": "Circulation", "outdoor": "Outdoor Space", "floor": "Multi-Floor Planning",
    "relationship": "Room Relationships",
}


def _clean_category(c: str) -> str:
    low = (c or "").lower()
    for k, v in _CATEGORY_ALIASES.items():
        if k in low:
            return v
    return (c or "General").strip().title()


def normalize_suggestions(raw: Any) -> list[dict]:
    """Accepts a JSON string, fenced JSON, list, or {'suggestions': [...]}.
    Always returns a clean list of dicts; never raw JSON text."""
    data = extract_json(raw) if isinstance(raw, str) else raw
    if isinstance(data, dict):
        data = data.get("suggestions") or data.get("improvements") or [data]
    if not isinstance(data, list):
        return []

    out = []
    for i, item in enumerate(data):
        if isinstance(item, str):               # double-encoded item
            item = extract_json(item) or {"title": item}
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        desc = str(item.get("description") or "").strip()
        if not title and not desc:
            continue
        sug = {
            "id": f"s{i + 1}",
            "category": _clean_category(str(item.get("category") or "")),
            "title": title or "Improvement",
            "description": desc,
            "impact": str(item.get("impact") or "").strip(),
        }
        sug["instruction"] = suggestion_to_instruction(sug)
        out.append(sug)
    return out


# ---------- suggestion -> layout-engine instruction ----------
_INSTRUCTION_RULES = [
    (("light", "window", "ventilation"), "window_optimization", "living_room", "increase_window_opening"),
    (("kitchen", "dining"), "adjacency", "kitchen", "connect_kitchen_dining"),
    (("storage",), "add_room", "store", "add_compact_store"),
    (("bedroom", "accessib"), "adjacency", "bedroom", "reduce_circulation"),
    (("parking",), "parking", "parking", "optimize_parking"),
]


def suggestion_to_instruction(sug: dict) -> dict:
    text = f"{sug['category']} {sug['title']} {sug['description']}".lower()
    for keys, typ, target, action in _INSTRUCTION_RULES:
        if any(k in text for k in keys):
            return {"type": typ, "target": target, "action": action,
                    "suggestion_id": sug["id"], "supported": True}
    return {"type": "advisory", "target": None, "action": None,
            "suggestion_id": sug["id"], "supported": False}