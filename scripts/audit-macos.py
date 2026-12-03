"""Verify the architectures, install names, framework contents and signature."""
import argparse
from pathlib import Path
import subprocess

MACHO = {
    bytes.fromhex(value) for value in (
        "cffaedfe", "feedfacf", "cefaedfe", "feedface", "cafebabe", "bebafeca", "cafebabf", "bfbafeca",
    )
}


def audit(app):
    contents = app / "Contents"
    required = (
        "MacOS/VION",
        "Frameworks/mpv/libmpv.2.dylib",
        "Frameworks/PySide6/Qt/plugins/platforms/libqcocoa.dylib",
        "Resources/THIRD_PARTY_NOTICES.md",
        "Resources/native-dependencies.txt",
    )
    for name in required:
        if not (contents / name).is_file():
            raise SystemExit(f"Missing bundle component: {name}")
    if not any(path.is_file() for path in contents.glob("Frameworks/Python.framework/Versions/*/Python")):
        raise SystemExit("Missing Python runtime")

    count = 0
    for path in contents.rglob("*"):
        if path.is_symlink() or not path.is_file():
            continue
        with path.open("rb") as stream:
            if stream.read(4) not in MACHO:
                continue
        count += 1
        architectures = subprocess.check_output(["lipo", "-archs", str(path)], text=True).split()
        if "arm64" not in architectures:
            raise SystemExit(f"No ARM64 slice: {path.relative_to(app)}")
        names = subprocess.check_output(["otool", "-arch", "arm64", "-L", str(path)], text=True)
        for line in names.splitlines()[1:]:
            name = line.strip().split(" (", 1)[0]
            if name.startswith("/") and not name.startswith(("/System/Library/", "/usr/lib/")):
                raise SystemExit(f"External dependency {name} in {path.relative_to(app)}")
    subprocess.run(["codesign", "--verify", "--strict", "--deep", str(app)], check=True)
    print(f"Verified {count} ARM64-compatible Mach-O binaries and the app signature")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path)
    audit(parser.parse_args().app)
