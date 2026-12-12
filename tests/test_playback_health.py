import unittest

from vion.playback_health import FrameWatch, quick_decoder_mode, retry_after_seconds, retry_delay


class PlaybackHealthTests(unittest.TestCase):
    def test_stall_abates_when_next_frame_is_rendered(self):
        watch = FrameWatch()
        self.assertFalse(watch.observe(0, None, expected=True, observing=True))
        self.assertFalse(watch.observe(11.9, None, expected=True, observing=True))
        self.assertTrue(watch.observe(12, None, expected=True, observing=True))
        self.assertFalse(watch.observe(13, 13, expected=True, observing=True))
        self.assertTrue(watch.observe(25, 13, expected=True, observing=True))

    def test_paused_hidden_and_audio_only_are_not_stalls(self):
        watch = FrameWatch()
        watch.observe(0, 0, expected=True, observing=True)
        self.assertFalse(watch.observe(30, 0, expected=True, observing=False))
        self.assertFalse(watch.observe(31, 0, expected=True, observing=True))
        self.assertFalse(watch.observe(60, None, expected=False, observing=True))

    def test_rate_limit_waits_and_attempts_are_bounded(self):
        self.assertEqual(retry_delay(0, 429), 10)
        self.assertEqual(retry_delay(1, 429), 20)
        self.assertEqual(retry_delay(1, 429, 35), 35)
        self.assertEqual(retry_delay(0, 503, 10), 10)
        self.assertIsNone(retry_delay(0, 429, 121))
        self.assertIsNone(retry_delay(3, 429))
        self.assertEqual(retry_delay(0, 404), 1)

    def test_retry_after_numeric_and_date_forms(self):
        self.assertEqual(retry_after_seconds("15", 0), 15)
        self.assertEqual(retry_after_seconds("Thu, 01 Jan 1970 00:00:30 GMT", 10), 20)
        self.assertIsNone(retry_after_seconds("not a header time", 10))
        self.assertIsNone(retry_after_seconds("", 10))

    def test_badge_respects_observed_decoder(self):
        self.assertEqual(quick_decoder_mode("videotoolbox-copy", "videotoolbox-copy"), "no")
        self.assertEqual(quick_decoder_mode("no", "videotoolbox-copy"), "videotoolbox-copy")
        self.assertEqual(quick_decoder_mode(None, "no"), "videotoolbox-copy")
