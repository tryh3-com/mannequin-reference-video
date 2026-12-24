"""Offline tests: a local stand-in server, no real account and no credits."""
import base64
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parents[1] / "skills" / "mannequin-reference-video"))
import mannequin as m  # noqa: E402


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        s = self.server
        s.download_auth.append(self.headers.get("Authorization"))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(s.video)

    def do_POST(self):
        s = self.server
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.headers["Authorization"] != "Bearer sk_test":
            self.send_response(401)
            self.end_headers()
            return
        tool, args = body["params"]["name"], body["params"]["arguments"]
        s.calls.append((tool, args))
        error = None
        data = {}
        if s.busy:
            s.busy -= 1
            error = "Please retry after 0s."
        elif tool == "upload_media":
            s.uploaded = base64.b64decode(args["data_base64"])
            data = {"media_id": "m_1"}
        elif tool == "estimate_video_cost":
            data = {"costCredits": 25, "credits": 100, "enoughCredits": True, "withinDailyLimit": True}
        elif tool == "generate_video":
            if args["max_credits"] < 25:
                error = "This video costs 25 credits, above max_credits. Nothing was charged."
            else:
                s.charged.add(args["request_id"])
                data = {"id": "v" + str(len(s.charged)), "status": "pending", "costCredits": 25}
                if s.drop:
                    s.drop -= 1
                    self.close_connection = True
                    return  # charged, but the answer is lost
        elif tool == "get_video":
            status = s.statuses.pop(0) if s.statuses else "success"
            data = {"id": args["id"], "status": status}
            if status == "success":
                data["downloadUrl"] = f"{s.url}/file?sig=1"
            if status == "failed":
                data["error"] = "Credits were refunded."
        result = {"isError": True, "content": [{"type": "text", "text": error}]} if error else {
            "structuredContent": data, "content": [{"type": "text", "text": json.dumps(data)}]}
        text = json.dumps({"jsonrpc": "2.0", "id": 1, "result": result})
        self.send_response(200)
        self.end_headers()
        self.wfile.write((f"event: message\ndata: {text}\n\n" if s.sse else text).encode())


def clip(path, seconds, size="640x360", audio=True, rate=25):
    sound = ["-f", "lavfi", "-i", f"sine=440:duration={seconds}", "-shortest", "-c:a", "aac"] if audio else []
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    f"testsrc2=size={size}:rate={rate}:duration={seconds}", *sound,
                    "-pix_fmt", "yuv420p", str(path)], check=True)


class MannequinTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixtures = tempfile.TemporaryDirectory()
        cls.source = Path(cls.fixtures.name) / "source.mp4"
        cls.result = Path(cls.fixtures.name) / "result.mp4"
        clip(cls.source, 4.4)
        clip(cls.result, 5, size="864x496", audio=False, rate=24)

    @classmethod
    def tearDownClass(cls):
        cls.fixtures.cleanup()

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.job = Path(folder.name) / "job"
        s = self.server = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        s.url = f"http://127.0.0.1:{s.server_port}"
        s.calls, s.charged, s.statuses, s.download_auth = [], set(), [], []
        s.busy, s.drop, s.sse, s.video = 0, 0, True, self.result.read_bytes()
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        for patch in (mock.patch.object(m, "SITE", s.url),
                      mock.patch.dict(os.environ, {"TRYH3_API_KEY": "sk_test", "MANNEQUIN_POLL_SECONDS": "0"})):
            patch.start()
            self.addCleanup(patch.stop)

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = m.main([str(a) for a in args])
        self.assertNotIn("sk_test", out.getvalue() + err.getvalue())
        return code, out.getvalue() + err.getvalue()

    def ready(self, prompt="Recreate @Video1 as a mannequin."):
        code, text = self.cli("cut", self.source, "-o", self.job)
        self.assertEqual(code, 0, text)
        (self.job / "prompt.txt").write_text(prompt, encoding="utf-8")

    def state(self):
        return json.loads((self.job / "job.json").read_text(encoding="utf-8"))

    def tools(self, name):
        return [args for tool, args in self.server.calls if tool == name]

    def test_cut_quote_make(self):
        self.ready()
        reference = m.probe(self.job / "reference.mp4")
        self.assertAlmostEqual(reference["seconds"], 5, delta=0.05)
        self.assertFalse(reference["audio"])
        self.assertGreaterEqual(reference["width"] * reference["height"], m.MIN_PIXELS)
        self.assertGreater((self.job / "sheet.jpg").stat().st_size, 1000)

        code, text = self.cli("quote", self.job)
        self.assertEqual(code, 0, text)
        self.assertIn("25 credits", text)
        self.assertFalse(self.server.charged)

        self.server.statuses = ["pending", "processing"]
        code, text = self.cli("make", self.job, "--credits", 25)
        self.assertEqual(code, 0, text)
        self.assertEqual(self.server.uploaded, (self.job / "reference.mp4").read_bytes())
        self.assertEqual(len(self.tools("upload_media")), 1)
        sent = self.tools("generate_video")[0]
        self.assertEqual((sent["model"], sent["duration"], sent["resolution"], sent["aspect_ratio"]),
                         ("doubao-seedance-2.0-mini", 5, "480p", "adaptive"))
        self.assertEqual((sent["references"], sent["generate_audio"], sent["max_credits"]), (["m_1"], False, 25))
        final, silent = m.probe(self.job / "take1.mp4"), m.probe(self.job / "take1-silent.mp4")
        self.assertAlmostEqual(final["seconds"], 4.4, delta=0.1)
        self.assertTrue(final["audio"])
        self.assertFalse(silent["audio"])
        self.assertTrue((self.job / "take1-compare.jpg").exists())
        self.assertEqual(self.server.download_auth, [None])

        # The same command again only rebuilds the files; --again pays for a new take.
        self.assertEqual(self.cli("make", self.job, "--credits", 25)[0], 0)
        self.assertEqual(len(self.server.charged), 1)
        self.assertEqual(self.cli("make", self.job, "--credits", 25, "--again")[0], 0)
        self.assertEqual(len(self.server.charged), 2)
        self.assertTrue((self.job / "take2.mp4").exists())

    def test_lost_answer_is_never_charged_twice(self):
        self.ready()
        self.server.drop = 1
        code, _ = self.cli("make", self.job, "--credits", 25)
        self.assertEqual(code, 1)
        self.assertEqual(self.state()["takes"][0]["status"], "submitting")
        # Even with --again and an edited prompt, the paid request is resumed first.
        (self.job / "prompt.txt").write_text("Changed @Video1", encoding="utf-8")
        code, text = self.cli("make", self.job, "--credits", 25, "--again")
        self.assertEqual(code, 0, text)
        first, second = self.tools("generate_video")
        self.assertEqual(first, second)
        self.assertEqual(len(self.server.charged), 1)

    def test_waiting_can_be_resumed(self):
        self.ready()
        self.server.statuses = ["processing"]
        code, text = self.cli("make", self.job, "--credits", 25, "--wait", 0)
        self.assertEqual(code, 1)
        self.assertIn("not charged again", text)
        self.assertEqual(self.cli("make", self.job, "--credits", 25)[0], 0)
        self.assertEqual(len(self.tools("generate_video")), 1)

    def test_price_above_the_approved_credits_is_refused(self):
        self.ready()
        code, text = self.cli("make", self.job, "--credits", 10)
        self.assertEqual(code, 1)
        self.assertIn("Nothing was charged", text)
        self.assertEqual(self.state()["takes"], [])
        self.assertFalse(self.server.charged)

    def test_short_rate_limits_are_waited_out(self):
        self.ready()
        self.server.busy = 1
        self.assertEqual(self.cli("quote", self.job)[0], 0)
        self.assertEqual(len(self.tools("upload_media")), 2)

    def test_failed_take_then_a_new_one(self):
        self.ready()
        self.server.sse = False
        self.server.statuses = ["failed"]
        code, text = self.cli("make", self.job, "--credits", 25)
        self.assertEqual(code, 1)
        self.assertIn("refunded", text)
        self.assertEqual(self.cli("make", self.job, "--credits", 25)[0], 0)
        self.assertEqual([t["status"] for t in self.state()["takes"]], ["failed", "success"])

    def test_download_only_from_the_site(self):
        with self.assertRaises(m.Problem):
            m.download("https://example.com/x.mp4", self.job / "x.mp4")

    def test_clear_messages(self):
        self.ready(prompt="No clip named")
        self.assertIn("@Video1", self.cli("quote", self.job)[1])
        self.assertIn("new folder", self.cli("cut", self.source, "-o", self.job)[1])
        self.assertIn("not a job folder", self.cli("quote", self.job / "none")[1])
        with mock.patch.dict(os.environ, {"TRYH3_API_KEY": "sk_wrong"}):
            self.assertIn("did not accept", self.cli("credits")[1])
        with mock.patch.dict(os.environ, {"TRYH3_API_KEY": ""}), \
                mock.patch.object(m, "KEY_FILE", self.job / "missing"):
            self.assertIn("No API key", self.cli("credits")[1])

    def test_sizes(self):
        for size in ((1920, 1080), (1080, 1920), (640, 360), (720, 720), (3840, 1600)):
            width, height = m.fit(*size)
            self.assertEqual((width % 2, height % 2), (0, 0))
            self.assertTrue(m.MIN_PIXELS <= width * height <= m.MAX_PIXELS * 1.01, (size, width, height))
            self.assertAlmostEqual(width / height, size[0] / size[1], delta=0.02)
        with self.assertRaises(m.Problem):
            m.fit(3000, 1000)


if __name__ == "__main__":
    unittest.main()
