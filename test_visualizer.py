from ai.layout_engine import create_layout
from ai.floorplan_svg import generate_floorplan_svg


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


svg = generate_floorplan_svg(layout)


with open(
    "test_floorplan.svg",
    "w",
    encoding="utf-8"
) as file:

    file.write(svg)


print("Floor plan SVG generated successfully.")

print(
    "Saved as: test_floorplan.svg"
)