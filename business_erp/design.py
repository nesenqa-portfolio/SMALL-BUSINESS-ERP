"""Visual system for Small Business ERP. The business's saved colors and font remain authoritative."""
import streamlit as st
from business_erp import operations as op

def blend(a,b,weight):
    rgb=[round(int(a[i:i+2],16)*(1-weight)+int(b[i:i+2],16)*weight) for i in (1,3,5)]
    return "#"+"".join(f"{v:02x}" for v in rgb)

def apply(brand,contrast):
    bg=brand["background"]; accent=brand["accent"]; fg=contrast(bg)
    dark=fg=="#F9FAFB"
    surface=blend(bg,"#000000" if not dark else "#FFFFFF",.025 if not dark else .065)
    line=blend(bg,fg,.13)
    tint=blend(bg,accent,.11)
    muted=blend(bg,fg,.70)
    sidebar="#F3F5EF"
    highlight=blend(sidebar,accent,.13)
    on_accent=contrast(accent)
    font=op.FONTS[brand["font"]]
    st.markdown(f"""<style>
    :root {{ --business_erp-surface:{surface}; --business_erp-border:{line}; --business_erp-accent:{accent}; --business_erp-fg:{fg}; --business_erp-muted:{muted}; }}
    .stApp {{background:{bg};color:{fg};font-family:{font};}}
    [data-testid="stMainBlockContainer"] {{max-width:1360px;padding:2.1rem 3rem 3rem;}}
    [data-testid="stMain"] [data-testid="stMarkdownContainer"] p, [data-testid="stMain"] [data-testid="stWidgetLabel"] p {{color:{fg};}}
    [data-testid="stMain"] h1,[data-testid="stMain"] h2,[data-testid="stMain"] h3 {{font-family:{font};color:{fg};letter-spacing:-.035em;}}
    [data-testid="stMain"] h1 {{font-size:clamp(1.8rem,3vw,2.6rem);font-weight:750;line-height:1.12;padding-bottom:.2rem;}}
    [data-testid="stMain"] h2 {{font-size:1.36rem;font-weight:700;}}
    [data-testid="stMain"] h3 {{font-size:1.08rem;font-weight:700;}}
    [data-testid="stCaptionContainer"] p {{color:{muted} !important;font-size:.86rem;line-height:1.55;}}
    [data-testid="stSidebar"] {{background:{sidebar};border-right:1px solid #DDE4DB;}}
    [data-testid="stSidebar"] h1,[data-testid="stSidebar"] h2,[data-testid="stSidebar"] p {{color:#263A2F !important;}}
    [data-testid="stSidebar"] [data-testid="stSidebarContent"] {{padding:1.05rem .8rem;}}
    [data-testid="stSidebar"] [role="radiogroup"] {{gap:3px;}}
    [data-testid="stSidebar"] [role="radiogroup"] label {{border-radius:10px;padding:7px 10px;min-height:34px;font-size:.91rem;}}
    [data-testid="stSidebar"] [role="radiogroup"] label:hover {{background:#e6ece2;}}
    [data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {{background:{highlight};font-weight:700;}}
    [data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) p {{font-weight:700;}}
    [data-testid="stSidebar"] [data-testid="stCaptionContainer"] p {{color:#52665B !important;}}
    [data-testid="stVerticalBlockBorderWrapper"] {{border-radius:18px;background:{surface};border-color:{line};}}
    [data-testid="stForm"] {{border:1px solid {line};border-radius:18px;padding:22px;background:{surface};}}
    [data-testid="stExpander"] details {{border-radius:12px;border-color:{line};}}
    [data-testid="stMetric"] {{padding:18px 20px;border:1px solid {line};border-radius:16px;background:{surface};}}
    [data-testid="stMetricLabel"] p {{font-size:.83rem;font-weight:600;color:{muted} !important;}}
    [data-testid="stMetricValue"] {{font-weight:750;letter-spacing:-.045em;color:{fg};font-size:1.9rem;}}
    .stButton button,.stDownloadButton button,.stFormSubmitButton button {{border-radius:10px;min-height:44px;font-weight:600;transition:background .15s,box-shadow .15s;}}
    [data-testid="stMain"] .stButton button[kind="secondary"], [data-testid="stMain"] .stDownloadButton button[kind="secondary"] {{border-color:{line};color:{fg};background:{surface};}}
    .stButton button[kind="primary"],.stFormSubmitButton button[kind="primary"] {{background:{accent};border-color:{accent};color:{on_accent};box-shadow:0 2px 5px {blend(bg,accent,.3)};}}
    .stButton button[kind="primary"]:disabled,.stFormSubmitButton button[kind="primary"]:disabled {{opacity:.55;box-shadow:none;}}
    [data-testid="stTextInput"] input {{font-size:16px;}}
    [data-testid="stSelectbox"] [data-baseweb="select"] {{min-height:42px;}}
    [data-testid="stTextInput"] [data-baseweb="input"],[data-testid="stSelectbox"] [data-baseweb="select"]>div,[data-testid="stDateInput"] [data-baseweb="input"] {{border-radius:10px;}}
    [data-testid="stTabs"] [role="tablist"] {{gap:.65rem;border-bottom:1px solid {line};}}
    [data-testid="stTabs"] button[role="tab"] {{padding:.7rem .7rem;font-weight:650;}}
    [data-testid="stTabs"] button[aria-selected="true"] {{color:{accent};}}
    [data-testid="stImage"] img {{border-radius:12px;}}
    [data-testid="stDataFrame"] {{border-radius:12px;overflow:hidden;}}
    .business_erp-tile-icon {{display:inline-flex;align-items:center;justify-content:center;width:39px;height:39px;background:{tint};border-radius:12px;font-size:22px;margin-bottom:7px;}}
    .business_erp-banner {{background:{tint};border:1px solid {line};border-radius:20px;padding:22px 25px;margin:.2rem 0 1rem;}}
    .business_erp-banner strong {{font-size:1.48rem;color:{fg};letter-spacing:-.04em;}}
    .business_erp-banner div {{font-size:.94rem;color:{muted};padding-top:5px;}}
    .day-card {{border-radius:24px;overflow:hidden;background:radial-gradient(circle at 102% -20%,#f4bd94 0 11%,transparent 11.2%),radial-gradient(circle at 88% 165%,#4e9171 0 22%,transparent 22.2%),linear-gradient(115deg,#123f35,#21684e);padding:23px 29px;display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap;}}
    .day-card span {{font-size:.75rem;letter-spacing:2px;font-weight:650;color:#d0ead7;}}
    .day-card b {{color:#113829;background:#edffed;border-radius:28px;font-size:.86rem;padding:10px 18px;}}
    .day-card .greeting {{color:#fff;font-size:2rem;font-weight:700;letter-spacing:-1px;padding:8px 0 2px;}}
    [data-testid="stSidebar"] [role="radiogroup"] label>div:first-child:not(:last-child) {{display:none;}}
    [data-testid="stSidebar"] [role="radiogroup"] label {{margin:0;padding:5px 10px;border-left:3px solid transparent;}}
    [data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {{border-color:{accent};}}
    [data-testid="stSidebar"] [role="radiogroup"] label:nth-child(6),[data-testid="stSidebar"] [role="radiogroup"] label:nth-child(13) {{margin-top:11px;box-shadow:0 -7px 0 -6px #cbd5ce;}}
    [data-testid="stSidebar"] h1 {{font-size:1.35rem;letter-spacing:-.6px;}}
    [data-testid="stSidebarUserContent"] {{padding-top:0;}}
    [data-testid="stMain"] [data-testid="stVerticalBlock"][style*="border:"] {{border-radius:18px;}}
    @media(max-width:800px) {{
      [data-testid="stMainBlockContainer"] {{padding:1.3rem 1.2rem 2.4rem;}}
      [data-testid="stMetric"] {{padding:12px;}}
      [data-testid="stForm"] {{padding:14px;}}
    }}
    </style>""",unsafe_allow_html=True)

def compact_login():
    st.markdown("""<style>[data-testid="stMainBlockContainer"]{max-width:610px;padding-top:8vh;} [data-testid="stForm"]{margin-top:12px;} @media(max-width:800px){[data-testid="stMainBlockContainer"]{padding-top:2rem;}}</style>""",unsafe_allow_html=True)

def welcome_width():
    st.markdown("""<style>[data-testid="stMainBlockContainer"]{max-width:900px;}</style>""",unsafe_allow_html=True)
