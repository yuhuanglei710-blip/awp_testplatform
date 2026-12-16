import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from toolkit.api import delete_ssh_key, import_ssh_key, list_ssh_keys


def private_key_bytes(encrypted=False):
    protection = (serialization.BestAvailableEncryption(b"key-passphrase") if encrypted
                  else serialization.NoEncryption())
    return Ed25519PrivateKey.generate().private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH, protection,
    )


class SshImportTests(unittest.TestCase):
    def test_browser_uploaded_key_is_saved_and_path_returned(self):
        contents = private_key_bytes()
        with tempfile.TemporaryDirectory() as directory, \
             patch("toolkit.api.imported_key_directory", return_value=Path(directory)), \
             patch("toolkit.api.secure_imported_key"):
            result = import_ssh_key({"CONTENT_LENGTH": str(len(contents)), "wsgi.input": io.BytesIO(contents),
                                     "QUERY_STRING": "name=id_ed25519"})
            self.assertEqual(Path(result["path"]).read_bytes(), contents)
            self.assertEqual(result["name"], "id_ed25519")
            self.assertEqual(list_ssh_keys({})["keys"][0]["path"], result["path"])
            self.assertEqual(list_ssh_keys({})["keys"][0]["name"], "id_ed25519")
            self.assertTrue(delete_ssh_key({"id": result["id"]})["deleted"])
            self.assertEqual(list_ssh_keys({})["keys"], [])

    def test_encrypted_key_can_be_imported_for_later_passphrase_use(self):
        contents = private_key_bytes(encrypted=True)
        with tempfile.TemporaryDirectory() as directory, \
             patch("toolkit.api.imported_key_directory", return_value=Path(directory)), \
             patch("toolkit.api.secure_imported_key"):
            result = import_ssh_key({"CONTENT_LENGTH": str(len(contents)), "wsgi.input": io.BytesIO(contents)})
            self.assertTrue(Path(result["path"]).is_file())

    def test_non_key_file_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "私钥文件"):
            import_ssh_key({"CONTENT_LENGTH": "4", "wsgi.input": io.BytesIO(b"nope")})

    def test_previous_imports_appear_without_metadata(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch("toolkit.api.imported_key_directory", return_value=Path(directory)):
            (Path(directory) / ("a" * 32)).write_bytes(b"legacy")
            entries = list_ssh_keys({})["keys"]
            self.assertEqual(len(entries), 1)
            self.assertIn("已导入私钥", entries[0]["name"])

    def test_delete_rejects_path_traversal(self):
        with self.assertRaisesRegex(ValueError, "无效的私钥编号"):
            delete_ssh_key({"id": "../outside"})


if __name__ == "__main__":
    unittest.main()
