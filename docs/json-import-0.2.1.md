# VION 0.2.1 playlist import verification

Tested on Apple Silicon on 2026-12-04 KST using external playlist data. The playlist data, channel addresses, and any stream tokens were kept outside version control and the shipped app.

| Source | Retrieval | Observed format | Original entries | VION 0.2.1 imported | Omitted |
| --- | --- | --- | ---: | ---: | ---: |
| Japan M3U | HTTP 200 | Extended M3U, audio/x-mpegurl | 18 | 18 | 0 |
| Korea M3U | HTTP 200 | Extended M3U, audio/x-mpegurl | 72 | 72 | 0 |
| Supplied JP JSON GitHub Raw address | HTTP 404 | No JSON body available | — | — | — |
| Previously supplied local tv.json | Local file | UTF-8 JSON object with categories and channels arrays | 58 | 58 | 0 |

The alternative GitHub Raw path without the refs/heads component also returned HTTP 404. The app displayed HTTP 404 in the inline editor and did not create a failed source. The underlying reason for the upstream 404 could not be established. The local 58-channel copy already parses in VION 0.2.0 and also parses in VidLync's read-only parser. The user-reported JSON parsing failure could not be reproduced against a reachable copy of the named remote feed.

The new parser accepts top-level arrays, common nested objects and legacy stream/name/logo aliases. Tests also cover BOM, gzip, UTF-8 Japanese/Korean strings, null fields, source-relative URLs, preservation of escaped query values, duplicate entries and informative errors with invalid JSON line/column. Remote requests use the final redirect URL when resolving relative entries. The format is detected from the content rather than the filename or response Content-Type.

The frozen UI smoke build installed from its QA DMG registered the two real M3U endpoints and the local JSON copy. It verified separate playlist counts, combined All Channels, search/category scope, unchanged playback on switching the visible playlist, source-based next channel, refresh, database reopen, favorites and deletion. The schema test verified an existing manual EPG mapping on a pre-upgrade database.
