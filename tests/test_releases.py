import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from vion.releases import Check, cached_release, download_release, fetch_release, version_key
from vion.version import DMG_NAME, MACOS_VERSION, RELEASES_URL, VERSION


def payload(tag, *, prerelease=False, draft=False, assets=None):
    return dict(tag_name=tag, prerelease=prerelease, draft=draft, assets=assets or [], body="# Changes")


def asset(tag, *, address=None):
    name = f"VION-{tag.removeprefix('v')}-arm64.dmg"
    return {
        "name": name, "state": "uploaded",
        "browser_download_url": address or f"{RELEASES_URL}/download/{tag}/{name}",
    }


class VersionTests(unittest.TestCase):
    def test_precedence_and_build_metadata(self):
        versions = ["1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-alpha.beta",
                    "1.0.0-beta", "1.0.0-beta.2", "1.0.0-beta.11", "1.0.0-rc.1", "1.0.0", "1.0.1"]
        self.assertEqual(sorted(reversed(versions), key=version_key), versions)
        self.assertEqual(version_key("v0.2.2+foo"), version_key("0.2.2+bar"))
        self.assertGreater(version_key("1.0.10"), version_key("1.0.9"))
        self.assertEqual(MACOS_VERSION, VERSION)
        self.assertEqual(DMG_NAME, f"VION-{VERSION}-arm64.dmg")
        for invalid in ("01.0.0", "1.0.0-beta.01", "1.0.0..0", "v1.0.0/", "1.0.0-"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                version_key(invalid)


class GitHubTests(unittest.TestCase):
    def fetch(self, handler, previews=False):
        return fetch_release(previews, transport=httpx.MockTransport(handler), now=100)

    def test_official_stable_asset_and_cached_result(self):
        tag = "v999.0.0"

        def handler(request):
            self.assertEqual(request.url.path, "/repos/Michael09011/VION/releases/latest")
            self.assertNotIn("Authorization", request.headers)
            return httpx.Response(200, json=payload(tag, assets=[
                asset(tag, address="https://github.com.example.test/payload"),
                asset(tag, address=f"https://github.com/unrelated/VION/releases/download/{tag}/VION-{tag[1:]}-arm64.dmg"),
                asset(tag),
            ]))

        result = self.fetch(handler)
        self.assertEqual(result.release.comparison, 1)
        self.assertEqual(result.release.arm64_dmg, asset(tag)["browser_download_url"])
        self.assertEqual(result.release.page, f"{RELEASES_URL}/tag/{tag}")
        self.assertEqual(cached_release(result.record()), result.release)

    def test_same_older_and_untrusted_download(self):
        for tag, comparison in ((f"v{VERSION}", 0), ("v0.2.1", -1)):
            result = self.fetch(lambda _: httpx.Response(200, json=payload(tag, assets=[
                asset(tag, address=f"{RELEASES_URL}/download/{tag}/wrong.dmg"),
            ])))
            self.assertEqual(result.release.comparison, comparison)
            self.assertEqual(result.release.arm64_dmg, "")

    def test_preview_pagination_stable_sort_and_no_drafts(self):
        def handler(request):
            self.assertFalse(request.url.path.endswith("/latest"))
            if request.url.params["page"] == "1":
                return httpx.Response(200, json=[
                    payload("v4.0.0", draft=True), payload("v0.3.0-beta.2", prerelease=True), payload("v0.2.3"),
                ], headers={"Link": '<https://example.test/untrusted>; rel="next"'})
            self.assertEqual(request.url.host, "api.github.com")
            return httpx.Response(200, json=[payload("v0.3.0-beta.11", prerelease=True)])

        result = self.fetch(handler, True)
        self.assertTrue(result.release.prerelease)
        self.assertEqual(result.release.tag, "v0.3.0-beta.11")

    def test_no_release_has_no_version_verdict(self):
        def handler(request):
            return httpx.Response(404 if request.url.path.endswith("/latest") else 200, json=[])
        self.assertEqual(self.fetch(handler), Check("no_stable"))
        self.assertEqual(self.fetch(handler, True), Check("no_releases"))
        self.assertEqual(self.fetch(lambda _: httpx.Response(404)), Check("unavailable"))

    def test_rate_limit_and_api_errors(self):
        rate = self.fetch(lambda _: httpx.Response(403, headers={
            "X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "800",
        }))
        self.assertEqual(rate, Check("rate_limited", retry_at=800))
        secondary = self.fetch(lambda _: httpx.Response(429, headers={"Retry-After": "120"}))
        self.assertEqual(secondary, Check("rate_limited", retry_at=220))
        for code in (403, 500, 502, 302):
            self.assertEqual(self.fetch(lambda _: httpx.Response(code)), Check("github_error"))

    def test_network_and_malformed_payloads(self):
        def offline(request):
            raise httpx.ConnectError("offline", request=request)
        self.assertEqual(self.fetch(offline), Check("network_error"))
        self.assertEqual(self.fetch(lambda _: httpx.Response(200, content=b"<html>")) , Check("invalid"))
        self.assertEqual(self.fetch(lambda _: httpx.Response(200, json=payload("v0.3.0-beta"))), Check("invalid"))


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.data = b"verified disk image fixture"
        item = asset("v999.0.0")
        item.update(digest="sha256:" + sha256(self.data).hexdigest(), size=len(self.data))
        self.release = fetch_release(transport=httpx.MockTransport(lambda _: httpx.Response(
            200, json=payload("v999.0.0", assets=[item])))).release

    def test_verified_redirect_and_no_overwrite(self):
        def handler(request):
            if request.url.host == "github.com":
                return httpx.Response(302, headers={"Location": "https://release-assets.githubusercontent.com/file?signature=x"})
            return httpx.Response(200, content=self.data)
        with TemporaryDirectory() as root:
            output = Path(root) / "VION.dmg"
            download_release(self.release, output, transport=httpx.MockTransport(handler))
            self.assertEqual(output.read_bytes(), self.data)
            with self.assertRaises(ValueError):
                download_release(self.release, output, transport=httpx.MockTransport(handler))
            self.assertEqual(list(Path(root).iterdir()), [output])

    def test_rejects_mismatch_and_untrusted_redirect(self):
        for response in (
            httpx.Response(200, content=b"x" * len(self.data)),
            httpx.Response(302, headers={"Location": "https://github.com.example.org/file"}),
        ):
            with TemporaryDirectory() as root:
                output = Path(root) / "VION.dmg"
                with self.assertRaises(ValueError):
                    download_release(self.release, output, transport=httpx.MockTransport(lambda _: response))
                self.assertEqual(list(Path(root).iterdir()), [])
