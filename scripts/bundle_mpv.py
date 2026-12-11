"""Copy and relocate the ARM64 Homebrew libmpv dylib closure."""
import argparse
from pathlib import Path
import shutil
import subprocess


def output(*args):
    return subprocess.check_output(args, text=True)


def install_names(path):
    return [line.strip().split(" (compatibility ", 1)[0]
            for line in output("otool", "-L", str(path)).splitlines()[1:]]


def bundle(root, target, avformat=None):
    target.mkdir(parents=True, exist_ok=True)
    libraries = {}
    pending = [root]

    while pending:
        path = pending.pop()
        if avformat and path.name == avformat.name:
            path = avformat
        if path.name in libraries:
            if path.resolve() != libraries[path.name][0].resolve():
                raise ValueError(f"Conflicting install name: {path.name}")
            continue
        if "arm64" not in output("lipo", "-archs", str(path)).split():
            raise ValueError(f"No ARM64 slice: {path.name}")
        identity = output("otool", "-D", str(path)).splitlines()[1].strip()
        dependencies = [
            name for name in install_names(path)
            if name != identity and not name.startswith(("/System/Library/", "/usr/lib/"))
        ]
        libraries[path.name] = path, dependencies
        for name in dependencies:
            if name.startswith("/opt/homebrew/"):
                pending.append(Path(name))
            elif name.startswith("@rpath/") and (path.resolve().parent / Path(name).name).is_file():
                pending.append(path.resolve().parent / Path(name).name)
            elif name.startswith("@loader_path/"):
                pending.append(path.resolve().parent / name.removeprefix("@loader_path/"))
            else:
                raise ValueError(f"Unsupported install name {name} in {path.name}")

    if avformat and avformat.name not in libraries:
        raise ValueError(f"libmpv does not load the supplied {avformat.name}")

    inventory = []
    reviewed = set()
    licenses = target.parent / (target.name + ".licenses")
    licenses.mkdir(exist_ok=True)
    for name, (source, dependencies) in sorted(libraries.items()):
        resolved = source.resolve()
        if avformat and source == avformat:
            formula, version = "ffmpeg", f"custom-{avformat.parent.name}"
            prefix = avformat.parent
        else:
            relative = resolved.relative_to("/opt/homebrew/Cellar")
            formula, version = relative.parts[:2]
            prefix = Path("/opt/homebrew/Cellar") / formula / version
        inventory.append(f"{name}  {formula} {version}")
        if (formula, version) not in reviewed:
            reviewed.add((formula, version))
            for notice in prefix.iterdir():
                if notice.is_file() and notice.name.upper().startswith(
                    ("LICENSE", "COPYING", "COPYRIGHT", "NOTICE")
                ):
                    shutil.copyfile(notice, licenses / f"{formula}-{version}-{notice.name}")
        dest = target / name
        shutil.copyfile(source, dest)
        edits = ["-id", f"@loader_path/{name}"]
        for original in dependencies:
            updated = f"@loader_path/{Path(original).name}"
            if updated != original:
                edits.extend(("-change", original, updated))
        subprocess.run(["install_name_tool", *edits, str(dest)], check=True, capture_output=True)
        subprocess.run(["codesign", "--force", "--sign", "-", str(dest)], check=True, capture_output=True)

    (licenses / "native-dependencies.txt").write_text("\n".join(inventory) + "\n")
    print(f"Collected {len(libraries)} ARM64-compatible libmpv libraries")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("library", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--avformat", type=Path, help="ABI-matched replacement libavformat with its notices beside it")
    args = parser.parse_args()
    if args.avformat and not args.avformat.name.startswith("libavformat."):
        parser.error("--avformat must be named after the libavformat install name")
    bundle(args.library, args.target, args.avformat)
