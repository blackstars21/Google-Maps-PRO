# SG Transit 🚇

A personal, door-to-door journey planner for Singapore — built to answer the question Google Maps answers badly:
**"when do I actually need to leave, and when will I actually get there?"**

OneMap (SLA) supplies the routes. SG Transit then adds what it doesn't model: MRT street↔platform walking time
(by station depth), same-station interchange time, **your** walking pace, optional bike legs, and **live LTA bus
arrivals** — and plans *backwards* from a deadline against the real buses.

<p align="center">
  <img src="docs/screenshots/results-light.png" width="260" alt="Results, light">
  <img src="docs/screenshots/results-dark.png" width="260" alt="Results, dark">
  <img src="docs/screenshots/home.png" width="260" alt="Home">
</p>
<sub>Screenshots use the built-in demo data.</sub>

## Features

| | |
|---|---|
| **Three timing modes** | *Now* (live — the plan follows the clock), *Leave at*, *Arrive by* |
| **Arrive-by that respects real buses** | Binary-searches the latest departure that still makes your target with live ETAs, and shows a "leave earlier" time that covers a missed bus |
| **Live LTA buses** | Earlier / Likely / Next buses around the moment *you* reach the stop, load & deck type, projected beyond LTA's 3-bus horizon from the observed headway |
| **Station-aware MRT timing** | Entry/exit buffers by station depth tier, interchange times, internal-transfer walks folded into compact connectors |
| **Rain mode** | Toggle to rank routes by minutes walked in the open; underground links, MRT interchanges and station/mall links count as dry (override per walk under Edit legs) |
| **Your pace** | Walking-speed multiplier, bike swap for any walking leg (speed + unlock/lock + traffic lights), per-leg overrides |
| **"On board" sync** | Already on a bus/train? Pick your stop and the plan restarts from now |
| **Disruption alerts** | LTA train-service alerts filtered to the lines in *your* route |
| **Every trip is a URL** | Bookmark *Home → Work (Now)* and it opens live. Trips are also snapshotted so reloads restore exact edits |
| **One-tap quick trips** | Define `[favourites]` and get *Home → Work* / *Work → Home* buttons |
| **Resilient** | LTA/OneMap outages degrade to scheduled times with a visible notice — never a frozen app |
| **Light & dark** | Follows the OS; mobile-first with 44 px touch targets |

## Quick start

```bash
git clone <this repo> && cd Google-Maps-PRO
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt

# See it immediately — no keys, no network:
DEMO_MODE=1 streamlit run app.py
```

### With real data

1. Get free keys: [OneMap](https://www.onemap.gov.sg/apidocs/register) (email + password) and
   [LTA DataMall](https://datamall.lta.gov.sg/content/datamall/en/request-for-api.html) (account key).
2. `cp .streamlit/secrets.toml.example .streamlit/secrets.toml` and fill it in
   (the file is git-ignored). Environment variables of the same name also work.
3. `streamlit run app.py`

On **Streamlit Community Cloud**, paste the same TOML into *App settings → Secrets*.

| Secret | Required | Purpose |
|---|---|---|
| `ONEMAP_EMAIL`, `ONEMAP_PASSWORD` | yes | Routing + address search |
| `LTA_ACCOUNT_KEY` | recommended | Live bus ETAs, train alerts (without it the app uses scheduled waits and says so) |
| `[favourites]` | no | `Name = "lat,lon"` quick-picks and quick trips |
| `DEMO_MODE` | no | `"true"` → bundled sample data |

## How it thinks

```
OneMap itineraries ──► parsing.py ──► legs (JSON-serialisable)
                                         │
 your settings (pace, bike, buffers) ────┤
 live LTA arrivals (cached, prefetched) ─┤
                                         ▼
                              engine.simulate()   ← single source of truth
                                         │
        ranking · hero card · timeline · arrive-by binary search
```

Every number on screen comes from `engine.simulate()`, so the option cards, the hero and the timeline can't
disagree. The engine is pure (network access is injected), which is why it's heavily unit-tested.

## Project layout

```
app.py                  entry point: page config, wiring
sgtransit/
  config.py             constants, defaults, secret access, DEMO_MODE
  stations.py           station tiers, interchange buffers, line colours, name cleaning  ← tune me
  util.py               time / geometry / escaping helpers
  cache.py              TTL cache: stale-if-error + negative caching, thread-safe
  clients.py            OneMap, LTA, Photon/Nominatim (no Streamlit imports)
  parsing.py            OneMap itinerary → leg model
  engine.py             simulate / plan_trip (arrive-by) / ranking — pure functions
  state.py              session state, URL sync, snapshots, search action
  demo.py               fixtures for DEMO_MODE
  ui/                   styles.py (design system) · icons.py (SVG) · components.py · views.py
tests/                  pytest: engine, cache, clients (mocked HTTP), parsing, end-to-end AppTest
scripts/keep_alive.py   headless-Chromium pinger used by the keep-alive workflow
```

## Tuning it to you

* **Station times** — `sgtransit/stations.py`: move stations between the four tiers, or edit
  `STATION_INTERCHANGE_BUFFERS`. Unknown stations default to 2 min (1 for LRT).
* **Defaults** — `DEFAULTS` in `config.py` (walking pace, bike speed, safety buffer…).
* **Refresh cadence / live window** — `AUTO_REFRESH_SECONDS`, `LIVE_WINDOW` in `config.py`.

## Development

```bash
pytest            # 62 tests, a few seconds
ruff check . && ruff format --check .
```

CI (`.github/workflows/ci.yml`) runs the same on Python 3.11 and 3.13.

### Visual QA

```bash
DEMO_MODE=1 streamlit run app.py --server.port 8501 &
python scripts/visual_matrix.py            # 6 widths (320-1280) x light/dark x home/results -> ./visual-matrix/
```

It screenshots every combination and fails on horizontal overflow. Colour tokens are also checked against
WCAG AA by `tests/test_contrast.py`.

## Keeping the app awake

Streamlit Community Cloud hibernates idle apps after ~12 h and only a real browser WebSocket counts as traffic.
`.github/workflows/keep_alive.yml` opens the app in headless Chromium every 8 h (with retries). Set a repo
variable **`APP_URL`** to point it at your deployment. The workflow also re-enables itself, because GitHub
silently disables scheduled workflows after 60 days without repo activity.

## Data & attribution

Routing and search © OneMap / Singapore Land Authority · bus & train data © LTA DataMall ·
fallback geocoding © OpenStreetMap contributors (Photon / Nominatim — please keep usage personal-scale).

See [`docs/REVIEW.md`](docs/REVIEW.md) for the design/engineering review behind this version.
