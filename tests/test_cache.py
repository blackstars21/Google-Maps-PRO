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
