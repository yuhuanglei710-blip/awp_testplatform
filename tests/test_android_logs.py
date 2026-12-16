import io
import json
import unittest
from unittest.mock import patch

from server import application
from toolkit.android_logs import installed_packages, log_events, validate_package


class AndroidLogTests(unittest.TestCase):
    def test_package_list_uses_selected_device(self):
        with patch("toolkit.android_logs.run_device_tool", return_value="package:com.z.app\npackage:com.a.app\n") as tool:
            result = installed_packages({"device": "emulator-5554"})
        self.assertEqual(result, {"packages": ["com.a.app", "com.z.app"]})
        self.assertEqual(tool.call_args.args[1],
                         ["-s", "emulator-5554", "shell", "pm", "list", "packages", "-3"])

    def test_invalid_package_rejected_before_adb(self):
        with self.assertRaisesRegex(ValueError, "应用包名"):
            validate_package("com.example; rm -rf /tmp")

    def test_running_app_required(self):
        with patch("toolkit.android_logs.run_device_tool", side_effect=ValueError("not found")):
            with self.assertRaisesRegex(ValueError, "先在手机上打开"):
                log_events({"device": "emulator-5554", "package": "com.example.app"})

    def test_stream_route_returns_ndjson(self):
        data = json.dumps({"device": "emulator-5554", "package": "com.example.app"}).encode()
        environ = {"REQUEST_METHOD": "POST", "PATH_INFO": "/api/android/log-stream",
                   "HTTP_ORIGIN": "http://127.0.0.1:8000", "CONTENT_LENGTH": str(len(data)),
                   "wsgi.input": io.BytesIO(data)}
        captured = {}
        with patch("server.log_events", return_value=iter([
            {"type": "started", "pid": "123"}, {"type": "line", "line": "hello"},
        ])):
            chunks = list(application(environ, lambda status, headers: captured.update(status=status, headers=dict(headers))))
        self.assertEqual(captured["status"], "200 OK")
        self.assertEqual(captured["headers"]["Content-Type"], "application/x-ndjson; charset=utf-8")
        self.assertEqual(json.loads(chunks[1])["line"], "hello")


if __name__ == "__main__":
    unittest.main()
