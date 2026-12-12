"""Small, deterministic playback health and retry rules (no GUI dependencies)."""
from dataclasses import dataclass
from datetime import timezone
from email.utils import parsedate_to_datetime

STALL_SECONDS = 12
MAX_RETRIES = 3
RETRY_STATUSES = {404, 408, 425, 429, 500, 502, 503, 504}


def retry_after_seconds(value, wall_clock):
    """Parse an observed Retry-After value without exposing response headers."""
    value = value.strip()
    if value.isascii() and value.isdigit():
        return float(int(value)) if len(value) < 10 else float("inf")
    try:
        dt = parsedate_to_datetime(value)
        return max(0, dt.replace(tzinfo=dt.tzinfo or timezone.utc).timestamp() - wall_clock)
    except (ValueError, TypeError, OverflowError):
        return None


def retry_delay(attempt, status=None, retry_after=None):
    if not 0 <= attempt < MAX_RETRIES:
        return None
    if retry_after is not None and retry_after > 120:
        return None
    base = 2 ** attempt
    if status == 429:
        base = 10 * base
    return max(base, retry_after or 0)


def quick_decoder_mode(actual, current):
    """Use observed HW/SW when known, not the saved decoder preference."""
    return ("no" if actual != "no" else "videotoolbox-copy") if actual else (
        "videotoolbox-copy" if current == "no" else "no"
    )


@dataclass
class FrameWatch:
    started: float | None = None
    last_frame: float | None = None
    missing_since: float | None = None

    def observe(self, now, rendered_at, *, expected, observing):
        if not expected or not observing:
            self.started = None
            self.last_frame = None
            self.missing_since = None
            return False
        if self.started is None:
            self.started = now
        if rendered_at is not None and (
            rendered_at >= self.started or self.last_frame == rendered_at
        ):
            self.last_frame = rendered_at
        reference = self.last_frame if self.last_frame is not None else self.started
        stalled = now - reference >= STALL_SECONDS
        self.missing_since = reference if stalled else None
        return stalled
