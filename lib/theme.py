import streamlit as st

# ── Amplify Health × Apple design tokens ──────────────────────────────────────
ACCENT      = "#E8327A"   # Amplify brand — hot pink / magenta
ACCENT2     = "#FF6B47"   # coral (gradient start)
ACCENT3     = "#7B2E8B"   # deep purple (gradient end)

# Apple-style neutrals
BG          = "#F5F5F7"   # Apple's signature light grey page background
SURFACE     = "#FBFBFD"   # card / panel surface (near white)
SURFACE2    = "#F0F0F2"   # secondary surface / hover states
BORDER      = "rgba(0,0,0,0.08)"
TEXT        = "#1D1D1F"   # Apple's primary text
TEXT_MUTED  = "#6E6E73"   # Apple's secondary label

CHART_COLORS = ["#E8327A", "#FF6B47", "#7B2E8B", "#4A90D9", "#27AE60", "#F39C12", "#16A085"]
INPUT_COLOR  = "#FF6B47"
OUTPUT_COLOR = "#E8327A"
COST_COLOR   = "#7B2E8B"

# SF Pro on Apple devices, no external font request
_FONT = "-apple-system, BlinkMacSystemFont, 'SF Pro Display', 'SF Pro Text', 'Helvetica Neue', Arial, sans-serif"


def chart_layout(height: int = 380, **kwargs) -> dict:
    base = dict(
        height=height,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color=TEXT_MUTED, family=_FONT, size=12),
        xaxis=dict(gridcolor="rgba(0,0,0,0.05)", zerolinecolor="rgba(0,0,0,0.05)", tickcolor=TEXT_MUTED, linecolor=BORDER),
        yaxis=dict(gridcolor="rgba(0,0,0,0.05)", zerolinecolor="rgba(0,0,0,0.05)", tickcolor=TEXT_MUTED, linecolor=BORDER),
        legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(color=TEXT_MUTED, size=11)),
        margin=dict(t=30, b=40, l=60, r=20),
        colorway=CHART_COLORS,
    )
    base.update(kwargs)
    return base


_CSS = f"""
<style>
/* ── Base — Apple grey background ── */
html, body, [data-testid="stAppViewContainer"] {{
    background-color: {BG} !important;
    color: {TEXT} !important;
    font-family: {_FONT} !important;
    -webkit-font-smoothing: antialiased !important;
    -moz-osx-font-smoothing: grayscale !important;
}}

/* ── Top chrome — frosted glass bar ── */
[data-testid="stHeader"] {{
    background: rgba(245,245,247,0.72) !important;
    backdrop-filter: saturate(180%) blur(20px) !important;
    -webkit-backdrop-filter: saturate(180%) blur(20px) !important;
    border-bottom: 1px solid {BORDER} !important;
}}

/* ── Main content ── */
.main .block-container {{
    padding: 2.25rem 2.75rem 3.5rem !important;
    max-width: none !important;
    background-color: transparent !important;
}}

/* ── Sidebar — frosted glass panel ── */
[data-testid="stSidebar"] {{
    background: rgba(251,251,253,0.85) !important;
    backdrop-filter: saturate(180%) blur(20px) !important;
    -webkit-backdrop-filter: saturate(180%) blur(20px) !important;
    border-right: 1px solid {BORDER} !important;
}}

[data-testid="stSidebar"] p,
[data-testid="stSidebar"] label,
[data-testid="stSidebar"] div {{
    color: {TEXT} !important;
    font-family: {_FONT} !important;
}}

[data-testid="stSidebar"] [data-testid="stCaptionContainer"] * {{
    color: {TEXT_MUTED} !important;
}}

/* ── Headings ── */
h1 {{
    font-size: 1.75rem !important;
    font-weight: 700 !important;
    letter-spacing: -0.025em !important;
    color: {TEXT} !important;
    margin-bottom: 0.2rem !important;
    font-family: {_FONT} !important;
    line-height: 1.2 !important;
}}

h2, h3 {{
    color: {TEXT_MUTED} !important;
    font-size: 0.72rem !important;
    text-transform: uppercase !important;
    letter-spacing: 0.07em !important;
    font-weight: 600 !important;
    padding-bottom: 0.4rem !important;
    border-bottom: 1px solid {BORDER} !important;
    margin-bottom: 1rem !important;
    font-family: {_FONT} !important;
}}

p, li, td, th {{
    color: {TEXT} !important;
    font-family: {_FONT} !important;
    font-size: 0.9rem !important;
}}

/* ── Metric cards — Apple card style ── */
[data-testid="metric-container"] {{
    background: {SURFACE} !important;
    border: 1px solid {BORDER} !important;
    border-radius: 16px !important;
    padding: 1.25rem 1.5rem !important;
    box-shadow:
        0 1px 3px rgba(0,0,0,0.04),
        0 4px 16px rgba(0,0,0,0.04) !important;
    transition: box-shadow 0.2s ease, transform 0.2s ease !important;
}}

[data-testid="metric-container"]:hover {{
    box-shadow:
        0 2px 6px rgba(0,0,0,0.06),
        0 8px 24px rgba(0,0,0,0.06) !important;
    transform: translateY(-1px) !important;
}}

[data-testid="metric-container"] label {{
    color: {TEXT_MUTED} !important;
    font-size: 0.68rem !important;
    text-transform: uppercase !important;
    letter-spacing: 0.07em !important;
    font-weight: 600 !important;
    font-family: {_FONT} !important;
}}

[data-testid="stMetricValue"] > div {{
    color: {TEXT} !important;
    font-size: 1.9rem !important;
    font-weight: 700 !important;
    letter-spacing: -0.03em !important;
    font-family: {_FONT} !important;
    line-height: 1.15 !important;
}}

[data-testid="stMetricDelta"] {{
    font-size: 0.78rem !important;
    font-weight: 500 !important;
    font-family: {_FONT} !important;
}}

/* ── Buttons — Apple pill style ── */
.stButton > button {{
    background: linear-gradient(160deg, {ACCENT2}, {ACCENT}) !important;
    color: #FFFFFF !important;
    border: none !important;
    border-radius: 980px !important;
    font-weight: 600 !important;
    font-size: 0.83rem !important;
    transition: opacity 0.15s ease, box-shadow 0.15s ease, transform 0.15s ease !important;
    padding: 0.5rem 1.25rem !important;
    font-family: {_FONT} !important;
    letter-spacing: -0.01em !important;
    box-shadow: 0 2px 8px rgba(232,50,122,0.22) !important;
}}

.stButton > button:hover {{
    opacity: 0.88 !important;
    box-shadow: 0 4px 16px rgba(232,50,122,0.32) !important;
    transform: scale(1.01) !important;
}}

.stButton > button:active {{
    opacity: 0.75 !important;
    transform: scale(0.98) !important;
}}

/* ── Inputs — Apple form field ── */
[data-testid="stTextInput"] input,
[data-baseweb="input"] input {{
    background: {SURFACE} !important;
    border: 1px solid {BORDER} !important;
    border-radius: 10px !important;
    color: {TEXT} !important;
    font-family: {_FONT} !important;
    font-size: 0.88rem !important;
    padding: 0.5rem 0.75rem !important;
    box-shadow: 0 1px 2px rgba(0,0,0,0.03) !important;
    transition: border-color 0.15s, box-shadow 0.15s !important;
}}

[data-testid="stTextInput"] input:focus,
[data-baseweb="input"] input:focus {{
    border-color: rgba(232,50,122,0.4) !important;
    box-shadow: 0 0 0 4px rgba(232,50,122,0.1) !important;
    outline: none !important;
}}

[data-testid="stTextInput"] input::placeholder {{
    color: {TEXT_MUTED} !important;
    opacity: 0.6 !important;
}}

[data-testid="stDateInput"] input {{
    background: {SURFACE} !important;
    border: 1px solid {BORDER} !important;
    color: {TEXT} !important;
    border-radius: 10px !important;
}}

/* ── Alerts ── */
[data-testid="stAlert"] {{
    border-radius: 12px !important;
    border: 1px solid {BORDER} !important;
    font-family: {_FONT} !important;
    font-size: 0.88rem !important;
    box-shadow: 0 1px 3px rgba(0,0,0,0.04) !important;
}}

/* ── Dividers ── */
hr {{
    border: none !important;
    border-top: 1px solid {BORDER} !important;
    margin: 1.5rem 0 !important;
}}

/* ── Captions ── */
[data-testid="stCaptionContainer"] *,
.stCaption * {{
    color: {TEXT_MUTED} !important;
    font-size: 0.74rem !important;
    font-family: {_FONT} !important;
    letter-spacing: 0.01em !important;
}}

/* ── Dataframe — clean Apple table ── */
[data-testid="stDataFrameResizable"] {{
    background: {SURFACE} !important;
    border: 1px solid {BORDER} !important;
    border-radius: 12px !important;
    overflow: hidden !important;
    box-shadow: 0 1px 4px rgba(0,0,0,0.04) !important;
}}

/* ── Select ── */
[data-baseweb="select"] > div {{
    background: {SURFACE} !important;
    border-color: {BORDER} !important;
    border-radius: 10px !important;
    color: {TEXT} !important;
    font-family: {_FONT} !important;
    font-size: 0.88rem !important;
}}

/* ── Tabs — Apple segmented-control style ── */
[data-testid="stTabs"] [role="tablist"] {{
    background: {SURFACE2} !important;
    border-radius: 10px !important;
    padding: 3px !important;
    gap: 2px !important;
    border: 1px solid {BORDER} !important;
}}

[data-testid="stTabs"] [role="tab"] {{
    border-radius: 8px !important;
    font-family: {_FONT} !important;
    font-size: 0.83rem !important;
    font-weight: 500 !important;
    color: {TEXT_MUTED} !important;
    transition: all 0.15s ease !important;
    border: none !important;
}}

[data-testid="stTabs"] [role="tab"][aria-selected="true"] {{
    background: {SURFACE} !important;
    color: {TEXT} !important;
    font-weight: 600 !important;
    box-shadow: 0 1px 3px rgba(0,0,0,0.1) !important;
}}

/* ── Expander ── */
[data-testid="stExpander"] {{
    border: 1px solid {BORDER} !important;
    border-radius: 12px !important;
    background: {SURFACE} !important;
    box-shadow: 0 1px 3px rgba(0,0,0,0.04) !important;
}}

/* ── Scrollbars — minimal Apple style ── */
::-webkit-scrollbar {{ width: 4px; height: 4px; }}
::-webkit-scrollbar-track {{ background: transparent; }}
::-webkit-scrollbar-thumb {{ background: rgba(0,0,0,0.15); border-radius: 4px; }}
::-webkit-scrollbar-thumb:hover {{ background: rgba(232,50,122,0.5); }}
</style>
"""


def inject_css() -> None:
    st.markdown(_CSS, unsafe_allow_html=True)
