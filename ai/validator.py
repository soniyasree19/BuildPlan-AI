# ============================================================
# BUILDPLAN AI - PLAN VALIDATOR
# ============================================================

import math
import re

from ai.planner import HousePlan


PASS, FAIL, WARNING, INFO = "PASS", "FAIL", "WARNING", "INFO"

FT_TO_M = 0.3048

# Layout coordinates are rounded to 2 decimals, so neighbouring rooms can differ
# by a hair. This slack (in the plot's unit) stops rounding from causing false
# "overlap" or "outside the plot" failures.
TOLERANCE = 0.05

# The room-area check allows 1% slack for the same reason.
AREA_SLACK = 1.01

KIND_PATTERNS = (
    ("bedroom", r"\bbed"),
    ("bathroom", r"\b(?:bath|toilet|wc|washroom)"),
    ("parking", r"\b(?:park\w*|garage|carport)\b"),
    ("living", r"\b(?:living|hall|lounge)\b"),
    ("dining", r"\bdining"),
    ("kitchen", r"\bkitchen"),
)


def _result(name, status, message):

    return {"name": name, "status": status, "message": message}


# ============================================================
# BASIC HOUSE PLAN VALIDATION
# ============================================================

def check_plan_fits_plot(plan: HousePlan):
    """Ask the layout engine whether the requested rooms can fit the plot."""

    name = "Requested rooms fit the plot"

    try:
        # Adjust this import if your layout engine lives somewhere else.
        from ai.layout_engine import create_layout
    except ImportError:
        return _result(
            name,
            INFO,
            "Fit check skipped because the layout engine could not be imported."
        )

    try:
        create_layout(
            plan.plot.width_ft,
            plan.plot.length_ft,
            plan.rooms.bedrooms,
            plan.rooms.bathrooms,
            plan.parking,
            plan.rooms.living_room,
            plan.rooms.kitchen,
            plan.rooms.dining,
            floors=plan.floors,
            extra_rooms=plan.rooms.extras,
        )
    except ValueError as exc:
        return _result(name, FAIL, str(exc))

    return _result(
        name,
        PASS,
        "The conceptual layout engine can fit the requested rooms within the plot."
    )


def validate_house_plan(plan: HousePlan):

    results = []
    plot = plan.plot

    # --------------------------------------------------------
    # Plot dimensions
    # --------------------------------------------------------

    if plot.width_ft > 0 and plot.length_ft > 0:

        results.append(_result(
            "Valid plot dimensions",
            PASS,
            f"Plot dimensions are {plot.width_ft:g} × {plot.length_ft:g} ft."
        ))

    else:

        results.append(_result(
            "Valid plot dimensions",
            FAIL,
            "Plot dimensions must be greater than zero."
        ))

    # --------------------------------------------------------
    # Plot area
    # --------------------------------------------------------

    calculated_area = plot.width_ft * plot.length_ft

    if math.isclose(
        calculated_area,
        plot.area_sqft,
        rel_tol=1e-6,
        abs_tol=0.01
    ):

        results.append(_result(
            "Plot area calculation",
            PASS,
            f"Calculated area = {calculated_area:.2f} sq.ft."
        ))

    else:

        results.append(_result(
            "Plot area calculation",
            FAIL,
            f"Area mismatch. Expected {calculated_area:.2f} sq.ft."
        ))

    # --------------------------------------------------------
    # Bedrooms, bathrooms, floors
    # --------------------------------------------------------

    for name, value, label in (
        ("Bedroom requirement", plan.rooms.bedrooms, "bedroom(s)"),
        ("Bathroom requirement", plan.rooms.bathrooms, "bathroom(s)"),
        ("Floor requirement", plan.floors, "floor(s)"),
    ):

        if value >= 1:

            results.append(_result(
                name, PASS, f"{value} {label} requested."
            ))

        else:

            singular = label.split("(")[0]

            results.append(_result(
                name, FAIL, f"At least one {singular} is required."
            ))

    # --------------------------------------------------------
    # Parking
    # --------------------------------------------------------

    if plan.parking:
        results.append(_result(
            "Parking requirement", PASS, "Parking has been requested."
        ))
    else:
        results.append(_result(
            "Parking requirement", INFO, "Parking is not required."
        ))

    # --------------------------------------------------------
    # Living room, kitchen, dining
    # --------------------------------------------------------

    for name, included, text, missing_status in (
        ("Living room", plan.rooms.living_room, "Living room", WARNING),
        ("Kitchen", plan.rooms.kitchen, "Kitchen", WARNING),
        ("Dining area", plan.rooms.dining, "Dining area", INFO),
    ):

        if included:
            results.append(_result(name, PASS, f"{text} is included."))
        else:
            results.append(_result(name, missing_status, f"{text} is not included."))

    # --------------------------------------------------------
    # Can the requested rooms fit the plot at all?
    # --------------------------------------------------------

    results.append(check_plan_fits_plot(plan))

    return results


# ============================================================
# LAYOUT VALIDATION
# ============================================================

def rectangles_overlap(room_a, room_b, tolerance=TOLERANCE):

    """
    Returns True if two rectangular rooms overlap by more than the tolerance.
    Rooms that only touch along an edge do not overlap.
    """

    overlap_x = (
        min(room_a["x"] + room_a["width"], room_b["x"] + room_b["width"])
        - max(room_a["x"], room_b["x"])
    )

    overlap_y = (
        min(room_a["y"] + room_a["length"], room_b["y"] + room_b["length"])
        - max(room_a["y"], room_b["y"])
    )

    return overlap_x > tolerance and overlap_y > tolerance


def _is_number(value):

    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _structure_problems(layout):

    problems = []

    plot = layout.get("plot") if isinstance(layout, dict) else None
    rooms = layout.get("rooms") if isinstance(layout, dict) else None

    if not isinstance(plot, dict) or not (
        _is_number(plot.get("width")) and _is_number(plot.get("length"))
    ):
        problems.append("the plot needs numeric 'width' and 'length'")

    if not isinstance(rooms, list):
        problems.append("'rooms' must be a list")

    else:
        for index, room in enumerate(rooms, start=1):
            if not isinstance(room, dict) or not all(
                _is_number(room.get(key)) for key in ("x", "y", "width", "length")
            ):
                problems.append(f"room {index} needs numeric x, y, width and length")

    return problems[:5]


def _room_name(room, index):

    return str(room.get("name") or f"Room {index}")


def _room_kind(room):

    kind = str(room.get("type") or "").strip().lower()

    if kind:
        return kind

    name = str(room.get("name") or "").lower()

    for kind, pattern in KIND_PATTERNS:
        if re.search(pattern, name):
            return kind

    return "other"


def validate_layout(layout, plan: HousePlan = None):

    """
    Validate a generated conceptual floor layout.

    Checks:

    1. Layout structure
    2. Plot dimensions
    3. Room dimensions
    4. Room boundaries
    5. Room overlaps
    6. Room area
    7. Match with the requested plan (only when `plan` is given)
    """

    results = []

    # --------------------------------------------------------
    # Structure (so bad input gives a clear result, not a crash)
    # --------------------------------------------------------

    problems = _structure_problems(layout)

    if problems:

        return [_result(
            "Layout structure",
            FAIL,
            "Invalid layout: " + "; ".join(problems) + "."
        )]

    plot = layout["plot"]
    rooms = layout["rooms"]

    plot_width = plot["width"]
    plot_length = plot["length"]
    unit = str(plot.get("unit") or "ft").lower()

    # Area is always measured in the plot's own unit, then converted for display.
    to_sqft = 1 / (FT_TO_M ** 2) if unit == "m" else 1.0

    # --------------------------------------------------------
    # Plot validation
    # --------------------------------------------------------

    if plot_width > 0 and plot_length > 0:

        results.append(_result(
            "Layout plot dimensions",
            PASS,
            f"Layout uses a {plot_width:g} × {plot_length:g} {unit} plot."
        ))

    else:

        results.append(_result(
            "Layout plot dimensions",
            FAIL,
            "Plot dimensions must be positive."
        ))

    # --------------------------------------------------------
    # Rooms present
    # --------------------------------------------------------

    if not rooms:

        results.append(_result(
            "Rooms in layout",
            FAIL,
            "The layout contains no rooms."
        ))

        return results

    # --------------------------------------------------------
    # Positive dimensions and plot boundary
    # --------------------------------------------------------

    not_positive = []
    outside = []

    for index, room in enumerate(rooms, start=1):

        name = _room_name(room, index)

        if room["width"] <= 0 or room["length"] <= 0:
            not_positive.append(name)

        if (
            room["x"] < -TOLERANCE
            or room["y"] < -TOLERANCE
            or room["x"] + room["width"] > plot_width + TOLERANCE
            or room["y"] + room["length"] > plot_length + TOLERANCE
        ):
            outside.append(name)

    if not not_positive:

        results.append(_result(
            "Room dimensions",
            PASS,
            "All generated rooms have positive dimensions."
        ))

    else:

        results.append(_result(
            "Room dimensions",
            FAIL,
            "Rooms with zero or negative dimensions: "
            + ", ".join(not_positive) + "."
        ))

    if not outside:

        results.append(_result(
            "Plot boundary check",
            PASS,
            "All rooms are inside the plot boundary."
        ))

    else:

        results.append(_result(
            "Plot boundary check",
            FAIL,
            "Rooms extending outside the plot: " + ", ".join(outside) + "."
        ))

    # --------------------------------------------------------
    # Overlap detection
    # --------------------------------------------------------

    overlaps = []

    for i in range(len(rooms)):

        for j in range(i + 1, len(rooms)):

            if rectangles_overlap(rooms[i], rooms[j]):

                overlaps.append(
                    f"{_room_name(rooms[i], i + 1)} / "
                    f"{_room_name(rooms[j], j + 1)}"
                )

    if not overlaps:

        results.append(_result(
            "Room overlap check", PASS, "No rooms overlap."
        ))

    else:

        results.append(_result(
            "Room overlap check",
            FAIL,
            "Overlapping rooms: " + ", ".join(overlaps)
        ))

    # --------------------------------------------------------
    # Area check (in the plot's own unit, so metres work too)
    # --------------------------------------------------------

    occupied = sum(room["width"] * room["length"] for room in rooms)
    available = plot_width * plot_length

    if occupied <= available * AREA_SLACK:

        results.append(_result(
            "Occupied area check",
            PASS,
            f"Occupied room area = {occupied * to_sqft:.2f} sq.ft "
            f"of {available * to_sqft:.2f} sq.ft."
        ))

    else:

        results.append(_result(
            "Occupied area check",
            FAIL,
            f"Room area ({occupied * to_sqft:.2f} sq.ft) exceeds "
            f"available plot area ({available * to_sqft:.2f} sq.ft)."
        ))

    # --------------------------------------------------------
    # Does the layout match the requested plan?
    # --------------------------------------------------------

    if plan is not None:
        results.extend(_check_against_plan(plan, plot_width, plot_length, unit, rooms))

    return results


def _check_against_plan(plan, plot_width, plot_length, unit, rooms):

    results = []

    # Plot size (the plan is in feet)
    factor = FT_TO_M if unit == "m" else 1.0
    expected_width = plan.plot.width_ft * factor
    expected_length = plan.plot.length_ft * factor

    if (
        math.isclose(plot_width, expected_width, rel_tol=1e-3, abs_tol=TOLERANCE)
        and math.isclose(plot_length, expected_length, rel_tol=1e-3, abs_tol=TOLERANCE)
    ):

        results.append(_result(
            "Layout matches plan plot",
            PASS,
            "Layout plot size matches the requested plot."
        ))

    else:

        results.append(_result(
            "Layout matches plan plot",
            FAIL,
            f"Layout plot is {plot_width:g} × {plot_length:g} {unit}, but the plan "
            f"is {plan.plot.width_ft:g} × {plan.plot.length_ft:g} ft."
        ))

    # Room counts
    counts = {}

    for room in rooms:
        kind = _room_kind(room)
        counts[kind] = counts.get(kind, 0) + 1

    for name, kind, label, requested in (
        ("Bedroom count", "bedroom", "bedroom(s)", plan.rooms.bedrooms),
        ("Bathroom count", "bathroom", "bathroom(s)", plan.rooms.bathrooms),
    ):

        found = counts.get(kind, 0)

        if found == requested:

            results.append(_result(
                name, PASS, f"Layout has {found} {label} as requested."
            ))

        else:

            results.append(_result(
                name,
                FAIL,
                f"Layout has {found} {label} but {requested} were requested."
            ))

    # Parking, living room, kitchen, dining
    for kind, label, requested in (
        ("parking", "Parking", plan.parking),
        ("living", "Living room", plan.rooms.living_room),
        ("kitchen", "Kitchen", plan.rooms.kitchen),
        ("dining", "Dining area", plan.rooms.dining),
    ):

        present = counts.get(kind, 0) > 0

        if requested and present:
            results.append(_result(
                f"{label} in layout", PASS, f"{label} is in the layout."
            ))

        elif requested:
            results.append(_result(
                f"{label} in layout",
                FAIL,
                f"{label} was requested but is missing from the layout."
            ))

        elif present:
            results.append(_result(
                f"{label} in layout",
                WARNING,
                f"{label} is in the layout but was not requested."
            ))

    # Floors
    if plan.floors > 1:

        results.append(_result(
            "Floors in layout",
            INFO,
            f"The layout shows a single floor; the plan requests {plan.floors} floors."
        ))

    return results


# ============================================================
# SUMMARY HELPERS
# ============================================================

def summarize_results(results):
    """Overall verdict for a list of validation results."""

    counts = {PASS: 0, FAIL: 0, WARNING: 0, INFO: 0}

    for result in results:
        counts[result["status"]] = counts.get(result["status"], 0) + 1

    return {
        "valid": counts[FAIL] == 0,
        "passed": counts[PASS],
        "failed": counts[FAIL],
        "warnings": counts[WARNING],
        "info": counts[INFO],
    }


def validate_all(plan: HousePlan, layout):
    """Plan checks + layout checks + overall summary, ready to return from an API."""

    plan_checks = validate_house_plan(plan)
    layout_checks = validate_layout(layout, plan)

    return {
        "summary": summarize_results(plan_checks + layout_checks),
        "plan_checks": plan_checks,
        "layout_checks": layout_checks,
    }