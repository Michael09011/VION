"""Unauthenticated GitHub release discovery and Semantic Versioning."""
from dataclasses import asdict, dataclass
from datetime import timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
import os
import re
import time
from urllib.parse import quote, unquote, urljoin, urlsplit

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
    digest: str = ""
    size: int = 0

    @property
    def verified_download(self):
        return bool(self.arm64_dmg and re.fullmatch(r"sha256:[a-f0-9]{64}", self.digest)
                    and 0 < self.size <= 512 * 1024**2)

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
    item = next((item for item in assets if _official_asset(item, tag)), {}) if isinstance(assets, list) else {}
    url = _official_asset(item, tag)
    digest = item.get("digest")
    size = item.get("size")
    return Release(tag, notes[:60_000] if isinstance(notes, str) else "",
                   payload.get("prerelease") is True or not key[1], url,
                   digest if isinstance(digest, str) else "", size if type(size) is int else 0)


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
                    "browser_download_url": local.get("arm64_dmg"),
                    "digest": local.get("digest"), "size": local.get("size")}],
    })

def download_release(release, destination, *, transport=None):
    """Download only the checked GitHub asset and expose it after size/hash verification."""
    if not release.verified_download:
        raise ValueError("Missing verified download metadata")
    name = f"{APP_NAME}-{release.version}-arm64.dmg"
    if not _official_asset({"name": name, "browser_download_url": release.arm64_dmg}, release.tag):
        raise ValueError("Not an official VION asset")
    destination = Path(destination)
    if destination.suffix.lower() != ".dmg" or destination.exists() or destination.is_symlink():
        raise ValueError("Choose a new DMG filename")
    address = release.arm64_dmg
    temp = None
    digest = sha256()
    count = 0
    deadline = time.monotonic() + 300
    try:
        with httpx.Client(timeout=15, transport=transport, follow_redirects=False) as client:
            for _ in range(6):
                parts = urlsplit(address)
                if parts.scheme != "https" or parts.netloc not in {
                    "github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"
                }:
                    raise ValueError("Unexpected download destination")
                with client.stream("GET", address, headers={"Accept-Encoding": "identity"}) as response:
                    if response.is_redirect:
                        address = urljoin(address, response.headers["Location"])
                        continue
                    if response.status_code != 200:
                        raise ValueError("Download was not successful")
                    with NamedTemporaryFile(dir=destination.parent, prefix=".vion-update-", delete=False) as stream:
                        temp = Path(stream.name)
                        for chunk in response.iter_bytes(256 * 1024):
                            count += len(chunk)
                            if count > release.size or time.monotonic() > deadline:
                                raise ValueError("Unexpected download size or time")
                            digest.update(chunk)
                            stream.write(chunk)
                    break
            else:
                raise ValueError("Too many download redirects")
        if count != release.size or "sha256:" + digest.hexdigest() != release.digest:
            raise ValueError("Update file failed verification")
        os.link(temp, destination)
        return destination
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
