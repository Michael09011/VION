"""Unauthenticated GitHub release discovery and Semantic Versioning."""
from dataclasses import asdict, dataclass
from datetime import timezone
from email.utils import parsedate_to_datetime
import re
import time
from urllib.parse import quote, unquote, urlsplit

import httpx

from .version import APP_NAME, RELEASES_URL, REPOSITORY, VERSION

CHECK_INTERVAL = 24 * 60 * 60
API_URL = f"https://api.github.com/repos/{REPOSITORY}/releases"
SEMVER = re.compile(
    r"v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
)


def version_key(version):
    match = SEMVER.fullmatch(version) if isinstance(version, str) and len(version) <= 128 else None
    if not match:
        raise ValueError("Invalid semantic version")
    parts = []
    for identifier in match[4].split(".") if match[4] else ():
        if identifier.isdigit():
            if len(identifier) > 1 and identifier.startswith("0"):
                raise ValueError("Invalid numeric prerelease identifier")
            parts.append((0, int(identifier)))
        else:
            parts.append((1, identifier))
    return tuple(int(part) for part in match.groups()[:3]), not bool(parts), tuple(parts)


@dataclass(frozen=True)
class Release:
    tag: str
    notes: str
    prerelease: bool
    arm64_dmg: str = ""

    @property
    def page(self):
        return f"{RELEASES_URL}/tag/{quote(self.tag, safe='')}"

    @property
    def version(self):
        return self.tag.removeprefix("v")

    @property
    def comparison(self):
        return (version_key(self.tag) > version_key(VERSION)) - (version_key(self.tag) < version_key(VERSION))


@dataclass(frozen=True)
class Check:
    status: str
    release: Release | None = None
    retry_at: float = 0

    def record(self):
        return asdict(self)


def _official_asset(asset, tag):
    if not isinstance(asset, dict):
        return ""
    name = f"{APP_NAME}-{tag.removeprefix('v')}-arm64.dmg"
    if asset.get("name") != name or asset.get("state") not in {None, "uploaded"}:
        return ""
    candidate = asset.get("browser_download_url")
    if not isinstance(candidate, str):
        return ""
    try:
        parts = urlsplit(candidate)
    except ValueError:
        return ""
    expected = f"/{REPOSITORY}/releases/download/{tag}/{name}"
    if (parts.scheme == "https" and parts.netloc == "github.com" and not parts.query
            and not parts.fragment and unquote(parts.path) == expected):
        return f"{RELEASES_URL}/download/{quote(tag, safe='')}/{quote(name, safe='')}"
    return ""


def _parse_release(payload):
    if not isinstance(payload, dict) or payload.get("draft") is not False:
        return None
    tag = payload.get("tag_name")
    try:
        key = version_key(tag)
    except ValueError:
        return None
    notes = payload.get("body")
    assets = payload.get("assets")
    asset = next((url for item in assets if (url := _official_asset(item, tag))), "") if isinstance(assets, list) else ""
    return Release(tag, notes[:60_000] if isinstance(notes, str) else "",
                   payload.get("prerelease") is True or not key[1], asset)


def _retry_at(response, now):
    delays = [now + 60]
    value = response.headers.get("Retry-After", "")
    if value.isascii() and value.isdigit() and len(value) < 12:
        delays.append(now + int(value))
    elif value:
        try:
            delay = parsedate_to_datetime(value)
            delays.append(delay.replace(tzinfo=delay.tzinfo or timezone.utc).timestamp())
        except (ValueError, TypeError, OverflowError):
            pass
    reset = response.headers.get("X-RateLimit-Reset", "")
    if response.headers.get("X-RateLimit-Remaining") == "0" and reset.isascii() and reset.isdigit() and len(reset) < 12:
        delays.append(float(reset))
    return max(delays)


def _response_error(response, now):
    limited = response.status_code == 429 or (
        response.status_code == 403 and (response.headers.get("X-RateLimit-Remaining") == "0"
                                        or "Retry-After" in response.headers
                                        or b"rate limit" in response.content[:4096].lower())
    )
    if limited:
        return Check("rate_limited", retry_at=_retry_at(response, now))
    return Check("unavailable" if response.status_code == 404 else "github_error")


def fetch_release(previews=False, *, transport=None, now=None):
    """Return a typed result. A failed request can never produce a version verdict."""
    now = time.time() if now is None else now
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": f"{APP_NAME}/{VERSION}",
    }
    try:
        with httpx.Client(headers=headers, timeout=8, transport=transport, follow_redirects=False) as client:
            if not previews:
                response = client.get(f"{API_URL}/latest")
                if response.status_code == 200:
                    release = _parse_release(response.json())
                    return Check("ok", release) if release and not release.prerelease else Check("invalid")
                if response.status_code != 404:
                    return _response_error(response, now)
                # Latest returns 404 for both an empty public repository and an inaccessible repository.
                response = client.get(API_URL, params={"per_page": 1})
                if response.status_code != 200:
                    return _response_error(response, now)
                listing = response.json()
                return Check("no_stable" if isinstance(listing, list) else "invalid")

            releases = []
            for page in range(1, 11):
                response = client.get(API_URL, params={"per_page": 100, "page": page})
                if response.status_code != 200:
                    return _response_error(response, now)
                listing = response.json()
                if not isinstance(listing, list):
                    return Check("invalid")
                releases.extend(release for row in listing if (release := _parse_release(row)))
                if "next" not in response.links:
                    return Check("ok", max(releases, key=lambda release: version_key(release.tag))) if releases else Check("no_releases")
            return Check("invalid")
    except httpx.RequestError:
        return Check("network_error")
    except (ValueError, TypeError):
        return Check("invalid")


def cached_release(record):
    """Restore only metadata emitted by this checker, with asset URL revalidation."""
    local = record.get("release") if isinstance(record, dict) else None
    if not isinstance(local, dict):
        return None
    tag = local.get("tag")
    try:
        version_key(tag)
    except ValueError:
        return None
    return _parse_release({
        "draft": False, "tag_name": tag, "body": local.get("notes"),
        "prerelease": local.get("prerelease"),
        "assets": [{"name": f"{APP_NAME}-{tag.removeprefix('v')}-arm64.dmg",
                    "browser_download_url": local.get("arm64_dmg")}],
    })
