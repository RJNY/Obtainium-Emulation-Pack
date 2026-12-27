"""HTTP fetches that identify as Obtainium and retry timeouts with backoff."""

import json
import os
import ssl
import time
from dataclasses import dataclass
from functools import cache
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen

from constants import USER_AGENT

REQUEST_TIMEOUT = 30
TIMEOUT_RETRY_DELAYS_SECONDS = (5, 30)


@dataclass(frozen=True)
class Response:
    body: bytes
    headers: dict[str, str]
    url: str

    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self.text())


def github_headers() -> dict[str, str]:
    headers = {"Accept": "application/vnd.github.v3+json"}
    token = os.environ.get("GITHUB_TOKEN", "")
    if token:
        headers["Authorization"] = f"token {token}"
    return headers


def fetch(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: int = REQUEST_TIMEOUT,
    method: str | None = None,
    allow_insecure: bool = False,
) -> Response:
    req = Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})}, method=method)
    return _read_with_timeout_retry(req, timeout, _ssl_context(allow_insecure))


def fetch_json(url: str, *, headers: dict[str, str] | None = None, allow_insecure: bool = False) -> Response:
    return fetch(url, headers={"Accept": "application/json", **(headers or {})}, allow_insecure=allow_insecure)


@cache
def _ssl_context(allow_insecure: bool) -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    if allow_insecure:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _is_timeout(error: OSError) -> bool:
    if isinstance(error, TimeoutError):
        return True
    return isinstance(error, URLError) and isinstance(error.reason, TimeoutError)


def _read_with_timeout_retry(req: Request, timeout: int, ctx: ssl.SSLContext) -> Response:
    """Retry only timeouts, backing off: some download hosts stall for over a minute. Other errors are real."""
    for delay in TIMEOUT_RETRY_DELAYS_SECONDS:
        try:
            return _read_response(req, timeout, ctx)
        except OSError as error:
            if not _is_timeout(error):
                raise
            time.sleep(delay)
    return _read_response(req, timeout, ctx)


def _read_response(req: Request, timeout: int, ctx: ssl.SSLContext) -> Response:
    with urlopen(req, timeout=timeout, context=ctx) as resp:
        return Response(resp.read(), {k.lower(): v for k, v in resp.headers.items()}, resp.url)
