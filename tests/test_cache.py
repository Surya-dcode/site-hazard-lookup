from datetime import timedelta

from sitehazard import flood, lookup
from sitehazard.http import DiskCache, Fetcher, cache_key

from .conftest import MONUMENT_ADDRESS, monument_point


def _fetcher(cache):
    return Fetcher(cache=cache, backoff=0, sleep=lambda _: None)


def test_repeat_lookup_is_served_from_cache(monument_routes, tmp_path):
    cache = DiskCache(directory=tmp_path)
    with _fetcher(cache) as f:
        first = lookup(MONUMENT_ADDRESS, fetcher=f)
    with _fetcher(cache) as f:
        second = lookup(MONUMENT_ADDRESS, fetcher=f)

    for route in monument_routes.values():
        assert route.call_count == 1
    # Cached values keep the original retrieval time and URL.
    assert second.seismic.sds == first.seismic.sds
    assert second.soil.map_unit_key == first.soil.map_unit_key
    assert len(list(tmp_path.rglob("*.json"))) == 4


def test_expired_entries_are_refetched(monument_routes, tmp_path):
    with _fetcher(DiskCache(directory=tmp_path)) as f:
        lookup(MONUMENT_ADDRESS, fetcher=f)
    with _fetcher(DiskCache(directory=tmp_path, max_age=timedelta(0))) as f:
        lookup(MONUMENT_ADDRESS, fetcher=f)
    for route in monument_routes.values():
        assert route.call_count == 2


def test_failures_are_not_cached(router, tmp_path):
    body = {"error": {"code": 500, "message": "busy"}}
    route = router.get(url__startswith=flood.NFHL_LAYER_URL).respond(200, json=body)
    with _fetcher(DiskCache(directory=tmp_path)) as f:
        flood.lookup(f, *monument_point())
        flood.lookup(f, *monument_point())
    assert route.call_count == 4  # two lookups, each with one retry
    assert list(tmp_path.rglob("*.json")) == []


def test_cache_key_depends_on_body():
    url = "https://example.test/post"
    assert cache_key("POST", url, {"q": 1}) != cache_key("POST", url, {"q": 2})
    assert cache_key("GET", url, None) == cache_key("get", url, None)
