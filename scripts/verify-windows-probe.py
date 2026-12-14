"""Require two real decoded/visible software frames from the installed Windows app."""
import json
from pathlib import Path
import sys

reports = [json.loads(line) for line in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines()]
assert len(reports) == 2, reports
for report, expected in zip(reports, ("h264", "hevc"), strict=True):
    assert report.get("result") == "video_output" and report.get("video_output"), report
    assert report.get("audio_device") is None or isinstance(report["audio_device"], str), report
    assert report.get("hwdec") == "no", report
    assert expected == report.get("video_format", "").lower(), report
    assert int(report.get("width") or 0) == 128 and int(report.get("height") or 0) == 72, report
    print(f"Installed Windows EXE displayed {expected.upper()} using software decoding")
