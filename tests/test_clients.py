from datetime import datetime, timedelta

import pytest

from sgtransit import clients
from sgtransit.config import SGT


class Resp:
    def __init__(self, status=200, payload=None):
        self.status_code, self._p = status, payload if payload is not None else {}

    def json(self):
        return self._p

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeHTTP:
    def __init__(self, get=None, post=None):
        self._get, self._post = (
            get or (lambda *a, **k: Resp()),
            post or (lambda *a, **k: Resp(200, {"access_token": "T"})),
        )
        self.gets, self.posts = [], []

    def get(self, url, **kw):
        self.gets.append((url, kw))
        return self._get(url, **kw)

    def post(self, url, **kw):
        self.posts.append((url, kw))
        return self._post(url, **kw)


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.delenv("DEMO_MODE", raising=False)
    monkeypatch.setenv("ONEMAP_EMAIL", "a@b.c")
    monkeypatch.setenv("ONEMAP_PASSWORD", "pw")
    monkeypatch.setenv("LTA_ACCOUNT_KEY", "KEY")
    for c in (clients._bus_cache, clients._routes_cache, clients._places_cache, clients._alerts_cache):
        c.clear()
    clients._tok.update(value=None, exp=0.0, fail=None, fail_at=0.0)
    clients._health.update(lta_ok=None, lta_err="")


def use(monkeypatch, fake):
    monkeypatch.setattr(clients, "http", lambda: fake)
    return fake


def test_missing_onemap_credentials_raise(monkeypatch):
    monkeypatch.delenv("ONEMAP_EMAIL")
    assert "authentication failed" in clients.check_onemap_auth()


def test_token_is_cached(monkeypatch):
    fake = use(monkeypatch, FakeHTTP())
    assert clients.onemap_token() == clients.onemap_token() == "T"
    assert len(fake.posts) == 1


def test_expired_token_is_refreshed_transparently(monkeypatch):
    tokens = iter(["OLD", "NEW"])
    seen = []

    def get(url, headers=None, **kw):
        seen.append(headers["Authorization"])
        return Resp(401) if headers["Authorization"] == "OLD" else Resp(200, {"ok": 1})

    fake = use(monkeypatch, FakeHTTP(get=get, post=lambda *a, **k: Resp(200, {"access_token": next(tokens)})))
    assert clients._onemap_get("/x", {}, 5) == {"ok": 1}
    assert seen == ["OLD", "NEW"] and len(fake.posts) == 2


def test_persistent_401_raises_auth_error(monkeypatch):
    use(monkeypatch, FakeHTTP(get=lambda *a, **k: Resp(401)))
    with pytest.raises(clients.OneMapAuthError):
        clients._onemap_get("/x", {}, 5)


LTA_PAYLOAD = {
    "Services": [
        {
            "ServiceNo": "174",
            "NextBus": {"EstimatedArrival": "2026-06-01T08:05:00+08:00", "Load": "SEA", "Type": "DD", "Feature": "WAB"},
            "NextBus2": {"EstimatedArrival": "2026-06-01T08:15:00+08:00", "Load": "SDA", "Type": "DD", "Feature": ""},
            "NextBus3": {"EstimatedArrival": ""},
        },
        {"ServiceNo": "999", "NextBus": {"EstimatedArrival": ""}},
    ]
}


def test_lta_parsing(monkeypatch):
    use(monkeypatch, FakeHTTP(get=lambda *a, **k: Resp(200, LTA_PAYLOAD)))
    stops, err = clients.bus_stop("12345")
    assert err is None and list(stops) == ["174"]  # service with no ETAs is dropped
    a = stops["174"]
    assert [x["load"] for x in a] == ["SEA", "SDA"] and a[0]["wab"] and a[0]["eta"].tzinfo is not None
    assert clients.lta_health()["state"] == "ok"
    assert clients.bus_service("12345", "174")[0] == a


def test_lta_outage_is_cached_not_hammered(monkeypatch):
    def boom(*a, **k):
        raise TimeoutError("timed out")

    fake = use(monkeypatch, FakeHTTP(get=boom))
    for _ in range(6):  # an arrive-by search simulates ~7×; old code retried each time
        stops, err = clients.bus_stop("99999")
        assert stops is None and "LTA DataMall error" in err
    assert len(fake.gets) == 1
    assert clients.lta_health()["state"] == "down"


def test_lta_stale_data_served_during_outage(monkeypatch):
    state = {"ok": True}

    def get(*a, **k):
        if state["ok"]:
            return Resp(200, LTA_PAYLOAD)
        raise TimeoutError("down")

    use(monkeypatch, FakeHTTP(get=get))
    first, _ = clients.bus_stop("12345")
    # age the entry past its TTL but within stale window
    ts, val = clients._bus_cache._ok["12345"]
    clients._bus_cache._ok["12345"] = (ts - 60, val)
    state["ok"] = False
    second, err = clients.bus_stop("12345")
    assert err is None and second == first


def test_lta_without_key_makes_no_request(monkeypatch):
    monkeypatch.delenv("LTA_ACCOUNT_KEY")
    monkeypatch.setattr(clients, "secret", lambda k, d="": "" if k == "LTA_ACCOUNT_KEY" else d)
    fake = use(monkeypatch, FakeHTTP())
    stops, err = clients.bus_stop("1")
    assert stops is None and "LTA_ACCOUNT_KEY" in err and not fake.gets
    assert clients.lta_health()["state"] == "nokey"
    clients.prefetch_bus_stops(["1", "2"])  # silently skipped
    assert not fake.gets


def test_prefetch_is_parallel_and_deduplicated(monkeypatch):
    fake = use(monkeypatch, FakeHTTP(get=lambda *a, **k: Resp(200, LTA_PAYLOAD)))
    clients.prefetch_bus_stops(["1", "2", "2", "3", "", None])
    assert len(fake.gets) == 3
    clients.prefetch_bus_stops(["1", "2", "3"])  # warm cache → no new requests
    assert len(fake.gets) == 3


def itin(*modes):
    return {"legs": [{"mode": m, "routeShortName": r} for m, r in modes]}


def test_routes_dedupe_across_the_three_queries(monkeypatch):
    a, b = itin(("WALK", ""), ("BUS", "174")), itin(("WALK", ""), ("SUBWAY", "EW"))

    def get(url, params=None, **kw):
        batches = {"TRANSIT": [a, b], "RAIL": [b], "BUS": [a]}
        return Resp(200, {"plan": {"itineraries": batches[params["mode"]]}})

    use(monkeypatch, FakeHTTP(get=get))
    got = clients.fetch_routes("1.3,103.8", "1.3,103.9", datetime.now(SGT), False)
    assert len(got) == 2


def test_routes_partial_failure_still_returns_results(monkeypatch):
    def get(url, params=None, **kw):
        if params["mode"] == "RAIL":
            raise TimeoutError("slow")
        return Resp(200, {"plan": {"itineraries": [itin(("BUS", "12"))]}})

    use(monkeypatch, FakeHTTP(get=get))
    assert len(clients.fetch_routes("1.3,103.8", "1.3,103.9", datetime.now(SGT) + timedelta(minutes=1), False)) == 1


def test_routes_total_failure_raises_and_is_not_cached(monkeypatch):
    calls = {"n": 0}

    def get(*a, **k):
        calls["n"] += 1
        raise TimeoutError("down")

    use(monkeypatch, FakeHTTP(get=get))
    ref = datetime.now(SGT) + timedelta(minutes=2)
    with pytest.raises(TimeoutError):
        clients.fetch_routes("1.3,103.8", "1.3,103.9", ref, False)
    assert calls["n"] == 3  # one per mode, once


def test_coordinate_search_needs_no_network(monkeypatch):
    fake = use(monkeypatch, FakeHTTP())
    res = clients.search_places("1.3521, 103.8198")
    assert res[0]["SOURCE"] == "GPS" and not fake.gets
    assert clients.search_places("") == []


def ride(frm, to):
    return {
        "mode": "SUBWAY",
        "routeShortName": "DT",
        "from": {"name": frm},
        "to": {"name": to},
    }


def test_same_line_different_exit_station_is_not_deduplicated(monkeypatch):
    """Regression: 'DTL to Jalan Besar + walk' used to hide 'DTL all the way to Rochor'."""
    walky = {"legs": [ride("Upper Changi", "Jalan Besar"), {"mode": "WALK"}]}
    direct = {"legs": [ride("Upper Changi", "Rochor")]}

    def get(url, params=None, **kw):
        return Resp(200, {"plan": {"itineraries": [walky] if params["mode"] == "TRANSIT" else [direct]}})

    use(monkeypatch, FakeHTTP(get=get))
    got = clients.fetch_routes("1.3,103.8", "1.3,103.9", datetime.now(SGT), False)
    assert len(got) == 2


def test_rain_mode_adds_low_walk_queries(monkeypatch):
    fake = use(monkeypatch, FakeHTTP(get=lambda *a, **k: Resp(200, {"plan": {"itineraries": []}})))
    clients.fetch_routes("1.3,103.8", "1.3,103.9", datetime.now(SGT), False, rain=True)
    walks = [kw["params"]["maxWalkDistance"] for _, kw in fake.gets if "params" in kw]
    assert walks.count("400") == 2 and walks.count("150") == 2 and len(walks) == 7


def test_token_expiry_uses_advertised_timestamp():
    import time

    now = time.time()
    assert abs(clients._token_expiry({"expiry_timestamp": str(int(now + 3 * 86400))}) - (now + 3 * 86400 - 3600)) < 5
    assert abs(clients._token_expiry({"expiry_timestamp": int((now + 86400) * 1000)}) - (now + 86400 - 3600)) < 5
    assert abs(clients._token_expiry({}) - (now + clients.TOKEN_TTL)) < 5
    assert abs(clients._token_expiry({"expiry_timestamp": "garbage"}) - (now + clients.TOKEN_TTL)) < 5
    assert abs(clients._token_expiry({"expiry_timestamp": int(now - 5)}) - (now + clients.TOKEN_TTL)) < 5
    short = clients._token_expiry({"expiry_timestamp": int(now + 1800)})  # inside the skew window
    assert now < short < now + 1800


def test_short_lived_token_is_renewed(monkeypatch):
    import time

    tokens = iter(["A", "B"])
    resp = lambda *a, **k: Resp(200, {"access_token": next(tokens), "expiry_timestamp": int(time.time()) + 1800})  # noqa: E731
    use(monkeypatch, FakeHTTP(post=resp))
    assert clients.onemap_token() == "A"
    clients._tok["exp"] = time.time() - 1
    assert clients.onemap_token() == "B"


def test_http_session_retries_429_with_jitter():
    clients._session = None
    adapter = clients.http().get_adapter("https://x")
    r = adapter.max_retries
    assert 429 in r.status_forcelist and r.respect_retry_after_header and r.backoff_jitter > 0
    clients._session = None


def test_search_drops_offshore_and_malformed_places(monkeypatch):
    from sgtransit import clients

    monkeypatch.setattr(
        clients,
        "_onemap_get",
        lambda *a, **k: {
            "results": [
                {"SEARCHVAL": "London", "LATITUDE": "51.5", "LONGITUDE": "-0.12"},
                {"SEARCHVAL": None, "LATITUDE": "1.3", "LONGITUDE": "103.8"},
                {"SEARCHVAL": "Nan", "LATITUDE": "nan", "LONGITUDE": "103.8"},
                {"SEARCHVAL": "Bugis", "LATITUDE": "1.30", "LONGITUDE": "103.85"},
            ]
        },
    )

    def no_net():
        raise RuntimeError("no network in tests")

    monkeypatch.setattr(clients, "http", no_net)  # keep the Photon/Nominatim fallbacks offline
    got = clients._search_places_uncached("x")
    assert [g["SEARCHVAL"] for g in got] == ["Bugis"]
    assert all(g["SEARCHVAL"] not in ("London", "Nan") for g in got)


def test_failed_login_is_not_retried_on_every_call(monkeypatch):
    fake = use(monkeypatch, FakeHTTP(post=lambda *a, **k: Resp(401)))
    for _ in range(3):
        with pytest.raises(clients.OneMapAuthError):
            clients.onemap_token()
    assert len(fake.posts) == 1


def test_login_is_retried_after_fail_ttl(monkeypatch):
    fake = use(monkeypatch, FakeHTTP(post=lambda *a, **k: Resp(401)))
    with pytest.raises(clients.OneMapAuthError):
        clients.onemap_token()
    clients._tok["fail_at"] -= clients.LOGIN_FAIL_TTL + 1
    with pytest.raises(clients.OneMapAuthError):
        clients.onemap_token()
    assert len(fake.posts) == 2
