"""BuildPlan AI conceptual improvement suggestions using local Qwen."""

import json
import logging
from typing import Any, Optional

from ollama import chat

logger = logging.getLogger(__name__)

MODEL = "qwen2.5:3b"
MAX_ATTEMPTS = 2


def _clean_text(value: Any, limit: int) -> str:
    return str(value or "").strip()[:limit]


def _clean_list(value: Any, max_items: int, limit: int = 300) -> list[str]:
    if not isinstance(value, list):
        return []
    items = [_clean_text(v, limit) for v in value]
    return [v for v in items if v][:max_items]


def _clean_suggestions(value: Any) -> list[dict[str, str]]:
    """Keep only well-formed suggestions (max 6)."""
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
    """Conservative rule-based suggestions used when the LLM is unavailable or invalid."""
    rooms = analysis.get("rooms") if isinstance(analysis.get("rooms"), list) else []
    names = " ".join(str(r.get("name", "")) for r in rooms if isinstance(r, dict)).lower()
    suggestions = [
        {"category": "Space Planning", "title": "Check circulation paths",
         "description": "Review whether walking routes between bedrooms, bathrooms and living areas avoid passing through other rooms.",
         "impact": "Smoother daily movement and better privacy."},
        {"category": "Natural Light", "title": "Review window placement",
         "description": "Confirm that main living spaces and bedrooms have at least one external wall for light and cross ventilation.",
         "impact": "Brighter, better ventilated rooms."},
    ]
    if "kitchen" in names and "dining" in names:
        suggestions.append({"category": "Usability", "title": "Keep kitchen close to dining",
                            "description": "Place the kitchen and dining area next to each other, or connect them with an opening.",
                            "impact": "Easier serving and cleaning."})
    if analysis.get("parking"):
        suggestions.append({"category": "Parking", "title": "Clear entry flow",
                            "description": "Keep the parking bay and the main entrance on a clear, short path.",
                            "impact": "Easier arrival and loading."})
    return {
        "suggestions": suggestions[:6],
        "priority_actions": ["Verify dimensions on site", "Review circulation", "Review light and ventilation"],
        "caveats": ["Automatic suggestions were used because the AI response was unavailable or invalid.",
                    "Image-based dimensions need verification by a qualified professional."],
        "source": "fallback",
    }


def _build_prompt(analysis: dict[str, Any], guidance: Optional[str]) -> str:
    guidance_block = ""
    if guidance:
        guidance_block = f"\nRelevant construction guidance (use it only if it applies):\n{guidance[:1500]}\n"
    return f"""
You are BuildPlan AI, a conceptual residential planning assistant.

Review the following structured floor-plan analysis produced by a vision model:
{json.dumps(analysis, ensure_ascii=False, indent=2)}
{guidance_block}
Generate practical, conservative improvement suggestions for the existing conceptual plan.
Mention room names from the analysis where possible.
Focus on:
1. Space planning and circulation
2. Natural light and ventilation
3. Room relationships and accessibility
4. Kitchen/living/dining usability
5. Parking and entry flow
6. Space utilization

Do NOT claim the plan is construction-ready.
Do NOT invent exact structural dimensions that are not present.
Do NOT claim code, Vastu, structural, electrical, plumbing, fire-safety or approval compliance.
If the vision analysis is uncertain, say that the item needs verification.

Return ONLY valid JSON with this exact structure:
{{
  "suggestions": [
    {{
      "category": "Space Planning",
      "title": "short title",
      "description": "specific conceptual suggestion grounded in the analysis",
      "impact": "potential benefit"
    }}
  ],
  "priority_actions": ["action 1", "action 2", "action 3"],
  "caveats": ["verification or limitation 1", "verification or limitation 2"]
}}
Return 4 to 6 suggestions.
"""


def generate_improvement_suggestions(
    analysis: dict[str, Any], guidance: Optional[str] = None
) -> dict[str, Any]:
    """Turn a Vision floor-plan analysis into structured conceptual suggestions.

    `guidance` is optional retrieved text (for example from your RAG module).
    Never raises for model problems: falls back to rule-based suggestions.
    """
    prompt = _build_prompt(analysis, guidance)

    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            response = chat(
                model=MODEL,
                messages=[{"role": "user", "content": prompt}],
                format="json",
                options={"temperature": 0.2},
            )
            content = response.get("message", {}).get("content", "{}")
            data = json.loads(content)
            if not isinstance(data, dict):
                raise ValueError("Qwen returned a non-object response")

            suggestions = _clean_suggestions(data.get("suggestions"))
            if not suggestions:
                raise ValueError("Qwen returned no usable suggestions")

            return {
                "suggestions": suggestions,
                "priority_actions": _clean_list(data.get("priority_actions"), 5),
                "caveats": _clean_list(data.get("caveats"), 5)
                or ["Image-based dimensions should be verified by a qualified professional."],
                "source": "qwen",
            }
        except Exception as exc:  # JSON errors, Ollama offline, bad structure
            logger.warning("Improvement attempt %d/%d failed: %s", attempt, MAX_ATTEMPTS, exc)

    return _fallback(analysis)