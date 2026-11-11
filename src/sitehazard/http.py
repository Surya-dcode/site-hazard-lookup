"""HTTP access with timeouts, one retry, a polite User-Agent and an on-disk cache."""

from __future__ import annotations

import hashlib
import json
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from ._version import __version__

REPO_URL = "https://github.com/Surya-dcode/site-hazard-lookup"
USER_AGENT = f"site-hazard-lookup/{__version__} (+{REPO_URL})"

DEFAULT_TIMEOUT = 20.0
DEFAULT_CACHE_MAX_AGE = timedelta(days=30)


class ServiceError(Exception):
    """A service could not be reached or did not return usable data."""

    def __init__(self, message: str, url: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.url = url


@dataclass(frozen=True)
class ServiceRequest:
    method: str
    url: str
    params: dict[str, Any] | None = None
    json_body: dict[str, Any] | None = None
    timeout: float | None = None
    # Returns an error message when a 200 response is still a failure (ArcGIS does this).
    # Such responses are retried and never cached.
    check: Callable[[Any], str | None] | None = None


@dataclass(frozen=True)
class FetchResult:
    url: str
    data: Any
    retrieved_at: datetime
    from_cache: bool = False


def default_cache_dir() -> Path:
    override = os.environ.get("SITEHAZARD_CACHE_DIR")
    if override:
        return Path(override).expanduser()
    base = os.environ.get("XDG_CACHE_HOME")
    root = Path(base).expanduser() if base else Path.home() / ".cache"
    return root / "sitehazard"


def cache_key(method: str, url: str, json_body: dict[str, Any] | None) -> str:
    body = json.dumps(json_body, sort_keys=True) if json_body is not None else ""
    return hashlib.sha256(f"{method.upper()}\n{url}\n{body}".encode()).hexdigest()


@dataclass
class DiskCache:
    """One JSON file per request, keyed by method, exact URL and body."""

    directory: Path = field(default_factory=default_cache_dir)
    max_age: timedelta | None = DEFAULT_CACHE_MAX_AGE

    def _path(self, key: str) -> Path:
        return self.directory / key[:2] / f"{key}.json"

    def get(self, key: str) -> dict[str, Any] | None:
        path = self._path(key)
        try:
            entry = json.loads(path.read_text(encoding="utf-8"))
            retrieved_at = datetime.fromisoformat(entry["retrieved_at"])
        except (OSError, ValueError, KeyError):
            return None
        if self.max_age is not None and datetime.now(UTC) - retrieved_at > self.max_age:
            return None
        entry["retrieved_at"] = retrieved_at
        return entry

    def set(self, key: str, entry: dict[str, Any]) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = dict(entry, retrieved_at=entry["retrieved_at"].isoformat())
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        tmp.replace(path)


def _snippet(response: httpx.Response, limit: int = 200) -> str:
    text = response.text.strip().replace("\n", " ")
    return text[:limit] + ("..." if len(text) > limit else "")


class Fetcher:
    """Sends requests to the public services and returns parsed JSON.

    Transport errors, timeouts, HTTP 429 and HTTP 5xx are retried ``retries`` times with
    exponential backoff. Other HTTP errors fail at once. Only successful JSON responses
    are cached.
    """

    def __init__(
        self,
        *,
        cache: DiskCache | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        retries: int = 1,
        backoff: float = 1.0,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.cache = cache
        self.timeout = timeout
        self.retries = retries
        self.backoff = backoff
        self._sleep = sleep
        self._client = client or httpx.Client(
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            follow_redirects=True,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> Fetcher:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def fetch(self, req: ServiceRequest) -> FetchResult:
        timeout = req.timeout if req.timeout is not None else self.timeout
        request = self._client.build_request(
            req.method,
            req.url,
            params=req.params,
            json=req.json_body,
            timeout=timeout,
        )
        url = str(request.url)
        key = cache_key(req.method, url, req.json_body)

        if self.cache is not None:
            entry = self.cache.get(key)
            if entry is not None:
                return FetchResult(
                    url=entry.get("url", url),
                    data=entry["data"],
                    retrieved_at=entry["retrieved_at"],
                    from_cache=True,
                )

        last_error = "no attempt made"
        attempts = self.retries + 1
        for attempt in range(attempts):
            try:
                response = self._client.send(request)
            except httpx.TimeoutException:
                last_error = f"request timed out after {timeout:g} s"
            except httpx.TransportError as exc:
                last_error = f"connection failed ({type(exc).__name__}: {exc})"
            else:
                status = response.status_code
                if status == 429 or status >= 500:
                    last_error = f"HTTP {status}: {_snippet(response)}"
                elif status >= 400:
                    raise ServiceError(f"HTTP {status}: {_snippet(response)}", url)
                else:
                    try:
                        data = response.json()
                    except ValueError as exc:
                        raise ServiceError(
                            f"response was not valid JSON: {_snippet(response)}", url
                        ) from exc
                    problem = req.check(data) if req.check else None
                    if problem:
                        last_error = problem
                        if attempt < attempts - 1:
                            self._sleep(self.backoff * (2**attempt))
                        continue
                    retrieved_at = datetime.now(UTC)
                    final_url = str(response.url)  # differs from url only after a redirect
                    if self.cache is not None:
                        self.cache.set(
                            key,
                            {
                                "method": req.method.upper(),
                                "url": final_url,
                                "json_body": req.json_body,
                                "retrieved_at": retrieved_at,
                                "data": data,
                            },
                        )
                    return FetchResult(url=final_url, data=data, retrieved_at=retrieved_at)
            if attempt < attempts - 1:
                self._sleep(self.backoff * (2**attempt))

        tries = "attempt" if attempts == 1 else "attempts"
        raise ServiceError(f"{last_error} ({attempts} {tries})", url)
