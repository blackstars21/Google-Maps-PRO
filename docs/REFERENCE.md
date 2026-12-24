# Reference

[Back to the README](../README.md)

## Features

| | |
|---|---|
| **Three timing modes** | *Now* (live, the plan follows the clock), *Leave at*, *Arrive by* |
| **Arrive-by with live buses** | Binary-searches the latest departure that still makes your target, and shows a "leave earlier" time as a cushion for a missed bus |
| **Live LTA buses** | Earlier / Likely / Next buses around the moment *you* reach the stop, load and deck type, projected beyond LTA's 3-bus horizon from the observed headway |
| **Station-aware MRT timing** | Entry and exit buffers by station depth tier, interchange times, internal-transfer walks folded into compact connectors |
| **Rain mode** | Ranks routes by minutes walked in the open. Underground links, MRT interchanges and station/mall links count as dry (override per walk under *Edit legs*) |
| **Your pace** | Walking-speed multiplier, bike swap for any walking leg (speed, unlock/lock time, traffic lights), per-leg overrides |
| **Go via** | Force a route through a chosen station or place |
| **"On board" sync** | Already on a bus or train? Pick your stop and the plan restarts from now |
| **Disruption alerts** | LTA train-service alerts filtered to the lines in *your* route |
| **Every trip is a URL** | Bookmark a trip and it opens again. Trips are also snapshotted for a few hours so reloads restore your edits |
| **One-tap quick trips** | Define `[favourites]` and get *Home → Work* / *Work → Home* buttons |
| **Degrades gracefully** | When LTA is down the app falls back to the last known or scheduled times and shows a notice |
| **Light and dark** | Follows the OS; mobile-first layout |

## Project layout

```
app.py                  entry point: page config, wiring
sgtransit/
  config.py             constants, defaults, secret access, DEMO_MODE
  stations.py           station tiers, interchange buffers, line colours, name cleaning
  util.py               time / geometry / escaping helpers
  cache.py              TTL cache: stale-if-error + negative caching, thread-safe
  clients.py            OneMap, LTA, Photon/Nominatim (no Streamlit imports)
  parsing.py            OneMap itinerary -> leg model
  engine.py             simulate / plan_trip (arrive-by) / ranking: pure functions
  extras.py             shareable trip text, first/last-service warnings
  state.py              session state, URL sync, snapshots, search action
  demo.py               fixtures for DEMO_MODE
  ui/                   styles.py · icons.py · components.py · viz.py · views.py
tests/                  pytest
scripts/keep_alive.py   headless-Chromium pinger used by the keep-alive workflow
scripts/visual_matrix.py  screenshot matrix and overflow check
```

## Tuning it to you

* **Station times:** in `sgtransit/stations.py`, move stations between the four tiers or edit
  `STATION_INTERCHANGE_BUFFERS`. Unknown stations default to 2 min (1 for LRT).
* **Defaults:** `DEFAULTS` in `sgtransit/config.py` (walking pace, bike speed, safety buffer and so on).
* **Refresh cadence and live window:** `AUTO_REFRESH_SECONDS` and `LIVE_WINDOW` in `sgtransit/config.py`.

## Visual QA

Needs Playwright and Chromium (`pip install playwright`, then `playwright install chromium`).

```bash
DEMO_MODE=1 streamlit run app.py --server.port 8501 &
python scripts/visual_matrix.py            # 6 widths (320-1280) x light/dark x home/results -> ./visual-matrix/
```

It screenshots every combination and fails on horizontal overflow. Colour tokens are also checked against
WCAG AA by `tests/test_contrast.py`.

## Keeping the app awake

Streamlit Community Cloud hibernates idle apps after about 12 h, and only a real browser WebSocket counts as
traffic. `.github/workflows/keep_alive.yml` opens the app in headless Chromium every 8 h (with retries). Set a
repository variable **`APP_URL`** to point it at your own deployment. The workflow also re-enables itself,
because GitHub disables scheduled workflows after 60 days without repository activity.
