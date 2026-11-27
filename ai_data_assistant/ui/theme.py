"""The look of the app: one stylesheet (colours, cards, sidebar, hero) injected once per page load."""
import streamlit as st

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
:root {
  --ink:#0F172A; --muted:#64748B; --line:#E5E7EF; --brand:#4F46E5; --brand2:#7C3AED;
  --bg:#F6F7FB; --card:#FFFFFF; --ok:#047857; --ok-bg:#D1FAE5; --warn:#B45309; --warn-bg:#FEF3C7;
  --bad:#B91C1C; --bad-bg:#FEE2E2; --nav:#0B1220;
}
html, body, .stApp, [class*="css"] { font-family:'Inter',-apple-system,'Segoe UI',sans-serif; }
.stApp { background:var(--bg); }
#MainMenu, footer, [data-testid="stDecoration"] { display:none !important; }
[data-testid="stHeader"] { background:transparent; }
.block-container { max-width:1240px; padding:1.4rem 2.2rem 4rem; }
h1, h2, h3 { letter-spacing:-.01em; color:var(--ink); }

/* ---------- sidebar ---------- */
[data-testid="stSidebar"] { background:var(--nav); border-right:1px solid #1E293B; }
[data-testid="stSidebar"] * { color:#CBD5E1; }
[data-testid="stSidebar"] .stButton > button {
  background:transparent; border:0; box-shadow:none; justify-content:flex-start; text-align:left;
  font-weight:500; padding:.55rem .8rem; border-radius:10px; color:#CBD5E1; }
[data-testid="stSidebar"] .stButton > button:hover { background:#1E293B; color:#fff; }
[data-testid="stSidebar"] .stButton > button[kind="primary"],
[data-testid="stSidebar"] [data-testid="stBaseButton-primary"] {
  background:linear-gradient(90deg,#4F46E5,#7C3AED); color:#fff; }
[data-testid="stSidebar"] .stButton > button:disabled { opacity:.35; }
.brand { display:flex; align-items:center; gap:.65rem; padding:.4rem .4rem 1rem; }
.brand-mark { width:36px; height:36px; border-radius:10px; display:flex; align-items:center; justify-content:center;
  background:linear-gradient(135deg,#4F46E5,#7C3AED 60%,#DB2777); }
.brand-name { font-weight:800; font-size:1.12rem; color:#fff !important; line-height:1.1; }
.brand-sub { font-size:.72rem; color:#94A3B8 !important; }
.nav-label { font-size:.68rem; font-weight:700; letter-spacing:.12em; color:#64748B !important; margin:1.1rem .5rem .4rem; }
.status-row { display:flex; justify-content:space-between; align-items:center; padding:.35rem .6rem; font-size:.82rem; }
.dot { display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:.45rem; }
.dot.on { background:#34D399; } .dot.off { background:#475569; } .dot.demo { background:#FBBF24; }
.side-foot { font-size:.7rem; color:#64748B !important; padding:1.4rem .6rem 0; }

/* ---------- page header ---------- */
.page-head { margin:.2rem 0 1.1rem; }
.crumb { font-size:.78rem; color:var(--muted); font-weight:500; }
.page-head h1 { font-size:1.9rem; font-weight:800; margin:.15rem 0 .1rem; padding:0; }
.page-head p { color:var(--muted); margin:0; font-size:.98rem; }

/* ---------- cards and tiles ---------- */
[data-testid="stVerticalBlockBorderWrapper"] { background:var(--card); border-radius:14px;
  border:1px solid var(--line) !important; box-shadow:0 1px 2px rgba(15,23,42,.04); }
.stat-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:.8rem; margin:.2rem 0 1rem; }
.stat { background:var(--card); border:1px solid var(--line); border-radius:14px; padding:.85rem 1.05rem; }
.stat-label { font-size:.74rem; font-weight:600; color:var(--muted); text-transform:uppercase; letter-spacing:.06em; }
.stat-value { font-size:1.6rem; font-weight:800; color:var(--ink); line-height:1.25; }
.stat-hint { font-size:.76rem; color:var(--muted); }
.eyebrow { font-size:.7rem; font-weight:700; letter-spacing:.1em; color:var(--brand); text-transform:uppercase; margin:.2rem 0 .25rem; }
.chip { display:inline-block; padding:.12rem .65rem; border-radius:999px; font-size:.76rem; font-weight:600; }
.chip.ok { background:var(--ok-bg); color:var(--ok); } .chip.warn { background:var(--warn-bg); color:var(--warn); }
.chip.bad { background:var(--bad-bg); color:var(--bad); } .chip.info { background:#E0E7FF; color:#3730A3; }
.insight { border-left:4px solid var(--brand2); padding:.55rem .85rem; margin:.4rem 0; border-radius:8px; background:#F5F3FF; }
.empty { text-align:center; padding:2rem 1rem; color:var(--muted); }
.empty b { display:block; color:var(--ink); font-size:1.05rem; margin-bottom:.2rem; }

/* ---------- home page ---------- */
.hero { padding:2.6rem 2.4rem; border-radius:20px; margin-bottom:1rem; color:#fff;
  background:radial-gradient(1200px 400px at 90% -20%, rgba(219,39,119,.55), transparent 60%),
             linear-gradient(120deg,#0B1220 0%,#1E1B4B 45%,#4F46E5 100%); }
.hero-eyebrow { font-size:.78rem; font-weight:700; letter-spacing:.14em; text-transform:uppercase; color:#C7D2FE; }
.hero h1 { color:#fff; font-size:2.6rem; font-weight:800; line-height:1.1; margin:.5rem 0 .8rem; max-width:760px; padding:0; }
.hero p { color:#CBD5E1; font-size:1.08rem; max-width:690px; margin:0; }
.grid3 { display:grid; grid-template-columns:repeat(auto-fit,minmax(260px,1fr)); gap:1rem; margin:1rem 0; }
.feature { background:var(--card); border:1px solid var(--line); border-radius:16px; padding:1.3rem 1.4rem; }
.feature .ico { width:42px; height:42px; border-radius:12px; display:flex; align-items:center; justify-content:center;
  background:#EEF2FF; color:var(--brand); font-size:1.3rem; margin-bottom:.7rem; }
.feature h3 { font-size:1.05rem; margin:0 0 .3rem; padding:0; }
.feature p { color:var(--muted); font-size:.92rem; margin:0; }
.steps { display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:.8rem; margin:.6rem 0 1rem; }
.step { background:var(--card); border:1px solid var(--line); border-radius:14px; padding:.9rem 1rem; }
.step .n { width:26px; height:26px; border-radius:50%; background:var(--brand); color:#fff; font-weight:700;
  font-size:.8rem; display:flex; align-items:center; justify-content:center; margin-bottom:.45rem; }
.step b { display:block; font-size:.92rem; } .step span { font-size:.8rem; color:var(--muted); }
.section-title { font-size:1.15rem; font-weight:700; margin:1.6rem 0 .2rem; color:var(--ink); }
.app-foot { text-align:center; color:var(--muted); font-size:.78rem; margin-top:2.5rem; padding-top:1rem; border-top:1px solid var(--line); }

/* ---------- chat workspace ---------- */
.welcome { text-align:center; padding:2.2rem 1rem 1rem; }
.welcome h1 { font-size:2.2rem; font-weight:800; margin:0; padding:0; }
.welcome p { color:var(--muted); margin:.4rem 0 0; }
.databadge { display:inline-block; background:#EEF2FF; color:#3730A3; border-radius:999px; padding:.25rem .8rem;
  font-size:.85rem; font-weight:600; }
[data-testid="stSidebar"] [data-testid="stBaseButton-tertiary"] { background:#1E293B; color:#fff; }

/* ---------- controls ---------- */
.stButton > button { border-radius:10px; font-weight:600; }
[data-testid="stTabs"] [role="tab"] { font-weight:600; }
[data-testid="stChatMessage"] { background:transparent; }
</style>
"""


def inject():
    """Apply the stylesheet. Call once at the top of every run."""
    st.markdown(CSS, unsafe_allow_html=True)
