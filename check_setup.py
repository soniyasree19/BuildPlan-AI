"""BuildPlan AI setup checker.

Run from the project folder (where backend.py is):

    python check_setup.py

It prints what is missing or broken, in the order you should fix it.
"""

import importlib
import socket
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root))

# file -> text that must be inside it
EXPECTED = {
    "backend.py": "app = FastAPI",
    "ai/ai_improver.py": "def generate_improvement_suggestions",
    "ai/floorplan_analyzer.py": "def analyze_floor_plan",
    "ai/floorplan_svg.py": "def render_engine_layout",
    "ai/layout_engine.py": "def create_layout",
    "ai/planner.py": "def extract_house_plan",
    "ai/rag.py": "def get_relevant_context",
    "ai/validator.py": "def validate_house_plan",
    "ai/validator_floors.py": "def validate_multifloor_layout",
}

print("\n1) Files")
for name, marker in EXPECTED.items():
    path = root / name
    if not path.exists():
        print(f"   MISSING        {name}")
        continue
    text = path.read_text(encoding="utf-8", errors="replace")
    wrong = marker not in text
    # validator.py must not import itself (that means validator_floors.py was pasted into it)
    if name == "ai/validator.py" and "from ai.validator import" in text:
        wrong = True
    if wrong:
        print(f"   WRONG CONTENT  {name}  (it should contain: {marker})")
    else:
        print(f"   ok             {name}")

print("\n2) Imports (same order as backend.py)")
all_ok = True
for module in [
    "ai.ai_improver", "ai.floorplan_analyzer", "ai.floorplan_svg", "ai.layout_engine",
    "ai.planner", "ai.validator", "ai.validator_floors", "backend",
]:
    try:
        importlib.import_module(module)
        print(f"   ok             {module}")
    except Exception as exc:
        print(f"   FAILED         {module}: {type(exc).__name__}: {exc}")
        print("   -> fix this first, then run this check again.")
        all_ok = False
        break

print("\n3) Server on port 8000")
sock = socket.socket()
sock.settimeout(1)
try:
    sock.connect(("127.0.0.1", 8000))
    print("   something is listening on port 8000 (the server is running)")
except OSError:
    print("   NOTHING is listening on port 8000: the server is not running.")
    if all_ok:
        print("   -> start it with:  uvicorn backend:app --reload --port 8000")
finally:
    sock.close()

print("\n4) Ollama and models")
try:
    import ollama

    installed = str(ollama.list())
    print("   Ollama is reachable")
    for model in ("qwen2.5:3b", "gemma3:4b", "nomic-embed-text"):
        print(f"   {'ok     ' if model in installed else 'MISSING'}  {model}"
              + ("" if model in installed else f"   -> ollama pull {model}"))
except Exception as exc:
    print(f"   Ollama is NOT reachable: {type(exc).__name__}: {exc}")
    print("   -> start the Ollama app, then run this check again.")

print()