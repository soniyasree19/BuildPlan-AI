
"""
ai/floorplan_analyzer.py

Gemini Vision analysis of an uploaded floor plan image.

analyze_floor_plan(image_path) -> dict with fields used by frontend:
    plot {width, length, unit}
    rooms [{name, width, length}]
    bedrooms, bathrooms, parking, observations, limitations
"""

import os
import mimetypes
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel, ValidationError

load_dotenv()

MODEL = os.getenv(
    "GEMINI_VISION_MODEL",
    os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
)

MAX_ATTEMPTS = 2

API_KEY = os.getenv("GEMINI_API_KEY")

client = genai.Client(api_key=API_KEY) if API_KEY else None


class Plot(BaseModel):
    width: Optional[float] = None
    length: Optional[float] = None
    unit: str = "ft"


class Room(BaseModel):
    name: str
    width: Optional[float] = None
    length: Optional[float] = None


class FloorPlanAnalysis(BaseModel):
    plot: Optional[Plot] = None
    rooms: list[Room]
    bedrooms: Optional[int] = None
    bathrooms: Optional[int] = None
    parking: bool = False
    observations: list[str]
    limitations: list[str]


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
    """Analyze a floor plan image using Gemini Vision."""

    path = Path(image_path)

    if not path.is_file():
        raise FileNotFoundError(f"Image not found: {image_path}")

    if client is None:
        raise RuntimeError(
            "GEMINI_API_KEY is missing. Check your .env file."
        )

    mime_type, _ = mimetypes.guess_type(str(path))

    if not mime_type or not mime_type.startswith("image/"):
        raise ValueError("Unsupported or unknown image format.")

    image_bytes = path.read_bytes()

    image_part = types.Part.from_bytes(
        data=image_bytes,
        mime_type=mime_type
    )

    last_error = None

    for attempt in range(MAX_ATTEMPTS):
        response = client.models.generate_content(
            model=MODEL,
            contents=[
                PROMPT,
                image_part
            ],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=FloorPlanAnalysis
            )
        )

        raw = response.text

        try:
            if not raw:
                raise ValueError("Gemini returned an empty response.")

            return FloorPlanAnalysis.model_validate_json(
                raw
            ).model_dump()

        except ValidationError as error:
            last_error = error

    raise ValueError(
        f"Vision model returned invalid output: {last_error}"
    )
