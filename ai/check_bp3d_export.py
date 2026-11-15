"""Run from the project folder:   python check_bp3d_export.py
Checks that ai/bp3d_export.py works with YOUR ai/floorplan_svg.py and that the 3D data is produced."""
import html
import json
import re
import sys

try:
    import ai.bp3d_export                                   # noqa: F401  (installs the wrappers)
    from ai.floorplan_svg import generate_floorplan_svg
except Exception as exc:
    sys.exit("FAIL - could not import: %r\n(Run this from the folder that contains the 'ai' folder.)" % exc)

layout = {
    "plot_width": 30, "plot_length": 40, "style": "Modern",
    "rooms": [
        {"name": "Parking", "type": "parking", "x": 0, "y": 0, "width": 10, "height": 16},
        {"name": "Living Room", "type": "living", "x": 0, "y": 16, "width": 14, "height": 12},
        {"name": "Dining", "type": "dining", "x": 14, "y": 16, "width": 8, "height": 12},
        {"name": "Kitchen", "type": "kitchen", "x": 22, "y": 16, "width": 8, "height": 12, "open": True},
        {"name": "Bedroom 1", "type": "bedroom", "x": 0, "y": 28, "width": 18, "height": 12},
        {"name": "Bathroom 1", "type": "bathroom", "x": 18, "y": 28, "width": 12, "height": 12},
    ],
}
svg = generate_floorplan_svg(layout)
m = re.search(r'id="bp3d-data"[^>]*data-openings="([^"]*)" data-furniture="([^"]*)"', svg)
if not m:
    sys.exit("FAIL - the SVG has no bp3d-data block. The 2D drawing still works, but 3D will use guessed doors.")
ops = json.loads(html.unescape(m.group(1)))
furn = json.loads(html.unescape(m.group(2)))
kinds = {}
for o in ops:
    kinds[o["k"]] = kinds.get(o["k"], 0) + 1
print("OK - 3D export is working.")
print("  openings :", len(ops), kinds)
print("  furniture:", len(furn), "pieces, e.g.", sorted({f["f"] for f in furn})[:6])
print("  main entry present:", any(o["k"] == "entry" for o in ops))
print("  open-kitchen opening present:", any(o["k"] == "opening" for o in ops))
print("  2D SVG still valid:", svg.rstrip().endswith("</svg>"))