"""
BuildPlan AI - FastAPI backend

Run:
    python -m uvicorn backend:app --reload --port 8000

Main features:
    - House plan generation (Qwen planner + RAG guidance)
    - Multi-floor layout (zone-based engine, optional OPEN KITCHEN)
    - Constraint validation
    - 2D SVG rendering
    - Gemma 3 Vision floor-plan analysis (ai/floorplan_vision.py)
    - Qwen improvement suggestions
    - Apply Improvement -> regenerate conceptual plan

Environment (optional):
    BUILDPLAN_VISION_MODEL   vision model name (default: analyzer.MODEL or gemma3:4b)
    BUILDPLAN_RAG_TIMEOUT    seconds to wait for RAG guidance (default 90)
    BUILDPLAN_ALLOW_FILE_ORIGIN  1 = allow file:// pages (default 1)
"""

import html
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from typing import Any

import ollama
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

import ai.floorplan_analyzer as analyzer
from ai import floorplan_vision as vision
from ai.ai_improver import generate_improvement_suggestions
from ai.floorplan_svg import generate_floorplan_svg as render_engine_layout
from ai.layout_engine import (
    EXTRA_CATALOG,
    create_layout,
    extra_rooms_from_text,
    wants_open_kitchen,
)
from ai.planner import extract_house_plan, generate_rag_suggestions
from ai.validator import validate_house_plan
from ai.validator_floors import validate_multifloor_layout
from ai.assistant import router as assistant_router
import ai.bp3d_export  # noqa: F401


# ============================================================
# CONFIG
# ============================================================

logging.basicConfig(level=logging.INFO)          # so the stage timings below show in the terminal
logger = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
RAG_TIMEOUT = float(os.getenv("BUILDPLAN_RAG_TIMEOUT", "90"))

VISION_MODEL = os.getenv("BUILDPLAN_VISION_MODEL") or getattr(analyzer, "MODEL", "gemma3:4b")
vision.VISION_MODEL = VISION_MODEL               # one place decides which Gemma model is used

FRONTEND_KEYS = {"play": "play_room", "theater": "home_theater"}

ALLOW_FILE_ORIGIN = os.getenv("BUILDPLAN_ALLOW_FILE_ORIGIN", "1") == "1"


# ============================================================
# APP
# ============================================================

app = FastAPI(title="BuildPlan AI API", version="3.1")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["null"] if ALLOW_FILE_ORIGIN else [],
    allow_origin_regex=r"http://(127\.0\.0\.1|localhost):\d+",
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(assistant_router)


# ============================================================
# REQUEST MODELS
# ============================================================

class PlanRequest(BaseModel):
    plot_width: float = Field(gt=0)
    plot_length: float = Field(gt=0)
    bedrooms: int = Field(ge=1, le=8)
    bathrooms: int = Field(ge=1, le=4)
    floors: int = Field(default=1, ge=1, le=3)
    parking: bool = True
    style: str = Field(default="Modern", max_length=60)
    additional_requirements: str = Field(default="", max_length=2000)
    extra_rooms: list[str] = Field(default_factory=list)
    extras: list[str] = Field(default_factory=list)


class ImprovementRequest(BaseModel):
    analysis: dict[str, Any]
    instruction: dict[str, Any]
    # Optional layout from the frontend; keeps the endpoint compatible with the current frontend.
    layout: dict[str, Any] | None = None


# ============================================================
# HELPERS
# ============================================================

def _detect_extras(req: PlanRequest):
    """Detect extra rooms from checkboxes and text."""
    ticked = [f"{str(x).replace('_', ' ')} room" for x in (req.extra_rooms + req.extras)]
    return extra_rooms_from_text(" ".join([req.additional_requirements] + ticked))


def _wants_open_kitchen(req: PlanRequest) -> bool:
    """True when the 'Open kitchen' box is ticked or the text asks for an open kitchen."""
    text = " ".join([req.additional_requirements] + [str(x) for x in (req.extra_rooms + req.extras)])
    return wants_open_kitchen(text)


_COLORS = {
    "parking": "#e5e7eb", "living": "#dbeafe", "dining": "#fef3c7", "bedroom": "#dcfce7",
    "kitchen": "#fee2e2", "bathroom": "#e0e7ff", "stair": "#d1d5db", "lounge": "#ede9fe",
    "pooja": "#ffedd5", "study": "#cffafe", "play": "#fce7f3", "theater": "#e9d5ff",
    "balcony": "#d9f99d", "store": "#f1f5f9", "utility": "#f1f5f9",
}


def _fallback_svg(layout: dict, rooms: list[dict], title: str):
    """Simple fallback SVG if the professional renderer fails."""
    plot = layout.get("plot", {})
    pw = float(plot.get("width", 30))
    pl = float(plot.get("length", 40))
    scale, margin = 20, 30
    width = pw * scale + 2 * margin
    height = pl * scale + 2 * margin + 30

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.0f} {height:.0f}" '
        f'font-family="Arial" width="100%">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="{margin}" y="20" font-size="15" font-weight="bold">'
        f'BuildPlan AI - {html.escape(title)}</text>',
    ]
    for room in rooms:
        x = margin + float(room.get("x", 0)) * scale
        y = margin + (pl - float(room.get("y", 0)) - float(room.get("length", 1))) * scale
        w = float(room.get("width", 1)) * scale
        h = float(room.get("length", 1)) * scale
        fill = _COLORS.get(room.get("type", ""), "#f8fafc")
        name = html.escape(str(room.get("name", "Room")))
        out.append(
            f'<g class="floorplan-room">'
            f'<rect class="room-rectangle" x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
            f'fill="{fill}" stroke="#111111" stroke-width="2"/>'
            f'<text x="{x + w / 2:.1f}" y="{y + h / 2:.1f}" font-size="12" font-weight="bold" '
            f'text-anchor="middle">{name}</text>'
            f'<text x="{x + w / 2:.1f}" y="{y + h / 2 + 14:.1f}" font-size="10" text-anchor="middle">'
            f'{float(room.get("width", 0)):.1f} × {float(room.get("length", 0)):.1f} ft</text>'
            f'</g>'
        )
    out.append(
        f'<text x="{margin}" y="{height - 8:.0f}" font-size="10" fill="#555">'
        'Conceptual visualization — not a construction-ready architectural drawing.</text>'
    )
    out.append("</svg>")
    return "".join(out)


def _render_floor(layout: dict, floor: dict, multi_floor: bool):
    """Render one floor using the professional SVG renderer."""
    try:
        return render_engine_layout(
            {
                **layout,
                "rooms": floor.get("rooms", []),
                "title": floor.get("name") if multi_floor else None,
            }
        )
    except Exception as exc:
        logger.warning("SVG renderer failed for %s: %s", floor.get("name", "floor"), exc)
        return _fallback_svg(layout, floor.get("rooms", []), floor.get("name", "Floor Plan"))


def _rag_query(plan):
    """Build the RAG query from the structured plan."""
    query = (
        f"How should I plan a {plan.plot.width_ft:g} x {plan.plot.length_ft:g} ft house with "
        f"{plan.rooms.bedrooms} bedroom(s), {plan.rooms.bathrooms} bathroom(s), "
        f"{plan.floors} floor(s), {'with' if plan.parking else 'without'} parking, "
        f"in a {plan.style} style? "
    )
    if plan.additional_requirements:
        query += f"Additional requirements: {plan.additional_requirements} "
    return query + "Focus on room planning, natural light, ventilation, circulation and space optimization."


# ============================================================
# GENERATE PLAN
# ============================================================

def build_plan_payload(req: PlanRequest):
    """
    Requirements -> AI house plan -> multi-floor layout -> SVG -> validation -> RAG guidance
    Stage timings are written to the terminal so slow steps are easy to spot.
    """
    t0 = time.perf_counter()

    def stage(name):
        logger.info("generate-plan: %-12s finished at %5.1fs", name, time.perf_counter() - t0)

    extras = _detect_extras(req)
    open_kitchen = _wants_open_kitchen(req)
    requirements = req.additional_requirements

    if extras:
        names = ", ".join(EXTRA_CATALOG[k][0] for k in extras if k in EXTRA_CATALOG)
        if names:
            requirements = f"{requirements} Extra rooms: {names}.".strip()
    if open_kitchen:
        requirements = f"{requirements} The kitchen should be open to the dining area.".strip()

    # ---- Qwen planner
    plan = extract_house_plan(
        plot_width=req.plot_width,
        plot_length=req.plot_length,
        bedrooms=req.bedrooms,
        bathrooms=req.bathrooms,
        floors=req.floors,
        parking=req.parking,
        style=req.style,
        additional_requirements=requirements,
    )
    stage("planner")

    # RAG runs in the background while the layout, drawing and checks are built
    rag_pool = ThreadPoolExecutor(max_workers=1)
    rag_future = rag_pool.submit(generate_rag_suggestions, _rag_query(plan))

    try:
        # ---- Layout engine
        layout = create_layout(
            plan.plot.width_ft,
            plan.plot.length_ft,
            plan.rooms.bedrooms,
            plan.rooms.bathrooms,
            plan.parking,
            plan.rooms.living_room,
            plan.rooms.kitchen,
            plan.rooms.dining,
            floors=plan.floors,
            extra_rooms=extras,
            open_kitchen=open_kitchen,
        )
        layout["plot_width"] = plan.plot.width_ft
        layout["plot_length"] = plan.plot.length_ft
        layout["style"] = plan.style                      # shown in the drawing's summary panel
        stage("layout")

        # ---- Render all floors
        floor_plans = layout.get("floor_plans", [])
        multi_floor = len(floor_plans) > 1
        floorplan_svgs = [
            {"name": floor.get("name", "Floor"), "svg": _render_floor(layout, floor, multi_floor)}
            for floor in floor_plans
        ]
        stage("drawing")

        # ---- Validation
        plan_validation = validate_house_plan(plan)
        layout_validation = validate_multifloor_layout(layout, plan)
        stage("validation")

        # ---- RAG (started earlier; never blocks longer than RAG_TIMEOUT)
        try:
            rag_guidance = rag_future.result(timeout=RAG_TIMEOUT)
        except Exception as exc:
            logger.warning("RAG unavailable: %s", exc)
            rag_guidance = None
        stage("rag")
    finally:
        rag_pool.shutdown(wait=False)

    frontend_extras = [FRONTEND_KEYS.get(k, k) for k in extras]
    if layout.get("open_kitchen"):
        frontend_extras.append("open_kitchen")

    return {
        "success": True,
        "plan": plan.model_dump(),
        "layout": layout,
        "floorplan_svg": floorplan_svgs[0]["svg"] if floorplan_svgs else "",
        "floorplan_svgs": floorplan_svgs,
        "extra_rooms": frontend_extras,
        "warnings": layout.get("warnings", []),
        "validation": plan_validation,
        "layout_validation": layout_validation,
        "rag_guidance": rag_guidance,
    }


# ============================================================
# HEALTH
# ============================================================

@app.get("/")
def root():
    return {"message": "BuildPlan AI backend is running", "status": "online"}


@app.get("/health")
def health():
    try:
        ollama.list()
        ollama_ok = True
    except Exception:
        ollama_ok = False
    return {"status": "ok", "ollama": ollama_ok}


@app.post("/generate-plan")
def generate_plan_endpoint(req: PlanRequest):
    try:
        return build_plan_payload(req)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except ConnectionError:
        raise HTTPException(status_code=503, detail="Cannot connect to Ollama. Make sure Ollama is running.")
    except ollama.ResponseError as exc:
        logger.exception("Ollama error")
        raise HTTPException(status_code=502, detail=str(exc))
    except Exception:
        logger.exception("Plan generation failed")
        raise HTTPException(status_code=500, detail="Plan generation failed. Check the server terminal.")


# ============================================================
# ANALYZE EXISTING FLOOR PLAN  (Gemma 3 Vision via ai/floorplan_vision.py)
# ============================================================

@app.post("/analyze-floorplan")
def analyze_floorplan_endpoint(file: UploadFile = File(...)):
    """
    Validates the upload (type, real file content, 10 MB cap), reads it with Gemma 3 Vision,
    and returns a normalised analysis in which every dimension is marked
    printed / estimated / unknown. The temporary copy is always deleted inside the module.
    """
    try:
        data = file.file.read(MAX_UPLOAD_BYTES + 1)
        result = vision.analyze_image_bytes(
            data,
            file.filename or "",
            file.content_type or "",
            with_suggestions=False,
        )
    except vision.VisionError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message)
    except Exception:
        logger.exception("Floor plan analysis failed")
        raise HTTPException(status_code=500, detail="Floor plan analysis failed. Check the server terminal.")
    finally:
        try:
            file.file.close()
        except Exception:
            pass

    analysis = result["analysis"]

    # ---- improvement suggestions: your Qwen improver first, the module's own as a fallback
    suggestions = None
    try:
        suggestions = generate_improvement_suggestions(analysis)
    except Exception as exc:
        logger.warning("Improvement suggestions unavailable: %s", exc)
    if not suggestions:
        suggestions = vision.make_suggestions(analysis) or None

    analysis["improvements"] = suggestions

    # Both names are returned because the frontend accepts either.
    return {
        "analysis": analysis,
        "suggestions": suggestions,
        "improvements": suggestions,
        "disclaimer": vision.DISCLAIMER,
    }


# ============================================================
# IMPROVEMENT HELPERS
# ============================================================

def _safe_number(value, default=0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def _positive(value):
    n = _safe_number(value, 0)
    return n if n > 0 else None


def _count_rooms(analysis, room_type):
    """Count rooms from the detected room list."""
    rooms = analysis.get("rooms", [])
    if not isinstance(rooms, list):
        return 0
    room_type = room_type.lower()
    return sum(
        1 for room in rooms
        if room_type in str(room.get("name", "")).lower() or room_type in str(room.get("type", "")).lower()
    )


def _analysis_to_generation_request(analysis):
    """Convert the vision analysis into a PlanRequest (plot size must already be known)."""
    plot = analysis.get("plot", {}) or {}
    width = _safe_number(plot.get("width"), 30)
    length = _safe_number(plot.get("length"), 40)

    bedrooms = analysis.get("bedrooms")
    bathrooms = analysis.get("bathrooms")
    if bedrooms is None:
        bedrooms = _count_rooms(analysis, "bedroom")
    if bathrooms is None:
        bathrooms = _count_rooms(analysis, "bathroom")
    bedrooms = max(1, min(int(bedrooms or 1), 8))
    bathrooms = max(1, min(int(bathrooms or 1), 4))

    try:
        floors = int(analysis.get("floors", 1))
    except (TypeError, ValueError):
        floors = 1
    floors = max(1, min(floors, 3))

    return PlanRequest(
        plot_width=width,
        plot_length=length,
        bedrooms=bedrooms,
        bathrooms=bathrooms,
        floors=floors,
        parking=bool(analysis.get("parking", False)),
        style=str(analysis.get("style", "Modern")),
        additional_requirements="Generate a conceptual improved version of the analyzed floor plan.",
        extra_rooms=[],
    )


def _clone_layout(layout):
    return deepcopy(layout)


def _all_rooms(layout):
    """Return (floor, room) for every room on every floor."""
    return [(floor, room) for floor in layout.get("floor_plans", []) for room in floor.get("rooms", [])]


def _find_room(layout, keywords):
    keywords = [str(k).lower() for k in keywords]
    for floor, room in _all_rooms(layout):
        name = str(room.get("name", "")).lower()
        rtype = str(room.get("type", "")).lower()
        if any(k in name or k in rtype for k in keywords):
            return floor, room
    return None, None


def _apply_window_optimization(layout):
    """Marks rooms where natural light should be improved (the renderer may use this later)."""
    changed = False
    for _floor, room in _all_rooms(layout):
        name = str(room.get("name", "")).lower()
        if "living" in name or "bedroom" in name:
            room["window_optimization"] = True
            changed = True
    return changed


def _apply_adjacency_improvement(layout):
    """Conceptual kitchen/dining improvement (fallback when the engine cannot open the kitchen)."""
    _, kitchen = _find_room(layout, ["kitchen"])
    _, dining = _find_room(layout, ["dining"])
    if not kitchen or not dining:
        return False
    dining["x"] = _safe_number(dining.get("x")) * 0.5 + _safe_number(kitchen.get("x")) * 0.5
    dining["y"] = _safe_number(dining.get("y")) * 0.5 + _safe_number(kitchen.get("y")) * 0.5
    dining["improvement_applied"] = "Improved kitchen-dining relationship"
    return True


def _apply_parking_optimization(layout):
    """Keep parking within the plot while slightly optimizing its position."""
    _, parking = _find_room(layout, ["parking"])
    if not parking:
        return False
    plot = layout.get("plot", {})
    pw = _safe_number(plot.get("width"), 30)
    pl = _safe_number(plot.get("length"), 40)
    width = _safe_number(parking.get("width"), 10)
    length = _safe_number(parking.get("length"), 16)
    parking["x"] = max(0, min(_safe_number(parking.get("x")), pw - width))
    parking["y"] = max(0, min(_safe_number(parking.get("y")), pl - length))
    parking["improvement_applied"] = "Parking position optimized"
    return True


def _apply_store_improvement(layout):
    """Add a compact conceptual store if sufficient plot area exists."""
    floor_plans = layout.get("floor_plans", [])
    if not floor_plans:
        return False
    floor = floor_plans[0]
    rooms = floor.setdefault("rooms", [])
    for room in rooms:
        if "store" in str(room.get("name", "")).lower():
            return False
    plot = layout.get("plot", {})
    pw = _safe_number(plot.get("width"), 30)
    pl = _safe_number(plot.get("length"), 40)
    store_w, store_l = 5, 6
    if pw < 25 or pl < 30:
        return False
    rooms.append({
        "name": "Store", "type": "store",
        "x": max(0, pw - store_w), "y": max(0, pl - store_l),
        "width": store_w, "length": store_l,
        "floor": floor.get("floor", 0),
        "improvement_applied": "Added compact store",
    })
    return True


def _kitchen_dining_instruction(instruction) -> bool:
    if not isinstance(instruction, dict):
        return False
    text = " ".join(str(instruction.get(k, "")) for k in ("action", "type", "title", "target")).lower()
    return "kitchen" in text and "dining" in text


def _apply_instruction(layout, instruction):
    """Apply a supported improvement. Returns (changed, message)."""
    if not isinstance(instruction, dict):
        return False, "Invalid improvement instruction."

    text = " ".join(
        [str(instruction.get("action", "")), str(instruction.get("type", "")), str(instruction.get("title", ""))]
    ).lower()

    if "window" in text or "light" in text or "ventilation" in text:
        changed = _apply_window_optimization(layout)
        return changed, ("Natural-light improvement marked on suitable rooms." if changed else "No suitable room was found.")

    if "kitchen" in text and "dining" in text:
        changed = _apply_adjacency_improvement(layout)
        return changed, ("Kitchen and dining relationship was improved." if changed else "Kitchen or dining room was not found.")

    if "parking" in text:
        changed = _apply_parking_optimization(layout)
        return changed, ("Parking position was optimized." if changed else "Parking room was not found.")

    if "store" in text or "storage" in text:
        changed = _apply_store_improvement(layout)
        return changed, ("A compact store was added." if changed else
                         "A store could not be added without violating space constraints.")

    return False, ("This improvement is currently supported as a recommendation only and cannot be "
                   "safely converted into layout geometry automatically.")


def _render_updated_layout(layout):
    """Render all updated floors."""
    floor_plans = layout.get("floor_plans", [])
    multi_floor = len(floor_plans) > 1
    return [
        {"name": floor.get("name", "Floor"), "svg": _render_floor(layout, floor, multi_floor)}
        for floor in floor_plans
    ]


def _validate_updated_layout(layout, analysis):
    """Geometric validation of the updated conceptual layout (boundary + overlap)."""
    plot = layout.get("plot", {})
    pw = _safe_number(plot.get("width"), 30)
    pl = _safe_number(plot.get("length"), 40)

    checks = []
    all_rooms = _all_rooms(layout)

    for _floor, room in all_rooms:
        x, y = _safe_number(room.get("x")), _safe_number(room.get("y"))
        w, h = _safe_number(room.get("width")), _safe_number(room.get("length"))
        name = room.get("name", "Room")
        if w <= 0 or h <= 0:
            checks.append({"status": "FAIL", "name": f"{name} dimensions", "message": "Room dimensions must be positive."})
        elif x < 0 or y < 0 or x + w > pw + 1e-6 or y + h > pl + 1e-6:
            checks.append({"status": "FAIL", "name": f"{name} boundary", "message": "Room extends outside the plot."})
        else:
            checks.append({"status": "PASS", "name": f"{name} boundary", "message": "Room remains inside the plot."})

    for i in range(len(all_rooms)):
        floor_a, a = all_rooms[i]
        ax, ay = _safe_number(a.get("x")), _safe_number(a.get("y"))
        aw, ah = _safe_number(a.get("width")), _safe_number(a.get("length"))
        for j in range(i + 1, len(all_rooms)):
            floor_b, b = all_rooms[j]
            if floor_a is not floor_b:               # different floors never overlap
                continue
            bx, by = _safe_number(b.get("x")), _safe_number(b.get("y"))
            bw, bh = _safe_number(b.get("width")), _safe_number(b.get("length"))
            if ax < bx + bw - 1e-6 and ax + aw > bx + 1e-6 and ay < by + bh - 1e-6 and ay + ah > by + 1e-6:
                checks.append({"status": "FAIL", "name": "Room overlap",
                               "message": f"{a.get('name')} overlaps {b.get('name')}."})

    if not any(c["status"] == "FAIL" and c["name"] == "Room overlap" for c in checks):
        checks.append({"status": "PASS", "name": "Room overlap", "message": "No room overlap detected."})
    return checks


# ============================================================
# APPLY IMPROVEMENT
# ============================================================

@app.post("/apply-improvement")
def apply_improvement(request: ImprovementRequest):
    """
    Apply an AI improvement and regenerate the conceptual 2D layout.

    Body: {"analysis": {...}, "instruction": {...}}  (+ optional "layout")

    The improvement is only applied to a plot whose dimensions are known. If the analysis
    marks the plot as unknown, nothing is invented and the request is declined.
    """
    try:
        analysis = request.analysis
        instruction = request.instruction
        opened_kitchen = False

        if request.layout:
            layout = _clone_layout(request.layout)
        else:
            plot = analysis.get("plot", {}) or {}
            if not (_positive(plot.get("width")) and _positive(plot.get("length"))):
                return {
                    "applied": False,
                    "success": False,
                    "message": ("The plot dimensions in the analyzed plan are unknown, so an improved layout "
                                "cannot be generated reliably. Upload an image that shows the plot size."),
                    "validation": [],
                }

            plan_request = _analysis_to_generation_request(analysis)
            extras = _detect_extras(plan_request)

            plan = extract_house_plan(
                plot_width=plan_request.plot_width,
                plot_length=plan_request.plot_length,
                bedrooms=plan_request.bedrooms,
                bathrooms=plan_request.bathrooms,
                floors=plan_request.floors,
                parking=plan_request.parking,
                style=plan_request.style,
                additional_requirements=plan_request.additional_requirements,
            )

            def build(open_kitchen):
                lay = create_layout(
                    plan.plot.width_ft, plan.plot.length_ft,
                    plan.rooms.bedrooms, plan.rooms.bathrooms, plan.parking,
                    plan.rooms.living_room, plan.rooms.kitchen, plan.rooms.dining,
                    floors=plan.floors, extra_rooms=extras, open_kitchen=open_kitchen,
                )
                lay["plot_width"] = plan.plot.width_ft
                lay["plot_length"] = plan.plot.length_ft
                lay["style"] = plan.style
                return lay

            layout = build(False)

            # "Connect kitchen and dining" -> really open the kitchen onto the dining area
            if _kitchen_dining_instruction(instruction):
                try:
                    opened = build(True)
                    if opened.get("open_kitchen"):
                        layout, opened_kitchen = opened, True
                except ValueError:
                    pass                                     # does not fit: fall back to the simple adjustment

        if opened_kitchen:
            changed, message = True, "The kitchen was opened onto the dining area (no wall between them)."
        else:
            changed, message = _apply_instruction(layout, instruction)

        if not changed:
            return {"applied": False, "success": False, "message": message, "validation": []}

        validation = _validate_updated_layout(layout, analysis)
        if any(str(c.get("status", "")).upper() == "FAIL" for c in validation):
            return {
                "applied": False,
                "success": False,
                "message": "Improvement was rejected because the updated layout violates layout constraints.",
                "validation": validation,
            }

        floorplan_svgs = _render_updated_layout(layout)
        svg = floorplan_svgs[0]["svg"] if floorplan_svgs else ""

        return {
            "applied": True,
            "success": True,
            "message": message,
            "svg": svg,
            "floorplan_svg": svg,
            "floorplan_svgs": floorplan_svgs,
            "layout": layout,
            "validation": validation,
            "improvement": instruction,
            "disclaimer": "Conceptual visualization — not a construction-ready architectural drawing.",
        }

    except ValueError as exc:
        logger.warning("Improvement validation error: %s", exc)
        raise HTTPException(status_code=422, detail=str(exc))
    except Exception:
        logger.exception("Apply improvement failed")
        raise HTTPException(status_code=500, detail="Could not apply the improvement. Check the backend terminal.")