"""User-invoked macOS replacement of a verified official VION bundle."""
from hashlib import sha256
from pathlib import Path
from tempfile import mkdtemp
import os
import plistlib
import shutil
import subprocess
import sys

from .version import APP_BUNDLE, BUNDLE_IDENTIFIER


def app_info(bundle):
    if bundle.is_symlink() or not bundle.is_dir():
        raise ValueError("Not an application bundle")
    with (bundle / "Contents/Info.plist").open("rb") as stream:
        info = plistlib.load(stream)
    if info.get("CFBundleIdentifier") != BUNDLE_IDENTIFIER:
        raise ValueError("Unexpected bundle identifier")
    return info


def validate_location(app, roots=None):
    app = Path(app)
    roots = roots or (Path("/Applications"), Path.home() / "Applications")
    if app.is_symlink() or app.resolve().parent not in {Path(root).resolve() for root in roots}:
        raise ValueError("Install in Applications first")
    app_info(app)
    if not os.access(app.parent, os.W_OK):
        raise PermissionError("Applications is not writable")
    return app


def running_bundle():
    if sys.platform != "darwin" or not getattr(sys, "frozen", False):
        return None
    try:
        return validate_location(Path(sys.executable).resolve().parents[2])
    except (OSError, ValueError, IndexError, plistlib.InvalidFileException):
        return None


def verify_dmg(release, dmg, private_copy):
    if release.prerelease or release.comparison <= 0 or not release.verified_download:
        raise ValueError("Not a newer verified stable release")
    digest = sha256()
    size = 0
    with os.fdopen(os.open(dmg, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream, private_copy.open("xb") as output:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            size += len(chunk)
            if size > release.size:
                raise ValueError("Unexpected update image")
            digest.update(chunk)
            output.write(chunk)
    if size != release.size or "sha256:" + digest.hexdigest() != release.digest:
        raise ValueError("Update image changed after download")


def prepare_install(release, dmg, app, *, roots=None):
    """Stage on the destination volume. Keep the original untouched until exit."""
    app = validate_location(app, roots)
    dmg = Path(dmg)
    stage = Path(mkdtemp(prefix=".vion-update-", dir=app.parent))
    mount = stage / "image"
    mount.mkdir()
    mounted = False
    private_image = stage / "verified.dmg"
    try:
        verify_dmg(release, dmg, private_image)
        with os.fdopen(os.open(stage / "install.log", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as log:
            subprocess.run(["/usr/bin/hdiutil", "attach", "-readonly", "-nobrowse", "-noautoopen",
                            "-mountpoint", str(mount), str(private_image)], timeout=90, check=True, stdout=log, stderr=log)
            mounted = True
            source, copy = mount / APP_BUNDLE, stage / APP_BUNDLE
            if app_info(source).get("CFBundleShortVersionString") != release.version:
                raise ValueError("Update bundle version does not match the release")
            subprocess.run(["/usr/bin/ditto", str(source), str(copy)], timeout=90, check=True, stdout=log, stderr=log)
            subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(copy)],
                           timeout=60, check=True, stdout=log, stderr=log)
            subprocess.run(["/usr/bin/hdiutil", "detach", str(mount)], timeout=45, check=True, stdout=log, stderr=log)
            mounted = False
            mount.rmdir()
            private_image.unlink()
        return stage
    except BaseException:
        if mounted:
            subprocess.run(["/usr/bin/hdiutil", "detach", str(mount)], check=False, capture_output=True, timeout=45)
            if os.path.ismount(mount):
                raise
        shutil.rmtree(stage, ignore_errors=True)
        raise


# Each invocation stages on the same volume. A failed replacement/open restores
# the original; a successful one preserves it in Previous/VION.app.
REPLACE = r'''
set -eu
pid=$1
installed=$2
staged=$3
backup=$4
opener=$5
n=0
while kill -0 "$pid" 2>/dev/null; do
    n=$((n + 1))
    [ "$n" -le 60 ] || exit 2
    /bin/sleep 0.5
done
[ -d "$installed" ] && [ -d "$staged" ] && [ ! -e "$backup" ]
/bin/mv "$installed" "$backup"
if ! /bin/mv "$staged" "$installed"; then
    /bin/mv "$backup" "$installed"
    exit 3
fi
if ! "$opener" "$installed"; then
    /bin/mv "$installed" "$staged"
    /bin/mv "$backup" "$installed"
    "$opener" "$installed" || true
    exit 4
fi
'''


def start_replacement(app, stage):
    app = validate_location(app)
    stage = Path(stage)
    if stage.parent != app.parent or not stage.name.startswith(".vion-update-"):
        raise ValueError("Invalid staging directory")
    previous = stage / "Previous"
    previous.mkdir()
    with (stage / "install.log").open("a", encoding="utf-8") as log:
        subprocess.Popen(
            ["/bin/sh", "-c", REPLACE, "vion-update", str(os.getpid()), str(app),
             str(stage / APP_BUNDLE), str(previous / APP_BUNDLE), "/usr/bin/open"],
            start_new_session=True, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
        )
