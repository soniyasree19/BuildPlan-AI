
"""BuildPlan AI - house requirement extraction and knowledge-base guidance."""

import logging
import os

from dotenv import load_dotenv
from google import genai
from pydantic import BaseModel, Field

from ai.layout_engine import EXTRA_CATALOG, extra_rooms_from_text
from ai.rag import get_relevant_context

load_dotenv()

logger = logging.getLogger(__name__)

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None

MAX_EXTRA_NOTES = 4
MAX_REQUIREMENTS_CHARS = 1000

NOT_AVAILABLE = (
    "This information is not available in the current "
    "BuildPlan AI knowledge base."
)


class Plot(BaseModel):
    width_ft: float = Field(gt=0)
    length_ft: float = Field(gt=0)
    area_sqft: float = Field(gt=0)


class Rooms(BaseModel):
    bedrooms: int = Field(ge=1, le=8)
    bathrooms: int = Field(ge=1, le=4)
    living_room: bool
    kitchen: bool
    dining: bool
    extras: list[str] = Field(default_factory=list)


class HousePlan(BaseModel):
    plot: Plot
    rooms: Rooms
    floors: int = Field(ge=1, le=3)
    parking: bool
    style: str
    additional_requirements: str = ""
    constraints: list[str] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)


class _PlanNotes(BaseModel):
    constraints: list[str] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)


def _to_bool(value):
    if isinstance(value, str):
        return value.strip().lower() in {"true", "yes", "1", "required"}
    return bool(value)


def _merge_notes(base, extra):
    merged = list(base)
    seen = {item.lower() for item in merged}
    added = 0

    for item in extra:
        text = " ".join(str(item).split())[:200]

        if text and text.lower() not in seen:
            merged.append(text)
            seen.add(text.lower())
            added += 1

        if added >= MAX_EXTRA_NOTES:
            break

    return merged


def _generate_notes(plan):
    if not client:
        raise RuntimeError("GEMINI_API_KEY is not configured.")

    extras = ", ".join(
        EXTRA_CATALOG[k][0] for k in plan.rooms.extras
    ) or "None"

    prompt = f"""
You are BuildPlan AI, a house planning assistant.

Write short conceptual planning notes for this house brief.

Plot: {plan.plot.width_ft:g} x {plan.plot.length_ft:g} feet
Area: {plan.plot.area_sqft:g} sq ft
Bedrooms: {plan.rooms.bedrooms}
Bathrooms: {plan.rooms.bathrooms}
Floors: {plan.floors}
Parking: {plan.parking}
Style: {plan.style}
Extra rooms: {extras}

Additional requirements:
{plan.additional_requirements or "None"}

Return:
- constraints: up to {MAX_EXTRA_NOTES} short items
- suggestions: up to {MAX_EXTRA_NOTES} short items

Rules:
1. Keep each item under 20 words.
2. Do not invent measurements or regulations.
3. Give conceptual planning guidance only.
"""

    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt,
        config={
            "response_mime_type": "application/json",
            "response_schema": _PlanNotes,
            "temperature": 0,
        },
    )

    return _PlanNotes.model_validate_json(response.text)


def extract_house_plan(
    plot_width,
    plot_length,
    bedrooms,
    bathrooms,
    floors,
    parking,
    style,
    additional_requirements,
):
    try:
        width = float(plot_width)
        length = float(plot_length)
    except (TypeError, ValueError):
        raise ValueError(
            "Plot width and length must be numbers."
        ) from None

    parking = _to_bool(parking)
    style = str(style or "").strip() or "Not specified"
    additional = str(
        additional_requirements or ""
    ).strip()[:MAX_REQUIREMENTS_CHARS]

    plan = HousePlan(
        plot=Plot(
            width_ft=width,
            length_ft=length,
            area_sqft=round(width * length, 2),
        ),
        rooms=Rooms(
            bedrooms=bedrooms,
            bathrooms=bathrooms,
            living_room=True,
            kitchen=True,
            dining=True,
            extras=extra_rooms_from_text(additional),
        ),
        floors=floors,
        parking=parking,
        style=style,
        additional_requirements=additional,
    )

    constraints = ["Fit the required rooms within the plot"]

    if parking:
        constraints.append("Provide parking")

    if plan.rooms.extras:
        constraints.append(
            "Include: " + ", ".join(
                EXTRA_CATALOG[k][0] for k in plan.rooms.extras
            )
        )

    constraints += ["Consider natural light", "Consider ventilation"]

    suggestions = [
        "Connect the kitchen with the dining area",
        "Optimize circulation between rooms",
    ]

    try:
        notes = _generate_notes(plan)
    except Exception as exc:
        logger.warning("Could not generate Gemini planning notes: %s", exc)
        notes = _PlanNotes()

    plan.constraints = _merge_notes(constraints, notes.constraints)
    plan.suggestions = _merge_notes(suggestions, notes.suggestions)

    return plan


def generate_rag_suggestions(user_query):
    user_query = str(user_query or "").strip()

    if not user_query:
        raise ValueError("Question must not be empty.")

    context = get_relevant_context(user_query, top_k=3)

    if not context.strip():
        return NOT_AVAILABLE

    if not client:
        return "Gemini API key is not configured."

    prompt = f"""
You are BuildPlan AI, a house planning assistant.

Answer using ONLY the construction knowledge below.

CONSTRUCTION KNOWLEDGE:
{context}

USER QUESTION:
{user_query}

Rules:
1. Use only information explicitly supported by the knowledge.
2. Do not invent measurements, regulations or standards.
3. If information is missing, say:
"{NOT_AVAILABLE}"
4. Give conceptual planning guidance only.
5. Do not claim this is a construction-ready design.
6. Keep the answer clear and practical.
"""

    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt,
        config={"temperature": 0},
    )

    return (response.text or NOT_AVAILABLE).strip()
