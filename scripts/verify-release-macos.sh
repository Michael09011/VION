#!/bin/bash
set -euo pipefail

if [[ $(uname -s) != Darwin || $(uname -m) != arm64 ]]; then
  echo "VION release verification requires an Apple Silicon Mac." >&2
  exit 1
fi

repo=$(cd "$(dirname "$0")/.." && pwd)
cd "$repo"
python_bin=${VION_PYTHON:-.venv/bin/python}
output_dir=${VION_OUTPUT_DIR:-"$repo/outputs"}
if [[ ! -x "$python_bin" ]] || ! command -v ffmpeg >/dev/null; then
  echo "Install requirements-build.txt in .venv and make ffmpeg available before running this check." >&2
  exit 1
fi

scratch=$(mktemp -d)
mounted=false
cleanup() {
  if $mounted; then
    hdiutil detach "$scratch/mount" >/dev/null || {
      echo "Could not detach the mounted image at $scratch/mount." >&2
      return 1
    }
  fi
  rm -rf -- "$scratch"
}
trap cleanup EXIT
mkdir "$scratch/mount"
export PYTHONPATH="$repo/src"
"$python_bin" -m unittest discover -s tests
sh scripts/build-macos.sh
dmg_name=$("$python_bin" -c 'from vion.version import DMG_NAME; print(DMG_NAME)')
(cd "$output_dir" && shasum -a 256 -c "$dmg_name.sha256")
hdiutil attach -readonly -nobrowse -mountpoint "$scratch/mount" "$output_dir/$dmg_name"
mounted=true
ditto "$scratch/mount/VION.app" "$scratch/VION.app"
hdiutil detach "$scratch/mount"
mounted=false
"$python_bin" scripts/audit-macos.py "$scratch/VION.app"

ffmpeg -v error -f lavfi -i testsrc2=size=640x360:rate=25 -t 8 \
  -c:v libx265 -pix_fmt yuv420p "$scratch/hevc.mp4"
"$python_bin" - "$scratch/VION.app/Contents/MacOS/VION" "$scratch/hevc.mp4" <<'PY'
import json
import subprocess
import sys

app, media = sys.argv[1:]
for mode, expected in (
    ("videotoolbox-copy", "videotoolbox-copy"),
    ("hardware-only", "videotoolbox-copy"),
    ("no", "no"),
):
    result = subprocess.run(
        [app, "--probe", "--decoder", mode, "--timeout", "12", media],
        text=True, stdout=subprocess.PIPE, check=True, timeout=25,
    )
    print(result.stdout, end="")
    records = [json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")]
    if not any(record.get("result") == "video_output" and record.get("hwdec") == expected
               for record in records):
        raise SystemExit(f"Installed app did not render video with the expected decoder in {mode} mode")
PY
