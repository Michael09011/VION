"""Check that the first PE icon group contains the exact VION ICO frames."""
import argparse
import struct
from pathlib import Path

import pefile


def ico_frames(data):
    reserved, kind, count = struct.unpack_from("<HHH", data)
    if (reserved, kind) != (0, 1) or not count:
        raise ValueError("Missing ICO image directory")
    frames = []
    for i in range(count):
        info = struct.unpack_from("<BBBBHHII", data, 6 + 16 * i)
        size, offset = info[-2:]
        frames.append((info[:6], data[offset:offset + size]))
    return frames


def pe_frames(path):
    pe = pefile.PE(str(path))
    try:
        resources = pe.DIRECTORY_ENTRY_RESOURCE.entries
        images = next(x for x in resources if x.id == 3).directory.entries
        groups = next(x for x in resources if x.id == 14).directory.entries
        data = groups[0].directory.entries[0].data.struct
        group = pe.get_data(data.OffsetToData, data.Size)
        get_image = {x.id: x.directory.entries[0].data.struct for x in images}
        _, kind, count = struct.unpack_from("<HHH", group)
        if kind != 1 or not count:
            raise ValueError(f"Missing icon group: {path}")
        for i in range(count):
            info = struct.unpack_from("<BBBBHHIH", group, 6 + 14 * i)
            resource = get_image[info[-1]]
            yield info[:6], pe.get_data(resource.OffsetToData, resource.Size)
    finally:
        pe.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("icon", type=Path)
    parser.add_argument("executables", nargs="+", type=Path)
    args = parser.parse_args()
    expected = set(ico_frames(args.icon.read_bytes()))
    for path in args.executables:
        actual = set(pe_frames(path))
        if actual != expected:
            raise SystemExit(f"First shell icon group does not match VION: {path}")
        print(f"{path.name}: verified {len(actual)} VION icon sizes")
