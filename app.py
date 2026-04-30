import time
import streamlit as st
import plotly.graph_objects as go
from google import genai

# ── PAGE CONFIG ───────────────────────────────────────────────────────────────

st.set_page_config(page_title="Payment Orchestration Auditor", layout="wide")

# ── FINANCIAL TERMINAL THEME ──────────────────────────────────────────────────

st.markdown("""
<style>
    /* Dark terminal background */
    [data-testid="stAppViewContainer"] { background-color: #0a0e1a; color: #c9d1d9; }
    [data-testid="stHeader"] { background-color: #0a0e1a; }
    [data-testid="stSidebar"] { background-color: #0d1117; border-right: 1px solid #21262d; }
    [data-testid="stSidebar"] * { color: #8b949e !important; }
    [data-testid="stSidebar"] label { color: #c9d1d9 !important; }
    [data-testid="stSidebar"] .stSlider > div { color: #c9d1d9; }

    /* Main text */
    h1, h2, h3, h4 { color: #e6edf3 !important; }
    p, span, div { color: #c9d1d9; }

    /* Metric cards */
    [data-testid="stMetricLabel"] {
        font-family: 'Courier New', monospace !important;
        font-size: 11px !important;
        text-transform: uppercase;
        letter-spacing: 0.1em;
        color: #8b949e !important;
    }
    [data-testid="stMetricValue"] {
        font-family: 'Courier New', monospace !important;
        font-size: 26px !important;
        font-weight: 700;
    }

    /* Savings metric — Forest Green */
    .savings-metric [data-testid="stMetricValue"] { color: #3fb950 !important; }

    /* Leakage metric — Crimson */
    .leakage-metric [data-testid="stMetricValue"] { color: #f85149 !important; }

    /* Neutral metric */
    .neutral-metric [data-testid="stMetricValue"] { color: #58a6ff !important; }

    /* Dividers and borders */
    hr { border-color: #21262d; }

    /* Section labels */
    .terminal-label {
        font-family: 'Courier New', monospace;
        font-size: 11px;
        color: #3fb950;
        text-transform: uppercase;
        letter-spacing: 0.12em;
        margin-bottom: 4px;
    }

    /* Verdict box */
    .verdict-box {
        background: #0d1117;
        border: 1px solid #21262d;
        border-left: 3px solid #3fb950;
        color: #c9d1d9;
        padding: 24px 28px;
        border-radius: 4px;
        font-family: 'Courier New', monospace;
        font-size: 13px;
        line-height: 1.9;
    }
    .verdict-box .leakage-warn { color: #f85149; font-weight: bold; }

    /* Buttons */
    .stButton > button {
        background-color: #21262d;
        color: #3fb950;
        border: 1px solid #3fb950;
        font-family: 'Courier New', monospace;
        letter-spacing: 0.08em;
        font-size: 12px;
    }
    .stButton > button:hover { background-color: #3fb950; color: #0a0e1a; }

    /* Progress bar */
    .stProgress > div > div { background-color: #3fb950; }

    /* Tabs */
    .stTabs [data-baseweb="tab-list"] { border-bottom: 1px solid #21262d; }
    .stTabs [data-baseweb="tab"] {
        font-family: 'Courier New', monospace;
        font-size: 12px;
        letter-spacing: 0.06em;
        color: #8b949e;
    }
    .stTabs [aria-selected="true"] { color: #3fb950 !important; border-bottom: 2px solid #3fb950; }

    /* Caption */
    .stCaption { color: #6e7681 !important; font-family: 'Courier New', monospace; font-size: 11px; }
</style>
""", unsafe_allow_html=True)

# ── GEMINI CLIENT ─────────────────────────────────────────────────────────────

API_KEY = st.secrets.get("GEMINI_API_KEY", "")
client = genai.Client(api_key=API_KEY)

# ── CORE LOGIC ENGINE ─────────────────────────────────────────────────────────

def calculate_routing_economics(monthly_volume: float, aov: float, debit_pct: float) -> dict:
    annual_volume      = monthly_volume * 12
    annual_txns        = (monthly_volume / aov) * 12 if aov > 0 else 0

    # Flat Rate: 2.9% + $0.30 per transaction
    flat_rate_cost     = (annual_volume * 0.029) + (annual_txns * 0.30)
    flat_rate_eff      = flat_rate_cost / annual_volume * 100 if annual_volume > 0 else 0

    # IC++: blended interchange + 0.15% + $0.12 per transaction
    # Debit interchange (Reg II): 0.55% | Credit/Rewards: 2.20%
    credit_pct         = 1.0 - debit_pct
    blended_ic         = (debit_pct * 0.0055) + (credit_pct * 0.022)
    ic_rate            = blended_ic + 0.0015
    icpp_cost          = (annual_volume * ic_rate) + (annual_txns * 0.12)
    icpp_eff           = icpp_cost / annual_volume * 100 if annual_volume > 0 else 0

    leakage            = flat_rate_cost - icpp_cost   # positive = flat rate overpays
    leakage_pct        = (leakage / flat_rate_cost * 100) if flat_rate_cost > 0 else 0

    return {
        "annual_volume":     annual_volume,
        "annual_txns":       annual_txns,
        "flat_rate_cost":    flat_rate_cost,
        "flat_rate_eff":     flat_rate_eff,
        "icpp_cost":         icpp_cost,
        "icpp_eff":          icpp_eff,
        "blended_ic_pct":    blended_ic * 100,
        "leakage":           leakage,
        "leakage_pct":       leakage_pct,
    }

# ── SIDEBAR ───────────────────────────────────────────────────────────────────

st.sidebar.markdown("## ⬡ PAYMENT AUDITOR")
st.sidebar.markdown("<div class='terminal-label'>// Configuration</div>", unsafe_allow_html=True)
st.sidebar.markdown("---")

monthly_volume = st.sidebar.number_input(
    "Monthly Processing Volume ($)", min_value=10_000, max_value=50_000_000,
    value=500_000, step=10_000
)
aov = st.sidebar.number_input(
    "Average Order Value — AOV ($)", min_value=1, max_value=10_000, value=85, step=5
)

st.sidebar.markdown("---")
st.sidebar.markdown("<div class='terminal-label'>// Card Mix</div>", unsafe_allow_html=True)
debit_pct_int = st.sidebar.slider(
    "Debit Card Share (%)", min_value=0, max_value=100, value=40, step=5
)
debit_pct = debit_pct_int / 100
credit_pct = 1.0 - debit_pct

st.sidebar.markdown(f"""
<div style='font-family:Courier New;font-size:11px;color:#8b949e;line-height:1.8'>
  Debit (Reg II) &nbsp;&nbsp; {debit_pct_int}%<br>
  Credit/Rewards &nbsp; {100 - debit_pct_int}%<br>
  Blended IC &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
  {((debit_pct * 0.55) + (credit_pct * 2.20)):.2f}%
</div>
""", unsafe_allow_html=True)

# ── CALCULATE ─────────────────────────────────────────────────────────────────

ec = calculate_routing_economics(monthly_volume, aov, debit_pct)

# ── HEADER ────────────────────────────────────────────────────────────────────

st.markdown("# Payment Orchestration Auditor")
st.markdown("<div class='terminal-label'>// Flat Rate vs. Interchange Plus Plus (IC++) Analysis</div>",
            unsafe_allow_html=True)
st.markdown("---")

# ── TOP METRICS ───────────────────────────────────────────────────────────────

c1, c2, c3, c4 = st.columns(4)

with c1:
    st.markdown("<div class='neutral-metric'>", unsafe_allow_html=True)
    st.metric("Annual Processing Volume", f"${ec['annual_volume']:,.0f}")
    st.markdown("</div>", unsafe_allow_html=True)

with c2:
    st.markdown("<div class='neutral-metric'>", unsafe_allow_html=True)
    st.metric("Annual Transactions", f"{ec['annual_txns']:,.0f}")
    st.markdown("</div>", unsafe_allow_html=True)

with c3:
    st.markdown("<div class='leakage-metric'>", unsafe_allow_html=True)
    st.metric("Net Profit Leakage (Annual)", f"${ec['leakage']:,.0f}",
              delta=f"{ec['leakage_pct']:.1f}% overpay on flat rate")
    st.markdown("</div>", unsafe_allow_html=True)

with c4:
    st.markdown("<div class='savings-metric'>", unsafe_allow_html=True)
    st.metric("Potential Annual Savings", f"${ec['leakage']:,.0f}",
              delta="switching to IC++")
    st.markdown("</div>", unsafe_allow_html=True)

st.markdown("---")

# ── TABS ──────────────────────────────────────────────────────────────────────

tab1, tab2 = st.tabs(["📊  Cost Analysis", "🤖  AI Strategic Analyst"])

# ════════════════════════════════════════════════════════════════════════════════
# TAB 1 — COST ANALYSIS
# ════════════════════════════════════════════════════════════════════════════════

with tab1:

    col_chart, col_table = st.columns([3, 2])

    with col_chart:
        st.markdown("### Cost Comparison")
        st.caption("Annual total cost by pricing model")

        fig = go.Figure()
        fig.add_trace(go.Bar(
            name="IC++ (Interchange Plus)",
            y=["IC++ Model", "Flat Rate Model"],
            x=[ec['icpp_cost'], ec['flat_rate_cost']],
            orientation="h",
            marker_color=["#3fb950", "#f85149"],
            text=[f"${ec['icpp_cost']:,.0f}", f"${ec['flat_rate_cost']:,.0f}"],
            textposition="outside",
            textfont=dict(family="Courier New", size=13, color="#c9d1d9"),
        ))
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0d1117",
            plot_bgcolor="#0d1117",
            height=220,
            showlegend=False,
            margin=dict(l=10, r=80, t=20, b=20),
            xaxis=dict(
                tickformat="$,.0f",
                gridcolor="#21262d",
                tickfont=dict(family="Courier New", size=11, color="#8b949e"),
            ),
            yaxis=dict(tickfont=dict(family="Courier New", size=12, color="#c9d1d9")),
        )
        st.plotly_chart(fig, use_container_width=True)

        # Effective rate comparison bar
        st.markdown("### Effective Processing Rate")
        st.caption("Actual cost as % of volume processed")

        fig2 = go.Figure()
        fig2.add_trace(go.Bar(
            y=["IC++ Eff. Rate", "Flat Rate Eff. Rate"],
            x=[ec['icpp_eff'], ec['flat_rate_eff']],
            orientation="h",
            marker_color=["#3fb950", "#f85149"],
            text=[f"{ec['icpp_eff']:.3f}%", f"{ec['flat_rate_eff']:.3f}%"],
            textposition="outside",
            textfont=dict(family="Courier New", size=13, color="#c9d1d9"),
        ))
        fig2.update_layout(
            template="plotly_dark",
            paper_bgcolor="#0d1117",
            plot_bgcolor="#0d1117",
            height=200,
            showlegend=False,
            margin=dict(l=10, r=80, t=20, b=20),
            xaxis=dict(
                tickformat=".2f",
                ticksuffix="%",
                gridcolor="#21262d",
                tickfont=dict(family="Courier New", size=11, color="#8b949e"),
            ),
            yaxis=dict(tickfont=dict(family="Courier New", size=12, color="#c9d1d9")),
        )
        st.plotly_chart(fig2, use_container_width=True)

    with col_table:
        st.markdown("### Model Breakdown")

        rows = [
            ("Model",              "Flat Rate",                        "IC++"),
            ("Rate Structure",     "2.9% + $0.30/txn",                f"{ec['blended_ic_pct']:.2f}% IC + 0.15% + $0.12/txn"),
            ("Annual Volume Cost", f"${ec['annual_volume']*0.029:,.0f}", f"${ec['annual_volume']*(ec['blended_ic_pct']/100+0.0015):,.0f}"),
            ("Annual Per-Txn Fee", f"${ec['annual_txns']*0.30:,.0f}", f"${ec['annual_txns']*0.12:,.0f}"),
            ("Total Annual Cost",  f"${ec['flat_rate_cost']:,.0f}",    f"${ec['icpp_cost']:,.0f}"),
            ("Effective Rate",     f"{ec['flat_rate_eff']:.3f}%",      f"{ec['icpp_eff']:.3f}%"),
        ]

        table_html = """
        <table style='width:100%;border-collapse:collapse;font-family:Courier New;font-size:12px;'>
        <tr style='border-bottom:1px solid #21262d'>
            <th style='text-align:left;padding:8px 6px;color:#8b949e;font-weight:normal;text-transform:uppercase;font-size:10px;letter-spacing:0.08em'>Field</th>
            <th style='text-align:right;padding:8px 6px;color:#f85149;font-weight:normal;text-transform:uppercase;font-size:10px;letter-spacing:0.08em'>Flat Rate</th>
            <th style='text-align:right;padding:8px 6px;color:#3fb950;font-weight:normal;text-transform:uppercase;font-size:10px;letter-spacing:0.08em'>IC++</th>
        </tr>
        """
        for label, flat, icpp in rows[1:]:
            table_html += f"""
            <tr style='border-bottom:1px solid #161b22'>
                <td style='padding:9px 6px;color:#8b949e'>{label}</td>
                <td style='padding:9px 6px;text-align:right;color:#f85149'>{flat}</td>
                <td style='padding:9px 6px;text-align:right;color:#3fb950'>{icpp}</td>
            </tr>"""
        table_html += "</table>"
        st.markdown(table_html, unsafe_allow_html=True)

        st.markdown("<br>", unsafe_allow_html=True)

        leakage_color = "#f85149" if ec['leakage'] > 0 else "#3fb950"
        direction     = "overpaying" if ec['leakage'] > 0 else "already optimized"
        st.markdown(f"""
        <div style='background:#0d1117;border:1px solid #21262d;border-left:3px solid {leakage_color};
                    padding:16px;border-radius:4px;font-family:Courier New;font-size:12px;line-height:1.8'>
            <div style='color:#8b949e;font-size:10px;text-transform:uppercase;letter-spacing:0.1em;margin-bottom:8px'>
                // Leakage Summary
            </div>
            <span style='color:{leakage_color};font-size:20px;font-weight:700'>${ec['leakage']:,.0f}</span>
            <span style='color:#8b949e'> / year</span><br>
            <span style='color:#c9d1d9'>You are currently <b>{direction}</b><br>
            by <b>{ec['leakage_pct']:.1f}%</b> relative to IC++ pricing.</span>
        </div>
        """, unsafe_allow_html=True)

# ════════════════════════════════════════════════════════════════════════════════
# TAB 2 — AI STRATEGIC ANALYST
# ════════════════════════════════════════════════════════════════════════════════

with tab2:
    st.markdown("### AI Strategic Analyst")
    st.caption("Powered by Gemini 2.5 Flash-Lite · Persona: Fintech PE Associate")

    threshold = 50_000
    regime    = "HIGH_LEAKAGE" if ec['leakage'] > threshold else "LOW_LEAKAGE"

    col_pre, _ = st.columns([1, 2])
    with col_pre:
        color   = "#f85149" if regime == "HIGH_LEAKAGE" else "#3fb950"
        label   = f"LEAKAGE > $50K — Direct-to-Bank Orchestration Recommended" if regime == "HIGH_LEAKAGE" \
                  else f"LEAKAGE < $50K — Aggregated Provider Viable"
        st.markdown(f"""
        <div style='background:#0d1117;border:1px solid #21262d;border-left:3px solid {color};
                    padding:12px 16px;border-radius:4px;font-family:Courier New;font-size:11px;
                    color:{color};text-transform:uppercase;letter-spacing:0.08em;margin-bottom:16px'>
            // {label}
        </div>
        """, unsafe_allow_html=True)

    if st.button("Run Strategic Analysis"):
        st.caption("⏱ Estimated time: 10 – 20 seconds")
        progress = st.progress(0, text="Initializing Gemini model...")
        for pct, label in [
            (20, "Parsing payment economics..."),
            (45, "Benchmarking interchange rates..."),
            (70, "Modeling orchestration ROI..."),
            (90, "Drafting strategic recommendation..."),
        ]:
            time.sleep(0.6)
            progress.progress(pct, text=label)

        with st.spinner("Waiting for Gemini response..."):
            orchestration_rec = (
                "RECOMMEND: Move to a direct-to-bank orchestration layer (e.g., Spreedly, Gr4vy, or direct acquiring). "
                "The leakage justifies the operational overhead of managing multiple processor connections."
            ) if regime == "HIGH_LEAKAGE" else (
                "RECOMMEND: Remain on an aggregated provider (e.g., Stripe, Braintree). "
                "The leakage does not justify the operational overhead and integration costs of a direct orchestration layer."
            )

            prompt = f"""
You are a Fintech PE Associate at a top-tier growth equity firm. You are reviewing the payment stack
economics of a portfolio company and must deliver a crisp, actionable strategic memo.

PAYMENT ECONOMICS:
- Monthly Processing Volume: ${monthly_volume:,}
- Annual Processing Volume: ${ec['annual_volume']:,}
- Average Order Value: ${aov}
- Annual Transactions: {ec['annual_txns']:,.0f}
- Card Mix: {debit_pct_int}% Debit / {100 - debit_pct_int}% Credit/Rewards
- Blended Interchange Rate: {ec['blended_ic_pct']:.2f}%

COST ANALYSIS:
- Flat Rate (2.9% + $0.30): ${ec['flat_rate_cost']:,.0f}/yr ({ec['flat_rate_eff']:.3f}% effective)
- IC++ Pricing: ${ec['icpp_cost']:,.0f}/yr ({ec['icpp_eff']:.3f}% effective)
- Net Profit Leakage: ${ec['leakage']:,.0f}/yr ({ec['leakage_pct']:.1f}% overpay)
- Leakage Regime: {"ABOVE" if regime == "HIGH_LEAKAGE" else "BELOW"} $50,000 threshold

ROUTING DIRECTIVE: {orchestration_rec}

Respond ONLY in this exact format — no preamble, no extra headers:

EXECUTIVE SUMMARY
[One sentence on overall payment stack efficiency]

PROFIT LEAKAGE ANALYSIS
[2-3 sentences: what is driving the leakage, the card mix impact, and the magnitude relative to industry benchmarks]

ORCHESTRATION RECOMMENDATION
[2-3 sentences: specific recommendation on payment routing strategy, naming real infrastructure providers where relevant]

IMPLEMENTATION PRIORITY
[Exactly one of: IMMEDIATE ACTION | MONITOR & OPTIMIZE | HOLD — followed by one sentence justification]
"""
            response = client.models.generate_content(model="gemini-2.5-flash-lite", contents=prompt)

        progress.progress(100, text="Analysis complete.")
        time.sleep(0.4)
        progress.empty()

        st.markdown(
            f'<div class="verdict-box">{response.text.replace(chr(10), "<br>")}</div>',
            unsafe_allow_html=True,
        )
