"""
dashboard.py — SignalScope interactive dashboard (Streamlit).

Run it with:

    streamlit run dashboard.py

Streamlit re-runs this whole script top-to-bottom on every interaction. The
dashboard revolves around ONE active drug: the one you just searched. We keep
it in st.session_state and draw the whole screen from it, so you never see
data from a previous search mixed in.

Visual style: a dark "clinical" UI — deep navy background, slightly lighter
navy cards, a single teal/cyan accent, white text and generous whitespace.
Cards carry a coloured left border by state; status columns use pills.
"""

import os
import html
from io import BytesIO

import streamlit as st
import plotly.express as px
import pandas as pd

from src.output import dashboard_data as data
from src.output import reporting
from src.processing import database as db
from src.ingestion.openfda_client import OpenFDAClient
from src.analysis.signal_detector import analyze_drug, build_filters
from src.intelligence.llm_client import LLMClient
from src.intelligence.classifier import classify
from src.intelligence.summarizer import summarize_to_list


# ------------------------------------------------------------------
# Page config (must be the first Streamlit call)
# ------------------------------------------------------------------
st.set_page_config(page_title="SignalScope", page_icon="◉", layout="wide")


# ------------------------------------------------------------------
# Light glassmorphism theme (custom CSS)
# ------------------------------------------------------------------
# Design system: a light background with a very subtle teal/blue gradient (the
# blur needs something behind it to read as "glass"), and frosted translucent
# cards (backdrop-filter blur) on the important surfaces — KPIs, tables,
# expanders, the empty state. Single teal/cyan accent (#00B4D8), dark slate
# text. Cards keep a coloured left border by state; status columns use pills.
APP_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

html, body, [class*="css"], .stApp, button, input, textarea {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
}
/* Light background with a soft teal/blue gradient so the glass blur reads. */
.stApp {
    background:
        radial-gradient(1100px 560px at 12% -12%, rgba(0,180,216,0.16), transparent 60%),
        radial-gradient(1000px 520px at 100% 0%, rgba(59,130,246,0.12), transparent 55%),
        linear-gradient(180deg, #F5F9FD 0%, #E9F1F8 100%);
    background-attachment: fixed;
    color: #334155;
}
.block-container { padding-top: 2rem; max-width: 1120px; }
h1, h2, h3, h4 { color: #0F172A; font-weight: 600; letter-spacing: -0.01em; }
p, span, label, li { color: #334155; }
hr { border-color: rgba(15,23,42,0.10); }

/* Reusable frosted-glass look (used on the important cards below). */

/* --- Custom header --- */
.rr-top {
    display: flex; justify-content: space-between; align-items: center;
    padding-bottom: 12px; border-bottom: 1px solid rgba(15,23,42,0.10);
}
.rr-wordmark { font-weight: 700; font-size: .95rem; color: #0F172A; letter-spacing: -0.01em; }
.rr-tag { font-size: .72rem; font-weight: 600; letter-spacing: .14em; color: #0891B2; text-transform: uppercase; }
.rr-eyebrow { font-size: .72rem; font-weight: 700; letter-spacing: .16em; text-transform: uppercase; color: #0891B2; margin: 24px 0 8px; }
.rr-title { font-size: 2.2rem; font-weight: 700; color: #0F172A; letter-spacing: -0.025em; margin: 0 0 6px; }
.rr-sub { color: #64748B; font-size: .95rem; margin: 0; }

/* metadata badges row (frosted pills with thin border) */
.rr-badges { display: flex; flex-wrap: wrap; gap: 8px; margin: 16px 0 2px; }
.rr-badge {
    display: inline-flex; align-items: center; gap: 6px;
    padding: 5px 12px; border-radius: 999px;
    border: 1px solid rgba(255,255,255,0.7);
    background: rgba(255,255,255,0.45);
    backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px);
    color: #334155; font-size: .76rem; font-weight: 500; letter-spacing: .02em;
    box-shadow: 0 2px 10px rgba(15,23,42,0.05);
}
.rr-badge b { color: #0F172A; font-weight: 600; }
.rr-badge .dot { width: 6px; height: 6px; border-radius: 999px; background: #00B4D8; }

/* small uppercase section label */
.rr-label { font-size: .72rem; font-weight: 600; letter-spacing: .1em; text-transform: uppercase; color: #64748B; margin: 10px 0 6px; }

/* "analysing" banner */
.rr-an-label { font-size: .72rem; font-weight: 700; letter-spacing: .14em; text-transform: uppercase; color: #0891B2; }
.rr-an-name { font-size: 1.8rem; font-weight: 700; color: #0F172A; letter-spacing: -0.02em; margin-top: 2px; }

/* KPI cards (custom HTML) — FROSTED GLASS + coloured left border by state */
.rr-kpis { display: flex; gap: 14px; margin: 20px 0 8px; }
.rr-kpi {
    flex: 1; border-radius: 16px; padding: 18px 20px;
    background: rgba(255,255,255,0.55);
    backdrop-filter: blur(18px) saturate(150%);
    -webkit-backdrop-filter: blur(18px) saturate(150%);
    border: 1px solid rgba(255,255,255,0.75);
    border-left: 4px solid #3498DB;
    box-shadow: 0 10px 34px rgba(15,23,42,0.09);
}
.rr-kpi-title { font-size: .72rem; font-weight: 600; letter-spacing: .06em; text-transform: uppercase; color: #64748B; }
.rr-kpi-value { font-size: 1.9rem; font-weight: 700; color: #0F172A; line-height: 1.15; margin-top: 6px; }
.rr-kpi-status { font-size: .78rem; font-weight: 600; margin-top: 4px; }
.rr-kpi-detail { font-size: .78rem; color: #64748B; margin-top: 4px; }

/* empty state — frosted glass card */
.rr-empty {
    border-radius: 16px; padding: 28px 26px; margin-top: 6px;
    background: rgba(255,255,255,0.55);
    backdrop-filter: blur(18px) saturate(150%);
    -webkit-backdrop-filter: blur(18px) saturate(150%);
    border: 1px solid rgba(255,255,255,0.75);
    border-left: 4px solid #00B4D8;
    box-shadow: 0 10px 34px rgba(15,23,42,0.09);
}
.rr-empty-title { font-size: 1.05rem; font-weight: 600; color: #0F172A; }
.rr-empty-text { color: #334155; margin-top: 6px; font-size: .95rem; }
.rr-empty-tip { color: #64748B; font-size: .85rem; margin-top: 12px; }

/* AI result chips */
.rr-fieldlabel { font-size: .72rem; font-weight: 600; letter-spacing: .08em; text-transform: uppercase; color: #64748B; margin-right: 8px; }
.rr-pill { display: inline-block; padding: 3px 12px; border-radius: 999px; font-size: .78rem; font-weight: 600; letter-spacing: .02em; }

/* footer / byline */
.rr-footer {
    margin-top: 44px; padding-top: 16px; border-top: 1px solid rgba(15,23,42,0.10);
    display: flex; justify-content: space-between; align-items: center;
    color: #64748B; font-size: .8rem;
}
.rr-footer strong { color: #334155; font-weight: 600; }

/* Streamlit KPI metric cards (fallback) — frosted glass */
[data-testid="stMetric"] {
    background: rgba(255,255,255,0.55);
    backdrop-filter: blur(18px) saturate(150%);
    -webkit-backdrop-filter: blur(18px) saturate(150%);
    border: 1px solid rgba(255,255,255,0.75); border-radius: 16px;
    padding: 16px 18px; box-shadow: 0 10px 34px rgba(15,23,42,0.09);
}
[data-testid="stMetricValue"] { color: #0F172A; font-weight: 700; }
[data-testid="stMetricLabel"] p { color: #64748B; font-weight: 500; font-size: .78rem; letter-spacing: .04em; text-transform: uppercase; }
[data-testid="stMetricDelta"] { color: #0891B2 !important; }

/* Tabs: gray text, active = dark text + teal underline */
.stTabs [data-baseweb="tab-list"] { gap: 26px; border-bottom: 1px solid rgba(15,23,42,0.10); }
.stTabs [data-baseweb="tab"] { background: transparent; border: none; padding: 10px 2px; color: #64748B; font-weight: 500; }
.stTabs [aria-selected="true"] { color: #0F172A !important; border-bottom: 2px solid #00B4D8; }

/* Buttons: solid teal accent */
.stButton > button, .stDownloadButton > button {
    background: #00B4D8; border: 1px solid #00B4D8; color: #FFFFFF;
    border-radius: 10px; padding: 8px 18px; font-weight: 600;
    box-shadow: 0 6px 18px rgba(0,180,216,0.28); transition: all .15s ease;
}
.stButton > button:hover, .stDownloadButton > button:hover {
    background: #0891B2; border-color: #0891B2; color: #FFFFFF;
}

/* Inputs: frosted glass */
[data-testid="stTextInput"] input {
    background: rgba(255,255,255,0.6) !important;
    backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px);
    border: 1px solid rgba(255,255,255,0.8) !important;
    color: #0F172A !important; border-radius: 10px;
    box-shadow: 0 2px 10px rgba(15,23,42,0.05);
}
[data-testid="stTextInput"] input::placeholder { color: #94A3B8 !important; }
[data-testid="stTextInput"] input:focus {
    border-color: #00B4D8 !important; box-shadow: 0 0 0 3px rgba(0,180,216,0.20) !important;
}

/* Tables and expanders: frosted glass cards */
[data-testid="stDataFrame"] {
    border: 1px solid rgba(255,255,255,0.75); border-radius: 16px;
    box-shadow: 0 10px 34px rgba(15,23,42,0.08);
}
[data-testid="stExpander"] {
    border: 1px solid rgba(255,255,255,0.75); border-radius: 16px;
    background: rgba(255,255,255,0.5);
    backdrop-filter: blur(16px) saturate(150%);
    -webkit-backdrop-filter: blur(16px) saturate(150%);
    box-shadow: 0 10px 34px rgba(15,23,42,0.08);
}

/* Cleaner chrome */
#MainMenu { visibility: hidden; }
footer { visibility: hidden; }
header[data-testid="stHeader"] { background: transparent; }
</style>
"""
st.markdown(APP_CSS, unsafe_allow_html=True)


def _style_fig(fig):
    """Style a Plotly chart for the light glass theme (transparent bg, slate text)."""
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font_color="#64748B",
        title_font_color="#0F172A",
        margin=dict(l=10, r=10, t=50, b=10),
    )
    fig.update_xaxes(gridcolor="rgba(15,23,42,0.10)", zerolinecolor="rgba(15,23,42,0.10)")
    fig.update_yaxes(gridcolor="rgba(15,23,42,0.10)")
    return fig


def render_footer():
    """Byline shown at the bottom of every screen (incl. the empty state)."""
    st.markdown(
        '<div class="rr-footer">'
        '<span>Created by <strong>Miriam Martínez Santos, PhD</strong></span>'
        '<span>SignalScope · FDA / FAERS</span>'
        '</div>',
        unsafe_allow_html=True,
    )


# ------------------------------------------------------------------
# Header
# ------------------------------------------------------------------
st.markdown(
    """
    <div class="rr-top">
        <span class="rr-wordmark">SignalScope</span>
        <span class="rr-tag">FDA · FAERS</span>
    </div>
    <div class="rr-eyebrow">Pharmacovigilance · Signal detection</div>
    <div class="rr-title">Drug safety signals</div>
    <div class="rr-sub">Type a drug — SignalScope queries openFDA / FAERS live and
    detects its disproportionality signals, nothing else.</div>
    <div class="rr-badges">
        <span class="rr-badge"><span class="dot"></span>Live <b>openFDA / FAERS</b></span>
        <span class="rr-badge"><b>PRR · ROR · IC025</b></span>
        <span class="rr-badge">Evans <b>2001</b> criterion</span>
        <span class="rr-badge">van Puijenbroek <b>95% CI</b></span>
    </div>
    """,
    unsafe_allow_html=True,
)

# Persistent disclaimer, shown under the header on EVERY screen (it sits above
# the tabs and the empty-state st.stop(), so it always renders). A safety signal
# is a statistical hint, not proof — this must be visible, not buried in a tab.
st.caption(
    "⚕️ **Not medical advice.** Research and educational tool only — not a medical "
    "device and not validated for clinical or regulatory decisions. A safety "
    "*signal* is a statistical hint of disproportionate reporting; it does **not** "
    "prove causality or quantify risk. All outputs require expert review."
)


# ------------------------------------------------------------------
# Data (the local SQLite database — only needed for the optional "save")
# ------------------------------------------------------------------
# We anchor the DB path to THIS file's folder (an ABSOLUTE path), so the app
# always finds the same database no matter which folder Streamlit was launched
# from. A relative path would break if the working directory differs.
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "data", "regulatory_radar.db")


# @st.cache_resource: Streamlit creates this ONCE and reuses it across every
# rerun, so we never leak connections. init_db() creates the tables if they
# don't exist yet (idempotent), so a fresh/empty database never crashes.
@st.cache_resource
def get_conn():
    db.init_db(DB_PATH)
    return data.abrir_conexion(DB_PATH, check_same_thread=False)


# @st.cache_data: caches the RESULT of a search (a list of dicts) keyed by its
# arguments. Searching the same drug again returns instantly instead of hitting
# openFDA ~2N times — faster and kinder to the API's rate limit. ttl=3600s: the
# cache expires after an hour (FAERS itself only updates quarterly).
@st.cache_data(ttl=3600, show_spinner=False)
def search_openfda(name, top_n, sex, age_min, age_max, date_from, date_to):
    # The subgroup filters are part of the cache key, so a different filter
    # combination is treated as a different (fresh) search.
    client = OpenFDAClient()
    filters = build_filters(sex=sex, age_min=age_min, age_max=age_max,
                            date_from=date_from, date_to=date_to)
    return analyze_drug(client, name, top_n=top_n, filter_clauses=filters)


# ==================================================================
# THE ACTIVE DRUG
# ------------------------------------------------------------------
# The whole app revolves around ONE drug: the one you just searched. We
# remember it in st.session_state["active"]. Streamlit re-runs this script on
# every click, so session_state is how the app "remembers" things between
# reruns. Every new search OVERWRITES it, so old results never linger.
#
# Note: we do NOT open the database here. The app works fully without it; the
# DB is only touched when you click "Save" below. That way the dashboard never
# fails to load over a database issue.
# ==================================================================


# ---- Search bar (always visible, at the top) ----
st.markdown('<div class="rr-label">Search a drug</div>', unsafe_allow_html=True)
col_in, col_n, col_btn = st.columns([3, 1, 1], vertical_alignment="bottom")
drug_name = col_in.text_input(
    "Drug name", placeholder="e.g. OZEMPIC, KEYTRUDA, simvastatin",
    label_visibility="collapsed",
)
top_n = col_n.slider("Reactions", min_value=3, max_value=12, value=8)
search_clicked = col_btn.button("Search", use_container_width=True)

# ---- Optional subgroup filters (sex / age / reporting date) ----
with st.expander("Optional filters — sex, age, reporting date"):
    st.caption(
        "These restrict the WHOLE FAERS comparison — both this drug and the "
        "background of all other drugs — to the chosen subgroup, so the PRR/ROR "
        "stay meaningful. Narrower subgroups mean fewer reports and wider "
        "confidence intervals."
    )
    fc1, fc2, fc3 = st.columns(3)
    sex_choice = fc1.selectbox("Sex", ["Any", "Female", "Male"])
    age_range = fc2.slider("Age (years)", 0, 100, (0, 100))
    year_range = fc3.slider("Reporting year", 2004, 2025, (2004, 2025))

# Translate the UI into filter arguments. The full-range defaults mean
# "no filter", so the search behaves exactly as before unless you change them.
sex_val = None if sex_choice == "Any" else sex_choice.lower()
age_min, age_max = (None, None) if age_range == (0, 100) else age_range
if year_range == (2004, 2025):
    date_from = date_to = None
else:
    date_from, date_to = f"{year_range[0]}0101", f"{year_range[1]}1231"

# Human-readable summary of the active filters (shown on the results banner).
_parts = []
if sex_val:
    _parts.append(sex_choice)
if age_min is not None:
    _parts.append(f"{age_min}–{age_max} yr")
if date_from:
    _parts.append(f"{year_range[0]}–{year_range[1]}")
filter_label = " · ".join(_parts) if _parts else "All reports (no filter)"

if search_clicked:
    if not drug_name.strip():
        st.warning("Please type a drug name.")
    else:
        with st.spinner(f"Querying openFDA for “{drug_name}”… (may take a moment)"):
            try:
                results = search_openfda(drug_name.strip(), top_n, sex_val,
                                         age_min, age_max, date_from, date_to)
                # Store the new active drug; this REPLACES any previous one.
                st.session_state["active"] = {
                    "drug": drug_name.strip(), "results": results,
                    "filters": filter_label,
                }
                # Drop any report built for the previous drug (avoid stale files).
                st.session_state.pop("report_word", None)
                st.session_state.pop("report_pdf", None)
            except Exception as e:
                st.session_state.pop("active", None)
                st.error(f"Could not query openFDA: {e}")


# ---- Empty state: nothing searched yet ----
if "active" not in st.session_state:
    st.markdown(
        """
        <div class="rr-empty">
            <div class="rr-empty-title">Search a drug to begin</div>
            <div class="rr-empty-text">SignalScope queries openFDA / FAERS in
            real time and analyses only that drug — no pre-loaded or leftover data.</div>
            <div class="rr-empty-tip">Use the name as it appears in FAERS — usually
            the brand in upper case (KEYTRUDA) or the generic name (pembrolizumab).</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    render_footer()
    st.stop()   # stops the script here: nothing below is drawn


# ==================================================================
# FROM HERE ON WE HAVE AN ACTIVE DRUG
# ==================================================================
active = st.session_state["active"]
drug = active["drug"]
results = active["results"]

st.divider()
_flabel = active.get("filters", "All reports (no filter)")
st.markdown(
    f'<div class="rr-an-label">Analysing</div>'
    f'<div class="rr-an-name">{html.escape(drug)}</div>'
    f'<div class="rr-badges"><span class="rr-badge"><span class="dot"></span>'
    f'Subgroup: <b>{html.escape(_flabel)}</b></span></div>',
    unsafe_allow_html=True,
)

# If openFDA returned nothing, say so clearly and stop.
if not results:
    st.warning(
        f"openFDA returned no reactions for “{drug}”. Try another name "
        "(brand in upper case like KEYTRUDA, or the generic name)."
    )
    render_footer()
    st.stop()


# ---- KPIs about THIS drug ----
signals_only = [r for r in results if r["is_signal"]]
with_prr = [r for r in results if r["prr"] is not None]   # sorted by PRR desc
strongest = with_prr[0] if with_prr else None

# State colours (from the design system): blue = info, green = clear,
# orange = watch, red = flagged. Each card carries a coloured LEFT border.
BLUE, GREEN, ORANGE, RED = "#3498DB", "#2ECC71", "#E67E22", "#E74C3C"


def _kpi(border, title, value, status_html="", detail=""):
    """Render one KPI card (coloured left border) as HTML."""
    status = f'<div class="rr-kpi-status">{status_html}</div>' if status_html else ""
    det = f'<div class="rr-kpi-detail">{detail}</div>' if detail else ""
    return (
        f'<div class="rr-kpi" style="border-left-color:{border}">'
        f'<div class="rr-kpi-title">{title}</div>'
        f'<div class="rr-kpi-value">{value}</div>'
        f'{status}{det}</div>'
    )

# Safety-signals card turns red when there are signals, green when there are none.
sig_col = RED if signals_only else GREEN
sig_status = (
    f'<span style="color:{RED}">Signals detected</span>' if signals_only
    else f'<span style="color:{GREEN}">No signals</span>'
)
if strongest:
    strong_val = strongest["prr"]
    strong_status = f'<span style="color:{ORANGE}">{html.escape(strongest["reaction"].title())}</span>'
    strong_detail = f'{strongest["a"]} reports'
else:
    strong_val, strong_status, strong_detail = "—", "", ""

st.markdown(
    '<div class="rr-kpis">'
    + _kpi(BLUE, "Reactions analysed", len(results), detail="from FAERS reports")
    + _kpi(sig_col, "Safety signals", len(signals_only), sig_status, "Evans criterion")
    + _kpi(ORANGE, "Strongest PRR", strong_val, strong_status, strong_detail)
    + '</div>',
    unsafe_allow_html=True,
)


# ---- Tabs, ALL about the active drug ----
tab_signals, tab_ai, tab_report = st.tabs(
    ["Safety signals", "AI analysis", "Report"]
)

# --- Safety signals ---
with tab_signals:
    st.subheader(f"Pharmacovigilance signals for {drug} (FAERS)")
    st.markdown(
        f"**{len(results)} reactions analysed — {len(signals_only)} signal(s)** "
        "by the Evans criterion (PRR ≥ 2, ROR ≥ 2, ≥ 3 reports)."
    )
    def _ci(low, high):
        """Format a confidence interval as '[low–high]', or '—' if missing."""
        if low is None or high is None:
            return "—"
        return f"[{low:g} – {high:g}]"

    table = pd.DataFrame([{
        "Adverse reaction": r["reaction"].title(),
        "Reports": r["a"],
        "PRR": r["prr"] if r["prr"] is not None else "—",
        "PRR 95% CI": _ci(r.get("prr_ci_low"), r.get("prr_ci_high")),
        "ROR": r["ror"] if r["ror"] is not None else "—",
        "ROR 95% CI": _ci(r.get("ror_ci_low"), r.get("ror_ci_high")),
        "IC025": r["ic025"] if r.get("ic025") is not None else "—",
        "Signal": "Yes" if r["is_signal"] else "—",
    } for r in results])

    # Colour the "Signal" cell like a status pill: teal-green when it is a
    # signal, muted grey otherwise. st.dataframe accepts a pandas Styler.
    def _signal_pill(val):
        if val == "Yes":
            return "background-color: rgba(46,204,113,0.18); color: #2ECC71; font-weight: 600;"
        return "color: #667085;"

    st.dataframe(
        table.style.map(_signal_pill, subset=["Signal"]),
        use_container_width=True, hide_index=True,
    )
    st.caption(
        "PRR/ROR = how much more this reaction is reported for this drug than "
        "for all others. The **95% CI** shows the uncertainty: a narrow interval "
        "well above the threshold = robust; a wide interval crossing it = fragile "
        "(often few reports). **IC025 > 0** is a conservative signal indicator. "
        "These are disproportionality measures — they do **not** prove causality."
    )

    if with_prr:
        # Bar chart of PRR with ERROR BARS (the 95% CI) so uncertainty is visible.
        chart_df = pd.DataFrame({
            "Reaction": [r["reaction"].title() for r in with_prr],
            "PRR": [r["prr"] for r in with_prr],
            "err_plus": [(r["prr_ci_high"] - r["prr"])
                         if r.get("prr_ci_high") is not None else 0 for r in with_prr],
            "err_minus": [(r["prr"] - r["prr_ci_low"])
                          if r.get("prr_ci_low") is not None else 0 for r in with_prr],
        }).sort_values("PRR")
        fig = px.bar(
            chart_df, x="PRR", y="Reaction", orientation="h",
            color="PRR", color_continuous_scale="Teal",
            error_x="err_plus", error_x_minus="err_minus",
            title=f"PRR of {drug} reactions (bars = 95% confidence interval)",
        )
        fig.add_vline(x=2, line_dash="dash", line_color="#8B95A5",
                      annotation_text="signal threshold PRR=2")
        st.plotly_chart(_style_fig(fig), use_container_width=True)

    # Full transparency: the raw 2×2 contingency tables behind each number.
    with st.expander("Show the 2×2 contingency tables (raw counts)"):
        st.caption(
            "Every metric comes from these four counts of FAERS reports: "
            "a = this drug **with** the reaction, b = this drug **without** it, "
            "c = **other** drugs with it, d = other drugs without it."
        )
        st.dataframe(pd.DataFrame([{
            "Adverse reaction": r["reaction"].title(),
            "a (drug + reaction)": r["a"],
            "b (drug, no reaction)": r["b"],
            "c (others + reaction)": r["c"],
            "d (others, no reaction)": r["d"],
        } for r in results]), use_container_width=True, hide_index=True)

    with st.expander("Save this drug to my local database"):
        st.caption("Optional: store these signals so they persist for later "
                   "(e.g. to build historical reports).")
        if st.button("Save to database"):
            conn = get_conn()   # open the DB only now, on demand
            n = data.guardar_senales_farmaco(conn, drug, results)
            st.success(f"Saved “{drug}” with {n} signals.")

# --- AI analysis ---
with tab_ai:
    st.subheader(f"Local AI analysis of {drug} (Ollama)")
    llm = LLMClient()
    if not llm.is_available():
        st.warning(
            "Ollama is not available. Start the Ollama app or run "
            "`ollama serve` in a terminal, then come back to this tab."
        )
    else:
        st.success(f"Ollama connected (model: {llm.model})")
        st.caption("The AI reads the safety signals above and classifies their "
                   "relevance and therapeutic area, then summarises them.")
        if st.button("Analyse this drug with AI"):
            # Turn the computed signals into a short text the AI can read.
            signal_lines = [
                f"{r['reaction']}: PRR {r['prr']}, ROR {r['ror']}, "
                f"{r['a']} reports" + (" (signal)" if r["is_signal"] else "")
                for r in with_prr
            ]
            ai_text = (
                f"Drug: {drug}. Pharmacovigilance disproportionality signals "
                f"from FAERS (openFDA): " + "; ".join(signal_lines) + "."
            )
            with st.spinner("The AI is analysing the drug…"):
                classification = classify(ai_text, llm=llm)
                summary = summarize_to_list(ai_text, llm=llm)
            rel = classification["relevancia"]
            area = classification["area"].replace("_", " ").title()
            rel_color = {"high": "#E74C3C", "medium": "#E67E22",
                         "low": "#2ECC71"}.get(rel, "#8B95A5")
            st.markdown(
                f'<div style="margin:8px 0 4px">'
                f'<span class="rr-fieldlabel">Relevance</span>'
                f'<span class="rr-pill" style="color:{rel_color};'
                f'background:{rel_color}22;border:1px solid {rel_color}55">'
                f'{html.escape(rel.upper())}</span>'
                f'<span class="rr-fieldlabel" style="margin-left:22px">Therapeutic area</span>'
                f'<span class="rr-pill" style="color:#334155;background:rgba(15,23,42,0.06);'
                f'border:1px solid rgba(15,23,42,0.12)">{html.escape(area)}</span>'
                f'</div>',
                unsafe_allow_html=True,
            )
            st.caption(f"Reason: {classification['motivo']}")
            st.markdown("**AI summary:**")
            for point in summary:
                st.markdown(f"- {point}")
            st.caption(
                "⚠️ AI-generated by a local model — it can be wrong or invent "
                "details. Treat as a drafting aid, not a source of truth, and "
                "verify against the signals table above."
            )

# --- Report ---
with tab_report:
    st.subheader(f"Regulatory report for {drug}")
    st.write(
        "Build a professional report for this drug (executive summary, "
        "prioritised signals and methodology), ready to download as Word or PDF."
    )
    if st.button("Generate report for this drug"):
        with st.spinner("Gathering data and drafting the executive summary with AI…"):
            content = reporting.recopilar_contenido_busqueda(drug, results)
            buf_word = BytesIO()
            reporting.a_word(content, buf_word)
            buf_pdf = BytesIO()
            reporting.a_pdf_excelia(content, buf_pdf)   # branded PDF
            st.session_state["report_word"] = buf_word.getvalue()
            st.session_state["report_pdf"] = buf_pdf.getvalue()
        st.success("Report generated. Download it below.")

    if "report_word" in st.session_state:
        col_w, col_p = st.columns(2)
        col_w.download_button(
            "Download Word (.docx)",
            data=st.session_state["report_word"],
            file_name=f"regulatory_report_{drug}.docx",
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
        col_p.download_button(
            "Download PDF (.pdf)",
            data=st.session_state["report_pdf"],
            file_name=f"regulatory_report_{drug}.pdf",
            mime="application/pdf",
        )

render_footer()

# Nota: la conexión a la BD está cacheada con @st.cache_resource; vive toda la
# sesión y se reutiliza en cada rerun (sin fugas), por eso no la cerramos.
