from __future__ import annotations

from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


@dataclass(frozen=True)
class FetchResult:
    url: str
    status: str
    body: bytes
    content_type: str | None = None
    error: str | None = None


def build_url(base_url: str, params: dict[str, object] | None = None) -> str:
    if not params:
        return base_url
    separator = "&" if "?" in base_url else "?"
    return f"{base_url}{separator}{urlencode(params, doseq=True)}"


def fetch_url(
    url: str,
    *,
    params: dict[str, object] | None = None,
    method: str = "GET",
    body: bytes | None = None,
    content_type: str | None = None,
    timeout_seconds: int = 30,
    user_agent: str = "turku-finance-pipeline/0.1",
) -> FetchResult:
    full_url = build_url(url, params)
    headers = {"User-Agent": user_agent}
    if content_type:
        headers["Content-Type"] = content_type
    request = Request(full_url, data=body, headers=headers, method=method)
    try:
        with urlopen(request, timeout=timeout_seconds) as response:
            return FetchResult(
                url=full_url,
                status="ok",
                body=response.read(),
                content_type=response.headers.get("Content-Type"),
            )
    except HTTPError as exc:
        return FetchResult(url=full_url, status="failed", body=b"", error=f"HTTP {exc.code}: {exc.reason}")
    except URLError as exc:
        return FetchResult(url=full_url, status="failed", body=b"", error=str(exc.reason))
    except TimeoutError as exc:
        return FetchResult(url=full_url, status="failed", body=b"", error=str(exc))
