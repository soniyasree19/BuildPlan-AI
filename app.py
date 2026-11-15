import streamlit as st

from ai.floorplan_svg import render_engine_layout
from ai.layout_engine import (
    EXTRA_CATALOG,
    MAX_BATHROOMS,
    MAX_BEDROOMS,
    MAX_FLOORS,
    MIN_PLOT_WIDTH,
    create_layout,
)
from ai.planner import (
    extract_house_plan,
    generate_rag_suggestions
)
from ai.rag import get_retrieved_documents
from ai.validator import (
    summarize_results,
    validate_house_plan,
)
from ai.validator_floors import validate_multifloor_layout


# ============================================================
# PAGE CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="BuildPlan AI",
    page_icon="🏠",
    layout="wide",
    initial_sidebar_state="collapsed"
)


# ============================================================
# CUSTOM CSS
# ============================================================

st.markdown(
    """
    <style>

    /* ------------------------------
       MAIN PAGE
    ------------------------------ */

    .stApp {
        background: #ffffff;
    }

    .block-container {
        max-width: 1400px;
        padding-top: 1rem;
        padding-left: 3rem;
        padding-right: 3rem;
    }


    /* ------------------------------
       HEADER
    ------------------------------ */

    .main-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        padding: 15px 0 25px 0;
        border-bottom: 1px solid #eeeeee;
    }

    .brand {
        font-size: 28px;
        font-weight: 800;
        color: #111111;
    }

    .brand span {
        color: #4169e1;
    }

    .header-text {
        color: #666666;
        font-size: 15px;
    }


    /* ------------------------------
       HERO SECTION
    ------------------------------ */

    .hero {
        padding: 55px 20px 45px 20px;
        text-align: center;
    }

    .hero h1 {
        font-size: 52px;
        font-weight: 800;
        color: #111111;
        margin-bottom: 12px;
        line-height: 1.1;
    }

    .hero h1 span {
        color: #4169e1;
    }

    .hero p {
        font-size: 19px;
        color: #666666;
        max-width: 750px;
        margin: auto;
        line-height: 1.6;
    }

    .hero-badge {
        display: inline-block;
        background: #eef3ff;
        color: #4169e1;
        padding: 8px 18px;
        border-radius: 30px;
        font-size: 14px;
        font-weight: 600;
        margin-bottom: 18px;
    }


    /* ------------------------------
       FEATURE CARDS
    ------------------------------ */

    .feature-card {
        border: 1px solid #e5e5e5;
        border-radius: 20px;
        overflow: hidden;
        background: white;
        min-height: 245px;
        padding: 28px 24px;
        box-shadow: 0 5px 20px rgba(0,0,0,0.04);
        transition: 0.2s ease;
        text-align: left;
    }

    .feature-card:hover {
        box-shadow: 0 10px 30px rgba(0,0,0,0.09);
        transform: translateY(-3px);
    }

    .feature-icon {
        font-size: 48px;
        margin-bottom: 22px;
    }

    .feature-title {
        color: #4169e1;
        font-size: 24px;
        font-weight: 700;
        margin-bottom: 10px;
    }

    .feature-description {
        color: #666666;
        font-size: 15px;
        line-height: 1.5;
    }


    /* ------------------------------
       SECTION HEADINGS
    ------------------------------ */

    .section-title {
        font-size: 32px;
        font-weight: 800;
        color: #111111;
        margin-top: 45px;
        margin-bottom: 8px;
    }

    .section-subtitle {
        color: #777777;
        font-size: 16px;
        margin-bottom: 25px;
    }


    /* ------------------------------
       DISCLAIMER
    ------------------------------ */

    .disclaimer {
        background: #fff8e6;
        border: 1px solid #f0d58a;
        border-radius: 12px;
        padding: 15px 20px;
        color: #6d5612;
        font-size: 14px;
        margin-top: 25px;
    }


    /* ------------------------------
       FOOTER
    ------------------------------ */

    .footer {
        text-align: center;
        color: #888888;
        padding: 45px 0 20px 0;
        font-size: 14px;
    }

    </style>
    """,
    unsafe_allow_html=True
)


# ============================================================
# SMALL HELPERS
# ============================================================

FEATURES = [
    (
        "planner",
        "📐",
        "Floor Planner",
        "Enter your plot dimensions, bedrooms, bathrooms, "
        "floors and parking requirements.",
        "Open Floor Planner",
    ),
    (
        "assistant",
        "🤖",
        "AI House Assistant",
        "Ask planning questions and receive "
        "knowledge-grounded AI guidance.",
        "Ask AI",
    ),
    (
        "layout",
        "🏡",
        "Concept Layout",
        "Generate a simple conceptual representation "
        "of the requested house arrangement.",
        "View Layout",
    ),
    (
        "guidance",
        "📚",
        "Design Guidance",
        "Retrieve relevant construction knowledge "
        "using the BuildPlan AI RAG system.",
        "Explore Guidance",
    ),
]

CHECK_ICONS = {
    "PASS": "✅",
    "FAIL": "❌",
    "WARNING": "⚠️",
    "INFO": "ℹ️",
}


def section_title(text):

    st.markdown(
        f'<div class="section-title">{text}</div>',
        unsafe_allow_html=True
    )


def section_subtitle(text):

    st.markdown(
        f'<div class="section-subtitle">{text}</div>',
        unsafe_allow_html=True
    )


def friendly_error(exc):
    """Readable message for the most common local-AI problems."""

    if isinstance(exc, ConnectionError):
        return "Cannot connect to Ollama. Make sure it is running."

    text = str(exc).strip() or exc.__class__.__name__

    if "not found" in text.lower():
        return f"{text} (install the missing model with `ollama pull`)."

    return f"Something went wrong: {text}"


def build_rag_query(plan):
    """Short, focused question built from the validated plan."""

    query = (
        f"How should I plan a {plan.plot.width_ft:g} x "
        f"{plan.plot.length_ft:g} ft house with "
        f"{plan.rooms.bedrooms} bedroom(s), "
        f"{plan.rooms.bathrooms} bathroom(s) and "
        f"{plan.floors} floor(s), "
        f"{'with' if plan.parking else 'without'} parking, "
        f"in a {plan.style} style? "
    )

    if plan.additional_requirements:
        query += f"Additional requirements: {plan.additional_requirements} "

    query += (
        "Focus on room planning, natural light, ventilation, "
        "circulation, parking, and space optimization."
    )

    return query


def extra_room_names(plan):
    """Display names of the extra rooms detected in the requirements text."""

    return [
        EXTRA_CATALOG[key][0]
        for key in plan.rooms.extras
        if key in EXTRA_CATALOG
    ]


def show_documents(documents, heading, expanded=False):

    st.subheader(heading)

    if not documents:

        st.info(
            "No closely related entries were found "
            "in the knowledge base."
        )

        return

    for index, item in enumerate(documents, start=1):

        with st.expander(
            f"📄 Source {index} "
            f"(distance {item['distance']:.2f}, lower is closer)",
            expanded=expanded
        ):

            st.write(item["document"])


def show_validation(checks):

    summary = summarize_results(checks)

    if summary["valid"]:

        message = f"All {summary['passed']} checks passed"

        if summary["warnings"]:
            message += f" ({summary['warnings']} warning(s))"

        st.success(message + ".")

    else:

        st.error(f"{summary['failed']} check(s) failed.")

    # Anything that needs attention is shown first.
    for check in checks:

        text = f"{CHECK_ICONS[check['status']]} {check['name']}: {check['message']}"

        if check["status"] == "FAIL":
            st.error(text)

        elif check["status"] == "WARNING":
            st.warning(text)

        elif check["status"] == "INFO":
            st.info(text)

    passed = [check for check in checks if check["status"] == "PASS"]

    with st.expander(f"Passed checks ({len(passed)})"):

        for check in passed:
            st.write(f"✅ **{check['name']}:** {check['message']}")


def show_layout(result):

    layout = result["layout"]

    if layout is None:

        st.warning(
            "A conceptual layout could not be generated: "
            f"{result['layout_error']}"
        )

        return

    # One tab per floor (a single floor still shows one tab).
    svgs = result.get("svgs") or [("Ground Floor", result["svg"])]

    for tab, (name, svg) in zip(st.tabs([n for n, _ in svgs]), svgs):

        with tab:

            st.image(svg)

            st.download_button(
                f"⬇️ Download {name} (SVG)",
                data=svg,
                file_name=f"buildplan_{name.lower().replace(' ', '_')}.svg",
                mime="image/svg+xml",
                key=f"download_{name}"
            )

    for warning in layout.get("warnings", []):
        st.warning(warning)

    st.caption(
        "Illustrative conceptual layout only — "
        "not a construction-ready architectural drawing. "
        "Extra rooms such as pooja, study, play room, "
        "home theater and balcony are placed automatically."
    )

    caption = (
        f"Ground-floor footprint: {layout['occupied_area_sqft']:,.0f} sq.ft  •  "
        f"Open plot area: {layout['open_area_sqft']:,.0f} sq.ft"
    )

    if layout.get("built_up_area_sqft"):
        caption += f"  •  Total built-up area: {layout['built_up_area_sqft']:,.0f} sq.ft"

    st.caption(caption)


# ============================================================
# HEADER
# ============================================================

st.markdown(
    """
    <div class="main-header">
        <div class="brand">
            🏠 Build<span>Plan</span> AI
        </div>

        <div class="header-text">
            AI-powered conceptual house planning
        </div>
    </div>
    """,
    unsafe_allow_html=True
)


# ============================================================
# HERO
# ============================================================

st.markdown(
    """
    <div class="hero">

        <div class="hero-badge">
            ✨ Generative AI for Home Planning
        </div>

        <h1>
            Design your home with
            <span>BuildPlan AI</span>
        </h1>

        <p>
            Transform your plot dimensions, room requirements,
            preferences and planning constraints into
            AI-assisted conceptual house planning guidance.
        </p>

    </div>
    """,
    unsafe_allow_html=True
)


# ============================================================
# FEATURE CARDS
# ============================================================

if "active_feature" not in st.session_state:

    st.session_state["active_feature"] = "planner"


section_title("Explore BuildPlan AI")

section_subtitle("Choose a feature to start planning your home.")


for column, (key, icon, title, description, button_label) in zip(
    st.columns(len(FEATURES)),
    FEATURES
):

    with column:

        st.markdown(
            f"""
            <div class="feature-card">

                <div class="feature-icon">
                    {icon}
                </div>

                <div class="feature-title">
                    {title}
                </div>

                <div class="feature-description">
                    {description}
                </div>

            </div>
            """,
            unsafe_allow_html=True
        )

        is_active = st.session_state["active_feature"] == key

        if st.button(
            button_label,
            key=f"card_{key}",
            use_container_width=True,
            type="primary" if is_active else "secondary"
        ):

            st.session_state["active_feature"] = key
            st.rerun()


# ============================================================
# FLOOR PLANNER
# ============================================================

def generate_plan(inputs):
    """Run the whole pipeline and keep the result in session state."""

    (
        plot_width,
        plot_length,
        bedrooms,
        bathrooms,
        floors,
        parking,
        style,
        additional_requirements,
    ) = inputs

    st.session_state.pop("result", None)

    # ---- requirements -> validated plan ----
    try:

        with st.spinner("BuildPlan AI is analyzing your requirements..."):

            plan = extract_house_plan(
                plot_width=plot_width,
                plot_length=plot_length,
                bedrooms=bedrooms,
                bathrooms=bathrooms,
                floors=floors,
                parking=parking,
                style=style,
                additional_requirements=additional_requirements
            )

    except Exception as exc:

        st.error(friendly_error(exc))
        return

    # ---- conceptual layout, one drawing per floor (may not fit the plot) ----
    layout, layout_error, svgs = None, None, []

    try:

        layout = create_layout(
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

        svgs = [
            (floor["name"], render_engine_layout({**layout, "rooms": floor["rooms"]}))
            for floor in layout["floor_plans"]
        ]

    except ValueError as exc:

        layout_error = str(exc)

    # ---- validation ----
    checks = validate_house_plan(plan)

    if layout is not None:
        checks += validate_multifloor_layout(layout, plan)

    # ---- knowledge base guidance (a failure here keeps the rest) ----
    rag_query = build_rag_query(plan)

    rag_answer, documents, rag_error = None, [], None

    try:

        with st.spinner("Retrieving construction knowledge..."):

            rag_answer = generate_rag_suggestions(rag_query)

            documents = get_retrieved_documents(rag_query, top_k=3)

    except Exception as exc:

        rag_error = friendly_error(exc)

    st.session_state["result"] = {
        "inputs": inputs,
        "plan": plan,
        "layout": layout,
        "layout_error": layout_error,
        "svg": svgs[0][1] if svgs else None,
        "svgs": svgs,
        "checks": checks,
        "rag_answer": rag_answer,
        "rag_error": rag_error,
        "documents": documents,
    }


def show_result(result):

    plan = result["plan"]

    st.success(
        "House planning requirements generated successfully!"
    )

    # ------------------------------------------------
    # VALIDATION
    # ------------------------------------------------

    section_title("✅ Constraint Validation")

    show_validation(result["checks"])

    # ------------------------------------------------
    # PLOT SUMMARY
    # ------------------------------------------------

    section_title("📊 Plot Summary")

    col1, col2, col3 = st.columns(3)

    with col1:
        st.metric("Width", f"{plan.plot.width_ft:g} ft")

    with col2:
        st.metric("Length", f"{plan.plot.length_ft:g} ft")

    with col3:
        st.metric("Plot Area", f"{plan.plot.area_sqft:,.2f} sq.ft")

    # ------------------------------------------------
    # HOUSE SUMMARY
    # ------------------------------------------------

    section_title("🏡 House Summary")

    col1, col2, col3, col4 = st.columns(4)

    with col1:
        st.metric("Bedrooms", plan.rooms.bedrooms)

    with col2:
        st.metric("Bathrooms", plan.rooms.bathrooms)

    with col3:
        st.metric("Floors", plan.floors)

    with col4:
        st.metric("Parking", "Yes" if plan.parking else "No")

    extras = extra_room_names(plan)

    if extras:
        st.write("**Extra rooms requested:** " + ", ".join(extras))

    # ------------------------------------------------
    # PLANNING CONSTRAINTS
    # ------------------------------------------------

    section_title("📋 Planning Constraints")

    for constraint in plan.constraints:
        st.write(f"• {constraint}")

    # ------------------------------------------------
    # AI SUGGESTIONS
    # ------------------------------------------------

    section_title("💡 AI Planning Suggestions")

    for suggestion in plan.suggestions:
        st.write(f"• {suggestion}")

    # ------------------------------------------------
    # RAG
    # ------------------------------------------------

    section_title("📚 RAG-Based Construction Guidance")

    if result["rag_error"]:

        st.warning(result["rag_error"])

    else:

        with st.container(border=True):
            st.write(result["rag_answer"])

        show_documents(
            result["documents"],
            "🔎 Retrieved Construction Knowledge"
        )

    # ------------------------------------------------
    # CONCEPTUAL FLOOR LAYOUT
    # ------------------------------------------------

    section_title("🏠 Conceptual Floor Layout")

    show_layout(result)

    # ------------------------------------------------
    # STRUCTURED OUTPUT
    # ------------------------------------------------

    with st.expander("🔍 View Structured AI Output"):

        st.json(plan.model_dump())


def planner_page():

    section_title("📐 Floor Planner")

    section_subtitle(
        "Tell BuildPlan AI about your plot and house requirements."
    )

    with st.container(border=True):

        # --------------------------------------------------------
        # PLOT
        # --------------------------------------------------------

        st.subheader("📏 Plot Information")

        col1, col2 = st.columns(2)

        with col1:

            plot_width = st.number_input(
                "Plot Width (feet)",
                min_value=float(MIN_PLOT_WIDTH),
                value=30.0,
                step=1.0
            )

        with col2:

            plot_length = st.number_input(
                "Plot Length (feet)",
                min_value=1.0,
                value=40.0,
                step=1.0
            )

        # --------------------------------------------------------
        # HOUSE REQUIREMENTS
        # --------------------------------------------------------

        st.subheader("🏠 House Requirements")

        col1, col2, col3 = st.columns(3)

        with col1:

            bedrooms = st.number_input(
                "Bedrooms",
                min_value=1,
                max_value=MAX_BEDROOMS,
                value=2
            )

        with col2:

            bathrooms = st.number_input(
                "Bathrooms",
                min_value=1,
                max_value=MAX_BATHROOMS,
                value=2
            )

        with col3:

            floors = st.number_input(
                "Number of Floors",
                min_value=1,
                max_value=MAX_FLOORS,
                value=1
            )

        parking = st.checkbox(
            "🚗 Parking Required",
            value=True
        )

        style = st.selectbox(
            "🎨 House Style",
            [
                "Modern Indian",
                "Traditional Indian",
                "Modern Minimal",
                "Contemporary"
            ]
        )

        additional_requirements = st.text_area(
            "📝 Additional Requirements",
            placeholder=(
                "Example: pooja room, study room, play room, "
                "home theatre, balcony, good ventilation, "
                "natural light, large kitchen..."
            )
        )

    inputs = (
        plot_width,
        plot_length,
        bedrooms,
        bathrooms,
        floors,
        parking,
        style,
        additional_requirements,
    )

    if st.button(
        "🚀 Generate House Plan",
        use_container_width=True,
        type="primary"
    ):

        generate_plan(inputs)

    # Results live in session state, so they survive reruns
    # (changing a widget or clicking a download button).
    result = st.session_state.get("result")

    if result:

        if result["inputs"] != inputs:

            st.info(
                "You changed the inputs after this plan was generated. "
                "Press **Generate House Plan** to update it."
            )

        show_result(result)


# ============================================================
# AI ASSISTANT
# ============================================================

def assistant_page():

    section_title("🤖 AI House Assistant")

    section_subtitle(
        "Ask questions about conceptual house planning "
        "using the BuildPlan AI knowledge base."
    )

    user_question = st.text_area(
        "Your Question",
        placeholder=(
            "Example: How should I plan the kitchen?"
        )
    )

    if st.button(
        "🤖 Ask BuildPlan AI",
        use_container_width=True,
        type="primary"
    ):

        st.session_state.pop("assistant_result", None)

        if not user_question.strip():

            st.warning("Please enter a question.")

        else:

            try:

                with st.spinner("Searching construction knowledge..."):

                    answer = generate_rag_suggestions(user_question)

                    documents = get_retrieved_documents(
                        user_question,
                        top_k=3
                    )

                st.session_state["assistant_result"] = {
                    "answer": answer,
                    "documents": documents,
                }

            except Exception as exc:

                st.error(friendly_error(exc))

    saved = st.session_state.get("assistant_result")

    if saved:

        st.subheader("💡 AI Answer")

        st.write(saved["answer"])

        show_documents(saved["documents"], "🔎 Retrieved Knowledge")


# ============================================================
# CONCEPTUAL LAYOUT
# ============================================================

def layout_page():

    section_title("🏡 Conceptual House Layout")

    section_subtitle(
        "A visual representation of your conceptual house arrangement."
    )

    result = st.session_state.get("result")

    if not result:

        st.info(
            "Generate a house plan from the Floor Planner "
            "to create a personalized conceptual layout."
        )

        return

    show_layout(result)


# ============================================================
# DESIGN GUIDANCE
# ============================================================

def guidance_page():

    section_title("📚 Construction Design Guidance")

    section_subtitle(
        "Search the BuildPlan AI construction knowledge base."
    )

    guidance_question = st.text_area(
        "What would you like to know?",
        placeholder=(
            "Example: What should I consider for ventilation?"
        )
    )

    if st.button(
        "🔎 Search Knowledge",
        use_container_width=True,
        type="primary"
    ):

        st.session_state.pop("guidance_result", None)

        if not guidance_question.strip():

            st.warning("Please enter a question.")

        else:

            try:

                with st.spinner("Searching construction knowledge..."):

                    documents = get_retrieved_documents(
                        guidance_question,
                        top_k=3
                    )

                st.session_state["guidance_result"] = documents

            except Exception as exc:

                st.error(friendly_error(exc))

    if "guidance_result" in st.session_state:

        show_documents(
            st.session_state["guidance_result"],
            "Retrieved Knowledge",
            expanded=True
        )


# ============================================================
# SHOW THE SELECTED FEATURE
# ============================================================

PAGES = {
    "planner": planner_page,
    "assistant": assistant_page,
    "layout": layout_page,
    "guidance": guidance_page,
}

PAGES[st.session_state["active_feature"]]()


# ============================================================
# DISCLAIMER
# ============================================================

st.markdown(
    """
    <div class="disclaimer">

        ⚠️ <b>Important:</b>
        BuildPlan AI provides conceptual planning and
        visualization assistance only. It does not replace
        architectural drawings, structural engineering,
        local building regulations, approval requirements,
        or professional site evaluation.

    </div>
    """,
    unsafe_allow_html=True
)


# ============================================================
# FOOTER
# ============================================================

st.markdown(
    """
    <div class="footer">

        🏠 BuildPlan AI &nbsp;|&nbsp;
        Generative AI House Planning System

        <br><br>

        Built using Streamlit, Qwen 2.5,
        ChromaDB and local embeddings.

    </div>
    """,
    unsafe_allow_html=True
)