import unittest
from unittest.mock import patch

import httpx

from vion.library import read_limited


class SourceNetworkTests(unittest.TestCase):
    def test_rejects_oversize_remote_payload(self):
        client = httpx.Client(transport=httpx.MockTransport(
            lambda request: httpx.Response(200, stream=httpx.ByteStream(b"123456"))
        ))
        with patch("httpx.Client", return_value=client), self.assertRaisesRegex(ValueError, "size limit"):
            read_limited("https://example.test/list", 5, remote=True)

    def test_http_failure_is_observable(self):
        client = httpx.Client(transport=httpx.MockTransport(
            lambda request: httpx.Response(403)
        ))
        with patch("httpx.Client", return_value=client), self.assertRaises(httpx.HTTPStatusError):
            read_limited("https://example.test/list", 10, remote=True)

    def test_non_http_input_rejected(self):
        with self.assertRaises(ValueError):
            read_limited("file:///tmp/list", 10, remote=True)
