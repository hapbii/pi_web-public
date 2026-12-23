import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from app import create_app
from person_alarm import Alarm
from photo_store import PhotoStore
from video_stream import Stream


class DashboardTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = PhotoStore(Path(tmp.name))
        self.stream = Stream()
        self.addCleanup(self.stream.close)
        self.alarm = Alarm(self.stream, Mock(), self.store.save_auto)
        self.client = create_app(self.stream, self.alarm, self.store, {},
                                 Mock(distance=.5)).test_client()

    def test_stalled_stream_times_out(self):
        self.assertEqual(list(self.stream.frames(.01)), [])
        self.assertEqual(self.client.post("/capture").status_code, 503)

    def test_stream_discards_old_frames(self):
        self.stream.write(b"old")
        self.stream.write(b"latest")
        frames = self.stream.frames(.01)
        self.assertIn(b"image/jpeg", next(frames))
        self.assertEqual(next(frames), b"latest")
        self.assertEqual(list(frames), [b"\r\n"])

    def test_close_unblocks_clients(self):
        threads = [threading.Thread(target=list, args=(self.stream.frames(),))
                   for _ in range(10)]
        for thread in threads:
            thread.start()
        self.stream.close()
        for thread in threads:
            thread.join(1)
            self.assertFalse(thread.is_alive())

    def test_alarm(self):
        with patch("time.monotonic") as clock:
            def tick(t, score):
                clock.return_value = t
                self.stream.write(b"photo")
                self.alarm.check(lambda frame: [[0, 0, 1, 1, score]])
            tick(1, 40)
            tick(1.3, 77)
            self.assertEqual(len(list(self.store.entries())), 1)
            self.alarm.buzzer.beep.assert_not_called()
            self.alarm.switch(True)
            tick(2, 45)
            tick(3, 59)
            tick(3.4, 80)
            tick(3.7, 70)
            self.alarm.buzzer.beep.assert_called_once()
            self.assertEqual(len(list(self.store.entries())), 2)

    def test_detector_release(self):
        detector = Mock()
        with patch("person_alarm.make_detector", return_value=detector):
            with patch.object(self.alarm, "check", side_effect=lambda _: self.alarm.stop()):
                self.alarm.run()
        detector.close.assert_called_once()

    def test_gallery(self):
        for i in range(25):
            name = ("auto_" if i % 2 else "") + f"20250101_000000_{i:06}.jpg"
            (self.store.folder / name).write_bytes(b"abc")
        summary = self.client.get("/photo-storage?summary=1").json
        self.assertNotIn("names", summary)
        self.assertEqual((summary["count"], summary["size"]), (25, 75))
        names = []
        for size in (12, 12, 1):
            page = self.client.get("/photos?before=" + (names[-1] if names else "")).json
            self.assertEqual(len(page["names"]), size)
            names.extend(page["names"])
        self.assertFalse(page["more"])
        self.assertEqual(names, self.client.get("/photos").json)
        self.assertEqual(names[::-1], self.client.get("/photo-storage").json["names"])

    def test_photo_scope(self):
        name = self.store.save_auto(b"auto")
        other = self.store.save(b"manual")
        link = self.store.folder / "20250101_111111_111111.jpg"
        link.symlink_to(self.store.folder / other)
        self.assertEqual(self.client.get("/photos/" + link.name).status_code, 404)
        def delete(names):
            return self.client.post("/photo-storage/delete", json={"names": names},
                                    headers={"X-Photo-Action": "delete"})
        self.assertEqual(delete([name, link.name]).status_code, 409)
        self.assertEqual(delete([name]).json, {"deleted": 1})
        self.assertTrue(self.store.valid(other))

    def test_failed_write(self):
        with patch("photo_store.os.replace", side_effect=OSError):
            with self.assertRaises(OSError):
                self.store.save(b"test")
        self.assertEqual(list(self.store.folder.iterdir()), [])


class ShutdownTest(unittest.TestCase):
    def setUp(self):
        self.stop = Mock()
        app = create_app(None, None, Mock(), {}, None, self.stop)
        self.client = app.test_client()
        self.headers = {"Origin": "http://localhost", "X-Pi-Action": "shutdown"}

    def test_app_only_after_response(self):
        response = self.client.post("/shutdown/app", headers=self.headers)
        self.assertEqual(response.status_code, 202)
        self.stop.assert_not_called()
        response.close()
        self.stop.assert_called_once_with("app")
        self.assertEqual(self.client.post("/shutdown/app", headers=self.headers).status_code, 409)

    @patch("app.can_power_off", return_value=True)
    def test_poweroff(self, allowed):
        response = self.client.post("/shutdown/poweroff", headers=self.headers)
        self.assertEqual(response.status_code, 202)
        response.close()
        self.stop.assert_called_once_with("poweroff")

    @patch("app.can_power_off", return_value=False)
    def test_denied_keeps_server_alive(self, allowed):
        response = self.client.post("/shutdown/poweroff", headers=self.headers)
        self.assertEqual(response.status_code, 503)
        response.close()
        self.stop.assert_not_called()

    @patch("app.permitted_host", return_value="192.0.2.3")
    def test_access(self, host):
        self.assertEqual(self.client.get("/shutdown/app").status_code, 405)
        self.assertEqual(self.client.post("/shutdown/app").status_code, 403)
        other = dict(self.headers, Origin="https://example.org")
        self.assertEqual(self.client.post("/shutdown/app", headers=other).status_code, 403)
        response = self.client.post("/shutdown/app", headers=self.headers,
                                    environ_overrides={"REMOTE_ADDR": "192.0.2.4"})
        self.assertEqual(response.status_code, 403)
        self.stop.assert_not_called()
