
"""
BuildPlan AI - floor-plan image analysis using Gemini Vision.

    upload -> validate (type, magic bytes, size) -> temporary file
           -> Gemini Vision (JSON output)
           -> parse + normalise -> structured analysis for frontend

Design rules:
* Visible and estimated dimensions are kept separate.
* Unknown measurements are never invented.
* Room counts come from the normalized room list.
* This is conceptual analysis, not a construction-ready drawing.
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

from typing import Any, Dict, List, Optional, Tuple

from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()

log = logging.getLogger(__name__)

# --------------------------------------------------------------------------- #
# Gemini configuration
# --------------------------------------------------------------------------- #

VISION_MODEL = os.getenv(
    "GEMINI_VISION_MODEL",
    os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
)

TEXT_MODEL = os.getenv(
    "GEMINI_TEXT_MODEL",
    os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
)

TIMEOUT = float(os.environ.get("BUILDPLAN_VISION_TIMEOUT", "300"))

API_KEY = os.getenv("GEMINI_API_KEY")

client = (
    genai.Client(
        api_key=API_KEY,
        http_options=types.HttpOptions(
            timeout=int(TIMEOUT * 1000)
        )
    )
    if API_KEY else None
)

# --------------------------------------------------------------------------- #
# Constants
# --------------------------------------------------------------------------- #

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_ROOMS = 40
MAX_ROOM_DIM_FT = 80.0
MAX_PLOT_DIM_FT = 1000.0

ALLOWED = {
    ".png": ({"image/png"}, b"\x89PNG\r\n\x1a\n"),
    ".jpg": ({"image/jpeg", "image/jpg"}, b"\xff\xd8\xff"),
    ".jpeg": ({"image/jpeg", "image/jpg"}, b"\xff\xd8\xff"),
}

IMAGE_MIME_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}

DISCLAIMER = (
    "BuildPlan AI provides conceptual planning suggestions and visualization. "
    "It is not a construction-ready architectural drawing."
)


class VisionError(Exception):
    """Error with an HTTP status and a user-safe message."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


# --------------------------------------------------------------------------- #
# 1. Upload validation
# --------------------------------------------------------------------------- #

def validate_image(
    data: bytes,
    filename: str = "",
    content_type: str = ""
) -> str:
    """Validate PNG/JPG image and return its extension."""

    ext = os.path.splitext(filename or "")[1].lower()

    if ext not in ALLOWED:
        raise VisionError(
            415,
            "Unsupported file type. Please upload a PNG or JPG image."
        )

    allowed_types, magic = ALLOWED[ext]

    ctype = (content_type or "").split(";")[0].strip().lower()

    if ctype and ctype not in allowed_types and ctype != "application/octet-stream":
        raise VisionError(
            415,
            "Unsupported file type. Please upload a PNG or JPG image."
        )

    if not data:
        raise VisionError(400, "The uploaded file is empty.")

    if len(data) > MAX_UPLOAD_BYTES:
        raise VisionError(413, "Image must be smaller than 10 MB.")

    if not data.startswith(magic):
        raise VisionError(
            400,
            "The file is not a valid PNG or JPG image."
        )

    return ext


async def read_limited(
    upload,
    limit: int = MAX_UPLOAD_BYTES
) -> bytes:
    """Read an uploaded file without exceeding the size limit."""

    chunks = []
    total = 0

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
# 2. Gemini Vision prompt
# --------------------------------------------------------------------------- #

PROMPT = """
You are reading an architectural floor-plan image.
Reply with ONE JSON object and nothing else.

Rules:
- Report only what you can see.
- If something is unreadable or cannot be inferred reliably, use null.
- NEVER invent a measurement.
- Dimensions: copy numbers only if printed on the drawing.
- Mark printed measurements as "visible".
- If judging only from proportions, use "estimated".
- If neither, use null and "unknown".
- Use feet. Convert values such as 12'6" to 12.5.
- List every room you can identify.
- Use the label printed on the drawing when available.

JSON shape:

{
  "plot": {
    "width_ft": null,
    "length_ft": null,
    "basis": "visible"
  },
  "floors": {
    "count": null,
    "basis": "unknown"
  },
  "rooms": [
    {
      "name": "Bedroom",
      "type": "bedroom",
      "floor": "Ground Floor",
      "width_ft": null,
      "length_ft": null,
      "dimension_basis": "unknown",
      "label_visible": true
    }
  ],
  "observations": [],
  "circulation_issues": [],
  "uncertainty_notes": [],
  "confidence": "low"
}

Allowed room types:
bedroom, bathroom, kitchen, living, dining, parking, stairs,
store, utility, balcony, garden, pooja, study, foyer, other.

Observations should describe factual layout details such as
adjacencies, natural light and ventilation.

Circulation issues should describe possible problems.
Say "possible" rather than making unsupported claims.

Uncertainty notes should explain what could not be read.
"""

REPAIR_PROMPT = (
    "Your previous reply was not valid JSON. "
    "Reply again with ONLY the JSON object in the requested shape. "
    "Use null for anything you cannot read."
)


# --------------------------------------------------------------------------- #
# 3. Gemini API request
# --------------------------------------------------------------------------- #

def _gemini_generate(
    model: str,
    contents: list,
    temperature: float = 0
) -> str:
    """Send a request to Gemini and return its text response."""

    if client is None:
        raise VisionError(
            500,
            "GEMINI_API_KEY is missing. Check your environment settings."
        )

    try:
        response = client.models.generate_content(
            model=model,
            contents=contents,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=temperature
            )
        )

        if not response.text:
            raise VisionError(
                502,
                "Gemini returned an empty response."
            )

        return response.text

    except VisionError:
        raise

    except Exception as exc:
        log.exception("Gemini request failed")

        error_text = str(exc).lower()

        if "timeout" in error_text or "timed out" in error_text:
            raise VisionError(
                504,
                "Gemini took too long to respond. Try a smaller image."
            ) from None

        raise VisionError(
            502,
            "Gemini could not process the request. Please try again."
        ) from None


def _vision_request(
    image_b64: str,
    extra_messages: Optional[List[Dict[str, Any]]] = None,
    image_mime: str = "image/png"
) -> str:
    """Send the floor-plan image to Gemini Vision."""

    try:
        image_bytes = base64.b64decode(image_b64)
    except Exception:
        raise VisionError(400, "The uploaded image could not be decoded.") from None

    contents = [
        PROMPT,
        types.Part.from_bytes(
            data=image_bytes,
            mime_type=image_mime
        )
    ]

    for message in extra_messages or []:
        role = message.get("role", "user")
        message_text = message.get("content", "")

        contents.append(
            types.Content(
                role="model" if role == "assistant" else "user",
                parts=[
                    types.Part.from_text(text=str(message_text))
                ]
            )
        )

    return _gemini_generate(
        model=VISION_MODEL,
        contents=contents,
        temperature=0
    )


# --------------------------------------------------------------------------- #
# 4. JSON parsing
# --------------------------------------------------------------------------- #

def extract_json(text: Any) -> Optional[Any]:
    """Extract the first balanced JSON object or array."""

    if isinstance(text, (dict, list)):
        return text

    if not isinstance(text, str):
        return None

    s = re.sub(r"```(?:json)?", "", text, flags=re.I).strip()

    for i, ch in enumerate(s):

        if ch not in "{[":
            continue

        depth = 0
        in_str = False
        esc = False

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


# --------------------------------------------------------------------------- #
# 5. Dimension conversion
# --------------------------------------------------------------------------- #

_FT_IN = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:'|ft|feet)\s*-?\s*"
    r"(?:(\d+(?:\.\d+)?)\s*(?:\"|in|inch|inches)?)",
    re.I
)


def to_feet(v: Any, maximum: float) -> Optional[float]:
    """Convert a dimension to feet without inventing values."""

    if v is None or isinstance(v, bool):
        return None

    if isinstance(v, (int, float)):
        f = float(v)

    else:
        s = str(v).strip().lower()

        if not s or s in {
            "unknown", "null", "n/a", "none", "?", "unreadable"
        }:
            return None

        m = _FT_IN.search(s)

        if m:
            f = float(m.group(1))

            if m.group(2):
                f += float(m.group(2)) / 12

        else:
            m = re.search(r"\d+(?:\.\d+)?", s)

            if not m:
                return None

            f = float(m.group())

    if not math.isfinite(f) or f <= 0 or f > maximum:
        return None

    return round(f, 2)


def parse_pair(
    text: Any
) -> Tuple[Optional[float], Optional[float]]:

    if not isinstance(text, str):
        return None, None

    m = re.search(
        r"(\d+(?:\.\d+)?)\s*(?:'|ft|feet)?"
        r"(?:\s*-?\s*\d+\s*\")?\s*"
        r"(?:x|\u00d7|\*|by)\s*"
        r"(\d+(?:\.\d+)?)",
        text,
        re.I
    )

    return (
        (float(m.group(1)), float(m.group(2)))
        if m else (None, None)
    )


def norm_basis(value: Any, has_value: bool) -> str:
    """Return visible, estimated or unknown."""

    if not has_value:
        return "unknown"

    s = str(value or "").lower()

    if re.search(r"visible|printed|labell?ed|read|stated|shown", s):
        return "visible"

    if re.search(r"unknown|unread|none|null", s):
        return "estimated"

    return "estimated"


# --------------------------------------------------------------------------- #
# 6. Room classification
# --------------------------------------------------------------------------- #

_TYPE_RULES: List[Tuple[str, str]] = [

    ("bedroom", r"bed|master|guest room|kids"),

    ("bathroom", r"bath|toilet|\bwc\b|washroom|lavatory|powder"),

    ("kitchen", r"kitchen|pantry"),

    ("dining", r"dining"),

    ("stairs", r"stair|steps"),

    ("living", r"living|hall|lounge|drawing|family"),

    ("parking", r"park|garage|car porch|carport"),

    ("store", r"store|storage"),

    ("utility", r"utility|laundry|wash area"),

    ("balcony", r"balcon|terrace|veranda"),

    ("garden", r"garden|lawn|yard|open space|courtyard"),

    ("pooja", r"pooja|puja|prayer|mandir"),

    ("study", r"study|office|library"),

    ("foyer", r"foyer|entry|entrance|lobby|porch"),
]

_VALID_TYPES = {t for t, _ in _TYPE_RULES} | {"other"}


def classify(name: str, declared: Any = None) -> str:

    d = re.sub(
        r"[_\-]+",
        " ",
        str(declared or "")
    ).strip().lower()

    for t, pat in _TYPE_RULES:

        if re.search(pat, str(name or "").lower()):
            return t

    if d in _VALID_TYPES:
        return d

    for t, pat in _TYPE_RULES:

        if re.search(pat, d):
            return t

    return "other"


def _str_list(v: Any, limit: int = 12) -> List[str]:

    items = (
        v if isinstance(v, list)
        else ([v] if isinstance(v, str) and v.strip() else [])
    )

    out = []

    for x in items:

        t = re.sub(r"\s+", " ", str(x)).strip()

        if t and t not in out:
            out.append(t[:300])

    return out[:limit]


# --------------------------------------------------------------------------- #
# 7. Analysis normalization
# --------------------------------------------------------------------------- #

def normalize_analysis(raw: Any) -> Dict[str, Any]:
    """Convert Gemini output into the frontend analysis structure."""

    data = extract_json(raw) if not isinstance(raw, dict) else raw

    if isinstance(data, list):
        data = {"rooms": data}

    if not isinstance(data, dict):
        data = {}

    # ---- Rooms

    rooms: List[Dict[str, Any]] = []
    seen = set()

    room_items = (
        data.get("rooms")
        if isinstance(data.get("rooms"), list)
        else []
    )

    for item in room_items[:MAX_ROOMS * 2]:

        if isinstance(item, str):
            item = {"name": item}

        if not isinstance(item, dict):
            continue

        name = re.sub(
            r"\s+",
            " ",
            str(
                item.get("name")
                or item.get("label")
                or item.get("type")
                or ""
            )
        ).strip()

        if not name:
            continue

        w = to_feet(
            item.get("width_ft", item.get("width")),
            MAX_ROOM_DIM_FT
        )

        l = to_feet(
            item.get(
                "length_ft",
                item.get("length", item.get("depth"))
            ),
            MAX_ROOM_DIM_FT
        )

        if not (w and l):

            for k in ("dimensions", "size", "dimension"):

                pw, pl = parse_pair(item.get(k))

                if pw and pl:
                    w = to_feet(pw, MAX_ROOM_DIM_FT)
                    l = to_feet(pl, MAX_ROOM_DIM_FT)
                    break

        if not (w and l):
            w = l = None

        floor = (
            str(item.get("floor")).strip()
            if item.get("floor") not in (None, "", "null")
            else None
        )

        key = (name.lower(), floor)

        if key in seen:
            continue

        seen.add(key)

        rooms.append({

            "name": name,

            "type": classify(name, item.get("type")),

            "floor": floor,

            "width": w,

            "length": l,

            "dimension_basis": norm_basis(
                item.get(
                    "dimension_basis",
                    item.get("basis")
                ),
                bool(w and l)
            ),

            "label_visible": (
                bool(item.get("label_visible", True))
                if item.get("label_visible") is not None
                else True
            )
        })

        if len(rooms) >= MAX_ROOMS:
            break

    # ---- Plot

    p = (
        data.get("plot")
        if isinstance(data.get("plot"), dict)
        else {}
    )

    pw = to_feet(
        p.get("width_ft", p.get("width", data.get("plot_width"))),
        MAX_PLOT_DIM_FT
    )

    pl = to_feet(
        p.get(
            "length_ft",
            p.get(
                "length",
                p.get("depth", data.get("plot_length"))
            )
        ),
        MAX_PLOT_DIM_FT
    )

    if not (pw and pl):

        for c in (
            p.get("size"),
            p.get("dimensions"),
            data.get("plot_size"),
            data.get("plot_dimensions")
        ):

            a, b = parse_pair(c)

            if a and b:
                pw = to_feet(a, MAX_PLOT_DIM_FT)
                pl = to_feet(b, MAX_PLOT_DIM_FT)
                break

    if not (pw and pl):
        pw = pl = None

    plot_basis = norm_basis(
        p.get("basis"),
        bool(pw and pl)
    )

    # ---- Floors

    fl = data.get("floors")

    if isinstance(fl, dict):
        fl_count = fl.get("count")
        fl_basis_raw = fl.get("basis")
    else:
        fl_count = fl
        fl_basis_raw = None

    try:

        fl_count = (
            int(fl_count)
            if fl_count is not None
            and not isinstance(fl_count, bool)
            and 1 <= int(fl_count) <= 5
            else None
        )

    except (TypeError, ValueError):
        fl_count = None

    floor_labels = {
        r["floor"] for r in rooms if r["floor"]
    }

    if fl_count is None and len(floor_labels) > 1:
        fl_count = len(floor_labels)
        fl_basis_raw = "estimated"

    def count(kind):
        return (
            sum(1 for r in rooms if r["type"] == kind)
            if rooms else None
        )

    # ---- Notes and limitations

    observations = _str_list(
        data.get("observations")
    )

    circulation = _str_list(
        data.get(
            "circulation_issues",
            data.get("circulation")
        )
    )

    limitations = _str_list(
        data.get(
            "uncertainty_notes",
            data.get("limitations")
        )
    )

    if not rooms:
        limitations.append(
            "No rooms could be identified reliably in this image."
        )

    elif not any(r["width"] and r["length"] for r in rooms):
        limitations.append(
            "Individual room dimensions could not be read from the image."
        )

    if (
        any(r["dimension_basis"] == "estimated" for r in rooms)
        or plot_basis == "estimated"
    ):
        limitations.append(
            "Dimensions marked 'estimated' are approximations from the image, "
            "not verified measurements."
        )

    if plot_basis == "unknown":
        limitations.append(
            "Plot dimensions are unknown: none were printed or could be "
            "inferred reliably."
        )

    conf = str(
        data.get("confidence") or ""
    ).lower().strip()

    conf = (
        conf
        if conf in {"high", "medium", "low"}
        else "low"
    )

    if not rooms or (
        conf == "high"
        and (limitations or plot_basis != "visible")
    ):
        conf = "low" if not rooms else "medium"

    return {

        "plot": {
            "width": pw,
            "length": pl,
            "unit": "ft",
            "basis": plot_basis
        },

        "floors": fl_count,

        "floors_basis": norm_basis(
            fl_basis_raw,
            fl_count is not None
        ),

        "rooms": rooms,

        "bedrooms": count("bedroom"),

        "bathrooms": count("bathroom"),

        "kitchen": bool(count("kitchen")),

        "living_room": bool(count("living")),

        "dining": bool(count("dining")),

        "parking": bool(count("parking")),

        "stairs": bool(count("stairs")),

        "observations": observations,

        "circulation_issues": circulation,

        "limitations": list(dict.fromkeys(limitations)),

        "confidence": conf,

        "disclaimer": DISCLAIMER
    }


# --------------------------------------------------------------------------- #
# 8. Improvement suggestions
# --------------------------------------------------------------------------- #

def _suggest_prompt(a: Dict[str, Any]) -> str:

    facts = {
        k: a[k]
        for k in (
            "bedrooms",
            "bathrooms",
            "kitchen",
            "living_room",
            "dining",
            "parking",
            "stairs"
        )
    }

    return (
        "A floor plan was analysed. Facts: "
        + json.dumps(facts)
        + "\nRooms: "
        + ", ".join(
            f"{r['name']}" for r in a["rooms"][:20]
        )
        + "\nObservations: "
        + "; ".join(a["observations"])
        + "\nPossible circulation issues: "
        + "; ".join(a["circulation_issues"])
        + "\n\nGive up to 4 practical improvement suggestions "
        "as a JSON array. Each item: "
        '{"category": one of '
        '"Natural Light & Ventilation",'
        '"Kitchen/Living/Dining Usability",'
        '"Storage","Circulation","Parking","Space Planning",'
        '"title": short, "description": 1-2 sentences, '
        '"impact": 1 sentence}. '
        "Base them only on the facts above. "
        "Do not invent dimensions. Reply with JSON only."
    )


def make_suggestions(
    analysis: Dict[str, Any]
) -> List[Dict[str, str]]:

    if not analysis["rooms"]:
        return []

    try:

        raw = _gemini_generate(
            model=TEXT_MODEL,
            contents=[_suggest_prompt(analysis)],
            temperature=0.2
        )

        data = extract_json(raw)

    except Exception as exc:

        log.warning(
            "Suggestions skipped: %s",
            exc
        )

        return []

    if isinstance(data, dict):

        data = (
            data.get("suggestions")
            or data.get("improvements")
            or [data]
        )

    results = []

    for item in data if isinstance(data, list) else []:

        if isinstance(item, dict) and (
            item.get("title") or item.get("description")
        ):

            results.append({

                key: str(
                    item.get(key) or ""
                ).strip()[:400]

                for key in (
                    "category",
                    "title",
                    "description",
                    "impact"
                )
            })

    return results[:4]


# --------------------------------------------------------------------------- #
# 9. Public analysis function
# --------------------------------------------------------------------------- #

def analyze_image_bytes(
    data: bytes,
    filename: str,
    content_type: str = "",
    with_suggestions: bool = True
) -> Dict[str, Any]:
    """Analyze an uploaded image. Temporary files are always removed."""

    ext = validate_image(
        data,
        filename,
        content_type
    )

    image_mime = IMAGE_MIME_TYPES[ext]

    with tempfile.TemporaryDirectory(
        prefix="buildplan_"
    ) as tmp:

        path = os.path.join(
            tmp,
            "upload" + ext
        )

        with open(path, "wb") as fh:
            fh.write(data)

        with open(path, "rb") as fh:
            image_b64 = base64.b64encode(
                fh.read()
            ).decode("ascii")

        text = _vision_request(
            image_b64,
            image_mime=image_mime
        )

        parsed = extract_json(text)

        # One repair attempt if the response is not valid JSON.

        if not isinstance(parsed, (dict, list)):

            text = _vision_request(

                image_b64,

                [
                    {
                        "role": "assistant",
                        "content": text[:2000]
                    },

                    {
                        "role": "user",
                        "content": REPAIR_PROMPT
                    }
                ],

                image_mime=image_mime
            )

            parsed = extract_json(text)

        if not isinstance(parsed, (dict, list)):

            raise VisionError(
                422,
                "The model could not read this floor plan. "
                "Try a clearer, higher-contrast image of a single floor."
            )

    analysis = normalize_analysis(parsed)

    suggestions = (
        make_suggestions(analysis)
        if with_suggestions
        else []
    )

    return {

        "success": True,

        "analysis": analysis,

        "suggestions": suggestions,

        "model": VISION_MODEL,

        "disclaimer": DISCLAIMER
    }


# --------------------------------------------------------------------------- #
# 10. Async FastAPI upload function
# --------------------------------------------------------------------------- #

async def analyze_upload(upload) -> Dict[str, Any]:
    """Process a FastAPI UploadFile without blocking the event loop."""

    data = await read_limited(upload)

    return await asyncio.get_running_loop().run_in_executor(

        None,

        analyze_image_bytes,

        data,

        getattr(upload, "filename", "") or "",

        getattr(upload, "content_type", "") or ""
    )


# --------------------------------------------------------------------------- #
# 11. FastAPI router
# --------------------------------------------------------------------------- #

try:

    from fastapi import (
        APIRouter,
        File,
        HTTPException,
        UploadFile
    )

    router = APIRouter()

    @router.post("/analyze-floorplan")
    async def analyze_floorplan(
        file: UploadFile = File(...)
    ):

        try:

            return await analyze_upload(file)

        except VisionError as exc:

            raise HTTPException(
                status_code=exc.status,
                detail=exc.message
            )

        except Exception:

            log.exception(
                "Floor-plan analysis failed"
            )

            raise HTTPException(
                status_code=500,
                detail="Floor-plan analysis failed unexpectedly."
            )

        finally:

            await file.close()

except ImportError:

    router = None
