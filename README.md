# SG Transit

**A door-to-door journey planner for Singapore that answers "when do I need to leave, and when will I get there?"**

[![CI](https://github.com/blackstars21/Google-Maps-PRO/actions/workflows/ci.yml/badge.svg)](https://github.com/blackstars21/Google-Maps-PRO/actions/workflows/ci.yml)
&nbsp;Python · Streamlit · OneMap · LTA DataMall &nbsp;·&nbsp; **[Open the live app](https://app-maps-pro-ian.streamlit.app/)**

![Results on a wide screen: three route options, a comparison of their legs, and the arrival time for the selected route](docs/screenshots/hero.png)

## The problem

A ride time is not a door-to-door time. Getting from the street down to a platform, changing lines, your own
walking speed and the bus you actually catch all move the answer.

SG Transit takes routes from OneMap (Singapore Land Authority) and adds:

* **Station time.** Entry, exit and interchange minutes, by station depth.
* **Live buses.** LTA arrivals matched to the moment *you* reach the stop.
* **Arrive-by planning.** The latest departure that still makes your target, checked against those buses.
* **Your settings.** Walking pace, cycling instead of any walk, and a rain mode that favours less time outdoors.
* **Trips as links.** Bookmark a trip and it opens again, re-timed live in *Now* mode.

<p align="center">
  <img src="docs/screenshots/home.png" width="260" alt="Phone view: search form with From, To, timing mode and quick trips">
  <img src="docs/screenshots/results-light.png" width="260" alt="Phone view: route options and arrival time, light theme">
  <img src="docs/screenshots/results-dark.png" width="260" alt="Phone view: route options and arrival time, dark theme">
</p>
<p align="center"><sub>Screenshots use the built-in demo data.</sub></p>

## How it works

```mermaid
flowchart LR
    OM[OneMap routes] --> P[parsing.py<br/>legs as plain dicts]
    P --> S[engine.simulate]
    CFG[Your pace, bike<br/>and buffers] --> S
    LTA[LTA bus arrivals] --> C[TTL cache] --> S
    S --> UI[Ranking, summary card<br/>and timeline]
    AB[Arrive-by search] -->|calls repeatedly| S
```

## Engineering highlights

* **One function computes every time shown.** [`engine.simulate()`](sgtransit/engine.py) walks a journey forward
  from a start time. Option cards, the summary card, the timeline and arrive-by all call it, so they share one
  set of rules. Bus lookups are passed in as a function, so tests run it without a network.
* **Arrive-by is a binary search.** Leaving later never gets you there earlier, so `plan_trip()` searches for the
  latest departure that still makes the target. A test checks that leaving one minute later misses it. When the
  trip is too far ahead for live data, it uses scheduled times instead.
* **A cache built for a flaky upstream.** [`cache.py`](sgtransit/cache.py) is a small thread-safe TTL cache with
  stale-if-error, negative caching and single-flight: concurrent requests for one bus stop make one LTA call, and
  an outage is remembered instead of being retried for every leg.
* **Waiting is not counted twice.** OneMap's rail wait already includes time you would spend walking to the
  platform, so the station buffer is taken out of that wait before it is added to the journey.

## Quick start

Needs Python 3.11 or newer. **Demo mode** uses bundled sample data: no API keys and no calls to OneMap or LTA.

Windows PowerShell:

```powershell
git clone https://github.com/blackstars21/Google-Maps-PRO.git
cd Google-Maps-PRO
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
$env:DEMO_MODE = "1"
.\.venv\Scripts\python -m streamlit run app.py
```

macOS or Linux (bash):

```bash
git clone https://github.com/blackstars21/Google-Maps-PRO.git
cd Google-Maps-PRO
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
DEMO_MODE=1 .venv/bin/python -m streamlit run app.py
```

### With real data

1. Get free keys from [OneMap](https://www.onemap.gov.sg/apidocs/register) (email and password) and
   [LTA DataMall](https://datamall.lta.gov.sg/content/datamall/en/request-for-api.html) (account key).
2. Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and fill it in. The file is git-ignored.
   Environment variables of the same name also work.
3. Turn demo mode off (PowerShell: `Remove-Item Env:DEMO_MODE`) and run the app again.

On Streamlit Community Cloud, paste the same TOML into *App settings → Secrets*.

| Secret | Required | Purpose |
|---|---|---|
| `ONEMAP_EMAIL`, `ONEMAP_PASSWORD` | yes | Routing and address search |
| `LTA_ACCOUNT_KEY` | recommended | Live bus times and train alerts. Without it the app uses scheduled waits and says so |
| `[favourites]` | no | `Name = "lat,lon"` quick picks and one-tap trips |
| `DEMO_MODE` | no | `"true"` for the bundled sample data |

## Tests

149 tests cover the engine, cache, API clients (mocked HTTP), parsing, colour contrast and end-to-end app flows.
CI runs them with Ruff on Python 3.11 and 3.13.

PowerShell:

```powershell
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python -m pytest
.\.venv\Scripts\python -m ruff check .
```

bash:

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest
.venv/bin/python -m ruff check .
```

## More

* [Reference](docs/REFERENCE.md): full feature list, project layout, tuning, visual QA, keeping the app awake.
* [Design and engineering review](docs/REVIEW.md): what was wrong with the single-file first version and how this
  rewrite fixed it.

## Data and attribution

Routing and search © OneMap / Singapore Land Authority · bus and train data © LTA DataMall ·
fallback geocoding © OpenStreetMap contributors (Photon / Nominatim; please keep usage personal-scale).
