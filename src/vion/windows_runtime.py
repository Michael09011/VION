"""Get an unmodified, pinned Windows libmpv build from the mpv project."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shutil
import tempfile
from urllib.request import urlopen
from zipfile import ZipFile

VERSION = "0.42.0"
ARCHIVE = f"libmpv-v{VERSION}-x86_64-w64-mingw32-lgpl.zip"
URL = f"https://github.com/mpv-player/mpv/releases/download/v{VERSION}/{ARCHIVE}"
SHA256 = "8e5f77430efc53ef175804ba6618527e3af0448a0dcabf04d3cc72659d1a6fce"
DLL_SHA256 = "94fb87247732c59915cd59808bc582e843a71c22214b7b6c1e5563aa8149cef4"
MAX_ARCHIVE_BYTES = 128 * 1024 * 1024
MAX_DLL_BYTES = 192 * 1024 * 1024
DLL_NAMES = {"libmpv-2.dll", "mpv-2.dll"}


def runtime_dir():
    home = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    return home / "VION" / "Runtime" / f"libmpv-{VERSION}"


def file_digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def installed_runtime():
    root = runtime_dir()
    for name in sorted(DLL_NAMES):
        path = root / name
        if path.is_file() and file_digest(path) == DLL_SHA256:
            return path
    return None


def fetch_runtime(root=None):
    """Download only after explicit user consent; never execute an installer."""
    root = Path(root) if root is not None else runtime_dir()
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="vion-mpv-", dir=root.parent) as tmp:
        archive = Path(tmp) / "runtime.zip"
        verifier = hashlib.sha256()
        with urlopen(URL, timeout=20) as source, archive.open("wb") as out:
            size = 0
            for data in iter(lambda: source.read(131072), b""):
                size += len(data)
                if size > MAX_ARCHIVE_BYTES:
                    raise ValueError("The mpv download exceeds the expected size.")
                out.write(data)
                verifier.update(data)
        if verifier.hexdigest() != SHA256:
            raise ValueError("The mpv download did not match its SHA-256.")
        with ZipFile(archive) as packed:
            matches = [i for i in packed.infolist() if not i.is_dir() and Path(i.filename).name.lower() in DLL_NAMES]
            if len(matches) != 1 or not 0 < matches[0].file_size <= MAX_DLL_BYTES:
                raise ValueError("The verified archive did not contain the expected libmpv DLL.")
            item = matches[0]
            name = Path(item.filename).name.lower()
            part = Path(tmp) / name
            with packed.open(item) as src, part.open("xb") as out:
                shutil.copyfileobj(src, out)
            if file_digest(part) != DLL_SHA256:
                raise ValueError("The extracted DLL did not match its SHA-256.")
            if "LICENSE.LGPL" in packed.namelist():
                (root / "LICENSE.LGPL").write_bytes(packed.read("LICENSE.LGPL"))
            result = root / name
            os.replace(part, result)
            return result


if __name__ == "__main__":
    import sys
    if sys.platform != "win32":
        raise SystemExit("The Windows runtime can only be installed on Windows.")
    print(fetch_runtime(Path(sys.argv[1]) if len(sys.argv) > 1 else None))
