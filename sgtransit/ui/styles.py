"""Design system. Neutrals use translucent greys so everything works in both
Streamlit light and dark themes without per-theme branching."""

CSS = """
<style>
:root{
  --accent:#2563EB; --accent-2:#1D4ED8; --ok:#16A34A; --warn:#D97706; --bad:#DC2626;
  /* text-safe status colours (>= 4.5:1 on their own tinted fills; see tests/test_contrast.py) */
  --ok-t:#14692F; --warn-t:#8A4B04; --bad-t:#B91C1C;
  --surface:rgba(128,128,128,.07); --surface-2:rgba(128,128,128,.12);
  --line:rgba(128,128,128,.20); --line-2:rgba(128,128,128,.32);
  --r-xl:20px; --r-lg:16px; --r-md:12px; --r-sm:9px;
  --shadow:0 1px 2px rgba(0,0,0,.05),0 6px 20px rgba(0,0,0,.06);
}
@media (prefers-color-scheme:dark){ :root{ --ok-t:#4ADE80; --warn-t:#FBBF24; --bad-t:#F87171; } }
html, body, [class*="css"], .stMarkdown, button, input, textarea { font-family:system-ui,-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,'Helvetica Neue',Arial,sans-serif; }
.block-container { padding-top:.9rem; padding-bottom:calc(4rem + env(safe-area-inset-bottom,0px)); max-width:680px; }
#MainMenu, footer, [data-testid="stToolbar"], [data-testid="stDecoration"] { visibility:hidden; height:0; }
header[data-testid="stHeader"] { background:transparent; }
.tnum { font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-variant-numeric:tabular-nums; }
.muted { opacity:.76; }
.ic { vertical-align:-.17em; flex-shrink:0; }
:focus-visible { outline:2px solid var(--accent) !important; outline-offset:2px; }

/* Keep columns side-by-side on phones (Streamlit stacks them below 640px) */
@media (max-width:640px){
  div[data-testid="stHorizontalBlock"]{ flex-wrap:nowrap !important; gap:.4rem !important; }
  div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"],
  div[data-testid="stHorizontalBlock"] > div[data-testid="column"]{ min-width:0 !important; }
  .hero-big{ font-size:2.5rem !important; }
  .block-container{ padding-left:.9rem; padding-right:.9rem; }
}

@media (max-width:380px){  /* very narrow phones: stack origin / destination, tighten labels */
  .stat-lbl{ letter-spacing:0; }
}

/* Buttons & inputs: 44px touch targets, softer corners */
div[data-testid="stButton"] button, div[data-testid="stPopover"] button, div[data-testid="stLinkButton"] a{
  border-radius:12px !important; min-height:2.75rem; transition:transform .12s ease, box-shadow .15s ease, filter .15s ease; }
div[data-testid="stButton"] button p{ white-space:pre-wrap !important; line-height:1.3 !important; font-size:.8rem !important; font-weight:600 !important; }
button[kind="primary"]{
  background:linear-gradient(135deg,var(--accent-2) 0%,var(--accent) 100%) !important;
  border:1px solid rgba(96,165,250,.45) !important; color:#fff !important;
  box-shadow:0 4px 14px rgba(37,99,235,.28) !important; }
@media (hover:hover){ button[kind="primary"]:hover{ filter:brightness(1.07); } }
div[data-testid="stTextInput"] input{ border-radius:12px !important; min-height:2.75rem; }
div[data-testid="stVerticalBlockBorderWrapper"]{ border-radius:var(--r-xl) !important; box-shadow:var(--shadow); }

/* Touch targets (44px) for Streamlit controls that default to 32-38px */
div[data-testid="stPills"] button, div[data-testid="stSegmentedControl"] button{ min-height:2.75rem !important; }
div[data-testid="stExpander"] summary{ min-height:2.75rem; }
div[data-testid="stLinkButton"] a p{ white-space:normal !important; text-align:center; }
label[data-baseweb="checkbox"]{ min-height:2.75rem; align-items:center; }
details.stops summary{ padding:12px 0 !important; }
.leg-meta a{ display:inline-block; padding:13px 2px; margin:-13px 0; }

/* Screen-reader-only text (status lines, hidden labels) */
.sr-only{ position:absolute !important; width:1px; height:1px; margin:-1px; padding:0; overflow:hidden; clip:rect(0,0,0,0); white-space:nowrap; border:0; }

/* Windows high-contrast / forced colours: colour fills vanish, so draw the shapes */
@media (forced-colors:active){
  .line-badge,.mode-badge,.hero-chip,.leg-box,.stat,.arrive-pill,.live-pill,.bus-card{ border:1px solid CanvasText; forced-color-adjust:none; }
  .line-badge{ border-color:currentColor; }
  .prop-bar{ border:1px solid CanvasText; }
  .prop-bar > div{ forced-color-adjust:none; }
  .tl-dot,.tl-dot-sm{ background:CanvasText !important; box-shadow:none !important; }
}

/* Header */
.nav-bar{ display:flex; justify-content:space-between; align-items:center; padding:2px 2px 14px; }
.brand-wrap{ display:flex; align-items:center; gap:11px; }
.brand-icon{ width:38px; height:38px; border-radius:12px; background:linear-gradient(135deg,#1D4ED8 0%,#38BDF8 100%);
  display:flex; align-items:center; justify-content:center; color:#fff; box-shadow:0 6px 16px rgba(29,78,216,.32); }
.brand-title{ font-size:1.25rem; font-weight:800; letter-spacing:-.03em; line-height:1.1; }
.brand-sub{ font-size:.7rem; opacity:.76; font-weight:500; }
.live-pill{ white-space:nowrap; flex-shrink:0; display:inline-flex; align-items:center; gap:7px; padding:5px 11px; border-radius:999px;
  background:rgba(22,163,74,.12); border:1px solid rgba(22,163,74,.32); color:var(--ok-t); font-size:.72rem; font-weight:700; }
.live-pill.demo{ background:rgba(217,119,6,.12); border-color:rgba(217,119,6,.35); color:var(--warn-t); }
.pulse-dot{ width:7px; height:7px; border-radius:50%; background:currentColor; animation:pulse 2s infinite; }
@keyframes pulse{ 0%{box-shadow:0 0 0 0 rgba(22,163,74,.55);} 70%{box-shadow:0 0 0 7px rgba(22,163,74,0);} 100%{box-shadow:0 0 0 0 rgba(22,163,74,0);} }
@media (prefers-reduced-motion:reduce){ .pulse-dot{ animation:none; } *{ transition-property:color,background-color,border-color,opacity,filter !important; }
  button:active, summary:active, a:active{ transform:none !important; } }

.field-lbl{ display:flex; align-items:center; gap:8px; font-size:.68rem; font-weight:800; letter-spacing:.08em; text-transform:uppercase; opacity:.76; margin:4px 0 0; }
.dot{ width:9px; height:9px; border-radius:50%; display:inline-block; }
.now-chip{ display:flex; align-items:center; white-space:nowrap; height:2.75rem; padding:0 10px; border-radius:12px;
  background:var(--surface); border:1px solid var(--line); font-size:.78rem; font-weight:700; }
.summary-bar{ background:var(--surface); border:1px solid var(--line); border-radius:var(--r-md); padding:7px 12px;
  display:flex; flex-direction:column; justify-content:center; gap:1px; min-height:2.75rem; min-width:0; }
.summary-bar .route-txt{ font-size:.86rem; font-weight:700; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; display:flex; align-items:center; gap:7px; min-width:0; }
.summary-bar .nm{ min-width:0; overflow:hidden; text-overflow:ellipsis; }
.summary-bar .when{ font-size:.72rem; opacity:.76; font-weight:600; }

/* Hero */
.hero{ background:linear-gradient(160deg,rgba(37,99,235,.20) 0%,rgba(37,99,235,.05) 70%); border:1.5px solid rgba(59,130,246,.5);
  border-radius:var(--r-xl); padding:16px 16px 14px; margin:10px 0 10px; box-shadow:0 10px 30px rgba(37,99,235,.14); }
.hero-top{ display:flex; justify-content:space-between; align-items:flex-start; gap:10px; }
.hero-kicker{ font-size:.8rem; letter-spacing:.01em; font-weight:700; opacity:.76; display:flex; align-items:center; gap:6px; }
.hero-big{ font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; font-variant-numeric:tabular-nums; font-size:3.3rem; font-weight:700; letter-spacing:-.06em; line-height:1; margin-top:4px; }
.hero-chip{ display:inline-flex; align-items:center; gap:6px; padding:6px 12px; border-radius:999px; font-size:.82rem; font-weight:800;
  background:var(--accent); color:#fff; white-space:nowrap; box-shadow:0 4px 12px rgba(37,99,235,.35); }
.hero-chip.ok{ background:#15803D; box-shadow:0 4px 12px rgba(22,163,74,.3); }
.hero-chip.bad{ background:var(--bad); box-shadow:0 4px 12px rgba(220,38,38,.3); }
.hero-meta{ font-size:.86rem; font-weight:600; opacity:.88; margin:6px 0 12px; }
.hero-stats{ display:grid; grid-template-columns:repeat(3,1fr); gap:4px; margin:4px 0 14px; }
.stat{ background:none; border:0; border-left:1px solid var(--line-2); border-radius:0; padding:1px 0 1px 11px; text-align:left; min-width:0; }
.stat:first-child{ border-left:0; padding-left:0; }
.stat-lbl{ font-size:.72rem; opacity:.76; font-weight:600; }
.stat-val{ font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; font-variant-numeric:tabular-nums; font-size:1.12rem; font-weight:700; margin:1px 0 0; white-space:nowrap; }
.stat-sub{ font-size:.7rem; opacity:.76; font-weight:600; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.prop-bar{ display:flex; height:26px; border-radius:9px; overflow:hidden; gap:2px; background:transparent; }
.prop-bar.sm{ height:12px; border-radius:6px; }
.prop-bar .seg{ min-width:0; display:flex; align-items:center; justify-content:center; gap:3px; color:#fff; font-size:.7rem; font-weight:800;
  letter-spacing:.01em; overflow:hidden; white-space:nowrap; border-radius:3px; }
.prop-bar .seg:first-child{ border-radius:9px 3px 3px 9px; } .prop-bar .seg:last-child{ border-radius:3px 9px 9px 3px; }
.prop-bar.sm .seg:first-child{ border-radius:6px 2px 2px 6px; } .prop-bar.sm .seg:last-child{ border-radius:2px 6px 6px 2px; }
.prop-bar .seg-wait{ background:repeating-linear-gradient(135deg,rgba(148,163,184,.75) 0 3px,rgba(148,163,184,.22) 3px 6px); color:inherit; font-size:.64rem; }
.prop-bar .seg-move{ background:rgba(100,116,139,.6); }
.split-labels{ display:flex; justify-content:space-between; font-size:.74rem; opacity:.85; flex-wrap:wrap; gap:6px; margin-top:8px; font-weight:600; }
.sw{ display:inline-block; width:10px; height:10px; border-radius:3px; margin-right:6px; vertical-align:-1px; }
.sw-move{ background:#64748B; } .sw-wait{ background:repeating-linear-gradient(135deg,#94A3B8 0 2px,rgba(148,163,184,.25) 2px 4px); }
.slack-pill{ display:flex; justify-content:space-between; align-items:center; gap:8px; padding:9px 12px; margin-bottom:10px;
  border-radius:var(--r-md); background:rgba(217,119,6,.10); border:1px solid rgba(217,119,6,.32); font-size:.8rem; font-weight:600; }
.banner{ display:flex; gap:9px; align-items:flex-start; padding:9px 12px; margin:6px 0; border-radius:var(--r-md); font-size:.8rem; font-weight:600;
  background:rgba(217,119,6,.10); border:1px solid rgba(217,119,6,.32); }

/* Timeline */
.tl-item{ display:flex; gap:12px; position:relative; }
.tl-rail{ display:flex; flex-direction:column; align-items:center; width:18px; flex-shrink:0; }
.tl-dot{ width:12px; height:12px; border-radius:50%; margin-top:19px; z-index:2; flex-shrink:0; }
.tl-dot-sm{ width:7px; height:7px; border-radius:50%; margin-top:12px; opacity:.8; z-index:2; flex-shrink:0; }
.tl-line{ width:3px; border-radius:3px; flex-grow:1; background:var(--line-2); margin-top:3px; margin-bottom:-24px; }
.tl-content{ flex-grow:1; padding-bottom:9px; min-width:0; }
/* The bus picker is a Streamlit widget, not part of .tl-item: indent it to the card column (18px rail + 12px gap)
   and carry the rail past it. */
div[class*="st-key-buspick_"]{ position:relative; margin-left:30px; width:calc(100% - 30px) !important; margin-bottom:9px; }
div[class*="st-key-buspick_"]::before{ content:''; position:absolute; left:-22.5px; top:0; bottom:-48px; width:3px; background:var(--line-2); }
.leg-box{ background:var(--surface); border:1px solid var(--line); border-radius:14px; padding:11px 13px; }
.leg-header{ display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:6px; }
.leg-head-l{ display:flex; align-items:center; gap:8px; min-width:0; flex-wrap:wrap; }
.mode-badge{ display:inline-flex; align-items:center; gap:5px; padding:3px 9px; border-radius:8px; font-size:.75rem; font-weight:800; white-space:nowrap;
  background:color-mix(in srgb,var(--c) 12%,transparent); color:color-mix(in srgb,var(--c) 62%,#000); }
@media (prefers-color-scheme:dark){ .mode-badge{ color:color-mix(in srgb,var(--c) 55%,#fff); } }
.line-badge{ display:inline-flex; align-items:center; justify-content:center; min-width:2.1rem; padding:3px 7px; border-radius:7px; color:#fff;
  font-size:.75rem; font-weight:800; letter-spacing:.02em; white-space:nowrap; }
.line-name{ font-size:.72rem; font-weight:700; opacity:.76; }
.leg-clock{ font-size:.78rem; font-weight:700; opacity:.85; white-space:nowrap; }
.leg-dur-pill{ font-size:.78rem; font-weight:800; padding:3px 9px; border-radius:999px; background:var(--surface-2); white-space:nowrap; }
.leg-name{ font-size:.93rem; font-weight:700; line-height:1.35; overflow-wrap:anywhere; }
.leg-meta{ font-size:.77rem; opacity:.76; margin-top:3px; }
.leg-meta a{ color:inherit; text-decoration:underline; text-underline-offset:2px; }
details.stops{ margin-top:7px; font-size:.77rem; }
details.stops summary{ cursor:pointer; opacity:.78; font-weight:700; padding:2px 0; }
details.stops ol{ margin:6px 0 0; padding-left:0; list-style:none; border-left:2px solid var(--line-2); margin-left:4px; }
details.stops li{ display:flex; gap:10px; padding:3px 0 3px 10px; }
details.stops li .tnum{ opacity:.76; min-width:3.1em; }
.live-bus-strip{ margin-top:8px; padding:7px 10px; border-radius:var(--r-sm); background:rgba(217,119,6,.11);
  border:1px solid rgba(217,119,6,.3); font-size:.78rem; font-weight:600; display:flex; justify-content:space-between; align-items:center; gap:6px; flex-wrap:wrap; }
.connector-pill{ display:flex; justify-content:space-between; align-items:center; gap:8px; padding:6px 12px; border-radius:10px;
  background:rgba(128,128,128,.04); border:1px dashed var(--line-2); font-size:.78rem; font-weight:500; }
.connector-pill > span:first-child{ display:flex; align-items:center; gap:7px; }
.arrive-pill{ display:flex; justify-content:space-between; align-items:center; padding:11px 14px; border-radius:var(--r-md);
  background:rgba(22,163,74,.11); border:1px solid rgba(22,163,74,.32); font-size:.86rem; font-weight:800; }
.arrive-pill > span:first-child{ display:flex; align-items:center; gap:8px; }

.sec-lbl{ font-size:.68rem; font-weight:800; letter-spacing:.08em; text-transform:uppercase; opacity:.76; margin:14px 0 2px; }

/* Bus picker */
.bus-card{ border:1px solid var(--line-2); border-radius:13px; padding:9px 6px; text-align:center; margin-bottom:6px; background:rgba(128,128,128,.04); }
.bus-card-likely{ border:1.5px solid var(--warn); background:linear-gradient(180deg,rgba(217,119,6,.16) 0%,rgba(217,119,6,.05) 100%); box-shadow:0 4px 14px rgba(217,119,6,.14); }
.bus-card-picked{ border:1.5px solid var(--accent); background:rgba(37,99,235,.08); }
.bus-role{ font-size:.74rem; font-weight:700; opacity:.85; }
.bus-eta{ font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; font-variant-numeric:tabular-nums; font-size:1.25rem; font-weight:700; margin:3px 0 1px; }
.bus-wait{ font-size:.76rem; font-weight:700; }
.bus-info{ font-size:.68rem; opacity:.76; margin-top:3px; }
.foot-note{ font-size:.73rem; opacity:.76; text-align:center; margin-top:12px; line-height:1.55; }
.empty-card{ text-align:center; padding:22px 12px 6px; }
.empty-card .ttl{ font-weight:800; font-size:1rem; margin-bottom:2px; }
.empty-card .sub{ font-size:.82rem; opacity:.76; }
/* Route option cards: left-aligned, the minutes are the headline */
[class*="st-key-opt_"] button{ justify-content:flex-start !important; align-items:flex-start !important; text-align:left !important;
  padding:9px 10px !important; height:100%; }
[class*="st-key-opt_"] button > div, [class*="st-key-opt_"] button > div > span, [class*="st-key-opt_"] button [data-testid="stMarkdownContainer"],
[class*="st-key-opt_"] button p{ text-align:left !important; width:100%; justify-content:flex-start !important; }
[class*="st-key-opt_"] button p{ font-size:.74rem !important; font-weight:600 !important; opacity:.9; }
[class*="st-key-opt_"] button p strong{ font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; font-variant-numeric:tabular-nums; font-size:1.32rem;
  font-weight:700; letter-spacing:-.04em; opacity:1; line-height:1.15; }
@media (prefers-color-scheme:dark){ .mode-badge{ filter:brightness(1.55) saturate(1.1); } }
.prop-bar.sm .seg{ font-size:0; } .prop-bar.sm .seg svg{ display:none; }
.cmp{ margin:6px 0 6px; display:flex; flex-direction:column; gap:5px; }
.cmp-row{ display:flex; align-items:center; gap:8px; opacity:.76; }
.cmp-row.cmp-sel{ opacity:1; }
.cmp-row.cmp-sel .cmp-lbl{ color:var(--accent); }
.cmp-row.cmp-sel .cmp-lbl::before{ content:''; display:inline-block; width:6px; height:6px; border-radius:50%; background:var(--accent); margin-right:5px; vertical-align:1px; }
.cmp-lbl{ flex:0 0 3.4rem; font-size:.7rem; font-weight:700; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.cmp-track{ flex:1; min-width:0; }
.cmp-min{ flex:0 0 2.6rem; text-align:right; font-size:.72rem; font-weight:700; }
.bx{ position:relative; height:62px; margin:4px 22px 8px; }
.bx-line{ position:absolute; left:0; right:0; top:27px; height:3px; border-radius:2px; background:var(--line-2); }
.bx-pt{ position:absolute; top:16px; transform:translateX(-50%); display:flex; flex-direction:column; align-items:center; gap:3px; }
.bx-pt i{ width:22px; height:22px; border-radius:50%; display:flex; align-items:center; justify-content:center; font-style:normal; }
.bx-pt b{ font-size:.66rem; font-weight:700; white-space:nowrap; opacity:.85; }
.bx-bus i{ background:var(--warn); color:#fff; border:2px solid var(--bg-solid,#fff); }
.bx-likely i{ box-shadow:0 0 0 3px rgba(217,119,6,.3); }
.bx-you i{ background:var(--accent); width:12px; height:12px; margin:5px 0; border-radius:3px; transform:rotate(45deg); }
.bx-you b{ color:var(--accent); opacity:1; position:absolute; bottom:calc(100% - 2px); left:50%; transform:translateX(-50%); }

/* 7: every control answers the press */
button, summary, div[data-testid="stLinkButton"] a{ -webkit-tap-highlight-color:transparent; touch-action:manipulation; }
button:active, summary:active, div[data-testid="stLinkButton"] a:active{ transform:scale(.97); transition:transform 80ms ease-out !important; }

/* 1: a chosen route is tinted and outlined, so it can't be mistaken for the main action */
[class*="st-key-opt_"] button[kind="primary"]{ background:rgba(37,99,235,.14) !important; border:2px solid var(--accent) !important;
  color:inherit !important; box-shadow:none !important; }

/* 3: swap sits between the two fields it swaps */
.st-key-swaprow{ align-items:flex-end; margin:-.6rem 0 -.9rem; }
.st-key-swaprow div[data-testid="stButton"] button{ min-width:2.75rem; }

/* 4: trip summary stays on screen; content scrolls behind it.
   Its fill is the theme's own page colour: every ancestor up to .stApp passes it down. */
header[data-testid="stHeader"]{ pointer-events:none; }
.stApp :has(.st-key-sumbar){ background-color:inherit; }
div:has(> .st-key-sumbar){ position:sticky; top:0; z-index:100; padding:6px 0; }
/* Streamlit pulls markdown up by -1rem, which left the summary card hanging out of the bar */
.st-key-sumbar [data-testid="stMarkdownContainer"]{ margin-bottom:0; }

/* 9: find routes -> loading screen -> results */
/* opaque overlay in the theme's page colour, passed down from .stApp as for the trip bar above */
.stApp :has(.loading){ background-color:inherit; }
.loading{ position:fixed; inset:0; z-index:1000000; background-color:inherit; overflow:hidden; animation:fade-in .2s ease-out; }
.loading-in{ max-width:680px; margin:0 auto; padding:18vh 1rem 0; text-align:center; animation:rise .35s ease-out; }
.loading-track{ position:relative; width:220px; height:40px; margin:0 auto 14px; }
.loading-track::before{ content:''; position:absolute; left:0; right:0; top:19px; height:3px; border-radius:2px; background:var(--line-2); }
.loading-train{ position:absolute; top:1px; left:0; width:38px; height:38px; border-radius:12px; display:flex; align-items:center; justify-content:center;
  color:#fff; background:linear-gradient(135deg,#1D4ED8 0%,#38BDF8 100%); box-shadow:0 6px 16px rgba(29,78,216,.32);
  animation:shuttle 1.1s ease-in-out infinite alternate; }
.loading-ttl{ font-size:1.1rem; font-weight:800; }
.loading-sub{ font-size:.82rem; opacity:.76; margin-bottom:26px; }
.sk-row{ display:grid; grid-template-columns:repeat(3,1fr); gap:.5rem; margin-bottom:.8rem; }
.sk{ position:relative; overflow:hidden; padding:14px 12px; border-radius:var(--r-md); background:var(--surface); border:1px solid var(--line); }
.sk i{ display:block; height:9px; margin:7px 0; border-radius:5px; background:var(--surface-2); }
.sk i:nth-child(2){ width:70%; height:18px; } .sk i:nth-child(3){ width:50%; }
.sk-hero{ border-radius:var(--r-xl); padding:18px 16px; }
.sk::after{ content:''; position:absolute; inset:0; transform:translateX(-100%);
  background:linear-gradient(90deg,transparent,rgba(128,128,128,.16),transparent); animation:shimmer 1.2s infinite; }
/* results rise in one after another. `backwards` leaves no transform behind (it would trap the sticky bar and overlays) */
/* (not while the loading screen still covers them) */
.stApp:not(:has(.loading)) :is(.summary-bar, [class*="st-key-opt_"] button, .cmp, .hero, .tl-item, .arrive-pill){ animation:rise .4s ease-out backwards; }
.stApp [data-testid="stColumn"]:nth-child(2) [class*="st-key-opt_"] button{ animation-delay:.06s; }
.stApp [data-testid="stColumn"]:nth-child(3) [class*="st-key-opt_"] button{ animation-delay:.12s; }
.stApp .cmp{ animation-delay:.16s !important; } .stApp .hero{ animation-delay:.2s !important; } .stApp :is(.tl-item, .arrive-pill){ animation-delay:.28s !important; }
@keyframes fade-in{ from{ opacity:0; } }
@keyframes rise{ from{ opacity:0; transform:translateY(10px); } }
@keyframes shuttle{ to{ left:182px; } }
@keyframes shimmer{ to{ transform:translateX(100%); } }
@media (prefers-reduced-motion:reduce){
  .loading-in, .stApp :is(.summary-bar, [class*="st-key-opt_"] button, .cmp, .hero, .tl-item, .arrive-pill){ animation-name:fade-in !important; }
  .loading-train{ animation:none; left:91px; } .sk::after{ animation:none; } }

/* 10: place lookup under From/To: pulsing dot while finding, then pin drop + name wipe + postal fade */
.place{ position:relative; display:flex; align-items:center; gap:8px; min-height:30px; font-size:.84rem; margin:2px 0 6px; overflow:hidden; }
.pl-name{ font-weight:600; min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.pl-postal{ font-size:.72rem; font-weight:700; padding:2px 8px; border-radius:99px; background:var(--surface-2); border:1px solid var(--line); flex:none; }
.pl-find{ opacity:.76; }
.pl-ind{ display:block; width:9px; height:9px; margin:0 3px; border-radius:50%; background:#2563EB; flex:none; animation:pl-pulse 1.2s ease-out infinite; }
.pl-fresh .pl-pin{ animation:pl-drop .45s cubic-bezier(.3,1.5,.5,1) backwards; }
.pl-fresh .pl-name{ animation:pl-wipe .5s ease-out .1s backwards; }
.pl-fresh .pl-postal{ animation:fade-in .4s ease-out .4s backwards; }
@keyframes pl-pulse{ 0%{ box-shadow:0 0 0 0 rgba(37,99,235,.5); } 100%{ box-shadow:0 0 0 9px rgba(37,99,235,0); } }
@keyframes pl-drop{ from{ opacity:0; transform:translateY(-12px) scale(.7); } }
@keyframes pl-wipe{ from{ clip-path:inset(0 100% 0 0); opacity:0; } to{ clip-path:inset(0 0 0 0); } }
@media (prefers-reduced-motion:reduce){ .place *{ animation-duration:.01s !important; animation-iteration-count:1 !important; } }

/* 8: stronger edges when asked for more contrast */
@media (prefers-contrast:more){ :root{ --surface:rgba(128,128,128,.16); --surface-2:rgba(128,128,128,.24);
  --line:rgba(128,128,128,.65); --line-2:rgba(128,128,128,.85); } .muted,.brand-sub,.stat-lbl,.stat-sub,.summary-bar .when{ opacity:1; } }
</style>
"""
