import time
import streamlit as st
import streamlit.components.v1 as components
import plotly.graph_objects as go
from google import genai

# ── PAGE CONFIG ───────────────────────────────────────────────────────────────

st.set_page_config(page_title="Payment Orchestration Auditor", layout="wide")

# ── FINANCIAL TERMINAL THEME ──────────────────────────────────────────────────

st.markdown("""
<style>
    [data-testid="stAppViewContainer"] { background-color: #0a0e1a; color: #c9d1d9; }
    [data-testid="stHeader"] { background-color: #0a0e1a; }
    [data-testid="stSidebar"] { background-color: #0d1117; border-right: 1px solid #21262d; }
    [data-testid="stSidebar"] * { color: #8b949e !important; }
    [data-testid="stSidebar"] label { color: #c9d1d9 !important; }
    h1, h2, h3, h4 { color: #e6edf3 !important; }
    p, span, div { color: #c9d1d9; }
    [data-testid="stMetricLabel"] {
        font-family: 'Courier New', monospace !important;
        font-size: 11px !important;
        text-transform: uppercase;
        letter-spacing: 0.1em;
        color: #8b949e !important;
    }
    [data-testid="stMetricValue"] {
        font-family: 'Courier New', monospace !important;
        font-size: 24px !important;
        font-weight: 700;
    }
    .savings-metric [data-testid="stMetricValue"] { color: #3fb950 !important; }
    .leakage-metric [data-testid="stMetricValue"] { color: #f85149 !important; }
    .neutral-metric [data-testid="stMetricValue"] { color: #58a6ff !important; }
    .warn-metric [data-testid="stMetricValue"] { color: #e3b341 !important; }
    hr { border-color: #21262d; }
    .terminal-label {
        font-family: 'Courier New', monospace;
        font-size: 11px;
        color: #3fb950;
        text-transform: uppercase;
        letter-spacing: 0.12em;
        margin-bottom: 4px;
    }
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
    .stButton > button {
        background-color: #21262d;
        color: #3fb950;
        border: 1px solid #3fb950;
        font-family: 'Courier New', monospace;
        letter-spacing: 0.08em;
        font-size: 12px;
    }
    .stButton > button:hover { background-color: #3fb950; color: #0a0e1a; }
    .stProgress > div > div { background-color: #3fb950; }
    .stTabs [data-baseweb="tab-list"] { border-bottom: 1px solid #21262d; }
    .stTabs [data-baseweb="tab"] {
        font-family: 'Courier New', monospace;
        font-size: 12px;
        letter-spacing: 0.06em;
        color: #8b949e;
    }
    .stTabs [aria-selected="true"] { color: #3fb950 !important; border-bottom: 2px solid #3fb950; }
    .stCaption { color: #6e7681 !important; font-family: 'Courier New', monospace; font-size: 11px; }
</style>
""", unsafe_allow_html=True)

# ── GEMINI CLIENT ─────────────────────────────────────────────────────────────

API_KEY = st.secrets.get("GEMINI_API_KEY", "")
client = genai.Client(api_key=API_KEY)

# ── REGIONAL INTERCHANGE RATES ────────────────────────────────────────────────

REGION_RATES = {
    "United States":   {"debit": 0.0055, "credit": 0.0220, "capped": False, "source": "Reg II / uncapped credit"},
    "European Union":  {"debit": 0.0020, "credit": 0.0030, "capped": True,  "source": "PSD2 / IFR caps"},
    "United Kingdom":  {"debit": 0.0020, "credit": 0.0030, "capped": True,  "source": "UK IFR (post-Brexit)"},
    "Australia":       {"debit": 0.0050, "credit": 0.0050, "capped": True,  "source": "RBA weighted avg cap"},
    "Canada":          {"debit": 0.0048, "credit": 0.0150, "capped": False, "source": "Visa/MC Code of Conduct"},
}

# ── CORE LOGIC ENGINE ─────────────────────────────────────────────────────────

def calculate_routing_economics(
    monthly_volume: float,
    aov: float,
    debit_pct: float,
    region: str,
    is_cnp: bool,
    chargeback_rate_pct: float,
) -> dict:
    annual_volume = monthly_volume * 12
    annual_txns   = (monthly_volume / aov) * 12 if aov > 0 else 0

    # Regional interchange rates
    rates      = REGION_RATES[region]
    credit_pct = 1.0 - debit_pct
    blended_ic = (debit_pct * rates["debit"]) + (credit_pct * rates["credit"])

    # CNP premium (+0.20%) — not applied in capped regions where rates are already regulated
    cnp_premium = 0.002 if (is_cnp and not rates["capped"]) else 0.0
    blended_ic += cnp_premium

    # Chargeback cost layer (applies to all models)
    chargeback_fee      = 20.0
    annual_chargebacks  = annual_txns * (chargeback_rate_pct / 100)
    chargeback_cost     = annual_chargebacks * chargeback_fee

    # Flat Rate: 2.9% + $0.30 per transaction
    flat_rate_cost = (annual_volume * 0.029) + (annual_txns * 0.30) + chargeback_cost
    flat_rate_eff  = flat_rate_cost / annual_volume * 100 if annual_volume > 0 else 0

    # IC++: blended interchange + 0.15% markup + $0.12 per transaction
    ic_rate    = blended_ic + 0.0015
    icpp_cost  = (annual_volume * ic_rate) + (annual_txns * 0.12) + chargeback_cost
    icpp_eff   = icpp_cost / annual_volume * 100 if annual_volume > 0 else 0

    # ACH / bank rail: 0.5% capped at $5 per transaction
    ach_cost_per_txn = min(aov * 0.005, 5.00)
    ach_viable       = aov >= 20 and not is_cnp
    ach_cost         = (annual_txns * ach_cost_per_txn) + chargeback_cost
    ach_eff          = ach_cost / annual_volume * 100 if annual_volume > 0 else 0

    leakage     = flat_rate_cost - icpp_cost
    leakage_pct = (leakage / flat_rate_cost * 100) if flat_rate_cost > 0 else 0

    best_cost   = min(icpp_cost, ach_cost if ach_viable else icpp_cost)
    best_model  = "ACH" if (ach_viable and ach_cost < icpp_cost) else "IC++"
    max_savings = flat_rate_cost - best_cost

    return {
        "annual_volume":      annual_volume,
        "annual_txns":        annual_txns,
        "flat_rate_cost":     flat_rate_cost,
        "flat_rate_eff":      flat_rate_eff,
        "icpp_cost":          icpp_cost,
        "icpp_eff":           icpp_eff,
        "ach_cost":           ach_cost,
        "ach_eff":            ach_eff,
        "ach_viable":         ach_viable,
        "ach_cost_per_txn":   ach_cost_per_txn,
        "blended_ic_pct":     blended_ic * 100,
        "cnp_premium_pct":    cnp_premium * 100,
        "chargeback_cost":    chargeback_cost,
        "annual_chargebacks": annual_chargebacks,
        "leakage":            leakage,
        "leakage_pct":        leakage_pct,
        "best_model":         best_model,
        "max_savings":        max_savings,
        "region_source":      rates["source"],
        "region_capped":      rates["capped"],
    }

# ── SIDEBAR ───────────────────────────────────────────────────────────────────

st.sidebar.markdown("## ⬡ PAYMENT AUDITOR")
st.sidebar.markdown("<div class='terminal-label'>// Volume & Pricing</div>", unsafe_allow_html=True)
st.sidebar.markdown("---")

monthly_volume = st.sidebar.number_input(
    "Monthly Processing Volume ($)", min_value=10_000, max_value=50_000_000,
    value=500_000, step=10_000,
)
aov = st.sidebar.number_input(
    "Average Order Value — AOV ($)", min_value=1, max_value=10_000, value=85, step=5,
)

st.sidebar.markdown("---")
st.sidebar.markdown("<div class='terminal-label'>// Card Mix</div>", unsafe_allow_html=True)
debit_pct_int = st.sidebar.slider("Debit Card Share (%)", 0, 100, 40, step=5)
debit_pct     = debit_pct_int / 100
credit_pct    = 1.0 - debit_pct

st.sidebar.markdown("---")
st.sidebar.markdown("<div class='terminal-label'>// Geography & Channel</div>", unsafe_allow_html=True)
region = st.sidebar.selectbox("Regulatory Region", list(REGION_RATES.keys()))
is_cnp = st.sidebar.checkbox("Card Not Present (e-commerce / CNP)", value=False)

if is_cnp and REGION_RATES[region]["capped"]:
    st.sidebar.caption("CNP premium waived — interchange already regulated in this region.")
elif is_cnp:
    st.sidebar.caption("+0.20% CNP premium applied to IC++ interchange.")

st.sidebar.markdown("---")
st.sidebar.markdown("<div class='terminal-label'>// Risk Layer</div>", unsafe_allow_html=True)
chargeback_rate_pct = st.sidebar.slider(
    "Chargeback Rate (% of transactions)", min_value=0.1, max_value=2.0, value=0.5, step=0.1,
)
if chargeback_rate_pct > 1.0:
    st.sidebar.warning("⚠️ Above 1.0% — Visa Excessive Chargeback Program threshold. Processor penalties may apply.")

# ── CALCULATE ─────────────────────────────────────────────────────────────────

ec = calculate_routing_economics(monthly_volume, aov, debit_pct, region, is_cnp, chargeback_rate_pct)

# ── HEADER ────────────────────────────────────────────────────────────────────

st.markdown("# Payment Orchestration Auditor")
st.markdown(
    f"<div class='terminal-label'>// Flat Rate vs. IC++ vs. ACH Rail &nbsp;·&nbsp; "
    f"Region: {region} &nbsp;·&nbsp; {REGION_RATES[region]['source']}</div>",
    unsafe_allow_html=True,
)
st.markdown("---")

# ── TOP METRICS ───────────────────────────────────────────────────────────────

c1, c2, c3, c4, c5 = st.columns(5)

with c1:
    st.markdown("<div class='neutral-metric'>", unsafe_allow_html=True)
    st.metric("Annual Volume", f"${ec['annual_volume']:,.0f}")
    st.markdown("</div>", unsafe_allow_html=True)

with c2:
    st.markdown("<div class='neutral-metric'>", unsafe_allow_html=True)
    st.metric("Annual Transactions", f"{ec['annual_txns']:,.0f}")
    st.markdown("</div>", unsafe_allow_html=True)

with c3:
    st.markdown("<div class='leakage-metric'>", unsafe_allow_html=True)
    st.metric("Net Profit Leakage", f"${ec['leakage']:,.0f}",
              delta=f"{ec['leakage_pct']:.1f}% overpay vs IC++")
    st.markdown("</div>", unsafe_allow_html=True)

with c4:
    st.markdown("<div class='savings-metric'>", unsafe_allow_html=True)
    st.metric(f"Max Savings (vs {ec['best_model']})", f"${ec['max_savings']:,.0f}",
              delta=f"switching to {ec['best_model']}")
    st.markdown("</div>", unsafe_allow_html=True)

with c5:
    st.markdown("<div class='warn-metric'>", unsafe_allow_html=True)
    st.metric("Chargeback Exposure", f"${ec['chargeback_cost']:,.0f}",
              delta=f"{ec['annual_chargebacks']:,.0f} incidents/yr")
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
        st.caption("Annual total cost by pricing model (includes chargeback exposure)")

        ach_label = "ACH Rail" if ec['ach_viable'] else "ACH Rail (not recommended)"
        bar_labels = [ach_label, "IC++ Model", "Flat Rate Model"]
        bar_values = [ec['ach_cost'], ec['icpp_cost'], ec['flat_rate_cost']]
        bar_colors = ["#58a6ff", "#3fb950", "#f85149"]
        bar_texts  = [f"${v:,.0f}" for v in bar_values]

        fig = go.Figure()
        fig.add_trace(go.Bar(
            y=bar_labels, x=bar_values, orientation="h",
            marker_color=bar_colors,
            text=bar_texts, textposition="outside",
            textfont=dict(family="Courier New", size=12, color="#c9d1d9"),
        ))
        fig.update_layout(
            template="plotly_dark", paper_bgcolor="#0d1117", plot_bgcolor="#0d1117",
            height=260, showlegend=False, margin=dict(l=10, r=90, t=20, b=20),
            xaxis=dict(tickformat="$,.0f", gridcolor="#21262d",
                       tickfont=dict(family="Courier New", size=11, color="#8b949e")),
            yaxis=dict(tickfont=dict(family="Courier New", size=12, color="#c9d1d9")),
        )
        st.plotly_chart(fig, use_container_width=True)

        st.markdown("### Effective Processing Rate")
        st.caption("All-in cost as % of annual volume (inc. chargebacks)")

        fig2 = go.Figure()
        fig2.add_trace(go.Bar(
            y=[ach_label, "IC++ Eff. Rate", "Flat Rate Eff. Rate"],
            x=[ec['ach_eff'], ec['icpp_eff'], ec['flat_rate_eff']],
            orientation="h",
            marker_color=["#58a6ff", "#3fb950", "#f85149"],
            text=[f"{v:.3f}%" for v in [ec['ach_eff'], ec['icpp_eff'], ec['flat_rate_eff']]],
            textposition="outside",
            textfont=dict(family="Courier New", size=12, color="#c9d1d9"),
        ))
        fig2.update_layout(
            template="plotly_dark", paper_bgcolor="#0d1117", plot_bgcolor="#0d1117",
            height=240, showlegend=False, margin=dict(l=10, r=80, t=20, b=20),
            xaxis=dict(tickformat=".2f", ticksuffix="%", gridcolor="#21262d",
                       tickfont=dict(family="Courier New", size=11, color="#8b949e")),
            yaxis=dict(tickfont=dict(family="Courier New", size=12, color="#c9d1d9")),
        )
        st.plotly_chart(fig2, use_container_width=True)

    with col_table:
        st.markdown("### Model Breakdown")

        ach_rate_str = f"0.5% (cap ${ec['ach_cost_per_txn']:.2f}/txn)"
        ach_note     = "" if ec['ach_viable'] else " ⚠"

        rows = [
            ("Rate Structure",
             "2.9% + $0.30/txn",
             f"{ec['blended_ic_pct']:.2f}% IC + 0.15% + $0.12/txn",
             ach_rate_str + ach_note),
            ("Volume-based Fee",
             f"${ec['annual_volume']*0.029:,.0f}",
             f"${ec['annual_volume']*(ec['blended_ic_pct']/100+0.0015):,.0f}",
             f"${ec['annual_txns']*ec['ach_cost_per_txn']:,.0f}"),
            ("Per-Txn Fee",
             f"${ec['annual_txns']*0.30:,.0f}",
             f"${ec['annual_txns']*0.12:,.0f}",
             "—"),
            ("Chargeback Cost",
             f"${ec['chargeback_cost']:,.0f}",
             f"${ec['chargeback_cost']:,.0f}",
             f"${ec['chargeback_cost']:,.0f}"),
            ("Total Annual Cost",
             f"${ec['flat_rate_cost']:,.0f}",
             f"${ec['icpp_cost']:,.0f}",
             f"${ec['ach_cost']:,.0f}"),
            ("Effective Rate",
             f"{ec['flat_rate_eff']:.3f}%",
             f"{ec['icpp_eff']:.3f}%",
             f"{ec['ach_eff']:.3f}%"),
        ]

        table_html = """
<style>
  body { margin:0; background:#0d1117; }
  table { width:100%; border-collapse:collapse; font-family:'Courier New',monospace; font-size:11px; }
  th { padding:8px 6px; font-weight:normal; text-transform:uppercase; font-size:10px; letter-spacing:0.08em; border-bottom:1px solid #21262d; }
  td { padding:8px 6px; border-bottom:1px solid #161b22; }
  .f { color:#8b949e; text-align:left; }
  .fr { color:#f85149; text-align:right; }
  .ic { color:#3fb950; text-align:right; }
  .ac { color:#58a6ff; text-align:right; }
</style>
<table>
  <tr>
    <th class='f'>Field</th>
    <th class='fr'>Flat Rate</th>
    <th class='ic'>IC++</th>
    <th class='ac'>ACH Rail</th>
  </tr>
"""
        for label, flat, icpp, ach in rows:
            table_html += f"""  <tr>
    <td class='f'>{label}</td>
    <td class='fr'>{flat}</td>
    <td class='ic'>{icpp}</td>
    <td class='ac'>{ach}</td>
  </tr>
"""
        table_html += "</table>"

        # Use components.html to bypass Streamlit's markdown sanitizer
        components.html(table_html, height=240, scrolling=False)

        st.markdown("<br>", unsafe_allow_html=True)

        best_cost   = min(ec['icpp_cost'], ec['ach_cost'] if ec['ach_viable'] else ec['icpp_cost'])
        best_label  = ec['best_model']
        save_color  = "#3fb950" if ec['max_savings'] > 0 else "#8b949e"
        leak_color  = "#f85149" if ec['leakage'] > 0 else "#3fb950"
        direction   = "overpaying" if ec['leakage'] > 0 else "already optimized"

        st.markdown(f"""
<div style='background:#0d1117;border:1px solid #21262d;border-left:3px solid {save_color};
            padding:16px;border-radius:4px;font-family:Courier New;font-size:12px;line-height:1.8'>
  <div style='color:#8b949e;font-size:10px;text-transform:uppercase;letter-spacing:0.1em;margin-bottom:8px'>
    // Best-Route Summary
  </div>
  <span style='color:{save_color};font-size:18px;font-weight:700'>${ec['max_savings']:,.0f}</span>
  <span style='color:#8b949e'> max annual savings → {best_label}</span><br>
  <span style='color:{leak_color}'>Flat Rate vs IC++: {direction} by {ec['leakage_pct']:.1f}%</span><br>
  <span style='color:#8b949e'>Blended IC: {ec['blended_ic_pct']:.2f}%
  {f"(+{ec['cnp_premium_pct']:.2f}% CNP premium)" if ec['cnp_premium_pct'] > 0 else ""}
  · {ec['region_source']}</span>
</div>
        """, unsafe_allow_html=True)

        if not ec['ach_viable']:
            st.markdown("""
<div style='margin-top:12px;background:#0d1117;border:1px solid #21262d;border-left:3px solid #e3b341;
            padding:12px 16px;border-radius:4px;font-family:Courier New;font-size:11px;color:#e3b341'>
  ⚠ ACH not recommended — low AOV or CNP channel requires additional identity verification overhead.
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

    if regime == "HIGH_LEAKAGE":
        if ec['ach_viable'] and ec['ach_cost'] < ec['icpp_cost']:
            routing_dir = "RECOMMEND: Evaluate ACH/bank-pull orchestration (e.g., Plaid, Modern Treasury, Stripe Financial Connections) — leakage is high AND ACH is viable for this AOV profile."
        else:
            routing_dir = "RECOMMEND: Move to direct-to-bank orchestration layer (e.g., Spreedly, Gr4vy, direct acquiring) — leakage exceeds $50K threshold."
    else:
        routing_dir = "RECOMMEND: Remain on aggregated provider (e.g., Stripe, Braintree) — leakage does not justify orchestration overhead."

    col_pre, _ = st.columns([1, 2])
    with col_pre:
        color = "#f85149" if regime == "HIGH_LEAKAGE" else "#3fb950"
        label = "LEAKAGE > $50K — Action Required" if regime == "HIGH_LEAKAGE" else "LEAKAGE < $50K — Aggregated Provider Viable"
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
        for pct, lbl in [
            (20, "Parsing payment economics..."),
            (45, "Benchmarking interchange rates..."),
            (70, "Modeling orchestration ROI..."),
            (90, "Drafting strategic recommendation..."),
        ]:
            time.sleep(0.6)
            progress.progress(pct, text=lbl)

        with st.spinner("Waiting for Gemini response..."):
            prompt = f"""
You are a Fintech PE Associate at a top-tier growth equity firm reviewing the payment stack
economics of a portfolio company. Deliver a crisp, actionable strategic memo.

PAYMENT ECONOMICS:
- Region: {region} ({REGION_RATES[region]['source']})
- Monthly Processing Volume: ${monthly_volume:,}
- Annual Processing Volume: ${ec['annual_volume']:,}
- Average Order Value: ${aov}
- Annual Transactions: {ec['annual_txns']:,.0f}
- Card Mix: {debit_pct_int}% Debit / {100 - debit_pct_int}% Credit/Rewards
- Blended Interchange: {ec['blended_ic_pct']:.2f}%{f" (+{ec['cnp_premium_pct']:.2f}% CNP premium)" if ec['cnp_premium_pct'] > 0 else ""}
- Channel: {"Card Not Present (e-commerce)" if is_cnp else "Card Present"}
- Chargeback Rate: {chargeback_rate_pct:.1f}% ({ec['annual_chargebacks']:,.0f} incidents, ${ec['chargeback_cost']:,.0f}/yr exposure)

COST ANALYSIS:
- Flat Rate (2.9% + $0.30): ${ec['flat_rate_cost']:,.0f}/yr ({ec['flat_rate_eff']:.3f}% effective)
- IC++ Pricing: ${ec['icpp_cost']:,.0f}/yr ({ec['icpp_eff']:.3f}% effective)
- ACH Rail (0.5% capped $5/txn): ${ec['ach_cost']:,.0f}/yr ({ec['ach_eff']:.3f}% effective) — {"VIABLE" if ec['ach_viable'] else "NOT RECOMMENDED for this AOV/channel"}
- Net Profit Leakage (Flat vs IC++): ${ec['leakage']:,.0f}/yr ({ec['leakage_pct']:.1f}% overpay)
- Max Savings (best model): ${ec['max_savings']:,.0f}/yr via {ec['best_model']}

ROUTING DIRECTIVE: {routing_dir}

Respond ONLY in this exact format:

EXECUTIVE SUMMARY
[One sentence on overall payment stack efficiency and the primary optimization lever]

PROFIT LEAKAGE ANALYSIS
[2-3 sentences: drivers of leakage, card mix and CNP impact, chargeback exposure relative to benchmarks, and regional regulatory context]

ORCHESTRATION RECOMMENDATION
[2-3 sentences: specific routing strategy — Flat Rate vs IC++ vs ACH — naming real infrastructure providers where relevant. Address whether ACH diversion is viable.]

IMPLEMENTATION PRIORITY
[Exactly one of: IMMEDIATE ACTION | MONITOR & OPTIMIZE | HOLD — one sentence justification]
"""
            response = client.models.generate_content(model="gemini-2.5-flash-lite", contents=prompt)

        progress.progress(100, text="Analysis complete.")
        time.sleep(0.4)
        progress.empty()

        st.markdown(
            f'<div class="verdict-box">{response.text.replace(chr(10), "<br>")}</div>',
            unsafe_allow_html=True,
        )
