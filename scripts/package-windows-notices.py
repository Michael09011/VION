"""Collect license files installed alongside the Windows PyInstaller bundle."""
from importlib import metadata
from pathlib import Path
import re
import shutil
import sys

output = Path(sys.argv[1])
output.mkdir(parents=True, exist_ok=True)
lines = ["VION Windows package build dependency inventory", "", sys.version]
for filename in ("LICENSE.txt", "LICENSE", "README.txt"):
    source = Path(sys.base_prefix) / filename
    if source.is_file() and filename.startswith("LICENSE"):
        shutil.copyfile(source, output / "CPython-LICENSE.txt")
        break
for dist in sorted(metadata.distributions(), key=lambda d: d.metadata["Name"].lower()):
    name = dist.metadata["Name"]
    lines.append(f"{name} {dist.version}")
    folder = output / re.sub(r"[^a-zA-Z0-9._-]", "_", name)
    for location in dist.files or ():
        parts = location.parts
        if "licenses" not in parts and not re.match(r"^(license|copying|notice)([._-].*)?$", location.name, re.I):
            continue
        actual = dist.locate_file(location)
        if actual.is_file():
            relative = Path(*parts[parts.index("licenses")+1:]) if "licenses" in parts else Path(location.name)
            target = folder / relative
            if target.is_relative_to(folder) and ".." not in relative.parts:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(actual, target)
(output / "BUILD-INVENTORY.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
