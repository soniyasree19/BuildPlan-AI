"""
BuildPlan AI - floor-plan image analysis with Gemma 3 Vision (through Ollama).

    upload -> validate (type, magic bytes, size) -> temp file (always removed)
           -> Gemma 3 Vision via Ollama (JSON only, temperature 0)
           -> parse + normalise -> structured analysis for the frontend

Design rules
------------
* Visible evidence and estimates are kept apart. Every dimension carries a basis:
    "visible"   - a measurement printed on the drawing and read by the model
    "estimated" - inferred from proportions or scale; NEVER shown as a verified measurement
    "unknown"   - unreadable / not inferable; the value is null, nothing is invented
* Counts (bedrooms, bathrooms, ...) come from the normalised room list, not from the
  model's own totals.
* Nothing here claims accuracy: this is a conceptual reading, not a survey.

Integration (FastAPI) - pick ONE:
    from ai.floorplan_vision import router as vision_router
    app.include_router(vision_router)                  # replaces the old /analyze-floorplan route
  or, inside your existing route:
    from ai.floorplan_vision import analyze_upload, VisionError
    result = await analyze_upload(file)                # -> {"analysis":..., "suggestions":[...]}

Environment (all optional):
    OLLAMA_URL            default http://127.0.0.1:11434
    BUILDPLAN_VISION_MODEL default gemma3:4b
    BUILDPLAN_TEXT_MODEL   default qwen2.5:3b   (only used to phrase suggestions)
    BUILDPLAN_VISION_TIMEOUT default 300 (seconds)
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import math
import os
import re
import tempfile
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

log = logging.getLogger(__name__)

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
VISION_MODEL = os.environ.get("BUILDPLAN_VISION_MODEL", "gemma3:4b")
TEXT_MODEL = os.environ.get("BUILDPLAN_TEXT_MODEL", "qwen2.5:3b")
TIMEOUT = float(os.environ.get("BUILDPLAN_VISION_TIMEOUT", "300"))

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_ROOMS = 40
MAX_ROOM_DIM_FT = 80.0
MAX_PLOT_DIM_FT = 1000.0
ALLOWED = {                      # extension -> (content types, magic prefix)
    ".png": ({"image/png"}, b"\x89PNG\r\n\x1a\n"),
    ".jpg": ({"image/jpeg", "image/jpg"}, b"\xff\xd8\xff"),
    ".jpeg": ({"image/jpeg", "image/jpg"}, b"\xff\xd8\xff"),
}
DISCLAIMER = ("BuildPlan AI provides conceptual planning suggestions and visualization. "
              "It is not a construction-ready architectural drawing.")


class VisionError(Exception):
    """Raised with an HTTP status and a message that is safe to show to the user."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


# --------------------------------------------------------------------------- #
# 1. Upload validation
# --------------------------------------------------------------------------- #

def validate_image(data: bytes, filename: str = "", content_type: str = "") -> str:
    """Return the detected extension or raise VisionError (415 / 413 / 400)."""
    ext = os.path.splitext(filename or "")[1].lower()
    if ext not in ALLOWED:
        raise VisionError(415, "Unsupported file type. Please upload a PNG or JPG image.")
    types, magic = ALLOWED[ext]
    ctype = (content_type or "").split(";")[0].strip().lower()
    if ctype and ctype not in types and ctype != "application/octet-stream":
        raise VisionError(415, "Unsupported file type. Please upload a PNG or JPG image.")
    if not data:
        raise VisionError(400, "The uploaded file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise VisionError(413, "Image must be smaller than 10 MB.")
    if not data.startswith(magic):          # content must match the claimed type
        raise VisionError(400, "The file is not a valid PNG or JPG image.")
    return ext


async def read_limited(upload, limit: int = MAX_UPLOAD_BYTES) -> bytes:
    """Read a FastAPI UploadFile without ever holding more than limit+1 bytes."""
    chunks, total = [], 0
    while True:
        chunk = await upload.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise VisionError(413, "Image must be smaller than 10 MB.")
        chunks.append(chunk)
    return b"".join(chunks)


# --------------------------------------------------------------------------- #
# 2. Prompt + Ollama call
# --------------------------------------------------------------------------- #

PROMPT = """You are reading an architectural floor-plan image. Reply with ONE JSON object and nothing else.

Rules:
- Report only what you can see. If something is unreadable or you cannot infer it reliably, use null. NEVER invent a measurement.
- Dimensions: copy numbers only if they are printed on the drawing and say so with "visible". If you can only judge from proportions, use "estimated". If neither, use null and "unknown".
- Use feet. Convert printed values such as 12'6" to 12.5.
- List every room you can identify, using the label printed on the drawing when there is one.

JSON shape:
{
  "plot": {"width_ft": number|null, "length_ft": number|null, "basis": "visible"|"estimated"|"unknown"},
  "floors": {"count": integer|null, "basis": "visible"|"estimated"|"unknown"},
  "rooms": [
    {"name": string, "type": "bedroom"|"bathroom"|"kitchen"|"living"|"dining"|"parking"|"stairs"|"store"|"utility"|"balcony"|"garden"|"pooja"|"study"|"foyer"|"other",
     "floor": string|null, "width_ft": number|null, "length_ft": number|null,
     "dimension_basis": "visible"|"estimated"|"unknown", "label_visible": true|false}
  ],
  "observations": [string],
  "circulation_issues": [string],
  "uncertainty_notes": [string],
  "confidence": "high"|"medium"|"low"
}
Observations are factual statements about the layout (adjacencies, light, ventilation). circulation_issues are possible problems such as a bedroom reached only through another bedroom, a long corridor, or a kitchen far from the dining area. Say "possible" rather than certain. uncertainty_notes say what you could not read."""

REPAIR_PROMPT = ("Your previous reply was not valid JSON. Reply again with ONLY the JSON object in the "
                 "requested shape. Use null for anything you cannot read.")


def _ollama_chat(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Blocking POST to Ollama /api/chat. Raises VisionError with friendly messages."""
    req = urllib.request.Request(f"{OLLAMA_URL}/api/chat", data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", "replace")[:300]
        except Exception:
            pass
        if exc.code == 404 or "not found" in body.lower():
            raise VisionError(502, f"The vision model '{VISION_MODEL}' is not installed. "
                                   f"Run: ollama pull {VISION_MODEL}") from None
        raise VisionError(502, f"Ollama returned an error ({exc.code}).") from None
    except (urllib.error.URLError, ConnectionError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, TimeoutError) or "timed out" in str(reason).lower():
            raise VisionError(504, "The vision model took too long to respond. Try a smaller image.") from None
        raise VisionError(502, "Cannot reach Ollama. Make sure it is running (ollama serve).") from None
    except (ValueError, json.JSONDecodeError):
        raise VisionError(502, "Ollama sent a reply that could not be read.") from None


def _vision_request(image_b64: str, extra_messages: Optional[List[Dict[str, Any]]] = None) -> str:
    messages = [{"role": "user", "content": PROMPT, "images": [image_b64]}]
    messages += extra_messages or []
    out = _ollama_chat({"model": VISION_MODEL, "messages": messages, "stream": False,
                        "format": "json", "options": {"temperature": 0, "num_predict": 2048}})
    return str((out.get("message") or {}).get("content") or "")


# --------------------------------------------------------------------------- #
# 3. Parsing + normalisation
# --------------------------------------------------------------------------- #

def extract_json(text: Any) -> Optional[Any]:
    """Pull the first balanced JSON object/array out of model text (fences, chatter...)."""
    if isinstance(text, (dict, list)):
        return text
    if not isinstance(text, str):
        return None
    s = re.sub(r"```(?:json)?", "", text, flags=re.I).strip()
    for i, ch in enumerate(s):
        if ch not in "{[":
            continue
        depth, in_str, esc = 0, False, False
        for j in range(i, len(s)):
            c = s[j]
            if in_str:
                if esc:
                    esc = False
                elif c == "\\":
                    esc = True
                elif c == '"':
                    in_str = False
                continue
            if c == '"':
                in_str = True
            elif c in "{[":
                depth += 1
            elif c in "}]":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(s[i:j + 1])
                    except ValueError:
                        break
    return None


_FT_IN = re.compile(r"(\d+(?:\.\d+)?)\s*(?:'|ft|feet)\s*-?\s*(?:(\d+(?:\.\d+)?)\s*(?:\"|in|inch|inches)?)?", re.I)


def to_feet(v: Any, maximum: float) -> Optional[float]:
    """Number in feet, or None when missing / non-numeric / implausible. Never guesses."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        f = float(v)
    else:
        s = str(v).strip().lower()
        if not s or s in {"unknown", "null", "n/a", "none", "?", "unreadable"}:
            return None
        m = _FT_IN.search(s)
        if m:
            f = float(m.group(1)) + (float(m.group(2)) / 12 if m.group(2) else 0)
        else:
            m = re.search(r"\d+(?:\.\d+)?", s)
            if not m:
                return None
            f = float(m.group())
    if not math.isfinite(f) or f <= 0 or f > maximum:
        return None
    return round(f, 2)


def parse_pair(text: Any) -> Tuple[Optional[float], Optional[float]]:
    if not isinstance(text, str):
        return None, None
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:'|ft|feet)?(?:\s*-?\s*\d+\s*\")?\s*(?:x|\u00d7|\*|by)\s*(\d+(?:\.\d+)?)", text, re.I)
    return (float(m.group(1)), float(m.group(2))) if m else (None, None)


def norm_basis(value: Any, has_value: bool) -> str:
    """visible | estimated | unknown. A value without a stated basis is 'estimated', never 'visible'."""
    if not has_value:
        return "unknown"
    s = str(value or "").lower()
    if re.search(r"visible|printed|labell?ed|read|stated|shown", s):
        return "visible"
    if re.search(r"unknown|unread|none|null", s):
        return "estimated"          # a number exists but the model would not vouch for it
    return "estimated"


_TYPE_RULES: List[Tuple[str, str]] = [
    ("bedroom", r"bed|master|guest room|kids"), ("bathroom", r"bath|toilet|\bwc\b|washroom|lavatory|powder"),
    ("kitchen", r"kitchen|pantry"), ("dining", r"dining"),
    ("stairs", r"stair|steps"), ("living", r"living|hall|lounge|drawing|family"),
    ("parking", r"park|garage|car porch|carport"), ("store", r"store|storage"),
    ("utility", r"utility|laundry|wash area"), ("balcony", r"balcon|terrace|veranda"),
    ("garden", r"garden|lawn|yard|open space|courtyard"), ("pooja", r"pooja|puja|prayer|mandir"),
    ("study", r"study|office|library"), ("foyer", r"foyer|entry|entrance|lobby|porch"),
]
_VALID_TYPES = {t for t, _ in _TYPE_RULES} | {"other"}


def classify(name: str, declared: Any = None) -> str:
    d = re.sub(r"[_\-]+", " ", str(declared or "")).strip().lower()
    for t, pat in _TYPE_RULES:
        if re.search(pat, str(name or "").lower()):
            return t              # the visible label wins over the model's own type guess
    if d in _VALID_TYPES:
        return d
    for t, pat in _TYPE_RULES:
        if re.search(pat, d):
            return t
    return "other"


def _str_list(v: Any, limit: int = 12) -> List[str]:
    items = v if isinstance(v, list) else ([v] if isinstance(v, str) and v.strip() else [])
    out: List[str] = []
    for x in items:
        t = re.sub(r"\s+", " ", str(x)).strip()
        if t and t not in out:
            out.append(t[:300])
    return out[:limit]


def normalize_analysis(raw: Any) -> Dict[str, Any]:
    """Turn whatever the model produced into the structure the frontend renders."""
    data = extract_json(raw) if not isinstance(raw, dict) else raw
    if isinstance(data, list):
        data = {"rooms": data}
    if not isinstance(data, dict):
        data = {}

    # ---- rooms
    rooms: List[Dict[str, Any]] = []
    seen = set()
    for item in (data.get("rooms") if isinstance(data.get("rooms"), list) else [])[:MAX_ROOMS * 2]:
        if isinstance(item, str):
            item = {"name": item}
        if not isinstance(item, dict):
            continue
        name = re.sub(r"\s+", " ", str(item.get("name") or item.get("label") or item.get("type") or "")).strip()
        if not name:
            continue
        w = to_feet(item.get("width_ft", item.get("width")), MAX_ROOM_DIM_FT)
        l = to_feet(item.get("length_ft", item.get("length", item.get("depth"))), MAX_ROOM_DIM_FT)
        if not (w and l):
            for k in ("dimensions", "size", "dimension"):
                pw, pl = parse_pair(item.get(k))
                if pw and pl:
                    w, l = to_feet(pw, MAX_ROOM_DIM_FT), to_feet(pl, MAX_ROOM_DIM_FT)
                    break
        if not (w and l):                      # one side only is not a usable measurement
            w = l = None
        floor = str(item.get("floor")).strip() if item.get("floor") not in (None, "", "null") else None
        key = (name.lower(), floor)
        if key in seen:
            continue
        seen.add(key)
        rooms.append({
            "name": name, "type": classify(name, item.get("type")), "floor": floor,
            "width": w, "length": l,
            "dimension_basis": norm_basis(item.get("dimension_basis", item.get("basis")), bool(w and l)),
            "label_visible": bool(item.get("label_visible", True)) if item.get("label_visible") is not None else True,
        })
        if len(rooms) >= MAX_ROOMS:
            break

    # ---- plot
    p = data.get("plot") if isinstance(data.get("plot"), dict) else {}
    pw = to_feet(p.get("width_ft", p.get("width", data.get("plot_width"))), MAX_PLOT_DIM_FT)
    pl = to_feet(p.get("length_ft", p.get("length", p.get("depth", data.get("plot_length")))), MAX_PLOT_DIM_FT)
    if not (pw and pl):
        for c in (p.get("size"), p.get("dimensions"), data.get("plot_size"), data.get("plot_dimensions")):
            a, b = parse_pair(c)
            if a and b:
                pw, pl = to_feet(a, MAX_PLOT_DIM_FT), to_feet(b, MAX_PLOT_DIM_FT)
                break
    if not (pw and pl):
        pw = pl = None
    plot_basis = norm_basis(p.get("basis"), bool(pw and pl))

    # ---- floors
    fl = data.get("floors")
    fl_count, fl_basis_raw = (fl.get("count"), fl.get("basis")) if isinstance(fl, dict) else (fl, None)
    try:
        fl_count = int(fl_count) if fl_count is not None and not isinstance(fl_count, bool) and 1 <= int(fl_count) <= 5 else None
    except (TypeError, ValueError):
        fl_count = None
    floor_labels = {r["floor"] for r in rooms if r["floor"]}
    if fl_count is None and len(floor_labels) > 1:
        fl_count, fl_basis_raw = len(floor_labels), "estimated"

    def count(kind):
        return sum(1 for r in rooms if r["type"] == kind) if rooms else None

    # ---- notes
    observations = _str_list(data.get("observations"))
    circulation = _str_list(data.get("circulation_issues", data.get("circulation")))
    limitations = _str_list(data.get("uncertainty_notes", data.get("limitations")))
    if not rooms:
        limitations.append("No rooms could be identified reliably in this image.")
    elif not any(r["width"] and r["length"] for r in rooms):
        limitations.append("Individual room dimensions could not be read from the image.")
    if any(r["dimension_basis"] == "estimated" for r in rooms) or plot_basis == "estimated":
        limitations.append("Dimensions marked 'estimated' are approximations from the image, not verified measurements.")
    if plot_basis == "unknown":
        limitations.append("Plot dimensions are unknown: none were printed or could be inferred reliably.")

    conf = str(data.get("confidence") or "").lower().strip()
    conf = conf if conf in {"high", "medium", "low"} else "low"
    if not rooms or (conf == "high" and (limitations or plot_basis != "visible")):
        conf = "low" if not rooms else "medium"        # high is only kept when nothing is uncertain

    return {
        "plot": {"width": pw, "length": pl, "unit": "ft", "basis": plot_basis},
        "floors": fl_count, "floors_basis": norm_basis(fl_basis_raw, fl_count is not None),
        "rooms": rooms,
        "bedrooms": count("bedroom"), "bathrooms": count("bathroom"),
        "kitchen": bool(count("kitchen")), "living_room": bool(count("living")),
        "dining": bool(count("dining")), "parking": bool(count("parking")),
        "stairs": bool(count("stairs")),
        "observations": observations, "circulation_issues": circulation,
        "limitations": list(dict.fromkeys(limitations)),
        "confidence": conf, "disclaimer": DISCLAIMER,
    }


# --------------------------------------------------------------------------- #
# 4. Suggestions (optional, text-only, never blocks the analysis)
# --------------------------------------------------------------------------- #

def _suggest_prompt(a: Dict[str, Any]) -> str:
    facts = {k: a[k] for k in ("bedrooms", "bathrooms", "kitchen", "living_room", "dining", "parking", "stairs")}
    return ("A floor plan was analysed. Facts: " + json.dumps(facts) + "\nRooms: "
            + ", ".join(f"{r['name']}" for r in a["rooms"][:20]) + "\nObservations: " + "; ".join(a["observations"])
            + "\nPossible circulation issues: " + "; ".join(a["circulation_issues"])
            + "\n\nGive up to 4 practical improvement suggestions as a JSON array. Each item: "
              '{"category": one of "Natural Light & Ventilation","Kitchen/Living/Dining Usability","Storage","Circulation","Parking","Space Planning",'
              '"title": short, "description": 1-2 sentences, "impact": 1 sentence}. '
              "Base them only on the facts above. Do not invent dimensions. Reply with JSON only.")


def make_suggestions(analysis: Dict[str, Any]) -> List[Dict[str, str]]:
    if not analysis["rooms"]:
        return []
    try:
        out = _ollama_chat({"model": TEXT_MODEL, "stream": False, "format": "json",
                            "messages": [{"role": "user", "content": _suggest_prompt(analysis)}],
                            "options": {"temperature": 0.2, "num_predict": 900}})
        data = extract_json((out.get("message") or {}).get("content"))
    except VisionError as exc:
        log.warning("suggestions skipped: %s", exc.message)
        return []
    if isinstance(data, dict):
        data = data.get("suggestions") or data.get("improvements") or [data]
    res = []
    for it in data if isinstance(data, list) else []:
        if isinstance(it, dict) and (it.get("title") or it.get("description")):
            res.append({k: str(it.get(k) or "").strip()[:400] for k in ("category", "title", "description", "impact")})
    return res[:4]


# --------------------------------------------------------------------------- #
# 5. Public entry points
# --------------------------------------------------------------------------- #

def analyze_image_bytes(data: bytes, filename: str, content_type: str = "",
                        with_suggestions: bool = True) -> Dict[str, Any]:
    """Blocking pipeline. Raises VisionError. The temp copy is always deleted."""
    ext = validate_image(data, filename, content_type)
    with tempfile.TemporaryDirectory(prefix="buildplan_") as tmp:          # removed even on error
        path = os.path.join(tmp, "upload" + ext)
        with open(path, "wb") as fh:
            fh.write(data)
        with open(path, "rb") as fh:
            image_b64 = base64.b64encode(fh.read()).decode("ascii")
        text = _vision_request(image_b64)
        parsed = extract_json(text)
        if not isinstance(parsed, (dict, list)):                           # one repair attempt
            text = _vision_request(image_b64, [{"role": "assistant", "content": text[:2000]},
                                               {"role": "user", "content": REPAIR_PROMPT}])
            parsed = extract_json(text)
        if not isinstance(parsed, (dict, list)):
            raise VisionError(422, "The model could not read this floor plan. Try a clearer, "
                                   "higher-contrast image of a single floor.")
    analysis = normalize_analysis(parsed)
    return {"success": True, "analysis": analysis,
            "suggestions": make_suggestions(analysis) if with_suggestions else [],
            "model": VISION_MODEL, "disclaimer": DISCLAIMER}


async def analyze_upload(upload) -> Dict[str, Any]:
    """Async wrapper for a FastAPI UploadFile (keeps the event loop free during the model call)."""
    data = await read_limited(upload)
    return await asyncio.get_running_loop().run_in_executor(
        None, analyze_image_bytes, data, getattr(upload, "filename", "") or "", getattr(upload, "content_type", "") or "")


try:                                   # FastAPI router, only if FastAPI is installed
    from fastapi import APIRouter, File, HTTPException, UploadFile

    router = APIRouter()

    @router.post("/analyze-floorplan")
    async def analyze_floorplan(file: UploadFile = File(...)):
        try:
            return await analyze_upload(file)
        except VisionError as exc:
            raise HTTPException(status_code=exc.status, detail=exc.message)
        except Exception:                                  # never leak internals to the browser
            log.exception("floor-plan analysis failed")
            raise HTTPException(status_code=500, detail="Floor-plan analysis failed unexpectedly.")
        finally:
            await file.close()
except ImportError:                    # pragma: no cover
    router = None
