"""Switch the style cards in BuildPlan AI to your own photos.

Run from the project folder (the one that contains the 'forntend' folder):

    python apply_photo_cards.py

If your frontend folder has another name:  python apply_photo_cards.py myfolder
It makes a backup (index.html.bak), replaces the style cards in index.html,
writes photo-cards.css and links it. Running it twice is safe.
"""
import shutil
import sys
from pathlib import Path

root = Path(sys.argv[1] if len(sys.argv) > 1 else "forntend")
index = root / "index.html"
if not index.exists():
    sys.exit(f"Cannot find {index}. Run this from the BuildPlan-AI folder, or give the folder name: "
             "python apply_photo_cards.py forntend")

# (name sent to the backend, label on the card, file inside assets/)
STYLES = [
    ("Modern", "Modern", "Modern.png"),
    ("Minimal", "Minimal", "minimalist.png"),
    ("Traditional", "Traditional", "tradition.png"),
    ("Contemporary", "Contemporary", "Contemporary.png"),
    ("Luxury Villa", "Luxury Villa", "villa_luxury.png"),
]

cards = "\n".join(
    f'''      <button type="button" class="style-card{" active" if i == 0 else ""}" data-style="{key}" onclick="pickStyle('{key}')">
        <img src="assets/{img}" alt="" loading="lazy"><span>{label}</span>
      </button>'''
    for i, (key, label, img) in enumerate(STYLES)
)
block = f'<div class="style-grid" id="styleGrid">\n{cards}\n    </div>'

CSS = """/* BuildPlan AI - style cards with photos (this file loads last) */
#planner #styleGrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:14px}
#planner #styleGrid .style-card{position:relative;display:flex;flex-direction:column;gap:8px;padding:6px 6px 12px;background:#fff;border:2px solid #e3e8f0;border-radius:14px;cursor:pointer;text-align:center;font-weight:600;color:#14233b;box-shadow:none;transition:border-color .15s,box-shadow .15s}
#planner #styleGrid .style-card img{display:block;width:100%;aspect-ratio:4/3;object-fit:cover;border-radius:9px;margin:0;background:#e8eef6}
#planner #styleGrid .style-card:hover{border-color:#9db8dc}
#planner #styleGrid .style-card.active{border-color:#1b4f8f;background:#fff;box-shadow:0 0 0 3px rgba(27,79,143,.15);color:#1b4f8f}
#planner #styleGrid .style-card.active::after{content:"\\2713";position:absolute;top:12px;right:12px;width:24px;height:24px;border-radius:50%;background:#1b4f8f;color:#fff;font-size:14px;display:grid;place-items:center}
@media(max-width:560px){#planner #styleGrid{grid-template-columns:repeat(2,minmax(0,1fr))}}
"""

html = index.read_text(encoding="utf-8")
start = html.find('<div class="style-grid" id="styleGrid">')
if start == -1:
    sys.exit("Could not find the style cards (id=\"styleGrid\") in index.html. Nothing was changed.")
end = html.find("</div>", start)
if end == -1 or "<div" in html[start + 10:end]:
    sys.exit("The style cards have an unexpected shape. Nothing was changed. Send me that part of index.html.")

backup = index.with_name("index.html.bak")
if not backup.exists():
    shutil.copy2(index, backup)

html = html[:start] + block + html[end + len("</div>"):]
if "photo-cards.css" not in html:
    html = html.replace("</head>", '  <link rel="stylesheet" href="photo-cards.css">\n</head>', 1)
index.write_text(html, encoding="utf-8")
(root / "photo-cards.css").write_text(CSS, encoding="utf-8")

print(f"Updated {index} (backup: {backup.name}) and wrote {root / 'photo-cards.css'}")
missing = [img for _, _, img in STYLES if not (root / "assets" / img).exists()]
if missing:
    print("These images were NOT found in", root / "assets", "- check the spelling and capital letters:")
    for m in missing:
        print("   ", m)
else:
    print("All style images were found in", root / "assets")
print("Now press Ctrl+F5 in the browser.")