"""Normalise VidLync JSON and M3U without discarding playlist boundaries."""
from dataclasses import dataclass, field, replace
import gzip
from hashlib import sha256
import io
import json
from pathlib import Path
import re
from urllib.parse import parse_qsl, quote, urljoin, urlsplit, urlunsplit

MAX_PLAYLIST = 32 * 1024 * 1024
ATTR = re.compile(r'([\w-]+)\s*=\s*(?:"([^"]*)"|([^\s"]+))')
STREAM_SCHEMES = {"http", "https", "rtmp", "rtmps", "rtsp", "rtsps", "udp", "rtp", "srt"}
HEADER_NAMES = {
    "user-agent": "User-Agent", "http-user-agent": "User-Agent",
    "referer": "Referer", "referrer": "Referer",
    "http-referrer": "Referer", "http-referer": "Referer",
    "origin": "Origin", "http-origin": "Origin",
}


def text(value):
    return value.strip() if isinstance(value, str) else ""


def identifier(value):
    return str(value) if isinstance(value, int) and not isinstance(value, bool) else text(value)


def address(value, base="", *, web=False):
    if not isinstance(value, str) or any(ord(char) < 32 or ord(char) == 127 for char in value):
        return ""
    value = value.strip()
    if not value:
        return ""
    try:
        url = urlsplit(urljoin(base, value) if base else value)
        if (url.scheme not in ({"http", "https"} if web else STREAM_SCHEMES)
                or not url.hostname or url.port == 0):
            return ""
        return urlunsplit(url._replace(
            path=quote(url.path, safe="/%:@!$&'()*+,;=-._~"),
            query=quote(url.query, safe="/%?:@!$&'()*+,;=[]-._~"),
        ))
    except ValueError:
        return ""


def encoded_headers(value):
    if value.count("&") >= 64:
        return {}
    return headers(dict(parse_qsl(value, max_num_fields=64)))


def stream_options(value):
    url, separator, suffix = value.partition("|")
    if separator and "=" in suffix:
        return url, encoded_headers(suffix)
    return value, {}


def is_web_url(value):
    return bool(address(value, web=True))


def headers(values, *, strict=False):
    result = {}
    for raw_name, raw_value in values.items():
        name = HEADER_NAMES.get(raw_name.lower()) if isinstance(raw_name, str) else None
        value = text(raw_value)
        valid = name and bool(re.fullmatch(r"[ -~]{1,2048}", value))
        if valid and name in {"Referer", "Origin"}:
            valid = is_web_url(value) and not urlsplit(value).username and not urlsplit(value).password
            if valid and name == "Origin":
                url = urlsplit(value)
                valid = url.path in ("", "/") and not url.query and not url.fragment
        if valid:
            result[name] = value
        elif strict:
            raise ValueError("Use valid User-Agent, Referer or Origin values")
    return result


@dataclass(frozen=True)
class Channel:
    key: str
    name: str
    url: str
    logo: str = ""
    category: str = ""
    country: str = ""
    description: str = ""
    stream_type: str = ""
    epg_id: str = ""
    tvg_id: str = ""
    live: bool = True
    featured: bool = False
    headers: dict = field(default_factory=dict)
    aliases: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Playlist:
    format: str
    channels: list[Channel]
    total: int

    @property
    def skipped(self):
        return self.total - len(self.channels)


def _unique(rows):
    result, keys = [], set()
    for row in rows:
        key = row.key
        if key in keys:
            digest = sha256((row.url + "\0" + row.name + "\0" + row.tvg_id).encode()).hexdigest()[:12]
            stem = f"{key}#{digest}"
            key = stem
            sequence = 1
            while key in keys:
                sequence += 1
                key = f"{stem}-{sequence}"
        result.append(replace(row, key=key) if key != row.key else row)
        keys.add(key)
    return result


def decode_playlist(raw, base="", expected="auto"):
    if len(raw) > MAX_PLAYLIST:
        raise ValueError("Playlist exceeds 32 MiB")
    if raw.startswith(b"\x1f\x8b"):
        try:
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
                raw = stream.read(MAX_PLAYLIST + 1)
        except (OSError, EOFError):
            raise ValueError("The compressed playlist is damaged") from None
        if len(raw) > MAX_PLAYLIST:
            raise ValueError("Playlist exceeds 32 MiB")
    try:
        document = raw.decode("utf-8-sig").strip()
    except UnicodeDecodeError:
        raise ValueError("The playlist is not valid UTF-8") from None
    if not document:
        raise ValueError("The playlist is empty")
    if document.startswith("<"):
        raise ValueError("The source returned a web page instead of a playlist")
    kind = "json" if document.startswith(("{", "[")) else "m3u"
    if expected not in {"auto", kind}:
        raise ValueError(f"Expected {expected.upper()} but received {kind.upper()}")
    if kind == "json":
        rows, total = _json_channels(document, base)
    else:
        rows, total = _m3u_channels(document, base)
    if not rows:
        raise ValueError(f"No supported channels in {kind.upper()} ({total} entries inspected)")
    return Playlist(kind, _unique(rows), total)


def parse_playlist(raw, base=""):
    return decode_playlist(raw, base).channels


def _json_channels(document, base):
    try:
        payload = json.loads(document)
    except json.JSONDecodeError as error:
        raise ValueError(f"Invalid JSON at line {error.lineno}, column {error.colno}") from None
    categories = []
    rows = payload
    if isinstance(payload, dict):
        categories = payload.get("categories") or []
        rows = payload.get("channels")
        if rows is None:
            for key in ("data", "playlist"):
                nested = payload.get(key)
                if isinstance(nested, list):
                    rows = nested
                    break
                if isinstance(nested, dict) and isinstance(nested.get("channels"), list):
                    rows = nested["channels"]
                    categories = nested.get("categories") or categories
                    break
    if not isinstance(rows, list):
        raise ValueError("JSON must contain a channel array")
    labels = {
        identifier(row.get("id")): text(row.get("name"))
        for row in categories if isinstance(row, dict)
    } if isinstance(categories, list) else {}
    channels = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = next((text(row.get(key)) for key in ("name", "title", "tvg_name") if text(row.get(key))), "")
        stream = next((text(row.get(key)) for key in ("stream_url", "url", "file", "link", "stream") if text(row.get(key))), "")
        stream_url, url_headers = stream_options(stream)
        url = address(stream_url, base)
        aliases = row.get("channels")
        aliases = [text(value) for value in aliases if text(value)] if isinstance(aliases, list) else []
        quality = row.get("quality")
        if isinstance(quality, dict):
            for group in quality.values():
                aliases.extend(text(value) for value in (group if isinstance(group, list) else [group]) if text(value))
        if not url and not (name and not stream and (aliases or "number" in row or "epg" in row)):
            continue
        category = identifier(row.get("category_id"))
        supplied = row.get("headers")
        supplied = supplied if isinstance(supplied, dict) else {}
        channels.append(Channel(
            identifier(row.get("id")) or url or name,
            name or "Unnamed",
            url,
            address(row.get("logo") or row.get("tvg_logo") or row.get("icon"), base, web=True),
            labels.get(category) or text(row.get("category") or row.get("group")) or category,
            text(row.get("country")), text(row.get("description")),
            text(row.get("stream_type") or row.get("streamType")).lower(),
            identifier(row.get("epg_id") or row.get("epg")),
            identifier(row.get("tvg_id") or row.get("tvgId")),
            row.get("live", True) is not False, row.get("featured") is True,
            headers(supplied | {key: row[key] for key in ("user-agent", "referer", "origin") if key in row}) | url_headers,
            aliases,
        ))
    return channels, len(rows)


def _m3u_channels(document, base):
    lines = [line.strip() for line in document.splitlines() if line.strip()]
    extended = any(line.upper().startswith(("#EXTM3U", "#EXTINF:")) for line in lines)
    if any(line.upper().startswith(("#EXT-X-TARGETDURATION:", "#EXT-X-STREAM-INF:")) for line in lines):
        if not base:
            raise ValueError("Register an HLS playlist as a direct stream URL")
        return [Channel(base, Path(urlsplit(base).path).stem or "HLS", base, stream_type="hls")], 1
    attributes, hints, name = {}, {}, ""
    channels, total = [], 0
    for line in lines:
        if line.upper().startswith("#EXTINF:"):
            header, name = split_metadata(line)
            attributes = {key.lower(): quoted or bare for key, quoted, bare in ATTR.findall(header)}
            hints = {}
        elif line.upper().startswith("#EXTVLCOPT:"):
            key, sep, value = line.split(":", 1)[1].partition("=")
            if sep:
                hints[key.strip()] = value.strip()
        elif line.upper().startswith("#KODIPROP:"):
            key, _, value = line.split(":", 1)[1].partition("=")
            if key.lower() == "inputstream.adaptive.stream_headers":
                hints.update(encoded_headers(value))
        elif line.upper().startswith("#EXTGRP:"):
            attributes["group-title"] = line.split(":", 1)[1].strip()
        elif not line.startswith("#"):
            total += 1
            stream_url, url_headers = stream_options(line)
            url = address(stream_url, base if extended else "")
            if url:
                tvg_name = attributes.get("tvg-name", "")
                channels.append(Channel(
                    url, name or tvg_name or urlsplit(url).hostname, url,
                    address(attributes.get("tvg-logo"), base, web=True),
                    attributes.get("group-title", attributes.get("group", "")),
                    attributes.get("tvg-country", ""), tvg_id=attributes.get("tvg-id", attributes.get("tvgid", "")),
                    headers=headers(attributes | hints) | url_headers,
                    aliases=[tvg_name] if tvg_name else [],
                ))
            attributes, hints, name = {}, {}, ""
    return channels, total


def split_metadata(line):
    quoted = False
    for index, char in enumerate(line):
        if char == '"':
            quoted = not quoted
        if char == "," and not quoted:
            return line[:index], line[index + 1:].strip()
    return line, ""
