# Design & engineering review

*Scope: the original single-file `app.py` (≈1,800 lines, Streamlit) and this rewrite.*

## What the app is for

A one-person tool for a Singaporean commuter who wants a **trustworthy leave-by time**. The differentiators —
station-depth walking time, your own pace, live buses, arrive-by planning against those buses, bookmarkable
trips — are exactly right and were kept intact. The original's *engine* (`simulate` as the single source of
truth) was the best part of the code. The problems were around it.

## Findings in the original

### Functional / correctness
| # | Finding | Impact | Status |
|---|---|---|---|
| F1 | Tweak/bike/pace widgets rendered **after** the option cards were ranked | Option cards lagged one interaction behind the hero | **Fixed** (containers fix visual order; tools execute first). Regression test included |
| F2 | "Stub walk" skip compared the previous rail leg's destination to the walk's *destination* | A ≤120 m walk *out of* an MRT exit was never dropped, double-counting the exit buffer | **Fixed** (matches either end of the stub). Heuristic — see caveats |
| F3 | URL params `s`/`e` forwarded unvalidated to OneMap | Garbage in → API errors; param smuggling | **Fixed**: parsed, bounds-checked to Singapore, re-serialised |
| F4 | Hero "Leave 10:17 · in 44m" in Now mode | "in 44m" is the *arrival* countdown; reads as "leave in 44 min" | **Fixed** |
| F5 | Place names with `$`, `*`, `[`… rendered through Markdown captions | LaTeX/markdown mangling | **Fixed** (`md_escape`) |
| F6 | `?r=-1` wasn't clamped below zero (negative list index silently picked the last option) | Wrong route selected from a hand-edited URL | **Fixed** |

### Backend / reliability
| # | Finding | Fix |
|---|---|---|
| B1 | LTA failures weren't cached → an arrive-by search (≈7 simulations × N bus legs) could pay a 6 s timeout *per call* during an outage | `TTLCache` with **negative caching** (+ stale-if-error up to 2 min) |
| B2 | Bus stops fetched sequentially, on first render, for every option | **Parallel prefetch** of all candidate stops |
| B3 | Token expiry → "please try again" | Transparent **re-auth + retry once** on 401/403 |
| B4 | `st.cache_data` for network calls (not thread-safe from workers, no stale serving) | Streamlit-free `clients.py` with its own cache → unit-testable |
| B5 | Silent degradation: missing/dead LTA key just meant "no live data" | Visible notice in the UI + `lta_health()` |
| B6 | `/tmp` snapshots never purged | Purged (>12 h) once per session |
| B7 | Wide `except Exception: pass` around geocoders | Kept deliberately for the *fallback chain* (OneMap → Photon → Nominatim) but now isolated and commented |
| B8 | `md5` for change detection, no tests, no CI, no `.gitignore` (secrets risk) | blake2b, 62 tests, CI, `.gitignore` incl. `secrets.toml` |

### UI / UX
* **Hierarchy** — three equal cards fought for attention. Now one dominant answer (*Leave by 08:14 · in 6 m* /
  *Arrive 08:51*), three supporting stats, then a proportional bar that shows **waiting** (hatched) as well as legs.
* **Wayfinding** — emoji-only modes replaced by Singapore-style **line badges** (green `EW`, red `NS`…) with the line
  name, bus-number chips, and a consistent SVG icon set that renders identically on every OS.
* **Mobile** — popover toolbar truncated to "O…" / "T…" at 420 px → 2×2 grid; summary bar and *Edit* button no longer
  collide; 44 px touch targets; columns stay side-by-side on phones.
* **Empty state** — the first screen was just two text boxes. Favourites now yield one-tap quick trips.
* **Information design** — tools ("On board / Bike / Settings / Edit legs", formerly Pace / Tweak) moved *below* the timeline: glanceable answer first.
* **Accessibility** — visible focus rings, `prefers-reduced-motion`, darker mode colours for better contrast (tuned by eye, not run through a checker), no information
  carried by colour alone (labels + icons).

### Aesthetic
Refined the existing blue/slate identity rather than re-theming: tighter type scale (Plus Jakarta Sans + JetBrains
Mono for times), softer 16–20 px radii, one accent, translucent neutrals so **light and dark both work** (the dark
theme now actually follows the OS; the original's single `[theme]` would have pinned it to light).

## Deliberately *not* changed (read these)

1. **Rail wait model.** OneMap's rail `wait` is timetable idle time at the platform; the app *adds* an entry buffer
   and then the full wait, so the buffer is partly double-counted (it should absorb the wait). Because it errs on the
   conservative side (you won't miss a train) and trains are frequent, I left the semantics alone — but if "Wait for EW
   +3m" feels pessimistic, this is why. Fix: `wait = max(0, wait − entry_buf)` for the first rail leg.
2. **Station buffer tiers** are heuristics. Keep tuning them in `stations.py`.
3. **Stub-walk skipping** (F2) now drops ≤120 m walks adjacent to a rail station on either side. If you ever see a
   genuinely needed 1-minute walk vanish, tighten the threshold in `parsing.py`.
4. **Text search needs Enter.** Streamlit has no native debounce/typeahead; the only real fix is a custom component
   (e.g. `streamlit-searchbox`), which adds a dependency and a failure mode. Roadmap, not default.

## What I could and couldn't verify

* ✔ 62 automated tests (engine properties incl. *"leaving one minute later misses the target"*, cache outage
  behaviour, mocked-HTTP client behaviour incl. token refresh, and end-to-end AppTest flows).
* ✔ Real browser run (Playwright/Chromium) in light & dark at phone width, on bundled demo data.
* ✘ **Live OneMap / LTA responses** — the sandbox had no keys or outbound access. The client code follows the
  endpoints and field names of the original (which worked for you), and the parsing is exercised via OneMap-shaped
  fixtures, but do a first real run and sanity-check one trip.
* ✘ Basemap tiles on the route map (no internet in the sandbox); the route/markers layers render.
* ✘ Deployment on Streamlit Community Cloud, and the 60-day re-arm step in `keep_alive.yml` (it's `continue-on-error`).

## Roadmap (highest value first)

1. **Use my location** (`streamlit-geolocation`) → nearest stop/station as origin.
2. **Typeahead search** (`streamlit-searchbox`).
3. **First/last service awareness** — warn when a route's last train/bus has gone.
4. **MRT platform crowding** (LTA `PCDRealTime`) as a per-leg chip.
5. **Rail wait model** (caveat 1) + per-station exit-specific walking times.
6. **Persistent recents** (browser `localStorage`) — today they live only for the session.
7. Bike-share / PMD availability near the start of a bike leg.
