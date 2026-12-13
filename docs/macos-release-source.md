# macOS binary distribution checklist

The macOS DMG embeds native libraries; their third-party terms are not changed
by the VION project license. The public DMG publication job is held until a
release can supply the applicable notices and distribution materials. The CI
build and its checks remain available for diagnostics; the DMG stays in the
runner. Only the inventory, checksums and VION project source ZIP are uploaded.
The latter is **not** the source for the bundled dependencies.

## Existing v0.3.2

Do not infer the historical dependency versions from a new Homebrew install.
Start from the published DMG and matching CI job, verify the published DMG hash,
inspect `VION.app/Contents/Resources/native-dependencies.txt` and native notices,
and record any remaining shipped components from the bundle. The GitHub
auto-generated source link points at the release tag, not at a later main
branch commit. Do not move the release tag to add licensing material.

Recover the corresponding source for the exact artifacts that shipped. If
parts cannot be matched with evidence, document the gaps and decide whether to
replace the release with a separately built and verified package; a later
formula or a generic upstream link should not be described as corresponding
source. Existing public assets are not modified by this checklist or the CI hold.

## Before restoring public macOS publishing

1. Inventory all redistributed components in the final DMG (native closure,
   Python, Qt/Shiboken and the rest of the frozen app), with exact versions,
   licenses and hashes. For new builds the bundle's `native-provenance.json`
   records the original and relocated staging dylib hashes and available
   Homebrew receipt fields. A missing receipt or formula revision is not proof
   of source identity; record the formula/bottle revision independently.
2. Match each applicable binary to exact upstream source, patches, formula or
   build recipes, configuration, and instructions. Keep the licenses and
   attribution for the exact artifacts. Check how users can modify and replace
   LGPL components as required by the versions and distribution method used.
3. Collect the reviewed material alongside the exact VION source, verify from
   a clean environment, and reference it beside the DMG in the public release.
   The binaries and source archive should be bound to the release (and their
   SHA-256 values checked); download the published assets and verify them too.
4. Restore a tag publication job only with a mandatory verification step that
   fails closed if the expected source, notices or review evidence is absent.

See [FFmpeg distribution guidance](https://ffmpeg.org/legal.html),
[GNU GPLv3](https://www.gnu.org/licenses/gpl-3.0.html), and
[Qt for Python licensing](https://doc.qt.io/qtforpython-6/licenses.html).
