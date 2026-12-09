"""Design system: LTA-style wayfinding.

One idea carries the look: the result is a *departure sign*. A dark, fixed-ink
board holds the one number that matters (when you arrive / when to leave) and
everything around it stays quiet. The timeline below reads like an MRT line
diagram: a heavy rail in each leg's own line colour, with hollow station nodes.

Neutrals use translucent greys so the page works in Streamlit light and dark
without per-theme branching; only the primary action swaps (ink on light,
signal yellow on dark) via prefers-color-scheme, matching .streamlit/config.toml.
"""

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Atkinson+Hyperlegible+Next:wght@400;500;600;700;800&display=swap');
:root{
  --ink:#14213A; --ink-2:#1E2F4F; --signal:#FFC72C;
  --accent:#14213A; --on-accent:#fff;
  --ok:#15803D; --warn:#B45309; --bad:#C62828;
  --surface:rgba(128,128,128,.07); --surface-2:rgba(128,128,128,.13);
  --line:rgba(128,128,128,.22); --line-2:rgba(128,128,128,.36);
  --r-lg:14px; --r-md:10px; --r-sm:7px;
}
@media (prefers-color-scheme:dark){
  :root{ --accent:#FFC72C; --on-accent:#14213A; --ok:#4ADE80; --warn:#FBBF24; --bad:#F87171; }
}
html, body, [class*="css"], .stMarkdown, button, input, textarea{
  font-family:'Atkinson Hyperlegible Next','Atkinson Hyperlegible',system-ui,-apple-system,'Segoe UI',sans-serif; }
.block-container{ padding-top:1rem; padding-bottom:4rem; max-width:640px; }
#MainMenu, footer, [data-testid="stToolbar"], [data-testid="stDecoration"]{ visibility:hidden; height:0; }
header[data-testid="stHeader"]{ background:transparent; }
.tnum{ font-variant-numeric:tabular-nums; }
.muted{ opacity:.68; }
.ic{ vertical-align:-.17em; flex-shrink:0; }
:focus-visible{ outline:3px solid var(--accent) !important; outline-offset:2px; }
@media (prefers-color-scheme:dark){ :focus-visible{ outline-color:var(--signal) !important; } }

/* Phones: keep columns side-by-side (Streamlit stacks them below 640px) */
@media (max-width:640px){
  div[data-testid="stHorizontalBlock"]{ flex-wrap:nowrap !important; gap:.4rem !important; }
  div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"],
  div[data-testid="stHorizontalBlock"] > div[data-testid="column"]{ min-width:0 !important; }
  .hero-big{ font-size:3.3rem !important; }
  .block-container{ padding-left:.85rem; padding-right:.85rem; }
}

/* Controls: 44px targets, one corner radius, no glow */
div[data-testid="stButton"] button, div[data-testid="stPopover"] button, div[data-testid="stLinkButton"] a{
  border-radius:var(--r-md) !important; min-height:2.75rem; border:1.5px solid var(--line-2);
  transition:transform .1s ease, background-color .15s ease; }
div[data-testid="stButton"] button:hover, div[data-testid="stPopover"] button:hover{ border-color:var(--accent); }
div[data-testid="stButton"] button:active{ transform:scale(.98); }
div[data-testid="stButton"] button p{ white-space:pre-wrap !important; line-height:1.3 !important; font-size:.85rem !important; font-weight:600 !important; }
button[kind="primary"]{ background:var(--accent) !important; border-color:var(--accent) !important; color:var(--on-accent) !important; }
button[kind="primary"] p, button[kind="primary"] span{ color:var(--on-accent) !important; }
button[kind="primary"]:hover{ filter:brightness(1.12); }
button[kind="primary"]:disabled{ opacity:.35; }
div[data-testid="stTextInput"] input, div[data-testid="stTimeInput"] input{
  border-radius:var(--r-md) !important; min-height:3rem; font-size:1rem; border:1.5px solid var(--line-2) !important; }
div[data-testid="stTextInput"] input:focus{ border-color:var(--accent) !important; }
div[data-testid="stVerticalBlockBorderWrapper"]{ border-radius:var(--r-lg) !important; }
div[data-testid="stExpander"] details{ border-radius:var(--r-md) !important; border-color:var(--line) !important; }

/* Header */
.nav-bar{ display:flex; justify-content:space-between; align-items:center; padding:2px 0 16px; }
.brand-wrap{ display:flex; align-items:center; gap:12px; }
.brand-icon{ width:40px; height:40px; border-radius:var(--r-md); background:var(--ink); color:var(--signal);
  display:flex; align-items:center; justify-content:center; border-bottom:4px solid var(--signal); }
.brand-title{ font-size:1.3rem; font-weight:800; letter-spacing:-.02em; line-height:1.1; }
.brand-sub{ font-size:.78rem; opacity:.66; font-weight:500; margin-top:1px; }
.live-pill{ white-space:nowrap; flex-shrink:0; display:inline-flex; align-items:center; gap:7px; padding:5px 12px; border-radius:999px;
  background:rgba(21,128,61,.12); color:var(--ok); font-size:.82rem; font-weight:700; }
.live-pill.demo{ background:rgba(180,83,9,.13); color:var(--warn); }
.pulse-dot{ width:7px; height:7px; border-radius:50%; background:currentColor; animation:pulse 2.4s infinite; }
@keyframes pulse{ 0%{opacity:1;} 50%{opacity:.35;} 100%{opacity:1;} }
@media (prefers-reduced-motion:reduce){ .pulse-dot{ animation:none; } *{ transition:none !important; } }

/* Search */
.field-lbl{ display:flex; align-items:center; gap:8px; font-size:.86rem; font-weight:700; opacity:.85; margin:6px 0 0; }
.dot{ width:10px; height:10px; border-radius:50%; display:inline-block; }
.now-chip{ display:flex; align-items:center; gap:8px; height:2.75rem; padding:0 14px; border-radius:var(--r-md);
  background:rgba(21,128,61,.10); border:1.5px solid rgba(21,128,61,.35); color:var(--ok); font-size:.92rem; font-weight:700; }
.summary-bar{ background:var(--surface); border:1.5px solid var(--line); border-radius:var(--r-md); padding:7px 13px;
  display:flex; flex-direction:column; justify-content:center; gap:1px; min-height:2.75rem; min-width:0; }
.summary-bar .route-txt{ font-size:.94rem; font-weight:700; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; display:flex; align-items:center; gap:7px; min-width:0; }
.summary-bar .when{ font-size:.8rem; opacity:.72; font-weight:600; }

/* Departure sign (hero). Fixed ink in both themes: the one dark object on the page. */
.hero{ background:var(--ink); color:#fff; border-radius:var(--r-lg); padding:18px 18px 16px; margin:12px 0 12px;
  border-bottom:5px solid var(--signal); }
.hero-top{ display:flex; justify-content:space-between; align-items:flex-start; gap:10px; }
.hero-kicker{ font-size:.9rem; font-weight:600; color:rgba(255,255,255,.74); display:flex; align-items:center; gap:7px; }
.hero-big{ font-variant-numeric:tabular-nums; font-size:3.9rem; font-weight:800; letter-spacing:-.035em; line-height:1; margin-top:4px; }
.hero-chip{ display:inline-flex; align-items:center; gap:6px; padding:6px 13px; border-radius:999px; font-size:.9rem; font-weight:800;
  background:var(--signal); color:var(--ink); white-space:nowrap; }
.hero-chip.ok{ background:#4ADE80; }
.hero-chip.bad{ background:#F87171; }
.hero-meta{ font-size:.95rem; font-weight:500; color:rgba(255,255,255,.88); margin:8px 0 14px; }
.hero-stats{ display:grid; grid-template-columns:repeat(3,1fr); gap:1px; margin-bottom:14px; background:rgba(255,255,255,.16);
  border-radius:var(--r-md); overflow:hidden; }
.stat{ background:var(--ink-2); padding:9px 8px 8px; text-align:left; padding-left:12px; }
.stat-lbl{ font-size:.76rem; color:rgba(255,255,255,.68); font-weight:600; }
.stat-val{ font-variant-numeric:tabular-nums; font-size:1.2rem; font-weight:700; margin:1px 0 0; }
.stat-sub{ font-size:.74rem; color:rgba(255,255,255,.68); font-weight:500; }
.prop-bar{ display:flex; height:10px; border-radius:999px; overflow:hidden; gap:2px; background:rgba(255,255,255,.12); }
.prop-bar > div{ min-width:4px; }
.prop-bar .seg-wait{ background:repeating-linear-gradient(135deg,rgba(255,255,255,.55) 0 3px,rgba(255,255,255,.12) 3px 6px); }
.prop-bar .seg-move{ background:rgba(255,255,255,.45); }
.split-labels{ display:flex; justify-content:space-between; font-size:.82rem; color:rgba(255,255,255,.8); flex-wrap:wrap; gap:6px; margin-top:8px; font-weight:600; }
.slack-pill{ display:flex; justify-content:space-between; align-items:center; gap:8px; padding:10px 13px; margin-bottom:10px;
  border-radius:var(--r-md); background:rgba(180,83,9,.10); border:1.5px solid rgba(180,83,9,.34); font-size:.88rem; font-weight:600; }
.banner{ display:flex; gap:9px; align-items:flex-start; padding:10px 13px; margin:6px 0; border-radius:var(--r-md); font-size:.88rem; font-weight:600;
  background:rgba(180,83,9,.10); border:1.5px solid rgba(180,83,9,.34); }

/* Timeline: a line diagram. Heavy rail per leg, ringed nodes. */
.tl-item{ display:flex; gap:12px; position:relative; }
.tl-rail{ display:flex; flex-direction:column; align-items:center; width:20px; flex-shrink:0; }
.tl-dot{ width:16px; height:16px; border-radius:50%; margin-top:14px; z-index:2; flex-shrink:0; }
.tl-dot-sm{ width:7px; height:7px; border-radius:50%; margin-top:12px; opacity:.9; z-index:2; flex-shrink:0; }
.tl-line{ width:6px; border-radius:3px; flex-grow:1; background:var(--line-2); margin-top:-2px; margin-bottom:-14px; }
.tl-content{ flex-grow:1; padding-bottom:9px; min-width:0; }
.leg-box{ background:var(--surface); border:1.5px solid var(--line); border-radius:var(--r-md); padding:12px 14px; }
.leg-header{ display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:7px; }
.leg-head-l{ display:flex; align-items:center; gap:8px; min-width:0; flex-wrap:wrap; }
.mode-badge{ display:inline-flex; align-items:center; gap:5px; padding:3px 9px; border-radius:var(--r-sm); font-size:.84rem; font-weight:800; white-space:nowrap; }
.line-badge{ display:inline-flex; align-items:center; justify-content:center; min-width:2.2rem; padding:3px 8px; border-radius:var(--r-sm); color:#fff;
  font-size:.84rem; font-weight:800; letter-spacing:.02em; white-space:nowrap; }
.line-name{ font-size:.82rem; font-weight:600; opacity:.75; }
.leg-clock{ font-size:.88rem; font-weight:600; opacity:.85; white-space:nowrap; }
.leg-dur-pill{ font-size:.86rem; font-weight:800; padding:3px 10px; border-radius:999px; background:var(--surface-2); white-space:nowrap; }
.leg-name{ font-size:1.02rem; font-weight:700; line-height:1.35; overflow-wrap:anywhere; }
.leg-meta{ font-size:.84rem; opacity:.74; margin-top:3px; }
.leg-meta a{ color:inherit; text-decoration:underline; text-underline-offset:2px; }
details.stops{ margin-top:8px; font-size:.84rem; }
details.stops summary{ cursor:pointer; opacity:.85; font-weight:700; padding:4px 0; }
details.stops ol{ margin:6px 0 0; padding-left:0; list-style:none; border-left:3px solid var(--line-2); margin-left:4px; }
details.stops li{ display:flex; gap:10px; padding:3px 0 3px 10px; opacity:.9; }
details.stops li .tnum{ opacity:.75; min-width:3.1em; }
.live-bus-strip{ margin-top:9px; padding:8px 11px; border-radius:var(--r-sm); background:rgba(180,83,9,.11);
  border:1px solid rgba(180,83,9,.3); font-size:.85rem; font-weight:600; display:flex; justify-content:space-between; align-items:center; gap:6px; flex-wrap:wrap; }
.connector-pill{ display:flex; justify-content:space-between; align-items:center; gap:8px; padding:5px 2px; font-size:.86rem; font-weight:500; opacity:.88; }
.connector-pill > span:first-child{ display:flex; align-items:center; gap:7px; }
.arrive-pill{ display:flex; justify-content:space-between; align-items:center; padding:12px 14px; border-radius:var(--r-md);
  background:var(--ink); color:#fff; font-size:.95rem; font-weight:800; border-bottom:4px solid var(--signal); }
.arrive-pill > span:first-child{ display:flex; align-items:center; gap:8px; }

.sec-lbl{ font-size:.86rem; font-weight:700; opacity:.7; margin:14px 0 4px; }

/* Bus picker */
.bus-card{ border:1.5px solid var(--line-2); border-radius:var(--r-md); padding:9px 6px; text-align:center; margin-bottom:6px; background:var(--surface); }
.bus-card-likely{ border-color:var(--warn); background:rgba(180,83,9,.10); }
.bus-card-picked{ border:2px solid var(--accent); background:var(--surface-2); }
.bus-role{ font-size:.78rem; font-weight:700; opacity:.85; }
.bus-eta{ font-variant-numeric:tabular-nums; font-size:1.35rem; font-weight:800; margin:2px 0 1px; }
.bus-wait{ font-size:.84rem; font-weight:700; }
.bus-info{ font-size:.76rem; opacity:.75; margin-top:3px; }
.foot-note{ font-size:.78rem; opacity:.64; text-align:center; margin-top:14px; line-height:1.6; }
.empty-card{ text-align:center; padding:22px 12px 6px; opacity:.88; }
.empty-card .ttl{ font-weight:800; font-size:1.1rem; margin-bottom:2px; }
.empty-card .sub{ font-size:.9rem; opacity:.78; }
</style>
"""
