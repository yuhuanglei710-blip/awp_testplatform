import io
import unittest
from unittest.mock import patch

from toolkit.api import install


CONFLICT = ("adb: failed to install app.apk: Failure "
            "[INSTALL_FAILED_UPDATE_INCOMPATIBLE: Existing package com.awpaftest.android "
            "signatures do not match newer version; ignoring!]")


def upload(replace=False):
    content = b"apk contents"
    query = "device=emulator-5554" + ("&replace_incompatible=1" if replace else "")
    return {"QUERY_STRING": query, "CONTENT_LENGTH": str(len(content)),
            "wsgi.input": io.BytesIO(content)}


class AndroidInstallTests(unittest.TestCase):
    def test_incompatible_package_requires_confirmation_before_uninstall(self):
        with patch("toolkit.api.run_device_tool", side_effect=ValueError(CONFLICT)) as tool:
            result = install("android", upload())
        self.assertEqual(result["conflict_package"], "com.awpaftest.android")
        self.assertEqual(tool.call_count, 1)
        self.assertEqual(tool.call_args.args[1][:5],
                         ["-s", "emulator-5554", "install", "-r", "-d"])

    def test_confirmed_replacement_uninstalls_then_installs_same_apk(self):
        with patch("toolkit.api.run_device_tool", side_effect=[
            ValueError(CONFLICT), "Success", "Success",
        ]) as tool:
            result = install("android", upload(replace=True))
        self.assertEqual(result["replaced_package"], "com.awpaftest.android")
        self.assertEqual(tool.call_args_list[1].args,
                         ("android", ["-s", "emulator-5554", "uninstall", "com.awpaftest.android"]))
        first_path = tool.call_args_list[0].args[1][-1]
        retry_path = tool.call_args_list[2].args[1][-1]
        self.assertEqual(first_path, retry_path)

    def test_other_install_errors_never_uninstall(self):
        with patch("toolkit.api.run_device_tool", side_effect=ValueError("INSTALL_FAILED_INVALID_APK")) as tool:
            with self.assertRaisesRegex(ValueError, "INVALID_APK"):
                install("android", upload(replace=True))
        self.assertEqual(tool.call_count, 1)

    def test_failure_text_with_zero_exit_status_still_prompts(self):
        with patch("toolkit.api.run_device_tool", return_value=CONFLICT) as tool:
            result = install("android", upload())
        self.assertEqual(result["conflict_package"], "com.awpaftest.android")
        self.assertEqual(tool.call_count, 1)

    def test_failed_uninstall_does_not_retry_install(self):
        with patch("toolkit.api.run_device_tool", side_effect=[
            ValueError(CONFLICT), ValueError("device offline"),
        ]) as tool:
            with self.assertRaisesRegex(ValueError, "卸载旧包.*失败"):
                install("android", upload(replace=True))
        self.assertEqual(tool.call_count, 2)


if __name__ == "__main__":
    unittest.main()
