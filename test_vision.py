"""Run from the project root:  python test_vision.py

Calls the same analyze_floor_plan() the API uses, so if this works the
/analyze-floorplan endpoint will too.
"""
import json
import sys
from pathlib import Path

from ai.floorplan_analyzer import MODEL, analyze_floor_plan

IMAGE_PATH = Path("sample_data/ChatGPT Image Sep 29, 2026, 06_12_36 PM.png")


def main() -> None:
    if not IMAGE_PATH.is_file():
        sys.exit(f"Image not found: {IMAGE_PATH.resolve()}")

    try:
        analysis = analyze_floor_plan(str(IMAGE_PATH))
    except Exception as error:
        sys.exit(
            f"Analysis failed: {error}\n"
            f"Check that Ollama is running and the model is pulled: ollama pull {MODEL}"
        )

    print("\n===== FLOOR PLAN ANALYSIS =====\n")
    print(json.dumps(analysis, indent=2))


if __name__ == "__main__":
    main()