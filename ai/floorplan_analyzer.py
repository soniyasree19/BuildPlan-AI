"""
ai/floorplan_analyzer.py

Gemma 3 Vision analysis of an uploaded floor plan image.

analyze_floor_plan(image_path) -> dict with the fields the frontend's
renderAnalysis() reads:
    plot {width, length, unit}, rooms [{name, width, length}],
    bedrooms, bathrooms, parking, observations [], limitations []
"""

import os
from pathlib import Path
from typing import Optional

import ollama
from pydantic import BaseModel, ValidationError

MODEL = os.getenv("OLLAMA_VISION_MODEL", "gemma3:4b")
MAX_ATTEMPTS = 2  # one retry if the model returns malformed output


class Plot(BaseModel):
    width: Optional[float] = None
    length: Optional[float] = None
    unit: str = "ft"


class Room(BaseModel):
    name: str
    width: Optional[float] = None        # null if no dimension is printed
    length: Optional[float] = None


class FloorPlanAnalysis(BaseModel):
    plot: Optional[Plot] = None          # null if plot size is not shown
    rooms: list[Room]
    bedrooms: Optional[int] = None       # null if it cannot be determined
    bathrooms: Optional[int] = None
    parking: bool = False
    observations: list[str]              # short notes on the layout
    limitations: list[str]               # what could not be read


PROMPT = """
Analyze this house floor plan image and fill in the requested fields.

Rules:
- Only report what you can actually see. Do not guess.
- Use null for any number or dimension that cannot be determined.
- Only list rooms that are labelled or clearly identifiable.
- observations: 2-4 short notes on the layout (circulation, light, adjacency).
- limitations: what could not be read (unclear labels, missing dimensions, etc.).
- Do not claim this is a construction-ready architectural drawing.
"""


def analyze_floor_plan(image_path: str) -> dict:
    """Analyze a floor plan image and return a dict matching FloorPlanAnalysis.

    Raises on failure (missing file, Ollama unreachable, unusable output);
    the FastAPI endpoint catches this and returns a generic 500.
    """
    path = Path(image_path)
    if not path.is_file():
        raise FileNotFoundError(f"Image not found: {image_path}")

    last_error: Exception | None = None

    for _ in range(MAX_ATTEMPTS):
        response = ollama.chat(
            model=MODEL,
            messages=[
                {
                    "role": "user",
                    "content": PROMPT,
                    "images": [str(path)],
                }
            ],
            format=FloorPlanAnalysis.model_json_schema(),  # structured output
            options={"temperature": 0},
        )
        raw = response["message"]["content"]
        try:
            return FloorPlanAnalysis.model_validate_json(raw).model_dump()
        except ValidationError as error:
            last_error = error

    raise ValueError(f"Vision model returned invalid output: {last_error}")