"""Bounded public-URL resolver and provider classifier."""
from __future__ import annotations

import asyncio
import ipaddress
import math
import re
import socket
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

import aiohttp


class ResolverError(Exception):
    """Raised when a URL cannot be processed under resolver constraints."""


@dataclass(frozen=True)
class Resolution:
    original_url: str
    destination_url: str
    provider: str
    status: str
    chain: tuple[str, ...]
    delta_flow: str | None = None


PROVIDERS = {
    "bit.ly": "Bitly",
    "tinyurl.com": "TinyURL",
    "linkvertise.com": "Linkvertise",
    "ouo.io": "Ouo",
    "work.ink": "Work.ink",
    "lootlinks.com": "Lootlinks",
    "loot-link.com": "Lootlinks",
    "adf.ly": "AdFly",
    "cuty.io": "Cuty",
    "is.gd": "is.gd",
    "t.ly": "T.LY",
    "rebrand.ly": "Rebrandly",
    "short.io": "Short.io",
}


class PublicOnlyResolver(aiohttp.abc.AbstractResolver):
    """Resolve hostnames while rejecting every non-global address."""

    async def resolve(self, host: str, port: int = 0, family: int = socket.AF_UNSPEC):
        loop = asyncio.get_running_loop()
        try:
            records = await loop.getaddrinfo(host, port, family=family, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise OSError("DNS lookup failed") from exc

        resolved = []
        seen = set()
        for record in records:
            try:
                address = record[4][0]
                parsed_address = ipaddress.ip_address(address)
            except (IndexError, TypeError, ValueError) as exc:
                # Fail closed: never skip an address we cannot validate.
                raise OSError("DNS returned an invalid address") from exc
            if not parsed_address.is_global:
                raise OSError("URL resolves to a non-public address")
            if address in seen:
                continue
            seen.add(address)
            resolved.append({
                "hostname": host, "host": address, "port": port,
                "family": record[0], "proto": record[2], "flags": record[3],
            })
        if not resolved:
            raise OSError("No public IP address found")
        return resolved

    async def close(self) -> None:
        return None


def normalize_url(value: str) -> str:
    value = value.strip()
    if not value or len(value) > 4096:
        raise ResolverError("URL is empty or exceeds 4096 characters")
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ResolverError("URL contains invalid control characters")
    if not re.match(r"^https?://", value, re.I):
        value = "https://" + value
    parsed = urlparse(value)
    if parsed.scheme.lower() not in {"http", "https"}:
        raise ResolverError("Only HTTP and HTTPS URLs are supported")
    if not parsed.hostname or parsed.username or parsed.password:
        raise ResolverError("URL host is invalid")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ResolverError("URL port is invalid") from exc
    if port not in (None, 80, 443):
        raise ResolverError("Only standard HTTP/HTTPS ports are supported")
    if parsed.hostname.lower() == "localhost":
        raise ResolverError("Local destinations are blocked")
    try:
        literal = ipaddress.ip_address(parsed.hostname)
    except ValueError:
        literal = None
    if literal is not None and not literal.is_global:
        raise ResolverError("Non-public IP destinations are blocked")
    return value


def identify_provider(url: str) -> tuple[str, str | None]:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    combined = host + parsed.path.lower()
    if "delta" in combined:
        if re.search(r"(create|generate)[/_-]?key", combined):
            return "Delta", "CREATE_KEY"
        if re.search(r"(get|verify)[/_-]?key", combined):
            return "Delta", "GET_KEY"
        return "Delta", "KEY_SYSTEM_DETECTED"
    for domain, name in PROVIDERS.items():
        if host == domain or host.endswith("." + domain):
            return name, None
    return "Unknown", None


def inspect_html(body: bytes, base_url: str) -> tuple[str | None, str | None]:
    """Extract explicit static redirects without executing page scripts."""
    text = body.decode("utf-8", errors="replace")
    markers = ("captcha", "verify you are human", "human verification",
               "cloudflare challenge", "complete the verification")
    if any(marker in text.lower() for marker in markers):
        return None, "HUMAN_VERIFICATION_REQUIRED"

    meta = re.search(
        r'<meta\b[^>]*http-equiv\s*=\s*["\']?refresh["\']?[^>]*'
        r'content\s*=\s*["\'][^"\']*?url\s*=\s*([^"\']+)',
        text, re.I,
    )
    if meta:
        return urljoin(base_url, meta.group(1).strip()), None

    patterns = (
        r"""(?:window\.)?location\.href\s*=\s*["']([^"']+)["']""",
        r"""(?:window\.)?location\.assign\(["']([^"']+)["']\)""",
        r"""(?:window\.)?location\.replace\(["']([^"']+)["']\)""",
    )
    for pattern in patterns:
        match = re.search(pattern, text, re.I)
        if match:
            return urljoin(base_url, match.group(1)), None
    return None, None


class LinkResolver:
    """Resolve public HTTP redirects with bounded work and strict URL checks."""

    RETRYABLE_STATUSES = {429, 500, 502, 503, 504}
    MAX_TOTAL_SECONDS = 120

    def __init__(self, timeout: float = 12, max_redirects: int = 10,
                 max_body_bytes: int = 512 * 1024, max_retries: int = 2):
        if (isinstance(timeout, bool) or not isinstance(timeout, (int, float))
                or not math.isfinite(timeout) or not 0 < timeout <= 120
                or type(max_redirects) is not int or not 0 <= max_redirects <= 20
                or type(max_body_bytes) is not int or not 1024 <= max_body_bytes <= 2 * 1024 * 1024
                or type(max_retries) is not int or not 0 <= max_retries <= 5):
            raise ValueError("Invalid resolver limits")
        self.timeout = timeout
        self.max_redirects = max_redirects
        self.max_body_bytes = max_body_bytes
        self.max_retries = max_retries

    @staticmethod
    def _retry_delay(response: aiohttp.ClientResponse, attempt: int) -> float:
        """Honor a small numeric Retry-After value; otherwise use capped backoff."""
        value = response.headers.get("Retry-After", "").strip()
        try:
            return min(2.0, max(0.0, float(value)))
        except (TypeError, ValueError):
            return min(1.5, 0.25 * (2 ** attempt))

    async def _read_limited(self, response: aiohttp.ClientResponse) -> bytes:
        chunks = []
        total = 0
        async for chunk in response.content.iter_chunked(8192):
            total += len(chunk)
            if total > self.max_body_bytes:
                raise ResolverError(
                    f"Response body exceeds the {self.max_body_bytes}-byte inspection limit"
                )
            chunks.append(chunk)
        return b"".join(chunks)

    async def resolve(self, raw_url: str) -> Resolution:
        try:
            return await asyncio.wait_for(
                self._resolve(raw_url), timeout=self.MAX_TOTAL_SECONDS
            )
        except asyncio.TimeoutError as exc:
            raise ResolverError(
                f"Resolution exceeded the {self.MAX_TOTAL_SECONDS}-second total time limit"
            ) from exc

    async def _resolve(self, raw_url: str) -> Resolution:
        original = normalize_url(raw_url)
        current = original
        chain: list[str] = []
        timeout = aiohttp.ClientTimeout(total=self.timeout)
        connector = aiohttp.TCPConnector(
            resolver=PublicOnlyResolver(), use_dns_cache=False, limit=4
        )
        headers = {
            "User-Agent": "Cancer666-LinkResolver/2.0",
            "Accept": "text/html,application/xhtml+xml,*/*",
        }
        final_status = "RESOLVED"

        async with aiohttp.ClientSession(
            connector=connector, timeout=timeout, headers=headers, trust_env=False
        ) as session:
            for _ in range(self.max_redirects + 1):
                current = normalize_url(current)
                if current in chain:
                    raise ResolverError("Redirect loop detected")
                chain.append(current)
                try:
                    redirected = False
                    for attempt in range(self.max_retries + 1):
                        retry_delay = None
                        try:
                            async with session.get(
                                current, allow_redirects=False, ssl=True
                            ) as response:
                                if (response.status in self.RETRYABLE_STATUSES
                                        and attempt < self.max_retries):
                                    retry_delay = self._retry_delay(response, attempt)
                                elif response.status in {301, 302, 303, 307, 308}:
                                    location = response.headers.get("Location")
                                    if not location:
                                        final_status = "REDIRECT_WITHOUT_LOCATION"
                                        break
                                    current = normalize_url(urljoin(current, location))
                                    redirected = True
                                    break
                                else:
                                    content_type = response.headers.get("Content-Type", "").lower()
                                    if "text/html" in content_type:
                                        body = await self._read_limited(response)
                                        next_url, gate = inspect_html(body, current)
                                        if gate:
                                            final_status = gate
                                            break
                                        if next_url:
                                            current = normalize_url(next_url)
                                            redirected = True
                                            break
                                    if response.status >= 400:
                                        final_status = "HTTP_" + str(response.status)
                                    break
                        except (asyncio.TimeoutError, aiohttp.ClientConnectionError,
                                aiohttp.ClientPayloadError) as exc:
                            if attempt >= self.max_retries:
                                if isinstance(exc, asyncio.TimeoutError):
                                    raise ResolverError("Request timed out after retries") from exc
                                raise ResolverError(
                                    "Network request failed after retries: " + type(exc).__name__
                                ) from exc
                            retry_delay = min(1.5, 0.25 * (2 ** attempt))
                        if retry_delay is not None:
                            await asyncio.sleep(retry_delay)
                    else:
                        final_status = "RETRY_LIMIT_REACHED"
                        break

                    if final_status != "RESOLVED":
                        break
                    if redirected:
                        if current == chain[-1]:
                            raise ResolverError("Redirect loop detected")
                        continue
                    break
                except asyncio.TimeoutError as exc:
                    raise ResolverError("Request timed out") from exc
                except aiohttp.ClientError as exc:
                    raise ResolverError("Network request failed: " + type(exc).__name__) from exc
                except OSError as exc:
                    raise ResolverError(str(exc)) from exc
            else:
                final_status = "REDIRECT_LIMIT_REACHED"

        provider, delta_flow = identify_provider(original)
        return Resolution(original, current, provider, final_status, tuple(chain), delta_flow)
