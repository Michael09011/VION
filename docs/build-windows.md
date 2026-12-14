# VION 0.3.2 Windows x64 preview

Windows 10/11 x64. Run the setup EXE for a per-user installation (no administrator
access), or extract the portable ZIP and open VION.exe. The portable executable
does not store playlists on the USB drive: Windows uses a per-user app data folder.

The first launch asks before downloading the official LGPL Windows libmpv 0.42.0
runtime. A network connection is needed for that one-time setup. The app verifies
the SHA-256 of both the upstream archive and its DLL. VION does not redistribute
this runtime; the [original mpv release](https://github.com/mpv-player/mpv/releases/tag/v0.42.0)
provides its own binaries, notices and corresponding source information. The local
download also includes upstream's LICENSE.LGPL.

VION uses Qt/PySide6 and a software display renderer for this preview. The playback
decoder can try D3D11VA-copy; it is distinct from the renderer. Software playback is
verified by the Windows GitHub runner; GPU hardware decoding and audio output
remain to be verified on physical Windows hardware. The Windows build uses manual
updates from GitHub, not the macOS DMG updater. This preview is not Authenticode-signed.
Do not disable Windows security features to run it. Use the official release and
verify its SHA-256 before running.

The Windows CI workflow builds with Python 3.11, Qt for Python and PyInstaller;
Inno Setup packages the per-user installer. The matching VION scripts and source
are in the Windows source archive alongside the release, under GPL-3.0-or-later.
PySide6 and Shiboken carry their independent license terms; their corresponding
source uses the versions in requirements.txt on [Qt for Python](https://code.qt.io/cgit/pyside/pyside-setup.git/)
and [Qt](https://download.qt.io/archive/qt/). See the distribution's component
notices and license texts.

## Windows shell icons

The preview build renders a multi-size Windows icon from the existing VION SVG.
PyInstaller embeds it in VION.exe, Inno Setup uses it for the installer, and the
Start menu shortcut uses VION.exe and the same AppUserModelID as the process.
CI checks the PE icon resources and installed shortcut metadata; a real desktop
check is still required for visible taskbar branding. If an old shortcut was
already pinned, unpin it and pin VION again from the updated Start menu entry.
