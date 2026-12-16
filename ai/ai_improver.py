
"""BuildPlan AI conceptual improvement suggestions using Google Gemini."""

import json
import logging
import os
from typing import Any, Optional

from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()
logger = logging.getLogger(__name__)

MODEL = os.getenv(
    "GEMINI_IMPROVER_MODEL",
    os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
)
MAX_ATTEMPTS = 2
TIMEOUT = int(float(os.getenv("GEMINI_TIMEOUT", "120")) * 1000)
API_KEY = os.getenv("GEMINI_API_KEY")

client = (
    genai.Client(api_key=API_KEY, http_options={"timeout": TIMEOUT})
    if API_KEY else None
)


def _clean_text(value: Any, limit: int) -> str:
    return str(value or "").strip()[:limit]


def _clean_list(value: Any, max_items: int, limit: int = 300) -> list[str]:
    if not isinstance(value, list):
        return []
    items = [_clean_text(v, limit) for v in value]
    return [v for v in items if v][:max_items]


def _clean_suggestions(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []

    cleaned = []
    for item in value:
        if not isinstance(item, dict):
            continue

        title = _clean_text(item.get("title"), 80)
        description = _clean_text(item.get("description"), 400)

        if not title or not description:
            continue

        cleaned.append({
            "category": _clean_text(item.get("category") or "General", 40),
            "title": title,
            "description": description,
            "impact": _clean_text(item.get("impact"), 200),
        })

    return cleaned[:6]


def _fallback(analysis: dict[str, Any]) -> dict[str, Any]:
    """Rule-based suggestions used when Gemini is unavailable."""

    rooms = analysis.get("rooms") if isinstance(
        analysis.get("rooms"), list
    ) else []

    names = " ".join(
        str(r.get("name", ""))
        for r in rooms if isinstance(r, dict)
    ).lower()

    suggestions = [
        {
            "category": "Space Planning",
            "title": "Check circulation paths",
            "description": "Review whether walking routes between bedrooms, bathrooms and living areas avoid passing through other rooms.",
            "impact": "Smoother daily movement and better privacy."
        },
        {
            "category": "Natural Light",
            "title": "Review window placement",
            "description": "Confirm that main living spaces and bedrooms have at least one external wall for light and cross ventilation.",
            "impact": "Brighter, better ventilated rooms."
        }
    ]

    if "kitchen" in names and "dining" in names:
        suggestions.append({
            "category": "Usability",
            "title": "Keep kitchen close to dining",
            "description": "Place the kitchen and dining area next to each other, or connect them with an opening.",
            "impact": "Easier serving and cleaning."
        })

    if analysis.get("parking"):
        suggestions.append({
            "category": "Parking",
            "title": "Clear entry flow",
            "description": "Keep the parking bay and the main entrance on a clear, short path.",
            "impact": "Easier arrival and loading."
        })

    return {
        "suggestions": suggestions[:6],
        "priority_actions": [
            "Verify dimensions on site",
            "Review circulation",
            "Review light and ventilation"
        ],
        "caveats": [
            "Automatic suggestions were used because the AI response was unavailable or invalid.",
            "Image-based dimensions need verification by a qualified professional."
        ],
        "source": "fallback"
    }


def _build_prompt(
    analysis: dict[str, Any],
    guidance: Optional[str]
) -> str:

    guidance_block = ""

    if guidance:
        guidance_block = (
            "\nRelevant construction guidance "
            "(use it only if it applies):\n"
            f"{guidance[:1500]}\n"
        )

    return f"""
You are BuildPlan AI, a conceptual residential planning assistant.

Review this structured floor-plan analysis:

{json.dumps(analysis, ensure_ascii=False, indent=2)}

{guidance_block}

Generate practical, conservative improvement suggestions.

Focus on:
1. Space planning and circulation
2. Natural light and ventilation
3. Room relationships and accessibility
4. Kitchen, living and dining usability
5. Parking and entry flow
6. Space utilization

Do NOT claim the plan is construction-ready.
Do NOT invent exact structural dimensions.
Do NOT claim building-code, Vastu, structural, electrical,
plumbing, fire-safety or approval compliance.
Mention uncertainty when verification is needed.

Return ONLY valid JSON with this structure:

{{
  "suggestions": [
    {{
      "category": "Space Planning",
      "title": "short title",
      "description": "specific conceptual suggestion",
      "impact": "potential benefit"
    }}
  ],
  "priority_actions": ["action 1", "action 2", "action 3"],
  "caveats": ["limitation 1", "limitation 2"]
}}

Return 4 to 6 suggestions.
"""


def generate_improvement_suggestions(
    analysis: dict[str, Any],
    guidance: Optional[str] = None
) -> dict[str, Any]:
    """Generate Gemini suggestions with a safe rule-based fallback."""

    if client is None:
        logger.warning(
            "GEMINI_API_KEY is not configured; using fallback suggestions"
        )
        return _fallback(analysis)

    prompt = _build_prompt(analysis, guidance)

    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            response = client.models.generate_content(
                model=MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.2,
                    response_mime_type="application/json"
                )
            )

            content = response.text or "{}"
            data = json.loads(content)

            if not isinstance(data, dict):
                raise ValueError("Gemini returned a non-object response")

            suggestions = _clean_suggestions(
                data.get("suggestions")
            )

            if not suggestions:
                raise ValueError("Gemini returned no usable suggestions")

            return {
                "suggestions": suggestions,
                "priority_actions": _clean_list(
                    data.get("priority_actions"), 5
                ),
                "caveats": _clean_list(
                    data.get("caveats"), 5
                ) or [
                    "Image-based dimensions should be verified by a qualified professional."
                ],
                "source": "gemini"
            }

        except Exception as exc:
            logger.warning(
                "Gemini improvement attempt %d/%d failed: %s",
                attempt, MAX_ATTEMPTS, exc
            )

    return _fallback(analysis)
