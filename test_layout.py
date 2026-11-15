from ai.layout_engine import create_layout
from ai.validator import validate_layout


# ============================================================
# CREATE TEST PLAN
# ============================================================

layout = create_layout(
    plot_width=30,
    plot_length=40,
    bedrooms=2,
    bathrooms=2,
    parking=True,
    living_room=True,
    kitchen=True,
    dining=True
)


# ============================================================
# PRINT ROOMS
# ============================================================

print("\nPLOT")
print(layout["plot"])


print("\nROOMS")

for room in layout["rooms"]:

    print(
        room["name"],
        "→",
        f'{room["width"]:.1f} × '
        f'{room["length"]:.1f} ft',
        f'Position: '
        f'({room["x"]:.1f}, '
        f'{room["y"]:.1f})'
    )


# ============================================================
# VALIDATE
# ============================================================

print("\nVALIDATION")


validation_results = validate_layout(
    layout
)


for result in validation_results:

    print(
        f'[{result["status"]}] '
        f'{result["name"]}: '
        f'{result["message"]}'
    )


# ============================================================
# AREA
# ============================================================

print("\nAREA")

print(
    "Occupied:",
    layout["occupied_area_sqft"],
    "sq.ft"
)


print(
    "Open:",
    layout["open_area_sqft"],
    "sq.ft"
)