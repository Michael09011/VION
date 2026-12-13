# Third-party notices

VION uses [Python](https://docs.python.org/3/license.html), [Qt for Python and Shiboken](https://doc.qt.io/qtforpython-6/licenses.html), [HTTPX](https://github.com/encode/httpx/blob/master/LICENSE.md), [lxml](https://github.com/lxml/lxml/blob/master/LICENSE.txt), and the [PyInstaller bootloader](https://pyinstaller.org/en/stable/license.html).

The local ARM64 validation build uses Homebrew's [mpv](https://formulae.brew.sh/formula/mpv), [FFmpeg](https://ffmpeg.org/legal.html), and their dylib dependencies. The Homebrew ffmpeg formula is GPL-3.0-or-later. The mpv formula includes GPL-2.0-or-later and LGPL-2.1-or-later components. See `native-dependencies.txt`, `native-licenses/`, and `native-provenance.json` in the bundle resources for the local dependency inventory, formula notices, and provenance. The manifest records the original and relocated staging hashes; it is not a source offer or a hash of the final signed DMG.

Before public distribution, complete the license inventory, provide the exact corresponding source and build instructions where required, and satisfy the applicable notices and relinking requirements for the selected binaries. This bundle is for local verification.
