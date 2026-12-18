import time

import pytest

from sgtransit.cache import TTLCache


def counter(result=None, fail=False):
    calls = {"n": 0}

    def fn():
        calls["n"] += 1
        if fail:
            raise RuntimeError("boom")
        return result

    return fn, calls


def test_fresh_hit_skips_upstream():
    c = TTLCache()
    fn, calls = counter("v")
    assert c.call("k", fn, ttl=60)[0] == "v"
    assert c.call("k", fn, ttl=60)[0] == "v"
    assert calls["n"] == 1


def test_failure_is_negatively_cached():
    c = TTLCache()
    fn, calls = counter(fail=True)
    for _ in range(5):
        with pytest.raises(RuntimeError):
            c.call("k", fn, ttl=60, neg_ttl=30)
    assert calls["n"] == 1  # the old code would have hit the dead service 5 times


def test_serves_stale_when_upstream_dies_and_does_not_hammer():
    c = TTLCache()
    ok, _ = counter("good")
    c.call("k", ok, ttl=0.01, stale_ttl=60)
    time.sleep(0.03)
    bad, calls = counter(fail=True)
    for _ in range(4):
        val, meta = c.call("k", bad, ttl=0.01, stale_ttl=60, neg_ttl=30)
        assert val == "good" and meta["stale"] is True
    assert calls["n"] == 1


def test_stale_too_old_raises():
    c = TTLCache()
    ok, _ = counter("good")
    c.call("k", ok, ttl=0.01, stale_ttl=0.01)
    time.sleep(0.05)
    bad, _ = counter(fail=True)
    with pytest.raises(RuntimeError):
        c.call("k", bad, ttl=0.01, stale_ttl=0.01)


def test_recovers_after_negative_ttl():
    c = TTLCache()
    bad, _ = counter(fail=True)
    with pytest.raises(RuntimeError):
        c.call("k", bad, ttl=60, neg_ttl=0.02)
    time.sleep(0.05)
    ok, _ = counter("back")
    assert c.call("k", ok, ttl=60, neg_ttl=0.02)[0] == "back"


def test_slow_failure_is_still_negatively_cached():
    c = TTLCache()
    calls = {"n": 0}

    def slow_bad():
        calls["n"] += 1
        time.sleep(0.1)  # longer than neg_ttl: the failure must be timed from when it happened
        raise RuntimeError("timeout")

    for _ in range(2):
        with pytest.raises(RuntimeError):
            c.call("k", slow_bad, ttl=60, neg_ttl=0.05)
    assert calls["n"] == 1


def test_concurrent_callers_share_one_upstream_call():
    import threading
    import time

    from sgtransit.cache import TTLCache

    c, calls = TTLCache(), []

    def slow():
        calls.append(1)
        time.sleep(0.15)
        return "v"

    out = []
    ts = [threading.Thread(target=lambda: out.append(c.call("k", slow, ttl=10)[0])) for _ in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert out == ["v"] * 6 and len(calls) == 1
