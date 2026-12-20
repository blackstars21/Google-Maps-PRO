"""SG Transit — a personal, door-to-door journey planner for Singapore.

Plans public-transport trips with OneMap (SLA) routing, then layers on what
OneMap doesn't model: MRT entry/exit/interchange walking time, your own walking
pace, optional bike legs and LIVE LTA bus arrivals. Three timing modes — Now
(live), Leave at, Arrive by — and every trip is a bookmarkable URL.

Secrets (.streamlit/secrets.toml or environment variables) — see README.md:
    ONEMAP_EMAIL, ONEMAP_PASSWORD, LTA_ACCOUNT_KEY, [favourites], DEMO_MODE
"""

import streamlit as st

st.set_page_config(page_title="SG Transit", page_icon="🚇", layout="centered", initial_sidebar_state="collapsed")

from sgtransit import clients  # noqa: E402
from sgtransit.config import demo_mode  # noqa: E402
from sgtransit.state import (  # noqa: E402
    init_state,
    purge_snapshots,
    restore_from_url,
    save_snapshot,
    ss,
)
from sgtransit.ui import components as C  # noqa: E402
from sgtransit.ui.styles import CSS  # noqa: E402
from sgtransit.ui.views import (  # noqa: E402
    flash,
    render_results,
    search_panel,
    search_with_loader,
    summary_bar,
)

st.markdown(CSS, unsafe_allow_html=True)
qp = st.query_params
boot = init_state(qp)
st.markdown(C.header_html(boot, demo_mode()), unsafe_allow_html=True)

auth_err = clients.check_onemap_auth()
if auth_err:
    st.error(auth_err)
    with st.expander("How to set this up", expanded=True):
        st.markdown(
            "Add these to **Settings → Secrets** (Streamlit Cloud) or `.streamlit/secrets.toml`:\n"
            '```toml\nONEMAP_EMAIL = "you@example.com"\nONEMAP_PASSWORD = "…"\nLTA_ACCOUNT_KEY = "…"\n```\n'
            'No keys yet? Set `DEMO_MODE = "true"` to explore the app with sample data.'
        )
    st.stop()

if not ss.get("_purged"):
    ss._purged = True
    purge_snapshots()

restore_from_url(qp)

# One-tap actions (quick trips, return trip) queue a search from a callback.
loader = None
if ss._pending:
    s_ll, e_ll, oname, dname = ss._pending
    ss._pending = None
    loader, ok, msg = search_with_loader(s_ll, e_ll, oname, dname)
    flash("info" if ok else "warning", msg)

if ss.flash:
    kind, msg = ss.flash
    getattr(st, kind)(msg)
    ss.flash = None

if ss.trip and not ss.search_open:
    summary_bar()
else:
    search_panel()

if ss.trip:
    render_results()

save_snapshot()

if loader:  # lifted only once the results are on the page, so there is no blank gap
    loader.empty()
